"""Counts of published points per grid cell, from any GeoJSON feed of points.

Some sources publish a moving population as bare points, for example every
available taxi in Singapore every minute. A single point says little and
changes constantly; Urbanium counts them per square cell of a fixed grid laid
over the city's search envelope. A cell is a derived entity: its position is
the cell centre, its value the number of points the source placed inside it
at the source's time stamp. Cells without points are not listed.
"""

import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from math import cos, floor, radians
from pathlib import Path
from typing import Literal, cast
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator
from yaml import YAMLError, safe_load

from urbanium.core.city import CityDefinition, Identifier
from urbanium.core.discovery import DiscoveredEntity, DiscoveryResult, DiscoveryStatus
from urbanium.core.entity import EntityReference, EvidenceReference, StateCategory
from urbanium.core.geometry import CityArea
from urbanium.core.provider import (
    Availability,
    Freshness,
    Observation,
    ProviderDescriptor,
    ProviderError,
    ProviderErrorCode,
    ProviderResult,
)
from urbanium.core.spatial import EntityPointLocation, Wgs84Point

MAX_RESPONSE_BYTES = 20_000_000
KM_PER_DEGREE = 111.32
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class PointGridConfigurationError(ValueError):
    """Raised when a point-grid binding cannot be loaded."""


class PointGridConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    capability_id: Identifier
    url: HttpUrl
    quantity_id: Identifier
    # Label of what is counted, e.g. "available taxis".
    counted: str = Field(min_length=1, max_length=60)
    entity_type: Identifier
    cell_km: float = Field(default=2.0, ge=0.25, le=20)
    freshness_minutes: int = Field(default=10, ge=1, le=240)
    # Property of the first feature holding the source's own total, if any.
    total_property: str | None = None

    @field_validator("url")
    @classmethod
    def require_https(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https":
            raise ValueError("point feeds are read over HTTPS only")
        return value


def load_point_grid_config(path: Path) -> PointGridConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise PointGridConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise PointGridConfigurationError(f"{path} must contain a mapping")
    try:
        return PointGridConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise PointGridConfigurationError(f"invalid point grid config {path}: {details}") from exc


class Grid:
    """Square cells of `cell_km` anchored at the south-west corner of the envelope."""

    def __init__(self, area: CityArea, cell_km: float) -> None:
        self.area = area
        mid = (area.south + area.north) / 2
        self.dlat = cell_km / KM_PER_DEGREE
        self.dlon = cell_km / (KM_PER_DEGREE * cos(radians(mid)))

    def cell(self, longitude: float, latitude: float) -> tuple[int, int] | None:
        a = self.area
        if not (a.south <= latitude <= a.north and a.west <= longitude <= a.east):
            return None
        return floor((latitude - a.south) / self.dlat), floor((longitude - a.west) / self.dlon)

    def bounds(self, row: int, column: int) -> tuple[float, float, float, float]:
        """south, west, north, east of the cell, cut at the envelope's north and east edges."""

        a = self.area
        south = a.south + row * self.dlat
        west = a.west + column * self.dlon
        north = min(south + self.dlat, a.north)
        east = min(west + self.dlon, a.east)
        return (round(south, 5), round(west, 5), round(north, 5), round(east, 5))


class PointRead(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    observed_at: datetime
    received_at: datetime
    counts: dict[str, int]
    points_in_area: int
    points_total: int
    source_total: int | None
    invalid: int
    digest: str


class PointGridDiscovery:
    """One cell entity per grid cell that holds at least one point."""

    def __init__(
        self,
        config: PointGridConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_point_feed
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.read: PointRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("point-grid discovery requires its own city with a declared area")
        self.read = None
        try:
            payload = self._fetcher(str(self.config.url), self._timeout)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "point feed timed out")
        except (OSError, ValueError) as exc:
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"point feed unavailable ({_reason(exc)})"
            )
        received_at = self._clock()
        try:
            points, stamp, source_total, invalid = _points(payload, self.config.total_property)
        except (UnicodeError, ValueError):
            return self._unavailable(
                ProviderErrorCode.INVALID_RESPONSE, "point feed is not GeoJSON"
            )
        grid = Grid(city.area.search_envelope, self.config.cell_km)
        counts: Counter[tuple[int, int]] = Counter()
        for longitude, latitude in points:
            cell = grid.cell(longitude, latitude)
            if cell is not None:
                counts[cell] += 1
        digest = sha256(payload).hexdigest()[:16]
        observed_at = min(stamp, received_at) if stamp else received_at
        self.read = PointRead(
            observed_at=observed_at,
            received_at=received_at,
            counts={f"r{row}c{column}": n for (row, column), n in counts.items()},
            points_in_area=sum(counts.values()),
            points_total=len(points),
            source_total=source_total,
            invalid=invalid,
            digest=digest,
        )
        entities = []
        for row, column in sorted(counts):
            south, west, north, east = grid.bounds(row, column)
            key = f"r{row}c{column}"
            entities.append(
                DiscoveredEntity(
                    location=EntityPointLocation(
                        entity=EntityReference(
                            city_id=self.city_id,
                            entity_type=self.config.entity_type,
                            entity_id=f"{self.config.entity_type}_{key}",
                        ),
                        point=Wgs84Point(
                            latitude=round((south + north) / 2, 5),
                            longitude=round((west + east) / 2, 5),
                        ),
                        state_category=StateCategory.DERIVED,
                        asserted_at=received_at,
                        evidence=(
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"{self.config.url}:{digest}",
                                retrieved_at=received_at,
                            ),
                        ),
                    ),
                    label=f"Cell {key} ({self.config.cell_km:g} km)",
                    attributes={
                        "cell": key,
                        "cell_km": self.config.cell_km,
                        "south": south,
                        "west": west,
                        "north": north,
                        "east": east,
                        "position": "cell_centre",
                    },
                )
            )
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=received_at,
            entities=tuple(entities),
        )

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class PointGridProvider:
    """The count per cell, plus totals for the whole feed."""

    def __init__(self, discovery: PointGridDiscovery, cells: tuple[DiscoveredEntity, ...]) -> None:
        self._discovery = discovery
        self.cells = cells

    @property
    def descriptor(self) -> ProviderDescriptor:
        config = self._discovery.config
        return ProviderDescriptor(
            city_id=config.city_id,
            source_id=config.source_id,
            capability_id=config.capability_id,
            adapter_version="1.0.0",
        )

    def read(self) -> ProviderResult:
        read = self._discovery.read
        config = self._discovery.config
        if read is None:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(
                    code=ProviderErrorCode.UPSTREAM, message="point feed unavailable"
                ),
            )

        def observation(entity: EntityReference, quantity: str, value: int) -> Observation:
            return Observation(
                city_id=config.city_id,
                source_id=config.source_id,
                capability_id=config.capability_id,
                entity=entity,
                quantity_id=quantity,
                value=Decimal(value),
                unit="1",
                observed_at=read.observed_at,
                received_at=read.received_at,
            )

        feed = EntityReference(
            city_id=config.city_id, entity_type="point_feed", entity_id=config.source_id
        )
        observations = [
            observation(
                cell.location.entity, config.quantity_id, read.counts[str(cell.attributes["cell"])]
            )
            for cell in self.cells
            if str(cell.attributes["cell"]) in read.counts
        ]
        observations += [
            observation(feed, "points_in_area", read.points_in_area),
            observation(feed, "points_in_feed", read.points_total),
            observation(feed, "cells_with_points", len(self.cells)),
        ]
        if read.source_total is not None:
            observations.append(observation(feed, "total_stated_by_source", read.source_total))
        freshness = (
            Freshness.FRESH
            if read.received_at - read.observed_at <= timedelta(minutes=config.freshness_minutes)
            else Freshness.STALE
        )
        if read.invalid:
            return ProviderResult(
                availability=Availability.DEGRADED,
                freshness=freshness,
                observations=tuple(observations),
                error=ProviderError(
                    code=ProviderErrorCode.INVALID_RESPONSE,
                    message=f"ignored {read.invalid} invalid points",
                ),
            )
        return ProviderResult(
            availability=Availability.AVAILABLE,
            freshness=freshness,
            observations=tuple(observations),
        )


def _points(
    payload: bytes, total_property: str | None
) -> tuple[list[tuple[float, float]], datetime | None, int | None, int]:
    document = json.loads(payload)
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise ValueError("not a GeoJSON feature collection")
    points: list[tuple[float, float]] = []
    invalid = 0
    stamp: datetime | None = None
    total: int | None = None
    for index, feature in enumerate(document["features"]):
        if not isinstance(feature, dict):
            invalid += 1
            continue
        properties = feature.get("properties")
        if index == 0 and isinstance(properties, dict):
            stamp = _timestamp(properties.get("timestamp"))
            raw_total = properties.get(total_property) if total_property else None
            if isinstance(raw_total, int) and not isinstance(raw_total, bool):
                total = raw_total
        geometry = feature.get("geometry")
        kind = geometry.get("type") if isinstance(geometry, dict) else None
        coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
        positions = (
            [coordinates] if kind == "Point" else coordinates if kind == "MultiPoint" else None
        )
        if not isinstance(positions, list):
            invalid += 1
            continue
        for position in positions:
            if (
                isinstance(position, list)
                and len(position) >= 2
                and all(
                    isinstance(v, int | float) and not isinstance(v, bool) for v in position[:2]
                )
                and -180 <= position[0] <= 180
                and -90 <= position[1] <= 90
            ):
                points.append((float(position[0]), float(position[1])))
            else:
                invalid += 1
    return points, stamp, total, invalid


def _timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo else None


def _reason(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if isinstance(code, int) else type(exc).__name__


def fetch_point_feed(url: str, timeout: float) -> bytes:
    """Bounded GET of a GeoJSON point feed named by a verified city binding."""

    if not url.startswith("https://"):
        raise ValueError("point feeds are read over HTTPS only")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "urbanium"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - configured feed URL
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("point feed exceeds size limit")
    return payload

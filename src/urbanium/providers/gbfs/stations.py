"""Shared-mobility stations from any GBFS 2.x feed: locations and available vehicles.

GBFS is the open standard operators use to publish stations and vehicle
availability. One adapter serves every operator and city: the binding names the
feed's `station_information` and `station_status` URLs. Counts are taken as
published; a station whose status is missing is listed without a value.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Literal, cast
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError
from yaml import YAMLError, safe_load

from urbanium.core.city import CityDefinition, Identifier
from urbanium.core.discovery import DiscoveredEntity, DiscoveryResult, DiscoveryStatus
from urbanium.core.entity import EntityReference, EvidenceReference, StateCategory
from urbanium.core.provider import (
    Availability,
    Freshness,
    Observation,
    ProviderDescriptor,
    ProviderError,
    ProviderErrorCode,
    ProviderResult,
    SourceProblem,
)
from urbanium.core.spatial import EntityPointLocation, Wgs84Point, distance_km

CAPABILITY = "bike_sharing"
ENTITY_TYPE = "bike_station"
QUANTITY = "bikes_available"
MAX_RESPONSE_BYTES = 20_000_000
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class GbfsConfigurationError(ValueError):
    """Raised when a GBFS binding cannot be loaded."""


class GbfsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    operator: str = Field(min_length=1)
    station_information: HttpUrl
    station_status: HttpUrl
    freshness_minutes: int = Field(default=15, ge=1, le=240)
    max_stations: int = Field(default=150, ge=1, le=2000)


def load_gbfs_config(path: Path) -> GbfsConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise GbfsConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise GbfsConfigurationError(f"{path} must contain a mapping")
    try:
        return GbfsConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise GbfsConfigurationError(f"invalid GBFS config {path}: {details}") from exc


@dataclass
class StatusRead:
    observed_at: datetime
    received_at: datetime
    by_station: dict[str, tuple[int, int | None, bool]] = field(default_factory=dict)
    stations_in_area: int = 0
    invalid: int = 0


class GbfsStationDiscovery:
    """Stations inside the area, nearest to its centre first, with the status of the same read."""

    def __init__(
        self,
        config: GbfsConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_gbfs_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.status: StatusRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("GBFS discovery requires its own city with a declared area")
        area = city.area.search_envelope
        self.status = None
        try:
            info_raw = self._fetcher(str(self.config.station_information), self._timeout)
            stations = _stations(info_raw)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "GBFS station list timed out")
        except (OSError, UnicodeError, ValueError):
            return self._unavailable(ProviderErrorCode.UPSTREAM, "GBFS station list unavailable")
        discovered_at = self._clock()
        digest = sha256(info_raw).hexdigest()
        candidates: list[tuple[float, str, DiscoveredEntity]] = []
        for raw in stations:
            entity = self._entity(raw, digest, discovered_at)
            if entity is None or not area.contains(entity.location.point):
                continue
            distance = round(distance_km(area.center, entity.location.point), 6)
            candidates.append((distance, entity.location.entity.entity_id, entity))
        candidates.sort(key=lambda item: (item[0], item[1]))
        kept = tuple(item[2] for item in candidates[: self.config.max_stations])

        try:
            status_raw = self._fetcher(str(self.config.station_status), self._timeout)
            self.status = self._status(status_raw, len(candidates))
        except (OSError, UnicodeError, ValueError):
            self.status = None
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=discovered_at,
            entities=kept,
        )

    def _entity(
        self, raw: dict[str, object], digest: str, discovered_at: datetime
    ) -> DiscoveredEntity | None:
        station_id, name = raw.get("station_id"), raw.get("name")
        if not isinstance(station_id, str | int) or isinstance(station_id, bool):
            return None
        if not isinstance(name, str) or not name.strip():
            return None
        try:
            point = Wgs84Point(latitude=_number(raw.get("lat")), longitude=_number(raw.get("lon")))
        except (TypeError, ValueError, ValidationError):
            return None
        key = sha256(str(station_id).encode()).hexdigest()[:16]
        attributes: dict[str, str | int | float | bool] = {
            "station_id": str(station_id),
            "operator": self.config.operator,
        }
        capacity = raw.get("capacity")
        if isinstance(capacity, int) and not isinstance(capacity, bool) and capacity >= 0:
            attributes["capacity"] = capacity
        return DiscoveredEntity(
            location=EntityPointLocation(
                entity=EntityReference(
                    city_id=self.city_id, entity_type=ENTITY_TYPE, entity_id=f"gbfs_{key}"
                ),
                point=point,
                state_category=StateCategory.REFERENCE,
                asserted_at=discovered_at,
                evidence=(
                    EvidenceReference(
                        city_id=self.city_id,
                        source_id=self.source_id,
                        record_id=f"station_information:{key}:{digest}",
                        retrieved_at=discovered_at,
                    ),
                ),
            ),
            label=name.strip()[:120],
            attributes=attributes,
        )

    def _status(self, payload: bytes, in_area: int) -> StatusRead:
        document = json.loads(payload)
        if not isinstance(document, dict) or not isinstance(document.get("data"), dict):
            raise ValueError("not a GBFS document")
        received_at = self._clock()
        stamp = document.get("last_updated")
        observed_at = (
            min(datetime.fromtimestamp(stamp, UTC), received_at)
            if isinstance(stamp, int) and not isinstance(stamp, bool)
            else received_at
        )
        read = StatusRead(
            observed_at=observed_at, received_at=received_at, stations_in_area=in_area
        )
        items = document["data"].get("stations")
        if not isinstance(items, list):
            raise ValueError("GBFS status has no stations")
        for item in items:
            if not isinstance(item, dict):
                read.invalid += 1
                continue
            bikes, docks = item.get("num_bikes_available"), item.get("num_docks_available")
            if not isinstance(bikes, int) or isinstance(bikes, bool) or bikes < 0:
                read.invalid += 1
                continue
            renting = item.get("is_renting")
            read.by_station[str(item.get("station_id"))] = (
                bikes,
                docks if isinstance(docks, int) and not isinstance(docks, bool) else None,
                renting is not False and renting != 0,
            )
        return read

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class GbfsStationProvider:
    def __init__(self, discovery: GbfsStationDiscovery, stations: tuple[DiscoveredEntity, ...]):
        self._discovery = discovery
        self.stations = stations

    @property
    def descriptor(self) -> ProviderDescriptor:
        config = self._discovery.config
        return ProviderDescriptor(
            city_id=config.city_id,
            source_id=config.source_id,
            capability_id=CAPABILITY,
            adapter_version="1.0.0",
        )

    def read(self) -> ProviderResult:
        read = self._discovery.status
        config = self._discovery.config
        if read is None:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(
                    code=ProviderErrorCode.UPSTREAM, message="GBFS station status unavailable"
                ),
            )

        def observation(entity: EntityReference, quantity: str, value: int) -> Observation:
            return Observation(
                city_id=config.city_id,
                source_id=config.source_id,
                capability_id=CAPABILITY,
                entity=entity,
                quantity_id=quantity,
                value=Decimal(value),
                unit="1",
                observed_at=read.observed_at,
                received_at=read.received_at,
            )

        network = EntityReference(
            city_id=config.city_id, entity_type="sharing_network", entity_id=config.source_id
        )
        observations: list[Observation] = []
        missing = 0
        total_bikes = 0
        for station in self.stations:
            status = read.by_station.get(str(station.attributes["station_id"]))
            if status is None:
                missing += 1
                continue
            bikes, docks, renting = status
            total_bikes += bikes
            observations.append(observation(station.location.entity, QUANTITY, bikes))
            if docks is not None:
                observations.append(observation(station.location.entity, "docks_available", docks))
            if not renting:
                observations.append(observation(station.location.entity, "not_renting", 1))
        observations += [
            observation(network, "stations_in_area", read.stations_in_area),
            observation(network, "stations_shown", len(self.stations)),
            observation(network, "bikes_at_shown_stations", total_bikes),
        ]
        age = read.received_at - read.observed_at
        freshness = (
            Freshness.FRESH
            if age <= timedelta(minutes=config.freshness_minutes)
            else Freshness.STALE
        )
        problems: list[SourceProblem] = []
        if missing:
            problems.append(
                SourceProblem(
                    kind="entities_silent",
                    message=f"{missing} of {len(self.stations)} stations have no status",
                    count=missing,
                    total=len(self.stations),
                    subject="bike_station",
                )
            )
        if read.invalid:
            problems.append(
                SourceProblem(
                    kind="invalid_values",
                    message=f"ignored {read.invalid} invalid status entries",
                    count=read.invalid,
                )
            )
        if problems:
            return ProviderResult(
                availability=Availability.DEGRADED,
                freshness=freshness,
                observations=tuple(observations),
                error=ProviderError(
                    code=ProviderErrorCode.INVALID_RESPONSE,
                    message="; ".join(p.message for p in problems),
                    problems=tuple(problems),
                ),
            )
        return ProviderResult(
            availability=Availability.AVAILABLE,
            freshness=freshness,
            observations=tuple(observations),
        )


def _stations(payload: bytes) -> list[dict[str, object]]:
    document = json.loads(payload)
    data = document.get("data") if isinstance(document, dict) else None
    stations = data.get("stations") if isinstance(data, dict) else None
    if not isinstance(stations, list):
        raise ValueError("not a GBFS station_information document")
    return [item for item in stations if isinstance(item, dict)]


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("coordinate is not numeric")
    return float(value)


def fetch_gbfs_json(url: str, timeout: float) -> bytes:
    """Bounded GET of a GBFS document; the URL comes from a verified city binding."""

    if not url.startswith("https://"):
        raise ValueError("GBFS feeds are fetched over HTTPS only")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "urbanium"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - configured feed URL
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("GBFS document exceeds size limit")
    return payload

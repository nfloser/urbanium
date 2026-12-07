"""DWD weather warnings for the county-level warn cells that cover a city area.

The DWD GeoServer publishes warn cells (`dwd:Warngebiete_Kreise`) and the
warnings currently issued for them (`dwd:Warnungen_Landkreise`). Discovery
asks which cells contain a few sample points of the city area, then reads the
warnings of each cell. Severity is taken as published (minor … extreme);
nothing is derived from forecasts or measurements.

A cell is an area, not a point. Its map position is the centre of the
bounding box of the published outline, marked as derived; it says where to
draw the cell, not where the weather happens.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from re import fullmatch
from typing import Literal, cast
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field, ValidationError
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
from urbanium.core.spatial import EntityPointLocation, Wgs84Point

DWD_GEOSERVER_URL = "https://maps.dwd.de/geoserver/dwd/ows"
MAX_RESPONSE_BYTES = 20_000_000
CAPABILITY = "weather_warnings"
ENTITY_TYPE = "warn_cell"
QUANTITY = "warning_level"
CELL_LAYER = "dwd:Warngebiete_Kreise"
WARNING_LAYER = "dwd:Warnungen_Landkreise"
# Published CAP severities and the 1–4 levels DWD uses on its maps; 0 = no warning.
# Warn-cell outlines change rarely; warnings themselves are read on every build.
CELL_CACHE_AGE = timedelta(days=7)
SEVERITY_LEVEL = {"minor": 1, "moderate": 2, "severe": 3, "extreme": 4}

FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class DwdWarningsConfigurationError(ValueError):
    """Raised when the warnings binding cannot be loaded."""


class DwdWarningsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    # Sample points per side of the area (n × n) used to find covering cells.
    grid: int = Field(default=3, ge=1, le=5)
    freshness_minutes: int = Field(default=30, ge=5, le=360)
    max_cells: int = Field(default=12, ge=1, le=50)


def load_dwd_warnings_config(path: Path) -> DwdWarningsConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise DwdWarningsConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise DwdWarningsConfigurationError(f"{path} must contain a mapping")
    try:
        return DwdWarningsConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise DwdWarningsConfigurationError(f"invalid config {path}: {details}") from exc


def wfs_url(type_name: str, cql_filter: str) -> str:
    query = urlencode(
        {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeName": type_name,
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "CQL_FILTER": cql_filter,
        },
        quote_via=quote,
    )
    return f"{DWD_GEOSERVER_URL}?{query}"


@dataclass(frozen=True)
class DwdWarning:
    """One published warning for a cell."""

    event: str
    level: int
    immediate: bool
    onset: datetime | None
    expires: datetime | None
    headline: str


@dataclass
class WarningsRead:
    observed_at: datetime
    received_at: datetime
    by_cell: dict[str, list[DwdWarning]] = field(default_factory=dict)
    failed_cells: int = 0
    invalid: int = 0


class DwdWarnCellDiscovery:
    """Warn cells containing sample points of the area, with their current warnings."""

    def __init__(
        self,
        config: DwdWarningsConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 20.0,
        cache_dir: Path | None = None,
    ) -> None:
        self.config = config
        self._cache_dir = cache_dir
        self._fetcher = fetcher or fetch_geoserver_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.read: WarningsRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def sample_points(self, city: CityDefinition) -> list[Wgs84Point]:
        if city.area is None:
            raise ValueError("warn-cell discovery requires a city area")
        area = city.area
        n = self.config.grid
        steps = [0.5] if n == 1 else [(i + 0.5) / n for i in range(n)]
        return [
            Wgs84Point(
                latitude=round(area.south + fy * (area.north - area.south), 5),
                longitude=round(area.west + fx * (area.east - area.west), 5),
            )
            for fy in steps
            for fx in steps
        ]

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("warn-cell discovery requires its own city with a declared area")
        self.read = None
        found = self._cells(city)
        if isinstance(found, DiscoveryResult):
            return found
        cells, cells_retrieved_at = found

        received_at = self._clock()
        read = WarningsRead(observed_at=received_at, received_at=received_at)
        stamps: list[datetime] = []
        for cell_id in sorted(cells)[: self.config.max_cells]:
            url = wfs_url(WARNING_LAYER, f"GC_WARNCELLID='{cell_id}'")
            try:
                payload = self._fetcher(url, self._timeout)
                document = json.loads(payload)
                if not isinstance(document, dict) or not isinstance(document.get("features"), list):
                    raise ValueError("not a feature collection")
            except (OSError, UnicodeError, ValueError):
                read.failed_cells += 1
                continue
            stamp = _timestamp(document.get("timeStamp"))
            if stamp is not None:
                stamps.append(stamp)
            warnings: list[DwdWarning] = []
            for feature in document["features"]:
                warning = _warning(feature)
                if warning is None:
                    read.invalid += 1
                else:
                    warnings.append(warning)
            read.by_cell[cell_id] = warnings
        received_at = self._clock()
        read.received_at = received_at
        read.observed_at = min([*stamps, received_at]) if stamps else received_at
        self.read = read

        entities: list[DiscoveredEntity] = []
        for cell_id in sorted(read.by_cell):
            name, point, digest = cells[cell_id]
            warnings = read.by_cell[cell_id]
            attributes: dict[str, str | int | float | bool] = {
                "warncell_id": cell_id,
                "position": "bbox_centre",
            }
            active = sorted((w for w in warnings if w.immediate), key=lambda w: (-w.level, w.event))
            if active:
                attributes["warning_events"] = ", ".join(dict.fromkeys(w.event for w in active))
                attributes["warning_text"] = active[0].headline
                if active[0].expires:
                    attributes["warning_until"] = active[0].expires.isoformat()
            expected = [w for w in warnings if not w.immediate]
            if expected:
                attributes["expected_events"] = ", ".join(dict.fromkeys(w.event for w in expected))
            entities.append(
                DiscoveredEntity(
                    location=EntityPointLocation(
                        entity=EntityReference(
                            city_id=self.city_id,
                            entity_type=ENTITY_TYPE,
                            entity_id=f"dwd_warncell_{cell_id}",
                        ),
                        point=point,
                        state_category=StateCategory.DERIVED,
                        asserted_at=received_at,
                        evidence=(
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"{CELL_LAYER}:{cell_id}:{digest}",
                                retrieved_at=cells_retrieved_at,
                            ),
                        ),
                    ),
                    label=name,
                    attributes=attributes,
                )
            )
        if not entities and read.failed_cells:
            self.read = None
            return self._unavailable(ProviderErrorCode.UPSTREAM, "DWD warnings unavailable")
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=received_at,
            entities=tuple(entities),
        )

    def _cells(
        self, city: CityDefinition
    ) -> tuple[dict[str, tuple[str, Wgs84Point, str]], datetime] | DiscoveryResult:
        """Warn cells of the area, from a cache younger than CELL_CACHE_AGE when possible.

        Cell outlines change rarely; warnings are read fresh on every build.
        """

        points = self.sample_points(city)
        key = sha256(repr([(p.latitude, p.longitude) for p in points]).encode()).hexdigest()
        cached = self._load_cells(key)
        if cached is not None:
            return cached
        assert city.area is not None
        envelope = city.area.search_envelope
        cells: dict[str, tuple[str, Wgs84Point, str]] = {}
        for point in points:
            # DWD's layers take latitude first in CQL point literals.
            url = wfs_url(CELL_LAYER, f"CONTAINS(SHAPE, Point({point.latitude} {point.longitude}))")
            try:
                payload = self._fetcher(url, self._timeout)
                features = _features(payload)
            except TimeoutError:
                return self._unavailable(ProviderErrorCode.TIMEOUT, "DWD warn cells timed out")
            except (OSError, ValueError) as exc:
                return self._unavailable(
                    ProviderErrorCode.UPSTREAM, f"DWD warn cells unavailable ({_reason(exc)})"
                )
            digest = sha256(payload).hexdigest()
            for feature in features:
                cell = _cell(feature)
                if cell is None or cell[0] in cells:
                    continue
                cell_id, name, label_point = cell
                if envelope.contains(label_point):
                    cells[cell_id] = (name, label_point, digest)
        retrieved_at = self._clock()
        self._store_cells(key, cells, retrieved_at)
        return cells, retrieved_at

    def _cache_file(self) -> Path | None:
        return self._cache_dir / "dwd-warn-cells.json" if self._cache_dir else None

    def _load_cells(
        self, key: str
    ) -> tuple[dict[str, tuple[str, Wgs84Point, str]], datetime] | None:
        path = self._cache_file()
        if path is None or not path.is_file():
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            retrieved_at = datetime.fromisoformat(document["retrieved_at"])
            if document["key"] != key or retrieved_at.tzinfo is None:
                return None
            if not timedelta(0) <= self._clock() - retrieved_at <= CELL_CACHE_AGE:
                return None
            cells = {
                str(cell_id): (
                    str(name),
                    Wgs84Point(latitude=float(lat), longitude=float(lon)),
                    str(digest),
                )
                for cell_id, (name, lat, lon, digest) in document["cells"].items()
            }
        except (OSError, KeyError, TypeError, ValueError):
            return None
        return cells, retrieved_at

    def _store_cells(
        self, key: str, cells: dict[str, tuple[str, Wgs84Point, str]], retrieved_at: datetime
    ) -> None:
        path = self._cache_file()
        if path is None:
            return
        document = {
            "key": key,
            "retrieved_at": retrieved_at.isoformat(),
            "cells": {
                cell_id: [name, point.latitude, point.longitude, digest]
                for cell_id, (name, point, digest) in cells.items()
            },
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        except OSError:
            return

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class DwdWarningsProvider:
    """Highest active warning level per cell, with counts of active and expected warnings."""

    def __init__(
        self, discovery: DwdWarnCellDiscovery, cells: tuple[DiscoveredEntity, ...]
    ) -> None:
        self._discovery = discovery
        self.cells = cells

    @property
    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            city_id=self._discovery.config.city_id,
            source_id=self._discovery.config.source_id,
            capability_id=CAPABILITY,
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
                    code=ProviderErrorCode.UPSTREAM, message="no warn cell could be read"
                ),
            )

        def observation(
            entity: EntityReference, quantity: str, value: int, unit: str
        ) -> Observation:
            return Observation(
                city_id=config.city_id,
                source_id=config.source_id,
                capability_id=CAPABILITY,
                entity=entity,
                quantity_id=quantity,
                value=Decimal(value),
                unit=unit,
                observed_at=read.observed_at,
                received_at=read.received_at,
            )

        service = EntityReference(
            city_id=config.city_id, entity_type="warning_service", entity_id="dwd_warnings"
        )
        warned = 0
        observations: list[Observation] = []
        for cell in self.cells:
            warnings = read.by_cell.get(str(cell.attributes["warncell_id"]), [])
            active = [w for w in warnings if w.immediate]
            warned += bool(active)
            entity = cell.location.entity
            observations += [
                observation(entity, QUANTITY, max((w.level for w in active), default=0), "level"),
                observation(entity, "active_warnings", len(active), "1"),
                observation(entity, "expected_warnings", len(warnings) - len(active), "1"),
            ]
        # Always present, so an area without cells or warnings is still a valid answer.
        observations += [
            observation(service, "cells_in_area", len(self.cells), "1"),
            observation(service, "cells_with_active_warning", warned, "1"),
        ]
        age = read.received_at - read.observed_at
        freshness = (
            Freshness.FRESH
            if age.total_seconds() <= config.freshness_minutes * 60
            else Freshness.STALE
        )
        problems: list[SourceProblem] = []
        if read.failed_cells:
            problems.append(
                SourceProblem(
                    kind="entities_unreadable",
                    message=f"{read.failed_cells} warn cell(s) could not be read",
                    count=read.failed_cells,
                    subject="warn_cell",
                )
            )
        if read.invalid:
            problems.append(
                SourceProblem(
                    kind="invalid_values",
                    message=f"ignored {read.invalid} incomplete warning(s)",
                    count=read.invalid,
                    subject="warning",
                )
            )
        if problems:
            return ProviderResult(
                availability=Availability.DEGRADED,
                freshness=freshness,
                observations=tuple(observations),
                error=ProviderError.of(ProviderErrorCode.UPSTREAM, problems),
            )
        return ProviderResult(
            availability=Availability.AVAILABLE,
            freshness=freshness,
            observations=tuple(observations),
        )


def _features(payload: bytes) -> list[dict[str, object]]:
    document = json.loads(payload)
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise ValueError("not a GeoJSON feature collection")
    return [item for item in document["features"] if isinstance(item, dict)]


def _cell(feature: dict[str, object]) -> tuple[str, str, Wgs84Point] | None:
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        return None
    cell_id, name = properties.get("WARNCELLID"), properties.get("NAME")
    if isinstance(cell_id, int) and not isinstance(cell_id, bool):
        cell_id = str(cell_id)
    if not isinstance(cell_id, str) or not fullmatch(r"\d{9}", cell_id):
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    point = _label_point(feature.get("geometry"))
    if point is None:
        return None
    return cell_id, name.strip(), point


def _label_point(geometry: object) -> Wgs84Point | None:
    """Centre of the outline's bounding box, in whichever axis order the server used.

    German latitudes (47–56) and longitudes (5–16) do not overlap, so the
    order is unambiguous; anything else is rejected rather than guessed.
    """

    pairs: list[tuple[float, float]] = []

    def walk(node: object) -> None:
        if (
            isinstance(node, list)
            and len(node) >= 2
            and all(isinstance(v, int | float) and not isinstance(v, bool) for v in node[:2])
        ):
            pairs.append((float(node[0]), float(node[1])))
        elif isinstance(node, list):
            for item in node:
                walk(item)

    if not isinstance(geometry, dict):
        return None
    walk(geometry.get("coordinates"))
    if not pairs:
        return None
    a = (min(p[0] for p in pairs) + max(p[0] for p in pairs)) / 2
    b = (min(p[1] for p in pairs) + max(p[1] for p in pairs)) / 2
    if 5 <= a <= 16 and 47 <= b <= 56:
        latitude, longitude = b, a
    elif 47 <= a <= 56 and 5 <= b <= 16:
        latitude, longitude = a, b
    else:
        return None
    return Wgs84Point(latitude=round(latitude, 5), longitude=round(longitude, 5))


def _warning(feature: object) -> DwdWarning | None:
    if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
        return None
    properties = {str(k).upper(): v for k, v in feature["properties"].items()}
    event, severity = properties.get("EVENT"), properties.get("SEVERITY")
    if not isinstance(event, str) or not event.strip() or not isinstance(severity, str):
        return None
    level = SEVERITY_LEVEL.get(severity.strip().lower())
    if level is None:
        return None
    headline = properties.get("HEADLINE")
    urgency = properties.get("URGENCY")
    return DwdWarning(
        event=" ".join(event.split()).title() if event.isupper() else " ".join(event.split()),
        level=level,
        immediate=not (isinstance(urgency, str) and urgency.strip().lower() == "future"),
        onset=_timestamp(properties.get("ONSET")),
        expires=_timestamp(properties.get("EXPIRES")),
        headline=" ".join(headline.split())[:300] if isinstance(headline, str) else event,
    )


def _timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    return value.astimezone(UTC)


def _reason(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if isinstance(code, int) else type(exc).__name__


def fetch_geoserver_json(url: str, timeout: float) -> bytes:
    """Bounded GET against the fixed DWD GeoServer endpoint."""

    if not url.startswith(f"{DWD_GEOSERVER_URL}?"):
        raise ValueError("refusing to fetch outside the DWD GeoServer")
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "urbanium (+github.com/nfloser)"},
    )
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed endpoint
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("DWD GeoServer response exceeds size limit")
    return payload

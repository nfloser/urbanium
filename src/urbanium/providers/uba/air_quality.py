"""Umweltbundesamt air quality: station discovery by area and the hourly air-quality index.

The UBA air-data API publishes, for every monitoring station in Germany, an
hourly air-quality index (LQI) together with the pollutant concentrations it
was derived from. Urbanium takes the index exactly as UBA publishes it; it
never recomputes or reinterprets a class from the concentrations.
"""

import json
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from re import fullmatch
from time import sleep
from typing import Literal, cast
from urllib.error import HTTPError
from urllib.parse import urlencode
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
from urbanium.core.spatial import EntityPointLocation, Wgs84Point, distance_km

UBA_BASE_URL = "https://luftdaten.umweltbundesamt.de/api/air-data/v3"
MAX_RESPONSE_BYTES = 6_000_000
ENTITY_TYPE = "air_quality_station"
CAPABILITY = "air_quality"
INDEX_QUANTITY = "air_quality_index"
INDEX_UNIT = "class"
# UBA publishes JSON timestamps in CET (MEZ) all year round, without daylight saving.
CET = timezone(timedelta(hours=1), "CET")
# UBA component ids of the pollutants that enter the index; unit µg/m³ for all of them.
COMPONENTS = {1: "pm10", 3: "o3", 4: "so2", 5: "no2", 9: "pm2_5"}
CONCENTRATION_UNIT = "µg/m³"
# The five published classes, 0 = very good … 4 = very poor.
INDEX_CLASSES = range(0, 5)
COMPLETENESS_SCHEME = "uba_lqi_completeness"

FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class UbaConfigurationError(ValueError):
    """Raised when a UBA air-quality binding cannot be loaded."""


class UbaAirQualityConfig(BaseModel):
    """Bind the UBA air-quality index for all active stations in a city's area."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    freshness_minutes: int = Field(default=180, ge=60, le=1500)
    history_hours: int = Field(default=12, ge=1, le=48)
    max_stations: int = Field(default=40, ge=1, le=200)


def load_uba_air_quality_config(path: Path) -> UbaAirQualityConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise UbaConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise UbaConfigurationError(f"UBA config {path} must contain a mapping")
    try:
        return UbaAirQualityConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise UbaConfigurationError(f"invalid UBA config {path}: {details}") from exc


STATIONS_URL = f"{UBA_BASE_URL}/stations/json?" + urlencode({"use": "airquality", "lang": "de"})
_REQUIRED_STATION_FIELDS = (
    "station id",
    "station code",
    "station name",
    "station longitude",
    "station latitude",
)
_OPTIONAL_STATION_FIELDS = {
    "station city": "city",
    "network code": "network",
    "station setting name": "setting",
    "station type name": "station_type",
}


class UbaStationDiscovery:
    """Find active air-quality monitoring stations inside the city area."""

    def __init__(
        self,
        config: UbaAirQualityConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 45.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_uba_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("UBA discovery requires its own city with a declared area")
        area = city.area.search_envelope
        try:
            payload = self._fetcher(STATIONS_URL, self._timeout)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "UBA station list timed out")
        except (OSError, ValueError) as exc:
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"UBA station list request failed ({_reason(exc)})"
            )
        discovered_at = self._clock()
        try:
            document = json.loads(payload)
            indices = document["indices"]
            rows = document["data"]
            if not isinstance(indices, list) or not isinstance(rows, dict):
                raise ValueError("unexpected station list layout")
            if any(name not in indices for name in _REQUIRED_STATION_FIELDS):
                raise ValueError("station list lacks required fields")
        except (KeyError, TypeError, UnicodeError, ValueError):
            return self._unavailable(ProviderErrorCode.INVALID_RESPONSE, "invalid UBA station list")

        digest = sha256(payload).hexdigest()
        today = discovered_at.astimezone(CET).date()
        candidates: list[tuple[float, str, DiscoveredEntity]] = []
        seen: set[str] = set()
        for row in rows.values():
            if not isinstance(row, list) or len(row) != len(indices):
                continue
            record = dict(zip(indices, row, strict=True))
            entity = self._entity(record, today, digest, discovered_at)
            if entity is None or not area.contains(entity.location.point):
                continue
            key = entity.location.entity.entity_id
            if key in seen:
                continue
            seen.add(key)
            distance = round(distance_km(area.center, entity.location.point), 6)
            candidates.append((distance, key, entity))
        candidates.sort(key=lambda item: (item[0], item[1]))
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=discovered_at,
            entities=tuple(item[2] for item in candidates[: self.config.max_stations]),
        )

    def _entity(
        self, record: dict[str, object], today: date, digest: str, discovered_at: datetime
    ) -> DiscoveredEntity | None:
        """Map one station row; closed, incomplete or malformed rows are skipped."""

        station_id, code, name = (
            record.get("station id"),
            record.get("station code"),
            record.get("station name"),
        )
        if not isinstance(station_id, str | int) or isinstance(station_id, bool):
            return None
        station_id = str(station_id)
        if not fullmatch(r"\d{1,8}", station_id):
            return None
        if not isinstance(code, str) or not fullmatch(r"[A-Z]{4}\d{3}", code):
            return None
        if not isinstance(name, str) or not name.strip():
            return None
        active_to = record.get("station active to")
        if active_to not in (None, ""):
            try:
                if date.fromisoformat(str(active_to)[:10]) < today:
                    return None
            except ValueError:
                return None
        try:
            point = Wgs84Point(
                latitude=_coordinate(record.get("station latitude")),
                longitude=_coordinate(record.get("station longitude")),
            )
        except (TypeError, ValueError, ValidationError):
            return None

        attributes: dict[str, str | int | float | bool] = {
            "station_id": station_id,
            "station_code": code,
        }
        for field, key in _OPTIONAL_STATION_FIELDS.items():
            value = record.get(field)
            if isinstance(value, str) and value.strip():
                attributes[key] = value.strip()
        street = record.get("station street")
        if isinstance(street, str) and street.strip():
            number = record.get("station street nr")
            suffix = f" {number.strip()}" if isinstance(number, str) and number.strip() else ""
            attributes["street"] = street.strip() + suffix

        return DiscoveredEntity(
            location=EntityPointLocation(
                entity=EntityReference(
                    city_id=self.city_id,
                    entity_type=ENTITY_TYPE,
                    entity_id=f"uba_{code.lower()}",
                ),
                point=point,
                state_category=StateCategory.REFERENCE,
                asserted_at=discovered_at,
                evidence=(
                    EvidenceReference(
                        city_id=self.city_id,
                        source_id=self.source_id,
                        record_id=f"stations:{station_id}:{digest}",
                        retrieved_at=discovered_at,
                    ),
                ),
            ),
            label=name.strip(),
            attributes=attributes,
        )

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class UbaAirQualityProvider:
    """Read the hourly index and its pollutant concentrations for discovered stations.

    One request covers every station in Germany for the configured window; the
    provider keeps only the discovered stations. Per station and hour it emits
    `air_quality_index` (UBA class 0–4) and one concentration per pollutant
    that UBA used for the index.
    """

    def __init__(
        self,
        config: UbaAirQualityConfig,
        stations: Iterable[DiscoveredEntity],
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self.stations = tuple(stations)
        for station in self.stations:
            entity = station.location.entity
            if (
                entity.city_id != config.city_id
                or entity.entity_type != ENTITY_TYPE
                or any(item.source_id != config.source_id for item in station.location.evidence)
                or not isinstance(station.attributes.get("station_id"), str)
            ):
                raise ValueError(f"station '{entity.canonical_id}' does not belong to this binding")
        self._fetcher = fetcher or fetch_uba_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout

    @property
    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            city_id=self.config.city_id,
            source_id=self.config.source_id,
            capability_id=CAPABILITY,
            adapter_version="1.0.0",
        )

    def url(self, now: datetime) -> str:
        """Window of `history_hours` full CET hours ending with the current one.

        UBA addresses an hour by its end (`time_from=10` is 09:00–10:00).
        """

        end = now.astimezone(CET).replace(minute=0, second=0, microsecond=0)
        start = end - timedelta(hours=self.config.history_hours - 1)
        query = urlencode(
            {
                "date_from": start.date().isoformat(),
                "time_from": str(start.hour + 1),
                "date_to": end.date().isoformat(),
                "time_to": str(end.hour + 1),
                "lang": "de",
            }
        )
        return f"{UBA_BASE_URL}/airquality/json?{query}"

    def read(self) -> ProviderResult:
        if not self.stations:
            return _unavailable(ProviderErrorCode.INVALID_RESPONSE, "no stations discovered")
        try:
            payload = self._fetcher(self.url(self._clock()), self._timeout)
        except TimeoutError:
            return _unavailable(ProviderErrorCode.TIMEOUT, "UBA air-quality request timed out")
        except (OSError, ValueError) as exc:
            return _unavailable(
                ProviderErrorCode.UPSTREAM, f"UBA air-quality request failed ({_reason(exc)})"
            )
        received_at = self._clock()
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            return _unavailable(ProviderErrorCode.UNKNOWN, "provider clock is not timezone-aware")
        try:
            document = json.loads(payload)
            if not isinstance(document, dict) or not _layout_ok(document.get("indices")):
                raise ValueError("unexpected air-quality layout")
            data = document.get("data")
            if not isinstance(data, dict):
                raise ValueError("air-quality data is not an object")
        except (UnicodeError, ValueError):
            return _unavailable(
                ProviderErrorCode.INVALID_RESPONSE, "invalid UBA air-quality response"
            )

        observations: list[Observation] = []
        invalid = 0
        silent = 0
        stale = False
        for station in self.stations:
            series = data.get(cast(str, station.attributes["station_id"]))
            parsed, skipped = self._parse(station, series, received_at)
            invalid += skipped
            if not parsed:
                silent += 1
                continue
            latest = max(item.observed_at for item in parsed)
            if received_at - latest > timedelta(minutes=self.config.freshness_minutes):
                stale = True
            observations.extend(parsed)

        if not observations:
            return _unavailable(
                ProviderErrorCode.INVALID_RESPONSE if invalid else ProviderErrorCode.UPSTREAM,
                f"none of {len(self.stations)} stations reported air quality in the window",
            )
        problems: list[SourceProblem] = []
        if silent:
            problems.append(
                SourceProblem(
                    kind="entities_silent",
                    message=f"{silent} of {len(self.stations)} stations reported nothing",
                    count=silent,
                    total=len(self.stations),
                    subject="air_quality_station",
                )
            )
        if invalid:
            problems.append(
                SourceProblem(
                    kind="invalid_values",
                    message=f"ignored {invalid} invalid value(s)",
                    count=invalid,
                )
            )
        freshness = Freshness.STALE if stale else Freshness.FRESH
        if problems:
            return ProviderResult(
                availability=Availability.DEGRADED,
                freshness=freshness,
                observations=tuple(observations),
                error=ProviderError(
                    code=(
                        ProviderErrorCode.UPSTREAM if silent else ProviderErrorCode.INVALID_RESPONSE
                    ),
                    message="; ".join(p.message for p in problems),
                    problems=tuple(problems),
                ),
            )
        return ProviderResult(
            availability=Availability.AVAILABLE,
            freshness=freshness,
            observations=tuple(observations),
        )

    def _parse(
        self, station: DiscoveredEntity, series: object, received_at: datetime
    ) -> tuple[list[Observation], int]:
        if not isinstance(series, dict):
            return [], 0
        result: list[Observation] = []
        invalid = 0
        for row in series.values():
            try:
                if not isinstance(row, list) or len(row) < 3 or not isinstance(row[0], str):
                    raise ValueError("row is not [date end, index, incomplete, ...]")
                observed_at = parse_cet(row[0])
                if observed_at > received_at:
                    raise ValueError("measurement time lies after receipt")
            except ValueError:
                invalid += 1
                continue
            index, incomplete = row[1], row[2]
            if index is not None:
                if (
                    isinstance(index, bool)
                    or not isinstance(index, int)
                    or index not in INDEX_CLASSES
                ):
                    invalid += 1
                else:
                    result.append(
                        self._observation(
                            station,
                            INDEX_QUANTITY,
                            Decimal(index),
                            INDEX_UNIT,
                            observed_at,
                            received_at,
                            quality="incomplete" if incomplete in (1, "1", True) else "complete",
                        )
                    )
            for component in row[3:]:
                try:
                    if not isinstance(component, list) or len(component) < 2:
                        raise ValueError("component is not [id, value, ...]")
                    quantity = (
                        COMPONENTS.get(component[0]) if isinstance(component[0], int) else None
                    )
                    if quantity is None or component[1] is None:
                        continue
                    value = _decimal(component[1])
                    if value < 0:
                        raise ValueError("negative concentration")
                except (InvalidOperation, TypeError, ValueError):
                    invalid += 1
                    continue
                result.append(
                    self._observation(
                        station, quantity, value, CONCENTRATION_UNIT, observed_at, received_at
                    )
                )
        result.sort(key=lambda item: (item.observed_at, item.quantity_id))
        return result, invalid

    def _observation(
        self,
        station: DiscoveredEntity,
        quantity: str,
        value: Decimal,
        unit: str,
        observed_at: datetime,
        received_at: datetime,
        *,
        quality: str | None = None,
    ) -> Observation:
        return Observation(
            city_id=self.config.city_id,
            source_id=self.config.source_id,
            capability_id=CAPABILITY,
            entity=station.location.entity,
            quantity_id=quantity,
            value=value,
            unit=unit,
            observed_at=observed_at,
            received_at=received_at,
            quality_scheme=COMPLETENESS_SCHEME if quality else None,
            quality_code=quality,
        )


def parse_cet(text: str) -> datetime:
    """`YYYY-MM-DD HH:MM:SS` in CET; UBA writes midnight at the end of a day as 24:00:00."""

    match = fullmatch(r"(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2}):(\d{2})", text)
    if match is None:
        raise ValueError(f"unexpected UBA timestamp {text!r}")
    day = date.fromisoformat(match.group(1))
    hour, minute, second = (int(match.group(i)) for i in (2, 3, 4))
    extra = timedelta()
    if hour == 24 and minute == 0 and second == 0:
        hour, extra = 0, timedelta(days=1)
    return (
        datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=CET) + extra
    ).astimezone(UTC)


def _layout_ok(indices: object) -> bool:
    """Rows are still [date end, total index, incomplete, [component, value, index, …], …]."""

    labels: list[str] = []
    lists: list[list[object]] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            labels.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            lists.append(node)
            for value in node:
                walk(value)

    walk(indices)
    return (
        "total index" in labels
        and "data incomplete" in labels
        and any(item[:3] == ["component id", "value", "index"] for item in lists)
    )


def _reason(exc: Exception) -> str:
    """Short, payload-free cause for diagnostics, e.g. `HTTP 429` or `URLError`."""

    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return f"HTTP {code}"
    return type(exc).__name__


def _decimal(raw: object) -> Decimal:
    if isinstance(raw, bool) or not isinstance(raw, int | float | str):
        raise TypeError("value is not numeric")
    value = Decimal(str(raw).strip())
    if not value.is_finite():
        raise ValueError("non-finite value")
    return value


def _coordinate(raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float | str):
        raise TypeError("coordinate is not numeric")
    return float(raw)


def _unavailable(code: ProviderErrorCode, message: str) -> ProviderResult:
    return ProviderResult(
        availability=Availability.UNAVAILABLE,
        freshness=Freshness.UNKNOWN,
        error=ProviderError(code=code, message=message),
    )


# Statuses the API has been seen to answer briefly under load; worth one more try.
TRANSIENT_STATUS = frozenset({410, 429, 500, 502, 503, 504})
RETRY_DELAYS = (3.0, 10.0, 30.0)


def fetch_uba_json(url: str, timeout: float) -> bytes:
    """Fetch a bounded JSON document from the fixed UBA air-data API base.

    Transient statuses are retried three times. Sharing one answer between
    the cities of a build is the twin build's job (`SharedFetcher`).
    """

    if not url.startswith(f"{UBA_BASE_URL}/"):
        raise ValueError("refusing to fetch outside the UBA air-data API")
    for delay in RETRY_DELAYS:
        try:
            payload = _get(url, timeout)
            break
        except HTTPError as exc:
            if exc.code not in TRANSIENT_STATUS:
                raise
            sleep(delay)
    else:
        payload = _get(url, timeout)
    return payload


def _get(url: str, timeout: float) -> bytes:
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "urbanium (+github.com/nfloser)"}
    )
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed API base
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("UBA response exceeds size limit")
    return payload

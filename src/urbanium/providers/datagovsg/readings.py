"""Station readings from Singapore's data.gov.sg real-time API (NEA weather stations).

The v2 real-time endpoints for rainfall, air temperature, relative humidity and
wind share one shape: `data.stations` (id, name, location) and `data.readings`
(blocks with a `timestamp` and one value per station). Asked with `date=` they
return the newest page of that day's blocks, newest first, which serves as the
recent series. No API key is needed; data.gov.sg rate-limits anonymous use.

Rainfall comes as 5-minute totals. To keep one meaning of `precipitation`
across cities (10-minute sums, as DWD publishes them), two consecutive totals
are added into the 10-minute sum ending at the later one; when either half is
missing there is no value, never a guess.
"""

import json
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator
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

DATAGOVSG_BASE_URL = "https://api-open.data.gov.sg/v2/real-time/api"
MAX_RESPONSE_BYTES = 10_000_000
SINGAPORE = ZoneInfo("Asia/Singapore")
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class DataGovSgConfigurationError(ValueError):
    """Raised when a data.gov.sg binding cannot be loaded."""


class DataGovSgConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    capability_id: Identifier
    endpoint: HttpUrl
    quantity_id: Identifier
    # Canonical unit written on observations (e.g. mm, Cel, %).
    unit: str = Field(min_length=1, max_length=16)
    entity_type: Identifier
    entity_prefix: Identifier
    # `sum_to_10min` adds two 5-minute totals into the 10-minute total ending at the later one.
    aggregation: Literal["none", "sum_to_10min"] = "none"
    freshness_minutes: int = Field(default=20, ge=1, le=240)
    # A day page with fewer blocks than this also reads the newest page of the day before.
    min_blocks: int = Field(default=13, ge=1, le=288)

    @field_validator("endpoint")
    @classmethod
    def require_datagovsg(cls, value: HttpUrl) -> HttpUrl:
        if not str(value).startswith(f"{DATAGOVSG_BASE_URL}/") or value.query:
            raise ValueError(f"endpoint must be below {DATAGOVSG_BASE_URL}/ without query")
        return value


def load_datagovsg_config(path: Path) -> DataGovSgConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise DataGovSgConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise DataGovSgConfigurationError(f"{path} must contain a mapping")
    try:
        return DataGovSgConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise DataGovSgConfigurationError(f"invalid data.gov.sg config {path}: {details}") from exc


def day_url(config: DataGovSgConfig, day: str) -> str:
    return f"{config.endpoint}?{urlencode({'date': day})}"


@dataclass
class ReadingsRead:
    received_at: datetime
    # station id -> timestamp -> value as published
    values: dict[str, dict[datetime, Decimal]] = field(default_factory=lambda: defaultdict(dict))
    invalid: int = 0
    digest: str = ""


class DataGovSgStationDiscovery:
    """Stations listed in the response that lie in the city's search envelope."""

    def __init__(
        self,
        config: DataGovSgConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_datagovsg_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.read: ReadingsRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("data.gov.sg discovery requires its own city with a declared area")
        self.read = None
        today = self._clock().astimezone(SINGAPORE).date()
        documents: list[bytes] = []
        try:
            documents.append(self._fetcher(day_url(self.config, today.isoformat()), self._timeout))
            if _block_count(documents[0]) < self.config.min_blocks:
                yesterday = (today - timedelta(days=1)).isoformat()
                try:
                    documents.append(self._fetcher(day_url(self.config, yesterday), self._timeout))
                except (OSError, ValueError):
                    pass  # the newest blocks of today are still usable
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "data.gov.sg timed out")
        except (OSError, UnicodeError, ValueError) as exc:
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"data.gov.sg unavailable ({_reason(exc)})"
            )
        received_at = self._clock()
        read = ReadingsRead(
            received_at=received_at,
            digest=sha256(b"".join(documents)).hexdigest()[:16],
        )
        stations: dict[str, tuple[str, Wgs84Point]] = {}
        for payload in documents:
            try:
                _parse(payload, read, stations)
            except (UnicodeError, ValueError):
                return self._unavailable(
                    ProviderErrorCode.INVALID_RESPONSE, "data.gov.sg answer is not readable"
                )
        envelope = city.area.search_envelope
        entities = [
            self._entity(station_id, name, point, read.digest, received_at)
            for station_id, (name, point) in sorted(stations.items())
            if envelope.contains(point)
        ]
        self.read = read
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=received_at,
            entities=tuple(entities),
        )

    def _entity(
        self, station_id: str, name: str, point: Wgs84Point, digest: str, at: datetime
    ) -> DiscoveredEntity:
        return DiscoveredEntity(
            location=EntityPointLocation(
                entity=EntityReference(
                    city_id=self.city_id,
                    entity_type=self.config.entity_type,
                    entity_id=f"{self.config.entity_prefix}_{_slug(station_id)}",
                ),
                point=point,
                state_category=StateCategory.REFERENCE,
                asserted_at=at,
                evidence=(
                    EvidenceReference(
                        city_id=self.city_id,
                        source_id=self.source_id,
                        record_id=f"{self.config.endpoint}:station:{station_id}:{digest}",
                        retrieved_at=at,
                    ),
                ),
            ),
            label=name,
            attributes={"station_id": station_id, "network": "NEA"},
        )

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class DataGovSgReadingsProvider:
    """The readings of the discovery's response, as published or as 10-minute sums."""

    def __init__(
        self, discovery: DataGovSgStationDiscovery, stations: tuple[DiscoveredEntity, ...]
    ) -> None:
        self._discovery = discovery
        self.stations = stations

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
                    code=ProviderErrorCode.UPSTREAM, message="data.gov.sg readings unavailable"
                ),
            )
        observations: list[Observation] = []
        silent = 0
        for station in self.stations:
            series = read.values.get(str(station.attributes["station_id"]), {})
            if config.aggregation == "sum_to_10min":
                series = _ten_minute_sums(series)
            if not series:
                silent += 1
                continue
            for moment, value in sorted(series.items()):
                if moment > read.received_at:
                    continue
                observations.append(
                    Observation(
                        city_id=config.city_id,
                        source_id=config.source_id,
                        capability_id=config.capability_id,
                        entity=station.location.entity,
                        quantity_id=config.quantity_id,
                        value=value,
                        unit=config.unit,
                        observed_at=moment,
                        received_at=read.received_at,
                    )
                )
        newest = max((item.observed_at for item in observations), default=None)
        freshness = (
            Freshness.UNKNOWN
            if newest is None
            else Freshness.FRESH
            if read.received_at - newest <= timedelta(minutes=config.freshness_minutes)
            else Freshness.STALE
        )
        problems: list[SourceProblem] = []
        if silent:
            problems.append(
                SourceProblem(
                    kind="entities_silent",
                    message=f"{silent} of {len(self.stations)} stations returned no values",
                    count=silent,
                    total=len(self.stations),
                    subject="station",
                )
            )
        if read.invalid:
            problems.append(
                SourceProblem(
                    kind="invalid_values",
                    message=f"ignored {read.invalid} invalid readings",
                    count=read.invalid,
                )
            )
        if not observations and self.stations:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(
                    code=ProviderErrorCode.UPSTREAM,
                    message="; ".join(p.message for p in problems) or "no readings",
                    problems=tuple(problems),
                ),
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


def _document(payload: bytes) -> dict[str, object]:
    document = json.loads(payload)
    if not isinstance(document, dict) or document.get("code") not in (0, None):
        raise ValueError("data.gov.sg reported an error")
    data = document.get("data")
    if not isinstance(data, dict):
        raise ValueError("no data member")
    return data


def _block_count(payload: bytes) -> int:
    try:
        readings = _document(payload).get("readings")
    except (UnicodeError, ValueError):
        return 0
    return len(readings) if isinstance(readings, list) else 0


def _parse(payload: bytes, read: ReadingsRead, stations: dict[str, tuple[str, Wgs84Point]]) -> None:
    data = _document(payload)
    for raw in _items(data.get("stations")):
        if not isinstance(raw, dict):
            continue
        station_id, name, location = raw.get("id"), raw.get("name"), raw.get("location")
        if not isinstance(station_id, str) or not isinstance(location, dict):
            continue
        try:
            point = Wgs84Point(
                latitude=float(location["latitude"]), longitude=float(location["longitude"])
            )
        except (KeyError, TypeError, ValueError, ValidationError):
            continue
        label = name.strip()[:120] if isinstance(name, str) and name.strip() else station_id
        stations.setdefault(station_id, (label, point))
    for block in _items(data.get("readings")):
        if not isinstance(block, dict):
            continue
        moment = _timestamp(block.get("timestamp"))
        values = block.get("data")
        if moment is None or not isinstance(values, list):
            read.invalid += 1
            continue
        for item in values:
            station_id = item.get("stationId") if isinstance(item, dict) else None
            raw_value = item.get("value") if isinstance(item, dict) else None
            if not isinstance(station_id, str) or isinstance(raw_value, bool):
                read.invalid += 1
                continue
            try:
                value = Decimal(str(raw_value))
            except InvalidOperation:
                read.invalid += 1
                continue
            if not value.is_finite():
                read.invalid += 1
                continue
            read.values[station_id][moment] = value


def _items(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _ten_minute_sums(series: dict[datetime, Decimal]) -> dict[datetime, Decimal]:
    """10-minute totals ending at :x0, each from the totals at :x5 before and :x0."""

    sums: dict[datetime, Decimal] = {}
    for moment, value in series.items():
        if moment.minute % 10 or moment.second:
            continue
        first = series.get(moment - timedelta(minutes=5))
        if first is not None:
            sums[moment] = first + value
    return sums


def _timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo else None


def _slug(text: str) -> str:
    out = "".join(ch if ch.isascii() and ch.isalnum() else "_" for ch in text.lower())
    return "_".join(part for part in out.split("_") if part)


def _reason(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if isinstance(code, int) else type(exc).__name__


def fetch_datagovsg_json(url: str, timeout: float) -> bytes:
    """Bounded GET below the fixed data.gov.sg real-time API."""

    if not url.startswith(f"{DATAGOVSG_BASE_URL}/"):
        raise ValueError("refusing to fetch outside the data.gov.sg real-time API")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "urbanium"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed API base
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("data.gov.sg response exceeds size limit")
    return payload

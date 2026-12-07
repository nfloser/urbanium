"""Air temperature from U.S. National Weather Service station observations (api.weather.gov).

Discovery asks NWS for the observation stations nearest to the centre of the
city's search envelope and keeps those inside it. Each station's
observations of the last hours are read as published (degrees Celsius, mostly
hourly METAR reports, with specials in between). Values that NWS quality
control marks as rejected (`X`) are dropped and counted. NWS asks every client
to identify itself in the User-Agent header.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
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

NWS_BASE_URL = "https://api.weather.gov"
USER_AGENT = "urbanium (https://github.com/nfloser/urbanium)"
MAX_RESPONSE_BYTES = 10_000_000
CAPABILITY = "weather"
QUANTITY = "air_temperature"
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class NwsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    hours: int = Field(default=7, ge=1, le=48)
    max_stations: int = Field(default=10, ge=1, le=50)
    freshness_minutes: int = Field(default=90, ge=1, le=1440)


def load_nws_config(path: Path) -> NwsConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise ValueError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a mapping")
    try:
        return NwsConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise ValueError(f"invalid NWS config {path}: {details}") from exc


def stations_url(city: CityDefinition) -> str:
    assert city.area is not None
    centre = city.area.center
    return f"{NWS_BASE_URL}/points/{centre.latitude:.4f},{centre.longitude:.4f}/stations"


def observations_url(station: str, start: datetime, end: datetime | None = None) -> str:
    def stamp(moment: datetime) -> str:
        return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    query = {"start": stamp(start)} | ({"end": stamp(end)} if end is not None else {})
    return f"{NWS_BASE_URL}/stations/{quote(station)}/observations?{urlencode(query)}"


class NwsRead(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    received_at: datetime
    by_station: dict[str, list[tuple[datetime, Decimal]]]
    failed: int
    rejected: int


class NwsStationDiscovery:
    def __init__(
        self,
        config: NwsConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_nws_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.read: NwsRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("NWS discovery requires its own city with a declared area")
        self.read = None
        try:
            payload = self._fetcher(stations_url(city), self._timeout)
            stations = _stations(payload)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "NWS stations timed out")
        except (OSError, UnicodeError, ValueError) as exc:
            code = getattr(exc, "code", None)
            reason = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"NWS stations unavailable ({reason})"
            )
        discovered_at = self._clock()
        digest = sha256(payload).hexdigest()[:16]
        envelope = city.area.search_envelope
        kept = [item for item in stations if envelope.contains(item[2])][: self.config.max_stations]

        start = discovered_at - timedelta(hours=self.config.hours)
        by_station: dict[str, list[tuple[datetime, Decimal]]] = {}
        failed = rejected = 0
        for station_id, _, _ in kept:
            try:
                values, dropped = _observations(
                    self._fetcher(observations_url(station_id, start), self._timeout)
                )
            except (OSError, UnicodeError, ValueError):
                failed += 1
                continue
            rejected += dropped
            by_station[station_id] = values
        self.read = NwsRead(
            received_at=self._clock(), by_station=by_station, failed=failed, rejected=rejected
        )
        entities = [
            DiscoveredEntity(
                location=EntityPointLocation(
                    entity=EntityReference(
                        city_id=self.city_id,
                        entity_type="weather_station",
                        entity_id=f"nws_{station_id.lower()}",
                    ),
                    point=point,
                    state_category=StateCategory.REFERENCE,
                    asserted_at=discovered_at,
                    evidence=(
                        EvidenceReference(
                            city_id=self.city_id,
                            source_id=self.source_id,
                            record_id=f"nws:station:{station_id}:{digest}",
                            retrieved_at=discovered_at,
                        ),
                    ),
                ),
                label=name,
                attributes={"station_id": station_id, "network": "NWS"},
            )
            for station_id, name, point in kept
        ]
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=discovered_at,
            entities=tuple(entities),
        )

    def read_period(
        self,
        city: CityDefinition,
        stations: tuple[DiscoveredEntity, ...],
        start: datetime,
        end: datetime,
    ) -> ProviderResult:
        """Observations of the given stations between two instants (NWS keeps about a week)."""

        by_station: dict[str, list[tuple[datetime, Decimal]]] = {}
        failed = rejected = 0
        for station in stations:
            station_id = str(station.attributes["station_id"])
            try:
                values, dropped = _observations(
                    self._fetcher(observations_url(station_id, start, end), self._timeout)
                )
            except (OSError, UnicodeError, ValueError):
                failed += 1
                continue
            rejected += dropped
            by_station[station_id] = values
        read = NwsRead(
            received_at=self._clock(), by_station=by_station, failed=failed, rejected=rejected
        )
        return _result(self.config, read, stations, check_freshness=False)

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class NwsTemperatureProvider:
    def __init__(self, discovery: NwsStationDiscovery, stations: tuple[DiscoveredEntity, ...]):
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
        read = self._discovery.read
        if read is None:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(code=ProviderErrorCode.UPSTREAM, message="NWS unavailable"),
            )
        return _result(self._discovery.config, read, self.stations, check_freshness=True)


def _result(
    config: NwsConfig,
    read: NwsRead,
    stations: tuple[DiscoveredEntity, ...],
    *,
    check_freshness: bool,
) -> ProviderResult:
    observations: list[Observation] = []
    silent = 0
    for station in stations:
        values = read.by_station.get(str(station.attributes["station_id"]), [])
        values = [(moment, value) for moment, value in values if moment <= read.received_at]
        if not values:
            silent += 1
        observations += [
            Observation(
                city_id=config.city_id,
                source_id=config.source_id,
                capability_id=CAPABILITY,
                entity=station.location.entity,
                quantity_id=QUANTITY,
                value=value,
                unit="Cel",
                observed_at=moment,
                received_at=read.received_at,
            )
            for moment, value in values
        ]
    newest = max((o.observed_at for o in observations), default=None)
    freshness = (
        Freshness.UNKNOWN
        if newest is None
        else Freshness.FRESH
        if not check_freshness
        or read.received_at - newest <= timedelta(minutes=config.freshness_minutes)
        else Freshness.STALE
    )
    problems: list[SourceProblem] = []
    if silent:
        problems.append(
            SourceProblem(
                kind="entities_silent",
                message=f"{silent} of {len(stations)} stations returned no air temperature",
                count=silent,
                total=len(stations),
                subject="weather_station",
            )
        )
    if read.rejected:
        problems.append(
            SourceProblem(
                kind="values_dropped",
                message=f"dropped {read.rejected} values rejected by NWS quality control",
                count=read.rejected,
                subject="rejected_by_quality_control",
            )
        )
    if not observations and stations:
        return ProviderResult(
            availability=Availability.UNAVAILABLE,
            freshness=Freshness.UNKNOWN,
            error=ProviderError.of(ProviderErrorCode.UPSTREAM, problems),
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


def _stations(payload: bytes) -> list[tuple[str, str, Wgs84Point]]:
    document = json.loads(payload)
    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list):
        raise ValueError("not an NWS station collection")
    found: list[tuple[str, str, Wgs84Point]] = []
    for feature in features:
        try:
            properties = feature["properties"]
            station_id = str(properties["stationIdentifier"])
            name = " ".join(str(properties.get("name") or station_id).split())[:120]
            lon, lat = feature["geometry"]["coordinates"][:2]
            point = Wgs84Point(latitude=float(lat), longitude=float(lon))
        except (KeyError, TypeError, ValueError, ValidationError):
            continue
        if station_id.isalnum():
            found.append((station_id, name, point))
    return found


def _observations(payload: bytes) -> tuple[list[tuple[datetime, Decimal]], int]:
    document = json.loads(payload)
    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list):
        raise ValueError("not an NWS observation collection")
    values: dict[datetime, Decimal] = {}
    rejected = 0
    for feature in features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict):
            continue
        temperature = properties.get("temperature")
        if not isinstance(temperature, dict) or temperature.get("value") is None:
            continue
        if temperature.get("qualityControl") == "X":
            rejected += 1
            continue
        if not str(temperature.get("unitCode", "")).endswith("degC"):
            continue
        try:
            moment = datetime.fromisoformat(str(properties["timestamp"]))
            value = Decimal(str(temperature["value"])).quantize(Decimal("0.1"))
        except (KeyError, ValueError, InvalidOperation):
            continue
        if moment.tzinfo is None or not value.is_finite():
            continue
        values[moment.astimezone(UTC)] = value
    return sorted(values.items()), rejected


def fetch_nws_json(url: str, timeout: float) -> bytes:
    """Bounded GET against api.weather.gov with the User-Agent NWS asks for."""

    if not url.startswith(f"{NWS_BASE_URL}/"):
        raise ValueError("refusing to fetch outside api.weather.gov")
    request = Request(url, headers={"Accept": "application/geo+json", "User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed endpoint
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("NWS response exceeds size limit")
    return payload

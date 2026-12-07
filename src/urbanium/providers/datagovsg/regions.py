"""Regional readings from data.gov.sg (NEA's PSI and pollutant concentrations).

NEA does not publish air quality per station but for five regions of
Singapore (north, south, east, west, central) plus a national value. The
`psi` endpoint gives, per hour, the 24-hour PSI and the concentrations and
sub-indices behind it, each as a mapping from region to value, together with
a label location per region. A region is placed at that label location, which
says where to draw it, not where anything was measured.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from typing import Literal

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
from urbanium.providers.datagovsg.readings import (
    DATAGOVSG_BASE_URL,
    SINGAPORE,
    fetch_datagovsg_json,
)

FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class RegionReading(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Key under `readings` in the answer, e.g. psi_twenty_four_hourly.
    key: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    quantity_id: Identifier
    unit: str = Field(min_length=1, max_length=16)


class DataGovSgRegionsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    capability_id: Identifier
    endpoint: HttpUrl
    entity_type: Identifier
    # The first reading is the entity's value; the others are companions.
    readings: tuple[RegionReading, ...] = Field(min_length=1)
    freshness_minutes: int = Field(default=90, ge=1, le=1440)

    @field_validator("endpoint")
    @classmethod
    def require_datagovsg(cls, value: HttpUrl) -> HttpUrl:
        if not str(value).startswith(f"{DATAGOVSG_BASE_URL}/") or value.query:
            raise ValueError(f"endpoint must be below {DATAGOVSG_BASE_URL}/ without query")
        return value


def load_datagovsg_regions_config(path: Path) -> DataGovSgRegionsConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise ValueError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a mapping")
    try:
        return DataGovSgRegionsConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise ValueError(f"invalid data.gov.sg regions config {path}: {details}") from exc


class RegionsRead(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    received_at: datetime
    # (region, key) -> [(time, value)]
    values: dict[str, list[tuple[datetime, Decimal]]]
    national: dict[str, list[tuple[datetime, Decimal]]]
    invalid: int


class DataGovSgRegionDiscovery:
    """The regions named in the answer whose label location lies in the search envelope."""

    def __init__(
        self,
        config: DataGovSgRegionsConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_datagovsg_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.read: RegionsRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("region discovery requires its own city with a declared area")
        self.read = None
        today = self._clock().astimezone(SINGAPORE).date().isoformat()
        url = f"{self.config.endpoint}?date={today}"
        try:
            payload = self._fetcher(url, self._timeout)
            regions, read = self._parse(payload)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "data.gov.sg timed out")
        except (OSError, UnicodeError, ValueError) as exc:
            reason = getattr(exc, "code", None)
            text = f"HTTP {reason}" if isinstance(reason, int) else type(exc).__name__
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"data.gov.sg unavailable ({text})"
            )
        digest = sha256(payload).hexdigest()[:16]
        envelope = city.area.search_envelope
        entities = []
        for name, point in sorted(regions.items()):
            if not envelope.contains(point):
                continue
            entities.append(
                DiscoveredEntity(
                    location=EntityPointLocation(
                        entity=EntityReference(
                            city_id=self.city_id,
                            entity_type=self.config.entity_type,
                            entity_id=f"nea_region_{name}",
                        ),
                        point=point,
                        state_category=StateCategory.REFERENCE,
                        asserted_at=read.received_at,
                        evidence=(
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"{self.config.endpoint}:region:{name}:{digest}",
                                retrieved_at=read.received_at,
                            ),
                        ),
                    ),
                    label=f"{name.title()} region",
                    attributes={"region": name, "position": "label_location"},
                )
            )
        self.read = read
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=read.received_at,
            entities=tuple(entities),
        )

    def _parse(self, payload: bytes) -> tuple[dict[str, Wgs84Point], RegionsRead]:
        document = json.loads(payload)
        data = document.get("data") if isinstance(document, dict) else None
        if not isinstance(data, dict) or document.get("code") not in (0, None):
            raise ValueError("not a data.gov.sg answer")
        regions: dict[str, Wgs84Point] = {}
        for item in data.get("regionMetadata") or []:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                continue
            location = item.get("labelLocation")
            if not isinstance(location, dict):
                continue
            try:
                regions[item["name"]] = Wgs84Point(
                    latitude=float(location["latitude"]), longitude=float(location["longitude"])
                )
            except (KeyError, TypeError, ValueError, ValidationError):
                continue
        values: dict[str, list[tuple[datetime, Decimal]]] = {}
        national: dict[str, list[tuple[datetime, Decimal]]] = {}
        invalid = 0
        keys = {reading.key for reading in self.config.readings}
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                invalid += 1
                continue
            moment = _timestamp(item.get("timestamp"))
            readings = item.get("readings")
            if moment is None or not isinstance(readings, dict):
                invalid += 1
                continue
            for key in keys:
                by_region = readings.get(key)
                if not isinstance(by_region, dict):
                    continue
                for region, raw in by_region.items():
                    try:
                        value = Decimal(str(raw))
                    except InvalidOperation:
                        invalid += 1
                        continue
                    if isinstance(raw, bool) or not value.is_finite():
                        invalid += 1
                        continue
                    target = national if region == "national" else values
                    target.setdefault(f"{region}|{key}", []).append((moment, value))
        return regions, RegionsRead(
            received_at=self._clock(), values=values, national=national, invalid=invalid
        )

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class DataGovSgRegionProvider:
    def __init__(
        self, discovery: DataGovSgRegionDiscovery, regions: tuple[DiscoveredEntity, ...]
    ) -> None:
        self._discovery = discovery
        self.regions = regions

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
                    code=ProviderErrorCode.UPSTREAM, message="data.gov.sg regions unavailable"
                ),
            )

        def observations_for(
            entity: EntityReference, series: dict[str, list[tuple[datetime, Decimal]]], region: str
        ) -> list[Observation]:
            found = []
            for reading in config.readings:
                for moment, value in series.get(f"{region}|{reading.key}", []):
                    if moment > read.received_at:
                        continue
                    found.append(
                        Observation(
                            city_id=config.city_id,
                            source_id=config.source_id,
                            capability_id=config.capability_id,
                            entity=entity,
                            quantity_id=reading.quantity_id,
                            value=value,
                            unit=reading.unit,
                            observed_at=moment,
                            received_at=read.received_at,
                        )
                    )
            return found

        observations: list[Observation] = []
        silent = 0
        for region in self.regions:
            found = observations_for(
                region.location.entity, read.values, str(region.attributes["region"])
            )
            silent += not found
            observations += found
        country = EntityReference(
            city_id=config.city_id, entity_type="region_network", entity_id=config.source_id
        )
        # Only the newest national value per reading: it describes the source as a whole.
        for reading in config.readings:
            series = read.national.get(f"national|{reading.key}", [])
            if series:
                moment, value = max(series)
                observations.append(
                    Observation(
                        city_id=config.city_id,
                        source_id=config.source_id,
                        capability_id=config.capability_id,
                        entity=country,
                        quantity_id=f"national_{reading.quantity_id}",
                        value=value,
                        unit=reading.unit,
                        observed_at=min(moment, read.received_at),
                        received_at=read.received_at,
                    )
                )
        newest = max((o.observed_at for o in observations), default=None)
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
                    message=f"{silent} of {len(self.regions)} regions returned no values",
                    count=silent,
                    total=len(self.regions),
                    subject="air_quality_region",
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
        if not observations:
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


def _timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return value.astimezone(UTC) if value.tzinfo else None

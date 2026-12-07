"""Gage height from the USGS Instantaneous Values service, for every active site in an area.

One request asks for all active sites inside the city's search envelope that
publish gage height (parameter 00065) over the last hours. USGS publishes feet
above each gage's own datum; Urbanium converts to centimetres (exactly 30.48
cm per foot) so `water_level` means the same unit everywhere, and keeps the
published unit as an attribute. Values are provisional as USGS says; the
no-data sentinel and values flagged as equipment malfunction are dropped,
never replaced.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from typing import Literal, cast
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
from urbanium.core.spatial import EntityPointLocation, Wgs84Point

USGS_IV_URL = "https://waterservices.usgs.gov/nwis/iv/"
GAGE_HEIGHT = "00065"
CM_PER_FOOT = Decimal("30.48")
MAX_RESPONSE_BYTES = 20_000_000
CAPABILITY = "river_level"
QUANTITY = "water_level"
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class UsgsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    hours: int = Field(default=7, ge=1, le=48)
    freshness_minutes: int = Field(default=60, ge=1, le=1440)
    max_sites: int = Field(default=60, ge=1, le=500)


def load_usgs_config(path: Path) -> UsgsConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise ValueError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a mapping")
    try:
        return UsgsConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise ValueError(f"invalid USGS config {path}: {details}") from exc


def area_url(
    city: CityDefinition, hours: int, *, period: tuple[datetime, datetime] | None = None
) -> str:
    assert city.area is not None
    envelope = city.area.search_envelope
    box = ",".join(
        f"{value:.4f}" for value in (envelope.west, envelope.south, envelope.east, envelope.north)
    )
    window: dict[str, str] = {"period": f"PT{hours}H"}
    if period is not None:
        window = {
            "startDT": period[0].astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ"),
            "endDT": period[1].astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ"),
        }
    query = urlencode(
        {
            "format": "json",
            "bBox": box,
            "parameterCd": GAGE_HEIGHT,
            "siteStatus": "active",
            **window,
        },
        safe=",:",
    )
    return f"{USGS_IV_URL}?{query}"


class SiteSeries(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    values: list[tuple[datetime, Decimal]]
    dropped: int


class UsgsRead(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    received_at: datetime
    by_site: dict[str, SiteSeries]


class UsgsSiteDiscovery:
    def __init__(
        self,
        config: UsgsConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_usgs_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self.read: UsgsRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("USGS discovery requires its own city with a declared area")
        self.read = None
        try:
            payload = self._fetcher(area_url(city, self.config.hours), self._timeout)
            series = _series(payload)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "USGS timed out")
        except (OSError, UnicodeError, ValueError) as exc:
            code = getattr(exc, "code", None)
            reason = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
            return self._unavailable(ProviderErrorCode.UPSTREAM, f"USGS unavailable ({reason})")
        received_at = self._clock()
        digest = sha256(payload).hexdigest()[:16]
        envelope = city.area.search_envelope
        entities: list[DiscoveredEntity] = []
        by_site: dict[str, SiteSeries] = {}
        for site in sorted(series, key=lambda item: item["code"]):
            point = site["point"]
            if not envelope.contains(point) or len(entities) >= self.config.max_sites:
                continue
            code = site["code"]
            by_site[code] = SiteSeries(values=site["values"], dropped=site["dropped"])
            entities.append(
                DiscoveredEntity(
                    location=EntityPointLocation(
                        entity=EntityReference(
                            city_id=self.city_id,
                            entity_type="river_gauge",
                            entity_id=f"usgs_{code}",
                        ),
                        point=point,
                        state_category=StateCategory.REFERENCE,
                        asserted_at=received_at,
                        evidence=(
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"usgs:{code}:{GAGE_HEIGHT}:{digest}",
                                retrieved_at=received_at,
                            ),
                        ),
                    ),
                    label=site["name"],
                    attributes={
                        "site_number": code,
                        "agency": "USGS",
                        "published_unit": "ft",
                        "datum": "gage datum",
                    },
                )
            )
        self.read = UsgsRead(received_at=received_at, by_site=by_site)
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=received_at,
            entities=tuple(entities),
        )

    def read_period(
        self,
        city: CityDefinition,
        sites: tuple[DiscoveredEntity, ...],
        start: datetime,
        end: datetime,
    ) -> ProviderResult:
        """Gage heights of the given sites between two instants (USGS keeps 120 days here)."""

        try:
            payload = self._fetcher(
                area_url(city, self.config.hours, period=(start, end)), self._timeout
            )
            series = _series(payload)
        except (OSError, UnicodeError, ValueError):
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(code=ProviderErrorCode.UPSTREAM, message="USGS unavailable"),
            )
        read = UsgsRead(
            received_at=self._clock(),
            by_site={
                site["code"]: SiteSeries(values=site["values"], dropped=site["dropped"])
                for site in series
            },
        )
        return _result(self.config, read, sites, check_freshness=False)

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=ProviderError(code=code, message=message),
        )


class UsgsWaterLevelProvider:
    def __init__(self, discovery: UsgsSiteDiscovery, sites: tuple[DiscoveredEntity, ...]) -> None:
        self._discovery = discovery
        self.sites = sites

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
                error=ProviderError(code=ProviderErrorCode.UPSTREAM, message="USGS unavailable"),
            )
        return _result(self._discovery.config, read, self.sites, check_freshness=True)


def _result(
    config: UsgsConfig,
    read: UsgsRead,
    sites: tuple[DiscoveredEntity, ...],
    *,
    check_freshness: bool,
) -> ProviderResult:
    observations: list[Observation] = []
    silent = dropped = 0
    for site in sites:
        series = read.by_site.get(str(site.attributes["site_number"]))
        if series is None or not series.values:
            silent += 1
            continue
        dropped += series.dropped
        for moment, feet in series.values:
            if moment > read.received_at:
                continue
            observations.append(
                Observation(
                    city_id=config.city_id,
                    source_id=config.source_id,
                    capability_id=CAPABILITY,
                    entity=site.location.entity,
                    quantity_id=QUANTITY,
                    value=(feet * CM_PER_FOOT).quantize(Decimal("0.1")),
                    unit="cm",
                    observed_at=moment,
                    received_at=read.received_at,
                )
            )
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
                message=f"{silent} of {len(sites)} gauges returned no water levels",
                count=silent,
                total=len(sites),
                subject="river_gauge",
            )
        )
    if dropped:
        problems.append(
            SourceProblem(
                kind="values_dropped",
                message=f"dropped {dropped} values marked as no data or malfunction",
                count=dropped,
                subject="no_data_or_malfunction",
            )
        )
    if not observations and sites:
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


def _series(payload: bytes) -> list[dict]:  # type: ignore[type-arg]
    document = json.loads(payload)
    items = document.get("value", {}).get("timeSeries") if isinstance(document, dict) else None
    if not isinstance(items, list):
        raise ValueError("not a USGS IV answer")
    found: dict[str, dict] = {}  # type: ignore[type-arg]
    for item in items:
        try:
            info = item["sourceInfo"]
            code = str(info["siteCode"][0]["value"])
            name = " ".join(str(info["siteName"]).split())[:120]
            geo = info["geoLocation"]["geogLocation"]
            point = Wgs84Point(latitude=float(geo["latitude"]), longitude=float(geo["longitude"]))
            variable = item["variable"]
            unit = variable["unit"]["unitCode"]
            no_data = Decimal(str(variable.get("noDataValue", -999999)))
            blocks = item["values"]
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):
            continue
        if unit != "ft" or not code.isdigit():
            continue
        site = found.setdefault(
            code, {"code": code, "name": name, "point": point, "values": [], "dropped": 0}
        )
        seen = {moment for moment, _ in site["values"]}
        for block in blocks if isinstance(blocks, list) else []:
            for raw in block.get("value", []) if isinstance(block, dict) else []:
                try:
                    value = Decimal(str(raw["value"]))
                    moment = datetime.fromisoformat(str(raw["dateTime"]))
                except (KeyError, TypeError, ValueError, InvalidOperation):
                    site["dropped"] += 1
                    continue
                qualifiers = raw.get("qualifiers") or []
                if (
                    value == no_data
                    or "Eqp" in qualifiers
                    or not value.is_finite()
                    or moment.tzinfo is None
                ):
                    site["dropped"] += 1
                    continue
                moment = moment.astimezone(UTC)
                if moment not in seen:
                    seen.add(moment)
                    site["values"].append((moment, value))
        site["values"].sort()
    return list(found.values())


def fetch_usgs_json(url: str, timeout: float) -> bytes:
    """Bounded GET against the fixed USGS Instantaneous Values service."""

    if not url.startswith(f"{USGS_IV_URL}?"):
        raise ValueError("refusing to fetch outside the USGS IV service")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "urbanium"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed endpoint
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("USGS response exceeds size limit")
    return payload

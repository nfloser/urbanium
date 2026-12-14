"""Groundwater levels of Berlin's monitoring wells, from the Wasserportal and the GDI Berlin.

Two requests cover the whole network:

* the Wasserportal's groundwater overview lists, per well, the date and value of
  its latest daily reading (m above NHN), the depth to groundwater below ground
  where the aquifer is unconfined, the aquifer, the district and the portal's
  own classification of the reading ("extrem niedrig" … "sehr hoch");
* the GDI Berlin WFS of groundwater wells (`gwm:grundwassermessstellen`) gives
  each well's position as UTM 33N easting and northing, its ground level and
  owner. It changes rarely and is cached.

Both are published by the Senate Department for the Environment and joined on
the well number. Readings are daily, and only part of the network reports by
telemetry, so the latest value of many wells is weeks old: freshness is judged
against `freshness_days` and stale values are reported as stale, never as
current. The portal gives a date without a time, so the reading is placed at
the start of that day in CET, the portal's time. The classification is the
portal's statement about the reading: it is kept as published (`portal_class`)
and mapped one to one to a source-neutral `level_class` for agents; anything
else, such as "keine", becomes `unclassified`.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from re import fullmatch
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from yaml import YAMLError, safe_load

from urbanium.core.city import CityDefinition, Identifier
from urbanium.core.discovery import DiscoveredEntity, DiscoveryResult, DiscoveryStatus
from urbanium.core.entity import EntityReference, EvidenceReference, StateCategory
from urbanium.core.geometry import utm_to_wgs84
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
from urbanium.core.spatial import EntityPointLocation
from urbanium.providers.wasserportal.water_level import (
    PORTAL_TIME,
    PORTAL_URL,
    _float,
    _key,
    _reason,
    _tables,
    fetch_wasserportal,
)
from urbanium.providers.wfs.areas import fetch_wfs_json

GROUNDWATER_OVERVIEW_URL = f"{PORTAL_URL}messwerte.php?anzeige=tabelle&thema=gws"
WELLS_WFS_URL = (
    "https://gdi.berlin.de/services/wfs/gwm?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature"
    "&TYPENAMES=gwm%3Agrundwassermessstellen&OUTPUTFORMAT=application%2Fjson"
    "&PROPERTYNAME=invhyas%2Cxcoord%2Cycoord%2Czcoordb%2Ceigentuemer"
)
CAPABILITY = "groundwater_level"
QUANTITY = "groundwater_level"
DEPTH_QUANTITY = "depth_to_groundwater"
ENTITY_TYPE = "groundwater_well"
WELL_CACHE_AGE = timedelta(days=30)
# The portal's classes of a reading, dry to wet, mapped to Urbanium's source-neutral names.
LEVEL_CLASSES = {
    "extrem niedrig": "extremely_low",
    "sehr niedrig": "very_low",
    "niedrig": "low",
    "normal": "normal",
    "hoch": "high",
    "sehr hoch": "very_high",
    "extrem hoch": "extremely_high",
}
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class GroundwaterConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    # A reading older than this is stale; wells without telemetry report every few weeks.
    freshness_days: int = Field(default=14, ge=1, le=365)
    # Wells whose latest reading is older than this are not shown at all.
    max_age_days: int = Field(default=90, ge=1, le=3650)
    max_wells: int = Field(default=1500, ge=1, le=5000)


def load_groundwater_config(path: Path) -> GroundwaterConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise ValueError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a mapping")
    try:
        return GroundwaterConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise ValueError(f"invalid groundwater config {path}: {details}") from exc


class WellReading(BaseModel):
    """One row of the groundwater overview: the well's latest reading."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: str
    district: str
    aquifer: str
    confinement: str
    read_on: datetime
    level_m: Decimal
    depth_m: Decimal | None
    classification: str


class WellSite(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    easting: float
    northing: float
    ground_level_m: float | None = None
    owner: str | None = None


class GroundwaterRead(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    received_at: datetime
    readings: dict[str, WellReading]
    skipped: dict[str, int] = Field(default_factory=dict)


class WasserportalWellDiscovery:
    def __init__(
        self,
        config: GroundwaterConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        cache_dir: Path | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or _fetch
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cache_dir = cache_dir
        self._timeout = timeout
        self.read: GroundwaterRead | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("groundwater discovery requires its own city with a declared area")
        self.read = None
        try:
            overview = self._fetcher(GROUNDWATER_OVERVIEW_URL, self._timeout)
            readings = groundwater_rows(overview)
            sites, sites_digest = self._sites()
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "groundwater sources timed out")
        except (OSError, UnicodeError, ValueError) as exc:
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"groundwater sources unavailable ({_reason(exc)})"
            )
        received_at = self._clock()
        digest = sha256(overview).hexdigest()[:16]
        oldest = received_at - timedelta(days=self.config.max_age_days)
        envelope = city.area.search_envelope
        skipped: dict[str, int] = {}
        kept: dict[str, WellReading] = {}
        entities: list[DiscoveredEntity] = []
        for reading in sorted(readings, key=lambda item: int(item.number)):
            if reading.read_on < oldest or reading.read_on > received_at:
                continue
            site = sites.get(reading.number)
            if site is None:
                skipped["no_position"] = skipped.get("no_position", 0) + 1
                continue
            try:
                point = utm_to_wgs84(site.easting, site.northing, 33)
            except (ValueError, ValidationError):
                skipped["no_position"] = skipped.get("no_position", 0) + 1
                continue
            if not envelope.contains(point):
                continue
            if len(entities) >= self.config.max_wells:
                skipped["over_limit"] = skipped.get("over_limit", 0) + 1
                continue
            attributes: dict[str, str | int | float | bool] = {
                "number": reading.number,
                "district": reading.district,
                "aquifer": reading.aquifer,
                "confinement": reading.confinement,
                "portal_class": reading.classification,
                "level_class": LEVEL_CLASSES.get(
                    " ".join(reading.classification.lower().split()), "unclassified"
                ),
                "portal_class_date": reading.read_on.astimezone(PORTAL_TIME).date().isoformat(),
                "vertical_datum": "NHN",
            }
            if site.ground_level_m is not None:
                attributes["ground_level_m"] = site.ground_level_m
            if site.owner:
                attributes["owner"] = site.owner
            kept[reading.number] = reading
            entities.append(
                DiscoveredEntity(
                    location=EntityPointLocation(
                        entity=EntityReference(
                            city_id=self.city_id,
                            entity_type=ENTITY_TYPE,
                            entity_id=f"wasserportal_gw_{reading.number}",
                        ),
                        point=point,
                        state_category=StateCategory.REFERENCE,
                        asserted_at=received_at,
                        evidence=(
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"gwm-wfs:{reading.number}:{sites_digest}",
                                retrieved_at=received_at,
                            ),
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"wasserportal-gws:{reading.number}:{digest}",
                                retrieved_at=received_at,
                            ),
                        ),
                    ),
                    label=f"Groundwater well {reading.number}",
                    attributes=attributes,
                )
            )
        self.read = GroundwaterRead(received_at=received_at, readings=kept, skipped=skipped)
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=received_at,
            entities=tuple(entities),
        )

    def _sites(self) -> tuple[dict[str, WellSite], str]:
        cached = self._load_sites()
        if cached is not None:
            return cached
        payload = self._fetcher(WELLS_WFS_URL, self._timeout)
        sites = well_sites(payload)
        digest = sha256(payload).hexdigest()[:16]
        self._store_sites(sites, digest)
        return sites, digest

    def _cache_file(self) -> Path | None:
        return self._cache_dir / "berlin-groundwater-wells.json" if self._cache_dir else None

    def _load_sites(self) -> tuple[dict[str, WellSite], str] | None:
        path = self._cache_file()
        if path is None or not path.is_file():
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            retrieved_at = datetime.fromisoformat(document["retrieved_at"])
            if retrieved_at.tzinfo is None:
                return None
            if not timedelta(0) <= self._clock() - retrieved_at <= WELL_CACHE_AGE:
                return None
            sites = {
                str(number): WellSite.model_validate(item)
                for number, item in document["sites"].items()
            }
            return sites, str(document["digest"])
        except (OSError, KeyError, TypeError, ValueError):
            return None

    def _store_sites(self, sites: dict[str, WellSite], digest: str) -> None:
        path = self._cache_file()
        if path is None:
            return
        document = {
            "retrieved_at": self._clock().isoformat(),
            "digest": digest,
            "sites": {number: site.model_dump(mode="json") for number, site in sites.items()},
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(document), encoding="utf-8")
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


class WasserportalGroundwaterProvider:
    def __init__(
        self, discovery: WasserportalWellDiscovery, wells: tuple[DiscoveredEntity, ...]
    ) -> None:
        self._discovery = discovery
        self.wells = wells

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
        config = self._discovery.config
        read = self._discovery.read
        if read is None:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(
                    code=ProviderErrorCode.UPSTREAM, message="groundwater sources unavailable"
                ),
            )
        observations: list[Observation] = []
        for well in self.wells:
            reading = read.readings.get(str(well.attributes.get("number", "")))
            if reading is None:
                continue
            for quantity, value in ((QUANTITY, reading.level_m), (DEPTH_QUANTITY, reading.depth_m)):
                if value is None:
                    continue
                observations.append(
                    Observation(
                        city_id=config.city_id,
                        source_id=config.source_id,
                        capability_id=CAPABILITY,
                        entity=well.location.entity,
                        quantity_id=quantity,
                        value=value,
                        unit="m",
                        observed_at=reading.read_on,
                        received_at=read.received_at,
                    )
                )
        problems = [
            SourceProblem(
                kind="entities_skipped",
                message=f"left out {count} wells ({reason.replace('_', ' ')})",
                count=count,
                subject=reason,
            )
            for reason, count in sorted(read.skipped.items())
        ]
        if not observations:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError.of(
                    ProviderErrorCode.UPSTREAM, problems, "no recent groundwater readings"
                ),
            )
        newest = max(o.observed_at for o in observations)
        # The reading stands for its whole day, so its age is counted from the day's end.
        age = read.received_at - (newest + timedelta(days=1))
        freshness = (
            Freshness.FRESH if age <= timedelta(days=config.freshness_days) else Freshness.STALE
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


def groundwater_rows(payload: bytes) -> list[WellReading]:
    """Latest readings of the groundwater overview; incomplete rows are skipped."""

    table = next((rows for table_id, _, rows in _tables(payload) if table_id == "pegeltab"), None)
    if not table:
        raise ValueError("no well table in the Wasserportal groundwater overview")
    header = [_key(cell) for cell in table[0]]
    wanted = {
        "number": "messstellennummer",
        "district": "bezirk",
        "aquifer": "grundwasserleiter",
        "confinement": "grundwasserspannung",
        "date": "datum",
        "level": "grundwasserstand",
        "depth": "flurabstand",
        "classification": "klassifikation",
    }
    missing = [key for key in wanted.values() if key not in header]
    if missing:
        raise ValueError(f"groundwater overview has no column {missing[0]!r}")
    index = {name: header.index(key) for name, key in wanted.items()}
    readings: list[WellReading] = []
    for cells in table[1:]:
        if len(cells) < len(header):
            continue
        cell = {name: cells[position] for name, position in index.items()}
        if not fullmatch(r"\d{1,8}", cell["number"]):
            continue
        try:
            day = datetime.strptime(cell["date"], "%d.%m.%Y").replace(tzinfo=PORTAL_TIME)
        except ValueError:
            continue
        level = _decimal(cell["level"])
        if level is None:
            continue
        readings.append(
            WellReading(
                number=cell["number"],
                district=cell["district"],
                aquifer=cell["aquifer"],
                confinement=cell["confinement"],
                read_on=day.astimezone(UTC),
                level_m=level,
                depth_m=_decimal(cell["depth"]),
                classification=cell["classification"],
            )
        )
    return readings


def well_sites(payload: bytes) -> dict[str, WellSite]:
    """Wells of the GDI Berlin WFS by well number, positioned by their UTM 33N attributes."""

    document = json.loads(payload)
    features = document.get("features") if isinstance(document, dict) else None
    if not isinstance(features, list):
        raise ValueError("not a WFS feature collection")
    sites: dict[str, WellSite] = {}
    for feature in features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict):
            continue
        number = properties.get("invhyas")
        if isinstance(number, bool) or not isinstance(number, int | str):
            continue
        number = str(number).strip()
        easting = _float(_text_value(properties.get("xcoord")))
        northing = _float(_text_value(properties.get("ycoord")))
        if not fullmatch(r"\d{1,8}", number) or easting is None or northing is None:
            continue
        owner = properties.get("eigentuemer")
        sites.setdefault(
            number,
            WellSite(
                easting=easting,
                northing=northing,
                ground_level_m=_float(_text_value(properties.get("zcoordb"))),
                owner=owner.strip() if isinstance(owner, str) and owner.strip() else None,
            ),
        )
    return sites


def _text_value(value: object) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    return str(value) if isinstance(value, int | float | str) else None


def _decimal(text: str) -> Decimal | None:
    cleaned = text.replace(" ", "")
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _fetch(url: str, timeout: float) -> bytes:
    return (fetch_wfs_json if url == WELLS_WFS_URL else fetch_wasserportal)(url, timeout)

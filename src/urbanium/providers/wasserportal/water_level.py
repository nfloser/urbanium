"""Water levels of the Berlin state gauge network from the Wasserportal Berlin.

The Senate Department for the Environment publishes the gauges of the state
network (small rivers and canals such as the Panke, Wuhle, Erpe or Tegeler
Fließ) next to the federal gauges that PEGELONLINE already covers. Only gauges
run by the configured operators are discovered, so a federal gauge is not read
twice through two sources.

Three kinds of page are read, all on the fixed portal host:

* the overview table of all water-level gauges (number, name, water body,
  operator, classification); gauges classified as inactive are left out;
* each gauge's master-data page, for its UTM 33N position and gauge zero;
  these change rarely and are cached;
* each gauge's single values as CSV, every 15 minutes, in metres above sea
  level (m+NHN), timestamps in CET without daylight saving time.

`water_level` means centimetres above gauge zero everywhere in Urbanium, as
PEGELONLINE publishes it, so the published height is converted with the gauge
zero from the master data and the published unit is kept as an attribute. A
gauge without a gauge zero is reported, never read with a guessed one. The
portal marks missing values as -777; they are dropped, not replaced. Values are
unchecked raw data, as the portal states.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from re import fullmatch, sub
from typing import Literal, cast
from urllib.parse import urlencode
from urllib.request import Request, urlopen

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

PORTAL_URL = "https://wasserportal.berlin.de/"
OVERVIEW_URL = f"{PORTAL_URL}messwerte.php?anzeige=tabelle&thema=ows"
CAPABILITY = "river_level"
QUANTITY = "water_level"
ENTITY_TYPE = "river_gauge"
# The portal states all times in CET and ignores daylight saving time.
PORTAL_TIME = timezone(timedelta(hours=1))
MISSING_VALUE = Decimal("-777")
MASTER_CACHE_AGE = timedelta(days=30)
MAX_RESPONSE_BYTES = 5_000_000
INACTIVE = "inaktiv"
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class WasserportalConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    # Operators as the overview names them; gauges of other operators are left out.
    operators: tuple[str, ...] = Field(min_length=1)
    freshness_minutes: int = Field(default=60, ge=1, le=1440)
    history_hours: int = Field(default=24, ge=1, le=168)
    max_gauges: int = Field(default=40, ge=1, le=200)


def load_wasserportal_config(path: Path) -> WasserportalConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise ValueError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must contain a mapping")
    try:
        return WasserportalConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise ValueError(f"invalid Wasserportal config {path}: {details}") from exc


def master_url(number: str) -> str:
    return f"{PORTAL_URL}station.php?" + urlencode(
        {"anzeige": "i", "thema": "ows", "station": number}
    )


def values_url(number: str, since: datetime) -> str:
    """Single values of one gauge from the start of `since`'s portal day onwards."""

    day = since.astimezone(PORTAL_TIME).strftime("%d.%m.%Y")
    return f"{PORTAL_URL}station.php?" + urlencode(
        {
            "anzeige": "d",
            "station": number,
            "thema": "ows",
            "sreihe": "ew",
            "smode": "c",
            "sdatum": day,
        }
    )


class GaugeRow(BaseModel):
    """One row of the overview table."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: str
    name: str
    water: str
    operator: str
    classification: str


class GaugeMaster(BaseModel):
    """What a gauge's master-data page states about its position and datum."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    easting: float
    northing: float
    gauge_zero_m: float | None = None
    river_km: float | None = None
    water: str | None = None


class WasserportalGaugeDiscovery:
    def __init__(
        self,
        config: WasserportalConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        cache_dir: Path | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_wasserportal
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cache_dir = cache_dir
        self._timeout = timeout
        # Gauges skipped in the last discovery, by reason; read by the provider.
        self.skipped: dict[str, int] = {}

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("Wasserportal discovery requires its own city with a declared area")
        self.skipped = {}
        try:
            overview = self._fetcher(OVERVIEW_URL, self._timeout)
            rows = overview_rows(overview)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "Wasserportal timed out")
        except (OSError, UnicodeError, ValueError) as exc:
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"Wasserportal unavailable ({_reason(exc)})"
            )
        discovered_at = self._clock()
        digest = sha256(overview).hexdigest()[:16]
        cached = self._load_masters()
        masters: dict[str, tuple[GaugeMaster, str]] = {}
        entities: list[DiscoveredEntity] = []
        envelope = city.area.search_envelope
        operators = {_normal(item) for item in self.config.operators}
        for row in sorted(rows, key=lambda item: item.number):
            if _normal(row.operator) not in operators or _normal(row.classification) == INACTIVE:
                continue
            if len(entities) >= self.config.max_gauges:
                self._skip("over_limit")
                continue
            master = cached.get(row.number)
            if master is None:
                try:
                    page = self._fetcher(master_url(row.number), self._timeout)
                    parsed = master_data(page)
                except (OSError, UnicodeError, ValueError):
                    parsed = None
                if parsed is None:
                    self._skip("no_master_data")
                    continue
                master = (parsed, sha256(page).hexdigest()[:16])
            masters[row.number] = master
            data, master_digest = master
            try:
                point = utm_to_wgs84(data.easting, data.northing, 33)
            except (ValueError, ValidationError):
                self._skip("no_position")
                continue
            if not envelope.contains(point):
                continue
            attributes: dict[str, str | int | float | bool] = {
                "number": row.number,
                "water": data.water or row.water,
                "agency": row.operator,
                "published_unit": "m+NHN",
                "classification": row.classification,
            }
            if data.gauge_zero_m is not None:
                attributes["gauge_zero_m"] = data.gauge_zero_m
            if data.river_km is not None:
                attributes["river_km"] = data.river_km
            entities.append(
                DiscoveredEntity(
                    location=EntityPointLocation(
                        entity=EntityReference(
                            city_id=self.city_id,
                            entity_type=ENTITY_TYPE,
                            entity_id=f"wasserportal_{row.number}",
                        ),
                        point=point,
                        state_category=StateCategory.REFERENCE,
                        asserted_at=discovered_at,
                        evidence=(
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"overview:{row.number}:{digest}",
                                retrieved_at=discovered_at,
                            ),
                            EvidenceReference(
                                city_id=self.city_id,
                                source_id=self.source_id,
                                record_id=f"station:{row.number}:{master_digest}",
                                retrieved_at=discovered_at,
                            ),
                        ),
                    ),
                    label=row.name,
                    attributes=attributes,
                )
            )
        self._store_masters(masters)
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=discovered_at,
            entities=tuple(entities),
        )

    def _skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def _cache_file(self) -> Path | None:
        return self._cache_dir / "wasserportal-gauges.json" if self._cache_dir else None

    def _load_masters(self) -> dict[str, tuple[GaugeMaster, str]]:
        path = self._cache_file()
        if path is None or not path.is_file():
            return {}
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            retrieved_at = datetime.fromisoformat(document["retrieved_at"])
            if retrieved_at.tzinfo is None:
                return {}
            if not timedelta(0) <= self._clock() - retrieved_at <= MASTER_CACHE_AGE:
                return {}
            return {
                str(number): (GaugeMaster.model_validate(item["master"]), str(item["digest"]))
                for number, item in document["gauges"].items()
            }
        except (OSError, KeyError, TypeError, ValueError):
            return {}

    def _store_masters(self, masters: dict[str, tuple[GaugeMaster, str]]) -> None:
        path = self._cache_file()
        if path is None or not masters:
            return
        previous = self._load_masters()
        if previous and set(previous) >= set(masters):
            # Nothing new was read; keep the cache's own age.
            return
        document = {
            "retrieved_at": self._clock().isoformat(),
            "gauges": {
                number: {"master": master.model_dump(mode="json"), "digest": digest}
                for number, (master, digest) in sorted(masters.items())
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


class WasserportalWaterLevelProvider:
    def __init__(
        self,
        discovery: WasserportalGaugeDiscovery,
        gauges: tuple[DiscoveredEntity, ...],
        *,
        timeout: float = 30.0,
    ) -> None:
        self._discovery = discovery
        self.gauges = gauges
        self._timeout = timeout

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
        received_at = self._discovery._clock()
        since = received_at - timedelta(hours=self._discovery.config.history_hours)
        return self._read(since, received_at, received_at, check_freshness=True)

    def read_period(self, start: datetime, end: datetime) -> ProviderResult:
        """Values between two instants, as far back as the portal keeps single values."""

        return self._read(start, end, self._discovery._clock(), check_freshness=False)

    def _read(
        self, start: datetime, end: datetime, received_at: datetime, *, check_freshness: bool
    ) -> ProviderResult:
        config = self._discovery.config
        observations: list[Observation] = []
        silent = no_zero = dropped = failed = 0
        timed_out = 0
        for gauge in self.gauges:
            number = str(gauge.attributes.get("number", ""))
            zero = gauge.attributes.get("gauge_zero_m")
            if not isinstance(zero, int | float) or isinstance(zero, bool):
                no_zero += 1
                continue
            try:
                payload = self._discovery._fetcher(values_url(number, start), self._timeout)
                series, missing = single_values(payload)
            except TimeoutError:
                timed_out += 1
                continue
            except (OSError, UnicodeError, ValueError):
                failed += 1
                continue
            dropped += missing
            zero_cm = Decimal(str(zero)) * 100
            values = [(m, v) for m, v in series if start <= m <= end and m <= received_at]
            if not values:
                silent += 1
                continue
            for moment, metres in values:
                observations.append(
                    Observation(
                        city_id=config.city_id,
                        source_id=config.source_id,
                        capability_id=CAPABILITY,
                        entity=gauge.location.entity,
                        quantity_id=QUANTITY,
                        value=(metres * 100 - zero_cm).quantize(Decimal("0.1")),
                        unit="cm",
                        observed_at=moment,
                        received_at=received_at,
                    )
                )
        total = len(self.gauges)
        problems: list[SourceProblem] = []
        for reason, count in sorted(self._discovery.skipped.items()):
            problems.append(
                SourceProblem(
                    kind="entities_skipped",
                    message=f"left out {count} gauges ({reason.replace('_', ' ')})",
                    count=count,
                    subject=reason,
                )
            )
        if no_zero:
            problems.append(
                SourceProblem(
                    kind="entities_skipped",
                    message=f"{no_zero} of {total} gauges have no published gauge zero",
                    count=no_zero,
                    total=total,
                    subject="no_gauge_zero",
                )
            )
        if failed or timed_out:
            problems.append(
                SourceProblem(
                    kind="entities_unreadable",
                    message=f"{failed + timed_out} of {total} gauges could not be read",
                    count=failed + timed_out,
                    total=total,
                    subject=ENTITY_TYPE,
                    figures={"timed_out": timed_out} if timed_out else {},
                )
            )
        if silent:
            problems.append(
                SourceProblem(
                    kind="entities_silent",
                    message=f"{silent} of {total} gauges returned no water levels",
                    count=silent,
                    total=total,
                    subject=ENTITY_TYPE,
                )
            )
        if dropped:
            problems.append(
                SourceProblem(
                    kind="values_dropped",
                    message=f"dropped {dropped} values marked as missing",
                    count=dropped,
                    subject="missing_value",
                )
            )
        if not observations:
            code = (
                ProviderErrorCode.TIMEOUT
                if timed_out and timed_out == total
                else ProviderErrorCode.UPSTREAM
            )
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError.of(code, problems, "Wasserportal returned no water levels"),
            )
        newest = max(o.observed_at for o in observations)
        freshness = (
            Freshness.FRESH
            if not check_freshness
            or received_at - newest <= timedelta(minutes=config.freshness_minutes)
            else Freshness.STALE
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


class _Tables(HTMLParser):
    """Rows of cell texts per table, with the table's id and caption."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[tuple[str, str, list[list[str]]]] = []
        self._stack: list[tuple[str, list[str], list[list[str]]]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._caption: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._stack.append((dict(attrs).get("id") or "", [], []))
        elif not self._stack:
            return
        elif tag == "caption":
            self._caption = []
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if not self._stack:
            return
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self._stack[-1][2].append(self._row)
            self._row = None
        elif tag == "caption" and self._caption is not None:
            self._stack[-1][1].append(" ".join("".join(self._caption).split()))
            self._caption = None
        elif tag == "table":
            table_id, caption, rows = self._stack.pop()
            self.tables.append((table_id, " ".join(caption), rows))

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)
        elif self._caption is not None:
            self._caption.append(data)


def _tables(payload: bytes) -> list[tuple[str, str, list[list[str]]]]:
    parser = _Tables()
    parser.feed(_text(payload))
    parser.close()
    return parser.tables


def overview_rows(payload: bytes) -> list[GaugeRow]:
    """Gauges of the overview table; rows without a gauge number are skipped."""

    table = next((rows for table_id, _, rows in _tables(payload) if table_id == "pegeltab"), None)
    if not table:
        raise ValueError("no gauge table in the Wasserportal overview")
    header = [_key(cell) for cell in table[0]]
    columns = {}
    for name, key in (
        ("number", "messstellennummer"),
        ("name", "messstellenname"),
        ("water", "gewasser"),
        ("operator", "betreiber"),
        ("classification", "klassifikation"),
    ):
        if key not in header:
            raise ValueError(f"overview table has no column '{key}'")
        columns[name] = header.index(key)
    rows: list[GaugeRow] = []
    for cells in table[1:]:
        if len(cells) < len(header):
            continue
        values = {name: cells[index] for name, index in columns.items()}
        if not fullmatch(r"\d{3,10}", values["number"]) or not values["name"]:
            continue
        rows.append(GaugeRow(**values))
    return rows


def master_data(payload: bytes) -> GaugeMaster | None:
    """Position and gauge zero from a master-data page; None if the position is missing."""

    found: dict[str, str] = {}
    for _, _, rows in _tables(payload):
        for cells in rows:
            if len(cells) >= 2 and cells[0] and cells[1]:
                found.setdefault(_key(cells[0]), cells[1])
    easting = _float(_first(found, "rechtswert"))
    northing = _float(_first(found, "hochwert"))
    if easting is None or northing is None:
        return None
    water = found.get("gewasser")
    return GaugeMaster(
        easting=easting,
        northing=northing,
        gauge_zero_m=_float(_first(found, "pegelnullpunkt")),
        river_km=_float(found.get("flusskilometer")),
        water=water or None,
    )


def single_values(payload: bytes) -> tuple[list[tuple[datetime, Decimal]], int]:
    """Values in m+NHN with UTC timestamps, and the number of values marked as missing."""

    lines = _text(payload).splitlines()
    if not lines or not lines[0].lower().startswith("datum;"):
        raise ValueError("not a Wasserportal single-value download")
    unit = next(
        (field for field in lines[0].split(";") if "Wasserstand in" in field),
        "",
    ).strip('" ')
    if not unit.endswith("m+NHN"):
        raise ValueError(f"unexpected unit in Wasserportal download: {unit or 'none'}")
    values: dict[datetime, Decimal] = {}
    missing = 0
    for line in lines[1:]:
        parts = [part.strip().strip('"') for part in line.split(";")]
        if len(parts) < 2 or not parts[0]:
            continue
        try:
            local = datetime.strptime(parts[0], "%d.%m.%Y %H:%M")
            value = Decimal(parts[1].replace(",", "."))
        except (ValueError, InvalidOperation):
            missing += 1
            continue
        if value == MISSING_VALUE or not value.is_finite():
            missing += 1
            continue
        values[local.replace(tzinfo=PORTAL_TIME).astimezone(UTC)] = value
    return sorted(values.items()), missing


def _text(payload: bytes) -> str:
    """The portal declares UTF-8 but serves some pages in Latin-1."""

    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        return payload.decode("cp1252", errors="replace")


def _key(label: str) -> str:
    """A label reduced to lowercase letters: 'Mess-stellen-nummer' -> 'messstellennummer'."""

    folded = label.lower().replace("ä", "a").replace("ö", "o").replace("ü", "u").replace("ß", "ss")
    return sub(r"\(.*?\)|[^a-z]", "", folded)


def _first(found: dict[str, str], prefix: str) -> str | None:
    return next((value for key, value in found.items() if key.startswith(prefix)), None)


def _float(text: str | None) -> float | None:
    if text is None:
        return None
    cleaned = text.replace(" ", "")
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return number if number == number and abs(number) != float("inf") else None


def _normal(text: str) -> str:
    return " ".join(text.lower().split())


def _reason(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if isinstance(code, int) else type(exc).__name__


def fetch_wasserportal(url: str, timeout: float) -> bytes:
    """Bounded GET against the fixed Wasserportal host."""

    if not url.startswith(PORTAL_URL) or "@" in url.split("?", 1)[0]:
        raise ValueError("refusing to fetch outside the Wasserportal Berlin")
    request = Request(url, headers={"User-Agent": "urbanium"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed host
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("Wasserportal response exceeds size limit")
    return payload

"""DWD CDC 10-minute precipitation for every recently active rain gauge in a city area.

`RWS_10` is the precipitation height in mm of the ten minutes ending at
`MESS_DATUM` (UTC). Missing values (-999) are skipped, never read as dry.
"""

from collections.abc import Callable, Iterable
from csv import DictReader
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from re import compile
from typing import cast
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

from urbanium.core.discovery import DiscoveredEntity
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
from urbanium.providers.dwd.discovery import DwdAreaConfig, DwdStationDiscovery

DWD_RR_NOW_BASE_URL = (
    "https://opendata.dwd.de/climate_environment/CDC/observations_germany/"
    "climate/10_minutes/precipitation/now"
)
RR_STATION_LIST_FILENAME = "zehn_now_rr_Beschreibung_Stationen.txt"
DWD_RR_STATION_LIST_URL = f"{DWD_RR_NOW_BASE_URL}/{RR_STATION_LIST_FILENAME}"
CAPABILITY = "precipitation"
ENTITY_TYPE = "rain_gauge"
QUANTITY = "precipitation"
MAX_ARCHIVE_BYTES = 2_000_000
MAX_MEMBER_BYTES = 2_000_000
PRODUCT_MEMBER = compile(r"^produkt_zehn_now_rr_\d{8}_\d{8}_(\d{5})\.txt$")
# A 10-minute sum above this is not plausible for a single German station.
MAX_PLAUSIBLE_MM = Decimal(60)

FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class DwdRainGaugeDiscovery(DwdStationDiscovery):
    """The temperature discovery rules, pointed at the precipitation inventory."""

    list_url = DWD_RR_STATION_LIST_URL
    list_filename = RR_STATION_LIST_FILENAME
    entity_type = ENTITY_TYPE
    entity_prefix = "dwd_rr_"


class DwdPrecipitationNetworkProvider:
    """Read the `now` series of every discovered rain gauge; never fill a missing one."""

    def __init__(
        self,
        config: DwdAreaConfig,
        gauges: Iterable[DiscoveredEntity],
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.config = config
        self.gauges = tuple(gauges)
        for gauge in self.gauges:
            entity = gauge.location.entity
            if (
                entity.city_id != config.city_id
                or entity.entity_type != ENTITY_TYPE
                or not isinstance(gauge.attributes.get("station_id"), str)
                or any(item.source_id != config.source_id for item in gauge.location.evidence)
            ):
                raise ValueError(f"gauge '{entity.canonical_id}' does not belong to this binding")
        self._fetcher = fetcher or fetch_rr_archive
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

    @staticmethod
    def url(station_id: str) -> str:
        return f"{DWD_RR_NOW_BASE_URL}/10minutenwerte_nieder_{station_id}_now.zip"

    def read(self) -> ProviderResult:
        if not self.gauges:
            return _unavailable(ProviderErrorCode.INVALID_RESPONSE, "no rain gauges discovered")
        observations: list[Observation] = []
        failed = 0
        invalid = 0
        stale = False
        received_at = self._clock()
        for gauge in self.gauges:
            station_id = cast(str, gauge.attributes["station_id"])
            try:
                archive = self._fetcher(self.url(station_id), self._timeout)
                received_at = self._clock()
                series, skipped = self._parse(gauge, station_id, archive, received_at)
            except (OSError, BadZipFile, KeyError, UnicodeError, ValueError):
                failed += 1
                continue
            invalid += skipped
            if not series:
                failed += 1
                continue
            if received_at - series[-1].observed_at > timedelta(
                minutes=self.config.freshness_minutes
            ):
                stale = True
            observations.extend(series)

        total = len(self.gauges)
        if not observations:
            return _unavailable(
                ProviderErrorCode.UPSTREAM, f"{total} of {total} rain gauges returned no values"
            )
        problems: list[SourceProblem] = []
        if failed:
            problems.append(
                SourceProblem(
                    kind="entities_silent",
                    message=f"{failed} of {total} rain gauges returned no values",
                    count=failed,
                    total=total,
                    subject="rain_gauge",
                )
            )
        if invalid:
            problems.append(
                SourceProblem(
                    kind="invalid_values",
                    message=f"ignored {invalid} invalid DWD row(s)",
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
                    code=ProviderErrorCode.UPSTREAM
                    if failed
                    else ProviderErrorCode.INVALID_RESPONSE,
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
        self, gauge: DiscoveredEntity, station_id: str, archive: bytes, received_at: datetime
    ) -> tuple[list[Observation], int]:
        if len(archive) > MAX_ARCHIVE_BYTES:
            raise ValueError("DWD archive exceeds size limit")
        with ZipFile(BytesIO(archive)) as source:
            members = [
                item
                for item in source.infolist()
                if (match := PRODUCT_MEMBER.fullmatch(item.filename))
                and match.group(1) == station_id
                and not item.is_dir()
            ]
            if len(members) != 1 or members[0].file_size > MAX_MEMBER_BYTES:
                raise ValueError("DWD archive has an unexpected product member")
            with source.open(members[0]) as member:
                text = member.read(MAX_MEMBER_BYTES + 1).decode("latin-1")
        reader = DictReader(StringIO(text), delimiter=";")
        if reader.fieldnames is None:
            raise ValueError("DWD CSV has no header")
        reader.fieldnames = [name.strip() for name in reader.fieldnames]
        if not {"STATIONS_ID", "MESS_DATUM", "QN", "RWS_10"} <= set(reader.fieldnames):
            raise ValueError("DWD CSV is missing required columns")
        series: list[Observation] = []
        invalid = 0
        for raw in reader:
            row = {key.strip(): (value or "").strip() for key, value in raw.items() if key}
            if row.get("RWS_10") == "-999":
                continue
            try:
                if row["STATIONS_ID"].zfill(5) != station_id:
                    raise ValueError("unexpected station")
                observed_at = datetime.strptime(row["MESS_DATUM"], "%Y%m%d%H%M").replace(tzinfo=UTC)
                value = Decimal(row["RWS_10"])
                if not value.is_finite() or value < 0 or value > MAX_PLAUSIBLE_MM:
                    raise ValueError("implausible precipitation")
                if observed_at > received_at:
                    raise ValueError("measurement after receipt")
                series.append(
                    Observation(
                        city_id=self.config.city_id,
                        source_id=self.config.source_id,
                        capability_id=CAPABILITY,
                        entity=gauge.location.entity,
                        quantity_id=QUANTITY,
                        value=value,
                        unit="mm",
                        observed_at=observed_at,
                        received_at=received_at,
                        quality_scheme="dwd_qn",
                        quality_code=row["QN"] or "unknown",
                    )
                )
            except (InvalidOperation, KeyError, ValueError):
                invalid += 1
        series.sort(key=lambda item: item.observed_at)
        return series, invalid


def _unavailable(code: ProviderErrorCode, message: str) -> ProviderResult:
    return ProviderResult(
        availability=Availability.UNAVAILABLE,
        freshness=Freshness.UNKNOWN,
        error=ProviderError(code=code, message=message),
    )


def fetch_rr_archive(url: str, timeout: float) -> bytes:
    """Fetch one bounded `now` precipitation archive from the fixed DWD path."""

    if not url.startswith(f"{DWD_RR_NOW_BASE_URL}/"):
        raise ValueError("refusing to fetch outside the DWD precipitation directory")
    with urlopen(url, timeout=timeout) as response:  # noqa: S310 - fixed DWD path
        payload = cast(bytes, response.read(MAX_ARCHIVE_BYTES + 1))
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise ValueError("DWD archive exceeds size limit")
    return payload

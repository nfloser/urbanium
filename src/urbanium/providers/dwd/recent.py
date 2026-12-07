"""Past air temperatures of DWD stations from the CDC `recent` archives.

Next to `now` (the current day), DWD keeps a `recent` archive per station with
10-minute values of roughly the last 500 days, updated daily. A backfill reads
it once per station and serves any period from it; values carry DWD's quality
level (QN) as published. Missing values (-999) are skipped, never filled.
"""

from collections.abc import Callable
from csv import DictReader
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from re import compile
from typing import cast
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

from urbanium.core.city import CityDefinition
from urbanium.core.discovery import DiscoveredEntity
from urbanium.core.provider import (
    Availability,
    Freshness,
    Observation,
    ProviderError,
    ProviderErrorCode,
    ProviderResult,
)
from urbanium.providers.dwd.discovery import DwdAreaConfig

DWD_TU_RECENT_BASE_URL = (
    "https://opendata.dwd.de/climate_environment/CDC/observations_germany/"
    "climate/10_minutes/air_temperature/recent"
)
MAX_ARCHIVE_BYTES = 12_000_000
MAX_MEMBER_BYTES = 60_000_000
MEMBER = compile(r"^produkt_zehn_min_tu_\d{8}_\d{8}_(\d{5})\.txt$")
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


def recent_url(station_id: str) -> str:
    return f"{DWD_TU_RECENT_BASE_URL}/10minutenwerte_TU_{station_id}_akt.zip"


class DwdTemperatureHistory:
    """Period reads for discovered DWD weather stations, one download per station."""

    def __init__(
        self,
        config: DwdAreaConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_recent_archive
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self._parsed: dict[str, list[tuple[datetime, Decimal, str]] | None] = {}

    def __call__(
        self,
        city: CityDefinition,
        stations: tuple[DiscoveredEntity, ...],
        start: datetime,
        end: datetime,
    ) -> ProviderResult:
        received_at = self._clock()
        observations: list[Observation] = []
        failed = 0
        for station in stations:
            station_id = station.attributes.get("station_id")
            if not isinstance(station_id, str):
                failed += 1
                continue
            values = self._values(station_id)
            if values is None:
                failed += 1
                continue
            observations += [
                Observation(
                    city_id=self.config.city_id,
                    source_id=self.config.source_id,
                    capability_id="weather",
                    entity=station.location.entity,
                    quantity_id="air_temperature",
                    value=value,
                    unit="Cel",
                    observed_at=moment,
                    received_at=received_at,
                    quality_scheme="dwd_qn",
                    quality_code=quality,
                )
                for moment, value, quality in values
                if start <= moment < end and moment <= received_at
            ]
        if not observations:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(
                    code=ProviderErrorCode.UPSTREAM,
                    message=f"no recent DWD values in the period ({failed} stations failed)",
                ),
            )
        problems = f"{failed} of {len(stations)} stations have no recent archive" if failed else ""
        return ProviderResult(
            availability=Availability.DEGRADED if failed else Availability.AVAILABLE,
            freshness=Freshness.FRESH,
            observations=tuple(observations),
            error=ProviderError(code=ProviderErrorCode.UPSTREAM, message=problems)
            if failed
            else None,
        )

    def _values(self, station_id: str) -> list[tuple[datetime, Decimal, str]] | None:
        if station_id not in self._parsed:
            try:
                archive = self._fetcher(recent_url(station_id), self._timeout)
                self._parsed[station_id] = parse_recent(archive, station_id)
            except (OSError, BadZipFile, KeyError, UnicodeError, ValueError):
                self._parsed[station_id] = None
        return self._parsed[station_id]


def parse_recent(archive: bytes, station_id: str) -> list[tuple[datetime, Decimal, str]]:
    """(time, value, QN) of every valid 10-minute air temperature in the archive, oldest first."""

    if len(archive) > MAX_ARCHIVE_BYTES:
        raise ValueError("DWD recent archive exceeds size limit")
    with ZipFile(BytesIO(archive)) as source:
        members = [
            item
            for item in source.infolist()
            if (match := MEMBER.fullmatch(item.filename)) and match.group(1) == station_id
        ]
        if len(members) != 1 or members[0].file_size > MAX_MEMBER_BYTES:
            raise ValueError("DWD recent archive has an unexpected product member")
        with source.open(members[0]) as member:
            text = member.read(MAX_MEMBER_BYTES + 1).decode("latin-1")
    reader = DictReader(StringIO(text), delimiter=";")
    if reader.fieldnames is None:
        raise ValueError("DWD CSV has no header")
    reader.fieldnames = [name.strip() for name in reader.fieldnames]
    if not {"STATIONS_ID", "MESS_DATUM", "QN", "TT_10"}.issubset(reader.fieldnames):
        raise ValueError("DWD CSV is missing required columns")
    values: list[tuple[datetime, Decimal, str]] = []
    for raw in reader:
        row = {key.strip(): (value or "").strip() for key, value in raw.items() if key}
        if row.get("TT_10") in ("-999", "", None):
            continue
        try:
            if row["STATIONS_ID"].zfill(5) != station_id:
                continue
            moment = datetime.strptime(row["MESS_DATUM"], "%Y%m%d%H%M").replace(tzinfo=UTC)
            value = Decimal(row["TT_10"])
        except (KeyError, ValueError, InvalidOperation):
            continue
        if value.is_finite():
            values.append((moment, value, row.get("QN", "")))
    values.sort()
    return values


def fetch_recent_archive(url: str, timeout: float) -> bytes:
    """Bounded GET of one DWD `recent` archive."""

    if not url.startswith(f"{DWD_TU_RECENT_BASE_URL}/"):
        raise ValueError("refusing to fetch outside the DWD recent archives")
    with urlopen(url, timeout=timeout) as response:  # noqa: S310 - fixed base URL
        payload = cast(bytes, response.read(MAX_ARCHIVE_BYTES + 1))
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise ValueError("DWD recent archive exceeds size limit")
    return payload

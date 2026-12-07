"""DWD `recent` archives serve past periods of discovered weather stations."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from tests.twin_fixtures import NOW, dwd_recent, upstream
from urbanium.core.provider import Availability
from urbanium.providers.dwd.discovery import DwdStationDiscovery, load_dwd_area_config
from urbanium.providers.dwd.recent import DwdTemperatureHistory, parse_recent, recent_url
from urbanium.registry import CityRegistry

ROOT = Path(__file__).resolve().parents[1]
BERLIN = CityRegistry.from_directory(ROOT / "cities").city("berlin")
CONFIG = load_dwd_area_config(
    ROOT / "cities" / "berlin" / "providers" / "dwd_air_temperature_area.yaml"
)


def test_the_recent_archive_is_parsed_without_missing_values() -> None:
    values = parse_recent(dwd_recent("10001"), "10001")
    assert len(values) == 3 * 144 - 1
    assert values[0][1] == Decimal("0.0") and values[0][2] == "3"


def test_a_period_is_cut_from_one_download_per_station() -> None:
    calls: list[str] = []
    base = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        calls.append(url)
        return base(url, timeout)

    stations = (
        DwdStationDiscovery(CONFIG, fetcher=fetch, clock=lambda: NOW).discover(BERLIN).entities
    )
    history = DwdTemperatureHistory(CONFIG, fetcher=fetch, clock=lambda: NOW)
    day = NOW.replace(hour=0, minute=0) - timedelta(days=1)
    first = history(BERLIN, stations, day, day + timedelta(days=1))
    second = history(BERLIN, stations, day - timedelta(days=1), day)
    assert first.availability is Availability.AVAILABLE
    assert len({o.entity.entity_id for o in first.observations}) == len(stations)
    assert all(day <= o.observed_at < day + timedelta(days=1) for o in first.observations)
    assert second.observations
    recent = [url for url in calls if "/recent/" in url]
    assert sorted(recent) == sorted(recent_url(str(s.attributes["station_id"])) for s in stations)

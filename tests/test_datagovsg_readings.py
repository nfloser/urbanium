"""NEA station readings from data.gov.sg: stations, series and 10-minute rain sums."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from tests.twin_fixtures import NOW, datagovsg_page, upstream
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability
from urbanium.providers.datagovsg.readings import (
    DataGovSgReadingsProvider,
    DataGovSgStationDiscovery,
    load_datagovsg_config,
)
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings
from urbanium.twin.snapshot import DataMode, build_city_snapshot

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = CityRegistry.from_directory(ROOT / "cities")
SINGAPORE = REGISTRY.city("singapore")
PROVIDERS = ROOT / "cities" / "singapore" / "providers"


def read(name: str, fetch=None):  # type: ignore[no-untyped-def]
    config = load_datagovsg_config(PROVIDERS / name)
    discovery = DataGovSgStationDiscovery(config, fetcher=fetch or upstream(), clock=lambda: NOW)
    found = discovery.discover(SINGAPORE)
    return found, DataGovSgReadingsProvider(discovery, found.entities).read()


def test_only_stations_in_the_search_area_are_discovered() -> None:
    found, _ = read("datagovsg_rainfall.yaml")
    assert found.status is DiscoveryStatus.AVAILABLE
    assert [e.label for e in found.entities] == [
        "Example East Coast Parkway",
        "Example Clementi Road",
    ]
    assert {e.location.entity.entity_type for e in found.entities} == {"rain_gauge"}
    assert found.entities[1].location.entity.entity_id == "nea_rain_s50"


def test_rain_is_summed_into_ten_minute_totals_and_a_missing_half_gives_no_value() -> None:
    _, result = read("datagovsg_rainfall.yaml")
    by_station: dict[str, dict] = {}
    for obs in result.observations:
        by_station.setdefault(obs.entity.entity_id, {})[obs.observed_at] = obs.value
    clementi = by_station["nea_rain_s50"]
    assert set(clementi.values()) == {Decimal("1.2")}
    assert all(moment.minute % 10 == 0 for moment in clementi)
    assert {obs.unit for obs in result.observations} == {"mm"}
    # S107 misses the block 15 minutes before NOW: the sums it belongs to are absent.
    parkway = by_station["nea_rain_s107"]
    assert NOW - timedelta(minutes=10) not in parkway
    assert NOW in parkway


def test_temperature_keeps_the_published_minute_values() -> None:
    _, result = read("datagovsg_air_temperature.yaml")
    assert result.availability is Availability.AVAILABLE
    values = {(o.entity.entity_id, o.observed_at): o.value for o in result.observations}
    assert values[("nea_station_s50", NOW)] == Decimal("30.1")
    assert len(values) == 2 * 25


def test_a_short_day_page_also_reads_the_newest_page_of_the_day_before() -> None:
    urls: list[str] = []

    def fetch(url: str, timeout: float) -> bytes:
        urls.append(url)
        return datagovsg_page("air-temperature", blocks=3 if len(urls) == 1 else 25)

    _, result = read("datagovsg_air_temperature.yaml", fetch)
    assert [url.rsplit("=", 1)[1] for url in urls] == ["2026-11-23", "2026-11-22"]
    assert result.availability is Availability.AVAILABLE


def test_an_outage_is_reported_and_not_filled() -> None:
    def fetch(url: str, timeout: float) -> bytes:
        raise OSError("down")

    found, result = read("datagovsg_rainfall.yaml", fetch)
    assert found.status is DiscoveryStatus.UNAVAILABLE
    assert result.availability is Availability.UNAVAILABLE


def test_singapore_twin_runs_the_city_independent_weather_agents() -> None:
    bindings = area_bindings(ROOT / "cities" / "singapore", fetcher=upstream(), clock=lambda: NOW)
    twin = build_city_snapshot(SINGAPORE, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE)
    runs = {item.component_id: item for item in twin.agents}
    rain = runs["precipitation_summary"].run
    assert rain is not None and rain.status.value in ("available", "degraded")
    payload = rain.outputs[0].payload
    assert isinstance(payload, dict) and payload["max_mm"] == "7.20"
    assert runs["temperature_spread"].resolved
    assert not runs["water_level_trend"].resolved  # Singapore declares no river level source

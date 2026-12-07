"""NWS observation stations: nearest stations inside the area, temperatures as published."""

from decimal import Decimal
from pathlib import Path

from tests.twin_fixtures import NOW, upstream
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability
from urbanium.providers.nws.observations import (
    NwsStationDiscovery,
    NwsTemperatureProvider,
    load_nws_config,
    observations_url,
    stations_url,
)
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings
from urbanium.twin.snapshot import DataMode, build_city_snapshot

ROOT = Path(__file__).resolve().parents[1]
NEW_YORK = CityRegistry.from_directory(ROOT / "cities").city("new_york")
CONFIG = load_nws_config(ROOT / "cities" / "new_york" / "providers" / "nws_air_temperature.yaml")


def read(fetch=None):  # type: ignore[no-untyped-def]
    discovery = NwsStationDiscovery(CONFIG, fetcher=fetch or upstream(), clock=lambda: NOW)
    found = discovery.discover(NEW_YORK)
    return found, NwsTemperatureProvider(discovery, found.entities).read()


def test_urls_name_the_area_centre_and_the_start_time() -> None:
    assert stations_url(NEW_YORK) == "https://api.weather.gov/points/40.7050,-73.9800/stations"
    assert observations_url("KNYC", NOW).endswith(
        "/stations/KNYC/observations?start=2026-11-23T09%3A00%3A00Z"
    )


def test_only_stations_inside_the_area_are_kept() -> None:
    found, _ = read()
    assert found.status is DiscoveryStatus.AVAILABLE
    assert [e.attributes["station_id"] for e in found.entities] == ["KNYC", "KLGA", "KJFK"]


def test_temperatures_are_kept_and_rejected_values_dropped() -> None:
    _, result = read()
    park = sorted(
        (o.observed_at, o.value) for o in result.observations if o.entity.entity_id == "nws_knyc"
    )
    assert park[-1][1] == Decimal("3.9") and len(park) == 6
    jfk = [o for o in result.observations if o.entity.entity_id == "nws_kjfk"]
    assert len(jfk) == 5
    assert result.availability is Availability.DEGRADED
    assert result.error is not None and "rejected by NWS quality control" in result.error.message


def test_new_york_runs_the_temperature_spread() -> None:
    bindings = area_bindings(ROOT / "cities" / "new_york", fetcher=upstream(), clock=lambda: NOW)
    twin = build_city_snapshot(NEW_YORK, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE)
    run = next(item for item in twin.agents if item.component_id == "temperature_spread").run
    assert run is not None
    payload = run.outputs[0].payload
    assert isinstance(payload, dict) and payload["station_count"] == 3

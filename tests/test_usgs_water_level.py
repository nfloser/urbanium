"""USGS gage height: every active site in the area, converted from feet, faults dropped."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from tests.twin_fixtures import NOW, upstream
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability
from urbanium.providers.usgs.water_level import (
    UsgsSiteDiscovery,
    UsgsWaterLevelProvider,
    area_url,
    load_usgs_config,
)
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings
from urbanium.twin.snapshot import DataMode, build_city_snapshot

ROOT = Path(__file__).resolve().parents[1]
NEW_YORK = CityRegistry.from_directory(ROOT / "cities").city("new_york")
CONFIG = load_usgs_config(ROOT / "cities" / "new_york" / "providers" / "usgs_water_level.yaml")


def read(fetch=None):  # type: ignore[no-untyped-def]
    discovery = UsgsSiteDiscovery(CONFIG, fetcher=fetch or upstream(), clock=lambda: NOW)
    found = discovery.discover(NEW_YORK)
    return found, UsgsWaterLevelProvider(discovery, found.entities).read()


def test_one_request_asks_for_gage_height_in_the_area_over_the_last_hours() -> None:
    url = area_url(NEW_YORK, 7)
    assert url.startswith("https://waterservices.usgs.gov/nwis/iv/?format=json")
    assert "bBox=-74.2600,40.4900,-73.7000,40.9200" in url
    assert "parameterCd=00065" in url and "period=PT7H" in url


def test_sites_outside_the_area_are_left_out() -> None:
    found, _ = read()
    assert found.status is DiscoveryStatus.AVAILABLE
    assert [e.location.entity.entity_id for e in found.entities] == [
        "usgs_01302020",
        "usgs_01311143",
    ]
    assert found.entities[0].attributes["published_unit"] == "ft"


def test_feet_become_centimetres_and_malfunction_values_are_dropped() -> None:
    found, result = read()
    bronx = [o for o in result.observations if o.entity.entity_id == "usgs_01302020"]
    assert bronx[0].value == Decimal("30.5")  # 1.00 ft
    assert bronx[-1].value == Decimal("67.1")  # 2.20 ft
    assert {o.unit for o in result.observations} == {"cm"}
    alley = [o for o in result.observations if o.entity.entity_id == "usgs_01311143"]
    assert len(alley) == 24 and max(o.observed_at for o in alley) == NOW - timedelta(minutes=15)
    assert result.availability is Availability.DEGRADED
    assert result.error is not None and "dropped 1 values" in result.error.message


def test_new_york_runs_the_water_level_trend_unchanged() -> None:
    bindings = area_bindings(ROOT / "cities" / "new_york", fetcher=upstream(), clock=lambda: NOW)
    twin = build_city_snapshot(NEW_YORK, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE)
    run = next(item for item in twin.agents if item.component_id == "water_level_trend").run
    assert run is not None
    payload = run.outputs[0].payload
    assert isinstance(payload, dict)
    trends = {g["entity"]: g["trend"] for g in payload["gauges"]}  # type: ignore[index, union-attr]
    assert trends["new_york:river_gauge:usgs_01302020"] == "rising"


def test_the_snapshot_layer_carries_machine_readable_problems() -> None:
    bindings = area_bindings(ROOT / "cities" / "new_york", fetcher=upstream(), clock=lambda: NOW)
    twin = build_city_snapshot(NEW_YORK, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE)
    layer = next(item for item in twin.layers if item.capability_id == "river_level")
    [dropped] = [p for p in layer.problems if p.kind == "values_dropped"]
    assert (dropped.count, dropped.subject) == (1, "no_data_or_malfunction")
    assert dropped.message in (layer.error or "")

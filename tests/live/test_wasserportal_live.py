"""Live check that the Wasserportal Berlin still answers in the formats the adapter parses.

Run weekly by .github/workflows/live-check.yml; locally enable with URBANIUM_LIVE_AREA=1.
"""

import os
from pathlib import Path

import pytest

from urbanium.core.discovery import DiscoveryStatus, validate_discovery_result
from urbanium.core.provider import Availability
from urbanium.providers.wasserportal.water_level import (
    WasserportalGaugeDiscovery,
    WasserportalWaterLevelProvider,
    load_wasserportal_config,
)
from urbanium.registry import load_city_definition

ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("URBANIUM_LIVE_AREA") != "1", reason="set URBANIUM_LIVE_AREA=1 to run"
    ),
]


def test_berlin_state_gauges_are_discovered_and_read() -> None:
    city = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
    config = load_wasserportal_config(
        ROOT / "cities" / "berlin" / "providers" / "wasserportal.yaml"
    )
    discovery = WasserportalGaugeDiscovery(config)
    found = discovery.discover(city)
    validate_discovery_result(city, found)
    assert found.status is DiscoveryStatus.AVAILABLE
    assert len(found.entities) >= 10
    assert all("gauge_zero_m" in e.attributes for e in found.entities[:5])
    result = WasserportalWaterLevelProvider(discovery, found.entities[:5]).read()
    assert result.availability in (Availability.AVAILABLE, Availability.DEGRADED)
    assert all(-100 < float(o.value) < 1000 for o in result.observations)


def test_berlin_groundwater_wells_are_joined_and_read() -> None:
    from urbanium.providers.wasserportal.groundwater import (
        WasserportalGroundwaterProvider,
        WasserportalWellDiscovery,
        load_groundwater_config,
    )

    city = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
    path = ROOT / "cities" / "berlin" / "providers" / "wasserportal_groundwater.yaml"
    discovery = WasserportalWellDiscovery(load_groundwater_config(path))
    found = discovery.discover(city)
    validate_discovery_result(city, found)
    assert found.status is DiscoveryStatus.AVAILABLE
    # About a thousand wells log daily; most should have a reading in the last 90 days.
    assert len(found.entities) >= 200
    result = WasserportalGroundwaterProvider(discovery, found.entities).read()
    assert result.availability in (Availability.AVAILABLE, Availability.DEGRADED)
    levels = [o for o in result.observations if o.quantity_id == "groundwater_level"]
    assert all(10 < float(o.value) < 80 for o in levels)

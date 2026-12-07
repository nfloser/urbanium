"""NEA's regional PSI: five regions placed at NEA's label locations, national value kept apart."""

from pathlib import Path

from tests.twin_fixtures import NOW, upstream
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability
from urbanium.providers.datagovsg.regions import (
    DataGovSgRegionDiscovery,
    DataGovSgRegionProvider,
    load_datagovsg_regions_config,
)
from urbanium.registry import CityRegistry

ROOT = Path(__file__).resolve().parents[1]
SINGAPORE = CityRegistry.from_directory(ROOT / "cities").city("singapore")
CONFIG = load_datagovsg_regions_config(
    ROOT / "cities" / "singapore" / "providers" / "regions_datagovsg_psi.yaml"
)


def read(fetch=None):  # type: ignore[no-untyped-def]
    discovery = DataGovSgRegionDiscovery(CONFIG, fetcher=fetch or upstream(), clock=lambda: NOW)
    found = discovery.discover(SINGAPORE)
    return found, DataGovSgRegionProvider(discovery, found.entities).read()


def test_regions_are_placed_at_their_label_location_and_national_is_not_a_region() -> None:
    found, _ = read()
    assert found.status is DiscoveryStatus.AVAILABLE
    assert [e.attributes["region"] for e in found.entities] == [
        "central",
        "east",
        "north",
        "south",
        "west",
    ]
    assert {e.attributes["position"] for e in found.entities} == {"label_location"}


def test_psi_is_the_value_with_its_hourly_series_and_pollutants_as_companions() -> None:
    found, result = read()
    west = next(e for e in found.entities if e.attributes["region"] == "west").location.entity
    psi = sorted(
        (o.observed_at, int(o.value))
        for o in result.observations
        if o.entity == west and o.quantity_id == "psi_24h"
    )
    assert [value for _, value in psi] == [42, 41, 40]
    assert psi[-1][0] == NOW
    quantities = {o.quantity_id for o in result.observations if o.entity == west}
    assert quantities == {"psi_24h", "pm2_5_24h", "pm10_24h"}
    national = {
        o.quantity_id: o.value
        for o in result.observations
        if o.entity.entity_type == "region_network"
    }
    assert national["national_psi_24h"] == 45


def test_a_missing_pollutant_for_one_region_is_not_invented() -> None:
    found, result = read()
    central = next(e for e in found.entities if e.attributes["region"] == "central").location.entity
    assert not any(o.entity == central and o.quantity_id == "pm10_24h" for o in result.observations)
    assert result.availability is Availability.AVAILABLE


def test_an_outage_is_reported() -> None:
    def broken(url: str, timeout: float) -> bytes:
        raise OSError("down")

    found, result = read(broken)
    assert found.status is DiscoveryStatus.UNAVAILABLE
    assert result.availability is Availability.UNAVAILABLE

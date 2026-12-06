"""GBFS stations are found by area and read with their published availability."""

import json
from pathlib import Path

from tests.contracts.provider import ProviderContractCases, assert_provider_contract
from tests.twin_fixtures import NOW
from urbanium.core.discovery import DiscoveryStatus, validate_discovery_result
from urbanium.core.provider import Availability
from urbanium.providers.gbfs.stations import (
    GbfsStationDiscovery,
    GbfsStationProvider,
    load_gbfs_config,
)
from urbanium.registry import load_city_definition

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "gbfs"
BERLIN = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
CONFIG = load_gbfs_config(ROOT / "cities" / "berlin" / "providers" / "gbfs_nextbike.yaml")


def run(info: bytes | Exception, status: bytes | Exception, **overrides: object):  # type: ignore[no-untyped-def]
    def fetch(url: str, timeout: float) -> bytes:
        answer = info if url.endswith("station_information.json") else status
        if isinstance(answer, Exception):
            raise answer
        return answer

    config = CONFIG.model_copy(update=overrides) if overrides else CONFIG
    discovery = GbfsStationDiscovery(config, fetcher=fetch, clock=lambda: NOW)
    result = discovery.discover(BERLIN)
    return result, GbfsStationProvider(discovery, result.entities)


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_stations_inside_the_area_are_kept_nearest_first() -> None:
    result, _ = run(fixture("station_information.json"), fixture("station_status.json"))

    validate_discovery_result(BERLIN, result)
    assert [e.label for e in result.entities] == [
        "Beispielstation Kreuzberg",
        "Beispielstation Mitte",
        "Beispielstation ohne Status",
    ]  # by distance to the area centre; Potsdam lies outside, the unnamed station is skipped
    assert result.entities[1].attributes == {
        "station_id": "1001",
        "operator": "nextbike Berlin",
        "capacity": 10,
    }
    limited, _ = run(
        fixture("station_information.json"), fixture("station_status.json"), max_stations=1
    )
    assert len(limited.entities) == 1


def test_availability_is_taken_as_published_and_gaps_are_said() -> None:
    _, provider = run(fixture("station_information.json"), fixture("station_status.json"))

    read = provider.read()
    assert read.availability is Availability.DEGRADED
    assert read.error is not None
    assert read.error.message == "1 of 3 stations have no status; ignored 1 invalid status entries"
    values = {(o.entity.entity_type, o.quantity_id, str(o.value)) for o in read.observations}
    assert ("bike_station", "bikes_available", "4") in values
    assert ("bike_station", "docks_available", "6") in values
    assert ("bike_station", "not_renting", "1") in values
    assert ("sharing_network", "stations_in_area", "3") in values


def test_outages_are_explicit() -> None:
    down, provider = run(OSError("down"), fixture("station_status.json"))
    assert down.status is DiscoveryStatus.UNAVAILABLE
    assert provider.read().availability is Availability.UNAVAILABLE

    _, no_status = run(fixture("station_information.json"), b"not json")
    assert no_status.read().availability is Availability.UNAVAILABLE


def test_shared_provider_contract() -> None:
    complete = json.loads(fixture("station_status.json"))
    complete["data"]["stations"] = [
        {"station_id": sid, "num_bikes_available": 1} for sid in ("1001", "1002", "1003")
    ]
    assert_provider_contract(
        ProviderContractCases(
            city=BERLIN,
            available=run(fixture("station_information.json"), json.dumps(complete).encode())[1],
            degraded=run(fixture("station_information.json"), fixture("station_status.json"))[1],
            unavailable=run(fixture("station_information.json"), OSError("down"))[1],
        )
    )

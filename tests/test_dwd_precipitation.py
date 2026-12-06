"""DWD 10-minute precipitation: rain gauges by area, sums as published, gaps never dry."""

from datetime import UTC, datetime
from pathlib import Path

from tests.contracts.provider import ProviderContractCases, assert_provider_contract
from tests.twin_fixtures import NOW, rr_archive, upstream
from urbanium.core.discovery import validate_discovery_result
from urbanium.core.provider import Availability, Freshness
from urbanium.providers.dwd.discovery import load_dwd_area_config
from urbanium.providers.dwd.precipitation import (
    DWD_RR_STATION_LIST_URL,
    DwdPrecipitationNetworkProvider,
    DwdRainGaugeDiscovery,
)
from urbanium.registry import load_city_definition

ROOT = Path(__file__).resolve().parents[1]
BERLIN = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
CONFIG = load_dwd_area_config(
    ROOT / "cities" / "berlin" / "providers" / "dwd_precipitation_area.yaml"
)


def gauges(fetch=None):  # type: ignore[no-untyped-def]
    requested: list[str] = []
    inner = fetch or upstream()

    def record(url: str, timeout: float) -> bytes:
        requested.append(url)
        return inner(url, timeout)  # type: ignore[no-any-return]

    result = DwdRainGaugeDiscovery(CONFIG, fetcher=record, clock=lambda: NOW).discover(BERLIN)
    return result, requested


def provider(fetch=None) -> DwdPrecipitationNetworkProvider:  # type: ignore[no-untyped-def]
    result, _ = gauges()
    return DwdPrecipitationNetworkProvider(
        CONFIG, result.entities, fetcher=fetch or upstream(), clock=lambda: NOW
    )


def test_rain_gauges_come_from_the_precipitation_inventory() -> None:
    result, requested = gauges()

    validate_discovery_result(BERLIN, result)
    assert requested == [DWD_RR_STATION_LIST_URL]
    assert {e.location.entity.entity_type for e in result.entities} == {"rain_gauge"}
    assert sorted(e.location.entity.entity_id for e in result.entities) == [
        "dwd_rr_10001",
        "dwd_rr_10002",
        "dwd_rr_10003",
    ]
    assert (
        result.entities[0]
        .location.evidence[0]
        .record_id.startswith("zehn_now_rr_Beschreibung_Stationen.txt:")
    )


def test_ten_minute_sums_are_read_and_missing_values_skipped() -> None:
    read = provider().read()

    assert read.availability is Availability.AVAILABLE
    assert read.freshness is Freshness.FRESH
    gap = [o for o in read.observations if o.entity.entity_id == "dwd_rr_10003"]
    assert len(gap) == 6  # seven rows, one of them -999
    wet = [str(o.value) for o in read.observations if o.entity.entity_id == "dwd_rr_10001"]
    assert wet[-2:] == ["0.40", "0.50"]
    assert {(o.unit, o.quality_scheme) for o in read.observations} == {("mm", "dwd_qn")}


def test_implausible_values_and_silent_gauges_degrade() -> None:
    inner = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        if "_nieder_10002_" in url:
            return rr_archive("10002", [0.0, 99.0])
        if "_nieder_10003_" in url:
            raise OSError("404")
        return inner(url, timeout)  # type: ignore[no-any-return]

    read = provider(fetch).read()
    assert read.availability is Availability.DEGRADED
    assert read.error is not None
    assert (
        read.error.message == "1 of 3 rain gauges returned no values; ignored 1 invalid DWD row(s)"
    )


def test_old_archives_are_stale_and_total_outage_is_unavailable() -> None:
    inner = upstream()

    def old(url: str, timeout: float) -> bytes:
        if "_nieder_" in url:
            sid = url.rsplit("_nieder_", 1)[1][:5]
            return rr_archive(sid, [0.0, 0.1], end=datetime(2026, 11, 23, 5, 0, tzinfo=UTC))
        return inner(url, timeout)  # type: ignore[no-any-return]

    assert provider(old).read().freshness is Freshness.STALE

    def down(url: str, timeout: float) -> bytes:
        raise OSError("down")

    assert provider(down).read().availability is Availability.UNAVAILABLE


def test_shared_provider_contract() -> None:
    inner = upstream()

    def partly(url: str, timeout: float) -> bytes:
        if "_nieder_10003_" in url:
            raise OSError("404")
        return inner(url, timeout)  # type: ignore[no-any-return]

    def down(url: str, timeout: float) -> bytes:
        raise OSError("down")

    assert_provider_contract(
        ProviderContractCases(
            city=BERLIN,
            available=provider(),
            degraded=provider(partly),
            unavailable=provider(down),
        )
    )

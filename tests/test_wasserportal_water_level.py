"""Wasserportal Berlin: the state gauge network, read in m+NHN and stated in cm above gauge zero."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from tests.twin_fixtures import NOW, WASSERPORTAL_FIXTURES, upstream, wasserportal_values
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability, Freshness
from urbanium.providers.wasserportal.water_level import (
    OVERVIEW_URL,
    WasserportalGaugeDiscovery,
    WasserportalWaterLevelProvider,
    load_wasserportal_config,
    single_values,
    values_url,
)
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings
from urbanium.twin.snapshot import DataMode, build_city_snapshot

ROOT = Path(__file__).resolve().parents[1]
BERLIN = CityRegistry.from_directory(ROOT / "cities").city("berlin")
CONFIG = load_wasserportal_config(ROOT / "cities" / "berlin" / "providers" / "wasserportal.yaml")
# A state gauge whose master data names no gauge zero; not in the shared overview fixture.
NO_ZERO_ROW = (
    "<tr><td>5803200</td><td>Wilhelmsruher Damm</td><td>Panke</td><td>Land Berlin</td>"
    "<td>20.11.2026</td><td>40.10</td><td>m+NHN</td><td></td><td>nicht aktuell</td></tr>"
)


def read(fetch=None, cache_dir=None):  # type: ignore[no-untyped-def]
    discovery = WasserportalGaugeDiscovery(
        CONFIG, fetcher=fetch or upstream(), clock=lambda: NOW, cache_dir=cache_dir
    )
    found = discovery.discover(BERLIN)
    return found, WasserportalWaterLevelProvider(discovery, found.entities).read()


def with_overview_row(row: str):  # type: ignore[no-untyped-def]
    inner = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        if url == OVERVIEW_URL:
            page = (WASSERPORTAL_FIXTURES / "overview.html").read_bytes()
            return page.replace(b"</tbody>", row.encode("cp1252") + b"</tbody>")
        return inner(url, timeout)

    return fetch


def test_only_active_gauges_of_the_state_network_are_discovered() -> None:
    found, _ = read()
    assert found.status is DiscoveryStatus.AVAILABLE
    # The inactive gauge and the federal (WSA) gauge, read through PEGELONLINE, are left out.
    assert [e.location.entity.entity_id for e in found.entities] == [
        "wasserportal_5819900",
        "wasserportal_5865900",
    ]
    freibad = found.entities[0]
    assert freibad.label == "Am Freibad"
    assert freibad.attributes["water"] == "Tegeler Fließ"
    assert freibad.attributes["gauge_zero_m"] == 32.31
    assert freibad.attributes["published_unit"] == "m+NHN"
    # UTM 33N 386939 / 5831193 is Hermsdorf, on the Tegeler Fließ.
    point = freibad.location.point
    assert (round(point.latitude, 4), round(point.longitude, 4)) == (52.619, 13.3299)


def test_heights_above_sea_level_become_centimetres_above_gauge_zero() -> None:
    _, result = read()
    assert result.availability is Availability.AVAILABLE
    assert result.freshness is Freshness.FRESH
    freibad = [o for o in result.observations if o.entity.entity_id == "wasserportal_5819900"]
    # 33.40 m+NHN at a gauge zero of 32.31 m+NHN.
    assert freibad[-1].value == Decimal("109.0")
    assert {o.unit for o in result.observations} == {"cm"}
    # The portal's last value at 10:00 CET is 09:00 UTC, all year round.
    assert freibad[-1].observed_at == NOW
    # Every 15-minute value of the last 24 hours.
    assert len(freibad) == 96


def test_portal_times_ignore_daylight_saving_time() -> None:
    summer = NOW.replace(month=7)
    series, _ = single_values(wasserportal_values("5865900", end=summer))
    assert series[-1][0] == summer


def test_values_marked_missing_are_dropped_and_reported() -> None:
    inner = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        payload = inner(url, timeout)
        if "anzeige=d" in url and "station=5865900" in url:
            return payload.replace(b";45,82\n", b";-777\n", 3)
        return payload

    _, result = read(fetch)
    assert result.availability is Availability.DEGRADED
    assert result.error is not None
    [dropped] = result.error.problems
    assert (dropped.kind, dropped.count, dropped.subject) == ("values_dropped", 3, "missing_value")
    assert not any(o.value < 0 for o in result.observations)


def test_a_gauge_without_gauge_zero_is_reported_not_guessed() -> None:
    found, result = read(with_overview_row(NO_ZERO_ROW))
    assert "wasserportal_5803200" in [e.location.entity.entity_id for e in found.entities]
    assert not [o for o in result.observations if o.entity.entity_id == "wasserportal_5803200"]
    assert result.availability is Availability.DEGRADED
    assert result.error is not None
    [skipped] = result.error.problems
    assert (skipped.kind, skipped.subject, skipped.count) == (
        "entities_skipped",
        "no_gauge_zero",
        1,
    )


def test_a_gauge_without_master_data_is_left_out_and_counted() -> None:
    row = NO_ZERO_ROW.replace("5803200", "5899999")
    found, result = read(with_overview_row(row))
    assert "wasserportal_5899999" not in [e.location.entity.entity_id for e in found.entities]
    assert result.error is not None
    [skipped] = result.error.problems
    assert (skipped.kind, skipped.subject) == ("entities_skipped", "no_master_data")


def test_master_data_is_cached_between_builds(tmp_path: Path) -> None:
    read(cache_dir=tmp_path)
    requested: list[str] = []
    inner = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        requested.append(url)
        return inner(url, timeout)

    found, _ = read(fetch, cache_dir=tmp_path)
    assert len(found.entities) == 2
    assert not [url for url in requested if "anzeige=i" in url]


def test_a_download_in_another_unit_is_not_read_as_metres() -> None:
    inner = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        payload = inner(url, timeout)
        if "anzeige=d" in url and "station=5865900" in url:
            return payload.replace(b"Wasserstand in m+NHN", b"Wasserstand in cm")
        return payload

    _, result = read(fetch)
    assert not [o for o in result.observations if o.entity.entity_id == "wasserportal_5865900"]
    assert result.error is not None
    [unreadable] = result.error.problems
    assert (unreadable.kind, unreadable.count) == ("entities_unreadable", 1)


def test_the_overview_being_down_makes_discovery_unavailable() -> None:
    found, result = read(upstream(broken={"messwerte.php"}))
    assert found.status is DiscoveryStatus.UNAVAILABLE
    assert result.availability is Availability.UNAVAILABLE


def test_values_are_asked_for_from_the_start_of_the_portal_day() -> None:
    url = values_url("5819900", NOW - timedelta(hours=24))
    assert url.startswith("https://wasserportal.berlin.de/station.php?anzeige=d&station=5819900")
    # 2026-11-22 09:00 UTC is 10:00 CET on 22 November.
    assert "sdatum=22.11.2026" in url and "smode=c" in url and "sreihe=ew" in url


def test_berlin_agents_see_both_water_level_sources() -> None:
    bindings = area_bindings(ROOT / "cities" / "berlin", fetcher=upstream(), clock=lambda: NOW)
    twin = build_city_snapshot(BERLIN, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE)
    run = next(item for item in twin.agents if item.component_id == "water_level_trend").run
    assert run is not None
    payload = run.outputs[0].payload
    assert isinstance(payload, dict)
    trends = {g["entity"]: g["trend"] for g in payload["gauges"]}  # type: ignore[index, union-attr]
    assert trends["berlin:river_gauge:wasserportal_5819900"] == "rising"
    assert trends["berlin:river_gauge:wasserportal_5865900"] == "steady"
    assert "berlin:river_gauge:pegelonline_580001" in trends
    # The Tegeler Fließ is a water body of its own in the knowledge graph.
    assert any(
        r.assertion.subject.entity_id == "wasserportal_5819900"
        and r.assertion.predicate == "on_water_body"
        and r.assertion.object.entity_id == "water_tegeler_fliess"
        for r in twin.relations
    )

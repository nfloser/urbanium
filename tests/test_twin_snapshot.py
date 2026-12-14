"""The twin snapshot composes discovery, reads, relations and agents for a city."""

import json
from datetime import timedelta
from pathlib import Path

from rdflib import Graph

from tests.twin_fixtures import NOW, upstream
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings, reference_area_sources
from urbanium.twin.cli import load_previous, main
from urbanium.twin.fetching import RecordingFetcher, ReplayFetcher
from urbanium.twin.snapshot import (
    SNAPSHOT_SCHEMA,
    DataMode,
    TwinSnapshot,
    build_city_snapshot,
    build_index,
    project_snapshot,
)

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = CityRegistry.from_directory(ROOT / "cities")


def snapshot(city_id: str, fetch=None) -> TwinSnapshot:  # type: ignore[no-untyped-def]
    city = REGISTRY.city(city_id)
    fetcher = fetch or upstream()
    bindings = area_bindings(ROOT / "cities" / city_id, fetcher=fetcher, clock=lambda: NOW)
    sources = reference_area_sources(ROOT / "cities" / city_id, fetcher=fetcher, clock=lambda: NOW)
    return build_city_snapshot(
        city, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE, area_sources=sources
    )


def test_berlin_snapshot_contains_located_entities_with_latest_values_and_series() -> None:
    twin = snapshot("berlin")

    assert twin.schema_id == SNAPSHOT_SCHEMA
    assert twin.city.id == "berlin"
    layers = {layer.capability_id: layer for layer in twin.layers}
    assert layers["weather"].availability == "available"
    assert layers["weather"].entity_count == 3
    assert layers["river_level"].availability == "available"

    station = next(e for e in twin.entities if e.entity_id == "dwd_station_10001")
    assert station.label == "Beispielstation Mitte"
    assert (station.latitude, station.longitude) == (52.52, 13.40)
    assert station.latest is not None
    assert station.latest.value == "3.4"
    assert station.latest.unit == "Cel"
    assert station.freshness == "fresh"
    assert [point[1] for point in station.series] == ["3.0", "3.2", "3.4"]
    assert station.evidence[0].source_id == "dwd_open_data"


def test_agents_run_on_the_snapshot_and_keep_provenance() -> None:
    twin = snapshot("berlin")
    runs = {item.component_id: item for item in twin.agents}

    spread = runs["temperature_spread"]
    assert spread.resolved is True
    assert spread.run is not None and spread.run.status.value == "available"
    payload = spread.run.outputs[0].payload
    assert isinstance(payload, dict) and payload["station_count"] == 3
    assert spread.run.provenance.inputs[0].capability_id == "weather"

    trend = runs["water_level_trend"].run
    assert trend is not None
    gauges = {item["entity"]: item for item in trend.outputs[0].payload["gauges"]}  # type: ignore[index]
    assert gauges["berlin:river_gauge:pegelonline_580001"]["trend"] == "rising"
    assert gauges["berlin:river_gauge:pegelonline_580002"]["trend"] == "steady"


def test_relations_link_gauges_to_waters_and_nearest_stations() -> None:
    twin = snapshot("berlin")
    predicates = {(r.assertion.subject.entity_id, r.assertion.predicate) for r in twin.relations}

    assert ("pegelonline_580001", "on_water_body") in predicates
    assert ("pegelonline_580001", "nearest_weather_station") in predicates
    assert ("dwd_station_10001", "located_in") in predicates


def test_a_city_with_one_station_explains_why_the_spread_is_unanswerable() -> None:
    twin = snapshot("mainz")
    runs = {item.component_id: item for item in twin.agents}

    run = runs["temperature_spread"].run
    assert run is not None and run.status.value == "unavailable"
    assert run.problems[0].code == "insufficient_aligned_stations"
    # Mainz' area has no synthetic gauge: an empty discovery stays empty.
    layers = {layer.capability_id: layer for layer in twin.layers}
    assert layers["river_level"].entity_count == 0
    assert layers["river_level"].availability == "unavailable"


# Both of Berlin's water-level sources: PEGELONLINE's station list and the Wasserportal.
WATER_SOURCES = {"stations.json", "wasserportal.berlin.de"}


def test_source_outage_is_reported_and_never_filled_in() -> None:
    twin = snapshot("berlin", upstream(broken=WATER_SOURCES))

    layers = {layer.capability_id: layer for layer in twin.layers}
    assert layers["river_level"].availability == "unavailable"
    assert layers["river_level"].discovery_status == "unavailable"
    assert layers["river_level"].error is not None
    assert not [e for e in twin.entities if e.entity_type == "river_gauge"]
    trend = next(item for item in twin.agents if item.component_id == "water_level_trend")
    assert trend.run is None
    assert trend.skipped_reason == "no runtime read for capability 'river_level'"


def test_station_without_data_is_kept_as_entity_without_value() -> None:
    twin = snapshot("berlin", upstream(broken={"_TU_10003_"}))

    station = next(e for e in twin.entities if e.entity_id == "dwd_station_10003")
    assert station.latest is None
    assert station.series == []
    assert station.freshness == "no_data"
    weather = next(layer for layer in twin.layers if layer.capability_id == "weather")
    assert weather.availability == "degraded"


def test_snapshot_round_trips_and_projects_to_rdf_with_geometry() -> None:
    twin = snapshot("berlin")
    restored = TwinSnapshot.model_validate_json(twin.model_dump_json())
    assert restored == twin

    graph = project_snapshot(twin)
    turtle = graph.serialize(format="turtle")
    reparsed = Graph().parse(data=turtle, format="turtle")
    assert len(reparsed) == len(graph)
    assert "POINT(13.4 52.52)" in turtle
    assert "Beispielstation Mitte" in turtle


def test_index_summarises_every_city() -> None:
    twins = [snapshot("berlin"), snapshot("mainz")]

    index = build_index(twins, generated_at=NOW, data_mode=DataMode.LIVE)

    assert [item.id for item in index.cities] == ["berlin", "mainz"]
    assert index.cities[0].entity_count == len(twins[0].entities)


def test_recording_replays_to_an_identical_snapshot(tmp_path: Path) -> None:
    recorder = RecordingFetcher(upstream(), tmp_path)
    live = snapshot("berlin", recorder)
    recorder.write_manifest(NOW)

    replayed = snapshot("berlin", ReplayFetcher(tmp_path))

    assert replayed.entities == live.entities
    assert replayed.agents == live.agents


def test_replay_of_an_unrecorded_url_behaves_like_an_outage(tmp_path: Path) -> None:
    recorder = RecordingFetcher(upstream(), tmp_path)
    recorder.write_manifest(NOW)  # nothing recorded

    twin = snapshot("berlin", ReplayFetcher(tmp_path))

    assert {layer.availability for layer in twin.layers} == {"unavailable"}
    assert twin.entities == []


def test_cli_builds_index_city_json_and_turtle_from_a_replay(tmp_path: Path) -> None:
    recording = tmp_path / "recording"
    recorder = RecordingFetcher(upstream(), recording)
    for city_id in ("berlin", "mainz"):
        snapshot(city_id, recorder)
    manifest = recorder.write_manifest(NOW)
    (recording / "manifest.json").write_text(
        manifest.model_copy(update={"synthetic": True}).model_dump_json(), encoding="utf-8"
    )
    out = tmp_path / "data"

    exit_code = main(
        [
            "build",
            "--cities",
            str(ROOT / "cities"),
            "--out",
            str(out),
            "--replay",
            str(recording),
            "--only",
            "berlin",
            "--only",
            "mainz",
        ]
    )

    assert exit_code == 0
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    assert index["data_mode"] == "synthetic"
    assert [city["id"] for city in index["cities"]] == ["berlin", "mainz"]
    berlin = json.loads((out / "berlin.json").read_text(encoding="utf-8"))
    assert berlin["data_mode"] == "synthetic"
    assert berlin["generated_at"] == "2026-11-23T09:00:00Z"
    assert (out / "berlin.ttl").read_text(encoding="utf-8").startswith("@prefix")


# --- last known good ------------------------------------------------------

LATER = NOW + timedelta(hours=1)


def later_snapshot(city_id: str, fetch, previous):  # type: ignore[no-untyped-def]
    city = REGISTRY.city(city_id)
    bindings = area_bindings(ROOT / "cities" / city_id, fetcher=fetch, clock=lambda: LATER)
    return build_city_snapshot(
        city, bindings, clock=lambda: LATER, data_mode=DataMode.LIVE, previous=previous
    )


def test_layer_outage_keeps_the_last_known_values_marked_as_such() -> None:
    before = snapshot("berlin")

    twin = later_snapshot("berlin", upstream(broken=WATER_SOURCES), before)

    gauges = [e for e in twin.entities if e.entity_type == "river_gauge"]
    assert len(gauges) == 4
    assert {e.freshness for e in gauges} == {"last_known"}
    assert all(e.carried_over_from == before.generated_at for e in gauges)
    assert gauges[0].latest == next(e for e in before.entities if e.id == gauges[0].id).latest
    water = [item for item in twin.layers if item.capability_id == "river_level"]
    assert [layer.source_id for layer in water] == ["pegelonline", "wasserportal_berlin"]
    for layer in water:
        assert layer.availability == "unavailable"
        assert layer.carried_over == 2
        assert layer.carried_over_from == before.generated_at
    # Agents never compute on carried values.
    trend = next(item for item in twin.agents if item.component_id == "water_level_trend")
    assert trend.run is None
    # Relations of carried entities come along with them.
    assert any(
        r.assertion.subject.entity_id == "pegelonline_580001"
        and r.assertion.predicate == "on_water_body"
        for r in twin.relations
    )


def test_single_station_without_data_takes_its_previous_value() -> None:
    before = snapshot("berlin")

    twin = later_snapshot("berlin", upstream(broken={"_TU_10003_"}), before)

    station = next(e for e in twin.entities if e.entity_id == "dwd_station_10003")
    assert station.freshness == "last_known"
    assert station.latest is not None and station.latest.value == "2.9"
    fresh = next(e for e in twin.entities if e.entity_id == "dwd_station_10001")
    assert fresh.carried_over_from is None


def test_values_older_than_the_carry_window_are_not_kept() -> None:
    before = snapshot("berlin")
    city = REGISTRY.city("berlin")
    much_later = NOW + timedelta(hours=49)
    bindings = area_bindings(
        ROOT / "cities" / "berlin",
        fetcher=upstream(broken=WATER_SOURCES),
        clock=lambda: much_later,
    )

    twin = build_city_snapshot(
        city, bindings, clock=lambda: much_later, data_mode=DataMode.LIVE, previous=before
    )

    assert not [e for e in twin.entities if e.entity_type == "river_gauge"]


def test_synthetic_or_replayed_values_never_carry_into_live() -> None:
    before = snapshot("berlin").model_copy(update={"data_mode": DataMode.SYNTHETIC})

    twin = later_snapshot("berlin", upstream(broken=WATER_SOURCES), before)

    assert not [e for e in twin.entities if e.entity_type == "river_gauge"]


def test_cli_reads_previous_snapshots(tmp_path: Path) -> None:
    previous = tmp_path / "previous"
    previous.mkdir()
    (previous / "berlin.json").write_text(snapshot("berlin").model_dump_json(), encoding="utf-8")
    (previous / "mainz.json").write_text("not json", encoding="utf-8")

    loaded = load_previous(previous, "berlin")
    assert loaded is not None and loaded.city.id == "berlin"
    assert load_previous(previous, "mainz") is None
    assert load_previous(previous, "koeln") is None


def test_entities_in_the_surroundings_are_flagged() -> None:
    twin = snapshot("berlin")

    assert all(entity.in_surroundings is False for entity in twin.entities)


def test_layers_keep_network_level_figures_as_a_summary() -> None:
    twin = snapshot("berlin")

    transit = next(layer for layer in twin.layers if layer.capability_id == "realtime_transport")
    assert transit.summary["active_service_alerts"] == "2"
    assert transit.summary["named_stops_in_area"] == "2"
    weather = next(layer for layer in twin.layers if layer.capability_id == "weather")
    assert weather.summary == {}


def test_air_quality_layer_shows_the_index_with_its_pollutants_as_companions() -> None:
    twin = snapshot("berlin")

    layer = next(item for item in twin.layers if item.capability_id == "air_quality")
    assert (layer.source_id, layer.quantity_id) == ("uba_air_data", "air_quality_index")
    assert layer.entity_count == 3 and layer.availability == "available"
    mitte = next(e for e in twin.entities if e.entity_id == "uba_debe901")
    assert mitte.latest is not None
    assert (mitte.latest.value, mitte.latest.unit) == ("2", "class")
    assert [value for _, value in mitte.series] == ["2", "2"]
    assert {c.quantity_id: c.value for c in mitte.companions} == {
        "no2": "52",
        "o3": "10",
        "pm10": "26",
        "pm2_5": "15",
    }
    # the companions belong to the same hour as the index
    assert {c.observed_at for c in mitte.companions} == {mitte.latest.observed_at}
    # every other layer keeps its single quantity
    gauge = next(e for e in twin.entities if e.entity_type == "river_gauge")
    assert gauge.companions == []


def test_air_quality_overview_judges_stations_at_one_shared_hour() -> None:
    twin = snapshot("berlin")
    run = next(item for item in twin.agents if item.component_id == "air_quality_overview").run

    assert run is not None and run.status.value == "available"
    payload = run.outputs[0].payload
    assert isinstance(payload, dict)
    # 08:00 UTC has three stations with an index, 09:00 UTC only two
    assert payload["observed_at"] == "2026-11-23T08:00:00Z"
    assert payload["station_count"] == 3
    assert payload["counts"] == {
        "very_good": 1,
        "good": 1,
        "moderate": 1,
        "poor": 0,
        "very_poor": 0,
    }
    assert payload["worst_class"] == "moderate"
    assert payload["worst"] == ["berlin:air_quality_station:uba_debe901"]
    assert payload["not_aligned"] == []
    assert payload["no2_by_station_type"] == [
        {"station_type": "Hintergrund", "stations": 2, "mean": "19.0"},
        {"station_type": "Verkehr", "stations": 1, "mean": "48.0"},
    ]


def test_air_quality_outage_leaves_the_overview_unanswered() -> None:
    twin = snapshot("berlin", upstream(broken={"/airquality/"}))

    layer = next(item for item in twin.layers if item.capability_id == "air_quality")
    assert layer.availability == "unavailable"
    run = next(item for item in twin.agents if item.component_id == "air_quality_overview").run
    assert run is not None and run.status.value == "unavailable"
    assert [problem.code for problem in run.problems] == ["air_quality_unavailable"]
    assert all(e.latest is None for e in twin.entities if e.capability_id == "air_quality")


def test_berlin_delay_layer_ranks_stations_and_keeps_network_figures() -> None:
    twin = snapshot("berlin")

    layer = next(item for item in twin.layers if item.capability_id == "transit_delays")
    assert (layer.source_id, layer.quantity_id) == ("vbb_gtfs_rt", "median_departure_delay")
    assert layer.availability == "degraded"  # one stop id is not in the static inventory
    assert layer.summary == {
        "canceled_trips": "1",
        "departures_with_delay": "6",
        "network_late_share": "17",
        "network_median_delay": "1.0",
        "stations_with_departures": "2",
    }
    stations = [e for e in twin.entities if e.capability_id == "transit_delays"]
    assert {e.entity_type for e in stations} == {"transit_station"}
    spree = next(e for e in stations if e.label == "Beispielhaltestelle Spree")
    assert spree.latest is not None and spree.latest.value == "3.0"
    assert {c.quantity_id: c.value for c in spree.companions} == {
        "departures": "3",
        "late_departure_share": "33",
        "max_departure_delay": "7.0",
    }
    # the same physical stop named in an alert stays a separate entity type
    assert any(e.entity_type == "transport_stop" for e in twin.entities)
    assert len({e.id for e in twin.entities}) == len(twin.entities)


def test_cities_without_the_binding_have_no_delay_layer() -> None:
    twin = snapshot("mainz")

    assert all(layer.capability_id != "transit_delays" for layer in twin.layers)


def test_warn_cells_join_the_snapshot_with_level_and_service_figures() -> None:
    twin = snapshot("berlin")

    layer = next(item for item in twin.layers if item.capability_id == "weather_warnings")
    assert (layer.source_id, layer.quantity_id, layer.entity_count) == (
        "dwd_warnings",
        "warning_level",
        1,
    )
    assert layer.summary == {"cells_in_area": "1", "cells_with_active_warning": "1"}
    cell = next(e for e in twin.entities if e.entity_type == "warn_cell")
    assert cell.latest is not None and cell.latest.value == "1"
    assert cell.attributes["warning_events"] == "Glätte"
    assert {c.quantity_id: c.value for c in cell.companions} == {
        "active_warnings": "1",
        "expected_warnings": "1",
    }


def test_refresh_swaps_in_a_complete_build_and_keeps_the_last_one_as_previous(
    tmp_path: Path,
) -> None:
    from urbanium.twin.cli import BuildOptions, refresh_site

    recording = tmp_path / "recording"
    recorder = RecordingFetcher(upstream(), recording)
    snapshot("berlin", recorder)
    recorder.write_manifest(NOW)
    site = tmp_path / "site"
    options = BuildOptions(
        cities=ROOT / "cities", out=site / "data", history=site / ".history", replay=recording
    )

    refresh_site(site, options, REGISTRY)
    first = json.loads((site / "data" / "index.json").read_text(encoding="utf-8"))
    refresh_site(site, options, REGISTRY)

    assert [city["id"] for city in first["cities"]] == [
        "berlin",
        "dresden",
        "frankfurt",
        "hamburg",
        "koeln",
        "mainz",
        "muenchen",
        "new_york",
        "singapore",
    ]
    assert sorted(path.name for path in site.iterdir()) == [".history", "data"]
    assert (site / "data" / "berlin.json").is_file()


def test_serve_refuses_to_start_without_the_explorer(tmp_path: Path) -> None:
    import pytest

    with pytest.raises(SystemExit) as stopped:
        main(["serve", "--cities", str(ROOT / "cities"), "--explorer", str(tmp_path)])
    assert stopped.value.code == 2


def test_shared_fetcher_asks_once_per_url_and_keeps_no_failures_or_huge_documents() -> None:
    from urbanium.twin.fetching import SharedFetcher

    calls: list[str] = []

    def inner(url: str, timeout: float) -> bytes:
        calls.append(url)
        if url == "fail":
            raise OSError("down")
        return b"x" * (50 if url == "big" else 5)

    shared = SharedFetcher(inner, max_bytes=10)
    assert shared("a", 1.0) == shared("a", 1.0) == b"xxxxx"
    shared("big", 1.0)
    shared("big", 1.0)
    for _ in range(2):
        try:
            shared("fail", 1.0)
        except OSError:
            pass
    assert calls == ["a", "big", "big", "fail", "fail"]
    assert (shared.requests, shared.shared) == (5, 1)


def test_layers_record_the_newest_value_the_source_returned() -> None:
    twin = snapshot("berlin")

    weather = next(layer for layer in twin.layers if layer.capability_id == "weather")
    newest = max(
        e.latest.observed_at for e in twin.entities if e.capability_id == "weather" and e.latest
    )
    assert weather.newest_observation_at == newest
    down = snapshot("berlin", upstream(broken={"/airquality/"}))
    air = next(layer for layer in down.layers if layer.capability_id == "air_quality")
    assert air.newest_observation_at is None


def test_flood_areas_are_drawn_and_related_to_entities_inside_or_near() -> None:
    twin = snapshot("berlin")

    [layer] = twin.area_layers
    assert (layer.capability_id, layer.availability, layer.area_count) == (
        "flood_areas",
        "available",
        2,
    )
    area = next(item for item in twin.areas if item.label == "Beispielgebiet Spree")
    assert area.id == "berlin:flood_area:berlin_flood_areas_example_1"
    assert area.geometry["type"] == "MultiPolygon"
    assert area.attributes["link"] == "https://example.invalid/1"
    assert area.evidence[0].record_id.startswith("ua_uesg:c_ueberschwemmungsgebiete:EXAMPLE_1:")

    inside = {
        rel.assertion.subject.canonical_id
        for rel in twin.relations
        if rel.assertion.predicate == "in_reference_area"
        and rel.assertion.object.canonical_id == area.id
    }
    assert "berlin:weather_station:dwd_station_10001" in inside
    assert all(
        rel.assertion.state_category.value == "derived"
        for rel in twin.relations
        if rel.assertion.predicate in ("in_reference_area", "near_reference_area")
    )


def test_flood_area_exposure_reports_each_area_with_its_rain_and_exposed_entities() -> None:
    twin = snapshot("berlin")
    run = next(item for item in twin.agents if item.component_id == "flood_area_exposure").run
    assert run is not None
    payload = run.outputs[0].payload
    assert isinstance(payload, dict)
    areas = {item["label"]: item for item in payload["areas"]}  # type: ignore[union-attr, index]
    spree = areas["Beispielgebiet Spree"]
    # No rain-related warning in the fixture and 1.5 mm in the last hour: quiet.
    assert spree["status"] == "quiet"
    assert spree["triggers"] == []
    assert spree["rain_mm_last_hour"] == "1.50"
    assert spree["exposed_count"] >= 2
    # No gauge with a complete hour within 5 km: unknown, never read as dry.
    assert areas["Beispielgebiet Ost"]["status"] == "unknown"


def test_a_failed_area_source_keeps_the_earlier_outlines_marked_as_carried() -> None:
    first = snapshot("berlin")
    city = REGISTRY.city("berlin")
    fetch = upstream(broken={"gdi.berlin.de"})
    later = NOW + timedelta(hours=1)
    twin = build_city_snapshot(
        city,
        area_bindings(ROOT / "cities" / "berlin", fetcher=fetch, clock=lambda: later),
        clock=lambda: later,
        data_mode=DataMode.LIVE,
        previous=first,
        area_sources=reference_area_sources(
            ROOT / "cities" / "berlin", fetcher=fetch, clock=lambda: later
        ),
    )
    [layer] = twin.area_layers
    assert layer.availability == "unavailable"
    assert layer.carried_over == 2
    assert all(item.carried_over_from == first.generated_at for item in twin.areas)
    run = next(item for item in twin.agents if item.component_id == "flood_area_exposure").run
    assert run is not None and run.status.value == "unavailable"


def test_a_rain_warning_puts_every_flood_area_on_attention() -> None:
    base = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        payload = base(url, timeout)
        if "Warnungen_Landkreise" in url:
            return payload.replace("GLÄTTE".encode(), b"STARKREGEN")
        return payload

    twin = snapshot("berlin", fetch)
    run = next(item for item in twin.agents if item.component_id == "flood_area_exposure").run
    assert run is not None
    payload = run.outputs[0].payload
    assert isinstance(payload, dict)
    assert payload["rain_warning_events"] == ["Starkregen"]
    assert payload["counts"] == {"attention": 2, "quiet": 0, "unknown": 0}


def test_map_overlays_of_every_city_are_valid_https_wms_layers() -> None:
    from urbanium.twin.snapshot import load_map_overlays

    berlin = load_map_overlays(ROOT / "cities" / "berlin")
    assert {item.id for item in berlin} >= {"heavy_rain_water_depth"}
    for city_dir in (ROOT / "cities").iterdir():
        for item in load_map_overlays(city_dir):
            assert str(item.url).startswith("https://")
    assert load_map_overlays(ROOT / "does-not-exist") == []

"""The API serves the latest built twin snapshots read-only and says when there are none."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.twin_fixtures import upstream
from urbanium.api.app import create_app
from urbanium.registry import CityRegistry
from urbanium.twin.cli import BuildOptions, build_site
from urbanium.twin.fetching import RecordingFetcher

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = CityRegistry.from_directory(ROOT / "cities")


@pytest.fixture(scope="module")
def snapshots(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from tests.test_twin_snapshot import snapshot
    from tests.twin_fixtures import NOW

    recording = tmp_path_factory.mktemp("recording")
    recorder = RecordingFetcher(upstream(), recording)
    for city in ("berlin", "mainz"):
        snapshot(city, recorder)
    recorder.write_manifest(NOW)
    out = tmp_path_factory.mktemp("data")
    build_site(
        BuildOptions(cities=ROOT / "cities", out=out, only=("berlin", "mainz"), replay=recording),
        REGISTRY,
    )
    return out


def test_index_and_city_snapshot_are_served(snapshots: Path) -> None:
    api = TestClient(create_app(REGISTRY, snapshots=snapshots))

    index = api.get("/api/v1/twin")
    assert index.status_code == 200
    assert index.json()["api_version"] == "1"
    assert [city["id"] for city in index.json()["index"]["cities"]] == ["berlin", "mainz"]

    berlin = api.get("/api/v1/cities/berlin/twin")
    assert berlin.status_code == 200
    body = berlin.json()["snapshot"]
    assert body["schema_id"] == "urbanium.twin-snapshot/1"
    assert {layer["capability_id"] for layer in body["layers"]} >= {"air_quality", "weather"}


def test_capability_filter_limits_layers_entities_relations_and_agents(snapshots: Path) -> None:
    api = TestClient(create_app(REGISTRY, snapshots=snapshots))

    body = api.get("/api/v1/cities/berlin/twin", params={"capability": "air_quality"}).json()
    snapshot = body["snapshot"]
    assert [layer["capability_id"] for layer in snapshot["layers"]] == ["air_quality"]
    assert {e["capability_id"] for e in snapshot["entities"]} == {"air_quality"}
    assert [agent["component_id"] for agent in snapshot["agents"]] == ["air_quality_overview"]
    assert all(
        relation["assertion"]["subject"]["entity_type"] == "air_quality_station"
        for relation in snapshot["relations"]
    )

    unknown = api.get("/api/v1/cities/berlin/twin", params={"capability": "tides"})
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "capability_not_found"


def test_turtle_is_served_as_text_turtle(snapshots: Path) -> None:
    api = TestClient(create_app(REGISTRY, snapshots=snapshots))

    turtle = api.get("/api/v1/cities/berlin/twin.ttl")
    assert turtle.status_code == 200
    assert turtle.headers["content-type"].startswith("text/turtle")
    assert b"geo:asWKT" in turtle.content or b"asWKT" in turtle.content


def test_missing_snapshots_are_explicit_problems(snapshots: Path, tmp_path: Path) -> None:
    unconfigured = TestClient(create_app(REGISTRY))
    assert unconfigured.get("/api/v1/twin").status_code == 503
    assert unconfigured.get("/api/v1/twin").json()["code"] == "twin_not_configured"

    empty = TestClient(create_app(REGISTRY, snapshots=tmp_path))
    response = empty.get("/api/v1/cities/berlin/twin")
    assert response.status_code == 503 and response.json()["code"] == "twin_not_built"

    served = TestClient(create_app(REGISTRY, snapshots=snapshots))
    # Hamburg exists but was not built in this directory
    assert served.get("/api/v1/cities/hamburg/twin").json()["code"] == "twin_not_built"
    assert served.get("/api/v1/cities/atlantis/twin").json()["code"] == "city_not_found"


def test_openapi_lists_the_twin_routes() -> None:
    paths = create_app(REGISTRY).openapi()["paths"]
    assert {
        "/api/v1/twin",
        "/api/v1/cities/{city_id}/twin",
        "/api/v1/cities/{city_id}/twin.ttl",
    } <= set(paths)

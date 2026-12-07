"""Counting published points per grid cell (Singapore's available taxis)."""

from pathlib import Path

from tests.twin_fixtures import NOW, taxi_feed, upstream
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability
from urbanium.providers.geojson.point_grid import (
    Grid,
    PointGridDiscovery,
    PointGridProvider,
    load_point_grid_config,
)
from urbanium.registry import CityRegistry

ROOT = Path(__file__).resolve().parents[1]
SINGAPORE = CityRegistry.from_directory(ROOT / "cities").city("singapore")
CONFIG = load_point_grid_config(
    ROOT / "cities" / "singapore" / "providers" / "point_grid_taxis.yaml"
)


def read(fetch=None):  # type: ignore[no-untyped-def]
    discovery = PointGridDiscovery(CONFIG, fetcher=fetch or upstream(), clock=lambda: NOW)
    found = discovery.discover(SINGAPORE)
    return found, PointGridProvider(discovery, found.entities).read()


def test_points_are_counted_per_cell_and_only_occupied_cells_are_listed() -> None:
    found, result = read()
    assert found.status is DiscoveryStatus.AVAILABLE
    assert len(found.entities) == 2
    counts = sorted(int(o.value) for o in result.observations if o.quantity_id == "taxis_available")
    assert counts == [1, 3]
    cell = found.entities[0]
    assert cell.location.state_category.value == "derived"
    assert cell.attributes["position"] == "cell_centre"
    south, north = cell.attributes["south"], cell.attributes["north"]
    assert isinstance(south, float) and isinstance(north, float)
    assert south < cell.location.point.latitude < north


def test_feed_totals_and_invalid_points_are_reported() -> None:
    _, result = read()
    summary = {
        o.quantity_id: int(o.value)
        for o in result.observations
        if o.entity.entity_type == "point_feed"
    }
    assert summary == {
        "points_in_area": 4,
        "points_in_feed": 5,
        "cells_with_points": 2,
        "total_stated_by_source": 5,
    }
    assert result.availability is Availability.DEGRADED
    assert result.error is not None and "1 invalid" in result.error.message


def test_the_source_time_stamp_is_the_observation_time() -> None:
    _, result = read(lambda url, timeout: taxi_feed())
    assert {o.observed_at for o in result.observations} == {NOW}


def test_grid_cells_are_square_in_kilometres() -> None:
    assert SINGAPORE.area is not None
    grid = Grid(SINGAPORE.area, 2.0)
    south, west, north, east = grid.bounds(0, 0)
    assert round((north - south) * 111.32, 2) == 2.0
    assert grid.cell(103.0, 1.3) is None


def test_an_outage_is_reported() -> None:
    def broken(url: str, timeout: float) -> bytes:
        raise OSError("down")

    found, result = read(broken)
    assert found.status is DiscoveryStatus.UNAVAILABLE
    assert result.availability is Availability.UNAVAILABLE

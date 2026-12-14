"""Berlin groundwater: latest daily readings from the Wasserportal, positions from the GDI WFS."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from tests.twin_fixtures import NOW, upstream
from urbanium.core.discovery import DiscoveryStatus
from urbanium.core.provider import Availability, Freshness
from urbanium.providers.wasserportal.groundwater import (
    WELLS_WFS_URL,
    WasserportalGroundwaterProvider,
    WasserportalWellDiscovery,
    load_groundwater_config,
)
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings
from urbanium.twin.fetching import FETCH_ROUTES
from urbanium.twin.snapshot import DataMode, build_city_snapshot

ROOT = Path(__file__).resolve().parents[1]
BERLIN = CityRegistry.from_directory(ROOT / "cities").city("berlin")
CONFIG = load_groundwater_config(
    ROOT / "cities" / "berlin" / "providers" / "wasserportal_groundwater.yaml"
)


def read(fetch=None, cache_dir=None, clock=None):  # type: ignore[no-untyped-def]
    discovery = WasserportalWellDiscovery(
        CONFIG, fetcher=fetch or upstream(), clock=clock or (lambda: NOW), cache_dir=cache_dir
    )
    found = discovery.discover(BERLIN)
    return found, WasserportalGroundwaterProvider(discovery, found.entities).read()


def ids(found) -> list[str]:  # type: ignore[no-untyped-def]
    return [e.location.entity.entity_id for e in found.entities]


def test_wells_with_a_recent_reading_and_a_position_in_the_area_are_discovered() -> None:
    found, _ = read()
    assert found.status is DiscoveryStatus.AVAILABLE
    # Well 4 was last read in May (older than 90 days); well 9 has no position in the WFS;
    # well 5 lies far outside Berlin and has no reading.
    assert ids(found) == ["wasserportal_gw_1", "wasserportal_gw_2", "wasserportal_gw_3"]
    first = found.entities[0]
    assert first.attributes["portal_class"] == "extrem niedrig"
    assert first.attributes["portal_class_date"] == "2026-11-22"
    assert first.attributes["confinement"] == "gespannt"
    assert first.attributes["ground_level_m"] == 36.3
    assert 52.3 < first.location.point.latitude < 52.7
    assert 13.0 < first.location.point.longitude < 13.8


def test_readings_keep_their_day_and_the_depth_where_it_is_published() -> None:
    _, result = read()
    by_entity: dict[str, dict[str, Decimal]] = {}
    for o in result.observations:
        by_entity.setdefault(o.entity.entity_id, {})[o.quantity_id] = o.value
        assert o.unit == "m"
    assert by_entity["wasserportal_gw_1"] == {"groundwater_level": Decimal("33.40")}
    assert by_entity["wasserportal_gw_2"] == {
        "groundwater_level": Decimal("34.74"),
        "depth_to_groundwater": Decimal("2.91"),
    }
    first = next(o for o in result.observations if o.entity.entity_id == "wasserportal_gw_1")
    # 22.11.2026 in CET starts at 23:00 UTC the day before.
    assert first.observed_at == datetime(2026, 11, 21, 23, 0, tzinfo=UTC)


def test_the_well_without_a_position_is_reported() -> None:
    _, result = read()
    assert result.availability is Availability.DEGRADED
    assert result.error is not None
    [skipped] = result.error.problems
    assert (skipped.kind, skipped.subject, skipped.count) == ("entities_skipped", "no_position", 1)


def test_freshness_follows_the_newest_daily_reading() -> None:
    _, result = read()
    assert result.freshness is Freshness.FRESH
    _, later = read(clock=lambda: NOW + timedelta(days=20))
    assert later.freshness is Freshness.STALE


def test_well_positions_are_cached_between_builds(tmp_path: Path) -> None:
    read(cache_dir=tmp_path)
    requested: list[str] = []
    inner = upstream()

    def fetch(url: str, timeout: float) -> bytes:
        requested.append(url)
        return inner(url, timeout)

    found, _ = read(fetch, cache_dir=tmp_path)
    assert len(found.entities) == 3
    assert WELLS_WFS_URL not in requested


def test_either_source_being_down_makes_discovery_unavailable() -> None:
    for broken in ("thema=gws", "services/wfs/gwm"):
        found, result = read(upstream(broken={broken}))
        assert found.status is DiscoveryStatus.UNAVAILABLE
        assert result.availability is Availability.UNAVAILABLE


def test_both_upstreams_have_a_live_route() -> None:
    owners = {
        url: next(fetch for prefix, fetch in FETCH_ROUTES if url.startswith(prefix)).__name__
        for url in (WELLS_WFS_URL, "https://wasserportal.berlin.de/messwerte.php?thema=gws")
    }
    assert owners[WELLS_WFS_URL] == "fetch_wfs_json"


def test_berlin_snapshot_shows_wells_with_level_and_depth() -> None:
    bindings = area_bindings(ROOT / "cities" / "berlin", fetcher=upstream(), clock=lambda: NOW)
    twin = build_city_snapshot(BERLIN, bindings, clock=lambda: NOW, data_mode=DataMode.LIVE)
    layer = next(item for item in twin.layers if item.capability_id == "groundwater_level")
    assert (layer.source_id, layer.entity_count) == ("berlin_groundwater", 3)
    well = next(e for e in twin.entities if e.entity_id == "wasserportal_gw_2")
    assert well.latest is not None and well.latest.value == "34.74"
    assert [(c.quantity_id, c.value) for c in well.companions] == [("depth_to_groundwater", "2.91")]
    # Read in early October, so stale against a 14-day window.
    old = next(e for e in twin.entities if e.entity_id == "wasserportal_gw_3")
    assert old.freshness == "stale"


def test_the_portal_class_is_kept_and_mapped_to_a_neutral_class() -> None:
    found, _ = read()
    first = found.entities[0]
    assert (first.attributes["portal_class"], first.attributes["level_class"]) == (
        "extrem niedrig",
        "extremely_low",
    )

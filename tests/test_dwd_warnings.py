"""DWD warn cells covering a city area and the warnings DWD publishes for them."""

import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.contracts.provider import ProviderContractCases, assert_provider_contract
from urbanium.core.discovery import DiscoveryStatus, validate_discovery_result
from urbanium.core.entity import StateCategory
from urbanium.core.provider import Availability, Freshness, ProviderErrorCode
from urbanium.providers.dwd.warnings import (
    DWD_GEOSERVER_URL,
    DwdWarnCellDiscovery,
    DwdWarningsConfigurationError,
    DwdWarningsProvider,
    _label_point,
    fetch_geoserver_json,
    load_dwd_warnings_config,
)
from urbanium.registry import load_city_definition

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "dwd_warnings"
BERLIN = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
CONFIG = load_dwd_warnings_config(ROOT / "cities" / "berlin" / "providers" / "dwd_warnings.yaml")
NOW = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)


def responder(cells: bytes | Exception, warnings: bytes | Exception):  # type: ignore[no-untyped-def]
    requested: list[str] = []

    def fetch(url: str, timeout: float) -> bytes:
        requested.append(url)
        answer = cells if "Warngebiete_Kreise" in url else warnings
        if isinstance(answer, Exception):
            raise answer
        return answer

    return fetch, requested


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def run(cells: bytes | Exception, warnings: bytes | Exception):  # type: ignore[no-untyped-def]
    fetch, requested = responder(cells, warnings)
    discovery = DwdWarnCellDiscovery(CONFIG, fetcher=fetch, clock=lambda: NOW)
    result = discovery.discover(BERLIN)
    return result, DwdWarningsProvider(discovery, result.entities), requested


def test_cells_are_found_by_sample_points_and_kept_inside_the_area() -> None:
    result, _, requested = run(fixture("cells.json"), fixture("warnings.json"))

    validate_discovery_result(BERLIN, result)
    assert result.status is DiscoveryStatus.AVAILABLE
    cell_queries = [url for url in requested if "Warngebiete_Kreise" in url]
    assert len(cell_queries) == 9  # 3 × 3 sample points
    cql = parse_qs(urlsplit(cell_queries[0]).query)["CQL_FILTER"][0]
    assert cql.startswith("CONTAINS(SHAPE, Point(52.")  # latitude first
    assert "%20" in cell_queries[0] and "+" not in cell_queries[0]
    # the second invented cell's outline centre lies outside the area and is dropped
    assert [item.label for item in result.entities] == ["Beispielkreis Stadt"]
    cell = result.entities[0]
    assert cell.location.entity.canonical_id == "berlin:warn_cell:dwd_warncell_111000000"
    assert cell.location.state_category is StateCategory.DERIVED
    assert (cell.location.point.latitude, cell.location.point.longitude) == (52.51, 13.425)
    # one warnings request per cell
    assert [url for url in requested if "Warnungen_Landkreise" in url] == [
        f"{DWD_GEOSERVER_URL}?service=WFS&version=2.0.0&request=GetFeature"
        "&typeName=dwd%3AWarnungen_Landkreise&outputFormat=application%2Fjson"
        "&srsName=EPSG%3A4326&CQL_FILTER=GC_WARNCELLID%3D%27111000000%27"
    ]


def test_warnings_keep_published_severity_and_separate_active_from_expected() -> None:
    result, provider, _ = run(fixture("cells.json"), fixture("warnings.json"))

    assert result.entities[0].attributes == {
        "warncell_id": "111000000",
        "position": "bbox_centre",
        "warning_events": "Glätte",
        "warning_text": "Amtliche WARNUNG vor GLÄTTE",
        "warning_until": "2026-11-23T11:00:00+00:00",
        "expected_events": "Sturmböen",
    }
    read = provider.read()
    # the warning with severity "Unknown" is skipped and counted
    assert read.availability is Availability.DEGRADED
    assert read.error is not None
    assert read.error.message == "ignored 1 incomplete warning(s)"
    values = {(o.entity.entity_type, o.quantity_id): str(o.value) for o in read.observations}
    assert values == {
        ("warn_cell", "warning_level"): "1",
        ("warn_cell", "active_warnings"): "1",
        ("warn_cell", "expected_warnings"): "1",
        ("warning_service", "cells_in_area"): "1",
        ("warning_service", "cells_with_active_warning"): "1",
    }
    assert read.freshness is Freshness.FRESH
    assert {o.observed_at for o in read.observations} == {datetime(2026, 11, 23, 8, 55, tzinfo=UTC)}


def test_no_warning_is_level_zero_and_an_available_answer() -> None:
    empty = json.dumps({"type": "FeatureCollection", "features": []}).encode()
    _, provider, _ = run(fixture("cells.json"), empty)

    read = provider.read()
    assert read.availability is Availability.AVAILABLE
    levels = [str(o.value) for o in read.observations if o.quantity_id == "warning_level"]
    assert levels == ["0"]


def test_an_area_without_cells_is_still_answered() -> None:
    empty = json.dumps({"type": "FeatureCollection", "features": []}).encode()
    result, provider, _ = run(empty, empty)

    assert result.status is DiscoveryStatus.AVAILABLE and result.entities == ()
    read = provider.read()
    assert read.availability is Availability.AVAILABLE
    assert {o.quantity_id: str(o.value) for o in read.observations} == {
        "cells_in_area": "0",
        "cells_with_active_warning": "0",
    }


def test_outages_are_explicit() -> None:
    result, provider, _ = run(OSError("down"), fixture("warnings.json"))
    assert result.status is DiscoveryStatus.UNAVAILABLE
    assert result.error is not None and result.error.code is ProviderErrorCode.UPSTREAM
    assert provider.read().availability is Availability.UNAVAILABLE

    lost, _, _ = run(fixture("cells.json"), OSError("down"))
    assert lost.status is DiscoveryStatus.UNAVAILABLE


def test_label_point_accepts_either_axis_order_and_rejects_the_rest() -> None:
    lon_lat = {"type": "Polygon", "coordinates": [[[13.0, 52.0], [14.0, 53.0]]]}
    lat_lon = {"type": "Polygon", "coordinates": [[[52.0, 13.0], [53.0, 14.0]]]}
    for geometry in (lon_lat, lat_lon):
        point = _label_point(geometry)
        assert point is not None and (point.latitude, point.longitude) == (52.5, 13.5)
    assert _label_point({"type": "Polygon", "coordinates": [[[100.0, 0.0]]]}) is None
    assert _label_point(None) is None


def test_shared_provider_contract() -> None:
    empty = json.dumps({"type": "FeatureCollection", "features": []}).encode()
    assert_provider_contract(
        ProviderContractCases(
            city=BERLIN,
            available=run(fixture("cells.json"), empty)[1],
            degraded=run(fixture("cells.json"), fixture("warnings.json"))[1],
            unavailable=run(OSError("down"), empty)[1],
        )
    )


def test_config_and_fetcher_guard_their_boundaries(tmp_path: Path) -> None:
    path = tmp_path / "w.yaml"
    path.write_text("schema_version: '1'\ncity_id: berlin\nsource_id: x\nradius: 1\n")
    with pytest.raises(DwdWarningsConfigurationError):
        load_dwd_warnings_config(path)
    with pytest.raises(ValueError):
        fetch_geoserver_json("https://example.org/geoserver?x=1", 1.0)


def test_warn_cells_are_cached_for_a_week_while_warnings_stay_fresh(tmp_path: Path) -> None:
    from datetime import timedelta

    clock = {"now": NOW}
    fetch, requested = responder(fixture("cells.json"), fixture("warnings.json"))

    def discover():  # type: ignore[no-untyped-def]
        discovery = DwdWarnCellDiscovery(
            CONFIG, fetcher=fetch, clock=lambda: clock["now"], cache_dir=tmp_path
        )
        return discovery.discover(BERLIN)

    first = discover()
    cells_first = sum("Warngebiete_Kreise" in url for url in requested)
    clock["now"] = NOW + timedelta(days=2)
    second = discover()
    cells_second = sum("Warngebiete_Kreise" in url for url in requested) - cells_first

    assert (cells_first, cells_second) == (9, 0)
    assert sum("Warnungen_Landkreise" in url for url in requested) == 2
    assert [e.label for e in second.entities] == [e.label for e in first.entities]
    # evidence keeps the time the cells were really read
    assert second.entities[0].location.evidence[0].retrieved_at == NOW
    validate_discovery_result(BERLIN, second)

    clock["now"] = NOW + timedelta(days=8)
    discover()
    assert sum("Warngebiete_Kreise" in url for url in requested) == 18


def test_a_broken_cell_cache_is_ignored(tmp_path: Path) -> None:
    (tmp_path / "dwd-warn-cells.json").write_text("{not json", encoding="utf-8")
    fetch, requested = responder(fixture("cells.json"), fixture("warnings.json"))

    result = DwdWarnCellDiscovery(
        CONFIG, fetcher=fetch, clock=lambda: NOW, cache_dir=tmp_path
    ).discover(BERLIN)

    assert result.status is DiscoveryStatus.AVAILABLE
    assert sum("Warngebiete_Kreise" in url for url in requested) == 9

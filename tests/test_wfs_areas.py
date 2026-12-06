"""Reference areas from a WFS: outlines are checked, simplified, bounded and cached."""

import json
from datetime import timedelta
from pathlib import Path

from tests.twin_fixtures import NOW, WFS_AREA_FIXTURES
from urbanium.core.areas import (
    ReferenceAreaStatus,
    polygons_distance_m,
    simplify_ring,
)
from urbanium.core.geometry import Wgs84Point
from urbanium.providers.wfs.areas import WfsAreaConfig, WfsAreaSource, feature_url
from urbanium.registry import CityRegistry

ROOT = Path(__file__).resolve().parents[1]
BERLIN = CityRegistry.from_directory(ROOT / "cities").city("berlin")
CONFIG = WfsAreaConfig(
    city_id="berlin",
    source_id="berlin_flood_areas",
    capability_id="flood_areas",
    entity_type="flood_area",
    endpoint="https://gdi.berlin.de/services/wfs/ua_uesg",
    type_name="ua_uesg:c_ueberschwemmungsgebiete",
    id_property="sen_id",
    label_property="uesg",
    attributes=("link",),
)


def source(payload: bytes, **kwargs) -> WfsAreaSource:  # type: ignore[no-untyped-def]
    calls: list[str] = []

    def fetch(url: str, timeout: float) -> bytes:
        calls.append(url)
        return payload

    made = WfsAreaSource(CONFIG, fetcher=fetch, clock=lambda: NOW, **kwargs)
    made.calls = calls  # type: ignore[attr-defined]
    return made


def test_url_asks_for_geojson_in_wgs84_and_one_feature_more_than_allowed() -> None:
    url = feature_url(CONFIG)
    assert url.startswith("https://gdi.berlin.de/services/wfs/ua_uesg?SERVICE=WFS&VERSION=2.0.0")
    assert "OUTPUTFORMAT=application%2Fjson" in url
    assert "SRSNAME=EPSG%3A4326" in url
    assert "COUNT=51" in url


def test_areas_keep_label_attributes_and_evidence_and_skip_unusable_features() -> None:
    result = source((WFS_AREA_FIXTURES / "flood_areas.json").read_bytes()).load(BERLIN)
    assert result.status is ReferenceAreaStatus.AVAILABLE
    assert [area.label for area in result.areas] == ["Beispielgebiet Spree", "Beispielgebiet Ost"]
    spree = result.areas[0]
    assert spree.attributes["link"] == "https://example.invalid/1"
    assert "link" not in result.areas[1].attributes  # empty values are dropped
    assert spree.contains(Wgs84Point(latitude=52.515, longitude=13.40))
    assert not spree.contains(Wgs84Point(latitude=52.53, longitude=13.40))


def test_latitude_first_answers_are_turned_round() -> None:
    document = json.loads((WFS_AREA_FIXTURES / "flood_areas.json").read_bytes())
    for feature in document["features"]:
        geometry = feature["geometry"]
        if geometry["type"] == "Polygon":
            geometry["coordinates"] = [
                [[y, x] for x, y in ring] for ring in geometry["coordinates"]
            ]
        else:
            geometry["coordinates"] = [
                [[[y, x] for x, y in ring] for ring in polygon]
                for polygon in geometry["coordinates"]
            ]
    result = source(json.dumps(document).encode()).load(BERLIN)
    assert result.areas[0].polygons[0][0][0] == (13.395, 52.505)


def test_an_over_full_layer_is_unavailable_rather_than_cut() -> None:
    feature = json.loads((WFS_AREA_FIXTURES / "flood_areas.json").read_bytes())["features"][0]
    many = {"type": "FeatureCollection", "features": [feature] * 51}
    result = source(json.dumps(many).encode()).load(BERLIN)
    assert result.status is ReferenceAreaStatus.UNAVAILABLE
    assert result.error is not None and "more than 50" in result.error.message


def test_outages_and_non_geojson_are_reported() -> None:
    def broken(url: str, timeout: float) -> bytes:
        raise OSError("down")

    result = WfsAreaSource(CONFIG, fetcher=broken, clock=lambda: NOW).load(BERLIN)
    assert result.status is ReferenceAreaStatus.UNAVAILABLE
    assert source(b"<xml/>").load(BERLIN).status is ReferenceAreaStatus.UNAVAILABLE


def test_simplified_result_is_cached_for_the_configured_days(tmp_path: Path) -> None:
    payload = (WFS_AREA_FIXTURES / "flood_areas.json").read_bytes()
    first = source(payload, cache_dir=tmp_path)
    assert first.load(BERLIN).status is ReferenceAreaStatus.AVAILABLE
    second = source(b"not used", cache_dir=tmp_path)
    assert len(second.load(BERLIN).areas) == 2
    assert second.calls == []  # type: ignore[attr-defined]
    stale = WfsAreaSource(
        CONFIG,
        fetcher=lambda url, timeout: payload,
        clock=lambda: NOW + timedelta(days=8),
        cache_dir=tmp_path,
    ).load(BERLIN)
    assert stale.retrieved_at == NOW + timedelta(days=8)


def test_simplification_drops_points_within_tolerance_and_keeps_the_ring_closed() -> None:
    # A square with a 1 m wobble on one edge.
    ring = [(13.0, 52.0), (13.001, 52.0), (13.002, 52.00001), (13.003, 52.0), (13.003, 52.002),
            (13.0, 52.002), (13.0, 52.0)]  # fmt: skip
    simple = simplify_ring(ring, 5)
    assert simple[0] == simple[-1]
    assert (13.002, 52.00001) not in simple
    assert len(simple) == 5


def test_distance_is_zero_inside_and_metric_outside() -> None:
    square = [[[(13.0, 52.0), (13.01, 52.0), (13.01, 52.01), (13.0, 52.01), (13.0, 52.0)]]]
    assert polygons_distance_m(square, Wgs84Point(latitude=52.005, longitude=13.005)) == 0
    north = polygons_distance_m(square, Wgs84Point(latitude=52.011, longitude=13.005))
    assert 105 < north < 120  # 0.001° latitude ≈ 111 m

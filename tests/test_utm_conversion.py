"""UTM to WGS84 matches PROJ to well below a metre (reference values computed with pyproj)."""

import pytest

from urbanium.core.geometry import utm_to_wgs84


@pytest.mark.parametrize(
    ("easting", "northing", "zone", "south", "latitude", "longitude"),
    [
        # Wasserportal gauge "Am Freibad" on the Tegeler Fließ, ETRS89 / UTM 33N.
        (386939, 5831193, 33, False, 52.6189523, 13.3299014),
        # On the central meridian of zone 33.
        (500000, 5800000, 33, False, 52.3502933, 15.0),
        # Far west of the central meridian, further north.
        (280000, 6400000, 33, False, 57.6882937, 11.3089909),
        # Southern hemisphere (UTM 48S, Jakarta area).
        (700000, 9300000, 48, True, -6.3297133, 106.8080051),
    ],
)
def test_utm_coordinates_convert_like_proj(
    easting: float,
    northing: float,
    zone: int,
    south: bool,
    latitude: float,
    longitude: float,
) -> None:
    point = utm_to_wgs84(easting, northing, zone, south=south)
    assert point.latitude == pytest.approx(latitude, abs=1e-6)
    assert point.longitude == pytest.approx(longitude, abs=1e-6)


def test_zones_outside_1_to_60_are_refused() -> None:
    with pytest.raises(ValueError, match="zone"):
        utm_to_wgs84(500000, 5800000, 61)

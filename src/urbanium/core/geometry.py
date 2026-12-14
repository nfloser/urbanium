"""Dependency-free WGS84 geometry primitives shared by core contracts."""

from math import asin, atan, atan2, atanh, cos, cosh, degrees, radians, sin, sinh, sqrt
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

EARTH_RADIUS_KM = 6371.0088


class Wgs84Point(BaseModel):
    """Latitude/longitude in EPSG:4326 degrees, not an area of coverage."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


def distance_km(a: Wgs84Point, b: Wgs84Point) -> float:
    """Great-circle (haversine) distance on the mean Earth radius."""

    lat1, lon1, lat2, lon2 = map(radians, (a.latitude, a.longitude, b.latitude, b.longitude))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(min(1.0, sqrt(h)))


class CityArea(BaseModel):
    """WGS84 envelope in which a deployment discovers sources.

    The envelope is a deliberately simple search area. It is not an
    administrative boundary and does not imply that every point inside it is
    part of the city or covered by any source.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    south: float = Field(ge=-90, le=90, allow_inf_nan=False)
    west: float = Field(ge=-180, le=180, allow_inf_nan=False)
    north: float = Field(ge=-90, le=90, allow_inf_nan=False)
    east: float = Field(ge=-180, le=180, allow_inf_nan=False)
    # Optional ring around the area that discovery also searches. Entities in
    # it are reported as being in the surroundings, never as in the city.
    surroundings_km: float = Field(default=0, ge=0, le=50, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_orientation(self) -> Self:
        if self.south >= self.north:
            raise ValueError("area south must be below north")
        if self.west >= self.east:
            raise ValueError("area west must be below east (antimeridian spans unsupported)")
        return self

    def contains(self, point: Wgs84Point) -> bool:
        return (
            self.south <= point.latitude <= self.north and self.west <= point.longitude <= self.east
        )

    @property
    def search_envelope(self) -> "CityArea":
        """The area grown by `surroundings_km` on every side (itself without a ring)."""

        if self.surroundings_km == 0:
            return self
        dlat = self.surroundings_km / 111.32
        dlon = self.surroundings_km / (111.32 * max(cos(radians(self.center.latitude)), 0.01))
        return CityArea(
            south=max(-90.0, self.south - dlat),
            west=max(-180.0, self.west - dlon),
            north=min(90.0, self.north + dlat),
            east=min(180.0, self.east + dlon),
        )

    def in_surroundings(self, point: Wgs84Point) -> bool:
        return not self.contains(point) and self.search_envelope.contains(point)

    @property
    def center(self) -> Wgs84Point:
        return Wgs84Point(
            latitude=(self.south + self.north) / 2,
            longitude=(self.west + self.east) / 2,
        )

    @property
    def covering_radius_km(self) -> float:
        """Smallest radius around `center` that reaches every corner."""

        center = self.center
        return max(
            distance_km(center, Wgs84Point(latitude=lat, longitude=lon))
            for lat in (self.south, self.north)
            for lon in (self.west, self.east)
        )


# GRS80, the ellipsoid of ETRS89; ETRS89 and WGS84 differ by well under a metre in Europe.
_GRS80_A = 6378137.0
_GRS80_F = 1 / 298.257222101
_UTM_SCALE = 0.9996
_UTM_FALSE_EASTING = 500000.0
_UTM_FALSE_NORTHING_SOUTH = 10000000.0


def utm_to_wgs84(easting: float, northing: float, zone: int, *, south: bool = False) -> Wgs84Point:
    """Convert UTM coordinates on GRS80 (e.g. ETRS89 / UTM 33N, EPSG:25833) to degrees.

    Uses Krüger's series to sixth order in the third flattening (Karney 2011),
    which is accurate to well below a millimetre inside a zone.
    """

    if not 1 <= zone <= 60:
        raise ValueError("UTM zone must be between 1 and 60")
    n = _GRS80_F / (2 - _GRS80_F)
    big_a = _GRS80_A / (1 + n) * (1 + n**2 / 4 + n**4 / 64 + n**6 / 256)
    beta = (
        n / 2
        - 2 * n**2 / 3
        + 37 * n**3 / 96
        - n**4 / 360
        - 81 * n**5 / 512
        + 96199 * n**6 / 604800,
        n**2 / 48 + n**3 / 15 - 437 * n**4 / 1440 + 46 * n**5 / 105 - 1118711 * n**6 / 3870720,
        17 * n**3 / 480 - 37 * n**4 / 840 - 209 * n**5 / 4480 + 5569 * n**6 / 90720,
        4397 * n**4 / 161280 - 11 * n**5 / 504 - 830251 * n**6 / 7257600,
        4583 * n**5 / 161280 - 108847 * n**6 / 3991680,
        20648693 * n**6 / 638668800,
    )
    xi = (northing - (_UTM_FALSE_NORTHING_SOUTH if south else 0.0)) / (_UTM_SCALE * big_a)
    eta = (easting - _UTM_FALSE_EASTING) / (_UTM_SCALE * big_a)
    xi_p, eta_p = xi, eta
    for j, b in enumerate(beta, start=1):
        xi_p -= b * sin(2 * j * xi) * cosh(2 * j * eta)
        eta_p -= b * cos(2 * j * xi) * sinh(2 * j * eta)
    tau_p = sin(xi_p) / sqrt(sinh(eta_p) ** 2 + cos(xi_p) ** 2)
    longitude = atan2(sinh(eta_p), cos(xi_p))
    # Conformal to geodetic latitude by Newton iteration on tan(latitude).
    e = sqrt(_GRS80_F * (2 - _GRS80_F))
    tau = tau_p
    for _ in range(5):
        sigma = sinh(e * atanh(e * tau / sqrt(1 + tau**2)))
        tau_i = tau * sqrt(1 + sigma**2) - sigma * sqrt(1 + tau**2)
        delta = (
            (tau_p - tau_i)
            / sqrt(1 + tau_i**2)
            * (1 + (1 - e**2) * tau**2)
            / ((1 - e**2) * sqrt(1 + tau**2))
        )
        tau += delta
        if abs(delta) < 1e-14:
            break
    central = radians(6 * zone - 183)
    return Wgs84Point(
        latitude=round(degrees(atan(tau)), 7),
        longitude=round(degrees(central + longitude), 7),
    )

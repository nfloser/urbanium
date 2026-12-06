"""Sourced reference areas: polygons a source publishes as state, not measurements.

A reference area is something like a legally designated flood area. It has an
outline, a label and evidence, but no values over time. Outlines are kept in
WGS84 (longitude, latitude) and may be simplified for display; every derived
statement about them (a point lies inside) says which tolerance it used.
"""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from math import cos, hypot, radians
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from urbanium.core.city import CityDefinition, Identifier
from urbanium.core.entity import EntityReference, EvidenceReference
from urbanium.core.geometry import Wgs84Point
from urbanium.core.provider import ProviderError

# (longitude, latitude), as in GeoJSON.
Position = tuple[float, float]
Ring = list[Position]
# First ring is the outline, any further rings are holes.
Polygon = list[Ring]

METRES_PER_DEGREE = 111_320.0


class ReferenceArea(BaseModel):
    """One sourced area with its outline as a list of polygons."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity: EntityReference
    label: str = Field(min_length=1)
    polygons: list[Polygon] = Field(min_length=1)
    attributes: dict[str, str | int | float | bool] = Field(default_factory=dict)
    evidence: tuple[EvidenceReference, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_outline(self) -> Self:
        for polygon in self.polygons:
            if not polygon:
                raise ValueError("polygon without rings")
            for ring in polygon:
                if len(ring) < 4 or ring[0] != ring[-1]:
                    raise ValueError("rings must be closed and have at least four positions")
                for longitude, latitude in ring:
                    if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
                        raise ValueError("position outside WGS84 range")
        if any(item.city_id != self.entity.city_id for item in self.evidence):
            raise ValueError("evidence city must match area city")
        return self

    def contains(self, point: Wgs84Point) -> bool:
        return any(polygon_contains(polygon, point) for polygon in self.polygons)

    def distance_m(self, point: Wgs84Point) -> float:
        return polygons_distance_m(self.polygons, point)


class ReferenceAreaStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class ReferenceAreaResult(BaseModel):
    """Outcome of reading one reference-area source for a city."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    city_id: Identifier
    source_id: Identifier
    capability_id: Identifier
    status: ReferenceAreaStatus
    areas: tuple[ReferenceArea, ...] = ()
    retrieved_at: datetime | None = None
    error: ProviderError | None = None

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.status is ReferenceAreaStatus.UNAVAILABLE and (self.areas or self.error is None):
            raise ValueError("an unavailable result carries an error and no areas")
        if any(item.entity.city_id != self.city_id for item in self.areas):
            raise ValueError("area city must match the result city")
        ids = [item.entity.canonical_id for item in self.areas]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate area")
        return self


class ReferenceAreaSource(Protocol):
    """Reads the reference areas of one source for one city."""

    @property
    def source_id(self) -> str: ...

    @property
    def capability_id(self) -> str: ...

    def load(self, city: CityDefinition) -> ReferenceAreaResult: ...


def polygons_distance_m(polygons: Sequence[Polygon], point: Wgs84Point) -> float:
    """0 inside, otherwise the distance to the nearest edge (local planar approximation)."""

    if any(polygon_contains(polygon, point) for polygon in polygons):
        return 0.0
    return min(ring_distance_m(ring, point) for polygon in polygons for ring in polygon)


def polygon_contains(polygon: Polygon, point: Wgs84Point) -> bool:
    """Even-odd rule over the outline and its holes; points on an edge count as inside."""

    if not ring_contains(polygon[0], point):
        return False
    return not any(ring_contains(hole, point) for hole in polygon[1:])


def ring_contains(ring: Sequence[Position], point: Wgs84Point) -> bool:
    x, y = point.longitude, point.latitude
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False):
        if _on_segment(x, y, x1, y1, x2, y2):
            return True
        if (y1 > y) != (y2 > y):
            crossing = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < crossing:
                inside = not inside
    return inside


def _on_segment(x: float, y: float, x1: float, y1: float, x2: float, y2: float) -> bool:
    cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
    if abs(cross) > 1e-12:
        return False
    return min(x1, x2) - 1e-12 <= x <= max(x1, x2) + 1e-12 and (
        min(y1, y2) - 1e-12 <= y <= max(y1, y2) + 1e-12
    )


def ring_distance_m(ring: Sequence[Position], point: Wgs84Point) -> float:
    """Shortest distance from the point to the ring's edges, in metres."""

    scale = cos(radians(point.latitude))

    def local(position: Position) -> tuple[float, float]:
        return (
            (position[0] - point.longitude) * METRES_PER_DEGREE * scale,
            (position[1] - point.latitude) * METRES_PER_DEGREE,
        )

    best = float("inf")
    for a, b in zip(ring, ring[1:], strict=False):
        (ax, ay), (bx, by) = local(a), local(b)
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length))
        best = min(best, hypot(ax + t * dx, ay + t * dy))
    return best


def simplify_ring(ring: Ring, tolerance_m: float) -> Ring:
    """Douglas–Peucker on a closed ring, in a local metric frame; keeps it closed.

    Returns the ring unchanged when it is already small; returns an empty list
    when simplification would leave fewer than three distinct corners, so the
    caller can drop slivers instead of drawing a line.
    """

    if tolerance_m <= 0 or len(ring) <= 4:
        return list(ring)
    latitude = sum(p[1] for p in ring) / len(ring)
    scale = cos(radians(latitude))
    points = [(x * METRES_PER_DEGREE * scale, y * METRES_PER_DEGREE) for x, y in ring]
    # Split the closed ring at the vertex farthest from the first, then simplify both halves.
    far = max(
        range(len(points)),
        key=lambda i: hypot(points[i][0] - points[0][0], points[i][1] - points[0][1]),
    )
    keep = {0, far, len(points) - 1}
    _douglas_peucker(points, 0, far, tolerance_m, keep)
    _douglas_peucker(points, far, len(points) - 1, tolerance_m, keep)
    result = [ring[i] for i in sorted(keep)]
    if len({p for p in result}) < 3:
        return []
    if result[0] != result[-1]:
        result.append(result[0])
    return result


def _douglas_peucker(
    points: list[tuple[float, float]], first: int, last: int, tolerance: float, keep: set[int]
) -> None:
    stack = [(first, last)]
    while stack:
        start, end = stack.pop()
        if end - start < 2:
            continue
        (ax, ay), (bx, by) = points[start], points[end]
        dx, dy = bx - ax, by - ay
        length = hypot(dx, dy)
        index, worst = -1, -1.0
        for i in range(start + 1, end):
            px, py = points[i]
            if length == 0:
                distance = hypot(px - ax, py - ay)
            else:
                distance = abs(dy * (px - ax) - dx * (py - ay)) / length
            if distance > worst:
                index, worst = i, distance
        if worst > tolerance:
            keep.add(index)
            stack.append((start, index))
            stack.append((index, end))


def simplify_polygons(
    polygons: list[Polygon], tolerance_m: float, digits: int = 6
) -> list[Polygon]:
    """Simplify every ring, round positions, drop rings and polygons that collapse."""

    result: list[Polygon] = []
    for polygon in polygons:
        rings: Polygon = []
        for ring in polygon:
            simple = [
                (round(x, digits), round(y, digits)) for x, y in simplify_ring(ring, tolerance_m)
            ]
            if len(simple) >= 4 and len(set(simple)) >= 3:
                rings.append(simple)
            elif not rings:
                break  # the outline collapsed: drop the polygon with its holes
        if rings:
            result.append(rings)
    return result


def position_count(polygons: Sequence[Polygon]) -> int:
    return sum(len(ring) for polygon in polygons for ring in polygon)

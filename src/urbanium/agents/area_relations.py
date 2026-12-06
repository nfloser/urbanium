"""Which discovered entities lie in or next to a sourced reference area.

Two derived edges, each resting on the entity's location evidence and the
area's outline evidence:

* `in_reference_area` — the sourced point lies inside the (simplified) outline;
* `near_reference_area` — it lies outside but within NEAR_M of the outline.

The outline is a simplified drawing of the source's polygon, and a point is
where the source puts an entity, not its footprint. Both edges are therefore
screening statements ("worth a look"), not legal or engineering findings.
"""

from collections.abc import Iterable
from datetime import datetime

from pydantic import JsonValue

from urbanium.agents.relations import DerivedRelation
from urbanium.core.areas import ReferenceAreaResult, ReferenceAreaStatus
from urbanium.core.city import CityDefinition
from urbanium.core.discovery import DiscoveredEntity, DiscoveryResult, DiscoveryStatus
from urbanium.core.entity import RelationshipAssertion, StateCategory

NEAR_M = 100.0


def derive_area_relations(
    city: CityDefinition,
    areas: Iterable[ReferenceAreaResult],
    discoveries: Iterable[DiscoveryResult],
    *,
    asserted_at: datetime,
) -> tuple[DerivedRelation, ...]:
    entities: list[DiscoveredEntity] = []
    for result in discoveries:
        if result.city_id != city.id:
            raise ValueError("discovery result does not belong to the city")
        if result.status is DiscoveryStatus.AVAILABLE:
            entities.extend(result.entities)
    relations: list[DerivedRelation] = []
    for area_result in areas:
        if area_result.city_id != city.id:
            raise ValueError("area result does not belong to the city")
        if area_result.status is not ReferenceAreaStatus.AVAILABLE:
            continue
        for area in area_result.areas:
            for item in entities:
                distance = area.distance_m(item.location.point)
                if distance > NEAR_M:
                    continue
                inside = distance == 0
                relations.append(
                    DerivedRelation(
                        assertion=RelationshipAssertion(
                            subject=item.location.entity,
                            predicate="in_reference_area" if inside else "near_reference_area",
                            object=area.entity,
                            state_category=StateCategory.DERIVED,
                            asserted_at=asserted_at,
                            evidence=item.location.evidence + area.evidence,
                        ),
                        method="point_in_polygon"
                        if inside
                        else f"within_{int(NEAR_M)}_m_of_outline",
                        distance_km=round(distance / 1000, 3),
                        object_label=area.label,
                    )
                )
    return tuple(sorted(relations, key=lambda relation: relation.assertion.canonical_id))


def area_input_payload(
    result: ReferenceAreaResult,
    relations: Iterable[DerivedRelation],
    labels: dict[str, str],
    *,
    prepared_at: str,
) -> dict[str, JsonValue]:
    """JSON payload of one area source for components: outlines stay out, exposure goes in."""

    by_area: dict[str, list[JsonValue]] = {}
    for relation in relations:
        if relation.assertion.predicate not in ("in_reference_area", "near_reference_area"):
            continue
        subject = relation.assertion.subject
        by_area.setdefault(relation.assertion.object.canonical_id, []).append(
            {
                "entity": subject.canonical_id,
                "entity_type": subject.entity_type,
                "label": labels.get(subject.canonical_id, subject.entity_id),
                "position": "inside"
                if relation.assertion.predicate == "in_reference_area"
                else "near",
                "distance_m": round((relation.distance_km or 0) * 1000),
            }
        )
    return {
        "prepared_at": prepared_at,
        "source_id": result.source_id,
        "status": result.status.value,
        "error": result.error.message if result.error else None,
        "near_m": int(NEAR_M),
        "areas": [
            {
                "entity": area.entity.canonical_id,
                "label": area.label,
                "outline": [
                    [[list(position) for position in ring] for ring in polygon]
                    for polygon in area.polygons
                ],
                "exposed": sorted(
                    by_area.get(area.entity.canonical_id, []),
                    key=lambda item: str(item["entity"]) if isinstance(item, dict) else "",
                ),
            }
            for area in result.areas
        ],
    }

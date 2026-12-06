"""Summarize the published air-quality index across a city's stations at one shared hour."""

from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from pydantic import JsonValue

from urbanium.agents._inputs import decimal_text, iso, provider_read, source_problems
from urbanium.core.component import (
    CapabilityRequirement,
    ComponentDescriptor,
    ComponentKind,
    ComponentOutput,
    DerivedStateCategory,
)
from urbanium.core.execution import (
    CapabilityInput,
    ComponentExecutionOutcome,
    ComponentRunProblem,
    DerivedOutput,
    RunStatus,
)
from urbanium.core.provider import Availability, Observation

INDEX = "air_quality_index"
CLASSES = ("very_good", "good", "moderate", "poor", "very_poor")
COMPARED_POLLUTANT = "no2"
CLASS_VALUES = frozenset(Decimal(value) for value in range(len(CLASSES)))


class AirQualityOverviewAgent:
    """Count stations per published index class and compare NO₂ by station type.

    Rules:

    - The hour is the latest one at which the most stations reported an index,
      so every station is judged at the same time. Stations without an index at
      that hour are listed as `not_aligned`, never filled in.
    - Index classes are taken exactly as the source published them.
    - NO₂ is averaged per station type (as the source classifies its stations,
      e.g. traffic or background) at the same hour. This describes the network,
      it does not attribute pollution to a cause.
    """

    descriptor = ComponentDescriptor(
        id="air_quality_overview",
        kind=ComponentKind.AGENT,
        version="1",
        inputs=(CapabilityRequirement(capability_id="air_quality", version="1"),),
        outputs=(
            ComponentOutput(
                id="air_quality_overview",
                version="1",
                state_category=DerivedStateCategory.DERIVED,
            ),
        ),
    )

    def run(self, inputs: tuple[CapabilityInput, ...]) -> ComponentExecutionOutcome:
        item = inputs[0]
        result = provider_read(item)
        if result.availability is Availability.UNAVAILABLE:
            return _unavailable("air_quality_unavailable", "no usable air-quality read")

        by_hour: dict[datetime, dict[str, Observation]] = defaultdict(dict)
        pollutant: dict[datetime, dict[str, Decimal]] = defaultdict(dict)
        for observation in result.observations:
            entity = observation.entity.canonical_id
            if (
                observation.quantity_id == INDEX
                and observation.unit == "class"
                and observation.value in CLASS_VALUES
            ):
                by_hour[observation.observed_at][entity] = observation
            elif observation.quantity_id == COMPARED_POLLUTANT:
                pollutant[observation.observed_at][entity] = observation.value
        if not by_hour:
            return _unavailable("no_index", "no station reported an index in this read")

        most = max(len(stations) for stations in by_hour.values())
        hour = max(moment for moment, stations in by_hour.items() if len(stations) == most)
        aligned = by_hour[hour]
        reporting = {entity for stations in by_hour.values() for entity in stations}

        counts = dict.fromkeys(CLASSES, 0)
        stations: list[JsonValue] = []
        for entity in sorted(aligned):
            observation = aligned[entity]
            label = CLASSES[int(observation.value)]
            counts[label] += 1
            stations.append(
                {
                    "entity": entity,
                    "class": label,
                    "index": decimal_text(observation.value),
                    "incomplete": observation.quality_code == "incomplete",
                }
            )
        worst = max(int(aligned[entity].value) for entity in aligned)
        worst_entities: list[JsonValue] = [
            entity for entity in sorted(aligned) if int(aligned[entity].value) == worst
        ]
        not_aligned: list[JsonValue] = [entity for entity in sorted(reporting - set(aligned))]

        types = _station_types(item.payload)
        groups: dict[str, list[Decimal]] = defaultdict(list)
        for entity, value in pollutant.get(hour, {}).items():
            groups[types.get(entity, "unknown")].append(value)
        no2_by_type: list[JsonValue] = [
            {
                "station_type": name,
                "stations": len(values),
                "mean": decimal_text(sum(values, Decimal(0)) / len(values), "0.1"),
            }
            for name, values in sorted(groups.items())
        ]

        problems = source_problems(result)
        return ComponentExecutionOutcome(
            status=RunStatus.DEGRADED if problems else RunStatus.AVAILABLE,
            outputs=(
                DerivedOutput(
                    id="air_quality_overview",
                    version="1",
                    state_category=DerivedStateCategory.DERIVED,
                    payload={
                        "observed_at": iso(hour),
                        "station_count": len(aligned),
                        "counts": dict(counts),
                        "worst_class": CLASSES[worst],
                        "worst": worst_entities,
                        "stations": stations,
                        "not_aligned": not_aligned,
                        "no2_by_station_type": no2_by_type,
                    },
                ),
            ),
            problems=tuple(problems),
        )


def _station_types(payload: JsonValue) -> dict[str, str]:
    """Station type per entity from the sourced reference context, if published."""

    if not isinstance(payload, dict):
        return {}
    context = payload.get("reference_entities")
    if not isinstance(context, list):
        return {}
    found: dict[str, str] = {}
    for entry in context:
        if not isinstance(entry, dict) or not isinstance(entry.get("entity"), str):
            continue
        attributes = entry.get("attributes")
        if isinstance(attributes, dict) and isinstance(attributes.get("station_type"), str):
            found[str(entry["entity"])] = str(attributes["station_type"])
    return found


def _unavailable(code: str, message: str) -> ComponentExecutionOutcome:
    return ComponentExecutionOutcome(
        status=RunStatus.UNAVAILABLE,
        problems=(ComponentRunProblem(code=code, message=message),),
    )

"""Summarize the published classes of the latest groundwater readings over one period."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from pydantic import JsonValue

from urbanium.agents._inputs import provider_read, source_problems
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
from urbanium.core.provider import Availability

LEVEL = "groundwater_level"
# Source-neutral classes of a reading, dry to wet, as adapters state them in `level_class`.
ORDER = ("extremely_low", "very_low", "low", "normal", "high", "very_high", "extremely_high")
VERY_LOW_OR_BELOW = frozenset({"extremely_low", "very_low"})
PERIOD_DAYS = 14
# Daily readings are counted by calendar day; CET is the day of the only source so far
# (the Wasserportal dates readings in CET without daylight saving time).
PORTAL_TIME = timezone(timedelta(hours=1))


class GroundwaterOverviewAgent:
    """Count wells per class of their latest reading, over one shared period.

    Rules:

    - Readings are daily and many wells are read out every few weeks. Only wells
      whose latest reading falls in the `PERIOD_DAYS` days up to the newest
      reading are counted, so the count describes one period; older readings
      are counted apart (`older_readings`), not mixed in.
    - The class is the source's statement about the reading (`level_class`, as
      the adapter maps it one to one from the published class); Urbanium
      computes no class of its own. Wells without one of the seven classes are
      counted as `unclassified`.
    - Districts are as the source names them. The share of wells at "very low"
      or below describes the network, it is not a drought index.
    """

    descriptor = ComponentDescriptor(
        id="groundwater_overview",
        kind=ComponentKind.AGENT,
        version="1",
        inputs=(CapabilityRequirement(capability_id="groundwater_level", version="1"),),
        outputs=(
            ComponentOutput(
                id="groundwater_overview",
                version="1",
                state_category=DerivedStateCategory.DERIVED,
            ),
        ),
    )

    def run(self, inputs: tuple[CapabilityInput, ...]) -> ComponentExecutionOutcome:
        item = inputs[0]
        result = provider_read(item)
        if result.availability is Availability.UNAVAILABLE:
            return _unavailable("groundwater_unavailable", "no usable groundwater read")
        latest: dict[str, datetime] = {}
        for observation in result.observations:
            if observation.quantity_id != LEVEL:
                continue
            entity = observation.entity.canonical_id
            if entity not in latest or observation.observed_at > latest[entity]:
                latest[entity] = observation.observed_at
        if not latest:
            return _unavailable("no_reading", "no well reported a groundwater level")

        days = {entity: _day(moment) for entity, moment in latest.items()}
        end = max(days.values())
        start = end - timedelta(days=PERIOD_DAYS - 1)
        attributes = _attributes(item.payload)

        counts = dict.fromkeys(ORDER, 0)
        districts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        extremely_low: list[JsonValue] = []
        older = unclassified = 0
        for entity in sorted(days):
            if days[entity] < start:
                older += 1
                continue
            klass = str(attributes.get(entity, {}).get("level_class", ""))
            if klass not in counts:
                unclassified += 1
                continue
            counts[klass] += 1
            district = str(attributes.get(entity, {}).get("district", "")).strip() or "unknown"
            districts[district][0] += 1
            if klass in VERY_LOW_OR_BELOW:
                districts[district][1] += 1
            if klass == "extremely_low":
                extremely_low.append(entity)
        classified = sum(counts.values())
        if not classified:
            return _unavailable("no_class", "no well in the period carries a portal class")
        low = sum(counts[k] for k in VERY_LOW_OR_BELOW)
        share = (Decimal(low) / Decimal(classified)).quantize(Decimal("0.01"), ROUND_HALF_UP)

        problems = source_problems(result)
        return ComponentExecutionOutcome(
            status=RunStatus.DEGRADED if problems else RunStatus.AVAILABLE,
            outputs=(
                DerivedOutput(
                    id="groundwater_overview",
                    version="1",
                    state_category=DerivedStateCategory.DERIVED,
                    payload={
                        "period_start": start.isoformat(),
                        "period_end": end.isoformat(),
                        "well_count": classified,
                        "counts": dict(counts),
                        "very_low_or_below_share": str(share),
                        "extremely_low": extremely_low,
                        "districts": [
                            {"district": name, "wells": wells, "very_low_or_below": dry}
                            for name, (wells, dry) in sorted(
                                districts.items(), key=lambda kv: (-kv[1][1], kv[0])
                            )
                        ],
                        "older_readings": older,
                        "unclassified": unclassified,
                    },
                ),
            ),
            problems=tuple(problems),
        )


def _day(moment: datetime) -> date:
    return moment.astimezone(PORTAL_TIME).date()


def _attributes(payload: JsonValue) -> dict[str, dict[str, JsonValue]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("reference_entities"), list):
        return {}
    found: dict[str, dict[str, JsonValue]] = {}
    for entry in payload["reference_entities"]:  # type: ignore[union-attr]
        if isinstance(entry, dict) and isinstance(entry.get("entity"), str):
            attributes = entry.get("attributes")
            if isinstance(attributes, dict):
                found[str(entry["entity"])] = attributes
    return found


def _unavailable(code: str, message: str) -> ComponentExecutionOutcome:
    return ComponentExecutionOutcome(
        status=RunStatus.UNAVAILABLE,
        problems=(ComponentRunProblem(code=code, message=message),),
    )

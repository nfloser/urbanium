"""Sum the last hour of precipitation per rain gauge at one shared time."""

from collections import defaultdict
from datetime import datetime, timedelta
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
from urbanium.core.provider import Availability

STEP = timedelta(minutes=10)
SLOTS = 6  # one hour of 10-minute sums


class PrecipitationSummaryAgent:
    """Hourly precipitation per gauge, only where all six 10-minute values exist.

    The end time is the latest one at which the most gauges reported. A gauge
    with a gap in that hour gets no sum (`incomplete`); a gap is never read as
    dry and never interpolated.
    """

    descriptor = ComponentDescriptor(
        id="precipitation_summary",
        kind=ComponentKind.AGENT,
        version="1",
        inputs=(CapabilityRequirement(capability_id="precipitation", version="1"),),
        outputs=(
            ComponentOutput(
                id="precipitation_summary",
                version="1",
                state_category=DerivedStateCategory.DERIVED,
            ),
        ),
    )

    def run(self, inputs: tuple[CapabilityInput, ...]) -> ComponentExecutionOutcome:
        result = provider_read(inputs[0])
        if result.availability is Availability.UNAVAILABLE:
            return _unavailable("precipitation_unavailable", "no usable precipitation read")

        values: dict[str, dict[datetime, Decimal]] = defaultdict(dict)
        for observation in result.observations:
            if observation.quantity_id == "precipitation" and observation.unit == "mm":
                values[observation.entity.canonical_id][observation.observed_at] = observation.value
        if not values:
            return _unavailable("precipitation_unavailable", "no precipitation values")

        reporting: dict[datetime, int] = defaultdict(int)
        for series in values.values():
            for moment in series:
                reporting[moment] += 1
        most = max(reporting.values())
        end = max(moment for moment, count in reporting.items() if count == most)
        window = [end - STEP * i for i in range(SLOTS)]

        gauges: list[JsonValue] = []
        sums: dict[str, Decimal] = {}
        for entity in sorted(values):
            series = values[entity]
            if all(moment in series for moment in window):
                total = sum((series[moment] for moment in window), Decimal(0))
                sums[entity] = total
                gauges.append({"entity": entity, "sum_mm": decimal_text(total, "0.01")})
            else:
                gauges.append({"entity": entity, "sum_mm": None})
        if not sums:
            return _unavailable(
                "no_complete_hour", "no gauge has all six 10-minute values for the hour"
            )
        wettest = max(sums.values())
        problems = source_problems(result)
        return ComponentExecutionOutcome(
            status=RunStatus.DEGRADED if problems else RunStatus.AVAILABLE,
            outputs=(
                DerivedOutput(
                    id="precipitation_summary",
                    version="1",
                    state_category=DerivedStateCategory.DERIVED,
                    payload={
                        "window_start": iso(end - STEP * SLOTS),
                        "window_end": iso(end),
                        "gauge_count": len(sums),
                        "wet_gauges": sum(1 for total in sums.values() if total > 0),
                        "max_mm": decimal_text(wettest, "0.01"),
                        "wettest": [e for e in sorted(sums) if sums[e] == wettest]
                        if wettest > 0
                        else [],
                        "mean_mm": decimal_text(sum(sums.values(), Decimal(0)) / len(sums), "0.01"),
                        "incomplete": [e for e in sorted(values) if e not in sums],
                        "gauges": gauges,
                    },
                ),
            ),
            problems=tuple(problems),
        )


def _unavailable(code: str, message: str) -> ComponentExecutionOutcome:
    return ComponentExecutionOutcome(
        status=RunStatus.UNAVAILABLE, problems=(ComponentRunProblem(code=code, message=message),)
    )

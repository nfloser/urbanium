"""Rising gauges set against the rain measured nearby in the same six hours.

Rule (explicit, no causal claim): a gauge counts as `rising_after_rain` when
its six-hour trend is rising (the `water_level_trend@1` rule) and its nearest
rain gauge within RADIUS_KM measured at least RAIN_THRESHOLD_MM over exactly
that window. The rain sum needs every 10-minute value of the window; with a
gap it is unknown, never zero. Rivers respond to rain far upstream and with
delay, so a rising gauge after dry local hours is reported as such, not
explained.
"""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from pydantic import JsonValue

from urbanium.agents._inputs import decimal_text, provider_read
from urbanium.agents.transit_near_high_water import _points
from urbanium.agents.water_level_trend import _trend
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
from urbanium.core.geometry import distance_km
from urbanium.core.provider import Availability, Observation

RADIUS_KM = Decimal(10)
RAIN_THRESHOLD_MM = Decimal(1)
STEP = timedelta(minutes=10)


class RainAndRisingWaterAgent:
    descriptor = ComponentDescriptor(
        id="rain_and_rising_water",
        kind=ComponentKind.AGENT,
        version="1",
        inputs=(
            CapabilityRequirement(capability_id="river_level", version="1"),
            CapabilityRequirement(capability_id="precipitation", version="1"),
        ),
        outputs=(
            ComponentOutput(
                id="rain_and_rising_water",
                version="1",
                state_category=DerivedStateCategory.DERIVED,
            ),
        ),
    )

    def run(self, inputs: tuple[CapabilityInput, ...]) -> ComponentExecutionOutcome:
        by_capability = {item.capability_id: item for item in inputs}
        river_input, rain_input = by_capability["river_level"], by_capability["precipitation"]
        river, rain = provider_read(river_input), provider_read(rain_input)
        if river.availability is Availability.UNAVAILABLE:
            return _unavailable("river_level_unavailable", "no usable water levels")
        if rain.availability is Availability.UNAVAILABLE:
            return _unavailable("precipitation_unavailable", "no usable precipitation")

        levels: dict[str, list[Observation]] = defaultdict(list)
        for obs in river.observations:
            if obs.quantity_id == "water_level" and obs.unit == "cm":
                levels[obs.entity.canonical_id].append(obs)
        amounts: dict[str, dict[datetime, Decimal]] = defaultdict(dict)
        for obs in rain.observations:
            if obs.quantity_id == "precipitation" and obs.unit == "mm":
                amounts[obs.entity.canonical_id][obs.observed_at] = obs.value
        gauge_points = _points(river_input.payload)
        rain_points = {
            key: point for key, point in _points(rain_input.payload).items() if key in amounts
        }

        gauges: list[JsonValue] = []
        counts: dict[str, int] = defaultdict(int)
        for entity in sorted(levels):
            trend = _trend(entity, sorted(levels[entity], key=lambda o: o.observed_at))
            item: dict[str, JsonValue] = {
                "gauge": entity,
                "trend": trend["trend"],
                "change_cm": trend["change"],
                "rain_gauge": None,
                "distance_km": None,
                "rain_mm": None,
                "result": "not_rising",
            }
            if trend["trend"] == "rising":
                item["result"] = "rising_rain_unknown"
                point = gauge_points.get(entity)
                nearest = (
                    min(
                        rain_points.items(),
                        key=lambda kv: (distance_km(point, kv[1]), kv[0]),
                    )
                    if point is not None and rain_points
                    else None
                )
                if nearest is not None and point is not None:
                    distance = Decimal(str(round(distance_km(point, nearest[1]), 3)))
                    if distance <= RADIUS_KM:
                        item["rain_gauge"] = nearest[0]
                        item["distance_km"] = decimal_text(distance)
                        start = _parse(trend["reference_at"])
                        end = _parse(_latest(trend))
                        total = _window_sum(amounts[nearest[0]], start, end)
                        if total is not None:
                            item["rain_mm"] = decimal_text(total, "0.01")
                            item["result"] = (
                                "rising_after_rain"
                                if total >= RAIN_THRESHOLD_MM
                                else "rising_without_rain"
                            )
            counts[str(item["result"])] += 1
            gauges.append(item)
        if not gauges:
            return _unavailable("river_level_unavailable", "no water levels in the read")

        problems = [
            ComponentRunProblem(code="source_degraded", message=part.error.message)
            for part in (river, rain)
            if part.availability is Availability.DEGRADED and part.error is not None
        ]
        payload: dict[str, JsonValue] = {
            "radius_km": decimal_text(RADIUS_KM),
            "rain_threshold_mm": decimal_text(RAIN_THRESHOLD_MM),
            "counts": {
                key: counts.get(key, 0)
                for key in (
                    "rising_after_rain",
                    "rising_without_rain",
                    "rising_rain_unknown",
                    "not_rising",
                )
            },
            "gauges": gauges,
        }
        return ComponentExecutionOutcome(
            status=RunStatus.DEGRADED if problems else RunStatus.AVAILABLE,
            outputs=(
                DerivedOutput(
                    id="rain_and_rising_water",
                    version="1",
                    state_category=DerivedStateCategory.DERIVED,
                    payload=payload,
                ),
            ),
            problems=tuple(problems),
        )


def _latest(trend: dict[str, JsonValue]) -> JsonValue:
    latest = trend["latest"]
    return latest.get("observed_at") if isinstance(latest, dict) else None


def _parse(value: JsonValue) -> datetime | None:
    if not isinstance(value, str):
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _window_sum(
    series: dict[datetime, Decimal], start: datetime | None, end: datetime | None
) -> Decimal | None:
    """Sum of the 10-minute values ending after `start` up to `end`; None with any gap."""

    if start is None or end is None or end <= start:
        return None
    first = start + STEP - timedelta(seconds=start.timestamp() % 600)
    slots = []
    moment = first
    while moment <= end - timedelta(seconds=end.timestamp() % 600):
        slots.append(moment)
        moment += STEP
    if not slots or any(slot not in series for slot in slots):
        return None
    return sum((series[slot] for slot in slots), Decimal(0))


def _unavailable(code: str, message: str) -> ComponentExecutionOutcome:
    return ComponentExecutionOutcome(
        status=RunStatus.UNAVAILABLE, problems=(ComponentRunProblem(code=code, message=message),)
    )

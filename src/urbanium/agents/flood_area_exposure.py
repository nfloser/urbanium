"""Flood areas that deserve attention now, and what lies in or next to them.

Rule (explicit, no forecast, no causal claim). For each sourced flood area:

* `rain_warning` — an active weather warning for the city area names rain or
  thunderstorms (DWD event names such as STARKREGEN, DAUERREGEN, GEWITTER);
* `heavy_rain_measured` — a rain gauge within RAIN_RADIUS_KM of the outline
  measured at least HEAVY_RAIN_MM in the last complete hour (DWD's own
  threshold for a heavy-rain warning is 15 l/m² in one hour).

An area with either trigger is `attention`. Without a trigger it is `quiet`
only when at least one nearby gauge has a complete hour; otherwise `unknown`
(a gap is never read as dry). Entities in or near the area come from the
`in_reference_area`/`near_reference_area` relations, which are screening
statements on sourced points and a simplified outline.
"""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from pydantic import JsonValue

from urbanium.agents._inputs import decimal_text, iso, provider_read
from urbanium.agents.transit_near_high_water import _points
from urbanium.core.areas import Polygon, polygons_distance_m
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

HEAVY_RAIN_MM = Decimal(15)
RAIN_RADIUS_KM = Decimal(5)
STEP = timedelta(minutes=10)
SLOTS = 6
RAIN_EVENT_WORDS = ("regen", "gewitter", "unwetter", "rain", "thunderstorm", "flood")


class FloodAreaExposureAgent:
    descriptor = ComponentDescriptor(
        id="flood_area_exposure",
        kind=ComponentKind.AGENT,
        version="1",
        inputs=(
            CapabilityRequirement(capability_id="flood_areas", version="1"),
            CapabilityRequirement(capability_id="weather_warnings", version="1"),
            CapabilityRequirement(capability_id="precipitation", version="1"),
        ),
        outputs=(
            ComponentOutput(
                id="flood_area_exposure",
                version="1",
                state_category=DerivedStateCategory.DERIVED,
            ),
        ),
    )

    def run(self, inputs: tuple[CapabilityInput, ...]) -> ComponentExecutionOutcome:
        by_capability = {item.capability_id: item for item in inputs}
        areas_payload = by_capability["flood_areas"].payload
        if not isinstance(areas_payload, dict) or areas_payload.get("status") != "available":
            return _unavailable("flood_areas_unavailable", "no flood area outlines in this run")
        raw_areas = areas_payload.get("areas")
        areas = [item for item in _list(raw_areas) if isinstance(item, dict)]
        if not areas:
            return _unavailable("flood_areas_unavailable", "the source lists no flood area here")

        problems: list[ComponentRunProblem] = []
        warnings_input = by_capability["weather_warnings"]
        warnings = provider_read(warnings_input)
        rain_events: list[str] = []
        if warnings.availability is Availability.UNAVAILABLE:
            problems.append(
                ComponentRunProblem(
                    code="weather_warnings_unavailable", message="no usable DWD warnings"
                )
            )
        else:
            rain_events = _rain_events(warnings_input.payload)

        rain_input = by_capability["precipitation"]
        rain = provider_read(rain_input)
        hour: dict[str, Decimal] = {}
        window_end: datetime | None = None
        if rain.availability is Availability.UNAVAILABLE:
            problems.append(
                ComponentRunProblem(code="precipitation_unavailable", message="no usable rain read")
            )
        else:
            hour, window_end = _last_hour(rain_input)
        rain_points = {
            key: point for key, point in _points(rain_input.payload).items() if key in hour
        }

        results: list[JsonValue] = []
        counts: dict[str, int] = defaultdict(int)
        for item in areas:
            outline = _outline(item)
            nearby: list[tuple[Decimal, str, Decimal]] = []
            if outline is not None:
                for gauge, point in rain_points.items():
                    distance = Decimal(str(round(polygons_distance_m(outline, point) / 1000, 3)))
                    if distance <= RAIN_RADIUS_KM:
                        nearby.append((hour[gauge], gauge, distance))
            wettest = max(nearby, key=lambda entry: (entry[0], -entry[2], entry[1]), default=None)
            triggers: list[JsonValue] = []
            if rain_events:
                triggers.append("rain_warning")
            if wettest is not None and wettest[0] >= HEAVY_RAIN_MM:
                triggers.append("heavy_rain_measured")
            status = "attention" if triggers else "quiet" if nearby else "unknown"
            counts[status] += 1
            exposed: list[JsonValue] = [
                entry for entry in _list(item.get("exposed")) if isinstance(entry, dict)
            ]
            results.append(
                {
                    "area": item.get("entity"),
                    "label": item.get("label"),
                    "status": status,
                    "triggers": triggers,
                    "nearby_rain_gauges": len(nearby),
                    "rain_mm_last_hour": decimal_text(wettest[0], "0.01") if wettest else None,
                    "rain_gauge": wettest[1] if wettest else None,
                    "rain_gauge_distance_km": decimal_text(wettest[2]) if wettest else None,
                    "exposed_count": len(exposed),
                    "exposed": exposed,
                }
            )

        problems += [
            ComponentRunProblem(code="source_degraded", message=part.error.message)
            for part in (warnings, rain)
            if part.availability is Availability.DEGRADED and part.error is not None
        ]
        payload: dict[str, JsonValue] = {
            "heavy_rain_mm": decimal_text(HEAVY_RAIN_MM),
            "rain_radius_km": decimal_text(RAIN_RADIUS_KM),
            "near_m": areas_payload.get("near_m"),
            "rain_window_end": iso(window_end) if window_end else None,
            "rain_warning_events": list[JsonValue](rain_events),
            "counts": {key: counts.get(key, 0) for key in ("attention", "quiet", "unknown")},
            "areas": results,
        }
        return ComponentExecutionOutcome(
            status=RunStatus.DEGRADED if problems else RunStatus.AVAILABLE,
            outputs=(
                DerivedOutput(
                    id="flood_area_exposure",
                    version="1",
                    state_category=DerivedStateCategory.DERIVED,
                    payload=payload,
                ),
            ),
            problems=tuple(problems),
        )


def _rain_events(payload: JsonValue) -> list[str]:
    """Active warning events of the city's warn cells that concern rain or thunderstorms."""

    found: dict[str, None] = {}
    context = payload.get("reference_entities") if isinstance(payload, dict) else None
    for item in context if isinstance(context, list) else []:
        attributes = item.get("attributes") if isinstance(item, dict) else None
        events = attributes.get("warning_events") if isinstance(attributes, dict) else None
        if not isinstance(events, str):
            continue
        for event in events.split(", "):
            if any(word in event.casefold() for word in RAIN_EVENT_WORDS):
                found[event] = None
    return sorted(found)


def _last_hour(item: CapabilityInput) -> tuple[dict[str, Decimal], datetime | None]:
    """Complete hourly sums at the latest time most gauges reported (as precipitation_summary)."""

    values: dict[str, dict[datetime, Decimal]] = defaultdict(dict)
    for obs in provider_read(item).observations:
        if obs.quantity_id == "precipitation" and obs.unit == "mm":
            values[obs.entity.canonical_id][obs.observed_at] = obs.value
    reporting: dict[datetime, int] = defaultdict(int)
    for series in values.values():
        for moment in series:
            reporting[moment] += 1
    if not reporting:
        return {}, None
    most = max(reporting.values())
    end = max(moment for moment, count in reporting.items() if count == most)
    window = [end - STEP * i for i in range(SLOTS)]
    sums = {
        entity: sum((series[moment] for moment in window), Decimal(0))
        for entity, series in values.items()
        if all(moment in series for moment in window)
    }
    return sums, end


def _outline(item: dict[str, JsonValue]) -> list[Polygon] | None:
    raw = item.get("outline")
    if not isinstance(raw, list) or not raw:
        return None
    try:
        return [
            [[(float(p[0]), float(p[1])) for p in ring] for ring in polygon]  # type: ignore[index, arg-type, union-attr]
            for polygon in raw
        ]
    except (TypeError, ValueError, IndexError):
        return None


def _list(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def _unavailable(code: str, message: str) -> ComponentExecutionOutcome:
    return ComponentExecutionOutcome(
        status=RunStatus.UNAVAILABLE, problems=(ComponentRunProblem(code=code, message=message),)
    )

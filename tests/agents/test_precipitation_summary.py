"""Hourly precipitation sums need all six 10-minute values; gaps are never dry."""

from datetime import timedelta
from decimal import Decimal

from tests.agents.helpers import BERLIN, NOW, read
from urbanium.agents import PrecipitationSummaryAgent
from urbanium.analysis.observation_inputs import observation_input
from urbanium.core.entity import EntityReference
from urbanium.core.execution import execute_component
from urbanium.core.provider import Observation, ProviderDescriptor

RAIN = ProviderDescriptor(
    city_id="berlin", source_id="dwd_open_data", capability_id="precipitation", adapter_version="1"
)


def series(gauge: str, values: list[str | None]) -> list[Observation]:
    """Values oldest first, the last one ten minutes before NOW; None leaves a gap."""

    out = []
    for index, value in enumerate(values):
        if value is None:
            continue
        out.append(
            Observation(
                city_id="berlin",
                source_id="dwd_open_data",
                capability_id="precipitation",
                entity=EntityReference(city_id="berlin", entity_type="rain_gauge", entity_id=gauge),
                quantity_id="precipitation",
                value=Decimal(value),
                unit="mm",
                observed_at=NOW - timedelta(minutes=10 * (len(values) - index)),
                received_at=NOW,
            )
        )
    return out


def run(*observations: Observation):  # type: ignore[no-untyped-def]
    item = observation_input(BERLIN, RAIN, read(*observations), prepared_at=NOW)
    return execute_component(
        BERLIN, PrecipitationSummaryAgent(), inputs=(item,), executed_at=NOW
    ).run


def test_sums_complete_hours_and_names_the_wettest_gauge() -> None:
    result = run(
        *series("a", ["0.1", "0.2", "0.0", "0.3", "0.4", "0.5", "0.6"]),
        *series("b", ["0", "0", "0", "0", "0", "0", "0"]),
        *series("c", ["0.2", "0.2", None, "0.2", "0.2", "0.2", "0.2"]),
    )

    assert result is not None and result.status.value == "available"
    payload = result.outputs[0].payload
    assert isinstance(payload, dict)
    assert payload["window_end"] == "2026-11-23T08:50:00Z"
    assert payload["window_start"] == "2026-11-23T07:50:00Z"
    assert payload["gauges"] == [
        {"entity": "berlin:rain_gauge:a", "sum_mm": "2.00"},
        {"entity": "berlin:rain_gauge:b", "sum_mm": "0.00"},
        {"entity": "berlin:rain_gauge:c", "sum_mm": None},
    ]
    assert payload["wet_gauges"] == 1 and payload["gauge_count"] == 2
    assert payload["wettest"] == ["berlin:rain_gauge:a"]
    assert payload["incomplete"] == ["berlin:rain_gauge:c"]


def test_a_dry_hour_names_no_wettest_gauge() -> None:
    result = run(*series("b", ["0"] * 6))

    assert result is not None
    payload = result.outputs[0].payload
    assert isinstance(payload, dict)
    assert payload["wet_gauges"] == 0 and payload["wettest"] == []


def test_only_gaps_leave_the_question_unanswered() -> None:
    result = run(*series("c", ["0.1", None, "0.1"]))

    assert result is not None and result.status.value == "unavailable"
    assert [problem.code for problem in result.problems] == ["no_complete_hour"]

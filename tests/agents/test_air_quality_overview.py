"""The air-quality overview counts published classes at one shared hour."""

from datetime import timedelta
from decimal import Decimal

from tests.agents.helpers import BERLIN, NOW, read
from urbanium.agents import AirQualityOverviewAgent
from urbanium.analysis.observation_inputs import observation_input
from urbanium.core.entity import EntityReference
from urbanium.core.execution import execute_component
from urbanium.core.provider import Observation, ProviderDescriptor

AIR = ProviderDescriptor(
    city_id="berlin", source_id="uba_air_data", capability_id="air_quality", adapter_version="1.0.0"
)


def obs(station: str, quantity: str, value: str, hours_ago: int) -> Observation:
    return Observation(
        city_id="berlin",
        source_id="uba_air_data",
        capability_id="air_quality",
        entity=EntityReference(
            city_id="berlin", entity_type="air_quality_station", entity_id=station
        ),
        quantity_id=quantity,
        value=Decimal(value),
        unit="class" if quantity == "air_quality_index" else "µg/m³",
        observed_at=NOW - timedelta(hours=hours_ago),
        received_at=NOW,
    )


def run(*observations: Observation, degraded: str | None = None):  # type: ignore[no-untyped-def]
    item = observation_input(BERLIN, AIR, read(*observations, degraded=degraded), prepared_at=NOW)
    return execute_component(BERLIN, AirQualityOverviewAgent(), inputs=(item,), executed_at=NOW).run


def test_latest_hour_with_most_stations_wins_and_the_rest_is_listed() -> None:
    result = run(
        obs("uba_a", "air_quality_index", "1", 1),
        obs("uba_b", "air_quality_index", "3", 1),
        obs("uba_a", "air_quality_index", "4", 0),  # newer, but only one station
        obs("uba_c", "air_quality_index", "0", 2),
    )

    assert result is not None and result.status.value == "available"
    payload = result.outputs[0].payload
    assert isinstance(payload, dict)
    assert payload["observed_at"] == "2026-11-23T08:00:00Z"
    assert payload["counts"] == {
        "very_good": 0,
        "good": 1,
        "moderate": 0,
        "poor": 1,
        "very_poor": 0,
    }
    assert payload["worst_class"] == "poor"
    assert payload["worst"] == ["berlin:air_quality_station:uba_b"]
    assert payload["not_aligned"] == ["berlin:air_quality_station:uba_c"]
    # no station types in the reference context: NO₂ would be grouped as unknown
    assert payload["no2_by_station_type"] == []


def test_without_any_index_the_question_stays_unanswered() -> None:
    result = run(obs("uba_a", "no2", "30", 0))

    assert result is not None and result.status.value == "unavailable"
    assert [problem.code for problem in result.problems] == ["no_index"]


def test_a_degraded_source_is_carried_into_the_run() -> None:
    result = run(
        obs("uba_a", "air_quality_index", "1", 0), degraded="1 of 2 stations reported nothing"
    )

    assert result is not None and result.status.value == "degraded"
    assert [problem.code for problem in result.problems] == ["source_degraded"]


def test_values_outside_the_published_classes_are_ignored() -> None:
    result = run(
        obs("uba_a", "air_quality_index", "1", 0), obs("uba_b", "air_quality_index", "9", 0)
    )

    assert result is not None
    payload = result.outputs[0].payload
    assert isinstance(payload, dict) and payload["station_count"] == 1

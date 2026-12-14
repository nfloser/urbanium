"""A capability served by several sources reaches agents as one input that keeps every source."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from urbanium.agents._inputs import provider_read
from urbanium.analysis.observation_inputs import combined_input, observation_input
from urbanium.core.discovery import DiscoveredEntity
from urbanium.core.entity import EntityReference, EvidenceReference, StateCategory
from urbanium.core.execution import CapabilityInput
from urbanium.core.provider import (
    Availability,
    Freshness,
    Observation,
    ProviderDescriptor,
    ProviderError,
    ProviderErrorCode,
    ProviderResult,
    SourceProblem,
)
from urbanium.core.spatial import EntityPointLocation, Wgs84Point
from urbanium.registry import CityRegistry

BERLIN = CityRegistry.from_directory(Path(__file__).resolve().parents[1] / "cities").city("berlin")
NOW = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)


def descriptor(source_id: str) -> ProviderDescriptor:
    return ProviderDescriptor(
        city_id="berlin", source_id=source_id, capability_id="river_level", adapter_version="1"
    )


def gauge(source_id: str, gauge_id: str) -> DiscoveredEntity:
    entity = EntityReference(city_id="berlin", entity_type="river_gauge", entity_id=gauge_id)
    return DiscoveredEntity(
        location=EntityPointLocation(
            entity=entity,
            point=Wgs84Point(latitude=52.5, longitude=13.4),
            state_category=StateCategory.REFERENCE,
            asserted_at=NOW,
            evidence=(
                EvidenceReference(
                    city_id="berlin", source_id=source_id, record_id=gauge_id, retrieved_at=NOW
                ),
            ),
        ),
        label=gauge_id,
    )


def level(source_id: str, gauge_id: str, value: str) -> Observation:
    return Observation(
        city_id="berlin",
        source_id=source_id,
        capability_id="river_level",
        entity=gauge(source_id, gauge_id).location.entity,
        quantity_id="water_level",
        value=Decimal(value),
        unit="cm",
        observed_at=NOW,
        received_at=NOW,
    )


def read(source_id: str, result: ProviderResult, gauges: tuple[str, ...] = ()) -> CapabilityInput:
    """The envelope `observation_input` builds, for any source id.

    The registry only binds verified sources, so the envelope of a PEGELONLINE
    read is built for real and its source id swapped for the others.
    """

    real = observation_input(
        BERLIN,
        descriptor("pegelonline"),
        ProviderResult.model_validate(
            result.model_dump(mode="json")
            | {
                "observations": [
                    o.model_copy(update={"source_id": "pegelonline"}).model_dump(mode="json")
                    for o in result.observations
                ]
            }
        ),
        prepared_at=NOW,
        reference=tuple(gauge(source_id, g) for g in gauges),
    )
    assert isinstance(real.payload, dict)
    payload = dict(real.payload)
    payload["provider"] = descriptor(source_id).model_dump(mode="json")
    payload["read"] = result.model_dump(mode="json")
    return real.model_copy(update={"payload": payload})


def available(source_id: str, gauge_id: str) -> ProviderResult:
    return ProviderResult(
        availability=Availability.AVAILABLE,
        freshness=Freshness.FRESH,
        observations=(level(source_id, gauge_id, "100"),),
    )


def test_a_single_source_keeps_its_envelope_unchanged() -> None:
    only = read("pegelonline", available("pegelonline", "a"), ("a",))
    assert combined_input([only]) is only


def test_observations_and_reference_entities_of_every_source_are_kept() -> None:
    merged = combined_input(
        [
            read("pegelonline", available("pegelonline", "a"), ("a",)),
            read("wasserportal", available("wasserportal", "b"), ("b",)),
        ]
    )
    result = provider_read(merged)
    assert result.availability is Availability.AVAILABLE
    assert result.freshness is Freshness.FRESH
    assert {o.source_id for o in result.observations} == {"pegelonline", "wasserportal"}
    assert isinstance(merged.payload, dict)
    references = merged.payload["reference_entities"]
    assert isinstance(references, list)
    assert [r["entity"] for r in references] == [  # type: ignore[index, call-overload]
        "berlin:river_gauge:a",
        "berlin:river_gauge:b",
    ]
    providers = merged.payload["providers"]
    assert isinstance(providers, list)
    assert [p["source_id"] for p in providers] == ["pegelonline", "wasserportal"]  # type: ignore[index, call-overload]
    # The single-source envelope key is not claimed for a merged read.
    assert "provider" not in merged.payload


def test_one_failed_source_degrades_the_input_and_says_which() -> None:
    down = ProviderResult(
        availability=Availability.UNAVAILABLE,
        freshness=Freshness.UNKNOWN,
        error=ProviderError(code=ProviderErrorCode.TIMEOUT, message="timed out"),
    )
    result = provider_read(
        combined_input(
            [read("pegelonline", available("pegelonline", "a")), read("wasserportal", down)]
        )
    )
    assert result.availability is Availability.DEGRADED
    assert result.error is not None
    assert result.error.message == "wasserportal: timed out"
    [problem] = result.error.problems
    assert (problem.kind, problem.subject) == ("source_unavailable", "wasserportal")


def test_problems_of_degraded_sources_are_carried_with_their_kind() -> None:
    silent = SourceProblem(kind="entities_silent", message="1 of 2 gauges silent", count=1)
    degraded = ProviderResult(
        availability=Availability.DEGRADED,
        freshness=Freshness.STALE,
        observations=(level("wasserportal", "b", "90"),),
        error=ProviderError.of(ProviderErrorCode.UPSTREAM, [silent]),
    )
    result = provider_read(
        combined_input(
            [read("pegelonline", available("pegelonline", "a")), read("wasserportal", degraded)]
        )
    )
    assert result.availability is Availability.DEGRADED
    assert result.freshness is Freshness.STALE
    assert result.error is not None
    assert result.error.code is ProviderErrorCode.UPSTREAM
    assert [p.kind for p in result.error.problems] == ["entities_silent"]


def test_all_sources_down_leaves_the_capability_unavailable() -> None:
    def down(message: str) -> ProviderResult:
        return ProviderResult(
            availability=Availability.UNAVAILABLE,
            freshness=Freshness.UNKNOWN,
            error=ProviderError(code=ProviderErrorCode.UPSTREAM, message=message),
        )

    result = provider_read(
        combined_input([read("pegelonline", down("HTTP 500")), read("wasserportal", down("gone"))])
    )
    assert result.availability is Availability.UNAVAILABLE
    assert result.freshness is Freshness.UNKNOWN
    assert result.error is not None
    assert result.error.message == "pegelonline: HTTP 500; wasserportal: gone"

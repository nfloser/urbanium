"""Checked handoff from canonical provider reads to deterministic component inputs."""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from pydantic import JsonValue

from urbanium.core.city import CityDefinition
from urbanium.core.discovery import DiscoveredEntity
from urbanium.core.execution import CapabilityInput
from urbanium.core.provider import (
    Availability,
    Freshness,
    ProviderDescriptor,
    ProviderError,
    ProviderErrorCode,
    ProviderResult,
    SourceProblem,
    validate_provider_descriptor,
    validate_provider_result,
)


def observation_input(
    city: CityDefinition,
    descriptor: ProviderDescriptor,
    result: ProviderResult,
    *,
    prepared_at: datetime,
    reference: Iterable[DiscoveredEntity] | None = None,
) -> CapabilityInput:
    """Preserve the complete read outcome under the city's capability contract version.

    An unavailable read is still an input *about* the source's failure, not a
    successful observation. Components must handle its availability explicitly.
    """
    validate_provider_descriptor(city, descriptor)
    validate_provider_result(descriptor, result)
    if prepared_at.tzinfo is None or prepared_at.utcoffset() is None:
        raise ValueError("prepared_at must be timezone-aware")
    if any(observation.received_at > prepared_at for observation in result.observations):
        raise ValueError("prepared_at must not precede observation received_at")

    version = next(
        capability.version
        for capability in city.capabilities
        if capability.id == descriptor.capability_id
    )
    payload: dict[str, JsonValue] = {
        "prepared_at": prepared_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "provider": descriptor.model_dump(mode="json"),
        "read": result.model_dump(mode="json"),
    }
    if reference is not None:
        payload["reference_entities"] = _reference_context(city, reference, prepared_at)
    return CapabilityInput(
        capability_id=descriptor.capability_id,
        version=version,
        payload=payload,
    )


def _reference_context(
    city: CityDefinition, reference: Iterable[DiscoveredEntity], prepared_at: datetime
) -> list[JsonValue]:
    """Reference metadata of the read's entities (e.g. gauge characteristic values).

    This is sourced reference state, kept with its evidence, so components can
    relate measurements to it without calling any provider.
    """

    context: list[JsonValue] = []
    for item in reference:
        entity = item.location.entity
        if entity.city_id != city.id:
            raise ValueError("reference entity does not belong to the city")
        if any(evidence.retrieved_at > prepared_at for evidence in item.location.evidence):
            raise ValueError("reference evidence must not postdate prepared_at")
        context.append(
            {
                "entity": entity.canonical_id,
                "entity_type": entity.entity_type,
                "attributes": dict(item.attributes),
                "point": {
                    "latitude": item.location.point.latitude,
                    "longitude": item.location.point.longitude,
                },
                "evidence": [
                    evidence.model_dump(mode="json") for evidence in item.location.evidence
                ],
            }
        )
    return context


def combined_input(items: Sequence[CapabilityInput]) -> CapabilityInput:
    """One input for a capability that several sources serve in the same city.

    Agents read a capability, not a source, so a second water-level source must
    reach them in the same input as the first. Observations and reference
    entities of every source are kept with their own source ids; what failed is
    kept as problems that name the source. A single input is returned as it is.
    The merged payload lists its sources under `providers` and never claims the
    single-source `provider` envelope, which evidence checks rely on.
    """

    if not items:
        raise ValueError("combined_input needs at least one input")
    if len(items) == 1:
        return items[0]
    first = items[0]
    contract = (first.capability_id, first.version)
    if any((item.capability_id, item.version) != contract for item in items):
        raise ValueError("inputs of one capability contract only")

    providers: list[JsonValue] = []
    reads: list[tuple[str, ProviderResult]] = []
    references: list[JsonValue] = []
    prepared: list[str] = []
    for item in items:
        payload = item.payload
        if not isinstance(payload, dict) or not isinstance(payload.get("provider"), dict):
            raise ValueError("only single-source provider reads can be combined")
        descriptor = ProviderDescriptor.model_validate(payload["provider"])
        providers.append(descriptor.model_dump(mode="json"))
        reads.append((descriptor.source_id, ProviderResult.model_validate(payload["read"])))
        prepared.append(str(payload["prepared_at"]))
        extra = payload.get("reference_entities")
        if isinstance(extra, list):
            references.extend(extra)

    merged: dict[str, JsonValue] = {
        # ISO-8601 UTC strings with a "Z" suffix order chronologically as text.
        "prepared_at": max(prepared),
        "providers": providers,
        "read": _merged_read(reads).model_dump(mode="json"),
    }
    if references:
        merged["reference_entities"] = references
    return CapabilityInput(capability_id=first.capability_id, version=first.version, payload=merged)


def _merged_read(reads: Sequence[tuple[str, ProviderResult]]) -> ProviderResult:
    observations = tuple(o for _, result in reads for o in result.observations)
    problems: list[SourceProblem] = []
    messages: list[str] = []
    codes: set[ProviderErrorCode] = set()
    for source_id, result in reads:
        if result.error is None:
            continue
        codes.add(result.error.code)
        messages.append(f"{source_id}: {result.error.message}")
        if result.availability is Availability.UNAVAILABLE and not result.error.problems:
            problems.append(
                SourceProblem(
                    kind="source_unavailable", message=result.error.message, subject=source_id
                )
            )
        problems.extend(result.error.problems)
    error = (
        ProviderError(
            code=codes.pop() if len(codes) == 1 else ProviderErrorCode.UPSTREAM,
            message="; ".join(messages),
            problems=tuple(problems),
        )
        if messages
        else None
    )
    if not observations:
        return ProviderResult(
            availability=Availability.UNAVAILABLE,
            freshness=Freshness.UNKNOWN,
            error=error
            or ProviderError(code=ProviderErrorCode.UPSTREAM, message="no source returned values"),
        )
    seen = {result.freshness for _, result in reads if result.observations}
    freshness = (
        Freshness.STALE
        if Freshness.STALE in seen
        else Freshness.UNKNOWN
        if Freshness.UNKNOWN in seen
        else Freshness.FRESH
    )
    return ProviderResult(
        availability=Availability.AVAILABLE if error is None else Availability.DEGRADED,
        freshness=freshness,
        observations=observations,
        error=error,
    )

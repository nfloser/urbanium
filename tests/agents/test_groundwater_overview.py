"""The groundwater overview counts the Wasserportal's classes over one shared period."""

from datetime import timedelta
from decimal import Decimal

from tests.agents.helpers import BERLIN, NOW, read
from urbanium.agents import GroundwaterOverviewAgent
from urbanium.analysis.observation_inputs import observation_input
from urbanium.core.discovery import DiscoveredEntity
from urbanium.core.entity import EntityReference, EvidenceReference, StateCategory
from urbanium.core.execution import execute_component
from urbanium.core.provider import Observation, ProviderDescriptor
from urbanium.core.spatial import EntityPointLocation, Wgs84Point

GROUNDWATER = ProviderDescriptor(
    city_id="berlin",
    source_id="berlin_groundwater",
    capability_id="groundwater_level",
    adapter_version="1.0.0",
)


def well(number: str, klass: str, days_ago: int, district: str = "Mitte"):  # type: ignore[no-untyped-def]
    entity = EntityReference(
        city_id="berlin", entity_type="groundwater_well", entity_id=f"wasserportal_gw_{number}"
    )
    read_on = NOW - timedelta(days=days_ago)
    reference = DiscoveredEntity(
        location=EntityPointLocation(
            entity=entity,
            point=Wgs84Point(latitude=52.5, longitude=13.4),
            state_category=StateCategory.REFERENCE,
            asserted_at=NOW,
            evidence=(
                EvidenceReference(
                    city_id="berlin",
                    source_id="berlin_groundwater",
                    record_id=f"wasserportal-gws:{number}:x",
                    retrieved_at=NOW,
                ),
            ),
        ),
        label=f"Groundwater well {number}",
        attributes={"number": number, "level_class": klass, "district": district},
    )
    observation = Observation(
        city_id="berlin",
        source_id="berlin_groundwater",
        capability_id="groundwater_level",
        entity=entity,
        quantity_id="groundwater_level",
        value=Decimal("33.1"),
        unit="m",
        observed_at=read_on,
        received_at=NOW,
    )
    return reference, observation


def run(*wells, degraded: str | None = None):  # type: ignore[no-untyped-def]
    references = tuple(w[0] for w in wells)
    item = observation_input(
        BERLIN,
        GROUNDWATER,
        read(*(w[1] for w in wells), degraded=degraded),
        prepared_at=NOW,
        reference=references,
    )
    return execute_component(
        BERLIN, GroundwaterOverviewAgent(), inputs=(item,), executed_at=NOW
    ).run


def test_classes_are_counted_as_stated_within_the_shared_period() -> None:
    result = run(
        well("1", "extremely_low", 1, "Spandau"),
        well("2", "very_low", 3, "Spandau"),
        well("3", "normal", 5, "Mitte"),
        well("4", "very_high", 10, "Mitte"),
        # 30 days before the newest reading: outside the 14-day period.
        well("5", "extremely_low", 31, "Mitte"),
    )
    assert result is not None and result.status.value == "available"
    out = result.outputs[0].payload
    assert isinstance(out, dict)
    assert out["well_count"] == 4
    assert out["counts"] == {
        "extremely_low": 1,
        "very_low": 1,
        "low": 0,
        "normal": 1,
        "high": 0,
        "very_high": 1,
        "extremely_high": 0,
    }
    assert out["very_low_or_below_share"] == "0.50"
    assert out["older_readings"] == 1
    assert out["period_end"] == "2026-11-22"
    assert out["period_start"] == "2026-11-09"
    assert out["extremely_low"] == ["berlin:groundwater_well:wasserportal_gw_1"]
    districts = {d["district"]: d for d in out["districts"]}  # type: ignore[index, union-attr]
    assert districts["Spandau"] == {"district": "Spandau", "wells": 2, "very_low_or_below": 2}


def test_unknown_and_missing_classes_are_counted_apart_not_guessed() -> None:
    result = run(well("1", "normal", 1), well("2", "unclassified", 1), well("3", "", 2))
    assert result is not None
    out = result.outputs[0].payload
    assert isinstance(out, dict)
    assert out["well_count"] == 1
    assert out["unclassified"] == 2


def test_no_reading_means_unavailable() -> None:
    result = run()
    assert result is not None and result.status.value == "unavailable"

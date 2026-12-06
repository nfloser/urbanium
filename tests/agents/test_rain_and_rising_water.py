"""Rising gauges are set against nearby rain over the same window, never explained by it."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from tests.agents.helpers import BERLIN, NOW, read
from urbanium.agents import RainAndRisingWaterAgent
from urbanium.agents.rain_and_rising_water import _window_sum
from urbanium.analysis.observation_inputs import observation_input
from urbanium.core.discovery import DiscoveredEntity
from urbanium.core.entity import EntityReference, EvidenceReference, StateCategory
from urbanium.core.execution import execute_component
from urbanium.core.provider import Observation, ProviderDescriptor
from urbanium.core.spatial import EntityPointLocation, Wgs84Point

RIVER = ProviderDescriptor(
    city_id="berlin", source_id="pegelonline", capability_id="river_level", adapter_version="1"
)
RAIN = ProviderDescriptor(
    city_id="berlin", source_id="dwd_open_data", capability_id="precipitation", adapter_version="1"
)


def entity(kind: str, entity_id: str, lat: float, lon: float, source: str) -> DiscoveredEntity:
    reference = EntityReference(city_id="berlin", entity_type=kind, entity_id=entity_id)
    return DiscoveredEntity(
        location=EntityPointLocation(
            entity=reference,
            point=Wgs84Point(latitude=lat, longitude=lon),
            state_category=StateCategory.REFERENCE,
            asserted_at=NOW,
            evidence=(
                EvidenceReference(
                    city_id="berlin", source_id=source, record_id=entity_id, retrieved_at=NOW
                ),
            ),
        ),
        label=entity_id,
    )


def obs(
    desc: ProviderDescriptor,
    ref: DiscoveredEntity,
    quantity: str,
    unit: str,
    value: str,
    at: datetime,
) -> Observation:
    return Observation(
        city_id="berlin",
        source_id=desc.source_id,
        capability_id=desc.capability_id,
        entity=ref.location.entity,
        quantity_id=quantity,
        value=Decimal(value),
        unit=unit,
        observed_at=at,
        received_at=NOW,
    )


GAUGE_WET = entity("river_gauge", "g_wet", 52.50, 13.40, "pegelonline")
GAUGE_DRY = entity("river_gauge", "g_dry", 52.40, 13.20, "pegelonline")
GAUGE_FLAT = entity("river_gauge", "g_flat", 52.55, 13.30, "pegelonline")
RAIN_NEAR_WET = entity("rain_gauge", "r_wet", 52.51, 13.41, "dwd_open_data")
RAIN_NEAR_DRY = entity("rain_gauge", "r_dry", 52.41, 13.21, "dwd_open_data")
END = NOW - timedelta(minutes=10)
START = END - timedelta(hours=6)


def levels(ref: DiscoveredEntity, start: str, end: str) -> list[Observation]:
    return [
        obs(RIVER, ref, "water_level", "cm", start, START),
        obs(RIVER, ref, "water_level", "cm", end, END),
    ]


def rain(ref: DiscoveredEntity, per_slot: str, gap: bool = False) -> list[Observation]:
    out = []
    for i in range(36):
        if gap and i == 10:
            continue
        out.append(
            obs(RAIN, ref, "precipitation", "mm", per_slot, START + timedelta(minutes=10 * (i + 1)))
        )
    return out


def run(river_obs: list[Observation], rain_obs: list[Observation]):  # type: ignore[no-untyped-def]
    river = observation_input(
        BERLIN,
        RIVER,
        read(*river_obs),
        prepared_at=NOW,
        reference=(GAUGE_WET, GAUGE_DRY, GAUGE_FLAT),
    )
    rainfall = observation_input(
        BERLIN, RAIN, read(*rain_obs), prepared_at=NOW, reference=(RAIN_NEAR_WET, RAIN_NEAR_DRY)
    )
    return execute_component(
        BERLIN, RainAndRisingWaterAgent(), inputs=(river, rainfall), executed_at=NOW
    ).run


def test_rising_gauges_are_set_against_rain_over_the_same_window() -> None:
    result = run(
        levels(GAUGE_WET, "200", "220")
        + levels(GAUGE_DRY, "300", "312")
        + levels(GAUGE_FLAT, "150", "151"),
        rain(RAIN_NEAR_WET, "0.10") + rain(RAIN_NEAR_DRY, "0.00"),
    )

    assert result is not None and result.status.value == "available"
    payload = result.outputs[0].payload
    assert isinstance(payload, dict)
    by_gauge = {item["gauge"]: item for item in payload["gauges"]}  # type: ignore[index, union-attr]
    assert by_gauge["berlin:river_gauge:g_wet"]["result"] == "rising_after_rain"
    assert by_gauge["berlin:river_gauge:g_wet"]["rain_mm"] == "3.60"
    assert by_gauge["berlin:river_gauge:g_dry"]["result"] == "rising_without_rain"
    assert by_gauge["berlin:river_gauge:g_flat"]["result"] == "not_rising"
    assert payload["counts"] == {
        "rising_after_rain": 1,
        "rising_without_rain": 1,
        "rising_rain_unknown": 0,
        "not_rising": 1,
    }


def test_a_gap_in_the_rain_window_is_unknown_not_dry() -> None:
    result = run(levels(GAUGE_WET, "200", "220"), rain(RAIN_NEAR_WET, "0.10", gap=True))

    assert result is not None
    payload = result.outputs[0].payload
    assert isinstance(payload, dict)
    item = payload["gauges"][0]  # type: ignore[index]
    assert item["result"] == "rising_rain_unknown" and item["rain_mm"] is None  # type: ignore[index]


def test_window_sum_uses_the_ten_minute_slots_inside_the_window() -> None:
    start = datetime(2026, 11, 23, 2, 0, tzinfo=UTC)
    end = datetime(2026, 11, 23, 3, 0, tzinfo=UTC)
    series = {start + timedelta(minutes=10 * i): Decimal("0.5") for i in range(1, 7)}
    assert _window_sum(series, start, end) == Decimal("3.0")
    del series[start + timedelta(minutes=30)]
    assert _window_sum(series, start, end) is None
    assert _window_sum(series, end, start) is None

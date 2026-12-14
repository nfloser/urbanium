"""Reusable deterministic agents that derive knowledge from canonical city state.

Agents depend on capabilities and canonical contracts only. They never call
provider APIs and never name a city.
"""

from urbanium.agents.air_quality_overview import AirQualityOverviewAgent
from urbanium.agents.flood_area_exposure import FloodAreaExposureAgent
from urbanium.agents.groundwater_overview import GroundwaterOverviewAgent
from urbanium.agents.precipitation_summary import PrecipitationSummaryAgent
from urbanium.agents.rain_and_rising_water import RainAndRisingWaterAgent
from urbanium.agents.relations import DerivedRelation, derive_relations
from urbanium.agents.temperature_spread import TemperatureSpreadAgent
from urbanium.agents.transit_near_high_water import TransitNearHighWaterAgent
from urbanium.agents.water_level_class import WaterLevelClassAgent
from urbanium.agents.water_level_trend import WaterLevelTrendAgent
from urbanium.core.execution import DeterministicComponent


def default_agents() -> tuple[DeterministicComponent, ...]:
    """Agents shipped with Urbanium, in a stable order."""

    return (
        TemperatureSpreadAgent(),
        WaterLevelTrendAgent(),
        WaterLevelClassAgent(),
        TransitNearHighWaterAgent(),
        AirQualityOverviewAgent(),
        PrecipitationSummaryAgent(),
        RainAndRisingWaterAgent(),
        FloodAreaExposureAgent(),
        GroundwaterOverviewAgent(),
    )


__all__ = [
    "AirQualityOverviewAgent",
    "PrecipitationSummaryAgent",
    "RainAndRisingWaterAgent",
    "DerivedRelation",
    "FloodAreaExposureAgent",
    "GroundwaterOverviewAgent",
    "TemperatureSpreadAgent",
    "TransitNearHighWaterAgent",
    "WaterLevelClassAgent",
    "WaterLevelTrendAgent",
    "default_agents",
    "derive_relations",
]

"""Compose a city's area-based source bindings from its provider configuration.

This module is a composition root: it is the only place in the twin layer that
knows concrete adapters. Agents and the snapshot model stay adapter-free.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from urbanium.core.areas import ReferenceAreaSource
from urbanium.core.city import CityDefinition
from urbanium.core.discovery import DiscoveredEntity, SourceDiscovery
from urbanium.core.provider import ObservationProvider, ProviderResult
from urbanium.providers.datagovsg.readings import (
    DataGovSgReadingsProvider,
    DataGovSgStationDiscovery,
    load_datagovsg_config,
)
from urbanium.providers.datagovsg.regions import (
    DataGovSgRegionDiscovery,
    DataGovSgRegionProvider,
    load_datagovsg_regions_config,
)
from urbanium.providers.dwd.discovery import (
    DwdAreaConfig,
    DwdStationDiscovery,
    load_dwd_area_config,
)
from urbanium.providers.dwd.network import DwdAirTemperatureNetworkProvider
from urbanium.providers.dwd.precipitation import (
    DwdPrecipitationNetworkProvider,
    DwdRainGaugeDiscovery,
)
from urbanium.providers.dwd.recent import DwdTemperatureHistory
from urbanium.providers.dwd.warnings import (
    QUANTITY as WARNING_QUANTITY,
)
from urbanium.providers.dwd.warnings import (
    DwdWarnCellDiscovery,
    DwdWarningsProvider,
    load_dwd_warnings_config,
)
from urbanium.providers.gbfs.stations import (
    GbfsStationDiscovery,
    GbfsStationProvider,
    load_gbfs_config,
)
from urbanium.providers.geojson.point_grid import (
    PointGridDiscovery,
    PointGridProvider,
    load_point_grid_config,
)
from urbanium.providers.nws.observations import (
    NwsStationDiscovery,
    NwsTemperatureProvider,
    load_nws_config,
)
from urbanium.providers.pegelonline.water_level import (
    PegelonlineConfig,
    PegelonlineGaugeDiscovery,
    PegelonlineWaterLevelProvider,
    load_pegelonline_config,
)
from urbanium.providers.uba.air_quality import (
    INDEX_QUANTITY,
    UbaAirQualityConfig,
    UbaAirQualityProvider,
    UbaStationDiscovery,
    load_uba_air_quality_config,
)
from urbanium.providers.usgs.water_level import (
    UsgsSiteDiscovery,
    UsgsWaterLevelProvider,
    load_usgs_config,
)
from urbanium.providers.vbb.alert_stops import (
    VbbAlertStopDiscovery,
    VbbAlertStopProvider,
    load_vbb_alert_stops_config,
)
from urbanium.providers.vbb.stop_delays import (
    QUANTITY as DELAY_QUANTITY,
)
from urbanium.providers.vbb.stop_delays import (
    VbbDelayStationDiscovery,
    VbbStopDelayProvider,
    load_vbb_stop_delays_config,
)
from urbanium.providers.wfs.areas import WfsAreaSource, load_wfs_area_config

FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]
# Reads a past period for already discovered entities: (city, entities, start, end).
HistoryReader = Callable[
    [CityDefinition, tuple[DiscoveredEntity, ...], datetime, datetime], ProviderResult
]


@dataclass(frozen=True)
class AreaBinding:
    """One source capability whose entities are found by area discovery."""

    capability_id: str
    source_id: str
    quantity_id: str
    freshness_minutes: int
    discovery: SourceDiscovery
    provider_for: Callable[[tuple[DiscoveredEntity, ...]], ObservationProvider]
    # Set when the source can be read for a past period (used by `urbanium-twin backfill`).
    history_for: HistoryReader | None = None


def area_bindings(
    city_dir: Path,
    *,
    fetcher: FetchBytes,
    clock: Clock,
    cache_dir: Path | None = None,
) -> tuple[AreaBinding, ...]:
    """Bindings declared in `cities/<id>/providers/`, in a stable order.

    `cache_dir` keeps large, slowly changing inputs (the static GTFS archive)
    between builds.
    """

    providers = city_dir / "providers"
    bindings: list[AreaBinding] = []

    dwd_path = providers / "dwd_air_temperature_area.yaml"
    if dwd_path.is_file():
        dwd = load_dwd_area_config(dwd_path)
        bindings.append(
            AreaBinding(
                capability_id="weather",
                source_id=dwd.source_id,
                quantity_id="air_temperature",
                freshness_minutes=dwd.freshness_minutes,
                discovery=DwdStationDiscovery(dwd, fetcher=fetcher, clock=clock),
                provider_for=_dwd_network(dwd, fetcher, clock),
                history_for=DwdTemperatureHistory(dwd, fetcher=fetcher, clock=clock),
            )
        )

    rain_path = providers / "dwd_precipitation_area.yaml"
    if rain_path.is_file():
        rain = load_dwd_area_config(rain_path)
        bindings.append(
            AreaBinding(
                capability_id="precipitation",
                source_id=rain.source_id,
                quantity_id="precipitation",
                freshness_minutes=rain.freshness_minutes,
                discovery=DwdRainGaugeDiscovery(rain, fetcher=fetcher, clock=clock),
                provider_for=_rain(rain, fetcher, clock),
            )
        )

    pegel_path = providers / "pegelonline.yaml"
    if pegel_path.is_file():
        pegel = load_pegelonline_config(pegel_path)
        bindings.append(
            AreaBinding(
                capability_id="river_level",
                source_id=pegel.source_id,
                quantity_id="water_level",
                freshness_minutes=pegel.freshness_minutes,
                discovery=PegelonlineGaugeDiscovery(pegel, fetcher=fetcher, clock=clock),
                provider_for=_pegel_provider(pegel, fetcher, clock),
                history_for=_pegel_history(pegel, fetcher, clock),
            )
        )
    nws_path = providers / "nws_air_temperature.yaml"
    if nws_path.is_file():
        nws = load_nws_config(nws_path)
        nws_discovery = NwsStationDiscovery(nws, fetcher=fetcher, clock=clock)
        bindings.append(
            AreaBinding(
                capability_id="weather",
                source_id=nws.source_id,
                quantity_id="air_temperature",
                freshness_minutes=nws.freshness_minutes,
                discovery=nws_discovery,
                provider_for=_nws(nws_discovery),
                history_for=nws_discovery.read_period,
            )
        )
    usgs_path = providers / "usgs_water_level.yaml"
    if usgs_path.is_file():
        usgs = load_usgs_config(usgs_path)
        usgs_discovery = UsgsSiteDiscovery(usgs, fetcher=fetcher, clock=clock)
        bindings.append(
            AreaBinding(
                capability_id="river_level",
                source_id=usgs.source_id,
                quantity_id="water_level",
                freshness_minutes=usgs.freshness_minutes,
                discovery=usgs_discovery,
                provider_for=_usgs(usgs_discovery),
                history_for=usgs_discovery.read_period,
            )
        )
    warnings_path = providers / "dwd_warnings.yaml"
    if warnings_path.is_file():
        warnings = load_dwd_warnings_config(warnings_path)
        warn_discovery = DwdWarnCellDiscovery(
            warnings,
            fetcher=fetcher,
            clock=clock,
            cache_dir=cache_dir / warnings.city_id if cache_dir else None,
        )
        bindings.append(
            AreaBinding(
                capability_id="weather_warnings",
                source_id=warnings.source_id,
                quantity_id=WARNING_QUANTITY,
                freshness_minutes=warnings.freshness_minutes,
                discovery=warn_discovery,
                provider_for=_warnings(warn_discovery),
            )
        )
    uba_path = providers / "uba_air_quality.yaml"
    if uba_path.is_file():
        uba = load_uba_air_quality_config(uba_path)
        bindings.append(
            AreaBinding(
                capability_id="air_quality",
                source_id=uba.source_id,
                quantity_id=INDEX_QUANTITY,
                freshness_minutes=uba.freshness_minutes,
                discovery=UbaStationDiscovery(uba, fetcher=fetcher, clock=clock),
                provider_for=_uba_provider(uba, fetcher, clock),
            )
        )
    alerts_path = providers / "vbb_alert_stops.yaml"
    if alerts_path.is_file():
        alerts = load_vbb_alert_stops_config(alerts_path)
        discovery = VbbAlertStopDiscovery(
            alerts,
            fetcher=fetcher,
            clock=clock,
            cache_dir=cache_dir / alerts.city_id if cache_dir else None,
        )
        bindings.append(
            AreaBinding(
                capability_id="realtime_transport",
                source_id=alerts.source_id,
                quantity_id="alert_mentions",
                freshness_minutes=max(1, alerts.freshness_seconds // 60),
                discovery=discovery,
                provider_for=_alert_stops(discovery),
            )
        )
    for gbfs_path in sorted(providers.glob("gbfs_*.yaml")):
        gbfs = load_gbfs_config(gbfs_path)
        gbfs_discovery = GbfsStationDiscovery(gbfs, fetcher=fetcher, clock=clock)
        bindings.append(
            AreaBinding(
                capability_id="bike_sharing",
                source_id=gbfs.source_id,
                quantity_id="bikes_available",
                freshness_minutes=gbfs.freshness_minutes,
                discovery=gbfs_discovery,
                provider_for=_gbfs(gbfs_discovery),
            )
        )
    for sg_path in sorted(providers.glob("datagovsg_*.yaml")):
        sg = load_datagovsg_config(sg_path)
        sg_discovery = DataGovSgStationDiscovery(sg, fetcher=fetcher, clock=clock)
        bindings.append(
            AreaBinding(
                capability_id=sg.capability_id,
                source_id=sg.source_id,
                quantity_id=sg.quantity_id,
                freshness_minutes=sg.freshness_minutes,
                discovery=sg_discovery,
                provider_for=_datagovsg(sg_discovery),
            )
        )
    for region_path in sorted(providers.glob("regions_datagovsg_*.yaml")):
        regions = load_datagovsg_regions_config(region_path)
        region_discovery = DataGovSgRegionDiscovery(regions, fetcher=fetcher, clock=clock)
        bindings.append(
            AreaBinding(
                capability_id=regions.capability_id,
                source_id=regions.source_id,
                quantity_id=regions.readings[0].quantity_id,
                freshness_minutes=regions.freshness_minutes,
                discovery=region_discovery,
                provider_for=_regions(region_discovery),
            )
        )
    for grid_path in sorted(providers.glob("point_grid_*.yaml")):
        grid = load_point_grid_config(grid_path)
        grid_discovery = PointGridDiscovery(grid, fetcher=fetcher, clock=clock)
        bindings.append(
            AreaBinding(
                capability_id=grid.capability_id,
                source_id=grid.source_id,
                quantity_id=grid.quantity_id,
                freshness_minutes=grid.freshness_minutes,
                discovery=grid_discovery,
                provider_for=_point_grid(grid_discovery),
            )
        )
    delays_path = providers / "vbb_stop_delays.yaml"
    if delays_path.is_file():
        delays = load_vbb_stop_delays_config(delays_path)
        delay_discovery = VbbDelayStationDiscovery(
            delays,
            fetcher=fetcher,
            clock=clock,
            cache_dir=cache_dir / delays.city_id if cache_dir else None,
        )
        bindings.append(
            AreaBinding(
                capability_id="transit_delays",
                source_id=delays.source_id,
                quantity_id=DELAY_QUANTITY,
                freshness_minutes=max(1, delays.freshness_seconds // 60),
                discovery=delay_discovery,
                provider_for=_stop_delays(delay_discovery),
            )
        )
    return tuple(bindings)


def reference_area_sources(
    city_dir: Path,
    *,
    fetcher: FetchBytes,
    clock: Clock,
    cache_dir: Path | None = None,
) -> tuple[ReferenceAreaSource, ...]:
    """Sources of sourced outlines (e.g. designated flood areas), in a stable order."""

    sources: list[ReferenceAreaSource] = []
    for path in sorted((city_dir / "providers").glob("wfs_areas_*.yaml")):
        config = load_wfs_area_config(path)
        sources.append(
            WfsAreaSource(
                config,
                fetcher=fetcher,
                clock=clock,
                cache_dir=cache_dir / config.city_id if cache_dir else None,
            )
        )
    return tuple(sources)


ProviderFactory = Callable[[tuple[DiscoveredEntity, ...]], ObservationProvider]


def _dwd_network(config: DwdAreaConfig, fetcher: FetchBytes, clock: Clock) -> ProviderFactory:
    def make(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DwdAirTemperatureNetworkProvider(config, stations, fetcher=fetcher, clock=clock)

    return make


def _rain(config: DwdAreaConfig, fetcher: FetchBytes, clock: Clock) -> ProviderFactory:
    def make(gauges: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DwdPrecipitationNetworkProvider(config, gauges, fetcher=fetcher, clock=clock)

    return make


def _pegel_provider(
    config: PegelonlineConfig, fetcher: FetchBytes, clock: Clock
) -> ProviderFactory:
    def make(gauges: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return PegelonlineWaterLevelProvider(config, gauges, fetcher=fetcher, clock=clock)

    return make


def _pegel_history(config: PegelonlineConfig, fetcher: FetchBytes, clock: Clock) -> HistoryReader:
    def read(
        city: CityDefinition, gauges: tuple[DiscoveredEntity, ...], start: datetime, end: datetime
    ) -> ProviderResult:
        provider = PegelonlineWaterLevelProvider(config, gauges, fetcher=fetcher, clock=clock)
        return provider.read_period(start, end)

    return read


def _uba_provider(
    config: UbaAirQualityConfig, fetcher: FetchBytes, clock: Clock
) -> ProviderFactory:
    def make(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return UbaAirQualityProvider(config, stations, fetcher=fetcher, clock=clock)

    return make


def _gbfs(discovery: GbfsStationDiscovery) -> ProviderFactory:
    def make(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return GbfsStationProvider(discovery, stations)

    return make


def _datagovsg(discovery: DataGovSgStationDiscovery) -> ProviderFactory:
    def make(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DataGovSgReadingsProvider(discovery, stations)

    return make


def _regions(discovery: DataGovSgRegionDiscovery) -> ProviderFactory:
    def make(regions: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DataGovSgRegionProvider(discovery, regions)

    return make


def _nws(discovery: NwsStationDiscovery) -> ProviderFactory:
    def make(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return NwsTemperatureProvider(discovery, stations)

    return make


def _usgs(discovery: UsgsSiteDiscovery) -> ProviderFactory:
    def make(sites: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return UsgsWaterLevelProvider(discovery, sites)

    return make


def _point_grid(discovery: PointGridDiscovery) -> ProviderFactory:
    def make(cells: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return PointGridProvider(discovery, cells)

    return make


def _warnings(discovery: DwdWarnCellDiscovery) -> ProviderFactory:
    def make(cells: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DwdWarningsProvider(discovery, cells)

    return make


def _stop_delays(discovery: VbbDelayStationDiscovery) -> ProviderFactory:
    def make(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return VbbStopDelayProvider(discovery, stations)

    return make


def _alert_stops(discovery: VbbAlertStopDiscovery) -> ProviderFactory:
    def make(stops: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return VbbAlertStopProvider(discovery, stops)

    return make

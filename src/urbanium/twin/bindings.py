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
    PegelonlineGaugeDiscovery,
    PegelonlineWaterLevelProvider,
    load_pegelonline_config,
)
from urbanium.providers.uba.air_quality import (
    INDEX_QUANTITY,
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
from urbanium.providers.wasserportal.groundwater import (
    WasserportalGroundwaterProvider,
    WasserportalWellDiscovery,
    load_groundwater_config,
)
from urbanium.providers.wasserportal.water_level import (
    WasserportalGaugeDiscovery,
    WasserportalWaterLevelProvider,
    load_wasserportal_config,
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


@dataclass(frozen=True)
class BuildContext:
    """What every binding is built with: the build's fetcher, clock and cache."""

    fetcher: FetchBytes
    clock: Clock
    cache_dir: Path | None = None

    def cache_for(self, city_id: str) -> Path | None:
        return self.cache_dir / city_id if self.cache_dir else None


@dataclass(frozen=True)
class SourceKind:
    """One kind of source a city can bind: which config files it reads and how it binds them."""

    name: str
    # Glob below `cities/<id>/providers/`; one binding per matching file.
    config_glob: str
    bind: Callable[[Path, BuildContext], AreaBinding]


def area_bindings(
    city_dir: Path,
    *,
    fetcher: FetchBytes,
    clock: Clock,
    cache_dir: Path | None = None,
) -> tuple[AreaBinding, ...]:
    """Bindings declared in `cities/<id>/providers/`, in the order of SOURCE_KINDS.

    `cache_dir` keeps large, slowly changing inputs (the static GTFS archive)
    between builds.
    """

    context = BuildContext(fetcher=fetcher, clock=clock, cache_dir=cache_dir)
    providers = city_dir / "providers"
    return tuple(
        kind.bind(path, context)
        for kind in SOURCE_KINDS
        for path in sorted(providers.glob(kind.config_glob))
    )


def reference_area_sources(
    city_dir: Path,
    *,
    fetcher: FetchBytes,
    clock: Clock,
    cache_dir: Path | None = None,
) -> tuple[ReferenceAreaSource, ...]:
    """Sources of sourced outlines (e.g. designated flood areas), in a stable order."""

    sources: list[ReferenceAreaSource] = []
    paths = sorted(
        path for pattern in AREA_SOURCE_GLOBS for path in (city_dir / "providers").glob(pattern)
    )
    for path in paths:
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


def _dwd_air_temperature(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_dwd_area_config(path)

    def provider(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DwdAirTemperatureNetworkProvider(
            config, stations, fetcher=ctx.fetcher, clock=ctx.clock
        )

    return AreaBinding(
        capability_id="weather",
        source_id=config.source_id,
        quantity_id="air_temperature",
        freshness_minutes=config.freshness_minutes,
        discovery=DwdStationDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock),
        provider_for=provider,
        history_for=DwdTemperatureHistory(config, fetcher=ctx.fetcher, clock=ctx.clock),
    )


def _dwd_precipitation(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_dwd_area_config(path)

    def provider(gauges: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return DwdPrecipitationNetworkProvider(config, gauges, fetcher=ctx.fetcher, clock=ctx.clock)

    return AreaBinding(
        capability_id="precipitation",
        source_id=config.source_id,
        quantity_id="precipitation",
        freshness_minutes=config.freshness_minutes,
        discovery=DwdRainGaugeDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock),
        provider_for=provider,
    )


def _pegelonline(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_pegelonline_config(path)

    def provider(gauges: tuple[DiscoveredEntity, ...]) -> PegelonlineWaterLevelProvider:
        return PegelonlineWaterLevelProvider(config, gauges, fetcher=ctx.fetcher, clock=ctx.clock)

    def history(
        city: CityDefinition, gauges: tuple[DiscoveredEntity, ...], start: datetime, end: datetime
    ) -> ProviderResult:
        return provider(gauges).read_period(start, end)

    return AreaBinding(
        capability_id="river_level",
        source_id=config.source_id,
        quantity_id="water_level",
        freshness_minutes=config.freshness_minutes,
        discovery=PegelonlineGaugeDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock),
        provider_for=provider,
        history_for=history,
    )


def _wasserportal(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_wasserportal_config(path)
    discovery = WasserportalGaugeDiscovery(
        config, fetcher=ctx.fetcher, clock=ctx.clock, cache_dir=ctx.cache_for(config.city_id)
    )

    def history(
        city: CityDefinition, gauges: tuple[DiscoveredEntity, ...], start: datetime, end: datetime
    ) -> ProviderResult:
        return WasserportalWaterLevelProvider(discovery, gauges).read_period(start, end)

    return AreaBinding(
        capability_id="river_level",
        source_id=config.source_id,
        quantity_id="water_level",
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda gauges: WasserportalWaterLevelProvider(discovery, gauges),
        history_for=history,
    )


def _wasserportal_groundwater(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_groundwater_config(path)
    discovery = WasserportalWellDiscovery(
        config, fetcher=ctx.fetcher, clock=ctx.clock, cache_dir=ctx.cache_for(config.city_id)
    )
    return AreaBinding(
        capability_id="groundwater_level",
        source_id=config.source_id,
        quantity_id="groundwater_level",
        freshness_minutes=config.freshness_days * 24 * 60,
        discovery=discovery,
        provider_for=lambda wells: WasserportalGroundwaterProvider(discovery, wells),
    )


def _nws(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_nws_config(path)
    discovery = NwsStationDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock)
    return AreaBinding(
        capability_id="weather",
        source_id=config.source_id,
        quantity_id="air_temperature",
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda stations: NwsTemperatureProvider(discovery, stations),
        history_for=discovery.read_period,
    )


def _usgs(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_usgs_config(path)
    discovery = UsgsSiteDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock)
    return AreaBinding(
        capability_id="river_level",
        source_id=config.source_id,
        quantity_id="water_level",
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda sites: UsgsWaterLevelProvider(discovery, sites),
        history_for=discovery.read_period,
    )


def _dwd_warnings(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_dwd_warnings_config(path)
    discovery = DwdWarnCellDiscovery(
        config, fetcher=ctx.fetcher, clock=ctx.clock, cache_dir=ctx.cache_for(config.city_id)
    )
    return AreaBinding(
        capability_id="weather_warnings",
        source_id=config.source_id,
        quantity_id=WARNING_QUANTITY,
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda cells: DwdWarningsProvider(discovery, cells),
    )


def _uba(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_uba_air_quality_config(path)

    def provider(stations: tuple[DiscoveredEntity, ...]) -> ObservationProvider:
        return UbaAirQualityProvider(config, stations, fetcher=ctx.fetcher, clock=ctx.clock)

    return AreaBinding(
        capability_id="air_quality",
        source_id=config.source_id,
        quantity_id=INDEX_QUANTITY,
        freshness_minutes=config.freshness_minutes,
        discovery=UbaStationDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock),
        provider_for=provider,
    )


def _vbb_alert_stops(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_vbb_alert_stops_config(path)
    discovery = VbbAlertStopDiscovery(
        config, fetcher=ctx.fetcher, clock=ctx.clock, cache_dir=ctx.cache_for(config.city_id)
    )
    return AreaBinding(
        capability_id="realtime_transport",
        source_id=config.source_id,
        quantity_id="alert_mentions",
        freshness_minutes=max(1, config.freshness_seconds // 60),
        discovery=discovery,
        provider_for=lambda stops: VbbAlertStopProvider(discovery, stops),
    )


def _gbfs(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_gbfs_config(path)
    discovery = GbfsStationDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock)
    return AreaBinding(
        capability_id="bike_sharing",
        source_id=config.source_id,
        quantity_id="bikes_available",
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda stations: GbfsStationProvider(discovery, stations),
    )


def _datagovsg_readings(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_datagovsg_config(path)
    discovery = DataGovSgStationDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock)
    return AreaBinding(
        capability_id=config.capability_id,
        source_id=config.source_id,
        quantity_id=config.quantity_id,
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda stations: DataGovSgReadingsProvider(discovery, stations),
    )


def _datagovsg_regions(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_datagovsg_regions_config(path)
    discovery = DataGovSgRegionDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock)
    return AreaBinding(
        capability_id=config.capability_id,
        source_id=config.source_id,
        quantity_id=config.readings[0].quantity_id,
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda regions: DataGovSgRegionProvider(discovery, regions),
    )


def _point_grid(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_point_grid_config(path)
    discovery = PointGridDiscovery(config, fetcher=ctx.fetcher, clock=ctx.clock)
    return AreaBinding(
        capability_id=config.capability_id,
        source_id=config.source_id,
        quantity_id=config.quantity_id,
        freshness_minutes=config.freshness_minutes,
        discovery=discovery,
        provider_for=lambda cells: PointGridProvider(discovery, cells),
    )


def _vbb_stop_delays(path: Path, ctx: BuildContext) -> AreaBinding:
    config = load_vbb_stop_delays_config(path)
    discovery = VbbDelayStationDiscovery(
        config, fetcher=ctx.fetcher, clock=ctx.clock, cache_dir=ctx.cache_for(config.city_id)
    )
    return AreaBinding(
        capability_id="transit_delays",
        source_id=config.source_id,
        quantity_id=DELAY_QUANTITY,
        freshness_minutes=max(1, config.freshness_seconds // 60),
        discovery=discovery,
        provider_for=lambda stations: VbbStopDelayProvider(discovery, stations),
    )


# Every kind of area source, in the order layers appear in a snapshot.
SOURCE_KINDS: tuple[SourceKind, ...] = (
    SourceKind("dwd_air_temperature", "dwd_air_temperature_area.yaml", _dwd_air_temperature),
    SourceKind("dwd_precipitation", "dwd_precipitation_area.yaml", _dwd_precipitation),
    SourceKind("pegelonline", "pegelonline.yaml", _pegelonline),
    SourceKind("wasserportal", "wasserportal.yaml", _wasserportal),
    SourceKind(
        "wasserportal_groundwater", "wasserportal_groundwater.yaml", _wasserportal_groundwater
    ),
    SourceKind("nws_air_temperature", "nws_air_temperature.yaml", _nws),
    SourceKind("usgs_water_level", "usgs_water_level.yaml", _usgs),
    SourceKind("dwd_warnings", "dwd_warnings.yaml", _dwd_warnings),
    SourceKind("uba_air_quality", "uba_air_quality.yaml", _uba),
    SourceKind("vbb_alert_stops", "vbb_alert_stops.yaml", _vbb_alert_stops),
    SourceKind("gbfs", "gbfs_*.yaml", _gbfs),
    SourceKind("datagovsg_readings", "datagovsg_*.yaml", _datagovsg_readings),
    SourceKind("datagovsg_regions", "regions_datagovsg_*.yaml", _datagovsg_regions),
    SourceKind("point_grid", "point_grid_*.yaml", _point_grid),
    SourceKind("vbb_stop_delays", "vbb_stop_delays.yaml", _vbb_stop_delays),
)
# Reference-area sources (outlines, not measurements).
AREA_SOURCE_GLOBS: tuple[str, ...] = ("wfs_areas_*.yaml",)
# Provider files read by something other than a source kind (single-station legacy bindings).
OTHER_PROVIDER_FILES: tuple[str, ...] = (
    "dwd_air_temperature.yaml",
    "vbb_gtfs_rt.yaml",
)

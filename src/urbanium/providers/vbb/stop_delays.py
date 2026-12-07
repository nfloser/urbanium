"""Departure delays at VBB stations from GTFS-Realtime trip updates.

The feed predicts, per trip and stop, when a vehicle will depart and how far
that is from the timetable. This adapter takes the published `delay` of
departures in a short window around the feed time, groups stop points by
their published parent station and keeps the stations with the largest
median delay. It never computes a delay from timetable data itself: an event
without a published delay is counted, not estimated.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import median
from typing import Literal

from google.protobuf.message import DecodeError
from google.transit import gtfs_realtime_pb2
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError
from yaml import YAMLError, safe_load

from urbanium.core.city import CityDefinition, Identifier
from urbanium.core.discovery import DiscoveredEntity, DiscoveryResult, DiscoveryStatus
from urbanium.core.entity import EntityReference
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
from urbanium.providers.vbb.alert_stops import StaticGtfsLoader, fetch_gtfs_zip
from urbanium.providers.vbb.gtfs_rt import MAX_FEED_BYTES, _fetch_bytes
from urbanium.providers.vbb.static_stops import (
    VbbGtfsStaticStopConfig,
    VbbGtfsStaticStopError,
    VbbGtfsStaticStopInventory,
)

FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]
CAPABILITY = "transit_delays"
ENTITY_TYPE = "transit_station"
QUANTITY = "median_departure_delay"
LATE_SECONDS = 300  # "late" means at least five minutes behind the timetable
MAX_PLAUSIBLE_DELAY = 6 * 3600
_StopTimeUpdate = gtfs_realtime_pb2.TripUpdate.StopTimeUpdate
_TripDescriptor = gtfs_realtime_pb2.TripDescriptor


class VbbStopDelaysConfigurationError(ValueError):
    """Raised when the stop-delay binding cannot be loaded."""


class VbbStopDelaysConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier  # realtime feed
    static_source_id: Identifier  # static GTFS that locates the stations
    endpoint: HttpUrl
    static_url: HttpUrl
    static_max_age_days: int = Field(default=7, ge=1, le=60)
    freshness_seconds: int = Field(default=300, ge=30, le=3600)
    window_before_minutes: int = Field(default=5, ge=0, le=60)
    window_after_minutes: int = Field(default=30, ge=5, le=180)
    min_departures: int = Field(default=3, ge=1, le=100)
    max_stations: int = Field(default=60, ge=1, le=500)


def load_vbb_stop_delays_config(path: Path) -> VbbStopDelaysConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise VbbStopDelaysConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise VbbStopDelaysConfigurationError(f"{path} must contain a mapping")
    try:
        return VbbStopDelaysConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise VbbStopDelaysConfigurationError(f"invalid config {path}: {details}") from exc


@dataclass
class StationDelays:
    """Published departure delays (seconds) collected for one station."""

    station_id: str
    delays: list[int] = field(default_factory=list)

    @property
    def median_minutes(self) -> Decimal:
        return _minutes(Decimal(str(median(self.delays))))

    @property
    def max_minutes(self) -> Decimal:
        return _minutes(Decimal(max(self.delays)))

    @property
    def late_share(self) -> Decimal:
        late = sum(1 for value in self.delays if value >= LATE_SECONDS)
        return (Decimal(100 * late) / len(self.delays)).quantize(Decimal(1), ROUND_HALF_UP)


@dataclass
class DelayRead:
    """Everything one feed read yields, kept for the provider of the same build."""

    observed_at: datetime
    received_at: datetime
    freshness: Freshness
    stations: dict[str, StationDelays]  # every station in the area with departures
    canceled_trips: int = 0
    without_delay: int = 0
    timed_events: int = 0  # stop-time events with a time, inside the window or not
    trip_updates: int = 0
    invalid: int = 0
    unresolved_stops: int = 0
    stop_ids: int = 0
    timestamp_missing: bool = False


class VbbDelayStationDiscovery:
    """Stations inside the city area with the largest median departure delay."""

    def __init__(
        self,
        config: VbbStopDelaysConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        cache_dir: Path | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or _fetch_bytes
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = timeout
        self._static = StaticGtfsLoader(
            str(config.static_url),
            cache_dir=cache_dir,
            max_age=timedelta(days=config.static_max_age_days),
            fetcher=fetcher or fetch_gtfs_zip,
            clock=self._clock,
        )
        self.read: DelayRead | None = None
        self.error: ProviderError | None = None

    @property
    def city_id(self) -> str:
        return self.config.city_id

    @property
    def source_id(self) -> str:
        return self.config.static_source_id

    def discover(self, city: CityDefinition) -> DiscoveryResult:
        if city.id != self.city_id or city.area is None:
            raise ValueError("delay discovery requires its own city with a declared area")
        envelope = city.area.search_envelope
        self.read = None
        try:
            payload = self._fetcher(str(self.config.endpoint), self._timeout)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "realtime feed timed out")
        except (OSError, EOFError, ValueError):
            return self._unavailable(ProviderErrorCode.UPSTREAM, "realtime feed request failed")
        received_at = self._clock()
        if len(payload) > MAX_FEED_BYTES:
            return self._unavailable(
                ProviderErrorCode.INVALID_RESPONSE, "realtime feed exceeds size limit"
            )
        try:
            message = gtfs_realtime_pb2.FeedMessage()
            message.ParseFromString(payload)
            if not message.IsInitialized():
                raise ValueError("feed is missing required fields")
        except (DecodeError, ValueError):
            return self._unavailable(
                ProviderErrorCode.INVALID_RESPONSE, "invalid GTFS-Realtime feed"
            )
        try:
            archive, retrieved_at = self._static.load()
            inventory = VbbGtfsStaticStopInventory.from_gtfs_zip(
                VbbGtfsStaticStopConfig(city_id=self.city_id, source_id=self.source_id),
                archive_bytes=archive,
                retrieved_at=retrieved_at,
            )
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "static GTFS request timed out")
        except (OSError, ValueError, VbbGtfsStaticStopError):
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, "static GTFS unavailable or invalid"
            )

        read = self._collect(message, inventory, envelope_contains=envelope.contains)
        read.received_at = received_at
        self._timing(message, read)
        self.read = read

        ranked = sorted(
            (
                station
                for station in read.stations.values()
                if len(station.delays) >= self.config.min_departures
            ),
            key=lambda item: (-item.median_minutes, -item.late_share, item.station_id),
        )[: self.config.max_stations]
        discovered_at = self._clock()
        entities: list[DiscoveredEntity] = []
        for station in ranked:
            location = inventory.resolve(station.station_id)
            if location is None:  # checked in _collect; kept for type safety
                continue
            entity = location.entity.model_copy(update={"entity_type": ENTITY_TYPE})
            entities.append(
                DiscoveredEntity(
                    location=location.model_copy(
                        update={
                            "entity": entity,
                            "asserted_at": max(location.asserted_at, discovered_at),
                        }
                    ),
                    label=inventory.name(station.station_id) or station.station_id,
                    attributes={"stop_id": station.station_id},
                )
            )
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.AVAILABLE,
            discovered_at=discovered_at,
            entities=tuple(entities),
        )

    def _collect(
        self,
        message: gtfs_realtime_pb2.FeedMessage,
        inventory: VbbGtfsStaticStopInventory,
        *,
        envelope_contains: Callable[..., bool],
    ) -> DelayRead:
        header_time = (
            datetime.fromtimestamp(message.header.timestamp, UTC)
            if message.header.HasField("timestamp")
            else None
        )
        reference = header_time or self._clock()
        start = reference - timedelta(minutes=self.config.window_before_minutes)
        end = reference + timedelta(minutes=self.config.window_after_minutes)
        read = DelayRead(
            observed_at=reference,
            received_at=reference,
            freshness=Freshness.UNKNOWN,
            stations={},
        )
        in_area: dict[str, bool] = {}
        unresolved: set[str] = set()
        seen: set[str] = set()
        for entity in message.entity:
            if not entity.HasField("trip_update"):
                continue
            update = entity.trip_update
            read.trip_updates += 1
            if update.trip.schedule_relationship == _TripDescriptor.CANCELED:
                read.canceled_trips += 1
                continue
            for stop_time in update.stop_time_update:
                if stop_time.schedule_relationship in (
                    _StopTimeUpdate.SKIPPED,
                    _StopTimeUpdate.NO_DATA,
                ):
                    continue
                if not stop_time.stop_id:
                    continue
                event = (
                    stop_time.departure
                    if stop_time.HasField("departure")
                    else stop_time.arrival
                    if stop_time.HasField("arrival")
                    else None
                )
                if event is None or not event.HasField("time"):
                    continue
                moment = datetime.fromtimestamp(event.time, UTC)
                read.timed_events += 1
                if not start <= moment <= end:
                    continue
                if not event.HasField("delay"):
                    read.without_delay += 1
                    continue
                if abs(event.delay) > MAX_PLAUSIBLE_DELAY:
                    read.invalid += 1
                    continue
                seen.add(stop_time.stop_id)
                station_id = inventory.parent(stop_time.stop_id) or stop_time.stop_id
                if station_id not in in_area:
                    location = inventory.resolve(station_id)
                    if location is None:
                        unresolved.add(stop_time.stop_id)
                        in_area[station_id] = False
                        continue
                    in_area[station_id] = envelope_contains(location.point)
                if not in_area[station_id]:
                    continue
                read.stations.setdefault(station_id, StationDelays(station_id)).delays.append(
                    int(event.delay)
                )
        read.unresolved_stops = len(unresolved)
        read.stop_ids = len(seen)
        return read

    def _timing(self, message: gtfs_realtime_pb2.FeedMessage, read: DelayRead) -> None:
        received = read.received_at
        if not message.header.HasField("timestamp"):
            read.observed_at = received
            read.timestamp_missing = True
            return
        stamp = datetime.fromtimestamp(message.header.timestamp, UTC)
        read.observed_at = min(stamp, received)
        age = received - read.observed_at
        read.freshness = (
            Freshness.FRESH
            if age <= timedelta(seconds=self.config.freshness_seconds)
            else Freshness.STALE
        )

    def _unavailable(self, code: ProviderErrorCode, message: str) -> DiscoveryResult:
        self.error = ProviderError(code=code, message=message)
        return DiscoveryResult(
            city_id=self.city_id,
            source_id=self.source_id,
            status=DiscoveryStatus.UNAVAILABLE,
            discovered_at=self._clock(),
            error=self.error,
        )


class VbbStopDelayProvider:
    """Median delay per discovered station, plus network figures for the area."""

    def __init__(
        self, discovery: VbbDelayStationDiscovery, stations: tuple[DiscoveredEntity, ...]
    ) -> None:
        self._discovery = discovery
        self.stations = stations

    @property
    def descriptor(self) -> ProviderDescriptor:
        config = self._discovery.config
        return ProviderDescriptor(
            city_id=config.city_id,
            source_id=config.source_id,
            capability_id=CAPABILITY,
            adapter_version="1.0.0",
        )

    def read(self) -> ProviderResult:
        read = self._discovery.read
        config = self._discovery.config
        if read is None:
            return ProviderResult(
                availability=Availability.UNAVAILABLE,
                freshness=Freshness.UNKNOWN,
                error=ProviderError(code=ProviderErrorCode.UPSTREAM, message="no feed read"),
            )

        def observation(entity: EntityReference, quantity: str, value: Decimal, unit: str):  # type: ignore[no-untyped-def]
            return Observation(
                city_id=config.city_id,
                source_id=config.source_id,
                capability_id=CAPABILITY,
                entity=entity,
                quantity_id=quantity,
                value=value,
                unit=unit,
                observed_at=read.observed_at,
                received_at=read.received_at,
            )

        network = EntityReference(
            city_id=config.city_id, entity_type="transport_network", entity_id="vbb_network"
        )
        everything = [value for station in read.stations.values() for value in station.delays]
        observations = [
            observation(network, "stations_with_departures", Decimal(len(read.stations)), "1"),
            observation(network, "departures_with_delay", Decimal(len(everything)), "1"),
            observation(network, "canceled_trips", Decimal(read.canceled_trips), "1"),
        ]
        if everything:
            overall = StationDelays("network", everything)
            observations.append(
                observation(network, "network_median_delay", overall.median_minutes, "min")
            )
            observations.append(observation(network, "network_late_share", overall.late_share, "%"))
        for station in self.stations:
            delays = read.stations.get(str(station.attributes["stop_id"]))
            if delays is None:
                continue
            entity = station.location.entity
            observations.extend(
                [
                    observation(entity, QUANTITY, delays.median_minutes, "min"),
                    observation(entity, "departures", Decimal(len(delays.delays)), "1"),
                    observation(entity, "max_departure_delay", delays.max_minutes, "min"),
                    observation(entity, "late_departure_share", delays.late_share, "%"),
                ]
            )

        problems: list[SourceProblem] = []
        if read.timestamp_missing:
            problems.append(
                SourceProblem(
                    kind="receipt_time_used",
                    message="feed header timestamp missing; receipt time used",
                )
            )
        if read.unresolved_stops:
            problems.append(
                SourceProblem(
                    kind="references_unresolved",
                    message=f"{read.unresolved_stops} of {read.stop_ids} stop ids with departures "
                    "are not in the static GTFS",
                    count=read.unresolved_stops,
                    total=read.stop_ids,
                    subject="departure_stop_id",
                )
            )
        if read.invalid:
            problems.append(
                SourceProblem(
                    kind="invalid_values",
                    message=f"ignored {read.invalid} implausible delay(s)",
                    count=read.invalid,
                    subject="delay",
                )
            )
        if not everything:
            # Not an outage: the feed answered, it just published no delay in the window.
            age = int((read.received_at - read.observed_at).total_seconds() // 60)
            problems.append(
                SourceProblem(
                    kind="no_published_delay",
                    message=f"no published departure delay in the window ({read.without_delay} "
                    f"departures without delay; {read.trip_updates} trip updates with "
                    f"{read.timed_events} timed stop events; feed {age} min old)",
                    figures={
                        "departures_without_delay": read.without_delay,
                        "trip_updates": read.trip_updates,
                        "timed_stop_events": read.timed_events,
                        "feed_age_minutes": age,
                    },
                )
            )
        if problems:
            return ProviderResult(
                availability=Availability.DEGRADED,
                freshness=read.freshness,
                observations=tuple(observations),
                error=ProviderError(
                    code=ProviderErrorCode.INVALID_RESPONSE,
                    message="; ".join(p.message for p in problems),
                    problems=tuple(problems),
                ),
            )
        return ProviderResult(
            availability=Availability.AVAILABLE,
            freshness=read.freshness,
            observations=tuple(observations),
        )


def _minutes(seconds: Decimal) -> Decimal:
    return (seconds / 60).quantize(Decimal("0.1"), ROUND_HALF_UP)

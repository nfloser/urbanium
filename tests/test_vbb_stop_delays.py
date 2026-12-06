"""Departure delays from VBB trip updates are grouped by station and never estimated."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from google.transit import gtfs_realtime_pb2

from tests.contracts.provider import ProviderContractCases, assert_provider_contract
from urbanium.core.discovery import DiscoveryStatus, validate_discovery_result
from urbanium.core.provider import Availability, Freshness, ProviderErrorCode
from urbanium.providers.vbb.stop_delays import (
    VbbDelayStationDiscovery,
    VbbStopDelayProvider,
    VbbStopDelaysConfigurationError,
    load_vbb_stop_delays_config,
)
from urbanium.registry import load_city_definition

ROOT = Path(__file__).resolve().parents[1]
BERLIN = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
CONFIG = load_vbb_stop_delays_config(
    ROOT / "cities" / "berlin" / "providers" / "vbb_stop_delays.yaml"
)
NOW = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)

# Invented stations with two platforms each, plus one station outside the area.
STOPS = [
    ("de:1:station-a", "Beispielplatz", 52.52, 13.40, "1", ""),
    ("de:1:station-a:1", "Beispielplatz Gleis 1", 52.5201, 13.4001, "0", "de:1:station-a"),
    ("de:1:station-a:2", "Beispielplatz Gleis 2", 52.5202, 13.4002, "0", "de:1:station-a"),
    ("de:1:station-b", "Beispielweg", 52.45, 13.30, "1", ""),
    ("de:1:station-b:1", "Beispielweg Steig", 52.4501, 13.3001, "0", "de:1:station-b"),
    ("de:1:far", "Beispieldorf", 51.00, 12.00, "0", ""),
]


def gtfs() -> bytes:
    rows = ["stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station"] + [
        ",".join(map(str, row)) for row in STOPS
    ]
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("stops.txt", "\n".join(rows) + "\n")
    return buffer.getvalue()


def feed(
    departures: list[tuple[str, int, int | None]],
    *,
    canceled: int = 0,
    stamp: datetime | None = NOW - timedelta(minutes=1),
) -> bytes:
    message = gtfs_realtime_pb2.FeedMessage()
    message.header.gtfs_realtime_version = "2.0"
    if stamp is not None:
        message.header.timestamp = int(stamp.timestamp())
    reference = int((stamp or NOW).timestamp())
    for index, (stop, minutes, delay) in enumerate(departures):
        entity = message.entity.add()
        entity.id = f"e{index}"
        entity.trip_update.trip.trip_id = f"trip{index}"
        update = entity.trip_update.stop_time_update.add()
        update.stop_id = stop
        update.departure.time = reference + minutes * 60
        if delay is not None:
            update.departure.delay = delay
    for index in range(canceled):
        entity = message.entity.add()
        entity.id = f"c{index}"
        entity.trip_update.trip.trip_id = f"canceled{index}"
        entity.trip_update.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.CANCELED
    return message.SerializeToString()


STANDARD = [
    ("de:1:station-a:1", 1, 120),
    ("de:1:station-a:2", 5, 600),
    ("de:1:station-a:1", 12, 240),
    ("de:1:station-b:1", 2, 0),
    ("de:1:station-b:1", 7, 60),
    ("de:1:station-b:1", 25, -30),
    ("de:1:station-b:1", 50, 900),  # after the 30-minute window
    ("de:1:far", 3, 300),  # outside the area
    ("de:1:station-a:1", 9, None),  # no published delay
]


def discovery(payload: bytes | Exception, **overrides: object) -> VbbDelayStationDiscovery:
    def fetch(url: str, timeout: float) -> bytes:
        if url.endswith("GTFS.zip"):
            return gtfs()
        if isinstance(payload, Exception):
            raise payload
        return payload

    config = CONFIG.model_copy(update=overrides) if overrides else CONFIG
    return VbbDelayStationDiscovery(config, fetcher=fetch, clock=lambda: NOW)


def run(payload: bytes | Exception, **overrides: object):  # type: ignore[no-untyped-def]
    found = discovery(payload, **overrides)
    result = found.discover(BERLIN)
    return found, result, VbbStopDelayProvider(found, result.entities)


def test_platforms_are_grouped_by_station_and_ranked_by_median_delay() -> None:
    _, result, provider = run(feed(STANDARD, canceled=2))

    validate_discovery_result(BERLIN, result)
    assert result.status is DiscoveryStatus.AVAILABLE
    assert [item.label for item in result.entities] == ["Beispielplatz", "Beispielweg"]
    station = result.entities[0]
    assert station.location.entity.entity_type == "transit_station"
    assert station.attributes == {"stop_id": "de:1:station-a"}

    read = provider.read()
    assert read.availability is Availability.AVAILABLE
    assert read.freshness is Freshness.FRESH
    values = {
        (o.entity.entity_type, o.quantity_id): (str(o.value), o.unit)
        for o in read.observations
        if o.entity.entity_type == "transport_network" or o.entity == station.location.entity
    }
    assert values == {
        ("transit_station", "median_departure_delay"): ("4.0", "min"),
        ("transit_station", "departures"): ("3", "1"),
        ("transit_station", "max_departure_delay"): ("10.0", "min"),
        ("transit_station", "late_departure_share"): ("33", "%"),
        ("transport_network", "stations_with_departures"): ("2", "1"),
        ("transport_network", "departures_with_delay"): ("6", "1"),
        ("transport_network", "canceled_trips"): ("2", "1"),
        ("transport_network", "network_median_delay"): ("1.5", "min"),
        ("transport_network", "network_late_share"): ("17", "%"),
    }


def test_stations_below_the_minimum_or_beyond_the_limit_are_left_out() -> None:
    _, result, _ = run(feed(STANDARD), min_departures=4)
    assert result.entities == ()

    _, limited, _ = run(feed(STANDARD), max_stations=1)
    assert [item.label for item in limited.entities] == ["Beispielplatz"]


def test_departures_without_published_delay_are_counted_not_estimated() -> None:
    _, result, provider = run(feed([("de:1:station-a:1", 4, None)] * 3))

    assert result.entities == ()
    read = provider.read()
    assert read.availability is Availability.DEGRADED
    assert read.error is not None
    assert read.error.message == (
        "no published departure delay in the window (3 departures without delay; "
        "3 trip updates with 3 timed stop events; feed 1 min old)"
    )


def test_unknown_stop_ids_and_implausible_delays_degrade_the_read() -> None:
    _, _, provider = run(feed(STANDARD + [("unknown:9", 3, 60), ("de:1:station-b:1", 4, 99_999)]))

    read = provider.read()
    assert read.availability is Availability.DEGRADED
    assert read.error is not None
    assert read.error.message == (
        "1 of 5 stop ids with departures are not in the static GTFS; ignored 1 implausible delay(s)"
    )


def test_old_feeds_are_stale_and_missing_timestamps_are_said() -> None:
    _, _, stale = run(feed(STANDARD, stamp=NOW - timedelta(minutes=20)))
    assert stale.read().freshness is Freshness.STALE

    _, _, unstamped = run(feed(STANDARD, stamp=None))
    read = unstamped.read()
    assert read.availability is Availability.DEGRADED
    assert read.error is not None and "timestamp missing" in read.error.message


def test_feed_outage_or_garbage_makes_discovery_unavailable() -> None:
    _, down, provider = run(OSError("down"))
    assert down.status is DiscoveryStatus.UNAVAILABLE
    assert down.error is not None and down.error.code is ProviderErrorCode.UPSTREAM
    assert provider.read().availability is Availability.UNAVAILABLE

    _, garbage, _ = run(b"\xff\x00not protobuf")
    assert garbage.status is DiscoveryStatus.UNAVAILABLE
    assert garbage.error is not None
    assert garbage.error.code is ProviderErrorCode.INVALID_RESPONSE


def test_shared_provider_contract() -> None:
    assert_provider_contract(
        ProviderContractCases(
            city=BERLIN,
            available=run(feed(STANDARD))[2],
            degraded=run(feed(STANDARD + [("unknown:9", 3, 60)]))[2],
            unavailable=run(OSError("down"))[2],
        )
    )


def test_config_rejects_unknown_keys(tmp_path: Path) -> None:
    path = tmp_path / "delays.yaml"
    path.write_text(
        (ROOT / "cities" / "berlin" / "providers" / "vbb_stop_delays.yaml").read_text()
        + "radius_km: 3\n"
    )
    with pytest.raises(VbbStopDelaysConfigurationError):
        load_vbb_stop_delays_config(path)

"""Synthetic upstream responses for twin tests.

Everything here is illustrative test data in the real upstream formats. It is
not real station metadata and not real measurements.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from urbanium.providers.dwd.air_temperature import DWD_NOW_BASE_URL
from urbanium.providers.dwd.discovery import DWD_NOW_STATION_LIST_URL
from urbanium.providers.dwd.precipitation import DWD_RR_NOW_BASE_URL, DWD_RR_STATION_LIST_URL
from urbanium.providers.dwd.warnings import DWD_GEOSERVER_URL
from urbanium.providers.pegelonline.water_level import PEGELONLINE_BASE_URL
from urbanium.providers.uba.air_quality import UBA_BASE_URL
from urbanium.providers.wasserportal.water_level import OVERVIEW_URL as WASSERPORTAL_OVERVIEW_URL
from urbanium.providers.wasserportal.water_level import PORTAL_URL as WASSERPORTAL_URL

UBA_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "uba"
WARNING_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dwd_warnings"
GBFS_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "gbfs"
WFS_AREA_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "wfs_areas"
WASSERPORTAL_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "wasserportal"

VBB_RT_URL = "https://production.gtfsrt.vbb.de/data"
VBB_STATIC_PREFIX = "https://unternehmen.vbb.de/"
# Stop ids and positions are invented; one stop lies near gauge 580001.
STATIC_STOPS = [
    ("900100003", "Beispielhaltestelle Spree", 52.512, 13.415),
    ("900200005", "Beispielhaltestelle Süd", 52.45, 13.30),
]
ALERTS = [
    ("alert-a", "Ersatzverkehr Beispiellinie", ["900100003", "unknown:1"]),
    ("alert-b", "Aufzug außer Betrieb", ["900200005"]),
]


# (trip, stop, minutes after the feed time, published delay in s; None = canceled)
TRIP_UPDATES = [
    ("t1", "900100003", 2, 60),
    ("t2", "900100003", 8, 420),
    ("t3", "900100003", 15, 180),
    ("t4", "900200005", 3, 0),
    ("t5", "900200005", 9, 30),
    ("t6", "900200005", 20, 60),
    ("t7", "900200005", 90, 900),  # outside the window
    ("t8", "unknown:2", 4, 120),
    ("t9", "", 0, None),
]


def vbb_feed(*, at: datetime | None = None) -> bytes:
    from google.transit import gtfs_realtime_pb2

    message = gtfs_realtime_pb2.FeedMessage()
    message.header.gtfs_realtime_version = "2.0"
    message.header.timestamp = int(((at or NOW) - timedelta(minutes=1)).timestamp())
    for alert_id, text, stops in ALERTS:
        entity = message.entity.add()
        entity.id = alert_id
        for stop in stops:
            entity.alert.informed_entity.add().stop_id = stop
        translation = entity.alert.header_text.translation.add()
        translation.text = text
        translation.language = "de"
    reference = int((at or NOW).timestamp())
    for trip, stop, minutes_ahead, delay in TRIP_UPDATES:
        entity = message.entity.add()
        entity.id = f"trip-{trip}-{stop}-{minutes_ahead}"
        entity.trip_update.trip.trip_id = trip
        if delay is None:
            entity.trip_update.trip.schedule_relationship = (
                gtfs_realtime_pb2.TripDescriptor.CANCELED
            )
            continue
        update = entity.trip_update.stop_time_update.add()
        update.stop_id = stop
        update.departure.time = reference + minutes_ahead * 60
        update.departure.delay = delay
    return message.SerializeToString()


def gtfs_zip() -> bytes:
    rows = ["stop_id,stop_name,stop_lat,stop_lon"] + [
        f"{sid},{name},{lat},{lon}" for sid, name, lat, lon in STATIC_STOPS
    ]
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr("stops.txt", "\n".join(rows) + "\n")
    return buffer.getvalue()


NOW = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
INVENTORY_HEADER = (
    "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge "
    "Stationsname Bundesland Abgabe\n"
    "----------- --------- --------- ------------- --------- --------- "
    "----------------------------------------- ---------- ------\n"
)


def dwd_archive(station_id: str, values: list[float], *, end: datetime = NOW) -> bytes:
    """A `now` archive with one value every 10 minutes ending 10 minutes before `end`."""

    rows = ["STATIONS_ID;MESS_DATUM;  QN;PP_10;TT_10;TM5_10;RF_10;TD_10;eor"]
    last = end.replace(minute=end.minute - end.minute % 10) - timedelta(minutes=10)
    for index, value in enumerate(values):
        moment = last - timedelta(minutes=10 * (len(values) - 1 - index))
        rows.append(f"{station_id};{moment:%Y%m%d%H%M};3;1010.0;{value:.1f};-999;80.0;1.0;eor")
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr(
            f"produkt_zehn_now_tu_{end:%Y%m%d}_{end:%Y%m%d}_{station_id}.txt",
            "\n".join(rows) + "\n",
        )
    return buffer.getvalue()


def dwd_recent(station_id: str, *, end: datetime = NOW, days: int = 3) -> bytes:
    """A `recent` archive: 10-minute values up to the day before `end`, 0.1 °C per hour warmer."""

    last = end.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(minutes=10)
    rows = ["STATIONS_ID;MESS_DATUM;  QN;PP_10;TT_10;TM5_10;RF_10;TD_10;eor"]
    steps = days * 144
    for index in range(steps):
        moment = last - timedelta(minutes=10 * (steps - 1 - index))
        value = "-999" if index == 5 else f"{index / 60:.1f}"
        rows.append(f"{station_id};{moment:%Y%m%d%H%M};3;1010.0;{value};-999;80.0;1.0;eor")
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr(
            f"produkt_zehn_min_tu_20250601_{last:%Y%m%d}_{station_id}.txt", "\n".join(rows) + "\n"
        )
    return buffer.getvalue()


def rr_archive(station_id: str, values: list[float | None], *, end: datetime = NOW) -> bytes:
    """A precipitation `now` archive, one 10-minute sum per value; None is written as -999."""

    rows = ["STATIONS_ID;MESS_DATUM;  QN;RWS_DAU_10;RWS_10;RWS_IND_10;eor"]
    last = end.replace(minute=end.minute - end.minute % 10) - timedelta(minutes=10)
    for index, value in enumerate(values):
        moment = last - timedelta(minutes=10 * (len(values) - 1 - index))
        text = "-999" if value is None else f"{value:.2f}"
        rows.append(f"{station_id};{moment:%Y%m%d%H%M};3;0;{text};0;eor")
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr(
            f"produkt_zehn_now_rr_{end:%Y%m%d}_{end:%Y%m%d}_{station_id}.txt",
            "\n".join(rows) + "\n",
        )
    return buffer.getvalue()


# Invented 10-minute precipitation sums per Berlin station, oldest first.
RAIN = {
    "10001": [0.0, 0.1, 0.2, 0.3, 0.0, 0.4, 0.5],
    "10002": [0.0] * 7,
    "10003": [0.1, 0.1, None, 0.2, 0.0, 0.0, 0.0],  # a gap in the last hour
}


# Invented NEA stations: two in Singapore, one outside the search area.
SG_STATIONS = [
    ("S50", "Example Clementi Road", 1.3337, 103.7768),
    ("S107", "Example East Coast Parkway", 1.3135, 103.9625),
    ("S999", "Example Outside", 1.60, 103.70),
]


def datagovsg_page(kind: str, *, end: datetime = NOW, blocks: int = 25) -> bytes:
    """A data.gov.sg v2 real-time page, newest block first (rainfall: 5-min, else 1-min)."""

    step = timedelta(minutes=5 if kind == "rainfall" else 1)
    last = end.replace(second=0, microsecond=0) - timedelta(minutes=end.minute % 5)
    readings = []
    for index in range(blocks):
        moment = (last - step * index).astimezone(timezone(timedelta(hours=8)))
        values = []
        for number, (sid, _, _, _) in enumerate(SG_STATIONS):
            if kind == "rainfall":
                # S50: steady 0.6 mm per 5 minutes; S107 misses one block.
                if sid == "S107" and index == 3:
                    continue
                values.append({"stationId": sid, "value": 0.6 if sid == "S50" else 0})
            else:
                values.append({"stationId": sid, "value": round(30.1 - number * 0.8, 1)})
        readings.append({"timestamp": moment.isoformat(), "data": values})
    document = {
        "code": 0,
        "errorMsg": "",
        "data": {
            "stations": [
                {
                    "id": sid,
                    "deviceId": sid,
                    "name": name,
                    "location": {"latitude": lat, "longitude": lon},
                }
                for sid, name, lat, lon in SG_STATIONS
            ],
            "readings": readings,
            "readingType": "TB1 Rainfall 5 Minute Total F" if kind == "rainfall" else "DBT 1M F",
            "readingUnit": "mm" if kind == "rainfall" else "deg C",
            "paginationToken": "example",
        },
    }
    return json.dumps(document).encode("utf-8")


# Invented taxi positions: three in one cell, one in another, one outside the area.
TAXIS = [[103.840, 1.285], [103.841, 1.286], [103.842, 1.284], [103.95, 1.35], [104.5, 1.6]]


SG_REGIONS = {
    "west": (1.35735, 103.7),
    "north": (1.41803, 103.82),
    "east": (1.35735, 103.94),
    "south": (1.29587, 103.82),
    "central": (1.35735, 103.82),
}


def psi_page(*, end: datetime = NOW, hours: int = 3) -> bytes:
    """A data.gov.sg PSI page: hourly items, region values per reading; central misses PM10."""

    items = []
    for hour in range(hours):
        moment = (end - timedelta(hours=hour)).astimezone(timezone(timedelta(hours=8)))
        regions = [*SG_REGIONS, "national"]
        readings = {
            "psi_twenty_four_hourly": {r: 40 + i + hour for i, r in enumerate(regions)},
            "pm25_twenty_four_hourly": {r: 10 + i for i, r in enumerate(regions)},
            "pm10_twenty_four_hourly": {r: 20 + i for i, r in enumerate(regions) if r != "central"},
        }
        items.append(
            {
                "date": moment.date().isoformat(),
                "updatedTimestamp": moment.isoformat(),
                "timestamp": moment.isoformat(),
                "readings": readings,
            }
        )
    metadata = [
        {"name": name, "labelLocation": {"latitude": lat, "longitude": lon}}
        for name, (lat, lon) in SG_REGIONS.items()
    ] + [{"name": "national", "labelLocation": {"latitude": 0, "longitude": 0}}]
    return json.dumps(
        {"code": 0, "errorMsg": "", "data": {"regionMetadata": metadata, "items": items}}
    ).encode("utf-8")


# Invented NWS stations (id, name, latitude, longitude, temperature in degC); one outside.
NWS_STATIONS = [
    ("KNYC", "Example Central Park", 40.7790, -73.9693, 3.9),
    ("KLGA", "Example LaGuardia Airport", 40.7794, -73.8803, 4.4),
    ("KJFK", "Example JFK Airport", 40.6392, -73.7639, 5.0),
    ("KHPN", "Example Westchester Airport", 41.0670, -73.7076, 2.2),
]


def nws_answer(url: str, *, end: datetime = NOW) -> bytes:
    """Station list for the points request, else hourly observations at :51 for one station."""

    if "/points/" in url:
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {"stationIdentifier": sid, "name": name},
            }
            for sid, name, lat, lon, _ in NWS_STATIONS
        ]
        return json.dumps({"type": "FeatureCollection", "features": features}).encode("utf-8")
    sid = url.split("/stations/", 1)[1].split("/", 1)[0]
    base = next(item[4] for item in NWS_STATIONS if item[0] == sid)
    last = end.replace(minute=51, second=0, microsecond=0)
    if last > end:
        last -= timedelta(hours=1)
    features = []
    for hour in range(6):
        quality = "X" if sid == "KJFK" and hour == 0 else "V"
        features.append(
            {
                "properties": {
                    "timestamp": (last - timedelta(hours=hour)).isoformat(),
                    "temperature": {
                        "unitCode": "wmoUnit:degC",
                        "value": base - 0.3 * hour,
                        "qualityControl": quality,
                    },
                }
            }
        )
    return json.dumps({"type": "FeatureCollection", "features": features}).encode("utf-8")


def usgs_answer(*, end: datetime = NOW) -> bytes:
    """Invented USGS IV answer: a rising creek, a site with a malfunction, one outside the area."""

    def site(
        code: str, name: str, lat: float, lon: float, values: list[tuple[str, list[str]]]
    ) -> dict:  # type: ignore[type-arg]
        moments = [end - timedelta(minutes=15 * (len(values) - 1 - i)) for i in range(len(values))]
        return {
            "sourceInfo": {
                "siteName": name,
                "siteCode": [{"value": code, "agencyCode": "USGS"}],
                "geoLocation": {"geogLocation": {"latitude": lat, "longitude": lon}},
            },
            "variable": {"unit": {"unitCode": "ft"}, "noDataValue": -999999.0},
            "values": [
                {
                    "value": [
                        {
                            "value": value,
                            "qualifiers": flags,
                            "dateTime": moment.astimezone(
                                timezone(timedelta(hours=-5))
                            ).isoformat(),
                        }
                        for moment, (value, flags) in zip(moments, values, strict=True)
                    ]
                }
            ],
        }

    rising = [(f"{1.0 + 0.05 * i:.2f}", ["P"]) for i in range(25)]
    broken = [("1.20", ["P"])] * 24 + [("-999999", ["P", "Eqp"])]
    series = [
        site("01302020", "Example Bronx River", 40.8623, -73.8744, rising),
        site("01311143", "Example Alley Creek", 40.7564, -73.7464, broken),
        site("01390000", "Example Outside Creek", 41.2, -74.5, rising),
    ]
    return json.dumps({"value": {"timeSeries": series}}).encode("utf-8")


def taxi_feed(*, at: datetime = NOW) -> bytes:
    stamp = at.astimezone(timezone(timedelta(hours=8))).isoformat()
    return json.dumps(
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "MultiPoint", "coordinates": TAXIS + [["x", 1]]},
                    "properties": {
                        "timestamp": stamp,
                        "taxi_count": len(TAXIS),
                        "api_info": {"status": "healthy"},
                    },
                }
            ],
        }
    ).encode("utf-8")


def gauge(
    uuid: str, number: str, name: str, lat: float, lon: float, water: str
) -> dict[str, object]:
    return {
        "uuid": uuid,
        "number": number,
        "shortname": name[:40],
        "longname": name,
        "agency": "EXAMPLE",
        "latitude": lat,
        "longitude": lon,
        "water": {"shortname": water, "longname": water},
        "timeseries": [{"shortname": "W", "longname": "WASSERSTAND ROHDATEN", "unit": "cm"}],
    }


# Wasserportal single values in m+NHN, one every 15 minutes up to NOW (oldest first).
WASSERPORTAL_SERIES: dict[str, list[str]] = {
    # Am Freibad (gauge zero 32.31): steady at 97 cm, then up 12 cm in the last hour.
    "5819900": ["33,28"] * 92 + ["33,31", "33,35", "33,38", "33,40"],
    # Allee der Kosmonauten (gauge zero 45.61): steady at 21 cm.
    "5865900": ["45,82"] * 96,
}


def wasserportal_values(number: str, *, end: datetime = NOW) -> bytes:
    """A single-value CSV as the portal sends it: CET timestamps, decimal commas, Latin-1."""

    values = WASSERPORTAL_SERIES[number]
    cet = timezone(timedelta(hours=1))
    rows = [
        f'Datum;Einzelwert;"Stationsnummer: {number}";"Stationsname: Testpegel";'
        '"Gewässer: Testgewässer";"Wasserstand in m+NHN";"Fehlwerte: -777"'
    ]
    for index, value in enumerate(values):
        moment = (end - timedelta(minutes=15 * (len(values) - 1 - index))).astimezone(cet)
        rows.append(f'"{moment:%d.%m.%Y %H:%M}";{value}')
    return ("\n".join(rows) + "\n").encode("cp1252")


def measurements(values: list[float], *, end: datetime = NOW) -> bytes:
    last = end.replace(minute=end.minute - end.minute % 15) - timedelta(minutes=15)
    rows = [
        {
            "timestamp": (last - timedelta(minutes=15 * (len(values) - 1 - i))).isoformat(),
            "value": value,
        }
        for i, value in enumerate(values)
    ]
    return json.dumps(rows).encode("utf-8")


BERLIN_STATIONS = [
    ("10001", 52.52, 13.40, "Beispielstation Mitte", [3.0, 3.2, 3.4]),
    ("10002", 52.45, 13.30, "Beispielstation Sued", [2.0, 2.2, 2.6]),
    ("10003", 52.56, 13.31, "Beispielstation Nord", [2.5, 2.7, 2.9]),
]
MAINZ_STATIONS = [("20001", 49.97, 8.21, "Beispielstation Mainz", [5.0, 5.1, 5.3])]
BERLIN_GAUGES = [
    (
        "11111111-1111-4111-8111-111111111111",
        "580001",
        "BEISPIELPEGEL SPREE",
        52.51,
        13.41,
        "SPREE",
    ),
    (
        "22222222-2222-4222-8222-222222222222",
        "580002",
        "BEISPIELPEGEL HAVEL",
        52.54,
        13.21,
        "HAVEL",
    ),
]


def upstream(
    *,
    broken: set[str] | None = None,
) -> Callable[[str, float], bytes]:
    """Route upstream URLs to synthetic responses; `broken` URL fragments raise OSError."""

    broken = broken or set()
    inventory = INVENTORY_HEADER + "".join(
        f"{sid} 19900101 20261122 40 {lat:.4f} {lon:.4f} {name} Berlin Frei\n"
        for sid, lat, lon, name, _ in BERLIN_STATIONS + MAINZ_STATIONS
    )
    archives = {
        sid: dwd_archive(sid, values) for sid, _, _, _, values in BERLIN_STATIONS + MAINZ_STATIONS
    }
    stations = json.dumps([gauge(*item) for item in BERLIN_GAUGES]).encode("utf-8")
    series = {
        BERLIN_GAUGES[0][0]: measurements([300.0] * 20 + [301.0, 305.0, 309.0, 312.0, 314.0]),
        BERLIN_GAUGES[1][0]: measurements([220.0] * 25),
    }

    def fetch(url: str, timeout: float) -> bytes:
        if any(fragment in url for fragment in broken):
            raise OSError("synthetic outage")
        if url == VBB_RT_URL:
            return vbb_feed()
        if url.startswith(VBB_STATIC_PREFIX):
            return gtfs_zip()
        if url in (DWD_NOW_STATION_LIST_URL, DWD_RR_STATION_LIST_URL):
            return inventory.encode("latin-1")
        if url.startswith(DWD_RR_NOW_BASE_URL):
            sid = url.rsplit("_nieder_", 1)[1][:5]
            if sid in RAIN:
                return rr_archive(sid, RAIN[sid])
            raise OSError("404")
        if "/air_temperature/recent/" in url:
            sid = url.rsplit("_TU_", 1)[1][:5]
            if sid in archives:
                return dwd_recent(sid)
            raise OSError("404")
        if url.startswith(DWD_NOW_BASE_URL):
            sid = url.rsplit("_TU_", 1)[1][:5]
            if sid in archives:
                return archives[sid]
            raise OSError("404")
        if url.startswith("https://api.weather.gov/"):
            return nws_answer(url)
        if url.startswith("https://waterservices.usgs.gov/nwis/iv/?"):
            return usgs_answer()
        if url.startswith("https://gbfs.citibikenyc.com/"):
            return (GBFS_FIXTURES / url.rsplit("/", 1)[1]).read_bytes()
        if url.startswith("https://api.data.gov.sg/v1/transport/taxi-availability"):
            return taxi_feed()
        if url.startswith("https://api-open.data.gov.sg/v2/real-time/api/"):
            kind = url.rsplit("/", 1)[1].split("?", 1)[0]
            return psi_page() if kind == "psi" else datagovsg_page(kind)
        if url.startswith("https://gdi.berlin.de/services/wfs/gwm?"):
            return (WASSERPORTAL_FIXTURES / "groundwater_wells.json").read_bytes()
        if url.startswith("https://gdi.berlin.de/services/wfs/"):
            return (WFS_AREA_FIXTURES / "flood_areas.json").read_bytes()
        if url.startswith("https://gbfs.nextbike.net/"):
            return (GBFS_FIXTURES / url.rsplit("/", 1)[1]).read_bytes()
        if url.startswith(f"{DWD_GEOSERVER_URL}?"):
            if "Warngebiete_Kreise" in url:
                # Only Berlin's sample points fall into the invented cells.
                inside = "Point%2852." in url and "%2013." in url
                return (
                    (WARNING_FIXTURES / "cells.json").read_bytes()
                    if inside
                    else (b'{"type":"FeatureCollection","features":[]}')
                )
            return (WARNING_FIXTURES / "warnings.json").read_bytes()
        if url.startswith(f"{UBA_BASE_URL}/stations/"):
            return (UBA_FIXTURES / "stations.json").read_bytes()
        if url.startswith(f"{UBA_BASE_URL}/airquality/"):
            return (UBA_FIXTURES / "airquality.json").read_bytes()
        if url.startswith(f"{WASSERPORTAL_URL}messwerte.php?anzeige=tabelle&thema=gws"):
            return (WASSERPORTAL_FIXTURES / "groundwater_overview.html").read_bytes()
        if url == WASSERPORTAL_OVERVIEW_URL:
            return (WASSERPORTAL_FIXTURES / "overview.html").read_bytes()
        if url.startswith(f"{WASSERPORTAL_URL}station.php?anzeige=i&"):
            number = url.rsplit("station=", 1)[1]
            path = WASSERPORTAL_FIXTURES / f"station_{number}.html"
            if path.is_file():
                return path.read_bytes()
            raise OSError("404")
        if url.startswith(f"{WASSERPORTAL_URL}station.php?anzeige=d&"):
            number = url.split("station=", 1)[1].split("&", 1)[0]
            if number in WASSERPORTAL_SERIES:
                return wasserportal_values(number)
            raise OSError("404")
        if url.startswith(f"{PEGELONLINE_BASE_URL}/stations.json"):
            return stations if "latitude=52" in url else b"[]"
        if url.startswith(f"{PEGELONLINE_BASE_URL}/stations/"):
            uuid = url.split("/stations/", 1)[1].split("/", 1)[0]
            return series[uuid]
        raise AssertionError(f"unexpected url {url}")

    return fetch

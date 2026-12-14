"""Write a synthetic recording for offline development of the Twin Explorer.

Every response is invented example data in the real upstream formats. The
manifest is marked `synthetic`, snapshots built from it carry
`data_mode: synthetic`, and the explorer labels them as example data.

    python demo/sample_recording.py /tmp/urbanium-sample
    urbanium-twin build --replay /tmp/urbanium-sample --out demo/explorer/data
"""

import argparse
import json
import math
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from urbanium.providers.datagovsg.readings import DATAGOVSG_BASE_URL
from urbanium.providers.datagovsg.readings import SINGAPORE as SGT
from urbanium.providers.dwd.air_temperature import DWD_NOW_BASE_URL
from urbanium.providers.dwd.discovery import DWD_NOW_STATION_LIST_URL
from urbanium.providers.dwd.precipitation import DWD_RR_NOW_BASE_URL, DWD_RR_STATION_LIST_URL
from urbanium.providers.dwd.warnings import DWD_GEOSERVER_URL
from urbanium.providers.pegelonline.water_level import PEGELONLINE_BASE_URL
from urbanium.providers.uba.air_quality import CET, STATIONS_URL, UBA_BASE_URL
from urbanium.providers.usgs.water_level import USGS_IV_URL
from urbanium.providers.wasserportal.water_level import PORTAL_URL as WASSERPORTAL_URL
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings
from urbanium.twin.fetching import RecordingFetcher
from urbanium.twin.snapshot import DataMode, build_city_snapshot

RECORDED_AT = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
STATE = {
    "berlin": "Berlin",
    "mainz": "Rheinland-Pfalz",
    "hamburg": "Hamburg",
    "koeln": "Nordrhein-Westfalen",
    "dresden": "Sachsen",
    "frankfurt": "Hessen",
    "muenchen": "Bayern",
}

# (city, offset within area as fractions, name, base temperature)
STATIONS = {
    "dresden": [
        (0.55, 0.45, "Beispielstation Dresden Mitte", 2.4),
        (0.25, 0.70, "Beispielstation Dresden Süd", 1.9),
        (0.80, 0.30, "Beispielstation Dresden Nord", 1.6),
    ],
    "frankfurt": [
        (0.45, 0.55, "Beispielstation Frankfurt Innenstadt", 6.8),
        (0.15, 0.60, "Beispielstation Frankfurt Süd", 6.1),
        (0.75, 0.70, "Beispielstation Frankfurt Nordost", 5.9),
    ],
    "muenchen": [
        (0.50, 0.50, "Beispielstation München Stadt", 1.2),
        (1.40, 0.70, "Beispielstation Umland Nord", 0.4),
        (-0.35, 0.30, "Beispielstation Umland Süd", 0.1),
    ],
    "berlin": [
        (0.50, 0.48, "Beispielstation Mitte", 4.6),
        (0.32, 0.30, "Beispielstation Südwest", 3.1),
        (0.78, 0.33, "Beispielstation Nord", 3.4),
        (0.62, 0.80, "Beispielstation Ost", 3.0),
        (0.18, 0.62, "Beispielstation Süd", 2.6),
        (0.55, 0.12, "Beispielstation West", 3.3),
    ],
    # Fractions outside 0..1 place a station in the surroundings ring.
    "mainz": [
        (0.35, 0.40, "Beispielstation Mainz", 6.1),
        (1.35, 0.20, "Beispielstation Umland Nord", 5.4),
        (-0.40, 0.75, "Beispielstation Umland Süd", 6.6),
    ],
    "hamburg": [
        (0.52, 0.45, "Beispielstation Hafen", 6.4),
        (0.80, 0.55, "Beispielstation Nord", 5.2),
        (0.30, 0.70, "Beispielstation Ost", 5.6),
        (0.40, 0.20, "Beispielstation West", 5.9),
    ],
    "koeln": [
        (0.50, 0.50, "Beispielstation Innenstadt", 7.3),
        (0.25, 0.75, "Beispielstation Südost", 6.2),
        (0.75, 0.30, "Beispielstation Nordwest", 6.5),
    ],
}
BERLIN_GAUGES = [
    ("BERLIN-MÜHLENDAMM OP", 52.514460, 13.411460, "SPREE-ODER-WASSERSTRASSE", 337, 3),
    ("BERLIN-MÜHLENDAMM UP", 52.514897, 13.408690, "SPREE-ODER-WASSERSTRASSE", 192, 2),
    ("BERLIN-OBERSCHLEUSE UP", 52.497408, 13.448833, "LANDWEHRKANAL", 184, -1),
    ("BERLIN-OBERSCHLEUSE OP", 52.498278, 13.449730, "LANDWEHRKANAL", 340, 4),
    ("BERLIN-UNTERSCHLEUSE OP", 52.511402, 13.336519, "LANDWEHRKANAL", 205, 1),
    ("BERLIN-UNTERSCHLEUSE UP", 52.511608, 13.335037, "LANDWEHRKANAL", 158, 0),
    ("BERLIN-PLÖTZENSEE UP", 52.543036, 13.323859, "BERLIN-SPANDAUER-SCHIFFFAHRTSKANAL", 211, -2),
    ("BERLIN-PLÖTZENSEE OP", 52.543700, 13.323142, "BERLIN-SPANDAUER-SCHIFFFAHRTSKANAL", 254, 1),
    ("BERLIN-CHARLOTTENBURG OP", 52.531423, 13.292224, "SPREE-ODER-WASSERSTRASSE", 214, 0),
    ("BERLIN-CHARLOTTENBURG UP", 52.530037, 13.282545, "SPREE-ODER-WASSERSTRASSE", 174, -6),
    ("BERLIN-KÖPENICK", 52.429690, 13.573986, "SPREE-ODER-WASSERSTRASSE", 222, 7),
    ("BERLIN-SPANDAU UP", 52.540064, 13.209346, "HAVEL-ODER-WASSERSTRASSE", 239, -9),
    ("BERLIN-SPANDAU OP", 52.541856, 13.209042, "HAVEL-ODER-WASSERSTRASSE", 268, -2),
    ("KLEINMACHNOW OP", 52.395689, 13.209949, "TELTOWKANAL", 312, 1),
    ("KLEINMACHNOW UP", 52.395529, 13.207976, "TELTOWKANAL", 241, 0),
    ("BERLIN-SCHMÖCKWITZ", 52.374398, 13.653581, "DAHME-WASSERSTRASSE", 181, 2),
    ("WERNSDORF UP", 52.372628, 13.707554, "SPREE-ODER-WASSERSTRASSE", 202, 3),
    ("WERNSDORF OP", 52.371176, 13.711208, "SPREE-ODER-WASSERSTRASSE", 361, 1),
    ("SCHÖNWALDE OP", 52.607862, 13.088864, "HAVELKANAL", 296, 0),
]

# (city, offset, name, water, base level cm, change over 24 h cm)
GAUGES: dict[str, object] = {
    # Berlin uses the published gauge positions (PEGELONLINE reference data,
    # DL-DE->Zero-2.0) so the explorer is tested at real density. Levels stay invented.
    "berlin": "real_positions",
    "mainz": [(0.62, 0.66, "BEISPIELPEGEL RHEIN", "RHEIN", 296, 22)],
    "dresden": [(0.55, 0.50, "BEISPIELPEGEL ELBE", "ELBE", 182, 9)],
    "frankfurt": [(0.45, 0.50, "BEISPIELPEGEL MAIN", "MAIN", 210, 4)],
    "hamburg": [
        (0.50, 0.42, "BEISPIELPEGEL ELBE HAFEN", "ELBE", 520, 140),
        (0.40, 0.75, "BEISPIELPEGEL ELBE OST", "ELBE", 480, 120),
    ],
    "koeln": [
        (0.50, 0.55, "BEISPIELPEGEL RHEIN INNENSTADT", "RHEIN", 344, 31),
        (0.20, 0.62, "BEISPIELPEGEL RHEIN SÜD", "RHEIN", 368, 28),
    ],
}


# (offset within area as fractions, name, type, NO2, PM10, PM2.5, O3 in µg/m³, UBA class)
AIR_STATIONS = {
    "dresden": [(0.52, 0.48, "Beispiel Luftmessstelle Dresden-Nord", "Verkehr", 41, 21, 13, 19, 1)],
    "frankfurt": [
        (0.48, 0.52, "Beispiel Luftmessstelle Frankfurt-Ost", "Verkehr", 47, 23, 14, 16, 2)
    ],
    "muenchen": [
        (0.50, 0.48, "Beispiel Luftmessstelle Landshuter Allee", "Verkehr", 58, 25, 15, 12, 2),
        (0.35, 0.60, "Beispiel Luftmessstelle Lothstraße", "Hintergrund", 24, 15, 9, 33, 1),
    ],
    "berlin": [
        (0.52, 0.45, "Beispiel Luftmessstelle Mitte", "Verkehr", 46, 24, 14, 18, 2),
        (0.60, 0.40, "Beispiel Luftmessstelle Wedding", "Hintergrund", 27, 17, 10, 31, 1),
        (0.40, 0.58, "Beispiel Luftmessstelle Neukölln", "Hintergrund", 31, 21, 13, 26, 1),
        (0.22, 0.42, "Beispiel Luftmessstelle Marienfelde", "Hintergrund", 14, 12, 8, 49, 0),
        (0.55, 0.62, "Beispiel Luftmessstelle Frankfurter Allee", "Verkehr", 52, 26, 15, 15, 2),
        (0.72, 0.22, "Beispiel Luftmessstelle Frohnau", "Hintergrund", 9, 10, 6, 55, 0),
    ],
    "mainz": [
        (0.45, 0.45, "Beispiel Luftmessstelle Mainz Zentrum", "Verkehr", 38, 19, 11, 22, 1),
        (0.30, 0.70, "Beispiel Luftmessstelle Mainz Mombach", "Hintergrund", 21, 15, 9, 37, 1),
    ],
    "hamburg": [
        (0.48, 0.50, "Beispiel Luftmessstelle Hafen", "Industrie", 35, 22, 12, 30, 1),
        (0.62, 0.55, "Beispiel Luftmessstelle Habichtstraße", "Verkehr", 49, 23, 13, 17, 2),
        (0.30, 0.30, "Beispiel Luftmessstelle Blankenese", "Hintergrund", 12, 11, 7, 52, 0),
    ],
    "koeln": [
        (0.52, 0.48, "Beispiel Luftmessstelle Turiner Straße", "Verkehr", 55, 27, 16, 14, 2),
        (0.30, 0.65, "Beispiel Luftmessstelle Rodenkirchen", "Hintergrund", 23, 16, 10, 34, 1),
    ],
}
AIR_INDICES = [
    "station id",
    "station code",
    "station name",
    "station city",
    "station synonym",
    "station active from",
    "station active to",
    "station longitude",
    "station latitude",
    "network id",
    "station setting id",
    "station type id",
    "network code",
    "network name",
    "station setting name",
    "station setting short name",
    "station type name",
    "station street",
    "station street nr",
    "station zip code",
]


def _air_quality(registry: CityRegistry) -> tuple[bytes, bytes]:
    """Invented stations and hourly index rows in the UBA air-data v3 layout."""

    stations: dict[str, list[object]] = {}
    rows: dict[str, dict[str, list[object]]] = {}
    number = 9000
    for city in registry.cities:
        area = city.area
        assert area is not None
        for fy, fx, name, kind, no2, pm10, pm25, o3, klass in AIR_STATIONS.get(city.id, []):
            number += 1
            sid = str(number)
            lat = area.south + fy * (area.north - area.south)
            lon = area.west + fx * (area.east - area.west)
            stations[sid] = [
                sid,
                f"DEXX{number % 1000:03d}",
                name,
                city.name,
                None,
                "2000-01-01",
                None,
                f"{lon:.4f}",
                f"{lat:.4f}",
                "99",
                "1",
                "1",
                "XX",
                "Beispielnetz",
                "städtisches Gebiet",
                "urban",
                kind,
                "Beispielstraße",
                "1",
                "00000",
            ]
            hours: dict[str, list[object]] = {}
            end = RECORDED_AT.astimezone(CET).replace(minute=0, second=0, microsecond=0)
            for back in range(12, 0, -1):
                stop = end - timedelta(hours=back - 1)
                start = stop - timedelta(hours=1)
                wave = math.sin(back / 3)
                hours[f"{start:%Y-%m-%d %H:%M:%S}"] = [
                    f"{stop:%Y-%m-%d %H:%M:%S}",
                    klass if back > 3 else max(0, klass - (back % 2)),
                    0,
                    [5, round(no2 + 6 * wave), klass, "0.5"],
                    [1, round(pm10 + 2 * wave), max(0, klass - 1), "0.4"],
                    [9, round(pm25 + wave), max(0, klass - 1), "0.4"],
                    [3, round(o3 - 5 * wave), 0, "0.3"],
                ]
            rows[sid] = hours
    station_doc = {
        "request": {"use": "airquality", "lang": "de", "index": "id"},
        "indices": AIR_INDICES,
        "data": stations,
        "count": len(stations),
    }
    quality_doc = {
        "request": {"lang": "de", "index": "code"},
        "indices": {
            "data": {
                "station id": {
                    "date start (CET)": ["date end (CET)"],
                    "date start": {
                        "1": "total index",
                        "2": "data incomplete",
                        "3": ["component id", "value", "index", "y-value"],
                    },
                }
            }
        },
        "data": rows,
        "count": len(rows),
    }
    return (
        json.dumps(station_doc, ensure_ascii=False).encode("utf-8"),
        json.dumps(quality_doc).encode("utf-8"),
    )


# One invented warn cell per city: (name, [(event, CAP severity, urgency, headline)])
WARN_CELLS = {
    "berlin": (
        "Beispiel-Warngebiet Berlin",
        [
            ("GLÄTTE", "Minor", "Immediate", "Beispiel: Amtliche WARNUNG vor GLÄTTE"),
            ("STURMBÖEN", "Moderate", "Future", "Beispiel: Vorabinformation STURMBÖEN"),
        ],
    ),
    "hamburg": (
        "Beispiel-Warngebiet Hamburg",
        [
            ("STURMBÖEN", "Moderate", "Immediate", "Beispiel: Amtliche WARNUNG vor STURMBÖEN"),
        ],
    ),
    "koeln": ("Beispiel-Warngebiet Köln", []),
    "mainz": ("Beispiel-Warngebiet Mainz", []),
}


def _warnings(registry: CityRegistry) -> dict[str, tuple[bytes, bytes]]:
    """Invented warn cells (GeoJSON outline = city area) and warnings per city."""

    out: dict[str, tuple[bytes, bytes]] = {}
    for index, city in enumerate(registry.cities):
        area = city.area
        assert area is not None
        name, warnings = WARN_CELLS.get(city.id, (f"Beispiel-Warngebiet {city.name}", []))
        cell_id = f"9{index:02d}000000"
        ring = [
            [area.west, area.south],
            [area.east, area.south],
            [area.east, area.north],
            [area.west, area.north],
            [area.west, area.south],
        ]
        cells = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "MultiPolygon", "coordinates": [[ring]]},
                    "properties": {"WARNCELLID": int(cell_id), "NAME": name},
                }
            ],
        }
        stamp = (RECORDED_AT - timedelta(minutes=3)).isoformat().replace("+00:00", "Z")
        features = [
            {
                "type": "Feature",
                "geometry": None,
                "properties": {
                    "GC_WARNCELLID": cell_id,
                    "EVENT": event,
                    "SEVERITY": severity,
                    "URGENCY": urgency,
                    "HEADLINE": headline,
                    "ONSET": (RECORDED_AT - timedelta(hours=2)).isoformat(),
                    "EXPIRES": (RECORDED_AT + timedelta(hours=6)).isoformat(),
                },
            }
            for event, severity, urgency, headline in warnings
        ]
        document = {"type": "FeatureCollection", "timeStamp": stamp, "features": features}
        out[city.id] = (
            json.dumps(cells, ensure_ascii=False).encode("utf-8"),
            json.dumps(document, ensure_ascii=False).encode("utf-8"),
        )
    return out


def _gbfs(
    centre: tuple[float, float] = (52.515, 13.40), name: str = "Beispiel-Radstation"
) -> tuple[bytes, bytes]:
    """Invented stations around a city centre in GBFS 2.3 layout."""

    stamp = int((RECORDED_AT - timedelta(minutes=1)).timestamp())
    stations, status = [], []
    for i in range(24):
        angle = i / 24 * 2 * math.pi
        radius = 0.02 + 0.05 * ((i * 7) % 10) / 10
        sid = f"ex{i:03d}"
        stations.append(
            {
                "station_id": sid,
                "name": f"{name} {i + 1}",
                "lat": round(centre[0] + radius * math.sin(angle), 5),
                "lon": round(centre[1] + 1.6 * radius * math.cos(angle), 5),
                "capacity": 10,
            }
        )
        status.append(
            {
                "station_id": sid,
                "num_bikes_available": (i * 5) % 9,
                "num_docks_available": 10 - (i * 5) % 9,
                "is_renting": i != 7,
            }
        )
    doc = lambda key, items: json.dumps(  # noqa: E731
        {"last_updated": stamp, "ttl": 60, "version": "2.3", "data": {key: items}}
    ).encode()
    return doc("stations", stations), doc("stations", status)


def synthetic_upstream(registry: CityRegistry):  # type: ignore[no-untyped-def]
    inventory = [
        "Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge "
        "Stationsname Bundesland Abgabe",
        "----------- --------- --------- ------------- --------- --------- "
        "----------------------------------------- ---------- ------",
    ]
    archives: dict[str, bytes] = {}
    rain: dict[str, bytes] = {}
    stations_json: dict[str, list[dict[str, object]]] = {}
    series: dict[str, bytes] = {}
    number = 90000
    for city_index, city in enumerate(registry.cities):
        area = city.area
        assert area is not None
        for station_index, (fy, fx, name, base) in enumerate(STATIONS.get(city.id, [])):
            number += 1
            sid = f"{number:05d}"
            lat = area.south + fy * (area.north - area.south)
            lon = area.west + fx * (area.east - area.west)
            inventory.append(
                f"{sid} 19900101 20261122 {30 + station_index * 7} {lat:.4f} {lon:.4f} "
                f"{name} {STATE[city.id]} Frei"
            )
            archives[sid] = _archive(sid, base, phase=station_index * 0.7)
            rain[sid] = _rain_archive(sid, wet=station_index % 3 == 0)
        stations_json[city.id] = []
        gauges = GAUGES.get(city.id, [])
        if gauges == "real_positions":
            gauges = [
                (
                    (lat - area.south) / (area.north - area.south),
                    (lon - area.west) / (area.east - area.west),
                    name,
                    water,
                    level,
                    change,
                )
                for name, lat, lon, water, level, change in BERLIN_GAUGES
            ]
        for gauge_index, (fy, fx, name, water, level, change) in enumerate(gauges):
            uuid = f"{city_index:08x}-0000-4000-8000-{gauge_index:012x}"
            stations_json[city.id].append(
                {
                    "uuid": uuid,
                    "number": f"{9000000 + city_index * 100 + gauge_index}",
                    "shortname": name[:40],
                    "longname": name,
                    "agency": "BEISPIEL",
                    "km": 10.0 + gauge_index * 3.5,
                    "latitude": round(area.south + fy * (area.north - area.south), 6),
                    "longitude": round(area.west + fx * (area.east - area.west), 6),
                    "water": {"shortname": water, "longname": water},
                    "timeseries": [
                        {
                            "shortname": "W",
                            "longname": "WASSERSTAND ROHDATEN",
                            "unit": "cm",
                            "gaugeZero": {"unit": "m. ü. NHN", "value": 30.0 + gauge_index},
                            "characteristicValues": _characteristic(
                                city.id, level, gauge_index, name
                            ),
                        }
                    ],
                }
            )
            tidal = city.id == "hamburg"
            series[uuid] = _measurements(level, change, tidal=tidal)

    inventory_bytes = ("\n".join(inventory) + "\n").encode("latin-1")
    vbb_feed, gtfs_zip = _vbb_examples()
    air_stations, air_quality = _air_quality(registry)
    warn = _warnings(registry)
    gbfs_info, gbfs_status = _gbfs()
    nyc_info, nyc_status = _gbfs((40.735, -73.99), "Example bike station")
    cell_ids = {f"9{i:02d}000000": city.id for i, city in enumerate(registry.cities)}

    def fetch(url: str, timeout: float) -> bytes:
        if url.startswith(f"{DWD_RR_NOW_BASE_URL}/") and url != DWD_RR_STATION_LIST_URL:
            return rain[url.rsplit("_nieder_", 1)[1][:5]]
        if url in (DWD_NOW_STATION_LIST_URL, DWD_RR_STATION_LIST_URL):
            return inventory_bytes
        if url.startswith("https://production.gtfsrt.vbb.de/"):
            return vbb_feed
        if url.startswith("https://unternehmen.vbb.de/"):
            return gtfs_zip
        if url.startswith("https://gbfs.citibikenyc.com/"):
            return nyc_info if url.endswith("station_information.json") else nyc_status
        if url.startswith(f"{USGS_IV_URL}?"):
            return _usgs()
        if url.startswith("https://api.weather.gov/"):
            return _nws(url)
        if url.startswith("https://gbfs.nextbike.net/"):
            return gbfs_info if url.endswith("station_information.json") else gbfs_status
        if url.startswith(f"{DWD_GEOSERVER_URL}?"):
            from urllib.parse import parse_qs, urlsplit

            cql = parse_qs(urlsplit(url).query)["CQL_FILTER"][0]
            if cql.startswith("GC_WARNCELLID="):
                return warn[cell_ids[cql.split("'")[1]]][1]
            lat, lon = map(float, cql.split("Point(", 1)[1].rstrip(")").split())
            for city in registry.cities:
                assert city.area is not None
                a = city.area
                if a.south <= lat <= a.north and a.west <= lon <= a.east:
                    return warn[city.id][0]
            return b'{"type": "FeatureCollection", "features": []}'
        if url == STATIONS_URL:
            return air_stations
        if url.startswith(f"{UBA_BASE_URL}/airquality/"):
            return air_quality
        if url.startswith(DWD_NOW_BASE_URL):
            return archives[url.rsplit("_TU_", 1)[1][:5]]
        if url.startswith(f"{PEGELONLINE_BASE_URL}/stations.json"):
            for city in registry.cities:
                assert city.area is not None
                if f"latitude={city.area.center.latitude:.5f}" in url:
                    return json.dumps(stations_json[city.id]).encode("utf-8")
            return b"[]"
        if url.startswith(WASSERPORTAL_URL) and "thema=gws" in url:
            return _groundwater_overview()
        if url.startswith("https://gdi.berlin.de/services/wfs/gwm?"):
            return _groundwater_wells()
        if url.startswith(WASSERPORTAL_URL):
            return _wasserportal(url)
        if url.startswith("https://api.data.gov.sg/v1/transport/taxi-availability"):
            return _taxis()
        if url.startswith(f"{DATAGOVSG_BASE_URL}/"):
            return _datagovsg(url.rsplit("/", 1)[1].split("?", 1)[0])
        uuid = url.split("/stations/", 1)[1].split("/", 1)[0]
        return series[uuid]

    return fetch


# Berlin state gauges with their published master data (number, name, water, UTM 33N easting,
# northing, gauge zero in m+NHN); levels and their course are invented (cm above gauge zero,
# change over the last hour).
WASSERPORTAL_GAUGES = [
    ("5819900", "Am Freibad", "Tegeler Fließ", 386939, 5831193, 32.31, 97, 9),
    ("5865900", "Allee der Kosmonauten", "M.-H.-Grenzgr.", 399364, 5820530, 45.61, 21, 0),
]


def _wasserportal(url: str) -> bytes:
    """Overview, master-data pages and single values in the portal's formats (Latin-1)."""

    if "messwerte.php" in url:
        rows = "".join(
            f"<tr><td>{n}</td><td>{name}</td><td>{water}</td><td>Land Berlin</td>"
            f"<td>23.11.2026 10:00</td><td>{zero + level / 100:.2f}</td><td>m+NHN</td>"
            "<td></td><td>normal</td></tr>"
            for n, name, water, _, _, zero, level, _ in WASSERPORTAL_GAUGES
        )
        header = "".join(
            f"<th>{c}</th>"
            for c in (
                "Messstellennummer",
                "Messstellenname",
                "Gewässer",
                "Betreiber",
                "Datum",
                "Wasserstand",
                "Einheit",
                "Ganglinien",
                "Klassifikation",
            )
        )
        page = f'<table id="pegeltab"><thead><tr>{header}</tr></thead><tbody>{rows}</tbody></table>'
        return page.encode("cp1252")
    number = url.split("station=", 1)[1].split("&", 1)[0]
    _, name, water, east, north, zero, level, change = next(
        g for g in WASSERPORTAL_GAUGES if g[0] == number
    )
    if "anzeige=i" in url:
        cells = (
            ("Gewässer", water),
            ("Pegelnullpunkt (m +NHN)", f"{zero:.2f}"),
            ("Rechtswert (UTM 33 N)", str(east)),
            ("Hochwert (UTM 33 N)", str(north)),
        )
        rows = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in cells)
        return f"<table><caption>Pegel Berlin</caption>{rows}</table>".encode("cp1252")
    cet = timezone(timedelta(hours=1))
    lines = [f'Datum;Einzelwert;"Stationsnummer: {number}";"Wasserstand in m+NHN"']
    for step in range(96, -1, -1):
        moment = (RECORDED_AT - timedelta(minutes=15 * step)).astimezone(cet)
        cm = level - change * min(step, 4) / 4 + 2 * math.sin(step / 16)
        value = f"{zero + cm / 100:.2f}".replace(".", ",")
        lines.append(f'"{moment:%d.%m.%Y %H:%M}";{value}')
    return ("\n".join(lines) + "\n").encode("cp1252")


# Invented groundwater wells on a loose grid over Berlin (UTM 33N), with invented readings.
GW_CLASSES = ("extrem niedrig", "sehr niedrig", "niedrig", "normal", "hoch", "sehr hoch")


def _groundwater_wells_list() -> list[tuple[int, float, float, float, str, int]]:
    wells = []
    for index in range(36):
        row, column = divmod(index, 6)
        easting = 375000 + column * 5200 + 900 * math.sin(index)
        northing = 5808000 + row * 5000 + 700 * math.cos(index * 1.7)
        ground = 34.0 + 6 * math.sin(index / 5)
        # Drier in the north-east, wetter towards the Spree valley; days since the reading.
        klass = GW_CLASSES[min(5, max(0, int(2.6 + 2.2 * math.sin(index * 0.9))))]
        wells.append((1000 + index, easting, northing, ground, klass, (index * 7) % 40))
    return wells


def _groundwater_wells() -> bytes:
    features = [
        {
            "type": "Feature",
            "geometry": None,
            "properties": {
                "invhyas": number,
                "xcoord": round(easting, 2),
                "ycoord": round(northing, 2),
                "zcoordb": round(ground, 2),
                "eigentuemer": "Beispiel",
            },
        }
        for number, easting, northing, ground, _, _ in _groundwater_wells_list()
    ]
    return json.dumps({"type": "FeatureCollection", "features": features}).encode("utf-8")


def _groundwater_overview() -> bytes:
    cet = timezone(timedelta(hours=1))
    rows = []
    for number, _, _, ground, klass, age in _groundwater_wells_list():
        day = (RECORDED_AT - timedelta(days=age)).astimezone(cet)
        depth = 1.5 + (number % 9) * 0.6
        rows.append(
            f"<tr><td>{number}</td><td>Beispielbezirk</td><td>GW-Stand</td>"
            "<td>Hauptgrundwasserleiter (GWL 1.3 + 2)</td><td>ungespannt</td>"
            f"<td>{day:%d.%m.%Y}</td><td>{ground - depth:.2f}</td><td>{depth:.2f}</td>"
            f"<td></td><td>{klass}</td></tr>"
        )
    header = "".join(
        f"<th>{c}</th>"
        for c in (
            "Messstellennummer",
            "Bezirk",
            "Ausprägung",
            "Grundwasserleiter",
            "Grundwasserspannung",
            "Datum",
            "Grundwasserstand (m ü. NHN)",
            "Flurabstand (m u. GOK)",
            "Ganglinie",
            "Klassifikation",
        )
    )
    body = "".join(rows)
    page = f'<table id="pegeltab"><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>'
    return page.encode("cp1252")


# Invented NEA stations (name, latitude, longitude, base temperature) for Singapore.
SG_STATIONS = [
    ("S24", "Example Upper Changi Road North", 1.3678, 103.9826, 29.6),
    ("S43", "Example Kim Chuan Road", 1.3399, 103.8878, 30.4),
    ("S50", "Example Clementi Road", 1.3337, 103.7768, 29.1),
    ("S60", "Example Sentosa", 1.2500, 103.8279, 28.8),
    ("S104", "Example Woodlands Avenue 9", 1.4439, 103.7854, 28.5),
    ("S107", "Example East Coast Parkway", 1.3135, 103.9625, 29.9),
    ("S115", "Example Tuas South Avenue 3", 1.2938, 103.6184, 29.3),
    ("S116", "Example West Coast Highway", 1.2810, 103.7540, 29.7),
]


# Invented USGS sites (number, name, latitude, longitude, level in ft, change per hour).
USGS_SITES = [
    ("01302020", "Example Bronx River at Botanical Garden", 40.8623, -73.8744, 1.1, 0.02),
    ("01311143", "Example Alley Creek near Oakland Gardens", 40.7564, -73.7464, 0.5, 0.35),
    ("01376520", "Example Richmond Creek at Richmond", 40.5737, -74.1413, 1.2, -0.2),
    ("01376800", "Example Lemon Creek at Pleasant Plains", 40.5254, -74.2094, 1.8, 0.0),
]


# Invented NWS stations (id, name, latitude, longitude, temperature in degC).
NWS_STATIONS = [
    ("KNYC", "Example Central Park", 40.7790, -73.9693, 3.9),
    ("KLGA", "Example LaGuardia Airport", 40.7794, -73.8803, 4.4),
    ("KJFK", "Example JFK Airport", 40.6392, -73.7639, 5.2),
    ("KEWR", "Example Newark Airport", 40.6825, -74.1694, 3.1),
    ("KTEB", "Example Teterboro Airport", 40.8501, -74.0608, 2.8),
]


def _nws(url: str) -> bytes:
    """Synthetic api.weather.gov answers: station list or hourly observations at :51."""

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
    last = RECORDED_AT.replace(minute=51) - timedelta(hours=1)
    features = [
        {
            "properties": {
                "timestamp": (last - timedelta(hours=hour)).isoformat(),
                "temperature": {
                    "unitCode": "wmoUnit:degC",
                    "value": round(base - 0.4 * hour, 1),
                    "qualityControl": "V",
                },
            }
        }
        for hour in range(7)
    ]
    return json.dumps({"type": "FeatureCollection", "features": features}).encode("utf-8")


def _usgs() -> bytes:
    """A synthetic USGS IV answer: 15-minute gage heights for the last seven hours."""

    series = []
    for code, name, lat, lon, level, change in USGS_SITES:
        values = []
        for step in range(28, -1, -1):
            moment = RECORDED_AT - timedelta(minutes=15 * step)
            hours = (28 - step) / 4
            values.append(
                {
                    "value": f"{level + change * hours:.2f}",
                    "qualifiers": ["P"],
                    "dateTime": moment.astimezone(timezone(timedelta(hours=-5))).isoformat(),
                }
            )
        series.append(
            {
                "sourceInfo": {
                    "siteName": name,
                    "siteCode": [{"value": code, "agencyCode": "USGS"}],
                    "geoLocation": {"geogLocation": {"latitude": lat, "longitude": lon}},
                },
                "variable": {"unit": {"unitCode": "ft"}, "noDataValue": -999999.0},
                "values": [{"value": values}],
            }
        )
    return json.dumps({"value": {"timeSeries": series}}).encode("utf-8")


def _taxis() -> bytes:
    """Invented taxi positions clustered around a few hubs, sparse elsewhere."""

    # (longitude, latitude, spread in degrees, taxis)
    hubs = [
        (103.851, 1.284, 0.012, 420),
        (103.989, 1.357, 0.010, 260),
        (103.832, 1.304, 0.010, 240),
        (103.742, 1.333, 0.012, 160),
        (103.786, 1.437, 0.010, 90),
        (103.90, 1.35, 0.06, 230),
    ]
    points = []
    for hx, hy, spread, count in hubs:
        for i in range(count):
            angle = i * 2.399963  # golden-angle spiral
            radius = spread * math.sqrt(i / count) * 2
            points.append(
                [round(hx + radius * math.cos(angle), 5), round(hy + radius * math.sin(angle), 5)]
            )
    stamp = RECORDED_AT.astimezone(SGT).isoformat()
    feature = {
        "type": "Feature",
        "geometry": {"type": "MultiPoint", "coordinates": points},
        "properties": {
            "timestamp": stamp,
            "taxi_count": len(points),
            "api_info": {"status": "healthy"},
        },
    }
    return json.dumps({"type": "FeatureCollection", "features": [feature]}).encode("utf-8")


def _psi() -> bytes:
    """Invented regional PSI values for the last six hours, a little higher in the west."""

    regions = {
        "west": (1.35735, 103.7, 58),
        "north": (1.41803, 103.82, 47),
        "east": (1.35735, 103.94, 44),
        "south": (1.29587, 103.82, 51),
        "central": (1.35735, 103.82, 49),
    }
    items = []
    for hour in range(6):
        moment = (RECORDED_AT - timedelta(hours=hour)).astimezone(SGT)
        psi = {name: base - hour for name, (_, _, base) in regions.items()}
        psi["national"] = max(psi.values())
        items.append(
            {
                "date": moment.date().isoformat(),
                "updatedTimestamp": moment.isoformat(),
                "timestamp": moment.isoformat(),
                "readings": {
                    "psi_twenty_four_hourly": psi,
                    "pm25_twenty_four_hourly": {k: round(v / 4) for k, v in psi.items()},
                    "pm10_twenty_four_hourly": {k: round(v / 2) for k, v in psi.items()},
                    "no2_one_hour_max": {k: 20 + i for i, k in enumerate(psi)},
                },
            }
        )
    metadata = [
        {"name": name, "labelLocation": {"latitude": lat, "longitude": lon}}
        for name, (lat, lon, _) in regions.items()
    ]
    return json.dumps(
        {"code": 0, "errorMsg": "", "data": {"regionMetadata": metadata, "items": items}}
    ).encode("utf-8")


def _datagovsg(kind: str) -> bytes:
    """A synthetic data.gov.sg page, newest first: a shower crossing the island from the west."""

    if kind == "psi":
        return _psi()
    rainfall = kind == "rainfall"
    step = timedelta(minutes=5 if rainfall else 1)
    readings = []
    for index in range(25):
        moment = RECORDED_AT - step * index
        values = []
        for number, (sid, _, _, lon, base) in enumerate(SG_STATIONS):
            if rainfall:
                # Heavier in the west and in the last half hour; one gauge reports a gap.
                if sid == "S60" and index == 2:
                    continue
                west = max(0.0, (103.9 - lon) / 0.3)
                value = round(west * (2.4 if index < 6 else 0.4), 1)
            else:
                value = round(base - 0.04 * index + 0.1 * math.sin(number + index / 5), 1)
            values.append({"stationId": sid, "value": value})
        readings.append({"timestamp": moment.astimezone(SGT).isoformat(), "data": values})
    stations = [
        {"id": sid, "deviceId": sid, "name": name, "location": {"latitude": lat, "longitude": lon}}
        for sid, name, lat, lon, _ in SG_STATIONS
    ]
    return json.dumps(
        {"code": 0, "errorMsg": "", "data": {"stations": stations, "readings": readings}}
    ).encode("utf-8")


def _characteristic(
    city_id: str, level: int, index: int, name: str = ""
) -> list[dict[str, object]]:
    """Invented long-term values; Hamburg's tidal gauges publish none here."""

    if city_id == "hamburg" or index % 4 == 3:
        return []
    if name == "BERLIN-MÜHLENDAMM OP":
        # Above its mean high water, next to a stop named in an invented alert.
        return [
            {"shortname": "MNW", "unit": "cm", "value": level - 70},
            {"shortname": "MW", "unit": "cm", "value": level - 40},
            {"shortname": "MHW", "unit": "cm", "value": level - 5},
        ]
    # Mainz' Rhine gauge sits above its mean high water to show that case.
    shift = 60 if city_id == "mainz" else 0
    return [
        {"shortname": "MNW", "unit": "cm", "value": level - 45 - shift},
        {"shortname": "MW", "unit": "cm", "value": level - 10 - shift},
        {"shortname": "MHW", "unit": "cm", "value": level + 30 - shift},
    ]


def _vbb_examples() -> tuple[bytes, bytes]:
    """Invented alerts and stops in the real GTFS-Realtime and GTFS formats."""

    from google.transit import gtfs_realtime_pb2

    stops = [
        ("ex:1001", "Beispielhaltestelle Mühlendamm", 52.5162, 13.4131),
        ("ex:1002", "Beispielhaltestelle Charlottenburg", 52.5262, 13.2952),
        ("ex:1003", "Beispielhaltestelle Köpenick", 52.4448, 13.5754),
    ]
    alerts = [
        ("ex-alert-1", "Beispiel: Ersatzverkehr wegen Bauarbeiten", ["ex:1001"]),
        ("ex-alert-2", "Beispiel: Aufzug außer Betrieb", ["ex:1002", "ex:9999"]),
        ("ex-alert-3", "Beispiel: Haltestelle verlegt", ["ex:1003"]),
    ]
    message = gtfs_realtime_pb2.FeedMessage()
    message.header.gtfs_realtime_version = "2.0"
    message.header.timestamp = int((RECORDED_AT - timedelta(minutes=1)).timestamp())
    for alert_id, text, stop_ids in alerts:
        entity = message.entity.add()
        entity.id = alert_id
        for stop_id in stop_ids:
            entity.alert.informed_entity.add().stop_id = stop_id
        translation = entity.alert.header_text.translation.add()
        translation.text = text
        translation.language = "de"
    # Invented departures with published delays (seconds) at example stations.
    stations = [
        ("ex:2001", "Beispielbahnhof Alexanderplatz", 52.5219, 13.4132, [60, 180, 420, 240, 90]),
        ("ex:2002", "Beispielbahnhof Zoo", 52.5069, 13.3326, [0, 30, 60, 120]),
        ("ex:2003", "Beispielbahnhof Ostkreuz", 52.5030, 13.4690, [300, 540, 360, 120]),
        ("ex:2004", "Beispielbahnhof Südkreuz", 52.4752, 13.3655, [0, 0, 60]),
        ("ex:2005", "Beispielbahnhof Gesundbrunnen", 52.5487, 13.3880, [120, 60, 180, 30]),
        ("ex:2006", "Beispielbahnhof Spandau", 52.5345, 13.1975, [720, 600, 480]),
    ]
    reference = int((RECORDED_AT - timedelta(minutes=1)).timestamp())
    for station_id, _, _, _, delays in stations:
        for index, delay in enumerate(delays):
            entity = message.entity.add()
            entity.id = f"{station_id}-trip-{index}"
            entity.trip_update.trip.trip_id = f"{station_id}-{index}"
            update = entity.trip_update.stop_time_update.add()
            update.stop_id = f"{station_id}:1"
            update.departure.time = reference + (3 + 5 * index) * 60
            update.departure.delay = delay
    canceled = message.entity.add()
    canceled.id = "ex-canceled"
    canceled.trip_update.trip.trip_id = "ex-canceled"
    canceled.trip_update.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.CANCELED
    rows = [f"{sid},{name},{lat},{lon},0,\n" for sid, name, lat, lon in stops]
    for sid, name, lat, lon, _ in stations:
        rows.append(f"{sid},{name},{lat},{lon},1,\n")
        rows.append(f"{sid}:1,{name} Gleis 1,{lat + 0.0002},{lon + 0.0002},0,{sid}\n")
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr(
            "stops.txt",
            "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n" + "".join(rows),
        )
    return message.SerializeToString(), buffer.getvalue()


def _rain_archive(sid: str, *, wet: bool) -> bytes:
    """Invented 10-minute precipitation sums since midnight; light rain at a few stations."""

    rows = ["STATIONS_ID;MESS_DATUM;  QN;RWS_DAU_10;RWS_10;RWS_IND_10;eor"]
    for step in range(9 * 6, 0, -1):
        moment = RECORDED_AT - timedelta(minutes=10 * step)
        amount = max(0.0, 0.3 * math.sin(step / 4)) if wet and step < 12 else 0.0
        rows.append(
            f"{sid};{moment:%Y%m%d%H%M};3;{10 if amount else 0};{amount:.2f};{int(amount > 0)};eor"
        )
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr(
            f"produkt_zehn_now_rr_{RECORDED_AT:%Y%m%d}_{RECORDED_AT:%Y%m%d}_{sid}.txt",
            "\n".join(rows) + "\n",
        )
    return buffer.getvalue()


def _archive(sid: str, base: float, *, phase: float) -> bytes:
    rows = ["STATIONS_ID;MESS_DATUM;  QN;PP_10;TT_10;TM5_10;RF_10;TD_10;eor"]
    for step in range(9 * 6, 0, -1):  # since midnight, every 10 minutes
        moment = RECORDED_AT - timedelta(minutes=10 * step)
        hours = (moment - RECORDED_AT.replace(hour=0)).total_seconds() / 3600
        value = base + 1.6 * math.sin((hours - 9 + phase) / 24 * 2 * math.pi) + 0.05 * (step % 3)
        rows.append(f"{sid};{moment:%Y%m%d%H%M};3;1012.0;{value:.1f};-999;86.0;1.5;eor")
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        target.writestr(
            f"produkt_zehn_now_tu_{RECORDED_AT:%Y%m%d}_{RECORDED_AT:%Y%m%d}_{sid}.txt",
            "\n".join(rows) + "\n",
        )
    return buffer.getvalue()


def _measurements(level: int, change: int, *, tidal: bool) -> bytes:
    rows = []
    for step in range(96, 0, -1):  # 24 h every 15 minutes
        moment = RECORDED_AT - timedelta(minutes=15 * step)
        progress = (96 - step) / 95
        value = level - change + change * progress
        if tidal:
            value += 160 * math.sin(step / 49.7 * 2 * math.pi)
        rows.append({"timestamp": moment.isoformat(), "value": round(value)})
    return json.dumps(rows).encode("utf-8")


def _write_archive(root: Path, twin) -> None:  # type: ignore[no-untyped-def]
    """Invented hourly values for the 29 days before the recording."""

    directory = root / twin.city.id
    directory.mkdir(parents=True, exist_ok=True)
    files: dict[str, list[str]] = {}
    for entity in twin.entities:
        if entity.latest is None:
            continue
        base = float(entity.latest.value)
        temperature = entity.latest.quantity_id == "air_temperature"
        air_index = entity.latest.quantity_id == "air_quality_index"
        delay = entity.latest.quantity_id == "median_departure_delay"
        rainfall = entity.latest.quantity_id == "precipitation"
        for hour in range(24 * 29, 24, -1):
            moment = RECORDED_AT - timedelta(hours=hour)
            day = hour / 24
            if rainfall:
                text = f"{max(0.0, 0.4 * math.sin(hour / 5)):.2f}"
            elif delay:
                rush = 1.5 if moment.hour in (7, 8, 16, 17) else 0
                text = f"{max(0.0, base / 2 + rush + 0.5 * math.sin(day)):.1f}"
            elif air_index:
                peak = 1 if moment.hour in (8, 17) else 0
                text = str(max(0, min(4, round(base + math.sin(day / 3) + peak))))
            elif temperature:
                value = (
                    base
                    + 3 * math.sin(day / 5)
                    + 2.5 * math.sin((moment.hour - 9) / 24 * 2 * math.pi)
                )
                text = f"{value:.1f}"
            else:
                value = base + 25 * math.sin(day / 7) - day * 0.8
                text = f"{round(value)}"
            files.setdefault(moment.strftime("%Y-%m"), []).append(
                f"{entity.id},{entity.latest.quantity_id},{moment:%Y-%m-%dT%H:%M:%SZ},{text},{entity.latest.unit}"
            )
    for month, lines in files.items():
        (directory / f"{month}.csv").write_text(
            "entity,quantity,observed_at,value,unit\n" + "\n".join(lines) + "\n", encoding="utf-8"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cities", type=Path, default=Path("cities"))
    parser.add_argument(
        "--archive", type=Path, help="also write 29 days of invented hourly history"
    )
    args = parser.parse_args()
    registry = CityRegistry.from_directory(args.cities)
    recorder = RecordingFetcher(synthetic_upstream(registry), args.output)
    for city in registry.cities:
        if city.area is None:
            continue
        bindings = area_bindings(args.cities / city.id, fetcher=recorder, clock=lambda: RECORDED_AT)
        twin = build_city_snapshot(
            city, bindings, clock=lambda: RECORDED_AT, data_mode=DataMode.SYNTHETIC
        )
        if args.archive:
            _write_archive(args.archive, twin)
    manifest = recorder.write_manifest(RECORDED_AT).model_copy(
        update={"synthetic": True, "note": "Invented example data for offline development."}
    )
    (args.output / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

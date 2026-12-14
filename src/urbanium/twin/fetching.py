"""One bounded HTTP entry point for the twin build, with record and replay.

Live mode dispatches each URL to the bounded fetcher of the adapter that owns
it. Recording stores every response next to a manifest. Replay serves only
recorded URLs; anything else fails like an unreachable upstream, so a replay
can never invent a response.
"""

import json
from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from urbanium.providers.datagovsg.readings import DATAGOVSG_BASE_URL, fetch_datagovsg_json
from urbanium.providers.dwd.air_temperature import DWD_NOW_BASE_URL, fetch_archive
from urbanium.providers.dwd.discovery import DWD_NOW_STATION_LIST_URL
from urbanium.providers.dwd.precipitation import (
    DWD_RR_NOW_BASE_URL,
    DWD_RR_STATION_LIST_URL,
    fetch_rr_archive,
)
from urbanium.providers.dwd.recent import DWD_TU_RECENT_BASE_URL, fetch_recent_archive
from urbanium.providers.dwd.station_location import DWD_STATION_LIST_URL, fetch_station_inventory
from urbanium.providers.dwd.warnings import DWD_GEOSERVER_URL, fetch_geoserver_json
from urbanium.providers.gbfs.stations import fetch_gbfs_json
from urbanium.providers.geojson.point_grid import fetch_point_feed
from urbanium.providers.nws.observations import NWS_BASE_URL, fetch_nws_json
from urbanium.providers.pegelonline.water_level import PEGELONLINE_BASE_URL, fetch_json_bytes
from urbanium.providers.uba.air_quality import UBA_BASE_URL, fetch_uba_json
from urbanium.providers.usgs.water_level import USGS_IV_URL, fetch_usgs_json
from urbanium.providers.vbb.alert_stops import fetch_gtfs_zip
from urbanium.providers.vbb.gtfs_rt import _fetch_bytes as fetch_vbb_feed
from urbanium.providers.wasserportal.water_level import PORTAL_URL as WASSERPORTAL_URL
from urbanium.providers.wasserportal.water_level import fetch_wasserportal
from urbanium.providers.wfs.areas import fetch_wfs_json

FetchBytes = Callable[[str, float], bytes]
VBB_RT_PREFIX = "https://production.gtfsrt.vbb.de/"
VBB_STATIC_PREFIX = (
    "https://unternehmen.vbb.de/fileadmin/user_upload/VBB/Dokumente/API-Datensaetze/"
)
MANIFEST = "manifest.json"
# Hosts of the GBFS feeds bound in cities/*/providers/gbfs_*.yaml.
GBFS_PREFIXES = ("https://gbfs.nextbike.net/", "https://gbfs.citibikenyc.com/")
# WFS services bound in cities/*/providers/wfs_areas_*.yaml.
WFS_AREA_PREFIXES = ("https://gdi.berlin.de/services/wfs/",)
# Point feeds bound in cities/*/providers/point_grid_*.yaml.
POINT_FEED_PREFIXES = ("https://api.data.gov.sg/v1/transport/",)


# (URL prefix, bounded fetcher of the adapter that owns it), most specific first.
# Every upstream a binding may request appears here exactly once; anything else is refused.
FETCH_ROUTES: tuple[tuple[str, FetchBytes], ...] = (
    (DWD_STATION_LIST_URL, fetch_station_inventory),
    (DWD_NOW_STATION_LIST_URL, fetch_station_inventory),
    (DWD_RR_STATION_LIST_URL, fetch_station_inventory),
    (f"{DWD_RR_NOW_BASE_URL}/", fetch_rr_archive),
    (f"{DWD_TU_RECENT_BASE_URL}/", fetch_recent_archive),
    (f"{DWD_NOW_BASE_URL}/", fetch_archive),
    (f"{PEGELONLINE_BASE_URL}/", fetch_json_bytes),
    (f"{DWD_GEOSERVER_URL}?", fetch_geoserver_json),
    (f"{UBA_BASE_URL}/", fetch_uba_json),
    *((prefix, fetch_gbfs_json) for prefix in GBFS_PREFIXES),
    (f"{DATAGOVSG_BASE_URL}/", fetch_datagovsg_json),
    (f"{NWS_BASE_URL}/", fetch_nws_json),
    (f"{USGS_IV_URL}?", fetch_usgs_json),
    (WASSERPORTAL_URL, fetch_wasserportal),
    *((prefix, fetch_point_feed) for prefix in POINT_FEED_PREFIXES),
    *((prefix, fetch_wfs_json) for prefix in WFS_AREA_PREFIXES),
    (VBB_RT_PREFIX, fetch_vbb_feed),
    (VBB_STATIC_PREFIX, fetch_gtfs_zip),
)


def live_fetch(url: str, timeout: float) -> bytes:
    """Route a URL to the size-limited fetcher of its adapter."""

    for prefix, fetch in FETCH_ROUTES:
        if url.startswith(prefix):
            return fetch(url, timeout)
    raise ValueError(f"no adapter owns {url}")


class RecordingManifest(BaseModel):
    """Index of a recording. `synthetic` marks hand-made example data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    recorded_at: datetime
    synthetic: bool = False
    note: str | None = None
    responses: dict[str, str]


class RecordingFetcher:
    """Pass requests through and keep every successful response."""

    def __init__(self, inner: FetchBytes, directory: Path) -> None:
        self._inner = inner
        self._directory = directory
        self._responses: dict[str, str] = {}
        directory.mkdir(parents=True, exist_ok=True)

    def __call__(self, url: str, timeout: float) -> bytes:
        payload = self._inner(url, timeout)
        name = sha256(url.encode("utf-8")).hexdigest()[:24] + ".bin"
        (self._directory / name).write_bytes(payload)
        self._responses[url] = name
        return payload

    def write_manifest(self, recorded_at: datetime) -> RecordingManifest:
        manifest = RecordingManifest(
            recorded_at=recorded_at, responses=dict(sorted(self._responses.items()))
        )
        (self._directory / MANIFEST).write_text(
            manifest.model_dump_json(indent=2), encoding="utf-8"
        )
        return manifest


class ReplayFetcher:
    """Serve responses from a recording; unknown URLs behave like an outage."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self.manifest = RecordingManifest.model_validate(
            json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
        )

    def __call__(self, url: str, timeout: float) -> bytes:
        name = self.manifest.responses.get(url)
        if name is None:
            raise OSError(f"no recorded response for {url}")
        path = (self._directory / name).resolve()
        if path.parent != self._directory.resolve():
            raise OSError("recorded response escapes the recording directory")
        return path.read_bytes()


class SharedFetcher:
    """Answer repeated requests for the same URL within one build from memory.

    Several bindings read the same upstream document in one build (the VBB
    realtime feed for alerts and for delays, the UBA station list for every
    city). Sharing it saves requests and gives every binding the same state of
    the source. Failures are not remembered, and documents above `max_bytes`
    (the 80 MB static GTFS archive) are passed through without keeping them.
    """

    def __init__(self, inner: FetchBytes, *, max_bytes: int = 20_000_000) -> None:
        self._inner = inner
        self._max_bytes = max_bytes
        self._kept: dict[str, bytes] = {}
        self.requests = 0
        self.shared = 0

    def __call__(self, url: str, timeout: float) -> bytes:
        kept = self._kept.get(url)
        if kept is not None:
            self.shared += 1
            return kept
        self.requests += 1
        payload = self._inner(url, timeout)
        if len(payload) <= self._max_bytes:
            self._kept[url] = payload
        return payload

"""Render the explorer in a real browser against a synthetic snapshot.

Skipped unless Playwright and a Chromium/Chrome binary are available
(`URBANIUM_E2E_CHROME` may point at the browser executable).
"""

import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]
CHROME = (
    os.environ.get("URBANIUM_E2E_CHROME")
    or shutil.which("google-chrome")
    or shutil.which("chromium")
)
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(CHROME is None, reason="no Chrome/Chromium for e2e test"),
]


@pytest.fixture(scope="module")
def site_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("site")
    recording = tmp_path_factory.mktemp("recording")
    archive = tmp_path_factory.mktemp("archive")
    shutil.copytree(ROOT / "demo" / "explorer", root, dirs_exist_ok=True)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "demo" / "sample_recording.py"),
            str(recording),
            "--archive",
            str(archive),
        ],
        check=True,
        cwd=ROOT,
        env=env,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "urbanium.twin",
            "build",
            "--replay",
            str(recording),
            "--out",
            str(root / "data"),
            "--history",
            str(archive),
        ],
        check=True,
        cwd=ROOT,
        env=env,
        capture_output=True,
    )
    return root


@pytest.fixture(scope="module")
def site(site_root: Path) -> Iterator[str]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site_root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


def test_map_insights_detail_graph_and_compare_render(site: str) -> None:
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        # Map tiles are external and irrelevant here.
        page.route("**/basemaps.cartocdn.com/**", lambda route: route.abort())
        page.goto(site + "?city=berlin")

        page.wait_for_selector(".mk")
        assert "Example data" in page.inner_text("#notice")
        # The plain test server has no byte ranges and no extract: CARTO fallback.
        page.wait_for_function("document.getElementById('map').dataset.basemap === 'carto'")
        # The map frames the discovered entities: they span most of its width.
        spread = page.evaluate(
            """() => {
              const xs = [...document.querySelectorAll('.mk .sym')]
                .map((e) => e.getBoundingClientRect().left);
              const map = document.getElementById('map').getBoundingClientRect();
              return (Math.max(...xs) - Math.min(...xs)) / map.width;
            }"""
        )
        assert spread > 0.6
        # Every entity is reachable on the map, even where nearby gauges share a label.
        assert page.locator(".mk-temp [data-entity]").count() == 6
        # 19 PEGELONLINE gauges and 2 of the Wasserportal's state network.
        assert page.locator(".mk-gauge [data-entity]").count() == 21
        assert page.locator(".mk-gauge").count() < 21  # lock pairs are grouped
        assert page.locator(".mk-transit [data-entity]").count() == 3
        assert page.locator(".mk-air [data-entity]").count() == 6
        assert page.locator(".mk-delay [data-entity]").count() == 6
        assert page.locator(".mk-warn [data-entity]").count() == 1
        assert page.locator(".mk-rain [data-entity]").count() == 6
        assert page.locator(".mk-bike [data-entity]").count() == 24
        assert "Precipitation in the last hour" in page.inner_text("#insights")
        assert "Rising gauges and rain nearby" in page.inner_text("#insights")
        assert "1 DWD warning area, 1 with an active warning" in page.inner_text("#layers")
        assert "The 6 stations with the largest median delay" in page.inner_text("#layers")
        assert "Air quality" in page.inner_text("#layers")
        assert "(3 alerts in the feed)" in page.inner_text("#layers")
        situation = page.inner_text(".situation")
        assert "right now" in situation.lower()
        assert "Glätte (weather warning, DWD)" in situation
        assert "late at the median" in situation
        insights = page.inner_text("#insights")
        assert "High water and service alerts" in insights
        assert "Beispielhaltestelle Mühlendamm" in insights
        assert "Temperature spread" in page.inner_text("#insights")
        assert "Air quality in the city" in insights
        assert "traffic stations on average" in insights
        page.locator(".mk-air .sym").first.click()
        detail = page.inner_text("#detail")
        assert "Air quality station" in detail
        assert "Nitrogen dioxide (NO₂)" in detail
        assert "Umweltbundesamt" in detail
        page.locator(".mk-delay .sym").first.click()
        detail = page.inner_text("#detail")
        assert "Station with current departures" in detail
        assert "Share at least 5 minutes late" in detail
        page.locator(".mk-warn .sym").first.click()
        detail = page.inner_text("#detail")
        assert "DWD warning area" in detail
        assert "Glätte" in detail
        assert "not a measuring site" in detail

        page.locator(".leaflet-marker-icon").first.focus()
        page.keyboard.press("Enter")
        assert page.locator("#detail h2").inner_text()
        assert "Provenance" in page.inner_text("#detail")
        assert not re.search(r"\bnull\b", page.inner_text("#detail"))
        assert page.evaluate("document.activeElement.classList.contains('mk-host')")
        assert page.locator(".mk.selected").count() == 1
        page.get_by_role("button", name="30 days").click()
        assert "Daily range" in page.inner_text("#detail")
        overlapping = page.evaluate(
            """() => {
              const r = [...document.querySelectorAll('.mk:not(.muted)')]
                .map((e) => e.getBoundingClientRect());
              let n = 0;
              for (let i = 0; i < r.length; i++) for (let j = i + 1; j < r.length; j++) {
                const a = r[i], b = r[j];
                const x = a.left < b.right && a.right > b.left;
                if (x && a.top < b.bottom && a.bottom > b.top) n++;
              }
              return n;
            }"""
        )
        assert overlapping == 0

        page.click("button[data-view=graph]")
        assert page.locator("#graph .node").count() >= 10

        page.click("button[data-view=compare]")
        page.wait_for_selector(".matrix")
        assert "Köln" in page.inner_text(".matrix")
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save comparison as JSON").click()
        exported = json.loads(Path(download_info.value.path()).read_text(encoding="utf-8"))
        assert exported["schema_id"] == "urbanium.city-comparison/1"
        assert exported["data_mode"] == "synthetic"
        berlin = next(city for city in exported["cities"] if city["id"] == "berlin")
        weather = next(cap for cap in berlin["capabilities"] if cap["id"] == "weather")
        assert weather["sources"][0]["provider"] == "Deutscher Wetterdienst"
        assert weather["snapshot"]["entity_count"] == 6

        page.select_option("#city-select", "mainz")
        page.click("button[data-view=map]")
        # Mainz reaches three stations only with its surroundings, and says so.
        page.wait_for_selector(".mk.ring")
        insights = page.inner_text("#insights")
        assert "city and its surroundings" in insights
        assert "2 of them in the surroundings" in insights

        assert not errors
        browser.close()


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    """Static server with single byte-range support, like GitHub Pages."""

    def end_headers(self) -> None:
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        header = self.headers.get("Range")
        path = Path(self.translate_path(self.path))
        if not header or not path.is_file():
            super().do_GET()
            return
        data = path.read_bytes()
        start_text, _, end_text = header.removeprefix("bytes=").partition("-")
        start = int(start_text)
        end = min(int(end_text) if end_text else len(data) - 1, len(data) - 1)
        self.send_response(206)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        self.wfile.write(data[start : end + 1])


def test_groundwater_wells_are_drawn_on_canvas_with_the_portal_class(site: str) -> None:
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/basemaps.cartocdn.com/**", lambda route: route.abort())
        page.goto(site + "?city=berlin")
        page.wait_for_selector(".mk")

        layers = page.locator(".layer").all_inner_texts()
        assert any(t.startswith("Groundwater") and "36 with values" in t for t in layers)
        # Each source counts its own sites, also where two share a capability.
        assert any(
            "PEGELONLINE" in t and "19 measuring sites found, 19 with values" in t for t in layers
        )
        assert "Groundwater extremely low" in page.inner_text("#legend")
        finding = page.locator("#insights article", has_text="Groundwater").first.inner_text()
        assert "wells read between" in finding and "very low or extremely low" in finding
        # Wells are canvas circles, not labelled DOM markers.
        assert page.locator(".leaflet-overlay-pane canvas").count() >= 1
        assert not page.locator("[data-entity^='berlin:groundwater_well']").count()
        x, y = page.evaluate(
            """() => {
              const w = state.twin.entities.find((e) => e.entity_type === 'groundwater_well'
                && e.attributes.portal_class === 'extrem niedrig');
              const pt = state.map.latLngToContainerPoint([w.latitude, w.longitude]);
              const box = document.getElementById('map').getBoundingClientRect();
              return [box.left + pt.x, box.top + pt.y];
            }"""
        )
        page.mouse.move(x, y)
        tip = page.locator(".leaflet-tooltip").first
        tip.wait_for()
        assert "m above sea level" in tip.inner_text()
        assert "extremely low" in tip.inner_text()
        assert errors == []
        browser.close()


def test_self_hosted_basemap_is_used_when_ranges_are_served(site_root: Path) -> None:
    basemap = site_root / "basemap"
    basemap.mkdir(exist_ok=True)
    shutil.copy(ROOT / "tests" / "fixtures" / "basemap" / "berlin.pmtiles", basemap)
    handler = functools.partial(RangeHandler, directory=str(site_root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_address[1]}/?city=berlin")
            page.wait_for_function("document.getElementById('map').dataset.basemap === 'pmtiles'")
            page.wait_for_selector(".leaflet-tile-pane canvas")
            assert "Protomaps" in page.inner_text("#map-credit")
            assert not errors
            browser.close()
    finally:
        server.shutdown()

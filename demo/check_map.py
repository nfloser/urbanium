"""Check in a real browser that every city of a Twin Explorer shows an actual basemap.

    python demo/check_map.py https://nfloser.github.io/urbanium/
    python demo/check_map.py _site            # a local build, served with byte ranges

For each city in `data/index.json` the explorer is opened and the check waits
until the basemap has drawn: self-hosted vector tiles must paint canvases with
more than one colour, CARTO raster tiles must have loaded images. Markers
alone do not count. Exits non-zero when a city shows no map.
"""

import argparse
import functools
import http.server
import json
import os
import shutil
import sys
import threading
from pathlib import Path
from urllib.request import urlopen

RENDERED = """() => {
  const map = document.getElementById('map');
  const kind = map && map.dataset.basemap;
  const pane = document.querySelector('.leaflet-tile-pane');
  if (!kind || !pane) return null;
  if (kind === 'carto') {
    const tiles = [...pane.querySelectorAll('img.leaflet-tile')];
    const loaded = tiles.filter((t) => t.complete && t.naturalWidth > 0).length;
    return loaded >= 4 ? {kind, tiles: loaded} : null;
  }
  let painted = 0;
  for (const canvas of pane.querySelectorAll('canvas')) {
    try {
      const ctx = canvas.getContext('2d');
      const w = canvas.width, h = canvas.height;
      if (!w || !h) continue;
      const data = ctx.getImageData(0, 0, w, h).data;
      const colours = new Set();
      for (let i = 0; i < data.length; i += 4 * 97) {
        colours.add(data[i] + ',' + data[i + 1] + ',' + data[i + 2]);
        if (colours.size > 3) { painted++; break; }
      }
    } catch (e) { /* tainted or detached canvas: not evidence */ }
  }
  return painted >= 2 ? {kind, tiles: painted} : null;
}"""


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    """Static server with single byte ranges, like GitHub Pages."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib API
        return

    def end_headers(self) -> None:
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802 - stdlib API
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


def serve(directory: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(RangeHandler, directory=str(directory.resolve()))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/"


def chrome() -> str:
    found = (
        os.environ.get("URBANIUM_E2E_CHROME")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
    )
    if found is None:
        raise SystemExit("no Chrome/Chromium found")
    return found


def check(base: str, *, timeout_ms: int = 20_000, shots: Path | None = None) -> int:
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    with urlopen(base + "data/index.json", timeout=30) as response:  # noqa: S310 - given URL
        cities = [city["id"] for city in json.load(response)["cities"]]
    failures = 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome())
        for city in cities:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(f"{base}?city={city}")
            try:
                page.wait_for_selector(".mk", timeout=timeout_ms)
                result = page.wait_for_function(RENDERED, timeout=timeout_ms).json_value()
                print(f"{city}: basemap {result['kind']} drawn ({result['tiles']} tiles)")
            except PlaywrightTimeout:
                kind = page.evaluate("document.getElementById('map').dataset.basemap || 'none'")
                print(f"{city}: NO BASEMAP drawn (basemap={kind})", file=sys.stderr)
                failures += 1
            if shots is not None:
                shots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shots / f"{city}.png"))
            page.close()
        browser.close()
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="explorer URL or a local site directory")
    parser.add_argument("--screenshots", type=Path, help="keep one screenshot per city here")
    args = parser.parse_args()
    server = None
    base = args.target
    if not base.startswith(("http://", "https://")):
        server, base = serve(Path(base))
    base = base if base.endswith("/") else base + "/"
    try:
        failures = check(base, shots=args.screenshots)
    finally:
        if server is not None:
            server.shutdown()
    if failures:
        raise SystemExit(f"{failures} city/cities without a basemap")


if __name__ == "__main__":
    main()

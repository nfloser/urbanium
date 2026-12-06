"""Take a screenshot of a built Twin Explorer site, e.g. for the README.

    python demo/screenshot.py _site _site/preview.png --city berlin

Serves the directory on a free local port, waits for the map markers and the
findings, and writes a PNG. Needs Playwright and a Chrome/Chromium binary
(`URBANIUM_E2E_CHROME`, `google-chrome` or `chromium` on PATH).
"""

import argparse
import functools
import http.server
import os
import shutil
import threading
from pathlib import Path


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib API
        return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--city", default="berlin")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    chrome = (
        os.environ.get("URBANIUM_E2E_CHROME")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
    )
    if chrome is None:
        raise SystemExit("no Chrome/Chromium found")
    handler = functools.partial(_Quiet, directory=str(args.site.resolve()))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=chrome)
            page = browser.new_page(viewport={"width": args.width, "height": args.height})
            page.goto(f"http://127.0.0.1:{server.server_port}/?city={args.city}")
            page.wait_for_selector(".mk", timeout=30_000)
            page.wait_for_selector("#insights .insight", timeout=30_000)
            # let basemap tiles and the label declutter settle
            page.wait_for_timeout(2500)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.output))
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()

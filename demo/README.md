# Twin Explorer

A static client for Urbanium twin snapshots (`urbanium.twin-snapshot/1`). It runs on GitHub Pages without a backend: a scheduled workflow builds fresh snapshots from live sources twice an hour and publishes them next to the explorer.

## What it shows

- **Map**: every discovered weather station, gauge, air-quality station and DWD warn cell in the city's search area, and in Berlin the stations with the largest departure delays, with its latest value printed on the map like a synoptic chart. Hover for time, freshness and source; select for details. Stale values are dashed, stations without values stay visible but empty.
- **Findings**: agent results in plain language (temperature difference across stations at one shared time, six-hour gauge trends), each with "How was this calculated?" showing rule, inputs and run time. Unanswerable questions say why.
- **Detail**: value, recent series, derived context, relationships, attributes and provenance (source, licence, record checksum, retrieval time).
- **Wissensgraph**: stations, gauges, water bodies and the search area with every relationship; blue edges come from the source, ochre dashed edges are derived. The Turtle export of the same graph is one click away.
- **Städte**: declared capabilities with their sources and configuration notes, snapshot coverage and answerable analyses per city, an export of the comparison as JSON (`urbanium.city-comparison/1`), plus the configuration that added Köln and Hamburg without code.

## Review a pull request

The **Browser demo** workflow builds the site from live sources for every pull request and attaches it as the `twin-explorer-preview` artifact (kept 7 days). Download it, run `python -m http.server` inside it and open the printed address.

## Run locally

~~~bash
pip install -e ".[dev]"
urbanium-twin serve                       # live sources, rebuilt every 30 minutes
~~~

Offline, use invented example data (clearly labelled in the UI as not real):

~~~bash
python demo/sample_recording.py /tmp/urbanium-sample
urbanium-twin serve --replay /tmp/urbanium-sample
~~~

`serve` keeps its site in `.urbanium-site/` (explorer copy, snapshots, the hourly archive of live values and the GTFS cache). Each refresh builds into a separate directory and swaps it in, so the browser never sees half a build; a failed refresh keeps the last good one. To build only the data, `urbanium-twin build --out demo/explorer/data` and any static server work as before.

`demo/explorer/data/` is build output and is not committed.

## Design notes

- The map reads like an authority's measurement chart rather than a dashboard: cool survey-paper background, ink-navy type, water blue for gauges and a fixed diverging temperature scale (−10 to 30 °C) so cities stay comparable.
- Ochre is reserved for derived knowledge: agent results, derived relationships and the context they add. Anything ochre was computed, not measured.
- Typeface: Barlow and Barlow Semi Condensed (SIL OFL), self-hosted together with Leaflet (BSD-2-Clause) and protomaps-leaflet (BSD-3-Clause).
- Basemap: the Pages workflow extracts each city's area from the newest Protomaps OpenStreetMap build (`demo/basemaps.py`, cached per month) and publishes it as `basemap/<city>.pmtiles`, rendered in the browser from byte ranges with no tile server. Data © OpenStreetMap contributors (ODbL). When a file is missing or the server cannot serve byte ranges (e.g. `python -m http.server`), the explorer falls back to CARTO raster tiles; the credit line follows the basemap in use.
- Upstream text is only ever inserted as text, never as HTML.

## Checks

`tests/test_twin_explorer_contract.py` keeps the explorer's schema versions in step with Python and verifies local assets. `tests/e2e/test_explorer_browser.py` renders the explorer against synthetic data in Chrome; it runs when Playwright and Chrome/Chromium are available (as on GitHub's Ubuntu runners).

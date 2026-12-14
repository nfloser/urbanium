# Changelog

All notable changes are listed here. Versions follow [Semantic Versioning](https://semver.org/); before 1.0 the snapshot and API contracts may still change in minor versions, and every such change is named here.

## [Unreleased]

### Added

- **Groundwater overview agent** (`groundwater_overview@1`): share of wells at "very low" or below, counts per class and per district, and the extremely low wells, over the 14 days up to the newest reading. The class is the source's own, mapped one to one to a neutral `level_class` by the adapter; the explorer shows it as a finding.
- **Groundwater in Berlin**: the latest daily reading of every state groundwater well (level in m above NHN, depth below ground where published, and the Wasserportal's own class such as "extrem niedrig"), positioned through the GDI Berlin WFS of groundwater wells. Readings are often weeks old and are marked stale accordingly. New capability `groundwater_level`, entity type `groundwater_well`; the explorer draws the wells on a canvas, coloured by class.
- **Berlin's state gauge network (Wasserportal Berlin)**: water levels every 15 minutes on the small rivers and canals PEGELONLINE does not cover (Tegeler Fließ, Wuhle, Panke, Erpe and others), with positions converted from UTM 33N and heights converted from m+NHN to cm above gauge zero; federal gauges stay with PEGELONLINE. Licence dl-de/by-2-0. New problem kind `entities_skipped`.
- **Backfill**: `urbanium-twin backfill --days N` reads past days into the observation archive from USGS (120 days), PEGELONLINE (30 days), NWS (7 days) and DWD air temperature (`recent` archives, about 500 days); the Pages workflow fills the last three days once a day and takes `backfill_days` on manual runs. The archive keeps per hour the value nearest to the full hour within ten minutes, so hourly airport reports at :51 are archived too.
- **NWS temperatures for New York City**: a National Weather Service adapter reads the stations nearest to the area centre (Central Park, LaGuardia, JFK and more) with their recent observations; rejected values are dropped and counted.
- **New York City**: USGS gage heights of every active stream and tidal-creek site in the area (feet converted to centimetres, faults dropped) and Citi Bike stations through the existing GBFS adapter. Everything else is declared with its status and reason.
- **City select**: the explorer chooses cities from one select grouped by country, so the header stays usable with many cities; the index now carries each city's `country_code`.
- **Regional air quality in Singapore**: NEA's 24-hour PSI for five regions with the pollutant values behind it, hourly, from a generic data.gov.sg regions adapter. New capability `regional_air_quality`, kept apart from the station-based `air_quality`.
- **Taxi availability in Singapore**: a generic adapter counts the points of any GeoJSON point feed per grid cell; Singapore shows its available taxis (LTA, every minute) as 2 km cells, keeping counts only. New capability `taxi_availability`, entity type `taxi_cell`.
- **Singapore**, the first city outside Germany: a generic adapter for data.gov.sg real-time station readings brings NEA air temperature (every minute) and rainfall (5-minute totals added into 10-minute sums, gaps kept). The weather agents run unchanged; everything Singapore does not publish openly is declared as `candidate` or `unknown` with the reason.
- **Flood areas and a heavy-rain rule**: sourced reference areas (polygons) as a new snapshot concept (`areas`, `area_layers`), read by a generic WFS adapter; Berlin binds its five designated flood areas (§ 76 WHG, Umweltatlas, dl-de/zero-2.0). Entities get `in_reference_area`/`near_reference_area` relations, and `flood_area_exposure@1` marks areas for attention on a DWD rain warning or ≥ 15 mm measured nearby in the last hour. New capability `flood_areas`, entity type `flood_area`.
- **Map overlays**: published WMS layers per city (`map_overlays.yaml`, snapshot field `overlays`); Berlin offers the heavy-rain hazard map (water depth, rare event) and the river-flood hazard map (HQ100), off by default.
- **Bike sharing (GBFS)**: a generic GBFS 2.x adapter; Berlin shows nextbike stations with free bikes (CC0). New capability `bike_sharing`, entity type `bike_station`.
- **Source age**: layers record `newest_observation_at`; the explorer says when a stale source's newest value is hours or days old and lists stale sources under "Gerade jetzt".
- **Last known values from the archive**: with `--history`, entities without a value in this run take their last archived value (≤ 48 h), marked `carried_over_source: archive`. New optional snapshot field `carried_over_source`.
- **Dresden, Frankfurt am Main and München**, through configuration only. München declares no river level: no federal waterway runs through it.

### Changed

- The explorer counts the sites with values per source, so two sources of one capability no longer show each other's counts.
- **Agents read every source of a capability**: a city with two water-level sources now hands both to the trend, class and rain rules in one input (`combined_input`); a failed source degrades the input and is named in its problems. Before, only the first source reached the agents.
- **Structured source problems**: provider errors list machine-readable problems (`kind`, counts, subject) next to their message, snapshot layers carry them, and the explorer explains them by kind instead of parsing English sentences.
- **Source registry**: the composition root binds sources from one `SOURCE_KINDS` table and live fetches route through one `FETCH_ROUTES` table; a test checks that every provider file belongs to exactly one kind. Adding a source is documented in `docs/development/adding-a-source.md`.
- **English throughout**: the Twin Explorer and the API dashboard now speak English (UI text, number and time formats); source data such as DWD event names stays as published.
- Each upstream document is requested once per build and shared between bindings; UBA's own cache is gone.
- DWD warn cells are reused from the build cache for up to seven days (63 fewer requests per build for seven cities); warnings stay fresh.

## [0.2.0] – 2026-12-06

Weather in full: warnings, precipitation and the first cross-domain rule, plus a one-command local demo and the twin in the API.

### Added

- **`rain_and_rising_water@1`**, the first agent with an explicit cross-domain decision rule: rising gauges set against the rain measured at the nearest gauge over the same six hours.
- **DWD precipitation** for every city: 10-minute sums of the rain gauges in the area, gaps never read as dry, and `precipitation_summary@1` for the last hour per gauge. New capability `precipitation`, entity type `rain_gauge`.
- **DWD weather warnings** for every city: county-level warn cells found by sample points of the area, warnings with their published severity (DWD levels 1–4), pre-announcements kept apart. New capability `weather_warnings`, entity type `warn_cell`.
- **`urbanium-twin serve`**: builds the twin from live sources, serves the Twin Explorer and rebuilds every 30 minutes; `--replay` for offline demos. The Windows start script now opens the explorer (`-Api` for the API).
- **"Gerade jetzt"** in the explorer: warnings, temperature, precipitation, air quality, gauges and transit delays of a city in a few lines, each linked to its source entity.
- **Preview image**: every Pages build publishes a screenshot of the live Berlin twin, embedded in the README.
- **Twin routes in the API**: `/api/v1/twin`, `/api/v1/cities/{id}/twin` (with `?capability=` filter) and `…/twin.ttl`, read from `URBANIUM_SNAPSHOTS`.

### Changed

- The build log names each layer's problem, not only its state.
- UBA requests get three retries over 43 seconds; its station list may take 45 seconds.
- DWD station inventories may be up to 4 MB (the precipitation list is 1.4 MB).

## [0.1.0] – 2026-12-06

First release. Urbanium builds a live, sourced digital twin for four German cities from official open data and serves it as a REST API, versioned snapshots and a map-based explorer.

### What you can use

- **Twin Explorer** on [GitHub Pages](https://nfloser.github.io/urbanium/), rebuilt from live sources twice an hour: map, findings, knowledge graph and city comparison for Berlin, Hamburg, Köln and Mainz.
- **Sources**, each behind its own adapter with provenance and explicit availability:
  - DWD 10-minute air temperature, stations discovered by city area
  - PEGELONLINE water levels with long-term characteristic values
  - UBA air-quality index and the pollutants behind it (new in this release)
  - VBB GTFS-Realtime: stops named in alerts and departure delays per station (delays new in this release)
- **Agents**: temperature spread at one shared time, six-hour water-level trends, gauges against MNW/MW/MHW, stops in alerts near high water, air quality across a city at one shared hour (new).
- **API** `/api/v1` with OpenAPI: city, capability and source discovery and canonical observation reads.
- **Snapshots** `urbanium.twin-snapshot/1` as JSON and RDF/Turtle (GeoSPARQL, SOSA), with last-known values for up to 48 hours and 30-day daily summaries from an hourly archive.
- New cities through configuration only: a `city.yaml` with a search area plus provider bindings.

### Contract changes in this release

- Snapshot entities gain the additive field `companions`: the latest values of further quantities a source reports for the same entity. The schema id is unchanged.
- New capabilities `air_quality` and `transit_delays`; new entity types `air_quality_station` and `transit_station`.

### Status, honestly

| Part | State |
|---|---|
| Adapters, agents, snapshot, explorer | implemented and tested (unit, contract, integration, browser e2e), checked weekly against the live sources |
| Live demo | runs unattended on GitHub Actions and Pages |
| Local use | `pip install .` and `python -m urbanium.api`, or `urbanium-twin build` |
| Production operation | not yet: no persistent last-known-good store, no scheduler beyond the Pages workflow, no service-level guarantees |

### Known limits

- UBA publishes no licence identifier for its air-data API; the source is recorded with redistribution `unknown` and UBA's attribution text.
- About 2 % of the stop ids with published delays in the VBB feed are missing from the static GTFS; they are counted and left off the map, so the delay layer reports itself as degraded.
- Values are preliminary where the sources say so (UBA current-year data, PEGELONLINE raw values).

[0.2.0]: https://github.com/nfloser/urbanium/releases/tag/v0.2.0
[0.1.0]: https://github.com/nfloser/urbanium/releases/tag/v0.1.0

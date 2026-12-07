# Product

<!-- impeccable:product-schema 1 -->

> Written from the repository and the maintainer's stated goals during development; facts marked *(inferred)* still need the maintainer's confirmation.

## Platform

web

## Users

- People who evaluate or build on Urbanium: city data teams, researchers and developers who want to see what open live data a city really offers, and how it connects, before they integrate it. *(inferred)*
- The maintainer, demonstrating the platform: the Twin Explorer is the public demo of the project.

## Product Purpose

Urbanium reads live city data from official sources (weather, rain, water levels, air quality, transit, bike and taxi availability, flood areas), puts it into one common format with the source of every value attached, and derives cross-domain findings with explicit, deterministic rules. The Twin Explorer is the static client that shows one city's twin: a map of everything discovered, the findings in plain language, a knowledge graph and a comparison of cities. Long term, the archived history is meant to support cloning and simulating cities from historical data.

## Positioning

Evidence first: every value says where it came from and when; missing capabilities stay visibly missing and are never filled in; derived knowledge is always marked as derived and explains its rule. The same core runs Berlin, six more German cities, Singapore and New York City through configuration.

## Operating Context

Opened in a desktop browser from the GitHub Pages demo or a local `urbanium-twin serve`. Data is rebuilt from live sources twice an hour; snapshots can be live, a recording or synthetic example data, and the explorer says which.

## Capabilities and Constraints

- Static site: plain HTML, CSS and JavaScript with Leaflet; no build step, no framework.
- Basemap: self-hosted Protomaps vector tiles, CARTO raster fallback.
- Must stay readable with many layers at once (hundreds of markers per city).
- Text is English; source data (station names, DWD event names) stays as published.

## Brand Commitments

Name "Urbanium". Restrained, technical, trustworthy; ochre marks derived knowledge, blue marks sourced water data.

## Evidence on Hand

Live snapshots from the Pages build, the CI preview image (`preview.png`), synthetic example data from `demo/sample_recording.py`. There are no user testimonials or usage numbers; none may be invented.

## Product Principles

1. Show the source and the time of every value.
2. Missing stays missing: say why, never fill a gap.
3. Derived is marked as derived and explains its rule and its limits.
4. One core, any city: nothing city-specific in shared code or UI.
5. Plain language over jargon in the explorer.

## Accessibility & Inclusion

WCAG 2.2 AA as the target: keyboard access to every marker and control, text contrast ≥ 4.5:1, information never carried by colour alone.

# Design: Twin Explorer

The incumbent visual system of `demo/explorer/`, recorded so that changes extend it rather than drift from it.

## Mode

Operate: a working map tool. Familiar map controls and standard web components; the product's character shows in type, palette, density and one signature move.

## Signature move

Values are printed on the map like a synoptic weather chart: each marker carries its own number (temperature, centimetres, bikes, PSI) in condensed type next to a shape that encodes the kind of source. Stale values are dashed, last-known values hatched, sites without values stay visible but empty.

## Layout

Three columns on desktop: layers and findings rail (19rem), map stage, detail panel (22rem). The header holds the wordmark, the city select (grouped by country), the view switch (Map, Knowledge graph, Cities) and the time stamp. A full-width notice states when data is a recording or synthetic.

## Type

- Barlow (400, 500, 600) for text; Barlow Semi Condensed (500, 600) for headings, labels on the map and the view switch. Self-hosted in `vendor/fonts/`.
- Tabular numerals everywhere.
- Scale: body 15px; rail and detail text 0.85–0.92rem; findings h3 1.08rem; rail h2 1.3rem; detail h2 1.7rem; compare h2 1.6rem.

## Colour

| Token | Value | Use |
|---|---|---|
| `--paper` | #e8edee | page ground |
| `--sheet` | #f6f8f8 | rail and panels |
| `--ink` | #15263a | text, header |
| `--graphite` | #4d5966 | secondary text |
| `--rule` | #c5cfd4 | dividers |
| `--water` | #1f6fb2 | links, gauges, focus |
| `--derived` | #b7791f | derived lines and marks (relations, finding rules) |
| `--derived-ink` | #87570f | derived text |
| `--derived-wash` | #f3e7d2 | derived notes, text selection |
| `--warn` | #8a5a00 | source problems |

Data scales: temperature ramp blue → sand → red; UBA air classes green → wine; NEA PSI bands; delay ramp green → red; DWD warning levels yellow → purple; taxi density as ochre fill opacity. Every scale also shows its value as text.

## Components

Layer list with checkbox, swatch and meta lines; finding cards with a "How was this calculated?" disclosure; detail panel with value, freshness badge, history chart, relations and provenance; flood-area polygons in translucent blue; taxi cells as an ochre grid; WMS overlays off by default.

## Rules

- Derived knowledge is ochre and says so; sourced data is never ochre.
- Information is never carried by colour alone: values are printed, states are dashed or hatched, legends name the ends of each scale.
- The example-data notice keeps its caution-tape stripes: they mark data that is not real.

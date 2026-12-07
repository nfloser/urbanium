# USGS gage height

`urbanium.providers.usgs.water_level` reads the USGS Instantaneous Values service for every active site in a city's search envelope that publishes gage height (parameter `00065`). One request covers the whole area and the last `hours` hours:

```yaml
schema_version: "1"
city_id: new_york
source_id: usgs_water_services
hours: 7
freshness_minutes: 60
max_sites: 60
```

## Behaviour

- Sites come from the answer itself. Only those inside the envelope are kept, sorted by site number, up to `max_sites`. Each is a `river_gauge` with `published_unit: ft` and `datum: gage datum`.
- USGS publishes feet above each gage's own datum. Urbanium converts to centimetres (exactly 30.48 cm per foot, rounded to 0.1 cm), so `water_level` has one unit everywhere. The six-hour trend and the other gauge agents run unchanged.
- The no-data sentinel and values qualified `Eqp` (equipment malfunction) are dropped and counted; nothing is filled in. A degraded read names how many values were dropped.
- Levels of different gages are not comparable: each is relative to its own datum, and many New York sites are tidal.
- USGS publishes no long-term reference values comparable to MNW/MW/MHW here, so the class agent reports these gauges as having no reference.

## Licence

U.S. Government work, public domain. Recent data is provisional and subject to revision; USGS asks to be credited as the source.

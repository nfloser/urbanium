# Berlin groundwater (Wasserportal and GDI Berlin)

`urbanium.providers.wasserportal.groundwater` shows the latest reading of every state groundwater well in Berlin. Berlin runs about a thousand wells with data loggers that record the level daily; about a tenth of them report by telemetry, the others are read out every few weeks.

```yaml
schema_version: "1"
city_id: berlin
source_id: berlin_groundwater
freshness_days: 14
max_age_days: 90
max_wells: 1500
```

## Reads

Two requests cover the whole network:

| Read | URL | Used for |
| --- | --- | --- |
| Groundwater overview (Wasserportal) | `messwerte.php?anzeige=tabelle&thema=gws` | per well: date and value of the latest reading (m above NHN), depth to groundwater below ground, aquifer, confined or unconfined, district, the portal's classification of the reading |
| Groundwater wells (GDI Berlin WFS) | `https://gdi.berlin.de/services/wfs/gwm`, layer `gwm:grundwassermessstellen` | per well: easting and northing (UTM 33N), ground level, owner |

The two are joined on the well number (`Messstellennummer` = `invhyas`). Positions change rarely and are cached for 30 days. The WFS is asked only for the five properties used, and positions are taken from its UTM attributes and converted with `utm_to_wgs84`, so the axis order of a WGS84 answer never matters.

## Behaviour

- One entity per well (`groundwater_well`, id `wasserportal_gw_<number>`), labelled with its number. Only wells with a reading in the last `max_age_days` are shown; a well in the overview but without a position in the WFS is reported as `entities_skipped` / `no_position`.
- Observations: `groundwater_level` in metres above NHN, and, where the portal publishes it, `depth_to_groundwater` in metres below ground (the snapshot shows it as a companion value). Confined wells have no published depth; nothing is derived for them.
- The portal gives a date without a time. The reading is placed at the start of that day in CET (the portal's time), and its age is counted from the end of that day. A layer whose newest reading is older than `freshness_days` is stale, and so is every well older than that: these values are not current and are never presented as such.
- The portal's classification of the reading (`extrem niedrig` … `sehr hoch`) is kept as published in `portal_class`, with the reading's date in `portal_class_date`. Urbanium does not compute a classification of its own.
- The explorer draws the wells as small circles on one canvas, coloured by the portal's class, so a thousand wells do not crowd the labelled markers.

## Licence and quality

Readings and classes: Wasserportal Berlin, dl-de/by-2-0. Positions, ground level and owner: GDI Berlin, dl-de/zero-2-0. Both from the Senate Department for Mobility, Transport, Climate Protection and the Environment; the evidence record ids (`wasserportal-gws:…`, `gwm-wfs:…`) say which of the two a fact came from. The readings are unchecked raw data.

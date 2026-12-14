# Wasserportal Berlin water levels

`urbanium.providers.wasserportal.water_level` reads the state gauge network of Berlin from the [Wasserportal Berlin](https://wasserportal.berlin.de/) of the Senate Department for the Environment. These are the gauges on the smaller rivers, streams and canals (Panke, Wuhle, Erpe, Tegeler Fließ, Neuenhagener Mühlenfließ and others) that PEGELONLINE does not cover. Small waters answer heavy rain within hours, long before the Spree or the Havel do, which is why they matter for the rain rules.

```yaml
schema_version: "1"
city_id: berlin
source_id: wasserportal_berlin
operators: ["Land Berlin"]
freshness_minutes: 60
history_hours: 24
max_gauges: 80
```

## Reads

| Page | URL | Used for |
| --- | --- | --- |
| Overview | `messwerte.php?anzeige=tabelle&thema=ows` | number, name, water body, operator and classification of every water-level gauge |
| Master data | `station.php?anzeige=i&thema=ows&station=<n>` | position (UTM 33N), gauge zero (m+NHN), river kilometre |
| Single values | `station.php?anzeige=d&thema=ows&sreihe=ew&smode=c&station=<n>&sdatum=<dd.mm.yyyy>` | 15-minute water levels as CSV |

The overview is read once per build. Master data changes rarely and is kept in the build cache for up to 30 days. Single values are read per gauge from the start of the portal day `history_hours` ago.

## Behaviour

- Only gauges of the configured `operators` are discovered. Federal gauges (WSA Spree-Havel and others) also appear in the portal, but they are read through PEGELONLINE, so they are left out here rather than counted twice. Gauges the portal classifies as `inaktiv` are left out; gauges marked `nicht aktuell` are kept and reported as silent when they deliver nothing.
- Positions are converted from ETRS89 / UTM 33N with `utm_to_wgs84` in `urbanium.core.geometry` (Krüger series, sub-millimetre inside the zone).
- The portal publishes heights in metres above sea level (m+NHN). `water_level` means centimetres above gauge zero everywhere in Urbanium, as PEGELONLINE publishes it, so each value is converted with the gauge zero from the master data: `(height − gauge zero) × 100`, rounded to 0.1 cm. The published unit stays as the attribute `published_unit: m+NHN`. A gauge without a published gauge zero is reported as `entities_skipped` / `no_gauge_zero` and never read with a guessed datum. A download in any other unit is refused.
- All portal times are CET without daylight saving time ("MEZ ohne Berücksichtigung der Sommerzeit"), i.e. UTC+1 all year.
- The portal marks missing values as `-777`; they are dropped and counted (`values_dropped` / `missing_value`), never filled in.
- The pages declare UTF-8 but are partly served in Latin-1; both are read.
- `read_period` reads past single values for `urbanium-twin backfill`.

Problems use the shared kinds: `entities_skipped` (with subject `no_gauge_zero`, `no_master_data`, `no_position` or `over_limit`), `entities_unreadable`, `entities_silent` and `values_dropped`.

## Licence and quality

Data licence Germany – attribution – version 2.0 (`dl-de/by-2-0`), as the portal's data documentation states. The values are unchecked raw data; the Senate Department excludes liability for their correctness.

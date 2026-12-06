# UBA air quality

The Umweltbundesamt (UBA) publishes hourly air-quality data from the monitoring networks of the federal states and the federation. Urbanium uses it as a shared nationwide source: one adapter serves every city whose area contains active monitoring stations.

- API: `https://luftdaten.umweltbundesamt.de/api/air-data/v3/` (no authentication)
- Terms: [UBA air-data portal](https://luftdaten.umweltbundesamt.de/en/node/3). UBA asks for the attribution "Umweltbundesamt mit Daten der Messnetze der Länder und des Bundes". No explicit data licence identifier is published with the API, so the source is recorded with `redistribution: unknown`.
- Current-year values are preliminary and are later replaced by quality-assured values.
- JSON timestamps are CET (UTC+1) all year, without daylight saving. Hours are addressed by their end: `time_from=10` is 09:00–10:00 CET, and the last hour of a day ends at `24:00:00`.

## Configuration

`cities/<city>/providers/uba_air_quality.yaml`:

~~~yaml
schema_version: "1"
city_id: berlin
source_id: uba_air_data
freshness_minutes: 180   # UBA publishes with one to two hours of delay
history_hours: 12        # hours requested per read (1–48)
max_stations: 40
~~~

The city declares capability `air_quality` and a verified source `uba_air_data`.

## Discovery

`UbaStationDiscovery` reads `stations/json?use=airquality&lang=de` once. Station rows are arrays described by `indices`; the adapter maps them by field name and refuses the list (`invalid_response`) when the required fields are missing. It keeps stations that

- lie inside the [area](../concepts/area-discovery.md),
- have a numeric id, a station code like `DEBE010` and a name,
- are still active (no `station active to` before today).

Entities are `air_quality_station:uba_<code>` with a `reference` location. Attributes carry the UBA station id and code, place, network, setting, station type (as UBA classifies it: traffic, background, industrial) and street when published. Evidence is `stations:<id>:<sha256 of response>`.

## Measurements

`UbaAirQualityProvider` makes one request for every station in Germany, `airquality/json?date_from=…&time_from=…&date_to=…&time_to=…`, covering the last `history_hours` full CET hours, and keeps the discovered stations. Each row is `[date end, total index, data incomplete, [component id, value, index, …], …]`; the adapter checks that the response still describes this layout and is otherwise `unavailable`.

Per station and hour it emits

- `air_quality_index` in unit `class`: UBA's total index, 0 = very good … 4 = very poor, **exactly as published**. UBA's "data incomplete" flag is kept as quality `uba_lqi_completeness` = `complete` or `incomplete`. Urbanium never derives a class from concentrations itself.
- one concentration per pollutant UBA used for the index, in µg/m³: `no2`, `pm10`, `pm2_5`, `o3`, `so2` (UBA components 5, 1, 9, 3 and 4). These are the values in the form UBA uses them for the index; see [UBA's calculation basis](https://www.umweltbundesamt.de/berechnungsgrundlagen-luftqualitaetsindex).

Outcomes follow the shared [provider contract](../concepts/provider-contracts.md):

- Values outside the published classes, non-numeric or negative concentrations and hours that end after receipt are skipped and counted.
- No observation at all: `unavailable`. Stations without any value in the window, or skipped values: `degraded` with an explanatory error. Otherwise `available`.
- Freshness is `stale` as soon as one station's latest hour ended more than `freshness_minutes` ago.

In the [twin snapshot](../concepts/twin-snapshot.md) the index is the entity's value and series; the pollutant concentrations of the latest hour are kept as `companions`. The [`air_quality_overview@1`](../concepts/agents.md) agent summarizes the classes across a city.

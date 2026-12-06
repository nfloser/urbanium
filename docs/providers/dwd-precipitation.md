# DWD precipitation

DWD's Climate Data Center publishes 10-minute precipitation for its station network in the same `now` layout as air temperature. Urbanium reads it as a shared nationwide source.

- Directory: `https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/precipitation/now/`
- Inventory: `zehn_now_rr_Beschreibung_Stationen.txt`; per station `10minutenwerte_nieder_<id>_now.zip`
- Licence: DWD open data, CC BY 4.0 with DWD's attribution requirements (same source entry as air temperature).

## Configuration

`cities/<city>/providers/dwd_precipitation_area.yaml` uses the same fields as the air-temperature area binding (`freshness_minutes`, `active_within_days`, `max_stations`). The city declares capability `precipitation` on its `dwd_open_data` source.

## Discovery and read

`DwdRainGaugeDiscovery` applies the [temperature discovery rules](dwd-station-discovery.md) to the precipitation inventory. Entities are `rain_gauge:dwd_rr_<id>`, separate from the `weather_station` entities of the same site, because the two products have their own inventories and their own gaps.

`DwdPrecipitationNetworkProvider` reads every gauge's archive and emits `precipitation` in mm per 10 minutes (`RWS_10`, interval ending at `MESS_DATUM`, UTC) with the DWD quality level.

- `-999` is a missing value and is skipped. It is never read as zero.
- Negative values and more than 60 mm in ten minutes are implausible and counted.
- A gauge without values counts as silent; some silent gauges or skipped rows make the read `degraded`, none at all `unavailable`. Freshness turns `stale` when one gauge's latest value is older than `freshness_minutes`.

## Derived

[`precipitation_summary@1`](../concepts/agents.md) sums the last hour per gauge, only where all six 10-minute values exist.

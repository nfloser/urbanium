# data.gov.sg station readings (Singapore)

`urbanium.providers.datagovsg.readings` reads the v2 real-time endpoints of data.gov.sg that share one shape: `data.stations` (id, name, location) and `data.readings` (blocks with a `timestamp` and one value per station). NEA's rainfall, air temperature, relative humidity, wind speed and wind direction all use it. No API key is needed; data.gov.sg rate-limits anonymous use.

One binding per endpoint lives in `cities/<id>/providers/datagovsg_<name>.yaml`:

```yaml
schema_version: "1"
city_id: singapore
source_id: nea_realtime_weather
capability_id: precipitation
endpoint: https://api-open.data.gov.sg/v2/real-time/api/rainfall
quantity_id: precipitation
unit: mm
entity_type: rain_gauge
entity_prefix: nea_rain
aggregation: sum_to_10min
freshness_minutes: 20
```

## Behaviour

- The request asks for `date=<today in Singapore>`. The answer is the newest page of that day, newest block first (25 blocks: about two hours of rainfall, 25 minutes of temperature). When the page holds fewer than `min_blocks` blocks (just after midnight), the newest page of the day before is read as well.
- Stations come from the same answer. Only those inside the city's search envelope are kept; the evidence record names the endpoint, the station id and the digest of the answer.
- Values are taken as published. With `aggregation: sum_to_10min`, the two 5-minute totals at :x5 and :x0 are added into the 10-minute total ending at :x0, so `precipitation` means the same everywhere (DWD publishes 10-minute sums). When either half is missing, that 10-minute value does not exist; a gap is never read as dry.
- A station without any value in the answer makes the read degraded with the count; an answer without any value is unavailable.

## Licence

Singapore Open Data Licence 1.0: free for personal and commercial use with attribution to the agency (NEA) and data.gov.sg.

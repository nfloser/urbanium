# NWS station observations (air temperature)

`urbanium.providers.nws.observations` reads air temperature from the U.S. National Weather Service API (api.weather.gov). The binding names only the city and how far back to read:

```yaml
schema_version: "1"
city_id: new_york
source_id: nws_api
hours: 7
max_stations: 10
freshness_minutes: 90
```

## Behaviour

- **Discovery** asks for the observation stations nearest to the centre of the search envelope (`/points/{lat},{lon}/stations`, ordered by distance). It keeps those inside the envelope, up to `max_stations`.
- **Observations** of each station since `hours` ago come from `/stations/{id}/observations?start=…`. Temperatures are taken in degrees Celsius as published. These are mostly hourly METAR reports at :51, with special reports in between.
- **Quality control:** values that NWS rejects (`X`) are dropped and counted; nothing is interpolated. A station that answers with nothing makes the read degraded.
- **Identification:** every request carries the User-Agent NWS asks clients to send.

The temperature spread agent compares stations only at a shared observation time. Because the airports and Central Park report at the same minute, the agent applies here without change.

## Licence

U.S. Government work, public domain.

# VBB departure delays at stations

`urbanium.providers.vbb.stop_delays` turns the departure delays that the VBB GTFS-Realtime feed publishes in its trip updates into a station layer for Berlin.

- Realtime: `https://production.gtfsrt.vbb.de/data` (CC BY 4.0).
- Static: the stop-level ("mastscharf") GTFS archive, used to locate stops, name them and group platforms by their `parent_station`. It shares the weekly build cache with the [alert stops](vbb-alert-stops.md).

## What a value means

For each station the layer reports the **median published delay** of its departures in a short window around the feed time (by default 5 minutes before to 30 minutes after), plus the number of those departures, the largest delay and the share at least 5 minutes late.

- Only delays the feed publishes count. A departure with a predicted time but no `delay` is counted as "without delay" and never compared with the timetable by Urbanium.
- Canceled trips, skipped stops and stop-time updates without data are not departures. Canceled trips are counted for the whole feed.
- A delay of more than six hours is treated as implausible and skipped with a count.
- Platforms (stop points) are grouped by their published parent station; a stop without a parent is its own station. Ids the static inventory does not contain are counted, not guessed.

## Ranking

The map would be unreadable with every station, so discovery keeps stations with at least `min_departures` departures (default 3) and ranks them by median delay, then by late share, then by id; the first `max_stations` (default 60) become `transit_station` entities. The layer says so in words, and the network figures cover **all** stations in the area, not only the ranked ones:

| Network quantity | Meaning |
|---|---|
| `stations_with_departures` | stations in the area with at least one departure with a published delay |
| `departures_with_delay` | those departures |
| `network_median_delay` | median delay over them, minutes |
| `network_late_share` | percent at least 5 minutes late |
| `canceled_trips` | trips the whole feed marks as canceled |

## Outcomes

- Feed or static archive unreachable or unparsable: discovery and read are `unavailable`.
- Missing header timestamp, unknown stop ids, implausible delays, or no published delay at all in the window: `degraded` with the reason. A window without delays is not reported as "everything on time".
- Freshness compares the feed header time with receipt (`freshness_seconds`, default 300).

## Binding

`cities/berlin/providers/vbb_stop_delays.yaml`; the city declares capability `transit_delays` on the realtime and static VBB sources.

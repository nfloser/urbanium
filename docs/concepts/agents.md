# Agents: derived knowledge with provenance

Agents are Urbanium's reusable deterministic components (see [components](components.md)) that turn canonical city state into new, explicitly derived knowledge. They follow the same rules as every component:

- they declare exact capability inputs and versioned outputs;
- they resolve against a city through its capabilities, never by name;
- they read only canonical provider outcomes (`observation_input`), never provider APIs;
- they report `available`, `degraded` or `unavailable` with explicit problems.

An architecture test enforces that `urbanium.agents` imports no provider, API or city code.

## Shipped agents

| Agent | Input | Output | Rule |
|---|---|---|---|
| `temperature_spread@1` | `weather@1` | `temperature_spread@1` | Lowest, highest, spread and mean air temperature across stations that report **the same measurement time**. The newest time with at least 3 stations is used. Stations without a value at that time are listed in `not_aligned` and never interpolated. |
| `water_level_trend@1` | `river_level@1` | `water_level_trend@1` | Per gauge: latest value minus the measured value closest to 6 h earlier (accepted within ±45 min). `rising` ≥ +5 cm, `falling` ≤ −5 cm, otherwise `steady`. Without a reference value the trend is `unknown`. |
| `water_level_class@1` | `river_level@1` with reference context | `water_level_class@1` | Latest level per gauge against the gauge's own published long-term values: `below_mnw`, `mnw_to_mw`, `mw_to_mhw`, `above_mhw`. Gauges without all of MNW, MW and MHW are `no_reference`; with none at all the run is unavailable (`no_characteristic_values`). |
| `transit_near_high_water@1` | `realtime_transport@1` and `river_level@1`, both with reference context | `transit_near_high_water@1` | First cross-domain agent: for gauges whose latest level is above their own MHW, the stops named in current alerts within 1 km (great circle). The result flags spatial co-occurrence for a person to check; it does not claim that high water caused an alert or that a stop is affected. It resolves only where a city configures both capabilities (Berlin today); elsewhere the resolution says which capability is missing. |
| `air_quality_overview@1` | `air_quality@1` with reference context | `air_quality_overview@1` | Counts stations per published UBA index class (`very_good` … `very_poor`) at **one shared hour**: the latest hour at which the most stations reported an index. Stations with an index only at other hours are listed in `not_aligned`. Names the station(s) in the worst class and averages NO₂ per station type as the source classifies its stations (traffic, background, industrial). Without any index the run is unavailable (`no_index`). |
| `precipitation_summary@1` | `precipitation@1` | `precipitation_summary@1` | Sum of the six 10-minute values per gauge for the hour ending at the latest time most gauges reported. A gauge with a gap gets no sum and is listed in `incomplete`; a gap is never read as dry. Reports wet gauges, the wettest gauge(s) and the mean of complete gauges. Without any complete gauge the run is unavailable (`no_complete_hour`). |
| `rain_and_rising_water@1` | `river_level@1` and `precipitation@1`, both with reference context | `rain_and_rising_water@1` | Cross-domain rule: a gauge whose six-hour trend is rising (the `water_level_trend@1` rule) is `rising_after_rain` when its nearest rain gauge within 10 km measured at least 1 mm over exactly the trend window, `rising_without_rain` below that, and `rising_rain_unknown` without a nearby rain gauge or with any missing 10-minute value. The result describes co-occurrence for a person to check; rivers respond to rain upstream and with delay, so it never explains a rise. |
| `flood_area_exposure@1` | `flood_areas@1`, `weather_warnings@1` and `precipitation@1` | `flood_area_exposure@1` | Per sourced flood area: `attention` when an active warning for the city names rain or thunderstorms (DWD event names such as STARKREGEN, DAUERREGEN, GEWITTER) or a rain gauge within 5 km of the outline measured at least 15 mm in the last complete hour (DWD's heavy-rain threshold); `quiet` when a nearby gauge has a complete hour below that and no warning applies; `unknown` otherwise, since a gap is never read as dry. Lists the entities in or within 100 m of each area (from the area relations). A pointer for a person to look, not a flood forecast. |
| `groundwater_overview@1` | `groundwater_level@1` with reference context | `groundwater_overview@1` | Counts wells by the class the source states for their latest reading (`level_class`: `extremely_low` … `extremely_high`, mapped one to one by the adapter from the published class), over **one period**: the 14 calendar days up to the newest reading. Wells whose latest reading is older are counted in `older_readings`, wells without one of the seven classes in `unclassified`; neither is guessed. Reports the share at `very_low` or below, those counts per district and the extremely low wells. Describes the network; it is not a drought index. |

### Reference context

`observation_input(..., reference=entities)` adds the read's discovered entities with their attributes and evidence as `reference_entities`. This is sourced reference state (for example the characteristic values PEGELONLINE publishes per gauge), so agents can relate measurements to it without touching a provider. The class agent records the evidence of the values it used per gauge.

An agent asks for a capability, not a source. When a city binds several sources to one capability (Berlin reads water levels from PEGELONLINE and from the Wasserportal), `combined_input` hands the agent one input with the observations and reference entities of all of them. Each observation keeps its own source id, and a source that failed is kept as a problem that names it, so the input is degraded rather than silently smaller. A merged input lists its sources under `providers` and has no single `provider` envelope; a capability with one source keeps exactly the envelope `observation_input` built.

A degraded source makes the derived run degraded with a `source_degraded` problem that carries the source's own reason.

### Interpretation limits

- A temperature spread between stations also reflects elevation, surface and exposure. It is not on its own evidence of an urban heat island.
- Water levels are relative to the gauge zero and are raw, unchecked source values. Gauges on different waters are not comparable by absolute level.
- The air-quality classes are UBA's, unchanged. Higher NO₂ at traffic stations than at background stations is expected from where the stations stand; the comparison describes the network at one hour and attributes nothing to a cause. Current-year values are preliminary.

## Relationships

`derive_relations` produces evidence-backed edges for the knowledge graph from discovered entities:

| Predicate | Subject → object | State | Evidence |
|---|---|---|---|
| `located_in` | any entity → `discovery_area` of the city | derived | the entity's location record |
| `on_water_body` | river gauge → `water_body` named by the source | reference | the gauge record |
| `nearest_weather_station` | river gauge → nearest weather station (great circle, with distance) | derived | both location records |
| `in_reference_area` | any entity → sourced reference area (e.g. `flood_area`) whose simplified outline contains its point | derived | the entity's location record and the area's outline record |
| `near_reference_area` | any entity → reference area whose outline is at most 100 m away (with distance) | derived | both records |

Area edges are screening statements: the outline is simplified (the binding states the tolerance) and a point is where the source puts an entity, not its footprint. They are not legal or engineering findings.

Nearest is a spatial fact, not a statement that the station represents the weather at the gauge. Relationships project into RDF through the existing [bounded projection](../ontology/rdf-projection.md); gauges and stations map to `sosa:Platform`, areas and water bodies to `geo:Feature`.

# DWD weather warnings

The Deutscher Wetterdienst publishes its official weather warnings on its GeoServer as WFS layers. Urbanium uses the county level: the warn cells `dwd:Warngebiete_Kreise` and the warnings issued for them, `dwd:Warnungen_Landkreise`. One adapter serves every city.

- Endpoint: `https://maps.dwd.de/geoserver/dwd/ows` (WFS 2.0.0, GeoJSON, no authentication)
- Terms: DWD open data (CC BY 4.0 with DWD's attribution and notice requirements). Only DWD's own publication is the official warning.

## Configuration

`cities/<city>/providers/dwd_warnings.yaml`:

~~~yaml
schema_version: "1"
city_id: berlin
source_id: dwd_warnings
grid: 3              # n × n sample points across the area
freshness_minutes: 30
max_cells: 12
~~~

## Discovery

For each of `grid × grid` evenly spread sample points of the city area the adapter asks which warn cell contains it (`CQL_FILTER=CONTAINS(SHAPE, Point(<lat> <lon>))`; DWD's layers take latitude first). Cells are deduplicated by `WARNCELLID`.

With a build cache (`--cache`, kept per week in the Pages workflow and in `.urbanium-site/.cache` for `serve`) the cells found for a city are reused for up to seven days, as long as the sample points are unchanged. Evidence then keeps the time the cells were actually read. Warnings are read fresh on every build.

A warn cell is an area. Its map position is the **centre of the bounding box of the published outline**, recorded with state `derived` and attribute `position: bbox_centre`. It shows where to draw the cell and is not a place of measurement. Cells whose centre lies outside the city's search envelope (neighbouring counties touched by an edge sample) are left out. The adapter accepts the outline in either axis order: German latitudes and longitudes do not overlap, anything else is rejected.

## Warnings

Per cell one request, `CQL_FILTER=GC_WARNCELLID='<id>'`. Each warning keeps its event, CAP severity, urgency, onset, expiry and headline.

- Severity is mapped to DWD's map levels as published: minor 1 (Wetterwarnung), moderate 2 (markantes Wetter), severe 3 (Unwetter), extreme 4 (extremes Unwetter). Any other value is skipped and counted.
- Urgency `future` is a pre-announcement ("Vorabinformation") and never counts as an active warning.

Per cell the read reports `warning_level` (highest active level, 0 = none) and, as companions, `active_warnings` and `expected_warnings`. A service entity always carries `cells_in_area` and `cells_with_active_warning`, so a quiet day is an available answer, not a gap.

## Outcomes

- A cell query fails: `unavailable`. All warning requests fail: `unavailable`.
- Some warning requests fail or warnings are incomplete: `degraded` with the count.
- Observation time is the earliest `timeStamp` of the warning responses; `stale` after `freshness_minutes`.

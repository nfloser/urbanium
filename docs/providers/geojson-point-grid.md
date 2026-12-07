# Point counts per grid cell (GeoJSON point feeds)

`urbanium.providers.geojson.point_grid` reads any GeoJSON feed of `Point` or `MultiPoint` features and counts the points per square cell of a fixed grid laid over the city's search envelope. It is meant for sources that publish a moving population as bare positions, such as Singapore's available taxis (LTA via data.gov.sg, every minute).

```yaml
schema_version: "1"
city_id: singapore
source_id: lta_taxi_availability
capability_id: taxi_availability
url: https://api.data.gov.sg/v1/transport/taxi-availability
quantity_id: taxis_available
counted: available taxis
entity_type: taxi_cell
cell_km: 2
freshness_minutes: 10
total_property: taxi_count
```

## Behaviour

- The grid is anchored at the south-west corner of the search envelope. Cells are square in kilometres, so they are narrower in degrees of longitude away from the equator. Cells on the north and east edges are cut at the envelope.
- A cell is a **derived** entity. Its position is the cell centre (`position: cell_centre`), its attributes give the cell bounds, and its value is the number of points the source placed inside it at the source's own time stamp. Cells without points are not listed.
- Individual positions are not kept. Only counts per cell leave the adapter.
- Totals for the whole feed are observations about the feed itself: points in the area, points in the feed, occupied cells and, if the source states one, its own total (`total_property`). A difference between the source's total and the points it lists is shown, not corrected.
- Unusable positions make the read degraded with their count.

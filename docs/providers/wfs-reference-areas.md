# Reference areas from a WFS

`urbanium.providers.wfs.areas` reads polygons from any OGC WFS 2.0 that can answer `GetFeature` in GeoJSON. One binding per city and feature type lives in `cities/<id>/providers/wfs_areas_<name>.yaml`:

```yaml
schema_version: "1"
city_id: berlin
source_id: berlin_flood_areas
capability_id: flood_areas
entity_type: flood_area
endpoint: https://gdi.berlin.de/services/wfs/ua_uesg
type_name: ua_uesg:c_ueberschwemmungsgebiete
id_property: sen_id        # the WFS feature id when omitted
label_property: uesg
attributes: [link]
max_features: 50
simplify_m: 10
cache_days: 7
```

## Behaviour

- The request asks for `SRSNAME=EPSG:4326` and `COUNT=max_features + 1`. A layer with more features than allowed is **unavailable**, never cut. That keeps large layers such as the Berlin heavy-rain hazard map (about four million points) out by design; those are shown as WMS overlays instead.
- Axis order is read from the value ranges of each geometry (Central European longitudes and latitudes do not overlap); anything ambiguous is dropped.
- Outlines are simplified with Douglas–Peucker in a local metric frame to `simplify_m` and rounded to six decimals. The tolerance is kept on each area as `simplified_m`, with the number of positions.
- Areas whose bounding box misses the city's search envelope are skipped.
- The simplified result is cached in the build cache for `cache_days`; the evidence record keeps the type name, the feature id and the digest of the response it came from.

## Berlin

| Binding | Service | Licence |
|---|---|---|
| `wfs_areas_flood.yaml` | Umweltatlas 02.21, designated flood areas (§ 76 WHG, ordinances of 23 October 2018: Erpe, Müggelspree/Gosener Wiesen, Panke, Tegeler Fließ, Untere Havel/Untere Spree) | dl-de/zero-2.0 |

The legal boundary is the ordinance map at 1:2,500; Urbanium draws a simplified outline for orientation.

Not bound, on purpose: the water-supply and sewer networks of the Berliner Wasserbetriebe are critical infrastructure and not published; combined-sewer overflows are not published live. Nothing about them is inferred.

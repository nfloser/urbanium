# DWD warning fixtures

Illustrative GeoServer WFS responses (GeoJSON) for `dwd:Warngebiete_Kreise`
and `dwd:Warnungen_Landkreise`. Cell names, outlines and warnings are invented
test data. Property names follow those used by public clients of the service
(WARNCELLID, NAME, GC_WARNCELLID, EVENT, SEVERITY, URGENCY, ONSET, EXPIRES,
HEADLINE). `warnings.json` contains one warning with a severity outside the
published CAP values, which the adapter must skip.

# UBA air-data fixtures

Illustrative responses in the layout of the UBA air-data API v3
(`stations/json?use=airquality` and `airquality/json`). Station ids, codes,
names, positions and values are invented test data, not real measurements.

The layout follows the live API as observed on 2026-12-06: station rows are
arrays described by `indices`; air-quality rows are
`[date end (CET), total index, data incomplete, [component id, value, index, y-value], …]`
keyed by station id and the CET start of the hour.

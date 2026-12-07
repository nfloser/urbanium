# Adding a source

A source is an adapter under `src/urbanium/providers/<upstream>/` plus one entry in each of two tables in the twin layer. Nothing else in the core changes.

1. **Adapter.** Write the discovery and provider (or a reference-area source) with a bounded `fetch_*` function that refuses URLs outside its upstream. Keep parsing, limits and quality rules inside the adapter; agents never see it.
2. **Binding.** In `src/urbanium/twin/bindings.py`, add a `_<kind>(path, ctx) -> AreaBinding` function and a `SourceKind(name, config_glob, bind)` entry in `SOURCE_KINDS`. Its position in the tuple is the position of its layer in every snapshot. Set `history_for` when the upstream can answer a past period, so `urbanium-twin backfill` can use it.
3. **Route.** In `src/urbanium/twin/fetching.py`, add `(url_prefix, fetch_function)` to `FETCH_ROUTES`. Order more specific prefixes first. A URL that no route owns is refused, in live builds and in recordings alike.
4. **City.** Add `cities/<id>/providers/<file>.yaml` matching the kind's glob, the capability in `city.yaml`, and the source with its licence.
5. **Tests and demo.** Answer the upstream's URLs in `tests/twin_fixtures.upstream` and in `demo/sample_recording.py` (invented data in the real format).

`tests/test_source_registry.py` fails when a provider file matches no kind or two kinds, when a kind has no city using it, or when two routes share a prefix.

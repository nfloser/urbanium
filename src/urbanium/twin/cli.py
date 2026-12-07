"""`urbanium-twin`: build static twin snapshots, or build and serve the Twin Explorer locally."""

import argparse
import shutil
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from urbanium.core.provider import Observation
from urbanium.registry import CityRegistry
from urbanium.twin.bindings import area_bindings, reference_area_sources
from urbanium.twin.fetching import (
    FetchBytes,
    RecordingFetcher,
    ReplayFetcher,
    SharedFetcher,
    live_fetch,
)
from urbanium.twin.history import (
    append_history,
    append_rows,
    attach_history,
    backfill_rows,
    daily_stats,
    fill_from_archive,
)
from urbanium.twin.snapshot import (
    DataMode,
    TwinSnapshot,
    build_city_snapshot,
    build_index,
    load_map_overlays,
    project_snapshot,
)


@dataclass(frozen=True)
class BuildOptions:
    cities: Path
    out: Path
    only: tuple[str, ...] = ()
    cache: Path | None = None
    history: Path | None = None
    previous: Path | None = None
    record: Path | None = None
    replay: Path | None = None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="urbanium-twin", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="build snapshots, an index and Turtle files")
    _common(build)
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--only", action="append", default=[], help="limit to these city ids")
    build.add_argument(
        "--history",
        type=Path,
        help="observation archive directory: append this run and attach 30-day summaries",
    )
    build.add_argument(
        "--previous",
        type=Path,
        help="directory with earlier <city>.json snapshots used as last known values",
    )
    source = build.add_mutually_exclusive_group()
    source.add_argument("--record", type=Path, help="fetch live and keep every response here")
    source.add_argument("--replay", type=Path, help="serve responses from a recording")

    backfill = commands.add_parser(
        "backfill",
        help="fill the observation archive with past values from sources that keep a history",
    )
    _common(backfill)
    backfill.add_argument("--history", type=Path, required=True, help="archive directory")
    backfill.add_argument("--days", type=int, default=30, help="how far back (default 30)")
    backfill.add_argument("--only", action="append", default=[], help="limit to these city ids")

    serve = commands.add_parser(
        "serve", help="build snapshots and serve the Twin Explorer, refreshing in the background"
    )
    _common(serve)
    serve.add_argument(
        "--explorer", type=Path, default=Path("demo/explorer"), help="Twin Explorer files"
    )
    serve.add_argument(
        "--site", type=Path, default=Path(".urbanium-site"), help="where the served site is kept"
    )
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument(
        "--refresh-minutes",
        type=float,
        default=30.0,
        help="rebuild from live sources this often (ignored with --replay)",
    )
    serve.add_argument("--replay", type=Path, help="serve a recording instead of live sources")
    args = parser.parse_args(argv)

    registry = CityRegistry.from_directory(args.cities)
    if args.command == "build":
        unknown = set(args.only) - {city.id for city in registry.cities}
        if unknown:
            parser.error(f"unknown city id(s): {', '.join(sorted(unknown))}")
        build_site(
            BuildOptions(
                cities=args.cities,
                out=args.out,
                only=tuple(args.only),
                cache=args.cache,
                history=args.history,
                previous=args.previous,
                record=args.record,
                replay=args.replay,
            ),
            registry,
        )
        return 0
    if args.command == "backfill":
        unknown = set(args.only) - {city.id for city in registry.cities}
        if unknown:
            parser.error(f"unknown city id(s): {', '.join(sorted(unknown))}")
        if not 1 <= args.days <= 120:
            parser.error("--days must be between 1 and 120")
        backfill_archive(
            registry,
            cities=args.cities,
            history=args.history,
            days=args.days,
            only=tuple(args.only),
            cache=args.cache,
        )
        return 0
    if not (args.explorer / "index.html").is_file():
        parser.error(f"no Twin Explorer at {args.explorer} (run from the repository root)")
    return serve_site(args, registry)


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cities", type=Path, default=Path("cities"))
    parser.add_argument(
        "--cache", type=Path, help="keep large, slowly changing inputs (static GTFS) here"
    )


def build_site(options: BuildOptions, registry: CityRegistry) -> list[TwinSnapshot]:
    """Build every selected city with an area into `options.out`, plus the index."""

    fetcher: FetchBytes
    recorder: RecordingFetcher | None = None
    clock: Callable[[], datetime]
    if options.replay:
        replay = ReplayFetcher(options.replay)
        fetcher = replay
        recorded_at = replay.manifest.recorded_at

        def clock() -> datetime:
            return recorded_at

        mode = DataMode.SYNTHETIC if replay.manifest.synthetic else DataMode.REPLAY
    else:
        fetcher = live_fetch
        if options.record:
            recorder = RecordingFetcher(live_fetch, options.record)
            fetcher = recorder
        shared = SharedFetcher(fetcher)
        fetcher = shared

        def clock() -> datetime:
            return datetime.now(UTC)

        mode = DataMode.LIVE

    selected = [city for city in registry.cities if not options.only or city.id in options.only]
    options.out.mkdir(parents=True, exist_ok=True)
    snapshots: list[TwinSnapshot] = []
    for city in selected:
        if city.area is None:
            print(f"skip {city.id}: no area declared", file=sys.stderr)
            continue
        bindings = area_bindings(
            options.cities / city.id, fetcher=fetcher, clock=clock, cache_dir=options.cache
        )
        previous = load_previous(options.previous, city.id) if options.previous else None
        area_sources = reference_area_sources(
            options.cities / city.id, fetcher=fetcher, clock=clock, cache_dir=options.cache
        )
        twin = build_city_snapshot(
            city,
            bindings,
            clock=clock,
            data_mode=mode,
            previous=previous,
            area_sources=area_sources,
        )
        twin = twin.model_copy(update={"overlays": load_map_overlays(options.cities / city.id)})
        if options.history and mode is DataMode.LIVE:
            twin = fill_from_archive(options.history, twin)
        if options.history:
            added = append_history(options.history, twin)
            twin = attach_history(twin, daily_stats(options.history, twin))
            print(f"{city.id}: archived {added} hourly values", file=sys.stderr)
        snapshots.append(twin)
        (options.out / f"{city.id}.json").write_text(twin.model_dump_json(), encoding="utf-8")
        (options.out / f"{city.id}.ttl").write_text(
            project_snapshot(twin).serialize(format="turtle"), encoding="utf-8"
        )
        summary = ", ".join(
            f"{layer.capability_id}={layer.availability}({layer.entity_count})"
            for layer in twin.layers
        )
        carried = sum(layer.carried_over for layer in twin.layers)
        note = f"; {carried} carried over" if carried else ""
        areas = "".join(
            f", {item.capability_id}={item.availability}({item.area_count} areas)"
            for item in twin.area_layers
        )
        print(f"{city.id}: {len(twin.entities)} entities; {summary}{areas}{note}", file=sys.stderr)
        for layer in twin.layers:
            if layer.error:
                print(f"  {layer.capability_id}: {layer.error}", file=sys.stderr)
        for item in twin.area_layers:
            if item.error:
                print(f"  {item.capability_id}: {item.error}", file=sys.stderr)

    if not options.replay:
        print(
            f"{shared.requests} upstream requests, {shared.shared} answered from this build",
            file=sys.stderr,
        )
    index = build_index(snapshots, generated_at=clock(), data_mode=mode)
    (options.out / "index.json").write_text(index.model_dump_json(indent=2), encoding="utf-8")
    if recorder is not None:
        recorder.write_manifest(index.generated_at)
    return snapshots


# Sources keep 7 to 500 days; one read per month keeps requests few and answers bounded.
BACKFILL_SPAN = timedelta(days=30)


def backfill_archive(
    registry: CityRegistry,
    *,
    cities: Path,
    history: Path,
    days: int,
    only: tuple[str, ...] = (),
    cache: Path | None = None,
    fetcher: FetchBytes | None = None,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, int]:
    """Read past days from every binding that can, and add hourly values to the archive.

    Entities come from a live discovery, so only sites that exist today are
    filled. The period is read in spans of up to 30 days; a span that fails is
    reported and skipped, nothing is filled in. Returns the rows added per city.
    """

    fetch = SharedFetcher(fetcher or live_fetch)
    now = clock or (lambda: datetime.now(UTC))
    added: dict[str, int] = {}
    for city in registry.cities:
        if city.area is None or (only and city.id not in only):
            continue
        rows = []
        for binding in area_bindings(cities / city.id, fetcher=fetch, clock=now, cache_dir=cache):
            if binding.history_for is None:
                continue
            found = binding.discovery.discover(city)
            if not found.entities:
                print(f"{city.id} {binding.capability_id}: nothing discovered", file=sys.stderr)
                continue
            end = now().replace(minute=0, second=0, microsecond=0)
            observations: list[Observation] = []
            spans = failed = 0
            start = end - timedelta(days=days)
            while start < end:
                stop = min(start + BACKFILL_SPAN, end)
                # A quarter of an hour of overlap lets the last hour of each span close.
                result = binding.history_for(
                    city, found.entities, start, stop + timedelta(minutes=15)
                )
                spans += 1
                if result.availability.value == "unavailable":
                    failed += 1
                observations.extend(result.observations)
                start = stop
            new = backfill_rows(city.id, binding.quantity_id, observations)
            rows.extend(new)
            note = f", {failed} of {spans} reads unavailable" if failed else ""
            print(
                f"{city.id} {binding.capability_id}: {len(new)} hourly values "
                f"for {len(found.entities)} entities{note}",
                file=sys.stderr,
            )
        added[city.id] = append_rows(history, city.id, rows)
        print(f"{city.id}: archived {added[city.id]} new hourly values", file=sys.stderr)
    return added


def refresh_site(site: Path, options: BuildOptions, registry: CityRegistry) -> None:
    """Build into a fresh directory and swap it in, so readers never see half a build.

    The previous data doubles as last known values; the archive lives beside it.
    """

    data = site / "data"
    staging = site / "data.next"
    retired = site / "data.old"
    shutil.rmtree(staging, ignore_errors=True)
    build_site(
        BuildOptions(
            cities=options.cities,
            out=staging,
            cache=options.cache,
            history=options.history,
            previous=data if data.is_dir() else None,
            replay=options.replay,
        ),
        registry,
    )
    shutil.rmtree(retired, ignore_errors=True)
    if data.exists():
        data.rename(retired)
    staging.rename(data)
    shutil.rmtree(retired, ignore_errors=True)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib API
        return


def serve_site(args: argparse.Namespace, registry: CityRegistry) -> int:
    site: Path = args.site
    site.mkdir(parents=True, exist_ok=True)
    shutil.copytree(args.explorer, site, dirs_exist_ok=True, ignore=shutil.ignore_patterns("data"))
    options = BuildOptions(
        cities=args.cities,
        out=site / "data",
        cache=args.cache or site / ".cache",
        # Only live values enter the archive, so replays never mix into real history.
        history=None if args.replay else site / ".history",
        replay=args.replay,
    )
    source = "the recording" if args.replay else "live sources"
    print(f"Building the twin from {source}; the first live build takes a few minutes.")
    refresh_site(site, options, registry)

    server = ThreadingHTTPServer(
        (args.host, args.port), partial(_QuietHandler, directory=str(site))
    )
    stop = threading.Event()
    if not args.replay and args.refresh_minutes > 0:

        def refresh() -> None:
            while not stop.wait(args.refresh_minutes * 60):
                try:
                    refresh_site(site, options, registry)
                    print(f"Refreshed at {datetime.now().astimezone():%H:%M}.")
                except Exception as exc:  # noqa: BLE001 - keep serving the last good build
                    print(f"Refresh failed, keeping the last build: {exc}", file=sys.stderr)

        threading.Thread(target=refresh, daemon=True).start()

    print(f"Twin Explorer: http://{args.host}:{server.server_port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
    return 0


def load_previous(directory: Path, city_id: str) -> TwinSnapshot | None:
    """Earlier snapshot of a city, or None when missing or unreadable."""

    path = directory / f"{city_id}.json"
    if not path.is_file():
        return None
    try:
        return TwinSnapshot.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"ignore previous snapshot {path}: {type(exc).__name__}", file=sys.stderr)
        return None


if __name__ == "__main__":
    raise SystemExit(main())

"""Append-only observation archive and daily summaries for twin snapshots.

The archive keeps one value per entity and hour, in monthly CSV files per city
(`<root>/<city>/<YYYY-MM>.csv`). For each full hour it takes the value nearest
to it within HOUR_TOLERANCE (the value at the full hour when the source has
one; the METAR report at :51 for hourly airport stations), and only once that
window is closed, so a later, better value cannot be missed. It is written by the build and
stored on the repository's `data` branch, so trends can reach beyond what the
sources themselves keep (one day at DWD `now`, 31 days at PEGELONLINE).
"""

import csv
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from urbanium.core.provider import Observation
from urbanium.twin.snapshot import CARRY_WINDOW, DailyStat, LatestValue, TwinSnapshot

COLUMNS = ("entity", "quantity", "observed_at", "value", "unit")
WINDOW_DAYS = 30
HOUR_TOLERANCE = timedelta(minutes=10)
Row = tuple[str, str, str, str, str]


def hourly_values(series: list[tuple[datetime, str]]) -> list[tuple[datetime, str]]:
    """One value per full hour: the one nearest to it within HOUR_TOLERANCE, earlier on a tie.

    An hour counts only when the series reaches past its window, so a value
    still to come cannot be nearer.
    """

    if not series:
        return []
    newest = max(moment for moment, _ in series)
    best: dict[datetime, tuple[timedelta, datetime, str]] = {}
    for moment, value in series:
        moment = moment.astimezone(UTC)
        hour = hour_of(moment)
        distance = abs(moment - hour)
        exact = distance == timedelta(0)
        if not exact and (distance > HOUR_TOLERANCE or hour + HOUR_TOLERANCE > newest):
            continue
        current = best.get(hour)
        if current is None or (distance, moment) < (current[0], current[1]):
            best[hour] = (distance, moment, value)
    return [(moment, value) for _, (_, moment, value) in sorted(best.items())]


def hour_of(moment: datetime) -> datetime:
    return (moment.astimezone(UTC) + timedelta(minutes=30)).replace(
        minute=0, second=0, microsecond=0
    )


def append_rows(root: Path, city_id: str, new_rows: list[Row]) -> int:
    """Add rows (entity, quantity, observed_at, value, unit) unless that entity's hour is known."""

    by_month: dict[str, list[Row]] = defaultdict(list)
    for row in new_rows:
        moment = datetime.fromisoformat(row[2].replace("Z", "+00:00"))
        by_month[hour_of(moment).strftime("%Y-%m")].append(row)
    added = 0
    directory = root / city_id
    directory.mkdir(parents=True, exist_ok=True)
    for month, rows in sorted(by_month.items()):
        path = directory / f"{month}.csv"
        known: set[tuple[str, datetime]] = set()
        if path.is_file():
            with path.open(encoding="utf-8", newline="") as handle:
                known = {
                    (
                        row["entity"],
                        hour_of(datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))),
                    )
                    for row in csv.DictReader(handle)
                }
        fresh: dict[tuple[str, datetime], Row] = {}
        for row in sorted(set(rows)):
            key = (row[0], hour_of(datetime.fromisoformat(row[2].replace("Z", "+00:00"))))
            if key not in known and key not in fresh:
                fresh[key] = row
        if not fresh:
            continue
        write_header = not path.is_file()
        with path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            if write_header:
                writer.writerow(COLUMNS)
            writer.writerows(sorted(fresh.values()))
        added += len(fresh)
    return added


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def append_history(root: Path, twin: TwinSnapshot) -> int:
    """Add this snapshot's hourly values; returns the number of new rows.

    Carried-over (last known) values were archived when they were measured and
    are skipped here.
    """

    rows: list[Row] = []
    for entity in twin.entities:
        if entity.carried_over_from is not None or entity.latest is None:
            continue
        for moment, value in hourly_values(list(entity.series)):
            rows.append(
                (entity.id, entity.latest.quantity_id, _iso(moment), value, entity.latest.unit)
            )
    return append_rows(root, twin.city.id, rows)


def daily_stats(
    root: Path, twin: TwinSnapshot, *, days: int = WINDOW_DAYS
) -> dict[str, list[DailyStat]]:
    """Per entity: min, max and mean per local day over the last `days` days."""

    zone = ZoneInfo(twin.city.timezone)
    last_day = twin.generated_at.astimezone(zone).date()
    first_day = last_day - timedelta(days=days - 1)
    directory = root / twin.city.id
    if not directory.is_dir():
        return {}

    values: dict[str, dict[date, list[Decimal]]] = defaultdict(lambda: defaultdict(list))
    seen: set[tuple[str, str]] = set()
    for path in sorted(directory.glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (row["entity"], row["observed_at"])
                if key in seen:
                    continue
                seen.add(key)
                moment = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
                local_day = moment.astimezone(zone).date()
                if first_day <= local_day <= last_day:
                    values[row["entity"]][local_day].append(Decimal(row["value"]))

    result: dict[str, list[DailyStat]] = {}
    for entity, per_day in values.items():
        result[entity] = [
            DailyStat(
                day=day,
                min=str(min(items)),
                max=str(max(items)),
                mean=str(
                    (sum(items, Decimal(0)) / len(items)).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                ),
                count=len(items),
            )
            for day, items in sorted(per_day.items())
        ]
    return result


def attach_history(twin: TwinSnapshot, stats: dict[str, list[DailyStat]]) -> TwinSnapshot:
    return twin.model_copy(
        update={
            "entities": [
                entity.model_copy(update={"daily": stats.get(entity.id, [])})
                for entity in twin.entities
            ]
        }
    )


def fill_from_archive(root: Path, twin: TwinSnapshot) -> TwinSnapshot:
    """Give discovered entities without a value their last archived value.

    Only values measured within CARRY_WINDOW before the snapshot qualify, and
    only for the entity's own quantity. Such entities become `last_known`
    with `carried_over_source = "archive"`; agents never see these values,
    because agents read the providers, not the snapshot. Layers lost as a
    whole are not filled here: the archive has no locations.
    """

    missing = {
        entity.id: entity
        for entity in twin.entities
        if entity.latest is None and entity.carried_over_from is None
    }
    directory = root / twin.city.id
    if not missing or not directory.is_dir():
        return twin
    earliest = twin.generated_at - CARRY_WINDOW
    found: dict[str, tuple[datetime, str, str, str]] = {}
    months = {twin.generated_at.astimezone(UTC).strftime("%Y-%m"), earliest.strftime("%Y-%m")}
    for month in sorted(months):
        path = directory / f"{month}.csv"
        if not path.is_file():
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["entity"] not in missing:
                    continue
                moment = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
                if not earliest <= moment <= twin.generated_at:
                    continue
                current = found.get(row["entity"])
                if current is None or moment > current[0]:
                    found[row["entity"]] = (moment, row["quantity"], row["value"], row["unit"])
    if not found:
        return twin

    entities = []
    for entity in twin.entities:
        hit = found.get(entity.id)
        layer_quantity = next(
            (
                layer.quantity_id
                for layer in twin.layers
                if layer.capability_id == entity.capability_id
                and layer.source_id == entity.source_id
            ),
            None,
        )
        if hit is None or hit[1] != layer_quantity:
            entities.append(entity)
            continue
        moment, quantity, value, unit = hit
        entities.append(
            entity.model_copy(
                update={
                    "latest": LatestValue(
                        quantity_id=quantity, value=value, unit=unit, observed_at=moment
                    ),
                    "series": [(moment, value)],
                    "freshness": "last_known",
                    "carried_over_from": moment,
                    "carried_over_source": "archive",
                }
            )
        )
    filled = {entity.id for entity in entities if entity.carried_over_source == "archive"}
    layers = []
    for layer in twin.layers:
        count = sum(
            1
            for entity in entities
            if entity.id in filled
            and entity.capability_id == layer.capability_id
            and entity.source_id == layer.source_id
        )
        if count:
            first = min(
                entity.carried_over_from
                for entity in entities
                if entity.id in filled
                and entity.capability_id == layer.capability_id
                and entity.carried_over_from is not None
            )
            layer = layer.model_copy(
                update={
                    "carried_over": layer.carried_over + count,
                    "carried_over_from": min(filter(None, [layer.carried_over_from, first])),
                }
            )
        layers.append(layer)
    return twin.model_copy(update={"entities": entities, "layers": layers})


def backfill_rows(
    city_id: str,
    quantity_id: str,
    observations: list[Observation],
) -> list[Row]:
    """Hourly archive rows from a past period read, for one binding's own quantity."""

    by_entity: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    units: dict[str, str] = {}
    for item in observations:
        if item.quantity_id != quantity_id or item.entity.city_id != city_id:
            continue
        by_entity[item.entity.canonical_id].append((item.observed_at, str(item.value)))
        units[item.entity.canonical_id] = item.unit
    rows: list[Row] = []
    for entity, series in by_entity.items():
        for moment, value in hourly_values(sorted(series)):
            rows.append((entity, quantity_id, _iso(moment), value, units[entity]))
    return rows

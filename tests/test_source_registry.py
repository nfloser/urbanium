"""The composition root knows every provider file and routes every upstream once."""

from fnmatch import fnmatch
from pathlib import Path

import pytest

from urbanium.twin.bindings import AREA_SOURCE_GLOBS, OTHER_PROVIDER_FILES, SOURCE_KINDS
from urbanium.twin.fetching import FETCH_ROUTES, live_fetch

ROOT = Path(__file__).resolve().parents[1]
PROVIDER_FILES = sorted((ROOT / "cities").glob("*/providers/*.yaml"))


@pytest.mark.parametrize("path", PROVIDER_FILES, ids=lambda p: f"{p.parent.parent.name}/{p.name}")
def test_every_provider_file_is_read_by_exactly_one_kind(path: Path) -> None:
    owners = [kind.name for kind in SOURCE_KINDS if fnmatch(path.name, kind.config_glob)]
    owners += [glob for glob in AREA_SOURCE_GLOBS if fnmatch(path.name, glob)]
    owners += [name for name in OTHER_PROVIDER_FILES if path.name == name]
    assert len(owners) == 1, f"{path.name} is read by {owners or 'nothing'}"


def test_every_source_kind_is_used_by_some_city() -> None:
    unused = [
        kind.name
        for kind in SOURCE_KINDS
        if not any(fnmatch(path.name, kind.config_glob) for path in PROVIDER_FILES)
    ]
    assert unused == []


def test_source_kind_names_are_unique() -> None:
    names = [kind.name for kind in SOURCE_KINDS]
    assert len(names) == len(set(names))


def test_fetch_routes_are_https_and_unique() -> None:
    prefixes = [prefix for prefix, _ in FETCH_ROUTES]
    assert len(prefixes) == len(set(prefixes))
    assert all(prefix.startswith("https://") for prefix in prefixes)


def test_a_url_no_adapter_owns_is_refused() -> None:
    with pytest.raises(ValueError, match="no adapter owns"):
        live_fetch("https://example.com/anything", 1.0)

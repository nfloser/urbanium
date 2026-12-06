"""UBA air-quality stations are discovered by area and read as the published hourly index."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.contracts.provider import ProviderContractCases, assert_provider_contract
from urbanium.core.discovery import DiscoveredEntity, DiscoveryStatus, validate_discovery_result
from urbanium.core.provider import Availability, Freshness, ProviderErrorCode
from urbanium.providers.uba.air_quality import (
    STATIONS_URL,
    UBA_BASE_URL,
    UbaAirQualityProvider,
    UbaConfigurationError,
    UbaStationDiscovery,
    fetch_uba_json,
    load_uba_air_quality_config,
    parse_cet,
)
from urbanium.registry import load_city_definition

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "uba"
NOW = datetime(2026, 11, 23, 9, 5, tzinfo=UTC)  # 10:05 CET
BERLIN = load_city_definition(ROOT / "cities" / "berlin" / "city.yaml")
CONFIG = load_uba_air_quality_config(
    ROOT / "cities" / "berlin" / "providers" / "uba_air_quality.yaml"
)


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fetcher(stations: bytes | Exception, quality: bytes | Exception | None = None):  # type: ignore[no-untyped-def]
    requested: list[str] = []

    def fetch(url: str, timeout: float) -> bytes:
        requested.append(url)
        response = stations if url == STATIONS_URL else quality
        if response is None:
            raise AssertionError(f"unexpected url {url}")
        if isinstance(response, Exception):
            raise response
        return response

    return fetch, requested


def discovered() -> tuple[DiscoveredEntity, ...]:
    fetch, _ = fetcher(fixture("stations.json"))
    return UbaStationDiscovery(CONFIG, fetcher=fetch, clock=lambda: NOW).discover(BERLIN).entities


def provider(quality: bytes | Exception) -> UbaAirQualityProvider:
    fetch, _ = fetcher(fixture("stations.json"), quality)
    return UbaAirQualityProvider(CONFIG, discovered(), fetcher=fetch, clock=lambda: NOW)


def test_discovery_keeps_active_well_formed_stations_inside_the_area() -> None:
    result = UbaStationDiscovery(
        CONFIG, fetcher=fetcher(fixture("stations.json"))[0], clock=lambda: NOW
    ).discover(BERLIN)

    validate_discovery_result(BERLIN, result)
    assert result.status is DiscoveryStatus.AVAILABLE
    # closed (904), outside the area (905, 907) and malformed (906) stations are dropped
    assert sorted(item.location.entity.entity_id for item in result.entities) == [
        "uba_debe901",
        "uba_debe902",
        "uba_debe903",
    ]
    mitte = next(item for item in result.entities if item.label == "Beispiel Mitte")
    assert mitte.location.entity.canonical_id == "berlin:air_quality_station:uba_debe901"
    assert mitte.attributes == {
        "station_id": "901",
        "station_code": "DEBE901",
        "city": "Berlin",
        "network": "BE",
        "setting": "städtisches Gebiet",
        "station_type": "Verkehr",
        "street": "Beispielallee 12",
    }
    assert mitte.location.point.latitude == pytest.approx(52.52)
    assert mitte.location.evidence[0].record_id.startswith("stations:901:")


def test_discovery_reports_outages_and_changed_layouts_instead_of_guessing() -> None:
    down = UbaStationDiscovery(
        CONFIG, fetcher=fetcher(OSError("down"))[0], clock=lambda: NOW
    ).discover(BERLIN)
    assert down.status is DiscoveryStatus.UNAVAILABLE
    assert down.error is not None and down.error.code is ProviderErrorCode.UPSTREAM

    changed = json.dumps({"indices": ["id", "name"], "data": {}}).encode()
    invalid = UbaStationDiscovery(CONFIG, fetcher=fetcher(changed)[0], clock=lambda: NOW).discover(
        BERLIN
    )
    assert invalid.status is DiscoveryStatus.UNAVAILABLE
    assert invalid.error is not None
    assert invalid.error.code is ProviderErrorCode.INVALID_RESPONSE


def test_request_window_addresses_cet_hours_by_their_end() -> None:
    url = provider(fixture("airquality.json")).url(NOW)

    assert url.startswith(f"{UBA_BASE_URL}/airquality/json?")
    query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
    # 12 hours ending with the current CET hour 10:00–11:00 → 23:00–24:00 the day before
    assert query == {
        "date_from": "2026-11-22",
        "time_from": "24",
        "date_to": "2026-11-23",
        "time_to": "11",
        "lang": "de",
    }


def test_read_returns_the_published_index_and_its_pollutants() -> None:
    result = provider(fixture("airquality.json")).read()

    assert result.availability is Availability.AVAILABLE
    assert result.freshness is Freshness.FRESH
    mitte = [o for o in result.observations if o.entity.entity_id == "uba_debe901"]
    latest = {
        o.quantity_id: o for o in mitte if o.observed_at == datetime(2026, 11, 23, 9, tzinfo=UTC)
    }
    assert {key: (str(o.value), o.unit) for key, o in latest.items()} == {
        "air_quality_index": ("2", "class"),
        "no2": ("52", "µg/m³"),
        "o3": ("10", "µg/m³"),
        "pm10": ("26", "µg/m³"),
        "pm2_5": ("15", "µg/m³"),
    }
    assert latest["air_quality_index"].quality_code == "complete"
    nord = [
        o
        for o in result.observations
        if o.entity.entity_id == "uba_debe902" and o.quantity_id == "air_quality_index"
    ]
    # UBA's "data incomplete" flag is kept, the class itself is not touched
    assert [(str(o.value), o.quality_code) for o in nord] == [
        ("1", "complete"),
        ("1", "incomplete"),
    ]
    pm10 = next(
        o for o in result.observations if o.quantity_id == "pm10" and o.value == Decimal("13.5")
    )
    assert pm10.entity.entity_id == "uba_debe902"
    # stations outside the binding (Mainz) never leak in
    assert {o.entity.city_id for o in result.observations} == {"berlin"}


def mutated(change) -> bytes:  # type: ignore[no-untyped-def]
    document = json.loads(fixture("airquality.json"))
    change(document)
    return json.dumps(document).encode()


def test_silent_stations_and_invalid_values_degrade_the_read() -> None:
    def drop_south_and_break_a_value(document: dict) -> None:  # type: ignore[type-arg]
        del document["data"]["903"]
        document["data"]["902"]["2026-11-23 09:00:00"][1] = 7  # not a published class

    result = provider(mutated(drop_south_and_break_a_value)).read()

    assert result.availability is Availability.DEGRADED
    assert result.error is not None
    assert result.error.message == "1 of 3 stations reported nothing; ignored 1 invalid value(s)"
    assert not any(
        o.quantity_id == "air_quality_index" and o.value == 7 for o in result.observations
    )


def test_old_values_make_the_read_stale() -> None:
    late = datetime(2026, 11, 23, 14, 0, tzinfo=UTC)
    fetch, _ = fetcher(fixture("stations.json"), fixture("airquality.json"))
    result = UbaAirQualityProvider(CONFIG, discovered(), fetcher=fetch, clock=lambda: late).read()
    assert result.freshness is Freshness.STALE


def test_changed_layout_or_outage_is_unavailable() -> None:
    def rename(document: dict) -> None:  # type: ignore[type-arg]
        document["indices"] = {"data": {"station id": ["something else"]}}

    changed = provider(mutated(rename)).read()
    assert changed.availability is Availability.UNAVAILABLE
    assert changed.error is not None
    assert changed.error.code is ProviderErrorCode.INVALID_RESPONSE

    down = provider(TimeoutError()).read()
    assert down.availability is Availability.UNAVAILABLE
    assert down.error is not None and down.error.code is ProviderErrorCode.TIMEOUT


def test_future_hours_are_rejected() -> None:
    early = datetime(2026, 11, 23, 8, 30, tzinfo=UTC)  # before the 10:00 CET row ends
    fetch, _ = fetcher(fixture("stations.json"), fixture("airquality.json"))
    result = UbaAirQualityProvider(CONFIG, discovered(), fetcher=fetch, clock=lambda: early).read()
    assert result.availability is Availability.DEGRADED
    assert all(o.observed_at <= early for o in result.observations)


def test_shared_provider_contract() -> None:
    def drop_south(document: dict) -> None:  # type: ignore[type-arg]
        del document["data"]["903"]

    assert_provider_contract(
        ProviderContractCases(
            city=BERLIN,
            available=provider(fixture("airquality.json")),
            degraded=provider(mutated(drop_south)),
            unavailable=provider(OSError("down")),
        )
    )


def test_cet_timestamps_including_24_00_become_utc() -> None:
    assert parse_cet("2026-11-23 10:00:00") == datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
    assert parse_cet("2026-11-22 24:00:00") == datetime(2026, 11, 22, 23, 0, tzinfo=UTC)
    # UBA stays on CET in summer
    assert parse_cet("2026-07-01 12:00:00") == datetime(2026, 7, 1, 11, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        parse_cet("2026-11-23T10:00:00")


def test_config_rejects_unknown_keys(tmp_path: Path) -> None:
    path = tmp_path / "uba.yaml"
    path.write_text("schema_version: '1'\ncity_id: berlin\nsource_id: x\nradius: 3\n")
    with pytest.raises(UbaConfigurationError):
        load_uba_air_quality_config(path)


def test_fetcher_refuses_other_hosts() -> None:
    with pytest.raises(ValueError):
        fetch_uba_json("https://example.org/airquality/json", 1.0)


def test_fetcher_shares_identical_requests_and_retries_transient_statuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from urllib.error import HTTPError

    from urbanium.providers.uba import air_quality

    answers: list[bytes | int] = [410, 503, 429, b"[]"]
    calls: list[str] = []
    waits: list[float] = []

    def get(url: str, timeout: float) -> bytes:
        calls.append(url)
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise HTTPError(url, answer, "transient", {}, None)  # type: ignore[arg-type]
        return answer

    monkeypatch.setattr(air_quality, "_get", get)
    monkeypatch.setattr(air_quality, "sleep", waits.append)
    monkeypatch.setattr(air_quality, "_shared", {})

    assert fetch_uba_json(STATIONS_URL, 1.0) == b"[]"
    assert fetch_uba_json(STATIONS_URL, 1.0) == b"[]"  # second city: from memory
    assert len(calls) == 4 and waits == list(air_quality.RETRY_DELAYS)

    answers.extend([404])
    with pytest.raises(HTTPError):
        fetch_uba_json(f"{UBA_BASE_URL}/airquality/json?x=1", 1.0)

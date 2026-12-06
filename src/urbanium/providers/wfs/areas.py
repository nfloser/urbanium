"""Reference areas (polygons) from any OGC WFS 2.0 that can answer in GeoJSON.

The binding names the service, the feature type and which properties carry the
identifier and the label. Outlines are requested in EPSG:4326, checked, then
simplified to a stated tolerance so a static client can draw them. Areas
change rarely (a flood area is set by ordinance), so the simplified result is
cached for `cache_days`; the evidence keeps the digest of the response it was
made from.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator
from yaml import YAMLError, safe_load

from urbanium.core.areas import (
    Polygon,
    ReferenceArea,
    ReferenceAreaResult,
    ReferenceAreaStatus,
    position_count,
    simplify_polygons,
)
from urbanium.core.city import CityDefinition, Identifier
from urbanium.core.entity import EntityReference, EvidenceReference
from urbanium.core.provider import ProviderError, ProviderErrorCode

MAX_RESPONSE_BYTES = 30_000_000
FetchBytes = Callable[[str, float], bytes]
Clock = Callable[[], datetime]


class WfsAreaConfigurationError(ValueError):
    """Raised when a WFS area binding cannot be loaded."""


class WfsAreaConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"] = "1"
    city_id: Identifier
    source_id: Identifier
    capability_id: Identifier
    entity_type: Identifier
    endpoint: HttpUrl
    type_name: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_.:-]+$")
    # Property holding a stable identifier; the WFS feature id when omitted.
    id_property: str | None = None
    label_property: str
    # Further properties kept as attributes, in this order.
    attributes: tuple[str, ...] = ()
    max_features: int = Field(default=50, ge=1, le=500)
    simplify_m: float = Field(default=15.0, ge=0, le=500)
    cache_days: int = Field(default=7, ge=0, le=90)

    @field_validator("endpoint")
    @classmethod
    def require_https(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https" or value.query:
            raise ValueError("endpoint must be an https URL without query")
        return value


def load_wfs_area_config(path: Path) -> WfsAreaConfig:
    try:
        raw = safe_load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        raise WfsAreaConfigurationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise WfsAreaConfigurationError(f"{path} must contain a mapping")
    try:
        return WfsAreaConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(error["msg"] for error in exc.errors())
        raise WfsAreaConfigurationError(f"invalid WFS area config {path}: {details}") from exc


def feature_url(config: WfsAreaConfig) -> str:
    query = urlencode(
        {
            "SERVICE": "WFS",
            "VERSION": "2.0.0",
            "REQUEST": "GetFeature",
            "TYPENAMES": config.type_name,
            "OUTPUTFORMAT": "application/json",
            "SRSNAME": "EPSG:4326",
            # One more than allowed, so an over-full layer is noticed rather than cut.
            "COUNT": str(config.max_features + 1),
        }
    )
    return f"{str(config.endpoint).rstrip('/')}?{query}"


class WfsAreaSource:
    """Areas of one WFS feature type that overlap the city's search envelope."""

    def __init__(
        self,
        config: WfsAreaConfig,
        *,
        fetcher: FetchBytes | None = None,
        clock: Clock | None = None,
        cache_dir: Path | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.config = config
        self._fetcher = fetcher or fetch_wfs_json
        self._clock = clock or (lambda: datetime.now(UTC))
        self._cache_dir = cache_dir
        self._timeout = timeout

    @property
    def source_id(self) -> str:
        return self.config.source_id

    @property
    def capability_id(self) -> str:
        return self.config.capability_id

    def load(self, city: CityDefinition) -> ReferenceAreaResult:
        if city.id != self.config.city_id or city.area is None:
            raise ValueError("WFS areas require their own city with a declared area")
        url = feature_url(self.config)
        cached = self._load_cache(url, city)
        if cached is not None:
            return cached
        try:
            payload = self._fetcher(url, self._timeout)
        except TimeoutError:
            return self._unavailable(ProviderErrorCode.TIMEOUT, "WFS areas timed out")
        except (OSError, ValueError) as exc:
            return self._unavailable(
                ProviderErrorCode.UPSTREAM, f"WFS areas unavailable ({_reason(exc)})"
            )
        retrieved_at = self._clock()
        try:
            features = _features(payload)
        except (UnicodeError, ValueError):
            return self._unavailable(
                ProviderErrorCode.INVALID_RESPONSE, "WFS answer is not GeoJSON"
            )
        if len(features) > self.config.max_features:
            return self._unavailable(
                ProviderErrorCode.INVALID_RESPONSE,
                f"WFS layer has more than {self.config.max_features} features",
            )
        digest = sha256(payload).hexdigest()[:16]
        envelope = city.area.search_envelope
        areas: list[ReferenceArea] = []
        for index, feature in enumerate(features):
            area = self._area(feature, index, digest, retrieved_at)
            if area is None:
                continue
            west, south, east, north = _bounds(area.polygons)
            if (
                east < envelope.west
                or west > envelope.east
                or north < envelope.south
                or south > envelope.north
            ):
                continue
            areas.append(area)
        if features and not areas:
            return self._unavailable(
                ProviderErrorCode.INVALID_RESPONSE, "no usable area outline in the WFS answer"
            )
        result = ReferenceAreaResult(
            city_id=city.id,
            source_id=self.source_id,
            capability_id=self.capability_id,
            status=ReferenceAreaStatus.AVAILABLE,
            areas=tuple(sorted(areas, key=lambda item: item.entity.entity_id)),
            retrieved_at=retrieved_at,
        )
        self._store_cache(url, result)
        return result

    def _area(
        self, feature: dict[str, object], index: int, digest: str, retrieved_at: datetime
    ) -> ReferenceArea | None:
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            return None
        label = properties.get(self.config.label_property)
        if not isinstance(label, str) or not label.strip():
            return None
        raw_id = (
            properties.get(self.config.id_property)
            if self.config.id_property
            else feature.get("id")
        )
        if not isinstance(raw_id, str | int) or isinstance(raw_id, bool) or not str(raw_id).strip():
            return None
        polygons = _polygons(feature.get("geometry"))
        if not polygons:
            return None
        simple = simplify_polygons(polygons, self.config.simplify_m)
        if not simple:
            return None
        attributes: dict[str, str | int | float | bool] = {}
        for name in self.config.attributes:
            value = properties.get(name)
            if isinstance(value, str | int | float | bool) and value != "":
                attributes[name] = value.strip()[:300] if isinstance(value, str) else value
        attributes["outline_positions"] = position_count(simple)
        attributes["simplified_m"] = self.config.simplify_m
        record = str(raw_id).strip()
        return ReferenceArea(
            entity=EntityReference(
                city_id=self.config.city_id,
                entity_type=self.config.entity_type,
                entity_id=_slug(f"{self.source_id}_{record}"),
            ),
            label=" ".join(label.split()),
            polygons=simple,
            attributes=attributes,
            evidence=(
                EvidenceReference(
                    city_id=self.config.city_id,
                    source_id=self.source_id,
                    record_id=f"{self.config.type_name}:{record}:{digest}",
                    retrieved_at=retrieved_at,
                ),
            ),
        )

    def _cache_file(self) -> Path | None:
        return self._cache_dir / f"wfs-areas-{self.source_id}.json" if self._cache_dir else None

    def _load_cache(self, url: str, city: CityDefinition) -> ReferenceAreaResult | None:
        path = self._cache_file()
        if path is None or not path.is_file() or self.config.cache_days == 0:
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            if document.get("url") != url:
                return None
            result = ReferenceAreaResult.model_validate(document["result"])
        except (OSError, KeyError, TypeError, ValueError):
            return None
        age = self._clock() - (result.retrieved_at or datetime.min.replace(tzinfo=UTC))
        if result.city_id != city.id or not timedelta(0) <= age <= timedelta(
            days=self.config.cache_days
        ):
            return None
        return result

    def _store_cache(self, url: str, result: ReferenceAreaResult) -> None:
        path = self._cache_file()
        if path is None or self.config.cache_days == 0:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"url": url, "result": result.model_dump(mode="json")}), encoding="utf-8"
            )
        except OSError:
            return

    def _unavailable(self, code: ProviderErrorCode, message: str) -> ReferenceAreaResult:
        return ReferenceAreaResult(
            city_id=self.config.city_id,
            source_id=self.source_id,
            capability_id=self.capability_id,
            status=ReferenceAreaStatus.UNAVAILABLE,
            error=ProviderError(code=code, message=message),
        )


def _features(payload: bytes) -> list[dict[str, object]]:
    document = json.loads(payload)
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise ValueError("not a GeoJSON feature collection")
    return [item for item in document["features"] if isinstance(item, dict)]


def _polygons(geometry: object) -> list[Polygon]:
    """Polygon or MultiPolygon rings as (longitude, latitude), whatever axis order was sent.

    Like the DWD adapter, the order is read from the value ranges of the whole
    geometry, which works for Central Europe; anything ambiguous is dropped.
    """

    if not isinstance(geometry, dict):
        return []
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    if kind == "Polygon":
        raw = [coordinates]
    elif kind == "MultiPolygon" and isinstance(coordinates, list):
        raw = coordinates
    else:
        return []
    polygons: list[Polygon] = []
    for polygon in raw:
        if not isinstance(polygon, list):
            return []
        rings: Polygon = []
        for ring in polygon:
            if not isinstance(ring, list):
                return []
            positions = []
            for position in ring:
                if not (
                    isinstance(position, list)
                    and len(position) >= 2
                    and all(
                        isinstance(v, int | float) and not isinstance(v, bool) for v in position[:2]
                    )
                ):
                    return []
                positions.append((float(position[0]), float(position[1])))
            if len(positions) >= 4:
                if positions[0] != positions[-1]:
                    positions.append(positions[0])
                rings.append(positions)
        if rings:
            polygons.append(rings)
    every = [p for polygon in polygons for ring in polygon for p in ring]
    if not every:
        return []
    if all(5 <= x <= 16 and 47 <= y <= 56 for x, y in every):
        return polygons
    if all(47 <= x <= 56 and 5 <= y <= 16 for x, y in every):
        return [[[(y, x) for x, y in ring] for ring in polygon] for polygon in polygons]
    return []


def _bounds(polygons: list[Polygon]) -> tuple[float, float, float, float]:
    xs = [x for polygon in polygons for ring in polygon for x, _ in ring]
    ys = [y for polygon in polygons for ring in polygon for _, y in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _slug(text: str) -> str:
    out = "".join(
        ch if ch.isascii() and (ch.isalnum() or ch == "_") else "_" for ch in text.lower()
    )
    return "_".join(part for part in out.split("_") if part)


def _reason(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if isinstance(code, int) else type(exc).__name__


def fetch_wfs_json(url: str, timeout: float) -> bytes:
    """Bounded GET of a WFS GetFeature answer; the URL comes from a verified city binding."""

    if not url.startswith("https://"):
        raise ValueError("WFS services are fetched over HTTPS only")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "urbanium"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - configured service URL
        payload = cast(bytes, response.read(MAX_RESPONSE_BYTES + 1))
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("WFS answer exceeds size limit")
    return payload

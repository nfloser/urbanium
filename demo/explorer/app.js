/* Urbanium Twin Explorer: a static client for urbanium.twin-snapshot/1. */
"use strict";

const SNAPSHOT_SCHEMA = "urbanium.twin-snapshot/1";
const INDEX_SCHEMA = "urbanium.twin-index/1";
const DATA = "data/";

const QUANTITY = {
  air_temperature: { label: "Air temperature", unit: "°C", short: "°" },
  water_level: { label: "Water level", unit: "cm", short: " cm" },
  groundwater_level: { label: "Groundwater level", unit: "m above sea level (NHN)", short: " m NHN" },
  depth_to_groundwater: { label: "Depth to groundwater below ground", unit: "m", short: " m" },
  alert_mentions: { label: "Named in service alerts", unit: "", short: "" },
  air_quality_index: { label: "UBA air quality index", unit: "", short: "" },
  no2: { label: "Nitrogen dioxide (NO₂)", unit: "µg/m³", short: " µg/m³" },
  pm10: { label: "Particulate matter PM10", unit: "µg/m³", short: " µg/m³" },
  pm2_5: { label: "Particulate matter PM2.5", unit: "µg/m³", short: " µg/m³" },
  o3: { label: "Ozone (O₃)", unit: "µg/m³", short: " µg/m³" },
  so2: { label: "Sulphur dioxide (SO₂)", unit: "µg/m³", short: " µg/m³" },
  median_departure_delay: { label: "Median departure delay", unit: "min", short: " min" },
  departures: { label: "Departures with a published delay", unit: "", short: "" },
  max_departure_delay: { label: "Largest delay", unit: "min", short: " min" },
  late_departure_share: { label: "Share at least 5 minutes late", unit: "%", short: " %" },
  warning_level: { label: "Highest active DWD warning level", unit: "", short: "" },
  precipitation: { label: "Precipitation in 10 minutes", unit: "mm", short: " mm" },
  bikes_available: { label: "Bikes available", unit: "bikes", short: "" },
  docks_available: { label: "Free docks", unit: "", short: "" },
  not_renting: { label: "Rental suspended at this station", unit: "", short: "" },
  active_warnings: { label: "Active warnings", unit: "", short: "" },
  taxis_available: { label: "Available taxis in this cell", unit: "taxis", short: "" },
  psi_24h: { label: "Pollutant Standards Index, 24 hours (NEA)", unit: "PSI", short: "" },
  pm2_5_24h: { label: "PM2.5, 24-hour mean", unit: "µg/m³", short: " µg/m³" },
  pm10_24h: { label: "PM10, 24-hour mean", unit: "µg/m³", short: " µg/m³" },
  no2_1h_max: { label: "NO₂, highest 1-hour value", unit: "µg/m³", short: " µg/m³" },
  o3_8h_max: { label: "O₃, highest 8-hour mean", unit: "µg/m³", short: " µg/m³" },
  so2_24h: { label: "SO₂, 24-hour mean", unit: "µg/m³", short: " µg/m³" },
  co_8h_max: { label: "CO, highest 8-hour mean", unit: "mg/m³", short: " mg/m³" },
  expected_warnings: { label: "Pre-announcements", unit: "", short: "" },
};
/* DWD's four warning levels; 0 = no active warning. Colours are Urbanium's own. */
const WARN_LEVEL = ["no warning", "weather warning", "marked weather", "severe weather warning", "extreme weather"];
const WARN_COLOR = ["#9aa4ad", "#e8c33a", "#e48a2a", "#c8312b", "#7d1f6e"];
/* Delay scale in minutes: on time, slightly late, late. */
const DELAY_RAMP = [[0, [43, 156, 110]], [2, [227, 181, 59]], [5, [217, 101, 59]], [10, [156, 43, 69]]];
/* UBA's five index classes, 0 = very good. The colours are Urbanium's own sequential scale. */
const AIR_CLASS = ["very good", "good", "moderate", "poor", "very poor"];
const AIR_COLOR = ["#2b9c6e", "#8cc152", "#e3b53b", "#d9653b", "#9c2b45"];
/* NEA's PSI bands: good, moderate, unhealthy, very unhealthy, hazardous. */
const PSI_BANDS = [[50, "good", "#2b9c6e"], [100, "moderate", "#e3b53b"], [200, "unhealthy", "#d9653b"], [300, "very unhealthy", "#9c2b45"], [Infinity, "hazardous", "#5b1a3a"]];
function psiBand(value) {
  return PSI_BANDS.find(([limit]) => Number(value) <= limit) || PSI_BANDS[PSI_BANDS.length - 1];
}
const LAYER_LABEL = {
  air_temperature: "Air temperature",
  water_level: "Water level",
  alert_mentions: "Stops in service alerts",
  air_quality_index: "Air quality",
  median_departure_delay: "Delays at stations",
  warning_level: "Weather warnings",
  precipitation: "Precipitation",
  bikes_available: "Bike sharing",
  taxis_available: "Available taxis",
  groundwater_level: "Groundwater",
  psi_24h: "Air quality by region (PSI)",
};
const CAPABILITY = {
  weather: "Weather",
  river_level: "Water level",
  groundwater_level: "Groundwater",
  realtime_transport: "Public transport in real time",
  air_quality: "Air quality",
  transit_delays: "Public transport delays",
  weather_warnings: "Weather warnings",
  precipitation: "Precipitation",
  bike_sharing: "Bike sharing",
  flood_areas: "Flood areas",
  taxi_availability: "Taxi availability",
  regional_air_quality: "Air quality by region",
  open_data_catalog: "Open data catalogue",
};
const ENTITY_KIND = {
  weather_station: "Weather station",
  river_gauge: "River gauge",
  transport_stop: "Stop named in a service alert",
  air_quality_station: "Air quality station",
  transit_station: "Station with current departures",
  warn_cell: "DWD warning area",
  rain_gauge: "Rain gauge",
  bike_station: "Bike sharing station",
  water_body: "Water body",
  flood_area: "Designated flood area",
  taxi_cell: "Grid cell with available taxis",
  groundwater_well: "Groundwater well",
  air_quality_region: "NEA air quality region, drawn at NEA's label location",
  discovery_area: "Search area",
};
const SUPPORT = {
  configured: "configured",
  candidate: "under review",
  unknown: "unclear",
  unavailable: "not available",
};
const AVAILABILITY = { available: "delivers data", degraded: "delivers partly", unavailable: "delivers no data" };
const FRESHNESS = { fresh: "current", stale: "stale", no_data: "no data", last_known: "last known" };
const PREDICATE = {
  located_in: "lies in the search area",
  located_near: "lies in the surroundings of",
  on_water_body: "measures on",
  nearest_weather_station: "nearest weather station",
  in_reference_area: "lies in",
  near_reference_area: "lies at the edge of",
};
const INVERSE = {
  located_in: "contains",
  located_near: "has in its surroundings",
  on_water_body: "measured by gauge",
  nearest_weather_station: "nearest gauge to it",
  in_reference_area: "contains",
  near_reference_area: "has at its edge",
};
const ATTRIBUTE = {
  station_id: "Station id",
  elevation_m: "Elevation",
  state: "State",
  inventory_until: "In the inventory until",
  uuid: "PEGELONLINE-UUID",
  number: "Gauge number",
  water: "Water body",
  agency: "Responsible office",
  river_km: "River kilometre",
  gauge_zero_m: "Gauge zero",
  stop_id: "Stop id",
  alert_count: "Number of alerts",
  alert_ids: "Alert ids",
  alert_text: "Alert",
  mnw_cm: "Mean low water (MNW)",
  mw_cm: "Mean water (MW)",
  mhw_cm: "Mean high water (MHW)",
  station_code: "Station code",
  city: "Place",
  network: "Network",
  setting: "Setting",
  station_type: "Station type",
  street: "Address",
  operator: "Operator",
  capacity: "Docks in total",
  warncell_id: "Warn cell id",
  region: "Region",
  cell: "Cell",
  cell_km: "Cell size (km)",
  position: "Map position",
  warning_events: "Active warnings",
  warning_text: "Headline",
  warning_until: "Valid until",
  expected_events: "Pre-announcements",
};
const PROBLEM = {
  insufficient_aligned_stations: "Too few stations share a measurement time. A fair comparison needs at least three.",
  weather_unavailable: "The weather source delivered no data in this run.",
  river_level_unavailable: "The gauge source delivered no data in this run.",
  trend_not_determinable: "Some gauges have no value from about six hours ago.",
  source_degraded: "The source delivered only in part.",
  mixed_units: "The values come in different units.",
  realtime_transport_unavailable: "The public transport feed delivered no data in this run.",
  precipitation_unavailable: "DWD precipitation data did not arrive in this run.",
  no_complete_hour: "No rain gauge delivered all six 10-minute values of the hour.",
  air_quality_unavailable: "The air data of the German Environment Agency did not arrive in this run.",
  no_index: "No station delivered an index in this run.",
  flood_areas_unavailable: "The flood area outlines did not arrive in this run.",
  weather_warnings_unavailable: "DWD warnings did not arrive in this run; only measured rain counts.",
  no_characteristic_values: "No gauge in this city has published long-term values MNW, MW and MHW.",
};
const LEVEL_CLASS = {
  above_mhw: "above mean high water (MHW)",
  mw_to_mhw: "between mean water and mean high water",
  mnw_to_mw: "between mean low water and mean water",
  below_mnw: "below mean low water (MNW)",
  no_reference: "without published reference values",
};
const TREND = { rising: "rising", falling: "falling", steady: "steady", unknown: "no reference value" };
const TREND_ARROW = { rising: "▲", falling: "▼", steady: "▶", unknown: "" };

const state = {
  index: null,
  twin: null,
  cityId: null,
  view: "map",
  selected: null,
  chartRange: "day",
  hidden: new Set(),
  map: null,
  basemap: null,
  markers: new Map(),
  overlays: null,
  canvas: null,
  wms: new Map(),
  // Published map overlays are off until asked for.
  shown: new Set(),
};

/* Helpers ---------------------------------------------------------- */

function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function svg(tag, attrs, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function esc(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function num(value, digits) {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return n.toLocaleString("en-GB", digits === undefined ? { maximumFractionDigits: 2 } : { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function signed(value) {
  const n = Number(value);
  return (n > 0 ? "+" : n < 0 ? "−" : "±") + num(Math.abs(n));
}

function timeFormat(options) {
  const zone = state.twin ? state.twin.city.timezone : "Europe/Berlin";
  return new Intl.DateTimeFormat("en-GB", { timeZone: zone, ...options });
}
const clock = (iso) => timeFormat({ hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
const dateTime = (iso) => timeFormat({ day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

function valueText(entity, withUnit = true) {
  if (!entity.latest) return "–";
  if (entity.latest.quantity_id === "bikes_available") {
    const n = Number(entity.latest.value);
    return withUnit ? `${n} ${n === 1 ? "bike" : "bikes"}` : String(n);
  }
  if (entity.latest.quantity_id === "warning_level") {
    const level = Number(entity.latest.value);
    return level && entity.attributes.warning_events ? entity.attributes.warning_events : WARN_LEVEL[level] || String(level);
  }
  if (entity.latest.quantity_id === "median_departure_delay") {
    const n = Number(entity.latest.value);
    return (n > 0 ? "+" : "") + num(n, 1) + (withUnit ? " min" : "");
  }
  if (entity.latest.quantity_id === "air_quality_index") return AIR_CLASS[Number(entity.latest.value)] || String(entity.latest.value);
  if (entity.latest.quantity_id === "psi_24h") return withUnit ? `PSI ${num(entity.latest.value, 0)} (${psiBand(entity.latest.value)[1]})` : num(entity.latest.value, 0);
  if (entity.latest.quantity_id === "alert_mentions") {
    const n = Number(entity.latest.value);
    return withUnit ? `${n} ${n === 1 ? "alert" : "alerts"}` : String(n);
  }
  const q = QUANTITY[entity.latest.quantity_id];
  if (entity.latest.quantity_id === "groundwater_level") return num(entity.latest.value, 2) + (withUnit ? q.short : "");
  const digits = entity.latest.quantity_id === "air_temperature" ? 1 : entity.latest.quantity_id === "precipitation" ? 1 : 0;
  const text = num(entity.latest.value, digits);
  return withUnit && q ? text + q.short : text;
}

/* The source's classes of a groundwater reading, from dry to wet (`level_class`). */
const GW_CLASS = ["extremely_low", "very_low", "low", "normal", "high", "very_high", "extremely_high"];
const GW_CLASS_EN = ["extremely low", "very low", "low", "normal", "high", "very high", "extremely high"];
const GW_COLOR = ["#7a3b0f", "#b5651d", "#dba86b", "#c9d3c4", "#7fb3d5", "#2e78b7", "#173f7a"];
function groundwaterClass(entity) {
  const i = GW_CLASS.indexOf(entity.attributes.level_class);
  return i < 0 ? null : i;
}

/* Diverging temperature scale, fixed so cities stay comparable. */
const RAMP = [[-10, [44, 95, 138]], [0, [91, 155, 200]], [10, [233, 228, 207]], [20, [224, 138, 74]], [30, [178, 58, 42]]];
function tempColor(value) {
  const v = Math.max(-10, Math.min(30, Number(value)));
  for (let i = 1; i < RAMP.length; i++) {
    const [x1, c1] = RAMP[i];
    const [x0, c0] = RAMP[i - 1];
    if (v <= x1) {
      const t = (v - x0) / (x1 - x0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * t)).join(",")})`;
    }
  }
  return "rgb(178,58,42)";
}

function delayColor(value) {
  const v = Math.max(0, Math.min(10, Number(value)));
  for (let i = 1; i < DELAY_RAMP.length; i++) {
    const [x1, c1] = DELAY_RAMP[i];
    const [x0, c0] = DELAY_RAMP[i - 1];
    if (v <= x1) {
      const t = (v - x0) / (x1 - x0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * t)).join(",")})`;
    }
  }
  return "rgb(156,43,69)";
}

function airColor(value) {
  return AIR_COLOR[Number(value)] || "#9aa4ad";
}

/* Pollutant values reported with the index, e.g. "NO₂ 46 · PM10 24 µg/m³". */
function companionText(entity) {
  const order = ["no2", "pm10", "pm2_5", "o3", "so2"];
  const short = { no2: "NO₂", pm10: "PM10", pm2_5: "PM2.5", o3: "O₃", so2: "SO₂" };
  const items = (entity.companions || []).filter((c) => order.includes(c.quantity_id)).sort((a, b) => order.indexOf(a.quantity_id) - order.indexOf(b.quantity_id));
  return items.length ? items.map((c) => `${short[c.quantity_id]} ${num(c.value, 0)}`).join(" · ") + " µg/m³" : "";
}

function entityById(id) {
  return state.twin.entities.find((e) => e.id === id) || null;
}

function agent(id) {
  return state.twin.agents.find((a) => a.component_id === id) || null;
}

function payload(run) {
  return run && run.run && run.run.outputs.length ? run.run.outputs[0].payload : null;
}

function trendFor(entityId) {
  const out = payload(agent("water_level_trend"));
  return out ? out.gauges.find((g) => g.entity === entityId) || null : null;
}

function levelClassFor(entityId) {
  const out = payload(agent("water_level_class"));
  return out ? out.gauges.find((g) => g.entity === entityId) || null : null;
}

function sourceOf(sourceId) {
  return state.twin.city.sources.find((s) => s.id === sourceId) || null;
}

/* Loading ---------------------------------------------------------- */

async function fetchJson(path) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

function showNotice(text, kind) {
  const notice = document.getElementById("notice");
  notice.textContent = text;
  notice.className = "notice" + (kind ? " " + kind : "");
  notice.hidden = !text;
}

async function start() {
  bindViewButtons();
  try {
    state.index = await fetchJson(DATA + "index.json");
  } catch (error) {
    showNotice("The twin data is missing. Build it locally with: urbanium-twin build --out demo/explorer/data", "error");
    return;
  }
  if (state.index.schema_id !== INDEX_SCHEMA || !state.index.cities.length) {
    showNotice("The twin data has an unknown format or contains no city.", "error");
    return;
  }
  if (state.index.data_mode === "synthetic") {
    showNotice("Example data: these values are made up and only show how the explorer works. They are not real measurements.");
  } else if (state.index.data_mode === "replay") {
    showNotice("Recording: real measurements, but not live. See the time stamp top right.");
  }
  renderCitySwitch();
  const params = new URLSearchParams(location.search);
  const wanted = params.get("city");
  const first = state.index.cities.find((c) => c.id === wanted) || state.index.cities.find((c) => c.id === "berlin") || state.index.cities[0];
  const view = params.get("view");
  if (["map", "graph", "compare"].includes(view)) state.view = view;
  await loadCity(first.id);
}

async function loadCity(cityId) {
  let twin;
  try {
    twin = await fetchJson(DATA + encodeURIComponent(cityId) + ".json");
  } catch (error) {
    showNotice(`The data for this city could not be loaded (${error.message}).`, "error");
    return;
  }
  if (twin.schema_id !== SNAPSHOT_SCHEMA) {
    showNotice("The snapshot of this city has an unknown format.", "error");
    return;
  }
  state.twin = twin;
  state.cityId = cityId;
  state.selected = null;
  const citySelect = document.getElementById("city-select");
  if (citySelect) citySelect.value = cityId;
  syncUrl();
  document.title = `${twin.city.name}: Urbanium Twin Explorer`;
  document.getElementById("stamp").textContent = `As of ${timeFormat({ day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(twin.generated_at))}`;
  document.getElementById("turtle-link").href = DATA + encodeURIComponent(cityId) + ".ttl";
  renderLayers();
  renderInsights();
  renderCredits();
  renderDetail();
  setView(state.view, { force: true });
}

function syncUrl() {
  const params = new URLSearchParams();
  params.set("city", state.cityId);
  if (state.view !== "map") params.set("view", state.view);
  history.replaceState(null, "", "?" + params.toString());
}

/* Header ----------------------------------------------------------- */

/* One select for any number of cities, grouped by country. */
const COUNTRY = { DE: "Germany", SG: "Singapore", US: "United States", GB: "United Kingdom" };
function renderCitySwitch() {
  const nav = document.getElementById("cities");
  const byCountry = new Map();
  for (const city of state.index.cities) {
    const code = city.country_code || "";
    if (!byCountry.has(code)) byCountry.set(code, []);
    byCountry.get(code).push(city);
  }
  const select = h(
    "select",
    { id: "city-select", "aria-label": "City", onchange: (e) => loadCity(e.target.value) },
    [...byCountry.entries()].map(([code, cities]) =>
      h("optgroup", { label: COUNTRY[code] || code || "Other" }, cities.map((city) => h("option", { value: city.id }, city.name))),
    ),
  );
  nav.replaceChildren(select);
}

function bindViewButtons() {
  for (const button of document.querySelectorAll(".views button")) {
    button.addEventListener("click", () => setView(button.dataset.view));
  }
}

function setView(view, { force = false } = {}) {
  if (!force && view === state.view) return;
  state.view = view;
  for (const button of document.querySelectorAll(".views button")) {
    button.setAttribute("aria-pressed", String(button.dataset.view === view));
  }
  for (const name of ["map", "graph", "compare"]) {
    document.getElementById("view-" + name).hidden = name !== view;
  }
  if (state.twin) syncUrl();
  if (view === "map") renderMap();
  if (view === "graph") renderGraph();
  if (view === "compare") renderCompare();
}

/* Rail ------------------------------------------------------------- */

function renderLayers() {
  const list = document.getElementById("layers");
  const items = state.twin.layers.map((layer) => {
    const q = { label: LAYER_LABEL[layer.quantity_id] || layer.quantity_id };
    const source = sourceOf(layer.source_id);
    // Per source: a capability can have several (Berlin's water levels come from two).
    const ofLayer = (e) => e.capability_id === layer.capability_id && e.source_id === layer.source_id;
    const withData = state.twin.entities.filter((e) => ofLayer(e) && e.latest).length;
    let meta = layer.discovery_status === "unavailable"
      ? "Discovery failed"
      : layer.capability_id === "realtime_transport"
        ? transitMeta(layer)
        : layer.capability_id === "bike_sharing"
          ? bikeMeta(layer)
        : layer.capability_id === "taxi_availability"
          ? taxiMeta(layer)
        : layer.capability_id === "transit_delays"
          ? delayMeta(layer)
          : layer.capability_id === "weather_warnings"
            ? warnMeta(layer)
        : layer.entity_count === 0
          ? "No measuring sites found in the search area"
          : `${layer.entity_count} measuring sites found, ${withData} with values`;
    const ring = state.twin.entities.filter((e) => ofLayer(e) && e.in_surroundings).length;
    if (ring) meta += `, ${ring} of them in the surroundings`;
    if (layer.carried_over) {
      meta += `. ${layer.carried_over} values are last known values (oldest from ${dateTime(layer.carried_over_from)}) because the source delivered nothing this time`;
    }
    const age = sourceAge(layer);
    if (age) meta += `. ${age}`;
    const problem = layer.availability !== "available" || Boolean(age);
    return h(
      "li",
      { class: "layer" },
      h(
        "label",
        {},
        h("input", { type: "checkbox", checked: !state.hidden.has(layer.capability_id), onchange: (e) => toggleLayer(layer.capability_id, e.target.checked) }),
        h("span", { class: "layer-name" }, h("span", { class: "swatch " + ({ regional_air_quality: "air", taxi_availability: "taxi", river_level: "gauge", realtime_transport: "transit", air_quality: "air", transit_delays: "delay", weather_warnings: "warn", precipitation: "rain", bike_sharing: "bike", groundwater_level: "groundwater" }[layer.capability_id] || "temp") }), q.label),
        h("span", { class: "layer-meta" }, `${source ? source.provider : layer.source_id}`),
        h("span", { class: "layer-meta" + (problem ? " problem" : "") }, meta + (problem && layer.error ? `. ${layerNote(layer)}` : "")),
      ),
    );
  });
  for (const layer of state.twin.area_layers || []) {
    const source = sourceOf(layer.source_id);
    const meta = layer.availability === "available"
      ? `${layer.area_count} ${layer.area_count === 1 ? "area" : "areas"}, simplified outline; the ordinance map is the legal boundary`
      : layer.carried_over
        ? `Source not reachable this time; ${layer.carried_over} outlines from an earlier build`
        : "Source not reachable this time";
    items.push(
      h(
        "li",
        { class: "layer" },
        h(
          "label",
          {},
          h("input", { type: "checkbox", checked: !state.hidden.has(layer.capability_id), onchange: (e) => toggleLayer(layer.capability_id, e.target.checked) }),
          h("span", { class: "layer-name" }, h("span", { class: "swatch area" }), CAPABILITY[layer.capability_id] || layer.capability_id),
          h("span", { class: "layer-meta" }, source ? source.provider : layer.source_id),
          h("span", { class: "layer-meta" + (layer.availability === "available" ? "" : " problem") }, meta),
        ),
      ),
    );
  }
  for (const overlay of state.twin.overlays || []) {
    const key = "overlay:" + overlay.id;
    items.push(
      h(
        "li",
        { class: "layer" },
        h(
          "label",
          {},
          h("input", { type: "checkbox", "data-overlay": key, checked: state.shown.has(key), onchange: (e) => toggleOverlay(key, e.target.checked) }),
          h("span", { class: "layer-name" }, h("span", { class: "swatch hazard" }), overlay.title),
          h("span", { class: "layer-meta" }, overlay.attribution),
          state.shown.has(key) && overlay.description ? h("span", { class: "layer-meta" }, `The source's own map, for context only: ${overlay.description}`) : null,
        ),
      ),
    );
  }
  items.push(
    h(
      "li",
      { class: "layer" },
      h(
        "label",
        {},
        h("input", { type: "checkbox", checked: !state.hidden.has("relations"), onchange: (e) => toggleLayer("relations", e.target.checked) }),
        h("span", { class: "layer-name" }, h("span", { class: "swatch rel" }), "Relationships"),
        h("span", { class: "layer-meta" }, "Gauge to nearest weather station, derived"),
      ),
    ),
  );
  list.replaceChildren(...items);
}

/* Says how old the source's newest value is when the layer is stale, e.g. a feed frozen for days. */
function sourceAge(layer) {
  if (layer.freshness !== "stale" || !layer.newest_observation_at) return "";
  const minutes = Math.round((new Date(state.twin.generated_at) - new Date(layer.newest_observation_at)) / 60000);
  const span = minutes >= 2880 ? `${Math.round(minutes / 1440)} days` : minutes >= 120 ? `${Math.round(minutes / 60)} hours` : `${minutes} minutes`;
  return `Stale: the source's newest value is from ${dateTime(layer.newest_observation_at)}, ${span} ago`;
}

function bikeMeta(layer) {
  const s = layer.summary || {};
  if (s.stations_in_area === undefined) return `${layer.entity_count} stations`;
  const shown = Number(s.stations_shown);
  const total = Number(s.stations_in_area);
  return `${shown < total ? `The ${shown} stations nearest the centre of ${total} in the search area` : `${total} stations in the search area`}, with ${s.bikes_at_shown_stations} bikes available`;
}

function taxiMeta(layer) {
  const s = layer.summary || {};
  if (s.points_in_area === undefined) return `${layer.entity_count} cells`;
  const stated = s.total_stated_by_source !== undefined ? ` (the source counts ${s.total_stated_by_source})` : "";
  return `${s.points_in_area} available taxis in ${s.cells_with_points} cells of 2 km${stated}; only counts per cell are kept`;
}

function warnMeta(layer) {
  const s = layer.summary || {};
  const cells = Number(s.cells_in_area ?? layer.entity_count);
  const warned = Number(s.cells_with_active_warning || 0);
  if (!cells) return "No DWD warning area covers the search area";
  return `${cells} DWD ${cells === 1 ? "warning area" : "warning areas"}, ${warned ? `${warned} with an active warning` : "currently without an active warning"}`;
}

function delayMeta(layer) {
  const s = layer.summary || {};
  const total = s.stations_with_departures;
  const parts = [
    layer.entity_count
      ? `The ${layer.entity_count} stations with the largest median delay${total !== undefined ? ` of ${total} with departures` : ""} in the next 30 minutes`
      : "No station with enough departures with a published delay",
  ];
  if (s.network_median_delay !== undefined) parts.push(`across the area median ${num(s.network_median_delay, 1)} min, ${num(s.network_late_share)} % at least 5 minutes late`);
  const canceled = Number(s.canceled_trips || 0);
  if (canceled) parts.push(`${canceled} ${canceled === 1 ? "trip" : "trips"} reported as cancelled in the feed`);
  return parts.join("; ");
}

function transitMeta(layer) {
  const alerts = layer.summary ? layer.summary.active_service_alerts : undefined;
  if (layer.entity_count === 0) {
    return alerts !== undefined
      ? `The feed currently carries ${alerts} alerts; none names a stop in the search area (they refer to lines or trips, for example)`
      : "No stop in the search area is currently named in an alert";
  }
  return `${layer.entity_count} stops in the search area named in current alerts${alerts !== undefined ? ` (${alerts} alerts in the feed)` : ""}`;
}

/* Plural nouns for what a problem counts, keyed by the problem's subject. */
const SUBJECT = {
  river_gauge: "gauges",
  rain_gauge: "rain gauges",
  weather_station: "weather stations",
  air_quality_station: "air quality stations",
  air_quality_region: "regions",
  bike_station: "bike stations",
  station: "stations",
  groundwater_well: "wells",
  warn_cell: "warning areas",
};
/* Why an adapter left sites out, keyed by the problem's subject. */
const SKIP_REASON = {
  no_gauge_zero: "the source publishes no gauge zero, so heights above sea level cannot be turned into a water level",
  no_master_data: "their master data could not be read",
  no_position: "the source gives no usable position",
  over_limit: "more gauges than the configured limit",
};
/* Each machine-readable problem in plain language; unknown kinds fall back to the source's text. */
const PROBLEM_NOTE = {
  entities_silent: (p) => `${p.count} of ${p.total} ${SUBJECT[p.subject] || "sites"} delivered no values this time`,
  entities_unreadable: (p) => `${p.count} ${SUBJECT[p.subject] || "sites"} could not be read`,
  entities_skipped: (p) => `${p.count} ${p.total ? `of ${p.total} ` : ""}gauges left out: ${SKIP_REASON[p.subject] || "the source does not describe them fully"}`,
  invalid_values: (p) => `${p.count} unusable ${p.subject === "warning" ? "warning(s)" : p.subject === "delay" ? "delay value(s)" : "value(s)"} skipped`,
  values_dropped: (p) => `${p.count} value(s) left out because the source marked them as ${p.subject === "rejected_by_quality_control" ? "failing its quality control" : "missing or faulty"}`,
  references_unresolved: (p) => `${p.count} of ${p.total} ${p.subject === "alert_stop_id" ? "stop ids named in alerts" : "stop ids with departures"} are missing from the timetable data and ${p.subject === "alert_stop_id" ? "do not appear on the map" : "are not counted"}`,
  receipt_time_used: () => "The feed carries no time stamp; the time it was received is used instead",
  no_published_delay: (p) => `The feed publishes no delay for the next 30 minutes (${p.figures.departures_without_delay} departures without one); that does not mean everything is on time. The feed carries ${p.figures.trip_updates} trip updates and is ${p.figures.feed_age_minutes} minutes old`,
};

function layerNote(layer) {
  const problems = layer.problems || [];
  if (!problems.length) return sourceNote(layer.error);
  return problems.map((p) => (PROBLEM_NOTE[p.kind] ? PROBLEM_NOTE[p.kind](p) : `Note from the source: ${p.message}`)).join(". ");
}

/* Older snapshots carry only the message; known phrasings are explained, anything else is shown as sent. */
function sourceNote(message) {
  const unresolved = /(\d+) of (\d+) alert stop ids are not in the static GTFS inventory/.exec(message);
  if (unresolved) return `${unresolved[1]} of ${unresolved[2]} stop ids named in alerts are missing from the timetable data and do not appear on the map`;
  const gauges = /(\d+) of (\d+) gauges returned no water levels/.exec(message);
  if (gauges) return `${gauges[1]} of ${gauges[2]} gauges delivered no values this time`;
  const cellsFailed = /(\d+) warn cell\(s\) could not be read/.exec(message);
  if (cellsFailed) return `${cellsFailed[1]} warning areas could not be read`;
  const incomplete = /ignored (\d+) incomplete warning\(s\)/.exec(message);
  if (incomplete) return `${incomplete[1]} warning(s) without a usable level skipped`;
  const noStatus = /(\d+) of (\d+) stations have no status/.exec(message);
  if (noStatus) return `${noStatus[1]} of ${noStatus[2]} stations without a current status`;
  const unknownStops = /(\d+) of (\d+) stop ids with departures are not in the static GTFS/.exec(message);
  if (unknownStops) return `${unknownStops[1]} of ${unknownStops[2]} stop ids with departures are missing from the timetable data and are not counted`;
  const noDelay = /no published departure delay in the window \((\d+) departures without delay(?:; (\d+) trip updates with (\d+) timed stop events; feed (\d+) min old)?\)/.exec(message);
  if (noDelay) {
    const detail = noDelay[2] !== undefined ? ` The feed carries ${noDelay[2]} trip updates and is ${noDelay[4]} minutes old.` : "";
    return `The feed publishes no delay for the next 30 minutes (${noDelay[1]} departures without one); that does not mean everything is on time.${detail}`;
  }
  const invalidPoints = /ignored (\d+) invalid points/.exec(message);
  if (invalidPoints) return `${invalidPoints[1]} positions in the feed were unusable and are not counted`;
  const silent = /(\d+) of (\d+) stations reported nothing/.exec(message);
  if (silent) return `${silent[1]} of ${silent[2]} air quality stations reported nothing in the window`;
  const rainGauges = /(\d+) of (\d+) rain gauges returned no values/.exec(message);
  if (rainGauges) return `${rainGauges[1]} of ${rainGauges[2]} rain gauges delivered no values this time`;
  const stations = /(\d+) of (\d+) stations returned no air temperature/.exec(message);
  if (stations) return `${stations[1]} of ${stations[2]} stations delivered no values this time`;
  return `Note from the source: ${message}`;
}

function toggleOverlay(key, visible) {
  if (visible) state.shown.add(key);
  else state.shown.delete(key);
  renderLayers();
  // Re-rendering replaced the checkbox; keep keyboard focus where it was.
  const box = document.querySelector(`input[data-overlay="${CSS.escape(key)}"]`);
  if (box) box.focus();
  if (state.view === "map") renderMap();
}

function toggleLayer(id, visible) {
  if (visible) state.hidden.delete(id);
  else state.hidden.add(id);
  if (state.view === "map") renderMap();
}

function entityButton(id) {
  const entity = entityById(id);
  const label = entity ? entity.label : id.split(":").pop();
  return h("button", { type: "button", class: "entity-link", onclick: () => select(id, { pan: true }) }, label);
}

function howBlock(run, rows) {
  const r = run.run;
  return h(
    "details",
    { class: "how" },
    h("summary", {}, "How was this calculated?"),
    h(
      "dl",
      {},
      rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]),
      h("dt", {}, "Agent"),
      h("dd", {}, `${run.component_id}, version ${run.version}`),
      h("dt", {}, "Inputs"),
      h("dd", {}, run.inputs.map((c) => CAPABILITY[c] || c).join(", ")),
      r ? [h("dt", {}, "Calculated"), h("dd", {}, dateTime(r.provenance.executed_at))] : null,
    ),
  );
}

function problemText(run) {
  if (!run.resolved) {
    const missing = run.unresolved.map((u) => CAPABILITY[u.capability_id] || u.capability_id).join(", ");
    return `Not available for ${state.twin.city.name}: the city does not offer ${missing}.`;
  }
  if (!run.run) return "Not run: no measurements for this analysis arrived in this run.";
  return run.run.problems.map((p) => PROBLEM[p.code] || p.message).join(" ");
}

function renderInsights() {
  const host = document.getElementById("insights");
  const blocks = [];

  const spreadRun = agent("temperature_spread");
  if (spreadRun) {
    const out = payload(spreadRun);
    if (out) {
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, ringCount(out.values.map((v) => v.entity)) ? "Temperature spread in the city and its surroundings" : "Temperature spread in the city"),
          h(
            "p",
            {},
            `At ${clock(out.observed_at)}, ${out.station_count} stations${ringCount(out.values.map((v) => v.entity)) ? ` (${ringCount(out.values.map((v) => v.entity))} of them in the surroundings)` : ""} span ${num(out.spread, 1)} degrees. Coolest is `,
            entityButton(out.min.entity),
            ` (${num(out.min.value, 1)} °C), warmest `,
            entityButton(out.max.entity),
            ` (${num(out.max.value, 1)} °C).`,
          ),
          out.not_aligned.length ? h("p", { class: "hint" }, `${out.not_aligned.length} station(s) without a value at that time are left out.`) : null,
          spreadRun.run.problems.length ? h("p", { class: "hint" }, problemText(spreadRun)) : null,
          howBlock(spreadRun, [
            ["Rule", "Only stations with the same measurement time, at least three. Nothing is interpolated."],
            ["Mean", `${num(out.mean, 2)} °C`],
            ["Limit", "Differences also reflect elevation and surroundings of the stations. On its own this is no evidence of a heat island."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, "Temperature spread in the city"), h("p", {}, problemText(spreadRun)), howBlock(spreadRun, [["Rule", "Only stations with the same measurement time, at least three."]])));
    }
  }

  const trendRun = agent("water_level_trend");
  if (trendRun) {
    const out = payload(trendRun);
    if (out) {
      const order = { rising: 0, falling: 1, steady: 2, unknown: 3 };
      const gauges = [...out.gauges].sort((a, b) => order[a.trend] - order[b.trend] || Math.abs(Number(b.change || 0)) - Math.abs(Number(a.change || 0)));
      const moving = gauges.filter((g) => g.trend === "rising" || g.trend === "falling").length;
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, "Gauges over the last six hours"),
          h("p", {}, moving ? `${moving} of ${gauges.length} gauges are moving noticeably.` : `All ${gauges.length} gauges are largely steady.`),
          h("ul", {}, gauges.filter((g) => g.trend !== "steady").map(trendItem)),
          gauges.some((g) => g.trend === "steady")
            ? h(
                "details",
                { class: "more" },
                h("summary", {}, `${gauges.filter((g) => g.trend === "steady").length} steady gauges`),
                h("ul", {}, gauges.filter((g) => g.trend === "steady").map(trendItem)),
              )
            : null,
          trendRun.run.problems.length ? h("p", { class: "hint" }, problemText(trendRun)) : null,
          howBlock(trendRun, [["Rule", `Latest value minus the value from ${out.window_hours} hours earlier (±${out.tolerance_minutes} minutes). Rising or falling from ${out.threshold_cm} cm.`]]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, "Gauges over the last six hours"), h("p", {}, problemText(trendRun))));
    }
  }
  const nearRun = agent("transit_near_high_water");
  if (nearRun) {
    const title = "High water and service alerts nearby";
    const out = payload(nearRun);
    if (out) {
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            out.pairs.length
              ? `${out.pairs.length} stop(s) from current service alerts lie at most ${num(out.radius_km, 1)} km from a gauge above its mean high water. Something to check, not a cause.`
              : out.gauges_above_mhw.length
                ? `${out.gauges_above_mhw.length} gauges are above their mean high water, but no stop named in an alert lies within ${num(out.radius_km, 1)} km.`
                : `No gauge is above its mean high water; there is nothing to match.`,
          ),
          out.pairs.length
            ? h("ul", {}, out.pairs.map((x) => h("li", {}, entityButton(x.stop), ` ${num(x.distance_km, 1)} km from `, entityButton(x.gauge), ` (${num(x.level_cm)} cm, MHW ${num(x.mhw_cm)} cm)`)))
            : null,
          howBlock(nearRun, [
            ["Rule", `Gauges whose latest value is above MHW and stops named in a current service alert within ${num(out.radius_km, 1)} km (straight line).`],
            ["Limit", "Shows spatial co-occurrence to check. Whether high water caused the alert cannot be derived from it."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(nearRun))));
    }
  }
  const rainRun = agent("precipitation_summary");
  if (rainRun) {
    const title = "Precipitation in the last hour";
    const out = payload(rainRun);
    if (out) {
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            out.wet_gauges
              ? [`From ${clock(out.window_start)} to ${clock(out.window_end)} it rained at ${out.wet_gauges} of ${out.gauge_count} gauges, most at `, out.wettest.flatMap((id, i) => [i ? ", " : "", entityButton(id)]), ` (${num(out.max_mm, 1)} mm).`]
              : `From ${clock(out.window_start)} to ${clock(out.window_end)} no precipitation fell at any of the ${out.gauge_count} gauges.`,
          ),
          out.incomplete.length ? h("p", { class: "hint" }, `${out.incomplete.length} gauge(s) with a gap in this hour get no sum.`) : null,
          rainRun.run.problems.length ? h("p", { class: "hint" }, problemText(rainRun)) : null,
          howBlock(rainRun, [
            ["Rule", "Sum of the six 10-minute values up to the latest time most gauges reported. With a value missing there is no sum; a gap does not count as dry."],
            ["Mean", `${num(out.mean_mm, 2)} mm across all complete gauges`],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(rainRun))));
    }
  }
  const wetRun = agent("rain_and_rising_water");
  if (wetRun) {
    const title = "Rising gauges and rain nearby";
    const out = payload(wetRun);
    if (out) {
      const c = out.counts;
      const rising = c.rising_after_rain + c.rising_without_rain + c.rising_rain_unknown;
      const label = { rising_after_rain: "after rain", rising_without_rain: "without notable rain", rising_rain_unknown: "rain unknown" };
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            rising
              ? `${rising} gauges are rising. ${c.rising_after_rain} of them after at least ${num(out.rain_threshold_mm)} mm of rain at the nearest gauge over the same period, ${c.rising_without_rain} without, and for ${c.rising_rain_unknown} the rain is unknown.`
              : "No gauge is rising noticeably; there is nothing to match.",
          ),
          rising
            ? h(
                "ul",
                {},
                out.gauges
                  .filter((g) => g.result !== "not_rising")
                  .map((g) => h("li", {}, entityButton(g.gauge), ` +${num(g.change_cm)} cm, ${label[g.result]}`, g.rain_mm !== null ? ` (${num(g.rain_mm, 1)} mm at ` : "", g.rain_mm !== null ? entityButton(g.rain_gauge) : "", g.rain_mm !== null ? `, ${num(g.distance_km, 1)} km)` : "")),
              )
            : null,
          wetRun.run.problems.length ? h("p", { class: "hint" }, problemText(wetRun)) : null,
          howBlock(wetRun, [
            ["Rule", `Gauges with a rising six-hour trend; rain total at the nearest rain gauge up to ${num(out.radius_km)} km away over exactly that period, only when all 10-minute values exist. From ${num(out.rain_threshold_mm)} mm "after rain".`],
            ["Limit", "Rivers respond to rain far upstream and with delay. The co-occurrence is a pointer to check, not an explanation."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(wetRun))));
    }
  }
  const floodRun = agent("flood_area_exposure");
  if (floodRun) {
    const title = "Flood areas and rain";
    const out = payload(floodRun);
    if (out) {
      const c = out.counts;
      const status = { attention: "attention", quiet: "quiet", unknown: "rain unknown" };
      const order = { attention: 0, unknown: 1, quiet: 2 };
      const areas = [...out.areas].sort((a, b) => order[a.status] - order[b.status] || b.exposed_count - a.exposed_count);
      const why = (a) => a.triggers.map((t) => (t === "rain_warning" ? "DWD rain warning" : `${num(a.rain_mm_last_hour, 1)} mm measured in one hour`)).join(" and ");
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            c.attention
              ? `${c.attention} of ${areas.length} areas deserve attention right now${out.rain_warning_events.length ? ` (active warning: ${out.rain_warning_events.join(", ")})` : ""}.`
              : `None of the ${areas.length} areas has a rain warning or heavy rain nearby right now${c.unknown ? `; ${c.unknown} lack a complete rain value within ${num(out.rain_radius_km)} km` : ""}.`,
          ),
          h(
            "ul",
            {},
            areas.map((a) =>
              h(
                "li",
                {},
                h("strong", {}, a.label),
                `: ${status[a.status]}${a.triggers.length ? `, ${why(a)}` : a.rain_mm_last_hour !== null ? `, ${num(a.rain_mm_last_hour, 1)} mm in the last hour at ` : ""}`,
                !a.triggers.length && a.rain_gauge ? entityButton(a.rain_gauge) : "",
                a.exposed_count
                  ? h("div", { class: "hint" }, `Inside or at most ${out.near_m} m away: `, a.exposed.slice(0, 6).flatMap((e, i) => [i ? ", " : "", entityButton(e.entity)]), a.exposed_count > 6 ? ` and ${a.exposed_count - 6} more` : "")
                  : null,
              ),
            ),
          ),
          floodRun.run.problems.length ? h("p", { class: "hint" }, problemText(floodRun)) : null,
          howBlock(floodRun, [
            ["Rule", `Attention when an active DWD warning names rain or thunderstorms, or a rain gauge up to ${num(out.rain_radius_km)} km from the area measured at least ${num(out.heavy_rain_mm)} mm in the last complete hour (DWD's heavy-rain threshold). Without a complete value it says "unknown", not "dry".`],
            ["Areas", "Flood areas designated under section 76 WHG (statistically flooded once in 100 years). A simplified outline is shown."],
            ["Limit", "A pointer to take a look, not a flood forecast. Whether water actually rises is shown by gauges on these very waters."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(floodRun))));
    }
  }
  const gwRun = agent("groundwater_overview");
  if (gwRun) {
    const title = "Groundwater";
    const out = payload(gwRun);
    if (out) {
      const day = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
      const parts = GW_CLASS.filter((k) => out.counts[k]).map((k) => `${out.counts[k]} ${GW_CLASS_EN[GW_CLASS.indexOf(k)]}`);
      const driest = out.districts.filter((d) => d.very_low_or_below).slice(0, 3);
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h("p", {}, `${num(Number(out.very_low_or_below_share) * 100, 0)} % of ${out.well_count} wells read between ${day(out.period_start)} and ${day(out.period_end)} are very low or extremely low: ${parts.join(", ")}.`),
          driest.length ? h("p", {}, "Most wells at very low or below: ", driest.map((d) => `${d.district} (${d.very_low_or_below} of ${d.wells})`).join(", "), ".") : null,
          out.extremely_low.length ? h("p", {}, "Extremely low: ", out.extremely_low.slice(0, 5).flatMap((id, i) => [i ? ", " : "", entityButton(id)]), out.extremely_low.length > 5 ? ` and ${out.extremely_low.length - 5} more` : "", ".") : null,
          out.older_readings ? h("p", { class: "hint" }, `${out.older_readings} wells with an older latest reading are left out, so the count describes one period.`) : null,
          gwRun.run.problems.length ? h("p", { class: "hint" }, problemText(gwRun)) : null,
          howBlock(gwRun, [
            ["Rule", "The latest reading of every well read in the 14 days up to the newest reading, counted by the class the source publishes for it."],
            ["Classes", "The Wasserportal Berlin's own classification of each reading, unchanged. Urbanium computes no class of its own."],
            ["Limit", "Describes the monitoring network, not a drought index. Most wells are read out every few weeks, so the period can lie a while back."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(gwRun))));
    }
  }
  const airRun = agent("air_quality_overview");
  if (airRun) {
    const title = "Air quality in the city";
    const out = payload(airRun);
    if (out) {
      const order = ["very_good", "good", "moderate", "poor", "very_poor"];
      const parts = order.filter((k) => out.counts[k]).map((k) => `${out.counts[k]} ${AIR_CLASS[order.indexOf(k)]}`);
      const typeName = { Verkehr: "traffic stations", Hintergrund: "background stations", Industrie: "industrial stations", unknown: "stations without a type" };
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            `At ${clock(out.observed_at)}, ${out.station_count} stations report: ${parts.join(", ")}. Worst (${AIR_CLASS[order.indexOf(out.worst_class)]}): `,
            out.worst.flatMap((id, i) => [i ? ", " : "", entityButton(id)]),
            ".",
          ),
          out.no2_by_station_type.length > 1
            ? h("p", {}, "Nitrogen dioxide in the same hour: ", out.no2_by_station_type.map((g, i) => `${i ? ", " : ""}${typeName[g.station_type] || g.station_type} on average ${num(g.mean, 0)} µg/m³ (${g.stations})`).join(""), ".")
            : null,
          out.not_aligned.length ? h("p", { class: "hint" }, `${out.not_aligned.length} station(s) without an index in that hour are left out.`) : null,
          airRun.run.problems.length ? h("p", { class: "hint" }, problemText(airRun)) : null,
          howBlock(airRun, [
            ["Rule", "The latest hour for which most stations reported an index. The classes are the German Environment Agency's, unchanged."],
            ["Station type", "As the German Environment Agency classifies the station (traffic, background, industrial)."],
            ["Limit", "Describes the network at one hour. Higher values at traffic stations are expected and no evidence of a particular cause."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(airRun))));
    }
  }
  const classRun = agent("water_level_class");
  if (classRun) {
    const out = payload(classRun);
    const title = "Gauges against their reference values";
    if (out) {
      const known = out.gauges.filter((g) => g.class !== "no_reference");
      const notable = known.filter((g) => g.class === "above_mhw" || g.class === "below_mnw");
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            notable.length
              ? `${notable.length} of ${known.length} gauges with reference values are outside their usual range.`
              : `All ${known.length} gauges with reference values are within their usual range between MNW and MHW.`,
          ),
          notable.length ? h("ul", {}, notable.map((g) => h("li", {}, entityButton(g.entity), `: ${num(g.latest.value)} cm, ${LEVEL_CLASS[g.class]}`))) : null,
          out.gauges.length > known.length ? h("p", { class: "hint" }, `${out.gauges.length - known.length} gauges have no published reference values.`) : null,
          howBlock(classRun, [["Rule", "Latest value against the gauge's own long-term means: MNW, MW and MHW as PEGELONLINE publishes them. Without them nothing is estimated."]]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(classRun))));
    }
  }
  host.replaceChildren(...blocks);
}

function trendItem(g) {
  return h(
    "li",
    {},
    h("span", { class: "trend-" + g.trend, "aria-hidden": "true" }, TREND_ARROW[g.trend] + " "),
    entityButton(g.entity),
    g.change === null ? `: ${TREND[g.trend]}` : `: ${signed(g.change)} cm, ${TREND[g.trend]}`,
  );
}

function renderCredits() {
  const credits = document.getElementById("credits");
  const sources = state.twin.city.sources.filter((s) => state.twin.layers.some((l) => l.source_id === s.id));
  credits.replaceChildren(
    ...sources.map((s) =>
      h("p", {}, `${s.provider}`, s.license.identifier ? `, licence ${s.license.identifier}` : "", s.license.terms_url ? [" (", h("a", { href: s.license.terms_url, rel: "noopener" }, "terms"), ")"] : ""),
    ),
    h("p", { id: "map-credit" }, "Base map © OpenStreetMap contributors."),
    h("p", {}, h("a", { href: "https://github.com/nfloser/urbanium" }, "Source code on GitHub"), ", ", h("a", { href: "catalog/" }, "Source catalogue")),
  );
}

/* Map -------------------------------------------------------------- */

function ensureMap() {
  if (state.map) return state.map;
  state.map = L.map("map", { zoomControl: true, attributionControl: true, zoomSnap: 0.25 });
  state.map.attributionControl.setPrefix(false);
  state.overlays = L.layerGroup().addTo(state.map);
  // One canvas for the many small groundwater wells.
  state.canvas = L.canvas({ padding: 0.3 });
  state.map.on("zoomend", () => setTimeout(declutter, 0));
  // Keyboard selection is handled here rather than relying on Leaflet's
  // keypress-to-click translation, which does not fire for these markers.
  document.getElementById("map").addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const host = event.target.closest && event.target.closest(".mk-host");
    const label = host && (host.querySelector(".part.current + .sep + [data-entity]") || host.querySelector("[data-entity]"));
    if (!label) return;
    event.preventDefault();
    select(label.dataset.entity, { toggle: false });
  });
  return state.map;
}

const OSM = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

/* Self-hosted vector basemap (basemap/<city>.pmtiles) when the server can serve
   byte ranges; otherwise CARTO raster tiles as before. */
async function setBasemap(map, cityId) {
  const url = `basemap/${encodeURIComponent(cityId)}.pmtiles`;
  let vector = false;
  if (window.protomapsL) {
    try {
      const head = await fetch(url, { method: "HEAD", cache: "no-cache" });
      vector = head.ok && (head.headers.get("accept-ranges") || "").includes("bytes");
    } catch {
      vector = false;
    }
  }
  if (state.basemap) map.removeLayer(state.basemap);
  state.basemap = vector
    ? protomapsL.leafletLayer({ url, flavor: "light", lang: "de", attribution: `${OSM}, <a href="https://protomaps.com">Protomaps</a>` })
    : L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
        subdomains: "abcd",
        maxZoom: 18,
        attribution: `${OSM}, © <a href="https://carto.com/attributions">CARTO</a>`,
      });
  state.basemap.addTo(map);
  state.basemap.bringToBack && state.basemap.bringToBack();
  map.getContainer().dataset.basemap = vector ? "pmtiles" : "carto";
  document.getElementById("map-credit").textContent = vector ? "Base map © OpenStreetMap contributors, Protomaps, self-hosted." : "Base map © OpenStreetMap contributors, © CARTO.";
}

/* Only the scales of layers this city has, each naming its ends in words or numbers. */
function renderLegend(taxiMost) {
  const caps = new Set(state.twin.layers.map((l) => l.capability_id));
  const rows = [];
  if (caps.has("weather")) rows.push(h("div", { class: "scale" }, "−10°", h("span", { class: "ramp", style: `background: linear-gradient(90deg, ${[-10, 0, 10, 20, 30].map(tempColor).join(",")})` }), "30°"));
  if (caps.has("air_quality")) rows.push(h("div", { class: "scale air-scale" }, "Air very good", AIR_CLASS.map((label, i) => h("span", { class: "air-step", style: `background:${AIR_COLOR[i]}`, title: label })), "very poor"));
  if (caps.has("regional_air_quality")) rows.push(h("div", { class: "scale air-scale" }, "PSI good", PSI_BANDS.map(([limit, label, color]) => h("span", { class: "air-step", style: `background:${color}`, title: `${label}${Number.isFinite(limit) ? ` up to ${limit}` : ""}` })), "hazardous"));
  if (caps.has("transit_delays")) rows.push(h("div", { class: "scale" }, "Delay 0", h("span", { class: "ramp", style: `background: linear-gradient(90deg, ${[0, 2, 5, 10].map(delayColor).join(",")})` }), "10 min"));
  if (caps.has("groundwater_level")) rows.push(h("div", { class: "scale air-scale" }, "Groundwater extremely low", GW_COLOR.map((color, i) => h("span", { class: "air-step", style: `background:${color}`, title: `${GW_CLASS_EN[i]} (Wasserportal class)` })), "extremely high"));
  if (caps.has("taxi_availability") && taxiMost) rows.push(h("div", { class: "scale" }, "Taxis per 2 km cell 1", h("span", { class: "ramp", style: "background: linear-gradient(90deg, rgba(224,164,25,0.12), rgba(224,164,25,0.63))" }), String(taxiMost)));
  rows.push(h("div", {}, "Dashed: stale or last known. Empty: no values."));
  document.getElementById("legend").replaceChildren(...rows);
}

function renderMap() {
  const map = ensureMap();
  const twin = state.twin;
  const cityChanged = map._urbaniumCity !== twin.city.id;
  map._urbaniumCity = twin.city.id;
  if (cityChanged) setBasemap(map, twin.city.id);
  state.overlays.clearLayers();
  state.markers.clear();

  const area = twin.city.area;
  if (area) {
    L.rectangle([[area.south, area.west], [area.north, area.east]], { color: "#15263a", weight: 1, dashArray: "2 6", fill: false, interactive: false }).addTo(state.overlays);
    if (area.surroundings_km > 0) {
      const ring = envelope(area);
      L.rectangle([[ring.south, ring.west], [ring.north, ring.east]], { color: "#5e6b78", weight: 1, dashArray: "1 7", fill: false, interactive: false }).addTo(state.overlays);
    }
  }

  for (const [key, layer] of state.wms) {
    if (cityChanged || !state.shown.has(key)) {
      map.removeLayer(layer);
      state.wms.delete(key);
    }
  }
  for (const overlay of twin.overlays || []) {
    const key = "overlay:" + overlay.id;
    if (!state.shown.has(key) || state.wms.has(key)) continue;
    const layer = L.tileLayer.wms(overlay.url, { layers: overlay.layers, format: "image/png", transparent: true, opacity: overlay.opacity, attribution: esc(overlay.attribution), maxZoom: 19 });
    layer.addTo(map);
    state.wms.set(key, layer);
  }

  for (const area of twin.areas || []) {
    if (state.hidden.has(area.capability_id)) continue;
    const exposed = twin.relations.filter((r) => canonical(r.assertion.object) === area.id);
    const shape = L.geoJSON(area.geometry, {
      style: { color: "#1f5f9e", weight: 1.5, fillColor: "#2f7fc8", fillOpacity: 0.18, dashArray: area.carried_over_from ? "4 4" : null },
    });
    shape.bindTooltip(
      () => h("div", {}, h("strong", {}, area.label), h("div", {}, ENTITY_KIND[area.entity_type] || area.entity_type), h("div", {}, exposed.length ? `${exposed.length} measuring sites or stations inside or at the edge` : "No discovered measuring site inside")),
      { className: "tip", sticky: true, opacity: 1 },
    );
    shape.addTo(state.overlays);
  }

  if (!state.hidden.has("relations")) {
    for (const rel of twin.relations) {
      if (rel.assertion.predicate !== "nearest_weather_station") continue;
      const a = entityById(canonical(rel.assertion.subject));
      const b = entityById(canonical(rel.assertion.object));
      if (!a || !b) continue;
      if (state.hidden.has(a.capability_id) || state.hidden.has(b.capability_id)) continue;
      L.polyline([[a.latitude, a.longitude], [b.latitude, b.longitude]], { color: "#b7791f", weight: 1.5, dashArray: "5 5", interactive: false }).addTo(state.overlays);
    }
  }

  const taxiCells = twin.entities.filter((e) => e.entity_type === "taxi_cell" && e.latest && !state.hidden.has(e.capability_id));
  const most = Math.max(1, ...taxiCells.map((e) => Number(e.latest.value)));
  renderLegend(taxiCells.length ? most : 0);
  for (const cell of taxiCells) {
    const a = cell.attributes;
    const share = Math.sqrt(Number(cell.latest.value) / most);
    const shape = L.rectangle([[a.south, a.west], [a.north, a.east]], { color: "#b8860b", weight: 0.5, fillColor: "#e0a419", fillOpacity: 0.08 + 0.55 * share, dashArray: cell.freshness === "stale" ? "3 3" : null });
    shape.bindTooltip(() => h("div", {}, h("strong", {}, `${cell.latest.value} available ${Number(cell.latest.value) === 1 ? "taxi" : "taxis"}`), h("div", {}, `${a.cell_km} km cell, ${clock(cell.latest.observed_at)}`)), { className: "tip", sticky: true, opacity: 1 });
    shape.on("click", () => select(cell.id, { toggle: false }));
    shape.addTo(state.overlays);
  }

  // Around a thousand wells: drawn on canvas, not as labelled markers.
  for (const well of twin.entities.filter((e) => e.entity_type === "groundwater_well" && !state.hidden.has(e.capability_id))) {
    const klass = groundwaterClass(well);
    const dot = L.circleMarker([well.latitude, well.longitude], {
      renderer: state.canvas,
      radius: 4,
      weight: 1,
      color: "#3b3b3b",
      opacity: well.freshness === "fresh" ? 0.9 : 0.45,
      dashArray: well.freshness === "fresh" ? null : "2 2",
      fillColor: klass === null ? "#ffffff" : GW_COLOR[klass],
      fillOpacity: well.freshness === "fresh" ? 0.9 : 0.55,
    });
    dot.bindTooltip(() => groundwaterTip(well), { className: "tip", direction: "top", opacity: 1 });
    dot.on("click", () => select(well.id, { toggle: false }));
    dot.addTo(state.overlays);
    state.markers.set(well.id, dot);
  }

  for (const group of siteGroups(twin.entities.filter((e) => e.entity_type !== "taxi_cell" && e.entity_type !== "groundwater_well" && !state.hidden.has(e.capability_id)))) {
    const lead = group[0];
    const lat = group.reduce((sum, e) => sum + e.latitude, 0) / group.length;
    const lon = group.reduce((sum, e) => sum + e.longitude, 0) / group.length;
    const marker = L.marker([lat, lon], {
      icon: markerIcon(group),
      keyboard: true,
      title: group.map((e) => `${e.label}: ${valueText(e)}`).join(", "),
      riseOnHover: true,
    });
    marker.bindTooltip(() => h("div", {}, group.map(tooltip)), { className: "tip", direction: "top", offset: [6, -10], opacity: 1 });
    marker.on("click", (event) => {
      const part = event.originalEvent && event.originalEvent.target.closest && event.originalEvent.target.closest("[data-entity]");
      select(part ? part.dataset.entity : lead.id, { toggle: false });
    });
    marker.addTo(state.overlays);
    for (const e of group) state.markers.set(e.id, marker);
    marker._urbaniumGroup = group;
  }

  if (cityChanged) {
    map.invalidateSize();
    // Frame what was found, not the whole search envelope; fall back to the area.
    const points = twin.entities.map((e) => [e.latitude, e.longitude]);
    const bounds = points.length > 1 ? L.latLngBounds(points) : area ? L.latLngBounds([[area.south, area.west], [area.north, area.east]]) : null;
    if (bounds) map.fitBounds(bounds, { paddingTopLeft: [90, 30], paddingBottomRight: [70, 30], maxZoom: 13, animate: false });
    else if (points.length === 1) map.setView(points[0], 12, { animate: false });
  }
  setTimeout(() => {
    map.invalidateSize();
    declutter();
  }, 0);
}

/* Entities closer than this share one label, e.g. the upper and lower gauge of a lock. */
const SITE_METRES = 400;

function metres(a, b) {
  const rad = Math.PI / 180;
  const x = (b.longitude - a.longitude) * rad * Math.cos(((a.latitude + b.latitude) / 2) * rad);
  const y = (b.latitude - a.latitude) * rad;
  return Math.hypot(x, y) * 6371000;
}

function siteGroups(entities) {
  const groups = [];
  for (const entity of entities) {
    const group = groups.find((g) => g[0].entity_type === entity.entity_type && g.every((other) => metres(other, entity) < SITE_METRES));
    if (group) group.push(entity);
    else groups.push([entity]);
  }
  return groups.map((g) => g.sort((a, b) => a.label.localeCompare(b.label, "de")));
}

/* Short distinguishing part of names in one group: "BERLIN-SPANDAU OP" and "… UP" give "OP", "UP". */
function partNames(group) {
  const words = group.map((e) => e.label.split(/\s+/));
  let common = 0;
  while (words.every((w) => w.length > common + 1 && w[common] === words[0][common])) common++;
  const parts = words.map((w) => w.slice(common).join(" "));
  return parts.every((p) => p && p.length <= 12) && new Set(parts).size === parts.length ? parts : group.map((_, i) => String(i + 1));
}

/* Hide the text of labels that would overlap a more important one; symbols always stay. */
function declutter() {
  if (!state.map) return;
  const seen = new Set();
  const items = [];
  for (const marker of state.markers.values()) {
    if (seen.has(marker)) continue;
    seen.add(marker);
    const el = marker.getElement();
    const label = el && el.querySelector(".mk");
    if (!label) continue;
    label.classList.remove("muted");
    const group = marker._urbaniumGroup || [];
    const selected = group.some((e) => e.id === state.selected);
    const trend = group.map((e) => trendFor(e.id)).find((t) => t && (t.trend === "rising" || t.trend === "falling"));
    const rank = selected ? 0 : group[0] && group[0].entity_type === "weather_station" ? 1 : trend || (group[0] && ["transport_stop", "air_quality_station", "transit_station"].includes(group[0].entity_type)) ? 2 : 3;
    const sym = label.querySelector(".sym");
    items.push({ label, rank, rect: label.getBoundingClientRect(), sym: sym ? sym.getBoundingClientRect() : null });
  }
  items.sort((a, b) => a.rank - b.rank || a.rect.top - b.rect.top || a.rect.left - b.rect.left);
  const overlaps = (r, p) => r.left < p.right + 2 && r.right > p.left - 2 && r.top < p.bottom + 1 && r.bottom > p.top - 1;
  // Symbols always stay visible, so every other marker's symbol is an obstacle.
  const symbols = items.filter((item) => item.sym);
  const placed = [];
  for (const item of items) {
    const r = item.rect;
    // The selected label always stays readable; everything else yields to it.
    const hit = item.rank > 0 && (placed.some((p) => overlaps(r, p)) || symbols.some((other) => other !== item && overlaps(r, other.sym)));
    if (hit) item.label.classList.add("muted");
    else placed.push(r);
  }
}

/* Same envelope as CityArea.search_envelope in Python. */
function envelope(area) {
  const dlat = area.surroundings_km / 111.32;
  const lat = (area.south + area.north) / 2;
  const dlon = area.surroundings_km / (111.32 * Math.max(Math.cos((lat * Math.PI) / 180), 0.01));
  return { south: area.south - dlat, west: area.west - dlon, north: area.north + dlat, east: area.east + dlon };
}

function ringCount(ids) {
  return ids.map(entityById).filter((e) => e && e.in_surroundings).length;
}

function canonical(ref) {
  return `${ref.city_id}:${ref.entity_type}:${ref.entity_id}`;
}

function markerIcon(group) {
  const entity = group[0];
  const classes = ["mk", { river_gauge: "mk-gauge", transport_stop: "mk-transit", air_quality_station: "mk-air", air_quality_region: "mk-air", transit_station: "mk-delay", warn_cell: "mk-warn", rain_gauge: "mk-rain", bike_station: "mk-bike" }[entity.entity_type] || "mk-temp"];
  if (group.every((e) => e.freshness === "stale")) classes.push("stale");
  if (group.every((e) => e.freshness === "last_known")) classes.push("lastknown");
  if (group.every((e) => e.in_surroundings)) classes.push("ring");
  if (group.some((e) => { const c = levelClassFor(e.id); return c && c.class === "above_mhw"; })) classes.push("high");
  if (group.every((e) => e.freshness === "no_data")) classes.push("nodata");
  if (group.some((e) => e.id === state.selected)) classes.push("selected");
  let style = "";
  if (entity.entity_type === "weather_station" && entity.latest) style = ` style="--c:${tempColor(entity.latest.value)}"`;
  if (entity.entity_type === "air_quality_station" && entity.latest) style = ` style="--c:${airColor(entity.latest.value)}"`;
  if (entity.entity_type === "air_quality_region" && entity.latest) style = ` style="--c:${psiBand(entity.latest.value)[2]}"`;
  if (entity.entity_type === "bike_station" && entity.latest) style = ` style="--c:${Number(entity.latest.value) >= 3 ? "#2b9c6e" : Number(entity.latest.value) > 0 ? "#8cc152" : "#c9ced3"}"`;
  if (entity.entity_type === "rain_gauge" && entity.latest) style = ` style="--c:${Number(entity.latest.value) > 0 ? "#2f6db5" : "#ffffff"}"`;
  if (entity.entity_type === "warn_cell" && entity.latest) style = ` style="--c:${WARN_COLOR[Number(entity.latest.value)] || "#9aa4ad"}"`;
  if (entity.entity_type === "transit_station" && entity.latest) style = ` style="--c:${delayColor(entity.latest.value)}"`;
  const names = partNames(group);
  const parts = group.map((e, i) => {
    let arrow = "";
    const trend = e.entity_type === "river_gauge" ? trendFor(e.id) : null;
    if (trend && (trend.trend === "rising" || trend.trend === "falling")) arrow = ` <span class="arrow trend-${trend.trend}" aria-hidden="true">${TREND_ARROW[trend.trend]}</span>`;
    const prefix = group.length > 1 ? `<span class="part-name">${esc(names[i])}</span> ` : "";
    const value = group.length > 1 ? valueText(e, false) : valueText(e);
    return `<span class="part${e.id === state.selected ? " current" : ""}" data-entity="${esc(e.id)}">${prefix}${esc(value)}${arrow}</span>`;
  });
  const unit = group.length > 1 && entity.latest ? `<span class="part-unit">${esc(QUANTITY[entity.latest.quantity_id] ? QUANTITY[entity.latest.quantity_id].unit : entity.latest.unit)}</span>` : "";
  return L.divIcon({
    className: "mk-host",
    html: `<span class="${classes.join(" ")}"${style}>${entity.entity_type === "river_gauge" ? "" : '<i class="sym"></i>'}${parts.join('<span class="sep" aria-hidden="true">/</span>')}${unit}${entity.entity_type === "river_gauge" ? '<i class="sym"></i>' : ""}</span>`,
    iconSize: [0, 0],
    iconAnchor: [0, 0],
  });
}

function tooltip(entity) {
  const q = entity.latest ? QUANTITY[entity.latest.quantity_id] : null;
  return h(
    "div",
    {},
    h("strong", {}, entity.label),
    h("span", { class: "v" }, entity.latest ? `${valueText(entity, false)} ${q ? q.unit : entity.latest.unit}` : "No values"),
    entity.latest ? h("div", { class: "t" }, `${q ? q.label : ""}, measured ${dateTime(entity.latest.observed_at)}, ${FRESHNESS[entity.freshness]}`) : h("div", { class: "t" }, "Listed in the inventory, but without a current measurement"),
    entity.carried_over_from ? h("div", { class: "t" }, `${carriedText(entity)}; the source delivered nothing this time`) : null,
    entity.entity_type === "air_quality_station" && companionText(entity) ? h("div", { class: "t" }, companionText(entity)) : null,
    entity.entity_type === "transit_station" ? h("div", { class: "t" }, delayText(entity)) : null,
    entity.entity_type === "warn_cell" && entity.attributes.warning_text ? h("div", { class: "t quote" }, `${entity.attributes.warning_text}${entity.attributes.warning_until ? `, until ${dateTime(entity.attributes.warning_until)}` : ""}`) : null,
    entity.entity_type === "warn_cell" && entity.attributes.expected_events ? h("div", { class: "t" }, `Pre-announcement: ${entity.attributes.expected_events}`) : null,
    entity.entity_type === "warn_cell" ? h("div", { class: "t" }, "Applies to the whole warning area; the point only marks its centre.") : null,
    entity.attributes.alert_text ? h("div", { class: "t quote" }, `„${entity.attributes.alert_text}“`) : null,
    entity.entity_type === "transport_stop" ? h("div", { class: "t" }, "Named does not necessarily mean affected.") : null,
    entity.in_surroundings ? h("div", { class: "t" }, `In the surroundings, outside the city area`) : null,
    h("div", { class: "t" }, (sourceOf(entity.source_id) || {}).provider || entity.source_id),
  );
}

function groundwaterTip(well) {
  const klass = groundwaterClass(well);
  const depth = (well.companions || []).find((c) => c.quantity_id === "depth_to_groundwater");
  const a = well.attributes;
  return h(
    "div",
    {},
    h("strong", {}, well.label),
    h("span", { class: "v" }, well.latest ? `${num(well.latest.value, 2)} m above sea level` : "No values"),
    depth ? h("div", { class: "t" }, `${num(depth.value, 2)} m below ground`) : h("div", { class: "t" }, "Depth below ground not published (confined aquifer or no ground level)"),
    klass !== null ? h("div", { class: "t" }, `Wasserportal class: ${GW_CLASS_EN[klass]} (“${a.portal_class}”)`) : a.portal_class ? h("div", { class: "t" }, `Wasserportal class: “${a.portal_class}”`) : null,
    well.latest ? h("div", { class: "t" }, `Daily reading of ${new Date(well.latest.observed_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "Etc/GMT-1" })}, ${FRESHNESS[well.freshness]}`) : null,
    h("div", { class: "t" }, [a.aquifer, a.confinement, a.district].filter(Boolean).join(", ")),
    h("div", { class: "t" }, (sourceOf(well.source_id) || {}).provider || well.source_id),
  );
}

/* Selection and detail -------------------------------------------- */

function select(id, { pan = false, toggle = true } = {}) {
  const previous = state.selected;
  state.selected = toggle && state.selected === id && !pan ? null : id;
  if (previous === state.selected && !pan) return;
  renderDetail();
  if (state.view === "map") {
    const hadFocus = document.activeElement && document.activeElement.classList.contains("mk-host");
    for (const changed of new Set([previous, id])) {
      const marker = changed && state.markers.get(changed);
      if (marker && marker._urbaniumGroup) {
        marker.setIcon(markerIcon(marker._urbaniumGroup));
        marker.setZIndexOffset(marker._urbaniumGroup.some((e) => e.id === state.selected) ? 1000 : 0);
      }
    }
    declutter();
    const entity = entityById(id);
    const marker = state.markers.get(id);
    if (hadFocus && marker && marker.getElement()) marker.getElement().focus();
    if (pan && entity && state.map) state.map.panTo([entity.latitude, entity.longitude], { animate: !matchMedia("(prefers-reduced-motion: reduce)").matches });
  }
  if (state.view === "graph") renderGraph();
  if (state.view === "compare") setView("map");
}

function renderDetail() {
  const host = document.getElementById("detail");
  const entity = state.selected ? entityById(state.selected) : null;
  if (!entity) {
    host.replaceChildren(emptyDetail());
    return;
  }
  const q = entity.latest ? QUANTITY[entity.latest.quantity_id] : null;
  const source = sourceOf(entity.source_id);
  // Optional sections return null; replaceChildren would render those as text.
  host.replaceChildren(...[
    h(
      "div",
      { class: "detail-head" },
      h("div", {}, h("p", { class: "kind" }, (ENTITY_KIND[entity.entity_type] || entity.entity_type) + (entity.in_surroundings ? " in the surroundings" : "")), h("h2", {}, entity.label)),
      h("button", { type: "button", class: "close", onclick: () => select(entity.id), "aria-label": "Clear selection" }, "Close"),
    ),
    entity.latest
      ? h("div", {}, h("div", { class: "reading" }, h("span", { class: "big" }, valueText(entity, false)), h("span", { class: "unit" }, q ? q.unit : entity.latest.unit)), h("p", { class: "when" }, `${q ? q.label : ""}, measured ${dateTime(entity.latest.observed_at)}`, h("span", { class: `fresh fresh-${entity.freshness}` }, FRESHNESS[entity.freshness])))
      : h("p", { class: "when" }, "This measuring site is in the source's inventory but delivered no values in this run.", h("span", { class: "fresh fresh-no_data" }, FRESHNESS.no_data)),
    entity.carried_over_from
      ? h("p", { class: "carried" }, `${carriedText(entity)}. The source delivered nothing in the current run, so it enters no analysis.`)
      : null,
    companionSection(entity),
    historySection(entity),
    derivedNotes(entity),
    relationList(entity),
    h(
      "section",
      {},
      h("h3", {}, "Attributes"),
      h(
        "dl",
        { class: "facts" },
        Object.entries(entity.attributes).flatMap(([k, v]) => [h("dt", {}, ATTRIBUTE[k] || k), h("dd", {}, attributeText(k, v))]),
        h("dt", {}, "Location"),
        h("dd", {}, `${num(entity.latitude, 4)} N, ${num(entity.longitude, 4)} E`),
      ),
    ),
    h(
      "section",
      {},
      h("h3", {}, "Provenance"),
      h(
        "dl",
        { class: "facts" },
        h("dt", {}, "Source"),
        h("dd", {}, source ? source.provider : entity.source_id),
        source && source.license ? [h("dt", {}, "Licence"), h("dd", {}, source.license.identifier || "see terms", source.license.terms_url ? [" (", h("a", { href: source.license.terms_url, rel: "noopener" }, "terms"), ")"] : "")] : null,
        entity.evidence.flatMap((ev) => [h("dt", {}, "Record"), h("dd", {}, shortRecord(ev.record_id)), h("dt", {}, "Retrieved"), h("dd", {}, dateTime(ev.retrieved_at))]),
        h("dt", {}, "Identifier"),
        h("dd", {}, entity.id),
      ),
    ),
  ].filter(Boolean));
}

function carriedText(entity) {
  return entity.carried_over_source === "archive"
    ? `Last archived value, measured ${dateTime(entity.carried_over_from)}`
    : `Taken over from the build of ${dateTime(entity.carried_over_from)}`;
}

function companion(entity, quantity) {
  return (entity.companions || []).find((c) => c.quantity_id === quantity) || null;
}

function delayText(entity) {
  const n = companion(entity, "departures");
  const late = companion(entity, "late_departure_share");
  const max = companion(entity, "max_departure_delay");
  return [n ? `${n.value} departures` : null, late ? `${num(late.value)} % at least 5 min late` : null, max ? `at most ${num(max.value, 1)} min` : null].filter(Boolean).join(" · ");
}

function companionSection(entity) {
  if (!entity.companions || !entity.companions.length) return null;
  return h(
    "section",
    {},
    h("h3", {}, "Reported values"),
    h(
      "dl",
      { class: "facts" },
      entity.companions.flatMap((c) => {
        const q = QUANTITY[c.quantity_id];
        const unit = q && q.unit ? ` ${q.unit}` : c.unit === "1" ? "" : ` ${c.unit}`;
        return [h("dt", {}, q ? q.label : c.quantity_id), h("dd", {}, `${num(c.value)}${unit}, ${clock(c.observed_at)}`)];
      }),
    ),
    entity.entity_type === "air_quality_region"
      ? h("p", { class: "hint" }, "As NEA publishes them for the region; NEA computes the PSI from the highest pollutant sub-index.")
      : entity.entity_type === "air_quality_station"
      ? h("p", { class: "hint" }, "As the German Environment Agency uses them for the index. Current values are preliminary and are later replaced by checked ones.")
      : entity.entity_type === "transit_station"
        ? h("p", { class: "hint" }, "Departures from all platforms of this station from 5 minutes before to 30 minutes after the feed time, with the delay the VBB realtime feed publishes. Departures without one are not counted; nothing is estimated.")
        : null,
  );
}

function attributeText(key, value) {
  if (key === "elevation_m") return `${num(value)} m`;
  if (key === "gauge_zero_m") return `${num(value, 2)} m above sea level (NHN)`;
  if (key === "river_km") return `km ${num(value, 1)}`;
  if (key.endsWith("_cm")) return `${num(value)} cm`;
  if (key === "inventory_until") return new Date(value).toLocaleDateString("de-DE");
  if (key === "warning_until") return dateTime(value);
  if (key === "position" && value === "bbox_centre") return "Centre of the published outline, not a measuring site";
  if (key === "position" && value === "label_location") return "Label location given by the source, not a measuring site";
  if (key === "position" && value === "cell_centre") return "Centre of the grid cell, not a measuring site";
  return String(value);
}

function shortRecord(record) {
  const parts = record.split(":");
  const hash = parts.pop();
  return /^[0-9a-f]{64}$/.test(hash) ? `${parts.join(":")}, checksum ${hash.slice(0, 12)}…` : record;
}

/* The current picture of the city in a few lines, each taken from one layer or agent and
   linked to it. Nothing here is computed beyond counting what the snapshot already says. */
function situation() {
  const twin = state.twin;
  const layer = (id) => twin.layers.find((l) => l.capability_id === id) || null;
  const items = [];
  const add = (label, text, id) =>
    items.push(h("li", {}, h("span", { class: "sit-label" }, label), h("span", {}, entityLink(text, id))));

  const warn = layer("weather_warnings");
  if (warn && warn.availability !== "unavailable") {
    const cells = twin.entities.filter((e) => e.entity_type === "warn_cell" && e.latest);
    const active = cells.filter((e) => Number(e.latest.value) > 0).sort((a, b) => Number(b.latest.value) - Number(a.latest.value));
    add("Weather", active.length ? `${active[0].attributes.warning_events || WARN_LEVEL[Number(active[0].latest.value)]} (${WARN_LEVEL[Number(active[0].latest.value)]}, DWD)` : "no active DWD warning", active.length ? active[0].id : null);
  }
  const temp = payload(agent("temperature_spread"));
  if (temp) add("Temperature", `${num(temp.min.value, 1)} to ${num(temp.max.value, 1)} °C at ${temp.station_count} stations`, null);
  const rain = payload(agent("precipitation_summary"));
  if (rain) add("Precipitation", rain.wet_gauges ? `up to ${num(rain.max_mm, 1)} mm in the last hour, ${rain.wet_gauges} of ${rain.gauge_count} gauges wet` : `dry at all ${rain.gauge_count} gauges in the last hour`, rain.wettest[0] || null);
  const air = payload(agent("air_quality_overview"));
  if (air) {
    const order = ["very_good", "good", "moderate", "poor", "very_poor"];
    const top = order.reduce((best, k) => (air.counts[k] > air.counts[best] ? k : best), order[0]);
    add("Air", `mostly ${AIR_CLASS[order.indexOf(top)]}, worst station ${AIR_CLASS[order.indexOf(air.worst_class)]}`, air.worst[0] || null);
  }
  const trend = payload(agent("water_level_trend"));
  if (trend) {
    const rising = trend.gauges.filter((g) => g.trend === "rising").length;
    const falling = trend.gauges.filter((g) => g.trend === "falling").length;
    add("Gauges", rising || falling ? `${rising} rising, ${falling} falling over six hours` : "largely steady", null);
  }
  const delays = layer("transit_delays");
  if (delays && delays.summary && delays.summary.network_median_delay !== undefined) {
    add("Transit", `departures ${num(delays.summary.network_median_delay, 1)} min late at the median, ${num(delays.summary.network_late_share)} % at least 5 min`, null);
  }
  const stale = twin.layers.filter((l) => sourceAge(l));
  if (stale.length) add("Sources", `${stale.map((l) => LAYER_LABEL[l.quantity_id] || l.capability_id).join(", ")} stale`, null);
  if (!items.length) return null;
  return h("section", { class: "situation", "aria-label": "Current situation" }, h("h3", {}, "Right now"), h("ul", {}, items));
}

function entityLink(text, id) {
  return id && entityById(id) ? h("button", { type: "button", class: "entity-link", onclick: () => select(id, { pan: true }) }, text) : text;
}

function emptyDetail() {
  const twin = state.twin;
  // Grid cells are derived counts, not measuring sites.
  const sites = twin.entities.filter((e) => e.attributes.position !== "cell_centre");
  const withData = sites.filter((e) => e.latest).length;
  const answered = twin.agents.filter((a) => a.run && a.run.status !== "unavailable").length;
  return h(
    "div",
    { class: "empty-detail" },
    h("h2", {}, twin.city.name),
    situation(),
    h("p", {}, "Pick a measuring site on the map or in the graph to see its value, history, relationships and where each statement comes from."),
    h(
      "dl",
      {},
      h("dt", {}, h("span", { class: "count" }, sites.length)),
      h("dd", {}, `measuring sites discovered in the search area, ${withData} of them with values`),
      h("dt", {}, h("span", { class: "count" }, twin.relations.length)),
      h("dd", {}, "statements in the knowledge graph, each with provenance"),
      h("dt", {}, h("span", { class: "count" }, `${answered}/${twin.agents.length}`)),
      h("dd", {}, "analyses answerable"),
    ),
  );
}

function derivedNotes(entity) {
  const notes = [];
  if (entity.entity_type === "river_gauge") {
    const level = levelClassFor(entity.id);
    if (level && level.reference) {
      notes.push(`Currently ${LEVEL_CLASS[level.class]}. Reference values: MNW ${num(level.reference.mnw_cm)} cm, MW ${num(level.reference.mw_cm)} cm, MHW ${num(level.reference.mhw_cm)} cm.`);
    }
    const trend = trendFor(entity.id);
    if (trend) {
      notes.push(
        trend.change === null
          ? "Trend unknown: there is no value from about six hours ago."
          : `${signed(trend.change)} cm in six hours (${TREND[trend.trend]}), compared with ${num(trend.reference_value)} cm at ${clock(trend.reference_at)}.`,
      );
    }
  }
  if (entity.entity_type === "warn_cell" && entity.latest) {
    const level = Number(entity.latest.value);
    notes.push(level ? `Warning level ${level} of 4 (${WARN_LEVEL[level]}), as published by DWD. The warning on dwd.de is always authoritative.` : "No warning is active for this warning area right now.");
  }
  if (entity.entity_type === "transport_stop") {
    notes.push("This stop is named in a current service alert. The alert may refer only to a line or trip; it does not follow that the stop itself is affected.");
    const near = payload(agent("transit_near_high_water"));
    for (const pair of near ? near.pairs.filter((x) => x.stop === entity.id) : []) {
      notes.push(`Lies ${num(pair.distance_km, 1)} km from a gauge above its mean high water (${entityById(pair.gauge) ? entityById(pair.gauge).label : pair.gauge}). Spatial co-occurrence, no evidence of a cause.`);
    }
  }
  if (entity.entity_type === "weather_station") {
    const out = payload(agent("temperature_spread"));
    if (out) {
      if (out.min.entity === entity.id) notes.push(`Coolest of ${out.station_count} stations at ${clock(out.observed_at)}.`);
      else if (out.max.entity === entity.id) notes.push(`Warmest of ${out.station_count} stations at ${clock(out.observed_at)}.`);
      else {
        const own = out.values.find((v) => v.entity === entity.id);
        if (own) notes.push(`${signed((Number(own.value) - Number(out.mean)).toFixed(1))} degrees against the mean of all ${out.station_count} stations at ${clock(out.observed_at)}.`);
        else if (out.not_aligned.includes(entity.id)) notes.push(`No value at ${clock(out.observed_at)}, so not in the city comparison.`);
      }
    }
  }
  if (!notes.length) return null;
  return h("section", {}, h("h3", {}, "Context"), ...notes.map((n) => h("p", { class: "derived-note" }, n)));
}

function relationList(entity) {
  const items = [];
  for (const rel of state.twin.relations) {
    const a = rel.assertion;
    const subject = canonical(a.subject);
    const object = canonical(a.object);
    const derived = a.state_category === "derived";
    if (subject === entity.id) {
      const target = entityById(object);
      items.push(
        h(
          "li",
          { class: derived ? "derived" : "" },
          h("span", { class: "pred" }, PREDICATE[a.predicate] || a.predicate, derived ? ", derived" : ", according to the source"),
          target ? entityButton(object) : rel.object_label || a.object.entity_id,
          rel.distance_km !== null ? ` at ${num(rel.distance_km, 1)} km` : "",
        ),
      );
    } else if (object === entity.id && a.predicate !== "located_in") {
      items.push(
        h(
          "li",
          { class: derived ? "derived" : "" },
          h("span", { class: "pred" }, INVERSE[a.predicate] || a.predicate, derived ? ", derived" : ", according to the source"),
          entityButton(subject),
          rel.distance_km !== null ? ` at ${num(rel.distance_km, 1)} km` : "",
        ),
      );
    }
  }
  if (!items.length) return null;
  return h("section", {}, h("h3", {}, "Relationships"), h("ul", { class: "relations" }, items));
}

function historySection(entity) {
  const hasDaily = entity.daily && entity.daily.length >= 2;
  const range = hasDaily ? state.chartRange : "day";
  if (entity.entity_type === "transport_stop") return null;
  const chart = range === "month" ? dailyChart(entity) : entity.series.length > 1 ? sparkline(entity) : null;
  if (!chart) return null;
  if (!hasDaily) return chart;
  const toggle = h(
    "div",
    { class: "range", role: "group", "aria-label": "Period" },
    [["day", "24 hours"], ["month", `${entity.daily.length} days`]].map(([key, label]) =>
      h("button", { type: "button", "aria-pressed": String(range === key), onclick: () => { state.chartRange = key; renderDetail(); } }, label),
    ),
  );
  chart.querySelector("h3").after(toggle);
  return chart;
}

function dailyChart(entity) {
  const days = entity.daily.map((d) => ({ t: new Date(d.day + "T12:00:00").getTime(), min: Number(d.min), max: Number(d.max), mean: Number(d.mean) }));
  const W = 300, H = 88, P = { l: 2, r: 2, t: 16, b: 16 };
  const x0 = days[0].t, x1 = days[days.length - 1].t;
  let y0 = Math.min(...days.map((d) => d.min)), y1 = Math.max(...days.map((d) => d.max));
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const X = (x) => P.l + ((x - x0) / (x1 - x0 || 1)) * (W - P.l - P.r);
  const Y = (y) => P.t + (1 - (y - y0) / (y1 - y0)) * (H - P.t - P.b);
  const band = days.map((d, i) => `${i ? "L" : "M"}${X(d.t).toFixed(1)},${Y(d.max).toFixed(1)}`).join("") +
    [...days].reverse().map((d) => `L${X(d.t).toFixed(1)},${Y(d.min).toFixed(1)}`).join("") + "Z";
  const mean = days.map((d, i) => `${i ? "L" : "M"}${X(d.t).toFixed(1)},${Y(d.mean).toFixed(1)}`).join("");
  const unit = entity.latest && QUANTITY[entity.latest.quantity_id] ? QUANTITY[entity.latest.quantity_id].short.trim() : "";
  const digits = entity.latest && entity.latest.quantity_id === "air_temperature" ? 1 : 0;
  const date = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("de-DE", { day: "numeric", month: "short" });
  return h(
    "section",
    {},
    h("h3", {}, "History"),
    svg(
      "svg",
      { class: "spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Daily values from ${date(entity.daily[0].day)} to ${date(entity.daily[entity.daily.length - 1].day)}, between ${num(y0, digits)} and ${num(y1, digits)} ${unit}` },
      svg("path", { class: "band", d: band }),
      svg("path", { class: "line", d: mean, "vector-effect": "non-scaling-stroke" }),
      svg("text", { x: 2, y: 11 }, `Daily range and daily mean, ${num(y0, digits)} to ${num(y1, digits)} ${unit}`),
      svg("text", { x: 2, y: H - 3 }, date(entity.daily[0].day)),
      svg("text", { x: W - 2, y: H - 3, "text-anchor": "end" }, date(entity.daily[entity.daily.length - 1].day)),
    ),
    h("p", { class: "hint" }, "From this site's hourly archive, not from the source."),
  );
}

function sparkline(entity) {
  const points = entity.series.map(([t, v]) => [new Date(t).getTime(), Number(v)]);
  const W = 300, H = 88, P = { l: 2, r: 2, t: 16, b: 16 };
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const X = (x) => P.l + ((x - x0) / (x1 - x0 || 1)) * (W - P.l - P.r);
  const Y = (y) => P.t + (1 - (y - y0) / (y1 - y0)) * (H - P.t - P.b);
  const line = points.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
  const area = `${line}L${X(x1).toFixed(1)},${H - P.b}L${X(x0).toFixed(1)},${H - P.b}Z`;
  const unit = entity.latest && QUANTITY[entity.latest.quantity_id] ? QUANTITY[entity.latest.quantity_id].short.trim() : "";
  const digits = entity.latest && entity.latest.quantity_id === "air_temperature" ? 1 : 0;
  return h(
    "section",
    {},
    h("h3", {}, "History"),
    svg(
      "svg",
      { class: "spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `History from ${num(Math.min(...ys), digits)} to ${num(Math.max(...ys), digits)} ${unit} between ${clock(entity.series[0][0])} and ${clock(entity.series[entity.series.length - 1][0])}` },
      svg("path", { class: "area", d: area }),
      svg("path", { class: "line", d: line, "vector-effect": "non-scaling-stroke" }),
      svg("text", { x: 2, y: 11 }, `highest value ${num(Math.max(...ys), digits)} ${unit}, lowest ${num(Math.min(...ys), digits)} ${unit}`),
      svg("text", { x: 2, y: H - 3 }, dateTime(entity.series[0][0])),
      svg("text", { x: W - 2, y: H - 3, "text-anchor": "end" }, dateTime(entity.series[entity.series.length - 1][0])),
    ),
  );
}

/* Knowledge graph -------------------------------------------------- */

function renderGraph() {
  const host = document.getElementById("graph");
  const twin = state.twin;
  const box = host.getBoundingClientRect();
  const W = Math.max(box.width, 640), Hgt = Math.max(box.height, 420);
  host.setAttribute("viewBox", `0 0 ${W} ${Hgt}`);

  const nodes = new Map();
  const add = (id, kind, label, sub) => { if (!nodes.has(id)) nodes.set(id, { id, kind, label, sub }); };
  for (const e of twin.entities) add(e.id, e.entity_type, e.label, valueText(e));
  for (const rel of twin.relations) {
    const o = rel.assertion.object;
    add(canonical(o), o.entity_type, rel.object_label || o.entity_id, ENTITY_KIND[o.entity_type]);
  }
  const columns = [["weather_station", "Weather stations"], ["river_gauge", "River gauges"], ["water_body", "Water bodies"]];
  const area = [...nodes.values()].find((n) => n.kind === "discovery_area");
  const layout = new Map();
  const colX = (c) => W * [0.06, 0.38, 0.7][c];
  // Order columns to reduce crossings: gauges grouped by water body, water bodies
  // by their first gauge, stations by the mean position of the gauges they serve.
  const linked = (predicate) => twin.relations.filter((r) => r.assertion.predicate === predicate).map((r) => [canonical(r.assertion.subject), canonical(r.assertion.object)]);
  const waterOf = new Map(linked("on_water_body"));
  const gaugeOrder = [...nodes.values()].filter((n) => n.kind === "river_gauge")
    .sort((a, b) => String(waterOf.get(a.id)).localeCompare(String(waterOf.get(b.id))) || a.label.localeCompare(b.label, "de"))
    .map((n) => n.id);
  const nearest = linked("nearest_weather_station");
  const rank = (node) => {
    if (node.kind === "river_gauge") return gaugeOrder.indexOf(node.id);
    const peers = node.kind === "water_body"
      ? [...waterOf].filter(([, w]) => w === node.id).map(([g]) => gaugeOrder.indexOf(g))
      : nearest.filter(([, st]) => st === node.id).map(([g]) => gaugeOrder.indexOf(g));
    if (!peers.length) return 1e6;
    return node.kind === "water_body" ? Math.min(...peers) : peers.reduce((a, b) => a + b, 0) / peers.length;
  };
  columns.forEach(([kind], c) => {
    const items = [...nodes.values()].filter((n) => n.kind === kind).sort((a, b) => rank(a) - rank(b) || a.label.localeCompare(b.label, "de"));
    const x = colX(c);
    const top = 70, bottom = Hgt - 90;
    items.forEach((n, i) => layout.set(n.id, { x, y: items.length === 1 ? (top + bottom) / 2 : top + (i * (bottom - top)) / (items.length - 1) }));
  });
  if (area) layout.set(area.id, { x: W / 2, y: Hgt - 34 });

  const edges = twin.relations.map((rel) => ({
    a: canonical(rel.assertion.subject),
    b: canonical(rel.assertion.object),
    predicate: rel.assertion.predicate,
    kind: rel.assertion.predicate === "located_in" || rel.assertion.predicate === "located_near" ? "faint" : rel.assertion.state_category === "derived" ? "derived" : "reference",
  }));
  const sel = state.selected;
  const edgeEls = edges
    .filter((e) => layout.has(e.a) && layout.has(e.b))
    .sort((x, y) => (x.kind === "faint") - (y.kind === "faint")).reverse()
    .map((e) => {
      const p = layout.get(e.a), q = layout.get(e.b);
      const mx = (p.x + q.x) / 2;
      const d = e.kind === "faint" ? `M${p.x},${p.y}L${q.x},${q.y}` : `M${p.x},${p.y}C${mx},${p.y} ${mx},${q.y} ${q.x},${q.y}`;
      const hot = sel && (e.a === sel || e.b === sel) && e.kind !== "faint";
      return svg("path", { class: `edge ${e.kind}${hot ? " hot" : ""}`, d }, svg("title", {}, PREDICATE[e.predicate] || e.predicate));
    });

  const nodeEls = [...nodes.values()].filter((n) => layout.has(n.id)).map((n) => {
    const { x, y } = layout.get(n.id);
    const entity = entityById(n.id);
    const fill = n.kind === "weather_station" ? (entity && entity.latest ? tempColor(entity.latest.value) : "#fff") : n.kind === "river_gauge" ? "#1f6fb2" : n.kind === "water_body" ? "#cfe0ef" : "#e8edee";
    const shape = n.kind === "river_gauge" ? svg("rect", { x: -7, y: -7, width: 14, height: 14, transform: "rotate(45)", fill }) : svg("circle", { r: n.kind === "discovery_area" ? 10 : 8, fill });
    const right = true;
    const clickable = Boolean(entity);
    return svg(
      "g",
      {
        class: "node" + (sel === n.id ? " selected" : ""),
        transform: `translate(${x},${y})`,
        tabindex: clickable ? 0 : null,
        role: clickable ? "button" : null,
        "aria-label": `${ENTITY_KIND[n.kind] || n.kind} ${n.label}`,
        onclick: clickable ? () => select(n.id) : null,
        onkeydown: clickable ? (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(n.id); } } : null,
      },
      shape,
      svg("title", {}, n.label),
      svg("text", { x: right ? 14 : -14, y: -1, "text-anchor": right ? "start" : "end" }, n.label.length > 26 ? n.label.slice(0, 25) + "…" : n.label),
      n.sub ? svg("text", { class: "sub", x: right ? 14 : -14, y: 14, "text-anchor": right ? "start" : "end" }, n.kind === "discovery_area" ? "all measuring sites lie in it" : n.sub) : null,
    );
  });
  const heads = columns.map(([, title], c) => svg("text", { class: "column", x: colX(c) - 8, y: 36 }, title));
  host.replaceChildren(...heads, ...edgeEls, ...nodeEls);
}

/* Compare ---------------------------------------------------------- */

function renderCompare() {
  const host = document.getElementById("view-compare");
  const cities = state.index.cities;
  const capabilities = ["weather", "precipitation", "weather_warnings", "bike_sharing", "river_level", "air_quality", "realtime_transport", "transit_delays", "open_data_catalog"];
  const caps = new Map();
  Promise.all(cities.map((c) => (c.id === state.twin.city.id ? Promise.resolve(state.twin) : fetchJson(DATA + c.id + ".json").catch(() => null)))).then((twins) => {
    twins.forEach((t, i) => caps.set(cities[i].id, t));
    const row = (cap) =>
      h(
        "tr",
        {},
        h("th", { scope: "row" }, CAPABILITY[cap]),
        cities.map((c) => {
          const twin = caps.get(c.id);
          const declared = twin ? twin.city.capabilities.find((x) => x.id === cap) : null;
          const layer = c.layers.find((l) => l.capability_id === cap);
          if (!declared) return h("td", {}, h("span", { class: "cell-main off" }, "not declared"));
          const sources = twin.city.sources.filter((src) => src.capabilities.includes(cap));
          return h(
            "td",
            {},
            h("span", { class: "cell-main" + (declared.support === "configured" ? "" : " off") }, SUPPORT[declared.support] || declared.support),
            layer ? h("span", { class: "cell-sub" }, `${layer.entity_count} ${cap === "realtime_transport" ? "stops in alerts" : cap === "transit_delays" ? "stations" : cap === "weather_warnings" ? "warning areas" : "measuring sites"}, ${AVAILABILITY[layer.availability]}`) : declared.support === "configured" ? h("span", { class: "cell-sub" }, "not in the twin snapshot") : null,
            sources.length || declared.notes
              ? h(
                  "details",
                  { class: "cell-more" },
                  h("summary", {}, "Sources and notes"),
                  sources.map((src) => h("span", { class: "cell-sub" }, `${src.provider} (${src.status === "verified" ? "verified" : "candidate"})`)),
                  declared.notes ? h("span", { class: "cell-sub" }, declared.notes) : null,
                )
              : null,
          );
        }),
      );
    host.replaceChildren(
      h("h2", {}, "Same platform, different cities"),
      h("p", {}, "Each city declares which capabilities it has. What is missing stays visibly missing and is not filled in. Analyses run only where their inputs exist."),
      h(
        "table",
        { class: "matrix" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Capability"), cities.map((c) => h("th", { scope: "col" }, h("button", { type: "button", onclick: () => loadCity(c.id).then(() => setView("map")) }, c.name))))),
        h(
          "tbody",
          {},
          capabilities.map(row),
          h("tr", {}, h("th", { scope: "row" }, "Answerable analyses"), cities.map((c) => h("td", {}, h("span", { class: "cell-main" }, `${c.agents_answered} of ${c.agents_total}`)))),
        ),
      ),
      h(
        "p",
        { class: "export-row" },
        h("button", { type: "button", class: "action", onclick: () => exportComparison(cities, caps, capabilities) }, "Save comparison as JSON"),
        h("span", { class: "hint" }, " Contains capabilities, sources, notes and the coverage of this build."),
      ),
      h(
        "section",
        {},
        h("h2", {}, "Add a city"),
        h("p", {}, "Hamburg, Cologne, Dresden, Frankfurt and Munich were added without a line of code. A city needs a search area and the sources it uses. Nationwide sources find their measuring sites in it themselves."),
        h("pre", { class: "yaml" }, yamlExample(caps.get("koeln") || state.twin)),
        h(
          "ol",
          { class: "steps" },
          h("li", {}, "Create the folder cities/<city>/ with this city.yaml."),
          h("li", {}, "Put the bindings dwd_air_temperature_area.yaml, pegelonline.yaml and uba_air_quality.yaml in providers/."),
          h("li", {}, "Run urbanium-twin build. The city appears here with everything the sources offer in its area."),
        ),
      ),
    );
  });
}

function comparisonDocument(cities, twins, capabilities) {
  return {
    schema_id: "urbanium.city-comparison/1",
    snapshot_generated_at: state.index.generated_at,
    data_mode: state.index.data_mode,
    note: "Registry support and snapshot coverage at the time of the snapshot; not a live health check.",
    cities: cities.map((c) => {
      const twin = twins.get(c.id);
      return {
        id: c.id,
        name: c.name,
        agents_answered: c.agents_answered,
        agents_total: c.agents_total,
        capabilities: capabilities.map((cap) => {
          const declared = twin ? twin.city.capabilities.find((x) => x.id === cap) : null;
          const layer = c.layers.find((l) => l.capability_id === cap) || null;
          return {
            id: cap,
            support: declared ? declared.support : "not_declared",
            notes: declared ? declared.notes || null : null,
            sources: twin ? twin.city.sources.filter((s) => s.capabilities.includes(cap)).map((s) => ({ id: s.id, provider: s.provider, status: s.status, licence: s.license.identifier || null })) : [],
            snapshot: layer ? { entity_count: layer.entity_count, availability: layer.availability, freshness: layer.freshness } : null,
          };
        }),
      };
    }),
  };
}

function exportComparison(cities, twins, capabilities) {
  const blob = new Blob([JSON.stringify(comparisonDocument(cities, twins, capabilities), null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = h("a", { href: url, download: `urbanium-city-comparison-${state.index.generated_at.slice(0, 10)}.json` });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function yamlExample(twin) {
  const c = twin.city;
  const lines = [
    `id: ${c.id}`,
    `name: ${c.name}`,
    `timezone: ${c.timezone}`,
    "area:",
    `  south: ${c.area.south}`,
    `  west: ${c.area.west}`,
    `  north: ${c.area.north}`,
    `  east: ${c.area.east}`,
    ...(c.area.surroundings_km ? [`  surroundings_km: ${c.area.surroundings_km}`] : []),
    "capabilities:",
    ...c.capabilities.map((x) => `  - id: ${x.id}\n    support: ${x.support}`),
    "sources:",
    ...c.sources.map((s) => `  - id: ${s.id}\n    capabilities: [${s.capabilities.join(", ")}]`),
  ];
  return lines.join("\n");
}

window.addEventListener("resize", () => {
  if (state.view === "graph" && state.twin) renderGraph();
});

start();

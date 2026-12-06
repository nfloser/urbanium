/* Urbanium Twin Explorer: a static client for urbanium.twin-snapshot/1. */
"use strict";

const SNAPSHOT_SCHEMA = "urbanium.twin-snapshot/1";
const INDEX_SCHEMA = "urbanium.twin-index/1";
const DATA = "data/";

const QUANTITY = {
  air_temperature: { label: "Lufttemperatur", unit: "°C", short: "°" },
  water_level: { label: "Wasserstand", unit: "cm", short: " cm" },
  alert_mentions: { label: "Nennung in Störungsmeldungen", unit: "", short: "" },
  air_quality_index: { label: "Luftqualitätsindex des UBA", unit: "", short: "" },
  no2: { label: "Stickstoffdioxid (NO₂)", unit: "µg/m³", short: " µg/m³" },
  pm10: { label: "Feinstaub PM10", unit: "µg/m³", short: " µg/m³" },
  pm2_5: { label: "Feinstaub PM2,5", unit: "µg/m³", short: " µg/m³" },
  o3: { label: "Ozon (O₃)", unit: "µg/m³", short: " µg/m³" },
  so2: { label: "Schwefeldioxid (SO₂)", unit: "µg/m³", short: " µg/m³" },
  median_departure_delay: { label: "Mittlere Verspätung der Abfahrten (Median)", unit: "min", short: " min" },
  departures: { label: "Abfahrten mit Verspätungsangabe", unit: "", short: "" },
  max_departure_delay: { label: "Größte Verspätung", unit: "min", short: " min" },
  late_departure_share: { label: "Anteil mindestens 5 Minuten verspätet", unit: "%", short: " %" },
  warning_level: { label: "Höchste aktive Warnstufe des DWD", unit: "", short: "" },
  precipitation: { label: "Niederschlag in 10 Minuten", unit: "mm", short: " mm" },
  bikes_available: { label: "Freie Leihräder", unit: "Räder", short: "" },
  docks_available: { label: "Freie Stellplätze", unit: "", short: "" },
  not_renting: { label: "Verleih an dieser Station ausgesetzt", unit: "", short: "" },
  active_warnings: { label: "Aktive Warnungen", unit: "", short: "" },
  expected_warnings: { label: "Vorabinformationen", unit: "", short: "" },
};
/* DWD's four warning levels; 0 = no active warning. Colours are Urbanium's own. */
const WARN_LEVEL = ["keine Warnung", "Wetterwarnung", "markantes Wetter", "Unwetterwarnung", "extremes Unwetter"];
const WARN_COLOR = ["#9aa4ad", "#e8c33a", "#e48a2a", "#c8312b", "#7d1f6e"];
/* Delay scale in minutes: on time, slightly late, late. */
const DELAY_RAMP = [[0, [43, 156, 110]], [2, [227, 181, 59]], [5, [217, 101, 59]], [10, [156, 43, 69]]];
/* UBA's five index classes, 0 = very good. The colours are Urbanium's own sequential scale. */
const AIR_CLASS = ["sehr gut", "gut", "mäßig", "schlecht", "sehr schlecht"];
const AIR_COLOR = ["#2b9c6e", "#8cc152", "#e3b53b", "#d9653b", "#9c2b45"];
const LAYER_LABEL = {
  air_temperature: "Lufttemperatur",
  water_level: "Wasserstand",
  alert_mentions: "Haltestellen in Störungsmeldungen",
  air_quality_index: "Luftqualität",
  median_departure_delay: "Verspätungen an Stationen",
  warning_level: "Wetterwarnungen",
  precipitation: "Niederschlag",
  bikes_available: "Leihräder",
};
const CAPABILITY = {
  weather: "Wetter",
  river_level: "Wasserstand",
  realtime_transport: "Nahverkehr in Echtzeit",
  air_quality: "Luftqualität",
  transit_delays: "Verspätungen im Nahverkehr",
  weather_warnings: "Wetterwarnungen",
  precipitation: "Niederschlag",
  bike_sharing: "Leihräder",
  flood_areas: "Überschwemmungsgebiete",
  open_data_catalog: "Open-Data-Katalog",
};
const ENTITY_KIND = {
  weather_station: "Wetterstation",
  river_gauge: "Pegel",
  transport_stop: "Haltestelle, in Störungsmeldung genannt",
  air_quality_station: "Luftmessstation",
  transit_station: "Station mit aktuellen Abfahrten",
  warn_cell: "Warngebiet des DWD",
  rain_gauge: "Niederschlagsmesser",
  bike_station: "Leihradstation",
  water_body: "Gewässer",
  flood_area: "Festgesetztes Überschwemmungsgebiet",
  discovery_area: "Suchgebiet",
};
const SUPPORT = {
  configured: "konfiguriert",
  candidate: "wird geprüft",
  unknown: "ungeklärt",
  unavailable: "nicht verfügbar",
};
const AVAILABILITY = { available: "liefert Daten", degraded: "liefert teilweise", unavailable: "liefert keine Daten" };
const FRESHNESS = { fresh: "aktuell", stale: "veraltet", no_data: "keine Daten", last_known: "zuletzt bekannt" };
const PREDICATE = {
  located_in: "liegt im Suchgebiet",
  located_near: "liegt im Umland von",
  on_water_body: "misst am Gewässer",
  nearest_weather_station: "nächste Wetterstation",
  in_reference_area: "liegt im Gebiet",
  near_reference_area: "liegt am Rand von",
};
const INVERSE = {
  located_in: "enthält",
  located_near: "hat im Umland",
  on_water_body: "gemessen von Pegel",
  nearest_weather_station: "nächster Pegel dazu",
  in_reference_area: "enthält",
  near_reference_area: "hat am Rand",
};
const ATTRIBUTE = {
  station_id: "Stationskennung",
  elevation_m: "Höhe",
  state: "Bundesland",
  inventory_until: "Im Inventar bis",
  uuid: "PEGELONLINE-UUID",
  number: "Pegelnummer",
  water: "Gewässer",
  agency: "Zuständiges Amt",
  river_km: "Flusskilometer",
  gauge_zero_m: "Pegelnullpunkt",
  stop_id: "Haltestellen-ID",
  alert_count: "Anzahl Meldungen",
  alert_ids: "Meldungs-IDs",
  alert_text: "Meldung",
  mnw_cm: "Mittleres Niedrigwasser (MNW)",
  mw_cm: "Mittelwasser (MW)",
  mhw_cm: "Mittleres Hochwasser (MHW)",
  station_code: "Stationscode",
  city: "Ort",
  network: "Messnetz",
  setting: "Umgebung",
  station_type: "Stationsart",
  street: "Adresse",
  operator: "Betreiber",
  capacity: "Stellplätze insgesamt",
  warncell_id: "Warncell-ID",
  position: "Kartenposition",
  warning_events: "Aktive Warnungen",
  warning_text: "Überschrift",
  warning_until: "Gültig bis",
  expected_events: "Vorabinformationen",
};
const PROBLEM = {
  insufficient_aligned_stations: "Zu wenige Stationen mit gemeinsamem Messzeitpunkt. Für einen fairen Vergleich braucht es mindestens drei.",
  weather_unavailable: "Die Wetterquelle hat in diesem Lauf keine Daten geliefert.",
  river_level_unavailable: "Die Pegelquelle hat in diesem Lauf keine Daten geliefert.",
  trend_not_determinable: "Für einige Pegel fehlt ein Messwert von vor etwa sechs Stunden.",
  source_degraded: "Die Quelle hat nur teilweise geliefert.",
  mixed_units: "Die Werte kommen in unterschiedlichen Einheiten.",
  realtime_transport_unavailable: "Der Nahverkehrs-Feed hat in diesem Lauf keine Daten geliefert.",
  precipitation_unavailable: "Die Niederschlagsdaten des DWD kamen in diesem Lauf nicht an.",
  no_complete_hour: "Kein Niederschlagsmesser hat alle sechs Zehn-Minuten-Werte der Stunde geliefert.",
  air_quality_unavailable: "Die Luftdaten des Umweltbundesamts kamen in diesem Lauf nicht an.",
  no_index: "Keine Station hat in diesem Lauf einen Index geliefert.",
  flood_areas_unavailable: "Die Umrisse der Überschwemmungsgebiete kamen in diesem Lauf nicht an.",
  weather_warnings_unavailable: "Die Warnungen des DWD kamen in diesem Lauf nicht an; nur gemessener Regen zählt.",
  no_characteristic_values: "Für keinen Pegel dieser Stadt sind die langjährigen Kennwerte MNW, MW und MHW veröffentlicht.",
};
const LEVEL_CLASS = {
  above_mhw: "über dem mittleren Hochwasser (MHW)",
  mw_to_mhw: "zwischen Mittelwasser und mittlerem Hochwasser",
  mnw_to_mw: "zwischen mittlerem Niedrigwasser und Mittelwasser",
  below_mnw: "unter dem mittleren Niedrigwasser (MNW)",
  no_reference: "ohne veröffentlichte Kennwerte",
};
const TREND = { rising: "steigt", falling: "fällt", steady: "gleichbleibend", unknown: "kein Vergleichswert" };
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
  return n.toLocaleString("de-DE", digits === undefined ? { maximumFractionDigits: 2 } : { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function signed(value) {
  const n = Number(value);
  return (n > 0 ? "+" : n < 0 ? "−" : "±") + num(Math.abs(n));
}

function timeFormat(options) {
  const zone = state.twin ? state.twin.city.timezone : "Europe/Berlin";
  return new Intl.DateTimeFormat("de-DE", { timeZone: zone, ...options });
}
const clock = (iso) => timeFormat({ hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
const dateTime = (iso) => timeFormat({ day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

function valueText(entity, withUnit = true) {
  if (!entity.latest) return "–";
  if (entity.latest.quantity_id === "bikes_available") {
    const n = Number(entity.latest.value);
    return withUnit ? `${n} ${n === 1 ? "Rad" : "Räder"}` : String(n);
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
  if (entity.latest.quantity_id === "alert_mentions") {
    const n = Number(entity.latest.value);
    return withUnit ? `${n} ${n === 1 ? "Meldung" : "Meldungen"}` : String(n);
  }
  const q = QUANTITY[entity.latest.quantity_id];
  const digits = entity.latest.quantity_id === "air_temperature" ? 1 : entity.latest.quantity_id === "precipitation" ? 1 : 0;
  const text = num(entity.latest.value, digits);
  return withUnit && q ? text + q.short : text;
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
  const short = { no2: "NO₂", pm10: "PM10", pm2_5: "PM2,5", o3: "O₃", so2: "SO₂" };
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
    showNotice("Die Twin-Daten fehlen. Lokal erzeugen mit: urbanium-twin build --out demo/explorer/data", "error");
    return;
  }
  if (state.index.schema_id !== INDEX_SCHEMA || !state.index.cities.length) {
    showNotice("Die Twin-Daten haben ein unbekanntes Format oder enthalten keine Stadt.", "error");
    return;
  }
  if (state.index.data_mode === "synthetic") {
    showNotice("Beispieldaten: Diese Werte sind erfunden und zeigen nur, wie der Explorer funktioniert. Es sind keine echten Messungen.");
  } else if (state.index.data_mode === "replay") {
    showNotice("Aufzeichnung: echte Messwerte, aber nicht live. Stand siehe oben rechts.");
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
    showNotice(`Die Daten für diese Stadt konnten nicht geladen werden (${error.message}).`, "error");
    return;
  }
  if (twin.schema_id !== SNAPSHOT_SCHEMA) {
    showNotice("Der Snapshot dieser Stadt hat ein unbekanntes Format.", "error");
    return;
  }
  state.twin = twin;
  state.cityId = cityId;
  state.selected = null;
  for (const button of document.querySelectorAll("#cities button")) {
    button.setAttribute("aria-pressed", String(button.dataset.city === cityId));
  }
  syncUrl();
  document.title = `${twin.city.name}: Urbanium Twin Explorer`;
  document.getElementById("stamp").textContent = `Stand ${timeFormat({ day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(twin.generated_at))}`;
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

function renderCitySwitch() {
  const nav = document.getElementById("cities");
  nav.replaceChildren(
    ...state.index.cities.map((city) =>
      h("button", { type: "button", "data-city": city.id, "aria-pressed": "false", onclick: () => loadCity(city.id) }, city.name),
    ),
  );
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
    const withData = state.twin.entities.filter((e) => e.capability_id === layer.capability_id && e.latest).length;
    let meta = layer.discovery_status === "unavailable"
      ? "Suche fehlgeschlagen"
      : layer.capability_id === "realtime_transport"
        ? transitMeta(layer)
        : layer.capability_id === "bike_sharing"
          ? bikeMeta(layer)
        : layer.capability_id === "transit_delays"
          ? delayMeta(layer)
          : layer.capability_id === "weather_warnings"
            ? warnMeta(layer)
        : layer.entity_count === 0
          ? "Keine Messstellen im Suchgebiet gefunden"
          : `${layer.entity_count} Messstellen gefunden, ${withData} mit Werten`;
    const ring = state.twin.entities.filter((e) => e.capability_id === layer.capability_id && e.in_surroundings).length;
    if (ring) meta += `, davon ${ring} im Umland`;
    if (layer.carried_over) {
      meta += `. ${layer.carried_over} Werte sind zuletzt bekannte Werte (ältester von ${dateTime(layer.carried_over_from)}), weil die Quelle diesmal nichts geliefert hat`;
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
        h("span", { class: "layer-name" }, h("span", { class: "swatch " + ({ river_level: "gauge", realtime_transport: "transit", air_quality: "air", transit_delays: "delay", weather_warnings: "warn", precipitation: "rain", bike_sharing: "bike" }[layer.capability_id] || "temp") }), q.label),
        h("span", { class: "layer-meta" }, `${source ? source.provider : layer.source_id}`),
        h("span", { class: "layer-meta" + (problem ? " problem" : "") }, meta + (problem && layer.error ? `. ${sourceNote(layer.error)}` : "")),
      ),
    );
  });
  for (const layer of state.twin.area_layers || []) {
    const source = sourceOf(layer.source_id);
    const meta = layer.availability === "available"
      ? `${layer.area_count} ${layer.area_count === 1 ? "Gebiet" : "Gebiete"}, vereinfachter Umriss; rechtlich gilt die Karte der Verordnung`
      : layer.carried_over
        ? `Quelle diesmal nicht erreichbar; ${layer.carried_over} Umrisse aus einem früheren Stand`
        : "Quelle diesmal nicht erreichbar";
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
          h("input", { type: "checkbox", checked: state.shown.has(key), onchange: (e) => toggleOverlay(key, e.target.checked) }),
          h("span", { class: "layer-name" }, h("span", { class: "swatch hazard" }), overlay.title),
          h("span", { class: "layer-meta" }, overlay.attribution),
          overlay.description ? h("span", { class: "layer-meta" }, `Karte der Quelle, nur zur Einordnung: ${overlay.description}`) : null,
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
        h("span", { class: "layer-name" }, h("span", { class: "swatch rel" }), "Beziehungen"),
        h("span", { class: "layer-meta" }, "Pegel zur nächsten Wetterstation, abgeleitet"),
      ),
    ),
  );
  list.replaceChildren(...items);
}

/* Says how old the source's newest value is when the layer is stale, e.g. a feed frozen for days. */
function sourceAge(layer) {
  if (layer.freshness !== "stale" || !layer.newest_observation_at) return "";
  const minutes = Math.round((new Date(state.twin.generated_at) - new Date(layer.newest_observation_at)) / 60000);
  const span = minutes >= 2880 ? `${Math.round(minutes / 1440)} Tagen` : minutes >= 120 ? `${Math.round(minutes / 60)} Stunden` : `${minutes} Minuten`;
  return `Veraltet: Der neueste Wert der Quelle ist von ${dateTime(layer.newest_observation_at)}, also vor ${span}`;
}

function bikeMeta(layer) {
  const s = layer.summary || {};
  if (s.stations_in_area === undefined) return `${layer.entity_count} Stationen`;
  const shown = Number(s.stations_shown);
  const total = Number(s.stations_in_area);
  return `${shown < total ? `Die ${shown} Stationen nächst der Mitte von ${total} im Suchgebiet` : `${total} Stationen im Suchgebiet`}, dort ${s.bikes_at_shown_stations} freie Räder`;
}

function warnMeta(layer) {
  const s = layer.summary || {};
  const cells = Number(s.cells_in_area ?? layer.entity_count);
  const warned = Number(s.cells_with_active_warning || 0);
  if (!cells) return "Kein Warngebiet des DWD deckt das Suchgebiet ab";
  return `${cells} ${cells === 1 ? "Warngebiet" : "Warngebiete"} des DWD, ${warned ? `${warned} mit aktiver Warnung` : "derzeit ohne aktive Warnung"}`;
}

function delayMeta(layer) {
  const s = layer.summary || {};
  const total = s.stations_with_departures;
  const parts = [
    layer.entity_count
      ? `Die ${layer.entity_count} Stationen mit der größten mittleren Verspätung${total !== undefined ? ` von ${total} mit Abfahrten` : ""} in den nächsten 30 Minuten`
      : "Keine Station mit genug Abfahrten mit Verspätungsangabe",
  ];
  if (s.network_median_delay !== undefined) parts.push(`im ganzen Gebiet Median ${num(s.network_median_delay, 1)} min, ${num(s.network_late_share)} % mindestens 5 Minuten verspätet`);
  const canceled = Number(s.canceled_trips || 0);
  if (canceled) parts.push(`${canceled} ${canceled === 1 ? "Fahrt" : "Fahrten"} im Feed als ausgefallen gemeldet`);
  return parts.join("; ");
}

function transitMeta(layer) {
  const alerts = layer.summary ? layer.summary.active_service_alerts : undefined;
  if (layer.entity_count === 0) {
    return alerts !== undefined
      ? `Der Feed enthält gerade ${alerts} Meldungen; keine nennt eine Haltestelle im Suchgebiet (sie beziehen sich etwa auf Linien oder Fahrten)`
      : "Keine Haltestelle im Suchgebiet wird gerade in einer Meldung genannt";
  }
  return `${layer.entity_count} Haltestellen im Suchgebiet in aktuellen Meldungen genannt${alerts !== undefined ? ` (${alerts} Meldungen im Feed)` : ""}`;
}

/* Known provider diagnostics in plain German; anything else is shown as sent. */
function sourceNote(message) {
  const unresolved = /(\d+) of (\d+) alert stop ids are not in the static GTFS inventory/.exec(message);
  if (unresolved) return `${unresolved[1]} von ${unresolved[2]} in Meldungen genannten Haltestellen-IDs fehlen im Fahrplandatensatz und erscheinen nicht auf der Karte`;
  const gauges = /(\d+) of (\d+) gauges returned no water levels/.exec(message);
  if (gauges) return `${gauges[1]} von ${gauges[2]} Pegeln haben diesmal keine Werte geliefert`;
  const cellsFailed = /(\d+) warn cell\(s\) could not be read/.exec(message);
  if (cellsFailed) return `${cellsFailed[1]} Warngebiete konnten nicht gelesen werden`;
  const incomplete = /ignored (\d+) incomplete warning\(s\)/.exec(message);
  if (incomplete) return `${incomplete[1]} Warnung(en) ohne verwertbare Warnstufe übersprungen`;
  const noStatus = /(\d+) of (\d+) stations have no status/.exec(message);
  if (noStatus) return `${noStatus[1]} von ${noStatus[2]} Stationen ohne aktuellen Status`;
  const unknownStops = /(\d+) of (\d+) stop ids with departures are not in the static GTFS/.exec(message);
  if (unknownStops) return `${unknownStops[1]} von ${unknownStops[2]} Haltestellen-IDs mit Abfahrten fehlen im Fahrplandatensatz und zählen nicht mit`;
  const noDelay = /no published departure delay in the window \((\d+) departures without delay(?:; (\d+) trip updates with (\d+) timed stop events; feed (\d+) min old)?\)/.exec(message);
  if (noDelay) {
    const detail = noDelay[2] !== undefined ? ` Der Feed enthält ${noDelay[2]} Fahrtaktualisierungen und ist ${noDelay[4]} Minuten alt.` : "";
    return `Der Feed nennt für die nächsten 30 Minuten keine Verspätung (${noDelay[1]} Abfahrten ohne Angabe); daraus folgt nicht, dass alles pünktlich ist.${detail}`;
  }
  const silent = /(\d+) of (\d+) stations reported nothing/.exec(message);
  if (silent) return `${silent[1]} von ${silent[2]} Luftmessstationen haben im Zeitfenster nichts gemeldet`;
  const rainGauges = /(\d+) of (\d+) rain gauges returned no values/.exec(message);
  if (rainGauges) return `${rainGauges[1]} von ${rainGauges[2]} Niederschlagsmessern haben diesmal keine Werte geliefert`;
  const stations = /(\d+) of (\d+) stations returned no air temperature/.exec(message);
  if (stations) return `${stations[1]} von ${stations[2]} Stationen haben diesmal keine Werte geliefert`;
  return `Hinweis der Quelle: ${message}`;
}

function toggleOverlay(key, visible) {
  if (visible) state.shown.add(key);
  else state.shown.delete(key);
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
    h("summary", {}, "Wie berechnet?"),
    h(
      "dl",
      {},
      rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]),
      h("dt", {}, "Agent"),
      h("dd", {}, `${run.component_id}, Version ${run.version}`),
      h("dt", {}, "Eingaben"),
      h("dd", {}, run.inputs.map((c) => CAPABILITY[c] || c).join(", ")),
      r ? [h("dt", {}, "Berechnet"), h("dd", {}, dateTime(r.provenance.executed_at))] : null,
    ),
  );
}

function problemText(run) {
  if (!run.resolved) {
    const missing = run.unresolved.map((u) => CAPABILITY[u.capability_id] || u.capability_id).join(", ");
    return `Für ${state.twin.city.name} nicht verfügbar: Die Stadt bietet ${missing} nicht an.`;
  }
  if (!run.run) return "Nicht ausgeführt: In diesem Lauf kamen keine Messdaten für diese Auswertung an.";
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
          h("h3", {}, ringCount(out.values.map((v) => v.entity)) ? "Temperaturunterschied in Stadt und Umland" : "Temperaturunterschied in der Stadt"),
          h(
            "p",
            {},
            `Um ${clock(out.observed_at)} Uhr liegen zwischen ${out.station_count} Stationen${ringCount(out.values.map((v) => v.entity)) ? ` (davon ${ringCount(out.values.map((v) => v.entity))} im Umland)` : ""} ${num(out.spread, 1)} Grad. Am kühlsten ist es an `,
            entityButton(out.min.entity),
            ` (${num(out.min.value, 1)} °C), am wärmsten an `,
            entityButton(out.max.entity),
            ` (${num(out.max.value, 1)} °C).`,
          ),
          out.not_aligned.length ? h("p", { class: "hint" }, `${out.not_aligned.length} Station(en) ohne Wert zu diesem Zeitpunkt bleiben außen vor.`) : null,
          spreadRun.run.problems.length ? h("p", { class: "hint" }, problemText(spreadRun)) : null,
          howBlock(spreadRun, [
            ["Regel", "Nur Stationen mit demselben Messzeitpunkt, mindestens drei. Nichts wird interpoliert."],
            ["Mittelwert", `${num(out.mean, 2)} °C`],
            ["Grenze", "Unterschiede spiegeln auch Höhe und Umgebung der Stationen. Das ist allein kein Nachweis einer Wärmeinsel."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, "Temperaturunterschied in der Stadt"), h("p", {}, problemText(spreadRun)), howBlock(spreadRun, [["Regel", "Nur Stationen mit demselben Messzeitpunkt, mindestens drei."]])));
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
          h("h3", {}, "Pegel in den letzten sechs Stunden"),
          h("p", {}, moving ? `${moving} von ${gauges.length} Pegeln bewegen sich deutlich.` : `Alle ${gauges.length} Pegel sind weitgehend gleichbleibend.`),
          h("ul", {}, gauges.filter((g) => g.trend !== "steady").map(trendItem)),
          gauges.some((g) => g.trend === "steady")
            ? h(
                "details",
                { class: "more" },
                h("summary", {}, `${gauges.filter((g) => g.trend === "steady").length} gleichbleibende Pegel`),
                h("ul", {}, gauges.filter((g) => g.trend === "steady").map(trendItem)),
              )
            : null,
          trendRun.run.problems.length ? h("p", { class: "hint" }, problemText(trendRun)) : null,
          howBlock(trendRun, [["Regel", `Letzter Wert minus Messwert von vor ${out.window_hours} Stunden (±${out.tolerance_minutes} Minuten). Ab ${out.threshold_cm} cm steigend oder fallend.`]]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, "Pegel in den letzten sechs Stunden"), h("p", {}, problemText(trendRun))));
    }
  }
  const nearRun = agent("transit_near_high_water");
  if (nearRun) {
    const title = "Hochwasser und Störungsmeldungen in der Nähe";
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
              ? `${out.pairs.length} Haltestelle(n) aus aktuellen Störungsmeldungen liegen höchstens ${num(out.radius_km, 1)} km von einem Pegel über seinem mittleren Hochwasser. Zum Prüfen, nicht als Ursache.`
              : out.gauges_above_mhw.length
                ? `${out.gauges_above_mhw.length} Pegel liegen über ihrem mittleren Hochwasser, aber keine in Störungsmeldungen genannte Haltestelle liegt im Umkreis von ${num(out.radius_km, 1)} km.`
                : `Kein Pegel liegt über seinem mittleren Hochwasser; es gibt nichts abzugleichen.`,
          ),
          out.pairs.length
            ? h("ul", {}, out.pairs.map((x) => h("li", {}, entityButton(x.stop), ` ${num(x.distance_km, 1)} km von `, entityButton(x.gauge), ` (${num(x.level_cm)} cm, MHW ${num(x.mhw_cm)} cm)`)))
            : null,
          howBlock(nearRun, [
            ["Regel", `Pegel mit letztem Wert über MHW und Haltestellen, die eine aktuelle Störungsmeldung nennt, im Umkreis von ${num(out.radius_km, 1)} km (Luftlinie).`],
            ["Grenze", "Zeigt räumliches Zusammentreffen zur Prüfung. Ob Hochwasser die Meldung verursacht hat, lässt sich daraus nicht ableiten."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(nearRun))));
    }
  }
  const rainRun = agent("precipitation_summary");
  if (rainRun) {
    const title = "Niederschlag in der letzten Stunde";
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
              ? [`Von ${clock(out.window_start)} bis ${clock(out.window_end)} Uhr hat es an ${out.wet_gauges} von ${out.gauge_count} Messern geregnet, am meisten an `, out.wettest.flatMap((id, i) => [i ? ", " : "", entityButton(id)]), ` (${num(out.max_mm, 1)} mm).`]
              : `Von ${clock(out.window_start)} bis ${clock(out.window_end)} Uhr ist an allen ${out.gauge_count} Messern kein Niederschlag gefallen.`,
          ),
          out.incomplete.length ? h("p", { class: "hint" }, `${out.incomplete.length} Messer mit Lücke in dieser Stunde bleiben ohne Summe.`) : null,
          rainRun.run.problems.length ? h("p", { class: "hint" }, problemText(rainRun)) : null,
          howBlock(rainRun, [
            ["Regel", "Summe der sechs Zehn-Minuten-Werte bis zum letzten Zeitpunkt, den die meisten Messer gemeldet haben. Fehlt ein Wert, gibt es keine Summe; eine Lücke gilt nicht als trocken."],
            ["Mittel", `${num(out.mean_mm, 2)} mm über alle vollständigen Messer`],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(rainRun))));
    }
  }
  const wetRun = agent("rain_and_rising_water");
  if (wetRun) {
    const title = "Steigende Pegel und Regen in der Nähe";
    const out = payload(wetRun);
    if (out) {
      const c = out.counts;
      const rising = c.rising_after_rain + c.rising_without_rain + c.rising_rain_unknown;
      const label = { rising_after_rain: "nach Regen", rising_without_rain: "ohne nennenswerten Regen", rising_rain_unknown: "Regen unbekannt" };
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            rising
              ? `${rising} Pegel steigen. ${c.rising_after_rain} davon nach mindestens ${num(out.rain_threshold_mm)} mm Regen am nächsten Messer im selben Zeitraum, ${c.rising_without_rain} ohne, bei ${c.rising_rain_unknown} ist der Regen unbekannt.`
              : "Kein Pegel steigt deutlich; es gibt nichts abzugleichen.",
          ),
          rising
            ? h(
                "ul",
                {},
                out.gauges
                  .filter((g) => g.result !== "not_rising")
                  .map((g) => h("li", {}, entityButton(g.gauge), ` +${num(g.change_cm)} cm, ${label[g.result]}`, g.rain_mm !== null ? ` (${num(g.rain_mm, 1)} mm an ` : "", g.rain_mm !== null ? entityButton(g.rain_gauge) : "", g.rain_mm !== null ? `, ${num(g.distance_km, 1)} km)` : "")),
              )
            : null,
          wetRun.run.problems.length ? h("p", { class: "hint" }, problemText(wetRun)) : null,
          howBlock(wetRun, [
            ["Regel", `Pegel mit steigendem Sechs-Stunden-Trend; Regensumme am nächsten Niederschlagsmesser bis ${num(out.radius_km)} km über genau diesen Zeitraum, nur wenn alle Zehn-Minuten-Werte da sind. Ab ${num(out.rain_threshold_mm)} mm „nach Regen“.`],
            ["Grenze", "Flüsse reagieren auf Regen weit flussaufwärts und mit Verzögerung. Das Zusammentreffen ist ein Hinweis zum Prüfen, keine Erklärung."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(wetRun))));
    }
  }
  const floodRun = agent("flood_area_exposure");
  if (floodRun) {
    const title = "Überschwemmungsgebiete bei Regen";
    const out = payload(floodRun);
    if (out) {
      const c = out.counts;
      const status = { attention: "Aufmerksamkeit", quiet: "ruhig", unknown: "Regen unbekannt" };
      const order = { attention: 0, unknown: 1, quiet: 2 };
      const areas = [...out.areas].sort((a, b) => order[a.status] - order[b.status] || b.exposed_count - a.exposed_count);
      const why = (a) => a.triggers.map((t) => (t === "rain_warning" ? "Regenwarnung des DWD" : `${num(a.rain_mm_last_hour, 1)} mm in einer Stunde gemessen`)).join(" und ");
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            c.attention
              ? `${c.attention} von ${areas.length} Gebieten verdienen gerade Aufmerksamkeit${out.rain_warning_events.length ? ` (aktive Warnung: ${out.rain_warning_events.join(", ")})` : ""}.`
              : `Keines der ${areas.length} Gebiete hat gerade eine Regenwarnung oder Starkregen in der Nähe${c.unknown ? `; bei ${c.unknown} fehlt ein vollständiger Regenwert in ${num(out.rain_radius_km)} km` : ""}.`,
          ),
          h(
            "ul",
            {},
            areas.map((a) =>
              h(
                "li",
                {},
                h("strong", {}, a.label),
                `: ${status[a.status]}${a.triggers.length ? `, ${why(a)}` : a.rain_mm_last_hour !== null ? `, ${num(a.rain_mm_last_hour, 1)} mm in der letzten Stunde an ` : ""}`,
                !a.triggers.length && a.rain_gauge ? entityButton(a.rain_gauge) : "",
                a.exposed_count
                  ? h("div", { class: "hint" }, `Darin oder höchstens ${out.near_m} m daneben: `, a.exposed.slice(0, 6).flatMap((e, i) => [i ? ", " : "", entityButton(e.entity)]), a.exposed_count > 6 ? ` und ${a.exposed_count - 6} weitere` : "")
                  : null,
              ),
            ),
          ),
          floodRun.run.problems.length ? h("p", { class: "hint" }, problemText(floodRun)) : null,
          howBlock(floodRun, [
            ["Regel", `Aufmerksamkeit, wenn eine aktive DWD-Warnung Regen oder Gewitter nennt oder ein Niederschlagsmesser bis ${num(out.rain_radius_km)} km vom Gebiet in der letzten vollständigen Stunde mindestens ${num(out.heavy_rain_mm)} mm gemessen hat (die Schwelle des DWD für Starkregen). Fehlt ein vollständiger Wert, heißt es „unbekannt“, nicht „trocken“.`],
            ["Gebiete", "Nach § 76 WHG festgesetzte Überschwemmungsgebiete (statistisch einmal in 100 Jahren überflutet). Gezeigt wird ein vereinfachter Umriss."],
            ["Grenze", "Ein Hinweis zum Hinschauen, keine Vorhersage einer Überflutung. Ob Wasser tatsächlich steigt, zeigen Pegel an genau diesen Gewässern."],
          ]),
        ),
      );
    } else {
      blocks.push(h("article", { class: "insight unanswered" }, h("h3", {}, title), h("p", {}, problemText(floodRun))));
    }
  }
  const airRun = agent("air_quality_overview");
  if (airRun) {
    const title = "Luftqualität im Stadtgebiet";
    const out = payload(airRun);
    if (out) {
      const order = ["very_good", "good", "moderate", "poor", "very_poor"];
      const parts = order.filter((k) => out.counts[k]).map((k) => `${out.counts[k]} ${AIR_CLASS[order.indexOf(k)]}`);
      const typeName = { Verkehr: "Verkehrsstationen", Hintergrund: "Hintergrundstationen", Industrie: "Industriestationen", unknown: "Stationen ohne Typangabe" };
      blocks.push(
        h(
          "article",
          { class: "insight" },
          h("h3", {}, title),
          h(
            "p",
            {},
            `Um ${clock(out.observed_at)} Uhr melden ${out.station_count} Stationen: ${parts.join(", ")}. Am schlechtesten (${AIR_CLASS[order.indexOf(out.worst_class)]}): `,
            out.worst.flatMap((id, i) => [i ? ", " : "", entityButton(id)]),
            ".",
          ),
          out.no2_by_station_type.length > 1
            ? h("p", {}, "Stickstoffdioxid zur selben Stunde: ", out.no2_by_station_type.map((g, i) => `${i ? ", " : ""}${typeName[g.station_type] || g.station_type} im Mittel ${num(g.mean, 0)} µg/m³ (${g.stations})`).join(""), ".")
            : null,
          out.not_aligned.length ? h("p", { class: "hint" }, `${out.not_aligned.length} Station(en) ohne Index zu dieser Stunde bleiben außen vor.`) : null,
          airRun.run.problems.length ? h("p", { class: "hint" }, problemText(airRun)) : null,
          howBlock(airRun, [
            ["Regel", "Die letzte Stunde, zu der die meisten Stationen einen Index gemeldet haben. Die Klassen stammen unverändert vom Umweltbundesamt."],
            ["Stationsart", "So, wie das Umweltbundesamt die Station einordnet (Verkehr, Hintergrund, Industrie)."],
            ["Grenze", "Beschreibt das Messnetz zu einer Stunde. Höhere Werte an Verkehrsstationen sind erwartbar und kein Nachweis einer bestimmten Ursache."],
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
    const title = "Pegel im Vergleich zu ihren Kennwerten";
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
              ? `${notable.length} von ${known.length} Pegeln mit Kennwerten liegen außerhalb ihres üblichen Bereichs.`
              : `Alle ${known.length} Pegel mit Kennwerten liegen in ihrem üblichen Bereich zwischen MNW und MHW.`,
          ),
          notable.length ? h("ul", {}, notable.map((g) => h("li", {}, entityButton(g.entity), `: ${num(g.latest.value)} cm, ${LEVEL_CLASS[g.class]}`))) : null,
          out.gauges.length > known.length ? h("p", { class: "hint" }, `${out.gauges.length - known.length} Pegel haben keine veröffentlichten Kennwerte.`) : null,
          howBlock(classRun, [["Regel", "Letzter Wert gegen die langjährigen Mittelwerte des Pegels selbst: MNW, MW und MHW, wie PEGELONLINE sie veröffentlicht. Fehlen sie, wird nichts geschätzt."]]),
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
      h("p", {}, `${s.provider}`, s.license.identifier ? `, Lizenz ${s.license.identifier}` : "", s.license.terms_url ? [" (", h("a", { href: s.license.terms_url, rel: "noopener" }, "Bedingungen"), ")"] : ""),
    ),
    h("p", { id: "map-credit" }, "Kartengrundlage © OpenStreetMap-Mitwirkende."),
    h("p", {}, h("a", { href: "https://github.com/nfloser/urbanium" }, "Quellcode auf GitHub"), ", ", h("a", { href: "catalog/" }, "Quellenkatalog")),
  );
}

/* Map -------------------------------------------------------------- */

function ensureMap() {
  if (state.map) return state.map;
  state.map = L.map("map", { zoomControl: true, attributionControl: true, zoomSnap: 0.25 });
  state.map.attributionControl.setPrefix(false);
  state.overlays = L.layerGroup().addTo(state.map);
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
  const legend = document.getElementById("legend");
  legend.replaceChildren(
    h("div", { class: "scale" }, "−10°", h("span", { class: "ramp", style: `background: linear-gradient(90deg, ${[-10, 0, 10, 20, 30].map(tempColor).join(",")})` }), "30°"),
    h("div", { class: "scale air-scale" }, "Luft sehr gut", AIR_CLASS.map((label, i) => h("span", { class: "air-step", style: `background:${AIR_COLOR[i]}`, title: label })), "sehr schlecht"),
    h("div", { class: "scale" }, "Verspätung 0", h("span", { class: "ramp", style: `background: linear-gradient(90deg, ${[0, 2, 5, 10].map(delayColor).join(",")})` }), "10 min"),
    h("div", {}, "Gestrichelt: veraltet oder zuletzt bekannt. Leer: keine Werte."),
  );
  return state.map;
}

const OSM = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>-Mitwirkende';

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
  document.getElementById("map-credit").textContent = vector ? "Kartengrundlage © OpenStreetMap-Mitwirkende, Protomaps, selbst gehostet." : "Kartengrundlage © OpenStreetMap-Mitwirkende, © CARTO.";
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
    const layer = L.tileLayer.wms(overlay.url, { layers: overlay.layers, format: "image/png", transparent: true, opacity: overlay.opacity, attribution: overlay.attribution, maxZoom: 19 });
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
      () => h("div", {}, h("strong", {}, area.label), h("div", {}, ENTITY_KIND[area.entity_type] || area.entity_type), h("div", {}, exposed.length ? `${exposed.length} Messstellen oder Stationen darin oder am Rand` : "Keine gefundene Messstelle darin")),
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

  for (const group of siteGroups(twin.entities.filter((e) => !state.hidden.has(e.capability_id)))) {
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
  const classes = ["mk", { river_gauge: "mk-gauge", transport_stop: "mk-transit", air_quality_station: "mk-air", transit_station: "mk-delay", warn_cell: "mk-warn", rain_gauge: "mk-rain", bike_station: "mk-bike" }[entity.entity_type] || "mk-temp"];
  if (group.every((e) => e.freshness === "stale")) classes.push("stale");
  if (group.every((e) => e.freshness === "last_known")) classes.push("lastknown");
  if (group.every((e) => e.in_surroundings)) classes.push("ring");
  if (group.some((e) => { const c = levelClassFor(e.id); return c && c.class === "above_mhw"; })) classes.push("high");
  if (group.every((e) => e.freshness === "no_data")) classes.push("nodata");
  if (group.some((e) => e.id === state.selected)) classes.push("selected");
  let style = "";
  if (entity.entity_type === "weather_station" && entity.latest) style = ` style="--c:${tempColor(entity.latest.value)}"`;
  if (entity.entity_type === "air_quality_station" && entity.latest) style = ` style="--c:${airColor(entity.latest.value)}"`;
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
    h("span", { class: "v" }, entity.latest ? `${valueText(entity, false)} ${q ? q.unit : entity.latest.unit}` : "Keine Werte"),
    entity.latest ? h("div", { class: "t" }, `${q ? q.label : ""}, gemessen ${dateTime(entity.latest.observed_at)}, ${FRESHNESS[entity.freshness]}`) : h("div", { class: "t" }, "Im Inventar gelistet, aber ohne aktuelle Messung"),
    entity.carried_over_from ? h("div", { class: "t" }, `${carriedText(entity)}; die Quelle hat diesmal nichts geliefert`) : null,
    entity.entity_type === "air_quality_station" && companionText(entity) ? h("div", { class: "t" }, companionText(entity)) : null,
    entity.entity_type === "transit_station" ? h("div", { class: "t" }, delayText(entity)) : null,
    entity.entity_type === "warn_cell" && entity.attributes.warning_text ? h("div", { class: "t quote" }, `${entity.attributes.warning_text}${entity.attributes.warning_until ? `, bis ${dateTime(entity.attributes.warning_until)}` : ""}`) : null,
    entity.entity_type === "warn_cell" && entity.attributes.expected_events ? h("div", { class: "t" }, `Vorabinformation: ${entity.attributes.expected_events}`) : null,
    entity.entity_type === "warn_cell" ? h("div", { class: "t" }, "Gilt für das ganze Warngebiet; der Punkt markiert nur seine Mitte.") : null,
    entity.attributes.alert_text ? h("div", { class: "t quote" }, `„${entity.attributes.alert_text}“`) : null,
    entity.entity_type === "transport_stop" ? h("div", { class: "t" }, "Genannt heißt nicht zwingend betroffen.") : null,
    entity.in_surroundings ? h("div", { class: "t" }, `Im Umland, außerhalb des Stadtgebiets`) : null,
    h("div", { class: "t" }, (sourceOf(entity.source_id) || {}).provider || entity.source_id),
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
      h("div", {}, h("p", { class: "kind" }, (ENTITY_KIND[entity.entity_type] || entity.entity_type) + (entity.in_surroundings ? " im Umland" : "")), h("h2", {}, entity.label)),
      h("button", { type: "button", class: "close", onclick: () => select(entity.id), "aria-label": "Auswahl aufheben" }, "Schließen"),
    ),
    entity.latest
      ? h("div", {}, h("div", { class: "reading" }, h("span", { class: "big" }, valueText(entity, false)), h("span", { class: "unit" }, q ? q.unit : entity.latest.unit)), h("p", { class: "when" }, `${q ? q.label : ""}, gemessen ${dateTime(entity.latest.observed_at)}`, h("span", { class: `fresh fresh-${entity.freshness}` }, FRESHNESS[entity.freshness])))
      : h("p", { class: "when" }, "Diese Messstelle steht im Inventar der Quelle, hat in diesem Lauf aber keine Werte geliefert.", h("span", { class: "fresh fresh-no_data" }, FRESHNESS.no_data)),
    entity.carried_over_from
      ? h("p", { class: "carried" }, `${carriedText(entity)}. Im aktuellen Lauf hat die Quelle nichts geliefert, deshalb fließt er in keine Auswertung ein.`)
      : null,
    companionSection(entity),
    historySection(entity),
    derivedNotes(entity),
    relationList(entity),
    h(
      "section",
      {},
      h("h3", {}, "Merkmale"),
      h(
        "dl",
        { class: "facts" },
        Object.entries(entity.attributes).flatMap(([k, v]) => [h("dt", {}, ATTRIBUTE[k] || k), h("dd", {}, attributeText(k, v))]),
        h("dt", {}, "Lage"),
        h("dd", {}, `${num(entity.latitude, 4)} N, ${num(entity.longitude, 4)} O`),
      ),
    ),
    h(
      "section",
      {},
      h("h3", {}, "Herkunft"),
      h(
        "dl",
        { class: "facts" },
        h("dt", {}, "Quelle"),
        h("dd", {}, source ? source.provider : entity.source_id),
        source && source.license ? [h("dt", {}, "Lizenz"), h("dd", {}, source.license.identifier || "siehe Bedingungen", source.license.terms_url ? [" (", h("a", { href: source.license.terms_url, rel: "noopener" }, "Bedingungen"), ")"] : "")] : null,
        entity.evidence.flatMap((ev) => [h("dt", {}, "Datensatz"), h("dd", {}, shortRecord(ev.record_id)), h("dt", {}, "Abgerufen"), h("dd", {}, dateTime(ev.retrieved_at))]),
        h("dt", {}, "Kennung"),
        h("dd", {}, entity.id),
      ),
    ),
  ].filter(Boolean));
}

function carriedText(entity) {
  return entity.carried_over_source === "archive"
    ? `Letzter archivierter Wert, gemessen ${dateTime(entity.carried_over_from)}`
    : `Vom Stand ${dateTime(entity.carried_over_from)} übernommen`;
}

function companion(entity, quantity) {
  return (entity.companions || []).find((c) => c.quantity_id === quantity) || null;
}

function delayText(entity) {
  const n = companion(entity, "departures");
  const late = companion(entity, "late_departure_share");
  const max = companion(entity, "max_departure_delay");
  return [n ? `${n.value} Abfahrten` : null, late ? `${num(late.value)} % ab 5 min verspätet` : null, max ? `höchstens ${num(max.value, 1)} min` : null].filter(Boolean).join(" · ");
}

function companionSection(entity) {
  if (!entity.companions || !entity.companions.length) return null;
  return h(
    "section",
    {},
    h("h3", {}, "Gemeldete Werte"),
    h(
      "dl",
      { class: "facts" },
      entity.companions.flatMap((c) => {
        const q = QUANTITY[c.quantity_id];
        const unit = c.unit === "1" ? "" : ` ${c.unit}`;
        return [h("dt", {}, q ? q.label : c.quantity_id), h("dd", {}, `${num(c.value)}${unit}, ${clock(c.observed_at)} Uhr`)];
      }),
    ),
    entity.entity_type === "air_quality_station"
      ? h("p", { class: "hint" }, "So, wie das Umweltbundesamt sie für den Index verwendet. Aktuelle Werte sind vorläufig und werden später durch geprüfte ersetzt.")
      : entity.entity_type === "transit_station"
        ? h("p", { class: "hint" }, "Abfahrten aller Steige dieser Station von 5 Minuten vor bis 30 Minuten nach dem Stand des Feeds, mit der Verspätung, die der VBB-Echtzeitfeed dazu veröffentlicht. Abfahrten ohne Angabe zählen nicht mit; geschätzt wird nichts.")
        : null,
  );
}

function attributeText(key, value) {
  if (key === "elevation_m") return `${num(value)} m`;
  if (key === "gauge_zero_m") return `${num(value, 2)} m über NHN`;
  if (key === "river_km") return `km ${num(value, 1)}`;
  if (key.endsWith("_cm")) return `${num(value)} cm`;
  if (key === "inventory_until") return new Date(value).toLocaleDateString("de-DE");
  if (key === "warning_until") return dateTime(value);
  if (key === "position" && value === "bbox_centre") return "Mitte des veröffentlichten Umrisses, kein Messort";
  return String(value);
}

function shortRecord(record) {
  const parts = record.split(":");
  const hash = parts.pop();
  return /^[0-9a-f]{64}$/.test(hash) ? `${parts.join(":")}, Prüfsumme ${hash.slice(0, 12)}…` : record;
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
    add("Wetter", active.length ? `${active[0].attributes.warning_events || WARN_LEVEL[Number(active[0].latest.value)]} (${WARN_LEVEL[Number(active[0].latest.value)]}, DWD)` : "keine aktive Warnung des DWD", active.length ? active[0].id : null);
  }
  const temp = payload(agent("temperature_spread"));
  if (temp) add("Temperatur", `${num(temp.min.value, 1)} bis ${num(temp.max.value, 1)} °C an ${temp.station_count} Stationen`, null);
  const rain = payload(agent("precipitation_summary"));
  if (rain) add("Niederschlag", rain.wet_gauges ? `bis ${num(rain.max_mm, 1)} mm in der letzten Stunde, ${rain.wet_gauges} von ${rain.gauge_count} Messern nass` : `trocken an allen ${rain.gauge_count} Messern in der letzten Stunde`, rain.wettest[0] || null);
  const air = payload(agent("air_quality_overview"));
  if (air) {
    const order = ["very_good", "good", "moderate", "poor", "very_poor"];
    const top = order.reduce((best, k) => (air.counts[k] > air.counts[best] ? k : best), order[0]);
    add("Luft", `überwiegend ${AIR_CLASS[order.indexOf(top)]}, schlechteste Station ${AIR_CLASS[order.indexOf(air.worst_class)]}`, air.worst[0] || null);
  }
  const trend = payload(agent("water_level_trend"));
  if (trend) {
    const rising = trend.gauges.filter((g) => g.trend === "rising").length;
    const falling = trend.gauges.filter((g) => g.trend === "falling").length;
    add("Pegel", rising || falling ? `${rising} steigend, ${falling} fallend in sechs Stunden` : "weitgehend gleichbleibend", null);
  }
  const delays = layer("transit_delays");
  if (delays && delays.summary && delays.summary.network_median_delay !== undefined) {
    add("Nahverkehr", `Abfahrten im Median ${num(delays.summary.network_median_delay, 1)} min verspätet, ${num(delays.summary.network_late_share)} % ab 5 min`, null);
  }
  const stale = twin.layers.filter((l) => sourceAge(l));
  if (stale.length) add("Quellen", `${stale.map((l) => LAYER_LABEL[l.quantity_id] || l.capability_id).join(", ")} veraltet`, null);
  if (!items.length) return null;
  return h("section", { class: "situation", "aria-label": "Lage" }, h("h3", {}, "Gerade jetzt"), h("ul", {}, items));
}

function entityLink(text, id) {
  return id && entityById(id) ? h("button", { type: "button", class: "entity-link", onclick: () => select(id, { pan: true }) }, text) : text;
}

function emptyDetail() {
  const twin = state.twin;
  const withData = twin.entities.filter((e) => e.latest).length;
  const answered = twin.agents.filter((a) => a.run && a.run.status !== "unavailable").length;
  return h(
    "div",
    { class: "empty-detail" },
    h("h2", {}, twin.city.name),
    situation(),
    h("p", {}, "Wähle eine Messstelle auf der Karte oder im Graphen. Dann siehst du Wert, Verlauf, Beziehungen und woher jede Angabe stammt."),
    h(
      "dl",
      {},
      h("dt", {}, h("span", { class: "count" }, twin.entities.length)),
      h("dd", {}, `Messstellen automatisch im Suchgebiet gefunden, ${withData} davon mit Werten`),
      h("dt", {}, h("span", { class: "count" }, twin.relations.length)),
      h("dd", {}, "Aussagen im Wissensgraphen, jede mit Herkunft"),
      h("dt", {}, h("span", { class: "count" }, `${answered}/${twin.agents.length}`)),
      h("dd", {}, "Auswertungen beantwortbar"),
    ),
  );
}

function derivedNotes(entity) {
  const notes = [];
  if (entity.entity_type === "river_gauge") {
    const level = levelClassFor(entity.id);
    if (level && level.reference) {
      notes.push(`Liegt ${LEVEL_CLASS[level.class]}. Kennwerte: MNW ${num(level.reference.mnw_cm)} cm, MW ${num(level.reference.mw_cm)} cm, MHW ${num(level.reference.mhw_cm)} cm.`);
    }
    const trend = trendFor(entity.id);
    if (trend) {
      notes.push(
        trend.change === null
          ? "Trend unbekannt: Es gibt keinen Messwert von vor etwa sechs Stunden."
          : `In sechs Stunden ${signed(trend.change)} cm (${TREND[trend.trend]}), verglichen mit ${num(trend.reference_value)} cm um ${clock(trend.reference_at)} Uhr.`,
      );
    }
  }
  if (entity.entity_type === "warn_cell" && entity.latest) {
    const level = Number(entity.latest.value);
    notes.push(level ? `Warnstufe ${level} von 4 (${WARN_LEVEL[level]}), so vom DWD veröffentlicht. Maßgeblich ist immer die Warnung auf dwd.de.` : "Für dieses Warngebiet ist gerade keine Warnung aktiv.");
  }
  if (entity.entity_type === "transport_stop") {
    notes.push("Diese Haltestelle wird in einer aktuellen Störungsmeldung genannt. Die Meldung kann sich auch nur auf eine Linie oder Fahrt beziehen; daraus folgt nicht, dass die Haltestelle selbst betroffen ist.");
    const near = payload(agent("transit_near_high_water"));
    for (const pair of near ? near.pairs.filter((x) => x.stop === entity.id) : []) {
      notes.push(`Liegt ${num(pair.distance_km, 1)} km von einem Pegel über seinem mittleren Hochwasser entfernt (${entityById(pair.gauge) ? entityById(pair.gauge).label : pair.gauge}). Räumliches Zusammentreffen, kein Ursachennachweis.`);
    }
  }
  if (entity.entity_type === "weather_station") {
    const out = payload(agent("temperature_spread"));
    if (out) {
      if (out.min.entity === entity.id) notes.push(`Kühlste von ${out.station_count} Stationen um ${clock(out.observed_at)} Uhr.`);
      else if (out.max.entity === entity.id) notes.push(`Wärmste von ${out.station_count} Stationen um ${clock(out.observed_at)} Uhr.`);
      else {
        const own = out.values.find((v) => v.entity === entity.id);
        if (own) notes.push(`${signed((Number(own.value) - Number(out.mean)).toFixed(1))} Grad gegenüber dem Mittel aller ${out.station_count} Stationen um ${clock(out.observed_at)} Uhr.`);
        else if (out.not_aligned.includes(entity.id)) notes.push(`Kein Wert um ${clock(out.observed_at)} Uhr, deshalb nicht im Stadtvergleich.`);
      }
    }
  }
  if (!notes.length) return null;
  return h("section", {}, h("h3", {}, "Einordnung"), ...notes.map((n) => h("p", { class: "derived-note" }, n)));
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
          h("span", { class: "pred" }, PREDICATE[a.predicate] || a.predicate, derived ? ", abgeleitet" : ", laut Quelle"),
          target ? entityButton(object) : rel.object_label || a.object.entity_id,
          rel.distance_km !== null ? ` in ${num(rel.distance_km, 1)} km` : "",
        ),
      );
    } else if (object === entity.id && a.predicate !== "located_in") {
      items.push(
        h(
          "li",
          { class: derived ? "derived" : "" },
          h("span", { class: "pred" }, INVERSE[a.predicate] || a.predicate, derived ? ", abgeleitet" : ", laut Quelle"),
          entityButton(subject),
          rel.distance_km !== null ? ` in ${num(rel.distance_km, 1)} km` : "",
        ),
      );
    }
  }
  if (!items.length) return null;
  return h("section", {}, h("h3", {}, "Beziehungen"), h("ul", { class: "relations" }, items));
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
    { class: "range", role: "group", "aria-label": "Zeitraum" },
    [["day", "24 Stunden"], ["month", `${entity.daily.length} Tage`]].map(([key, label]) =>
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
    h("h3", {}, "Verlauf"),
    svg(
      "svg",
      { class: "spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Tageswerte vom ${date(entity.daily[0].day)} bis ${date(entity.daily[entity.daily.length - 1].day)}, zwischen ${num(y0, digits)} und ${num(y1, digits)} ${unit}` },
      svg("path", { class: "band", d: band }),
      svg("path", { class: "line", d: mean, "vector-effect": "non-scaling-stroke" }),
      svg("text", { x: 2, y: 11 }, `Tagesspanne und Tagesmittel, ${num(y0, digits)} bis ${num(y1, digits)} ${unit}`),
      svg("text", { x: 2, y: H - 3 }, date(entity.daily[0].day)),
      svg("text", { x: W - 2, y: H - 3, "text-anchor": "end" }, date(entity.daily[entity.daily.length - 1].day)),
    ),
    h("p", { class: "hint" }, "Aus dem stündlichen Archiv dieser Seite, nicht aus der Quelle."),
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
    h("h3", {}, "Verlauf"),
    svg(
      "svg",
      { class: "spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Verlauf von ${num(Math.min(...ys), digits)} bis ${num(Math.max(...ys), digits)} ${unit} zwischen ${clock(entity.series[0][0])} und ${clock(entity.series[entity.series.length - 1][0])} Uhr` },
      svg("path", { class: "area", d: area }),
      svg("path", { class: "line", d: line, "vector-effect": "non-scaling-stroke" }),
      svg("text", { x: 2, y: 11 }, `höchster Wert ${num(Math.max(...ys), digits)} ${unit}, niedrigster ${num(Math.min(...ys), digits)} ${unit}`),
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
  const columns = [["weather_station", "Wetterstationen"], ["river_gauge", "Pegel"], ["water_body", "Gewässer"]];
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
      n.sub ? svg("text", { class: "sub", x: right ? 14 : -14, y: 14, "text-anchor": right ? "start" : "end" }, n.kind === "discovery_area" ? "alle Messstellen liegen darin" : n.sub) : null,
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
          if (!declared) return h("td", {}, h("span", { class: "cell-main off" }, "nicht angegeben"));
          const sources = twin.city.sources.filter((src) => src.capabilities.includes(cap));
          return h(
            "td",
            {},
            h("span", { class: "cell-main" + (declared.support === "configured" ? "" : " off") }, SUPPORT[declared.support] || declared.support),
            layer ? h("span", { class: "cell-sub" }, `${layer.entity_count} ${cap === "realtime_transport" ? "Haltestellen in Meldungen" : cap === "transit_delays" ? "Stationen" : cap === "weather_warnings" ? "Warngebiete" : "Messstellen"}, ${AVAILABILITY[layer.availability]}`) : declared.support === "configured" ? h("span", { class: "cell-sub" }, "nicht im Twin-Snapshot") : null,
            sources.length || declared.notes
              ? h(
                  "details",
                  { class: "cell-more" },
                  h("summary", {}, "Quellen und Hinweise"),
                  sources.map((src) => h("span", { class: "cell-sub" }, `${src.provider} (${src.status === "verified" ? "geprüft" : "Kandidat"})`)),
                  declared.notes ? h("span", { class: "cell-sub" }, declared.notes) : null,
                )
              : null,
          );
        }),
      );
    host.replaceChildren(
      h("h2", {}, "Gleiche Plattform, unterschiedliche Städte"),
      h("p", {}, "Jede Stadt gibt an, welche Fähigkeiten sie hat. Was fehlt, bleibt sichtbar fehlend und wird nicht aufgefüllt. Auswertungen laufen nur dort, wo ihre Eingaben vorhanden sind."),
      h(
        "table",
        { class: "matrix" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Fähigkeit"), cities.map((c) => h("th", { scope: "col" }, h("button", { type: "button", onclick: () => loadCity(c.id).then(() => setView("map")) }, c.name))))),
        h(
          "tbody",
          {},
          capabilities.map(row),
          h("tr", {}, h("th", { scope: "row" }, "Beantwortbare Auswertungen"), cities.map((c) => h("td", {}, h("span", { class: "cell-main" }, `${c.agents_answered} von ${c.agents_total}`)))),
        ),
      ),
      h(
        "p",
        { class: "export-row" },
        h("button", { type: "button", class: "action", onclick: () => exportComparison(cities, caps, capabilities) }, "Vergleich als JSON speichern"),
        h("span", { class: "hint" }, " Enthält Fähigkeiten, Quellen, Hinweise und die Abdeckung dieses Stands."),
      ),
      h(
        "section",
        {},
        h("h2", {}, "Eine Stadt hinzufügen"),
        h("p", {}, "Hamburg, Köln, Dresden, Frankfurt und München kamen ohne eine Zeile Code dazu. Eine Stadt braucht ein Suchgebiet und die Quellen, die sie nutzt. Bundesweite Quellen finden ihre Messstellen darin selbst."),
        h("pre", { class: "yaml" }, yamlExample(caps.get("koeln") || state.twin)),
        h(
          "ol",
          { class: "steps" },
          h("li", {}, "Ordner cities/<stadt>/ mit dieser city.yaml anlegen."),
          h("li", {}, "In providers/ die Bindungen dwd_air_temperature_area.yaml, pegelonline.yaml und uba_air_quality.yaml ablegen."),
          h("li", {}, "urbanium-twin build ausführen. Die Stadt erscheint hier mit allem, was die Quellen in ihrem Gebiet hergeben."),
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
  const link = h("a", { href: url, download: `urbanium-staedtevergleich-${state.index.generated_at.slice(0, 10)}.json` });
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

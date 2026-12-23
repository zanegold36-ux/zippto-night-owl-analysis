"use strict";

const DATA_PATH = "./data/";
const HOUR_BANDS = ["Night", "Early morning", "Day", "Late evening"];
const BAND_COLORS = ["#75e6e1", "#83a7ff", "#a78bfa", "#f0a76b"];
const NIGHT_START = Date.UTC(2026, 8, 28);
const $ = (selector) => document.querySelector(selector);

const state = {
  orders: [],
  costs: [],
  experiment: [],
  randomization: [],
  weeklyExperiment: [],
  forecast: [],
  daytime: [],
  playTimer: null,
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function parseCsvLine(line) {
  const fields = [];
  let value = "";
  let quoted = false;
  for (let index = 0; index < line.length; index += 1) {
    const character = line[index];
    if (quoted) {
      if (character === '"' && line[index + 1] === '"') {
        value += '"';
        index += 1;
      } else if (character === '"') {
        quoted = false;
      } else {
        value += character;
      }
    } else if (character === '"') {
      quoted = true;
    } else if (character === ",") {
      fields.push(value);
      value = "";
    } else {
      value += character;
    }
  }
  fields.push(value);
  return fields;
}

function parseCsv(text, selectRow = (row) => row) {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/);
  const headers = parseCsvLine(lines.shift() || "");
  const rows = [];
  for (const line of lines) {
    if (!line) continue;
    const values = parseCsvLine(line);
    const row = {};
    headers.forEach((header, index) => { row[header] = values[index] ?? ""; });
    rows.push(selectRow(row));
  }
  return rows;
}

function number(value) {
  const result = Number(value);
  return Number.isFinite(result) ? result : 0;
}

function toNumber(value) {
  return value === "" || value == null ? 0 : number(value);
}

function money(value, digits = 0) {
  return `INR ${number(value).toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function percent(value, digits = 1) {
  return `${number(value).toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}%`;
}

function setStatus(message, kind = "") {
  const element = $("#dataStatus");
  element.className = `data-status${kind ? ` ${kind}` : ""}`;
  element.innerHTML = `<i></i> ${escapeHtml(message)}`;
}

async function fetchCsv(filename, compressed = false, selectRow) {
  let text;
  const embedded = window.ZIPPTO_EMBEDDED_DATA?.[filename];
  if (embedded) {
    const binary = atob(embedded);
    const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
    if (compressed) {
      if (!("DecompressionStream" in window)) {
        throw new Error("This browser does not support gzip decompression. Open the dashboard in a recent Chrome, Edge, Firefox, or Safari.");
      }
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      text = await new Response(stream).text();
    } else {
      text = new TextDecoder().decode(bytes);
    }
  } else {
    const response = await fetch(`${DATA_PATH}${filename}`);
    if (!response.ok) throw new Error(`${filename} could not be loaded (HTTP ${response.status}).`);
    if (compressed) {
      if (!("DecompressionStream" in window)) {
        throw new Error("This browser does not support gzip decompression. Open the dashboard in a recent Chrome, Edge, Firefox, or Safari.");
      }
      const stream = response.body.pipeThrough(new DecompressionStream("gzip"));
      text = await new Response(stream).text();
    } else {
      text = await response.text();
    }
  }
  return parseCsv(text, selectRow);
}

function parseOrder(row) {
  return {
    orderId: row.order_id,
    customerId: row.customer_id,
    storeId: row.store_id,
    city: row.city,
    createdAt: row.created_at_ist,
    hourBand: row.hour_band,
    weekNumber: toNumber(row.week_number),
    weekLabel: row.week_label,
    isNight: toNumber(row.is_night) === 1,
    gmv: toNumber(row.gmv),
    discount: toNumber(row.discount),
    refundGmv: toNumber(row.refund_gmv),
    netGmv: toNumber(row.net_gmv),
    onTime: toNumber(row.on_time) === 1,
    group: row.experiment_group || "unassigned",
    variableMargin: toNumber(row.variable_margin),
  };
}

function loadFilters() {
  const cities = [...new Set(state.orders.map((order) => order.city))].sort();
  const weeks = [...new Set([
    ...state.orders.map((order) => order.weekNumber),
    ...state.costs.map((cost) => weekOfDate(cost.date)),
  ].filter((week) => week > 0))].sort((a, b) => a - b);
  const groups = [...new Set(state.orders.map((order) => order.group))].sort();
  fillSelect($("#cityFilter"), cities, (city) => city);
  fillSelect($("#bandFilter"), HOUR_BANDS, (band) => band);
  fillSelect($("#weekFilter"), weeks, (week) => `Launch week ${String(week).padStart(2, "0")}`);
  fillSelect($("#groupFilter"), groups, (group) => group.replaceAll("_", " "));
  for (const option of document.querySelectorAll("select option")) option.selected = true;
}

function fillSelect(select, values, label) {
  select.replaceChildren(...values.map((value) => {
    const option = document.createElement("option");
    option.value = String(value);
    option.textContent = label(value);
    return option;
  }));
}

function selected(select) {
  const values = [...select.selectedOptions].map((option) => option.value);
  return values.length ? values : [...select.options].map((option) => option.value);
}

function activeFilters() {
  return {
    cities: selected($("#cityFilter")),
    bands: selected($("#bandFilter")),
    weeks: selected($("#weekFilter")).map(Number),
    groups: selected($("#groupFilter")),
  };
}

function selectedOrders(includeGroup = true) {
  const filter = activeFilters();
  return state.orders.filter((order) =>
    filter.cities.includes(order.city)
    && filter.bands.includes(order.hourBand)
    && filter.weeks.includes(order.weekNumber)
    && (!includeGroup || filter.groups.includes(order.group)));
}

function weekOfDate(dateString) {
  const parts = dateString.split("-").map(Number);
  if (parts.length < 3 || parts.some((part) => !Number.isFinite(part))) return 0;
  const date = Date.UTC(parts[0], parts[1] - 1, parts[2]);
  return Math.floor((date - NIGHT_START) / (7 * 24 * 60 * 60 * 1000)) + 1;
}

function fixedCostsByCityWeek() {
  const costs = new Map();
  for (const cost of state.costs) {
    const week = weekOfDate(cost.date);
    const key = `${cost.city}|${week}`;
    costs.set(key, (costs.get(key) || 0) + cost.cost);
  }
  return costs;
}

function marginAllocation(baseOrders) {
  const filter = activeFilters();
  if (!filter.bands.includes("Night")) return new Map();
  const counts = new Map();
  for (const order of baseOrders) {
    if (!order.isNight) continue;
    counts.set(order.city, (counts.get(order.city) || 0) + 1);
  }
  const weeklyCosts = fixedCostsByCityWeek();
  const costs = new Map();
  for (const [key, cost] of weeklyCosts) {
    const [city, weekText] = key.split("|");
    if (!filter.cities.includes(city) || !filter.weeks.includes(Number(weekText))) continue;
    costs.set(city, (costs.get(city) || 0) + cost);
  }
  const perOrder = new Map();
  for (const [city, cost] of costs) {
    const count = counts.get(city) || 0;
    if (count > 0) perOrder.set(city, cost / count);
  }
  return perOrder;
}

function fullyLoadedMargin(order, allocation) {
  if (!order.isNight) return order.variableMargin;
  return order.variableMargin - (allocation.get(order.city) || 0);
}

function renderMetricCards(orders, allocation) {
  const count = orders.length;
  const grossGmv = orders.reduce((sum, order) => sum + order.gmv, 0);
  const marginSum = orders.reduce((sum, order) => sum + fullyLoadedMargin(order, allocation), 0);
  const customers = new Map();
  for (const order of orders) customers.set(order.customerId, (customers.get(order.customerId) || 0) + 1);
  const repeatRate = customers.size ? [...customers.values()].filter((value) => value >= 2).length / customers.size * 100 : 0;
  const onTime = count ? orders.filter((order) => order.onTime).length / count * 100 : 0;
  const cards = [
    ["Delivered orders", count.toLocaleString("en-IN"), "cleaned orders", ""],
    ["Gross GMV", money(grossGmv), "INR · before refunds", ""],
    ["Average order", money(count ? grossGmv / count : 0, 2), "INR gross AOV", ""],
    ["Margin / order", money(count ? marginSum / count : 0, 2), "fully loaded · INR", marginSum < 0 ? "negative" : "positive"],
    ["Repeat customers", percent(repeatRate, 2), "2+ orders in selected scope", ""],
    ["On-time", percent(onTime, 2), "delivered within promise", ""],
  ];
  $("#metrics").innerHTML = cards.map(([label, value, note, tone], index) => `
    <article class="metric-card ${tone}" style="animation-delay:${index * 45}ms">
      <span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small>
    </article>`).join("");
  const filter = activeFilters();
  const citySummary = filter.cities.length === $("#cityFilter").options.length
    ? "All cities" : filter.cities.join(", ");
  const weekSummary = filter.weeks.length === $("#weekFilter").options.length
    ? "all weeks" : filter.weeks.map((week) => `W${String(week).padStart(2, "0")}`).join(", ");
  $("#scopeSummary").textContent = `${citySummary} · ${weekSummary}`;
}

function svgMessage(message) {
  return `<div class="empty-state">${escapeHtml(message)}</div>`;
}

function renderBarChart(target, entries, options = {}) {
  if (!entries.length) {
    target.innerHTML = svgMessage("No matching orders in this selection.");
    return;
  }
  const width = 720;
  const height = options.height || 260;
  const padding = { left: 58, right: 18, top: 18, bottom: 42 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const values = entries.map((entry) => entry.value);
  const minValue = options.zeroBase ? 0 : Math.min(0, ...values);
  const maxValue = Math.max(0, ...values);
  const spread = Math.max(1, maxValue - minValue);
  const domainLow = minValue - spread * (options.zeroBase ? 0 : 0.12);
  const domainHigh = maxValue + spread * 0.13;
  const y = (value) => padding.top + (domainHigh - value) / (domainHigh - domainLow) * plotHeight;
  const zeroY = y(0);
  const slot = plotWidth / entries.length;
  const barWidth = Math.min(76, slot * 0.58);
  const grid = [0, 1, 2, 3].map((step) => {
    const value = domainLow + (domainHigh - domainLow) * step / 3;
    const yPosition = y(value);
    return `<g><line class="gridline" x1="${padding.left}" x2="${width - padding.right}" y1="${yPosition}" y2="${yPosition}"/><text x="${padding.left - 8}" y="${yPosition + 4}" text-anchor="end">${escapeHtml(options.tick ? options.tick(value) : Math.round(value).toLocaleString("en-IN"))}</text></g>`;
  }).join("");
  const bars = entries.map((entry, index) => {
    const x = padding.left + slot * index + (slot - barWidth) / 2;
    const valueY = y(entry.value);
    const barY = Math.min(zeroY, valueY);
    const barHeight = Math.max(1, Math.abs(zeroY - valueY));
    const color = entry.color || BAND_COLORS[index % BAND_COLORS.length];
    const labelY = entry.value >= 0 ? Math.max(padding.top + 12, barY - 6) : barY + barHeight + 15;
    const label = options.valueLabel ? options.valueLabel(entry.value) : Math.round(entry.value).toLocaleString("en-IN");
    return `<g><title>${escapeHtml(entry.label)}: ${escapeHtml(label)}</title><rect class="bar" x="${x}" y="${barY}" width="${barWidth}" height="${barHeight}" rx="6" fill="${color}" opacity=".87" style="animation-delay:${index * 45}ms"/><text x="${x + barWidth / 2}" y="${labelY}" text-anchor="middle" class="axis-label">${escapeHtml(label)}</text><text x="${x + barWidth / 2}" y="${height - 13}" text-anchor="middle">${escapeHtml(entry.label)}</text></g>`;
  }).join("");
  target.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(options.label || "Bar chart")}">${grid}<line class="zero-line" x1="${padding.left}" x2="${width - padding.right}" y1="${zeroY}" y2="${zeroY}"/>${bars}</svg>`;
}

function groupByBand(orders, allocation) {
  return HOUR_BANDS.map((band, index) => {
    const matches = orders.filter((order) => order.hourBand === band);
    const margin = matches.reduce((sum, order) => sum + fullyLoadedMargin(order, allocation), 0);
    return {
      label: band,
      count: matches.length,
      value: matches.length ? margin / matches.length : 0,
      color: BAND_COLORS[index],
    };
  });
}

function renderBandAndMarginCharts(orders, allocation) {
  const bands = groupByBand(orders, allocation);
  renderBarChart($("#bandChart"), bands.map((entry) => ({
    label: entry.label,
    value: entry.count,
    color: entry.color,
  })), {
    label: "Delivered orders by hour band",
    zeroBase: true,
    valueLabel: (value) => Math.round(value).toLocaleString("en-IN"),
  });
  renderBarChart($("#marginChart"), bands.filter((entry) => entry.count > 0).map((entry) => ({
    label: entry.label,
    value: entry.value,
    color: entry.value < 0 ? "#ff828b" : entry.color,
  })), {
    label: "Fully loaded contribution margin per delivered order",
    tick: (value) => Math.round(value).toLocaleString("en-IN"),
    valueLabel: (value) => number(value).toFixed(1),
  });
}

function renderWeeklyChart(orders) {
  const filter = activeFilters();
  const weeks = [...new Set(orders.map((order) => order.weekNumber))]
    .filter((week) => filter.weeks.includes(week))
    .sort((a, b) => a - b);
  const slider = $("#weekSlider");
  if (!weeks.length) {
    $("#weeklyChart").innerHTML = svgMessage("No delivered orders match the selected weeks and filters.");
    return;
  }
  const currentWeek = Number(slider.dataset.week) || weeks[0];
  const week = weeks.includes(currentWeek) ? currentWeek : weeks[0];
  const weekIndex = weeks.indexOf(week);
  slider.min = "0";
  slider.max = String(weeks.length - 1);
  slider.value = String(weekIndex);
  slider.dataset.week = String(week);
  $("#weekTitle").textContent = `Launch week ${String(week).padStart(2, "0")}`;
  const sliderLabels = $(".slider-labels").children;
  sliderLabels[0].textContent = `Week ${String(weeks[0]).padStart(2, "0")}`;
  sliderLabels[1].textContent = `Week ${String(weeks[weeks.length - 1]).padStart(2, "0")}`;
  const weekOrders = orders.filter((order) => order.weekNumber === week);
  renderBarChart($("#weeklyChart"), HOUR_BANDS.map((band, index) => ({
    label: band,
    value: weekOrders.filter((order) => order.hourBand === band).length,
    color: BAND_COLORS[index],
  })), {
    label: `Delivered orders by hour band in launch week ${week}`,
    zeroBase: true,
    height: 250,
    valueLabel: (value) => Math.round(value).toLocaleString("en-IN"),
  });
}

function renderLineChart(target, rows) {
  if (!rows.length) {
    target.innerHTML = svgMessage("Experiment weekly data is not available.");
    return;
  }
  const width = 720;
  const height = 255;
  const padding = { left: 55, right: 20, top: 27, bottom: 42 };
  const values = rows.map((row) => row.value);
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const range = Math.max(1, max - min);
  const low = min - range * .15;
  const high = max + range * .2;
  const y = (value) => padding.top + (high - value) / (high - low) * (height - padding.top - padding.bottom);
  const x = (index) => padding.left + index * (width - padding.left - padding.right) / Math.max(1, rows.length - 1);
  const grid = [0, 1, 2, 3].map((step) => {
    const value = low + (high - low) * step / 3;
    const yy = y(value);
    return `<g><line class="gridline" x1="${padding.left}" x2="${width - padding.right}" y1="${yy}" y2="${yy}"/><text x="${padding.left - 8}" y="${yy + 4}" text-anchor="end">${value.toFixed(0)}%</text></g>`;
  }).join("");
  const points = rows.map((row, index) => `${x(index)},${y(row.value)}`).join(" ");
  const marks = rows.map((row, index) => `<g><title>Week ${row.week}: ${row.value.toFixed(2)}% lift</title><circle cx="${x(index)}" cy="${y(row.value)}" r="5" fill="#75e6e1" stroke="#0d1728" stroke-width="3"/><text x="${x(index)}" y="${height - 12}" text-anchor="middle">W${String(row.week).padStart(2, "0")}</text><text x="${x(index)}" y="${y(row.value) - 11}" text-anchor="middle" class="axis-label">${row.value > 0 ? "+" : ""}${row.value.toFixed(1)}%</text></g>`).join("");
  target.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Weekly free-delivery treatment lift in night orders">${grid}<line class="zero-line" x1="${padding.left}" x2="${width - padding.right}" y1="${y(0)}" y2="${y(0)}"/><polyline points="${points}" fill="none" stroke="#75e6e1" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>${marks}</svg>`;
}

function aggregateExperiment() {
  const byWeek = new Map();
  for (const row of state.weeklyExperiment) {
    if (row.group !== "free_delivery" || byWeek.has(row.week)) continue;
    byWeek.set(row.week, row.lift);
  }
  renderLineChart($("#liftChart"), [...byWeek].sort((a, b) => a[0] - b[0]).map(([week, value]) => ({ week, value })));

  const demand = state.experiment.find((row) => row.metric === "Night orders per assigned user");
  const margin = state.experiment.find((row) => row.metric === "Fully loaded margin per assigned user");
  const lift = demand && demand.control !== 0 ? (demand.treatment / demand.control - 1) * 100 : 0;
  const cards = [
    ["Night orders / assigned user", demand ? demand.treatment.toFixed(3) : "—", demand ? `${demand.difference >= 0 ? "+" : ""}${demand.difference.toFixed(3)} vs control` : "missing metric", ""],
    ["Night order lift", demand ? `${lift >= 0 ? "+" : ""}${lift.toFixed(2)}%` : "—", "free delivery vs control", ""],
    ["Fully loaded margin change", margin ? money(margin.difference, 2) : "—", margin ? `95% CI [${margin.low.toFixed(2)}, ${margin.high.toFixed(2)}] INR / assigned user` : "missing metric", margin && margin.difference < 0 ? "negative" : "positive"],
  ];
  $("#experimentMetrics").innerHTML = cards.map(([label, value, note, tone]) => `
    <article class="metric-card ${tone}"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(note)}</small></article>`).join("");
  renderExperimentTables();
}

function metricDisplay(value, unit) {
  if (unit === "share of assigned users") return percent(value * 100, 3);
  if (unit.startsWith("INR")) return money(value, 2);
  return number(value).toFixed(3);
}

function renderExperimentTables() {
  const metricRows = state.experiment.map((row) => `
    <tr><td>${escapeHtml(row.metric)}</td><td>${escapeHtml(metricDisplay(row.treatment, row.unit))}</td>
    <td>${escapeHtml(metricDisplay(row.control, row.unit))}</td>
    <td>${escapeHtml(metricDisplay(row.difference, row.unit))}</td>
    <td>[${escapeHtml(metricDisplay(row.low, row.unit))}, ${escapeHtml(metricDisplay(row.high, row.unit))}]</td>
    <td>${Number.isFinite(row.p) ? row.p.toExponential(2) : "—"}</td><td>${escapeHtml(row.unit)}</td></tr>`).join("");
  $("#experimentTable").innerHTML = `<table><thead><tr><th>Metric</th><th>Free delivery</th><th>Control</th><th>Difference</th><th>95% CI</th><th>p-value</th><th>Unit</th></tr></thead><tbody>${metricRows}</tbody></table>`;
  const randomRows = state.randomization.map((row) => `
    <tr><td>${escapeHtml(row.check)}</td><td>${Number.isFinite(row.treatment) ? row.treatment.toLocaleString("en-IN", { maximumFractionDigits: 3 }) : "—"}</td>
    <td>${Number.isFinite(row.control) ? row.control.toLocaleString("en-IN", { maximumFractionDigits: 3 }) : "—"}</td>
    <td>${Number.isFinite(row.difference) ? row.difference.toLocaleString("en-IN", { maximumFractionDigits: 4 }) : "—"}</td>
    <td>${Number.isFinite(row.p) ? row.p.toExponential(2) : "—"}</td><td>${escapeHtml(row.interpretation)}</td></tr>`).join("");
  $("#randomizationTable").innerHTML = `<table><thead><tr><th>Randomization check</th><th>Free delivery</th><th>Control</th><th>Difference / test</th><th>p-value</th><th>Interpretation</th></tr></thead><tbody>${randomRows}</tbody></table>`;
}

function renderCityTable(orders, allocation) {
  const groups = new Map();
  for (const order of orders) {
    const key = `${order.city}|${order.hourBand}`;
    if (!groups.has(key)) groups.set(key, { city: order.city, band: order.hourBand, orders: 0, gmv: 0, net: 0, margin: 0, onTime: 0 });
    const group = groups.get(key);
    group.orders += 1;
    group.gmv += order.gmv;
    group.net += order.netGmv;
    group.margin += fullyLoadedMargin(order, allocation);
    group.onTime += Number(order.onTime);
  }
  const rows = [...groups.values()].sort((a, b) => a.city.localeCompare(b.city) || HOUR_BANDS.indexOf(a.band) - HOUR_BANDS.indexOf(b.band));
  if (!rows.length) {
    $("#cityTable").innerHTML = svgMessage("No matching orders in this selection.");
    return;
  }
  $("#cityTable").innerHTML = `<table><thead><tr><th>City</th><th>Hour band</th><th>Orders</th><th>Gross GMV</th><th>Net GMV</th><th>Margin / order</th><th>On-time</th></tr></thead><tbody>${rows.map((row) => `
    <tr><td>${escapeHtml(row.city)}</td><td>${escapeHtml(row.band)}</td><td>${row.orders.toLocaleString("en-IN")}</td>
    <td>${money(row.gmv)}</td><td>${money(row.net)}</td><td>${money(row.margin / row.orders, 2)}</td><td>${percent(row.onTime / row.orders * 100, 1)}</td></tr>`).join("")}</tbody></table>`;
}

function renderOrderTable(orders, allocation) {
  const query = $("#orderSearch").value.trim().toLowerCase();
  const matches = orders.filter((order) => !query || [
    order.orderId, order.customerId, order.city, order.storeId, order.group,
  ].some((value) => value.toLowerCase().includes(query)));
  matches.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  const recent = matches.slice(0, 500);
  $("#orderCount").textContent = `${matches.length.toLocaleString("en-IN")} matching · showing latest ${recent.length.toLocaleString("en-IN")}`;
  if (!recent.length) {
    $("#orderTable").innerHTML = svgMessage("No orders match this search.");
    return;
  }
  $("#orderTable").innerHTML = `<table><thead><tr><th>Order</th><th>IST timestamp</th><th>City</th><th>Store</th><th>Customer</th><th>Hour band</th><th>Week</th><th>Experiment</th><th>GMV</th><th>Discount</th><th>Refund</th><th>Net GMV</th><th>Variable margin</th><th>Loaded margin</th><th>On-time</th></tr></thead><tbody>${recent.map((order) => `
    <tr><td>${escapeHtml(order.orderId)}</td><td>${escapeHtml(order.createdAt)}</td><td>${escapeHtml(order.city)}</td>
    <td>${escapeHtml(order.storeId)}</td><td>${escapeHtml(order.customerId)}</td><td>${escapeHtml(order.hourBand)}</td>
    <td>${escapeHtml(order.weekLabel)}</td><td>${escapeHtml(order.group.replaceAll("_", " "))}</td><td>${money(order.gmv, 2)}</td>
    <td>${money(order.discount, 2)}</td><td>${money(order.refundGmv, 2)}</td><td>${money(order.netGmv, 2)}</td>
    <td>${money(order.variableMargin, 2)}</td><td>${money(fullyLoadedMargin(order, allocation), 2)}</td><td>${order.onTime ? "Yes" : "No"}</td></tr>`).join("")}</tbody></table>`;
}

function renderBonus() {
  const daytime = state.daytime.find((row) => row.comparison.startsWith("Post-launch"));
  if (daytime) {
    $("#daytimeBonus").innerHTML = `
      <div class="bonus-stat">${number(daytime.nightUsers).toFixed(3)} <span class="small-note">vs ${number(daytime.otherUsers).toFixed(3)}</span></div>
      <div class="bonus-copy">Daytime orders per customer: night users vs customers without night orders. Difference ${number(daytime.difference) >= 0 ? "+" : ""}${number(daytime.difference).toFixed(3)} · 95% CI [${number(daytime.low).toFixed(3)}, ${number(daytime.high).toFixed(3)}] · p=${number(daytime.p).toFixed(3)}. Association only, not causal.</div>`;
  } else {
    $("#daytimeBonus").textContent = "Daytime analysis unavailable.";
  }
  const total = state.forecast.find((row) => row.weekLabel === "Four-week forecast total");
  if (total) {
    $("#forecastBonus").innerHTML = `
      <div class="bonus-stat">${Math.round(total.orders).toLocaleString("en-IN")} <span class="small-note">orders</span></div>
      <div class="bonus-copy">Four-week forecast · approximate 95% prediction interval ${Math.round(total.low).toLocaleString("en-IN")}–${Math.round(total.high).toLocaleString("en-IN")}. Exploratory trend estimate.</div>
      <div class="bonus-range">${state.forecast.filter((row) => row.weekNumber >= 1 && row.weekNumber <= 4).map((row) => `<span class="range-chip">W+${row.weekNumber}: ${Math.round(row.orders).toLocaleString("en-IN")}</span>`).join("")}</div>`;
  } else {
    $("#forecastBonus").textContent = "Forecast unavailable.";
  }
}

function answerQuestion(question, orders, allocation) {
  const text = question.toLowerCase();
  if (text.includes("forecast") || text.includes("predict")) {
    const total = state.forecast.find((row) => row.weekLabel === "Four-week forecast total");
    return total
      ? `Four-week night demand forecast: ${Math.round(total.orders).toLocaleString("en-IN")} orders (approx. 95% prediction range ${Math.round(total.low).toLocaleString("en-IN")}–${Math.round(total.high).toLocaleString("en-IN")}). This is an exploratory trend estimate.`
      : "The forecast output is not available.";
  }
  if (text.includes("repeat")) {
    const counts = new Map();
    for (const order of orders) counts.set(order.customerId, (counts.get(order.customerId) || 0) + 1);
    const rate = counts.size ? [...counts.values()].filter((count) => count >= 2).length / counts.size * 100 : 0;
    return `Repeat rate in the selected data is ${rate.toFixed(2)}%.`;
  }
  if (text.includes("margin") || text.includes("profit") || text.includes("profitable")) {
    const scope = text.includes("night") ? orders.filter((order) => order.isNight) : orders;
    if (!scope.length) return "No delivered orders match the current filters.";
    const margin = scope.reduce((sum, order) => sum + fullyLoadedMargin(order, allocation), 0) / scope.length;
    return `${text.includes("night") ? "Night" : "Fully loaded"} contribution margin is ${money(margin, 2)} per ${text.includes("night") ? "night" : "selected"} order.`;
  }
  if (text.includes("aov") || text.includes("average order")) {
    const scope = text.includes("night") ? orders.filter((order) => order.isNight) : orders;
    if (!scope.length) return "No delivered orders match the current filters.";
    return `${text.includes("night") ? "Night" : "Average"} gross order value is ${money(scope.reduce((sum, order) => sum + order.gmv, 0) / scope.length, 2)}.`;
  }
  if (text.includes("order") || text.includes("demand")) {
    if (text.includes("night")) return `There are ${orders.filter((order) => order.isNight).length.toLocaleString("en-IN")} night orders in the selected data.`;
    return `There are ${orders.length.toLocaleString("en-IN")} delivered orders in the selected data.`;
  }
  return "I can answer supported questions about night orders, margin, AOV, repeat rate, and the four-week forecast. Try “What is night margin?”";
}

function render() {
  const baseOrders = selectedOrders(false);
  const filtered = selectedOrders(true);
  const allocation = marginAllocation(baseOrders);
  renderMetricCards(filtered, allocation);
  renderBandAndMarginCharts(filtered, allocation);
  renderWeeklyChart(filtered);
  renderCityTable(filtered, allocation);
  renderOrderTable(filtered, allocation);
}

function showError(error) {
  setStatus("Data could not be loaded", "error");
  const message = document.createElement("div");
  message.className = "error-card";
  message.setAttribute("role", "alert");
  message.textContent = `Dashboard data error: ${error.message} Make sure you upload the complete netlify_site folder, including its data folder, to Netlify.`;
  $(".content").prepend(message);
}

function wireEvents() {
  for (const select of document.querySelectorAll(".filters select")) {
    select.addEventListener("change", render);
  }
  $("#resetFilters").addEventListener("click", () => {
    for (const select of document.querySelectorAll(".filters select")) {
      for (const option of select.options) option.selected = true;
    }
    $("#orderSearch").value = "";
    render();
  });
  $("#orderSearch").addEventListener("input", () => {
    const allocation = marginAllocation(selectedOrders(false));
    renderOrderTable(selectedOrders(true), allocation);
  });
  $("#weekSlider").addEventListener("input", () => {
    const weeks = [...new Set(selectedOrders(true).map((order) => order.weekNumber))].sort((a, b) => a - b);
    $("#weekSlider").dataset.week = String(weeks[Number($("#weekSlider").value)] ?? weeks[0]);
    renderWeeklyChart(selectedOrders(true));
  });
  $("#playWeeks").addEventListener("click", () => {
    if (state.playTimer) {
      window.clearInterval(state.playTimer);
      state.playTimer = null;
      $("#playWeeks").textContent = "▶";
      $("#playWeeks").setAttribute("aria-label", "Play weekly chart");
      return;
    }
    $("#playWeeks").textContent = "Ⅱ";
    $("#playWeeks").setAttribute("aria-label", "Pause weekly chart");
    state.playTimer = window.setInterval(() => {
      const slider = $("#weekSlider");
      const next = Number(slider.value) >= Number(slider.max) ? 0 : Number(slider.value) + 1;
      slider.value = String(next);
      const weeks = [...new Set(selectedOrders(true).map((order) => order.weekNumber))].sort((a, b) => a - b);
      slider.dataset.week = String(weeks[next] ?? weeks[0]);
      renderWeeklyChart(selectedOrders(true));
    }, 1100);
  });
  $("#chatForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const input = $("#chatQuestion");
    const question = input.value.trim();
    if (!question) return;
    const history = $("#chatHistory");
    const hint = history.querySelector(".chat-hint");
    if (hint) hint.remove();
    const user = document.createElement("div");
    user.className = "chat-bubble user";
    user.textContent = question;
    const assistant = document.createElement("div");
    assistant.className = "chat-bubble";
    assistant.textContent = answerQuestion(question, selectedOrders(true), marginAllocation(selectedOrders(false)));
    history.append(user, assistant);
    history.scrollTop = history.scrollHeight;
    input.value = "";
  });
}

function initNav() {
  const links = [...document.querySelectorAll(".nav-link")];
  const sections = links.map((link) => document.querySelector(link.getAttribute("href"))).filter(Boolean);
  if (!("IntersectionObserver" in window)) return;
  const observer = new IntersectionObserver((entries) => {
    const visible = entries.filter((entry) => entry.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
    if (!visible) return;
    links.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${visible.target.id}`));
  }, { rootMargin: "-20% 0px -65% 0px", threshold: [0, .2, .5] });
  sections.forEach((section) => observer.observe(section));
}

async function init() {
  wireEvents();
  try {
    const [
      orders, costs, experiment, randomization, weeklyExperiment, forecast, daytime,
    ] = await Promise.all([
      fetchCsv("dashboard_orders.csv.gz", true, parseOrder),
      fetchCsv("store_night_costs.csv").then((rows) => rows.map((row) => ({ city: row.city, date: row.date, cost: toNumber(row.cost_inr) }))),
      fetchCsv("experiment_metrics.csv").then((rows) => rows.map((row) => ({
        metric: row.metric, treatment: toNumber(row.treatment_free_delivery), control: toNumber(row.control),
        difference: toNumber(row.difference_treatment_minus_control), low: toNumber(row.ci_95_low),
        high: toNumber(row.ci_95_high), p: row.p_value === "" ? NaN : number(row.p_value), unit: row.unit,
      }))),
      fetchCsv("randomization_checks.csv").then((rows) => rows.map((row) => ({
        check: row.check, treatment: row.free_delivery === "" ? NaN : number(row.free_delivery),
        control: row.control === "" ? NaN : number(row.control),
        difference: row.difference_or_test === "" ? NaN : number(row.difference_or_test),
        p: row.p_value === "" ? NaN : number(row.p_value), interpretation: row.interpretation,
      }))),
      fetchCsv("experiment_weekly.csv").then((rows) => rows.map((row) => ({
        week: toNumber(row.week_number), group: row.experiment_group, lift: toNumber(row.treatment_lift_pct),
      }))),
      fetchCsv("bonus_4_week_forecast.csv").then((rows) => rows.map((row) => ({
        weekNumber: toNumber(row.week_number), weekLabel: row.week_label,
        orders: toNumber(row.forecast_night_orders), low: toNumber(row.prediction_interval_95_low),
        high: toNumber(row.prediction_interval_95_high),
      }))),
      fetchCsv("bonus_daytime_behavior.csv").then((rows) => rows.map((row) => ({
        comparison: row.comparison, nightUsers: toNumber(row.night_users),
        otherUsers: toNumber(row.customers_without_night_orders), difference: toNumber(row.difference),
        low: toNumber(row.ci_95_low), high: toNumber(row.ci_95_high), p: toNumber(row.p_value),
      }))),
    ]);
    state.orders = orders;
    state.costs = costs;
    state.experiment = experiment;
    state.randomization = randomization;
    state.weeklyExperiment = weeklyExperiment;
    state.forecast = forecast;
    state.daytime = daytime;
    if (!state.orders.length) throw new Error("No order rows were found in the prepared data.");
    loadFilters();
    aggregateExperiment();
    renderBonus();
    render();
    initNav();
    setStatus(`${state.orders.length.toLocaleString("en-IN")} cleaned orders loaded`, "ready");
  } catch (error) {
    showError(error instanceof Error ? error : new Error(String(error)));
    console.error("Zippto dashboard initialization failed:", error);
  }
}

document.addEventListener("DOMContentLoaded", init);

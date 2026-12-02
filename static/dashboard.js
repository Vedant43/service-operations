"use strict";

const get = (id) => document.getElementById(id);
const form = get("filters");
const canvas = get("chart");
const chartTip = get("chart-tip");
const number = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const shortDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const formatDate = (date) => shortDate.format(new Date(date + "T00:00:00Z"));
const percent = (value) => value === null ? "—" : value.toFixed(2) + "%";
const change = (value) => (value >= 0.005 ? "+" : "") + value.toFixed(2) + " pp";
const plural = (count, word) => count + " " + word + (count === 1 ? "" : "s");
const show = (id, value) => { get(id).textContent = value; };

let meta;
let model;
let inflight;
let metric = "error_rate";
let points = [];
let hovered = null;

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function serviceLink(service, label = service) {
  const button = element("button", label, "service-link");
  button.type = "button";
  button.addEventListener("click", () => {
    get("service").value = service;
    get("search").value = "";
    get("service").focus();
    load();
  });
  return button;
}

function init(data) {
  meta = data;
  for (const service of meta.services) get("service").add(new Option(service, service));
  for (const field of [get("start"), get("end")]) {
    field.min = meta.start;
    field.max = meta.end;
  }
  get("start").value = meta.start;
  get("end").value = meta.end;
  show("snapshot", "Snapshot through " + formatDate(meta.end) + ", " + meta.end.slice(0, 4));
  get("snapshot").hidden = false;
  form.hidden = false;
}

async function load(initial = false) {
  inflight?.abort();
  const request = new AbortController();
  inflight = request;
  get("status").classList.remove("error");
  show("status", "Loading usage data…");
  try {
    const query = initial ? "" : new URLSearchParams(new FormData(form)).toString();
    const response = await fetch("/api/usage?" + query, { signal: request.signal, cache: "no-store" });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (!meta) init(result.meta);
    model = result;
    hovered = null;
    chartTip.hidden = true;
    get("dashboard").hidden = false;
    render();
    show("status", "");
  } catch (error) {
    if (error.name === "AbortError") return;
    get("status").classList.add("error");
    show("status", meta ? error.message + " Showing the last successful result." : "Could not load usage data. Reload the page to try again.");
  }
}

function render() {
  const { totals, daily, services, alerts, unavailable, start, end } = model;
  const hasRows = model.observed_rows > 0;
  const compared = services.filter((service) => service.comparison).length;
  show("requests", hasRows ? number.format(totals.requests) : "—");
  show("requests-note", hasRows ? plural(daily.filter((day) => day.observed).length, "day") + " with reported usage" : "No observations for the current filters");
  show("rate", percent(totals.error_rate));
  show("rate-note", hasRows ? number.format(totals.errors) + " failed requests" : "No observations for the current filters");
  show("review-count", compared ? String(alerts.length) : "—");
  show("review-note", compared ? "Of " + plural(compared, "service") + " with comparable weeks" : "Needs two weeks with matched data");
  const range = start === end ? formatDate(start) : formatDate(start) + " – " + formatDate(end);
  show("trend-range", range + " · " + (services.length === 1 ? services[0].service : plural(services.length, "service")));
  show("service-count", plural(services.length, "service"));
  get("gap-key").hidden = !unavailable.length;
  renderAlerts(alerts, compared);
  renderRows(services, daily);
  renderQuality(unavailable);
  drawChart();
}

function renderAlerts(alerts, compared) {
  const list = get("alerts");
  list.replaceChildren();
  if (!alerts.length) {
    const message = compared ? "No comparable service crossed the alert threshold." : "No comparable weeks for these filters.";
    list.append(element("p", message, "status"));
    return;
  }
  for (const { service, comparison } of alerts) {
    const box = element("article", "", "signal");
    const actions = element("div", "", "signal-actions");
    actions.append(serviceLink(service, "Inspect " + service));
    if (comparison.challenge) {
      const button = element("button", "Challenge this alert", "challenge-trigger");
      button.type = "button";
      button.setAttribute("aria-haspopup", "dialog");
      button.addEventListener("click", () => openAlertChallenge(service, comparison));
      actions.append(button);
    }
    box.append(
      element("strong", service + " errors are rising"),
      element("p", percent(comparison.prior_rate) + " → " + percent(comparison.recent_rate) + " (" + change(comparison.delta_pp) + ")"),
      element("p", "About " + number.format(comparison.excess_errors) + " more failed requests than expected at the prior rate.", "impact"),
      actions
    );
    list.append(box);
  }
}

function rateComparison(label, comparison) {
  const result = element("div", "", "challenge-result");
  const values = element("dd", "", "challenge-values");
  values.append(
    element("strong", comparison ? percent(comparison.prior_rate) + " → " + percent(comparison.recent_rate) : "Too few matched days"),
    element("span", comparison ? change(comparison.delta_pp) + " · " + plural(comparison.paired_days, "matched day") : "At least 5 are required")
  );
  result.append(element("dt", label), values);
  return result;
}

function openAlertChallenge(service, comparison) {
  const { removed_recent_date: recent, removed_prior_date: prior, without_worst_day: after, matched_days: days } = comparison.challenge;
  const dialog = get("challenge-dialog");
  const content = get("challenge-content");
  const summary = element("div", "", "challenge-summary");
  const comparisons = element("dl", "", "challenge-comparisons");
  comparisons.append(
    rateComparison("Original", comparison),
    rateComparison("Without worst day", after)
  );
  const verdict = after === null ? "Inconclusive" : after.worsening ? "Alert still holds" : "Alert falls below the threshold";
  const outcome = after === null ? "unknown" : after.worsening ? "holds" : "clears";
  summary.append(
    element("p", verdict, "challenge-verdict " + outcome),
    element("p", "The check removes " + formatDate(recent) + ", the worst recent day, and " + formatDate(prior) + ", its matched weekday.", "challenge-note"),
    comparisons
  );
  show("challenge-title", "Challenge the " + service + " alert");
  content.replaceChildren(summary, challengeEvidence(days, recent));
  dialog.showModal();
  content.scrollTop = 0;
}

function challengeEvidence(days, removedDate) {
  const evidence = element("section", "", "challenge-evidence");
  const table = element("table");
  const caption = element("caption");
  caption.append(
    element("strong", "Matched daily counts"),
    element("span", "Failed requests / total requests")
  );
  const header = element("thead");
  header.append(rowWithCells(["Prior week", "Latest week"].map((label) => {
    const cell = element("th", label);
    cell.scope = "col";
    return cell;
  })));
  const body = element("tbody");
  for (const day of days) {
    const removed = day.recent_date === removedDate;
    const row = rowWithCells([
      challengeDay(day.prior_date, day.prior, removed),
      challengeDay(day.recent_date, day.recent, removed),
    ]);
    if (removed) row.classList.add("removed-day");
    body.append(row);
  }
  table.append(caption, header, body);
  evidence.append(table);
  return evidence;
}

function challengeDay(date, { errors, requests }, removed) {
  const cell = element("td");
  cell.append(
    element("span", formatDate(date) + (removed ? " (removed)" : ""), "evidence-date"),
    element("span", number.format(errors) + " / " + number.format(requests), "evidence-count")
  );
  return cell;
}

function rowWithCells(cells) {
  const row = element("tr");
  for (const value of cells) row.append(value instanceof Node ? value : element("td", value));
  return row;
}

function renderRows(services, daily) {
  const serviceRows = get("service-rows");
  serviceRows.replaceChildren();
  if (!services.length) {
    const cell = element("td", "No services match these filters.", "empty");
    cell.colSpan = 6;
    serviceRows.append(rowWithCells([cell]));
  }
  for (const item of services) {
    const name = element("td");
    name.append(serviceLink(item.service));
    const comparison = item.comparison;
    const delta = comparison ? change(comparison.delta_pp) : "—";
    const deltaCell = element("td", delta, comparison?.worsening ? "bad" : comparison?.delta_pp <= -0.005 ? "good" : "");
    if (comparison) deltaCell.title = plural(comparison.paired_days, "matched day");
    const coverage = item.gaps ? item.observed_days + " / " + daily.length + " days · " + plural(item.gaps, "gap") : item.observed_days + " / " + daily.length + " days";
    serviceRows.append(rowWithCells([
      name, item.observed_days ? number.format(item.requests) : "—",
      item.observed_days ? number.format(item.errors) : "—",
      percent(item.error_rate), deltaCell, coverage,
    ]));
  }
  get("daily-rows").replaceChildren(...daily.map((day) => rowWithCells([
    formatDate(day.date), day.observed ? number.format(day.requests) : "—",
    day.observed ? number.format(day.errors) : "—", percent(day.error_rate),
    day.gaps ? plural(day.gaps, "gap") : day.observed ? "Reported" : "No observations",
  ])));
}

function renderQuality(unavailable) {
  show("quality-summary", "Data quality · " + plural(unavailable.length, "coverage gap") + " in view");
  const quality = meta.quality;
  const details = get("quality-details");
  details.replaceChildren(
    element("p", "Source file: " + meta.usable_rows + " usable of " + meta.source_rows + " rows. Service and region names are normalized before checking duplicates."),
    element("p", "Identical rows counted once: " + quality.duplicate_rows + ". Invalid rows excluded: " + quality.invalid_rows + ". Unknown latency values: " + quality.unknown_latency + ". Unknown cost values: " + quality.unknown_cost + ".")
  );
  if (!unavailable.length) return;
  const list = element("ul");
  for (const gap of unavailable) {
    const reason = gap.reason === "missing" ? "missing observation" : "conflicting records excluded";
    list.append(element("li", formatDate(gap.date) + " · " + gap.service + " · " + reason));
  }
  details.append(list, element("p", "Totals include reported traffic only. Weekly changes compare matched service-region days."));
}

function drawChart() {
  if (!model) return;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width < 1 || height < 1) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const left = 50, right = width - 12, top = 10, bottom = height - 24;
  const daily = model.daily;
  const values = daily.map((day) => day.observed ? day[metric] : null);
  const highest = Math.max(0, ...values.filter((value) => value !== null));
  const step = nicestStep(highest / 4 || (metric === "error_rate" ? 0.25 : 1));
  const ceiling = step * 4;
  const stride = (right - left) / Math.max(1, daily.length - 1);
  points = values.map((value, index) => ({
    x: daily.length === 1 ? (left + right) / 2 : left + stride * index,
    y: value === null ? null : bottom - value / ceiling * (bottom - top),
  }));

  ctx.font = "12px system-ui";
  ctx.fillStyle = "#f8e9cc";
  for (const [index, day] of daily.entries()) {
    if (!day.gaps) continue;
    const band = Math.min(18, stride * 0.85);
    ctx.fillRect(points[index].x - band / 2, top, band, bottom - top);
  }
  for (let tick = 0; tick <= 4; tick++) {
    const y = bottom - tick / 4 * (bottom - top);
    ctx.strokeStyle = "#e2e6ef";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.stroke();
    ctx.fillStyle = "#555f75";
    ctx.textAlign = "right";
    const tickValue = tick * step;
    ctx.fillText(metric === "error_rate" ? Number(tickValue.toFixed(4)) + "%" : compact.format(tickValue), left - 8, y + 4);
  }
  const labelCount = Math.min(daily.length, width < 420 ? 3 : 6);
  for (let label = 0; label < labelCount; label++) {
    const index = Math.round(label * (daily.length - 1) / Math.max(1, labelCount - 1));
    ctx.fillStyle = "#555f75";
    ctx.textAlign = index === daily.length - 1 && daily.length > 1 ? "right" : index === 0 && daily.length > 1 ? "left" : "center";
    ctx.fillText(formatDate(daily[index].date), points[index].x, height - 5);
  }
  const segments = [];
  let segment = [];
  for (const point of points) {
    if (point.y !== null) segment.push(point);
    else if (segment.length) {
      segments.push(segment);
      segment = [];
    }
  }
  if (segment.length) segments.push(segment);
  if (!segments.length) {
    ctx.fillStyle = "#555f75";
    ctx.textAlign = "center";
    ctx.fillText("No values in this view", (left + right) / 2, (top + bottom) / 2);
  }
  const gradient = ctx.createLinearGradient(0, top, 0, bottom);
  gradient.addColorStop(0, "#5944dc35");
  gradient.addColorStop(1, "#5944dc04");
  for (const series of segments) {
    ctx.beginPath();
    series.forEach(({ x, y }, index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = "#5140cb";
    ctx.lineWidth = 2.5;
    ctx.stroke();
    ctx.lineTo(series.at(-1).x, bottom);
    ctx.lineTo(series[0].x, bottom);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();
    if (series.length === 1) dot(series[0]);
  }

  function dot({ x, y }) {
    ctx.beginPath();
    ctx.arc(x, y, 3.5, 0, 2 * Math.PI);
    ctx.fillStyle = "#5140cb";
    ctx.fill();
  }
  const active = points[hovered];
  if (active && active.y !== null) dot(active);
}

function nicestStep(value) {
  const magnitude = 10 ** Math.floor(Math.log10(value));
  return [1, 2, 2.5, 5, 10].find((candidate) => candidate >= value / magnitude) * magnitude;
}

canvas.addEventListener("pointermove", (event) => {
  if (!points.length) return;
  const x = event.clientX - canvas.getBoundingClientRect().left;
  hovered = points.reduce((nearest, point, index) => Math.abs(point.x - x) < Math.abs(points[nearest].x - x) ? index : nearest, 0);
  const day = model.daily[hovered];
  const value = day.observed ? (metric === "requests" ? number.format(day.requests) + " requests" : percent(day.error_rate)) : "No observations";
  chartTip.textContent = formatDate(day.date) + " · " + value + (day.gaps ? "\nIncomplete coverage" : "");
  chartTip.hidden = false;
  chartTip.style.left = Math.max(0, Math.min(points[hovered].x + 8, canvas.clientWidth - chartTip.offsetWidth)) + "px";
  chartTip.style.top = "6px";
  drawChart();
});
canvas.addEventListener("pointerleave", () => {
  hovered = null;
  chartTip.hidden = true;
  drawChart();
});
new ResizeObserver(drawChart).observe(canvas);

for (const button of document.querySelectorAll("[data-metric]")) {
  button.addEventListener("click", () => {
    metric = button.dataset.metric;
    for (const control of document.querySelectorAll("[data-metric]")) {
      control.setAttribute("aria-pressed", String(control === button));
    }
    show("legend", metric === "requests" ? "Reported requests" : "Observed error rate");
    drawChart();
  });
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  load();
});
get("service").addEventListener("change", () => {
  if (form.reportValidity()) load();
});
get("reset").addEventListener("click", () => {
  form.reset();
  get("start").value = meta.start;
  get("end").value = meta.end;
  load();
});

load(true);

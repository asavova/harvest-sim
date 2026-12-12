const el = (id) => document.getElementById(id);
const form = document.querySelector("form");
let scenarios = [];
let lastRun;
let inspected;

function choices(select, rows) {
  select.replaceChildren(
    ...rows.map(([value, name]) => new Option(name, value)),
  );
}

function selectScenario() {
  const scenario = scenarios.find((s) => s.key === el("scenario").value);
  choices(
    el("group"),
    scenario.groups.map((g) => [g.name, g.name]),
  );
  selectGroup();
}

function selectGroup() {
  const scenario = scenarios.find((s) => s.key === el("scenario").value);
  const group = scenario.groups.find((g) => g.name === el("group").value);
  el("sampling").value = group.sample_ms;
  el("radio").value = group.transmit_ms;
}

function tableRow(body, values) {
  const row = body.insertRow();
  for (const value of values) row.insertCell().textContent = value;
}

function showMetrics(report) {
  const totals = report.totals;
  const entries = [
    ["Harvested", (totals.harvested_nj / 1e9).toFixed(4) + " J"],
    ["Consumed", (totals.consumed_nj / 1e9).toFixed(4) + " J"],
    ["Spilled at capacity", (totals.spilled_nj / 1e9).toFixed(4) + " J"],
    [
      "First shutdown",
      totals.first_shutdown_ms === null
        ? "None"
        : totals.first_shutdown_ms / 1000 + " s",
    ],
    ["Total downtime", totals.downtime_ms / 1000 + " device-seconds"],
    ["Worst delivered latency", totals.data.latency_max_ms / 1000 + " s"],
  ];
  el("metrics").replaceChildren();
  for (const [label, value] of entries) {
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    definition.textContent = value;
    el("metrics").append(term, definition);
  }
  el("delivery").replaceChildren();
  for (const group of report.groups) {
    const data = group.totals.data;
    tableRow(el("delivery"), [
      group.name,
      data.created,
      data.delivered,
      data.expired,
      data.dropped,
      data.pending,
    ]);
  }
}

function inspectGroup() {
  inspected = lastRun.groups.find((g) => g.name === el("view-group").value);
  el("sample-index").max = inspected.observations.length - 1;
  el("sample-index").value = el("sample-index").max;
  el("events").replaceChildren();
  for (const event of inspected.events.slice().reverse()) {
    tableRow(el("events"), [
      event.time_ms / 1000,
      event.event,
      event.state,
      event.charge_nj / 1e6,
    ]);
  }
  draw();
}

function draw() {
  if (!inspected) return;
  const canvas = el("chart");
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  const rows = inspected.observations;
  const ceiling = Math.max(1, ...rows.map((r) => r.charge_nj));
  const pad = 52;
  const right = width - 12;
  const bottom = height - 27;
  const x = (ms) => pad + ((right - pad) * ms) / lastRun.duration_ms;
  const y = (charge) => bottom - ((bottom - 14) * charge) / ceiling;
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#425c50";
  ctx.strokeStyle = "#d1dcd4";
  for (const fraction of [0, 0.5, 1]) {
    const yy = y(fraction * ceiling);
    ctx.beginPath();
    ctx.moveTo(pad, yy);
    ctx.lineTo(right, yy);
    ctx.stroke();
    ctx.fillText(((fraction * ceiling) / 1e9).toPrecision(2) + " J", 1, yy + 4);
  }
  ctx.fillText("0 s", pad, height - 5);
  ctx.textAlign = "right";
  ctx.fillText(lastRun.duration_ms / 1000 + " s", right, height - 5);
  ctx.strokeStyle = "#1c7455";
  ctx.lineWidth = 2;
  ctx.beginPath();
  rows.forEach((r, i) => {
    if (i === 0) ctx.moveTo(x(r.time_ms), y(r.charge_nj));
    else ctx.lineTo(x(r.time_ms), y(r.charge_nj));
  });
  ctx.stroke();
  const reading = rows[Number(el("sample-index").value)];
  ctx.fillStyle = "#975621";
  ctx.beginPath();
  ctx.arc(x(reading.time_ms), y(reading.charge_nj), 4, 0, 2 * Math.PI);
  ctx.fill();
  el("reading").textContent = [
    reading.time_ms / 1000 + " s",
    reading.state,
    reading.charge_nj / 1e9 + " J",
    "Input " + reading.input_uw + " µW",
    "load " + reading.load_uw + " µW",
  ].join(" · ");
}

async function run(event) {
  event.preventDefault();
  el("submit").disabled = true;
  el("status").textContent = "Simulating…";
  try {
    const request = {
      scenario: el("scenario").value,
      group: el("group").value,
      sample_ms: Number(el("sampling").value),
      transmit_ms: Number(el("radio").value),
    };
    const response = await fetch("/lab/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    if (!response.ok) throw Error(await response.text());
    lastRun = await response.json();
    el("results").hidden = false;
    el("run-name").textContent = lastRun.name;
    el("scope").textContent =
      lastRun.device_count +
      " devices · " +
      lastRun.duration_ms / 1000 +
      " simulated seconds";
    showMetrics(lastRun);
    choices(
      el("view-group"),
      lastRun.groups.map((g) => [g.name, g.name]),
    );
    el("view-group").value = request.group;
    inspectGroup();
    el("status").textContent = "Completed.";
  } catch (error) {
    el("status").textContent = error.message;
  } finally {
    el("submit").disabled = false;
  }
}

el("scenario").addEventListener("change", selectScenario);
el("group").addEventListener("change", selectGroup);
el("view-group").addEventListener("change", inspectGroup);
el("sample-index").addEventListener("input", draw);
window.addEventListener("resize", draw);
form.addEventListener("submit", run);
try {
  const response = await fetch("/lab/catalog");
  if (!response.ok) throw Error("Could not load scenarios");
  scenarios = await response.json();
  choices(
    el("scenario"),
    scenarios.map((s) => [s.key, s.name]),
  );
  selectScenario();
  el("submit").disabled = false;
} catch (error) {
  el("status").textContent = error.message;
}

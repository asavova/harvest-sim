const $ = (id) => document.getElementById(id);
const fields = [
  ["devices", "Devices", 10, 1, 1],
  ["days", "Duration (days)", 1, 0, "any"],
  ["capacity-j", "Capacity per device (J)", 10, 0.005, "any"],
  ["initial-j", "Initial charge per device (J)", 5, 0, "any"],
  ["harvest-uw", "Harvest per device (µW)", 20, 0, 1],
  ["sample-s", "Sampling interval (s)", 300, 0.001, 0.001],
  ["transmit-s", "Transmission interval (s)", 900, 0.001, 0.001],
];
for (const [key, name, value, min, step] of fields) {
  const label = document.createElement("label"),
    input = document.createElement("input");
  label.htmlFor = input.id = input.name = key;
  label.textContent = name;
  Object.assign(input, { type: "number", value, min, step, required: true });
  $("inputs").append(label, input);
}
const form = document.querySelector("form"),
  button = form.querySelector("button"),
  fmt = (n) => n.toLocaleString("en", { maximumFractionDigits: 6 });
const mode = $("mode");
let freeSettings = {};
let bestScore = null;
function recordAttempt(result, settings) {
  const mission = result.mission;
  if (mission.qualified && (bestScore === null || mission.score > bestScore)) {
    bestScore = mission.score;
  }
  $("best").textContent =
    bestScore === null
      ? "No qualifying run yet."
      : "Best qualifying run: " + bestScore + " completed radio jobs.";
  const reasons = [];
  if (result.samples < mission.target_samples)
    reasons.push("Sample target missed");
  if (result.rejected) reasons.push(result.rejected + " rejected");
  if (result.shutdowns) reasons.push(result.shutdowns + " shutdowns");
  const row = $("attempts").insertRow(0);
  for (const value of [
    settings["sample-s"] + " / " + settings["transmit-s"],
    result.samples,
    result.transmissions,
    mission.qualified ? "Qualified" : reasons.join(", "),
  ]) {
    row.insertCell().textContent = value;
  }
}

async function changeMode() {
  const mission = mode.value === "mission";
  if (mission) {
    freeSettings = Object.fromEntries(new FormData(form));
    mode.disabled = button.disabled = true;
    try {
      const response = await fetch("/mission");
      if (!response.ok) throw Error("Could not load challenge");
      const rules = await response.json();
      for (const [key, value] of Object.entries(rules.fixed)) {
        $(key).value = value;
        $(key).readOnly = true;
      }
      $("sample-s").value = 300;
      $("transmit-s").value = 900;
      $("brief").textContent =
        "Keep one field station running for 24 hours. Collect at least " +
        rules.target_samples +
        " samples with zero shutdowns and zero rejected jobs. How many radio jobs can you complete?";
    } catch (error) {
      mode.value = "free";
      $("status").textContent = error.message;
      mode.disabled = button.disabled = false;
      return;
    }
  } else {
    for (const [key, value] of Object.entries(freeSettings)) {
      $(key).readOnly = false;
      $(key).value = value;
    }
  }
  $("brief").hidden = $("history").hidden = !mission;
  await run();
}
mode.addEventListener("change", changeMode);
function drawEnergy(trace, duration) {
  const values = trace.map((point) => point[1] / 1e9);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const coords = trace.map(([time, energy]) => [
    5 + (690 * time) / (duration || 1),
    high === low ? 95 : 180 - (170 * (energy / 1e9 - low)) / (high - low),
  ]);
  $("line").setAttribute("points", coords.join(" "));
  $("fill").setAttribute(
    "points",
    [[5, 180], ...coords, [coords.at(-1)[0], 180]].join(" "),
  );
  $("range").textContent =
    "Fleet total · " + fmt(low) + " to " + fmt(high) + " J";
  $("end").textContent = "Day " + fmt(duration / 86400000);
}

let stationReadings;
let runDuration;
let selectedPart = "battery";
const components = {
  panel: [
    "Solar panel",
    "The simulator supplies constant electrical power throughout this run.",
  ],
  board: [
    "Controller board",
    "Inspect the operating state and total device load at this observation.",
  ],
  battery: ["Battery pack", "Inspect stored energy at this point in the run."],
  radio: [
    "Radio antenna",
    "Inspect whether the radio is transmitting or receiving at this observation.",
  ],
};

function inspectComponent(reading) {
  const capacity = stationReadings.capacity_nj;
  const radioActive = ["Transmission", "Reception"].includes(reading.state);
  const values = {
    panel: [fmt(reading.input_uw) + " µW", "Electrical input"],
    board: [reading.state, "Device load · " + fmt(reading.load_uw) + " µW"],
    battery: [
      ((100 * reading.charge_nj) / capacity).toFixed(1) + "%",
      fmt(reading.charge_nj / 1e9) + " J of " + fmt(capacity / 1e9) + " J",
    ],
    radio: [
      radioActive ? reading.state : "Idle",
      "Station state · " + reading.state,
    ],
  };
  [$("part-title").textContent, $("part-help").textContent] =
    components[selectedPart];
  [$("part-value").textContent, $("part-detail").textContent] =
    values[selectedPart];
  for (const pin of document.querySelectorAll("[data-part]")) {
    pin.setAttribute("aria-pressed", String(pin.dataset.part === selectedPart));
  }
}
for (const pin of document.querySelectorAll("[data-part]")) {
  pin.addEventListener("click", () => {
    selectedPart = pin.dataset.part;
    if (stationReadings) updateInstrument();
  });
}

function updateInstrument() {
  const reading = stationReadings.readings[Number($("replay").value)];
  inspectComponent(reading);
  const percentage = (100 * reading.charge_nj) / stationReadings.capacity_nj;
  $("state").textContent = reading.state;
  $("percent").textContent = percentage.toFixed(1) + "%";
  $("meter").value = percentage;
  $("input-power").textContent = fmt(reading.input_uw) + " µW";
  $("load").textContent = fmt(reading.load_uw) + " µW";
  $("energy").textContent = fmt(reading.charge_nj / 1e9) + " J";
  const date = Math.floor(reading.time_ms / 86400000);
  const time = new Date(reading.time_ms % 86400000).toISOString().slice(11, 23);
  $("clock").textContent = "Day " + date + " · " + time;
  $("replay").setAttribute("aria-valuetext", $("clock").textContent);
  const x = 5 + (690 * reading.time_ms) / (runDuration || 1);
  $("cursor").setAttribute("x1", x);
  $("cursor").setAttribute("x2", x);
}
$("replay").addEventListener("input", updateInstrument);

function showResults(result) {
  stationReadings = result.station;
  runDuration = result.duration_ms;
  $("replay").max = stationReadings.readings.length - 1;
  $("replay").value = $("replay").max;
  $("replay").disabled = stationReadings.readings.length < 2;
  updateInstrument();
  $("charge").textContent = fmt(result.charge / 1e9) + " J";
  $("samples").textContent = fmt(result.samples);
  $("tx").textContent = fmt(result.transmissions);
  drawEnergy(result.trace, result.duration_ms);
  const rows = [
    ["Harvested", fmt(result.harvested / 1e9) + " J"],
    ["Consumed", fmt(result.consumed / 1e9) + " J"],
    ["Spilled at capacity", fmt(result.spilled / 1e9) + " J"],
    ["Rejected jobs", fmt(result.rejected)],
    ["Shutdowns", fmt(result.shutdowns)],
    ["Recoveries", fmt(result.recoveries)],
    ["Events executed", fmt(result.events)],
  ];
  $("stats").replaceChildren();
  for (const [label, value] of rows) {
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    definition.textContent = value;
    $("stats").append(term, definition);
  }
  $("status").textContent =
    "Completed in " +
    fmt(result.elapsed) +
    " s · " +
    fmt(result.devices) +
    (result.devices === 1 ? " device" : " devices");
}

async function run(event) {
  if (event) event.preventDefault();
  mode.disabled = button.disabled = true;
  $("status").textContent = "Simulating…";
  try {
    const settings = Object.fromEntries(new FormData(form));
    const mission = mode.value === "mission";
    const payload = mission
      ? {
          "sample-s": settings["sample-s"],
          "transmit-s": settings["transmit-s"],
        }
      : settings;
    const response = await fetch(mission ? "/mission" : "/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw Error(await response.text());
    const result = await response.json();
    if (mission) recordAttempt(result, settings);
    showResults(result);
  } catch (error) {
    $("status").textContent = "Run failed. " + error.message;
  } finally {
    mode.disabled = button.disabled = false;
  }
}
form.addEventListener("submit", run);
run();

/* =========================================================
   app.js – PowerForecast India frontend logic
   ========================================================= */

"use strict";

// ── State ────────────────────────────────────────────────────────────────
let historyChart = null;
let lastPrediction = null;

// Per-state demand range for the scale bar (rough empirical ranges in MW)
const STATE_RANGES = {
  "Delhi":            [3000,  9000],
  "Maharashtra":      [15000, 35000],
  "Uttar Pradesh":    [12000, 28000],
  "Tamil Nadu":       [10000, 22000],
  "Gujarat":          [12000, 25000],
  "Andhra Pradesh":   [8000,  18000],
  "Rajasthan":        [8000,  18000],
  "Karnataka":        [8000,  18000],
  "West Bengal":      [6000,  14000],
  "Madhya Pradesh":   [8000,  18000],
  "Telangana":        [7000,  15000],
  "Bihar":            [4000,  10000],
  "Haryana":          [5000,  12000],
  "Punjab":           [6000,  14000],
  "Odisha":           [3500,  8000],
  "Jharkhand":        [2500,  6000],
  "Chhattisgarh":     [3500,  7500],
  "Kerala":           [3000,  6500],
  "Assam":            [1000,  2500],
  "Uttarakhand":      [1500,  3500],
  "Himachal Pradesh": [700,   2000],
  "Jammu and Kashmir & Ladakh": [1200, 3000],
  "Goa":              [300,   800],
  "Chandigarh":       [300,   700],
  "Puducherry":       [150,   400],
  "Arunachal Pradesh":[100,   350],
  "Nagaland":         [80,    250],
  "Manipur":          [120,   300],
  "Meghalaya":        [150,   400],
  "Mizoram":          [60,    200],
  "Tripura":          [150,   400],
  "Sikkim":           [60,    180],
};
const DEFAULT_RANGE = [500, 40000];

// ── DOM helpers ──────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);

// ── Init ─────────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  initDateChip();
  initHistoryChart();
  loadStateHistory();

  $("prediction_date").addEventListener("change", () => {
    updateDateChip();
    checkWeatherAvailability();
  });
  $("state").addEventListener("change", loadStateHistory);
});

// ── Date chip + weekend auto-detect ──────────────────────────────────────
function initDateChip() {
  updateDateChip();
  checkWeatherAvailability();
}

function updateDateChip() {
  const dateVal = $("prediction_date").value;
  const chip = $("weekend-chip");
  if (!dateVal) { chip.textContent = "—"; chip.className = "date-info-chip"; return; }

  const d = new Date(dateVal + "T00:00:00");
  const dow = d.getDay(); // 0=Sun, 6=Sat
  const days = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];

  if (dow === 0 || dow === 6) {
    chip.textContent = `📅 ${days[dow]} – Weekend`;
    chip.className = "date-info-chip weekend";
  } else {
    chip.textContent = `📅 ${days[dow]} – Weekday`;
    chip.className = "date-info-chip weekday";
  }
}

function checkWeatherAvailability() {
  const dateVal = $("prediction_date").value;
  const badge = $("weather-auto-badge");
  if (!dateVal) { badge.style.display = "none"; return; }

  const today = new Date();
  const target = new Date(dateVal + "T00:00:00");
  const diffDays = Math.round((target - today) / 86400000);

  if (diffDays >= 0 && diffDays <= 5) {
    badge.style.display = "flex";
  } else {
    badge.style.display = "none";
  }
}

// ── History sparkline ─────────────────────────────────────────────────────
function initHistoryChart() {
  const ctx = document.getElementById("historyChart").getContext("2d");
  historyChart = new Chart(ctx, {
    type: "line",
    data: { labels: [], datasets: [{
      label: "Demand (MW)",
      data: [],
      borderColor: "#f0a500",
      backgroundColor: "rgba(240,165,0,0.08)",
      borderWidth: 2,
      pointRadius: 0,
      pointHoverRadius: 4,
      fill: true,
      tension: 0.35,
    }]},
    options: {
      responsive: true,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "#1c2330",
          borderColor: "#30363d",
          borderWidth: 1,
          titleColor: "#8b949e",
          bodyColor: "#e6edf3",
          callbacks: {
            label: ctx => `  ${ctx.parsed.y.toLocaleString()} MW`
          }
        }
      },
      scales: {
        x: {
          ticks: { color: "#6e7681", maxTicksLimit: 6, font: { size: 10 } },
          grid:  { color: "rgba(48,54,61,0.5)" }
        },
        y: {
          ticks: {
            color: "#6e7681", font: { size: 10 },
            callback: v => (v >= 1000 ? (v/1000).toFixed(1)+"k" : v)
          },
          grid: { color: "rgba(48,54,61,0.5)" }
        }
      }
    }
  });
}

async function loadStateHistory() {
  const state = $("state").value;
  if (!state) return;

  $("chart-state-label").textContent = state;
  $("chart-empty").style.display = "none";

  try {
    const res = await fetch(`/api/history/${encodeURIComponent(state)}`);
    const data = await res.json();

    if (!data.dates || data.dates.length === 0) {
      $("chart-empty").style.display = "block";
      historyChart.data.labels = [];
      historyChart.data.datasets[0].data = [];
      historyChart.update("none");
      return;
    }

    // Thin labels to avoid clutter (show ~8 labels)
    const step = Math.max(1, Math.floor(data.dates.length / 8));
    const labels = data.dates.map((d, i) => (i % step === 0) ? d.slice(5) : ""); // MM-DD

    historyChart.data.labels = labels;
    historyChart.data.datasets[0].data = data.values;
    historyChart.data.datasets[0].label = `${state} Demand (MW)`;
    historyChart.update();

    // Pre-fill weather defaults based on state median
    if (data.values.length > 0) {
      // No weather in history API, just a note
    }
  } catch (e) {
    console.warn("History fetch failed:", e);
    $("chart-empty").textContent = "History unavailable.";
    $("chart-empty").style.display = "block";
  }
}

// ── Prediction submission ─────────────────────────────────────────────────
async function submitPrediction() {
  const btn = $("predict-btn");
  const overlay = $("loading-overlay");

  // Gather inputs
  const state         = $("state").value;
  const predDate      = $("prediction_date").value;
  const isHoliday     = $("is_holiday").checked ? 1 : 0;
  const tempMean      = parseFloat($("temperature_mean").value);
  const pressureMean  = parseFloat($("pressure_mean").value);
  const rainfallSum   = parseFloat($("rainfall_sum").value);
  const windSpeedMax  = parseFloat($("wind_speed_max").value);

  // Basic validation
  if (!state) { showError("Please select a state."); return; }
  if (!predDate) { showError("Please select a prediction date."); return; }
  if (isNaN(tempMean) || isNaN(pressureMean) || isNaN(rainfallSum) || isNaN(windSpeedMax)) {
    showError("Please fill in all weather fields with valid numbers."); return;
  }

  // Build payload
  const payload = {
    state,
    prediction_date: predDate,
    is_holiday:      isHoliday,
    temperature_mean: tempMean,
    pressure_mean:    pressureMean,
    rainfall_sum:     rainfallSum,
    wind_speed_max:   windSpeedMax,
  };

  // Optional manual lags
  const lagFields = ["lag_1", "lag_7", "lag_14", "lag_30"];
  for (const f of lagFields) {
    const el = $(f);
    if (el && el.value.trim() !== "") {
      payload[f] = parseFloat(el.value);
    }
  }

  // Show loading
  btn.disabled = true;
  overlay.style.display = "flex";
  hideResultPanels();

  try {
    const res = await fetch("/predict", {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify(payload),
    });

    const data = await res.json();

    if (!res.ok || data.error) {
      showError(data.error || "Prediction failed. Please try again.");
      return;
    }

    lastPrediction = data;
    showResult(data, payload);

  } catch (err) {
    showError("Network error: " + err.message);
  } finally {
    btn.disabled = false;
    overlay.style.display = "none";
  }
}

// ── Display result ────────────────────────────────────────────────────────
function showResult(data, payload) {
  hideResultPanels();

  // State + date labels
  $("res-state").textContent = data.state;
  $("res-date").textContent  = formatDate(data.date);

  // Demand value with animated counter
  animateCount($("res-mw"), data.prediction_mw, 0, 900);
  $("res-gw").textContent = `≈ ${data.prediction_gw} GW`;

  // Badges
  const badgesEl = $("res-badges");
  badgesEl.innerHTML = "";

  const srcBadge = document.createElement("span");
  srcBadge.className = "badge badge-source";
  srcBadge.textContent = data.weather_auto ? "🔄 Weather: Auto" : "✏️ Weather: Manual";
  badgesEl.appendChild(srcBadge);

  const d = new Date(data.date + "T00:00:00");
  const dow = d.getDay();
  if (dow === 0 || dow === 6) {
    const wkBadge = document.createElement("span");
    wkBadge.className = "badge badge-weekend";
    wkBadge.textContent = "📅 Weekend";
    badgesEl.appendChild(wkBadge);
  } else {
    const wkBadge = document.createElement("span");
    wkBadge.className = "badge badge-weekday";
    wkBadge.textContent = "📅 Weekday";
    badgesEl.appendChild(wkBadge);
  }

  if (payload.is_holiday) {
    const hlBadge = document.createElement("span");
    hlBadge.className = "badge badge-holiday";
    hlBadge.textContent = "🎉 Holiday";
    badgesEl.appendChild(hlBadge);
  }

  // Scale bar position
  const range = STATE_RANGES[data.state] || DEFAULT_RANGE;
  const [lo, hi] = range;
  let pct = (data.prediction_mw - lo) / (hi - lo);
  pct = Math.min(1, Math.max(0, pct));
  setTimeout(() => {
    $("scale-bar").style.left = `${pct * 100}%`;
  }, 100);

  $("result-placeholder").style.display = "none";
  $("result-content").style.display = "flex";

  // Debug panel
  const debugPanel = $("debug-panel");
  debugPanel.style.display = "block";
  const featureInfo = {
    state:          data.state,
    date:           data.date,
    is_holiday:     payload.is_holiday,
    temperature_mean: payload.temperature_mean,
    pressure_mean:    payload.pressure_mean,
    rainfall_sum:     payload.rainfall_sum,
    wind_speed_max:   payload.wind_speed_max,
    cyclic: {
      month_sin: +Math.sin(2*Math.PI*(new Date(data.date+"T00:00:00").getMonth()+1)/12).toFixed(4),
      month_cos: +Math.cos(2*Math.PI*(new Date(data.date+"T00:00:00").getMonth()+1)/12).toFixed(4),
      day_sin:   +Math.sin(2*Math.PI*new Date(data.date+"T00:00:00").getDate()/31).toFixed(4),
      day_cos:   +Math.cos(2*Math.PI*new Date(data.date+"T00:00:00").getDate()/31).toFixed(4),
    },
    lag_overrides: ["lag_1","lag_7","lag_14","lag_30"].reduce((acc,k) => {
      if (payload[k] !== undefined) acc[k] = payload[k];
      return acc;
    }, {}),
    prediction_mw: data.prediction_mw,
    weather_auto:  data.weather_auto,
  };
  $("debug-features").textContent = JSON.stringify(featureInfo, null, 2);
}

// ── Error display ─────────────────────────────────────────────────────────
function showError(msg) {
  hideResultPanels();
  $("error-message").textContent = msg;
  $("result-error").style.display = "block";
  $("result-placeholder").style.display = "none";
}

function hideResultPanels() {
  $("result-content").style.display = "none";
  $("result-error").style.display = "none";
  $("result-placeholder").style.display = "none";
}

// ── Utilities ─────────────────────────────────────────────────────────────
function formatDate(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  return d.toLocaleDateString("en-IN", { day:"numeric", month:"short", year:"numeric" });
}

function animateCount(el, targetVal, startVal = 0, duration = 800) {
  const start = performance.now();
  const range = targetVal - startVal;
  function step(now) {
    const elapsed = now - start;
    const progress = Math.min(elapsed / duration, 1);
    // ease-out cubic
    const eased = 1 - Math.pow(1 - progress, 3);
    const current = startVal + range * eased;
    el.textContent = Math.round(current).toLocaleString("en-IN");
    if (progress < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}

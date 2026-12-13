const $ = (selector) => document.querySelector(selector);
let chart;
let cachedState;
let toastTimer;
const cropIcons = {Rice: "♧", Tomato: "◉", Cotton: "❋", Wheat: "♨", Sugarcane: "♢", Groundnut: "◌"};

function showToast(message, isError = false) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

async function postControl(payload) {
  const response = await fetch("/api/control", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Could not update irrigation settings.");
  await refreshDashboard();
}

function renderZones(zones, profiles) {
  $("#zoneList").innerHTML = zones.map(zone => {
    const target = profiles[zone.crop].target;
    const minimum = profiles[zone.crop].min;
    const status = zone.moisture < minimum ? ["Needs water", "dry"] : zone.moisture > target + 15 ? ["Very wet", "wet"] : ["Optimal", "optimal"];
    const barClass = status[1] === "dry" ? "low" : status[1] === "wet" ? "high" : "";
    return `<div class="zone-row">
      <div class="zone-name"><span class="crop-icon">${cropIcons[zone.crop] || "♧"}</span><span><strong>${zone.name}</strong><small>${zone.crop} · target ${minimum}–${target}%</small></span></div>
      <div class="zone-progress"><span class="${barClass}" style="width:${zone.moisture}%"></span></div>
      <span class="zone-percent">${zone.moisture}%</span><span class="zone-status ${status[1]}">${status[0]}</span>
      <button class="zone-toggle ${zone.enabled ? "on" : ""}" role="switch" aria-checked="${zone.enabled}" aria-label="Toggle ${zone.name}" data-zone="${zone.id}"><span></span></button>
    </div>`;
  }).join("");
  document.querySelectorAll(".zone-toggle").forEach(button => button.addEventListener("click", async () => {
    try {
      await postControl({zone_id: button.dataset.zone, enabled: button.getAttribute("aria-checked") !== "true"});
      showToast("Irrigation zone updated.");
    } catch (error) { showToast(error.message, true); }
  }));
}

function renderAlerts(alerts) {
  const list = $("#alertList");
  if (!alerts.length) {
    list.innerHTML = '<div class="loading">No alerts right now. Your farm is looking good.</div>';
    return;
  }
  list.innerHTML = alerts.map(alert => `<div class="alert-item"><span class="alert-icon ${alert.type}">${alert.type === "warning" ? "!" : alert.type === "success" ? "✓" : "↗"}</span><span><strong>${alert.title}</strong><small>${alert.detail}</small></span></div>`).join("");
}

function renderSensors(sensors) {
  $("#sensorList").innerHTML = sensors.map(sensor => `<div class="sensor-row"><span class="sensor-glyph">⌁</span><strong>${sensor.name} sensor</strong><span class="sensor-reading">${sensor.reading}</span><span class="online-tag ${sensor.status === "Online" ? "" : sensor.status === "Abnormal" ? "abnormal" : "offline"}"><i></i>${sensor.status}</span></div>`).join("");
  const online = sensors.filter(sensor => sensor.status === "Online").length;
  $("#sensorCount").innerHTML = `<i></i> ${online} of ${sensors.length} online`;
  $(".all-good").innerHTML = online === sensors.length ? "<i></i> All systems good" : `! ${sensors.length - online} sensor${online === sensors.length - 1 ? "" : "s"} need attention`;
  $(".all-good").classList.toggle("sensor-warning", online !== sensors.length);
  $("#sensorTestButton").textContent = sensors.some(sensor => sensor.status === "Disconnected") ? "Restore simulated sensor" : "Simulate sensor fault";
  $("#abnormalTestButton").textContent = sensors.some(sensor => sensor.status === "Abnormal") ? "Restore normal reading" : "Simulate abnormal reading";
}

function renderState(state) {
  cachedState = state;
  $("#moistureValue").textContent = state.moisture;
  $("#moistureMeter").style.width = `${state.moisture}%`;
  $("#temperatureValue").textContent = state.temperature;
  $("#tankValue").textContent = state.tank;
  $("#tankMeter").style.width = `${state.tank}%`;
  $("#waterValue").textContent = Math.round(state.water_today).toLocaleString();
  $("#weatherCondition").textContent = state.weather.condition;
  $("#weatherSource").textContent = state.weather.source;
  $("#weatherBigTemp").textContent = `${state.temperature}°`;
  $("#weatherBigCondition").textContent = state.weather.condition;
  $("#feelsLike").textContent = `${state.feels_like}°`;
  $("#humidityValue").textContent = `${state.humidity}%`;
  $("#rainChance").textContent = `${state.weather.rain_chance}%`;
  $("#weatherLocation").textContent = `${state.weather.city}, India`;
  $("#weatherRecommendation").textContent = state.weather.rain_expected || state.weather.rain_chance >= 60
    ? "Rain is likely—irrigation is paused to conserve water."
    : "No significant rain expected. Dry zones can be watered as needed.";
  $("#solarValue").textContent = state.solar_power.toFixed(1);
  $("#energyValue").textContent = state.energy_today.toFixed(1);
  $("#flowValue").textContent = state.flow_lpm.toFixed(1);
  $("#leakTestButton").textContent = state.leak_simulated ? "Stop simulated flow anomaly" : "Simulate flow anomaly";
  $("#systemStatus").innerHTML = `<i></i> ${state.system_status}`;
  $("#pumpBadge").textContent = state.pump_on ? "ON" : "OFF";
  $("#pumpBadge").classList.toggle("on", state.pump_on);
  $("#pumpDescription").textContent = state.pump_on ? "Delivering water to active zones" : "Ready for the next cycle";
  $("#autoMode").classList.toggle("selected", state.mode === "auto");
  $("#manualMode").classList.toggle("selected", state.mode === "manual");
  $("#pumpSwitch").disabled = state.mode !== "manual";
  $("#pumpSwitch").classList.toggle("on", state.pump_on);
  $("#pumpSwitch").setAttribute("aria-checked", String(state.pump_on));
  $("#manualHint").textContent = state.mode === "manual" ? "Pump can be controlled manually" : "Switch to manual mode to control";
  renderZones(state.zones, state.crop_profiles);
  renderAlerts(state.alerts);
  renderSensors(state.sensors);
  populateProfileEditor(state.crop_profiles);
}

function populateProfileEditor(profiles) {
  const selector = $("#profileCrop");
  const activeCrop = selector.value;
  if (!selector.options.length) {
    selector.innerHTML = Object.keys(profiles).map(crop => `<option value="${crop}">${crop}</option>`).join("");
  }
  if (activeCrop && profiles[activeCrop]) selector.value = activeCrop;
  const profile = profiles[selector.value];
  if (profile && !["profileMin", "profileTarget"].includes(document.activeElement.id)) {
    $("#profileMin").value = profile.min;
    $("#profileTarget").value = profile.target;
  }
}

async function refreshDashboard() {
  try {
    const [stateResponse, historyResponse] = await Promise.all([fetch("/api/state"), fetch("/api/history")]);
    if (!stateResponse.ok || !historyResponse.ok) throw new Error("Unable to reach the irrigation service.");
    const [state, history] = await Promise.all([stateResponse.json(), historyResponse.json()]);
    renderState(state);
    $("#weeklyWater").textContent = Math.round(history.weekly).toLocaleString();
    $("#monthlyWater").textContent = Math.round(history.monthly).toLocaleString();
    renderChart(history);
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderChart(history) {
  const weeklyView = $("#chartPeriod").value === "week";
  const labels = weeklyView ? history.weekly_labels : history.labels;
  const values = weeklyView ? history.weekly_values : history.values;
  const ctx = $("#waterChart").getContext("2d");
  if (chart) chart.destroy();
  const gradient = ctx.createLinearGradient(0, 0, 0, 190);
  gradient.addColorStop(0, "rgba(77, 151, 92, .18)");
  gradient.addColorStop(1, "rgba(77, 151, 92, 0)");
  chart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [{
        data: values,
        borderColor: "#4b965c",
        backgroundColor: gradient,
        fill: true,
        tension: .38,
        borderWidth: 2,
        pointRadius: 0,
        pointHoverRadius: 4
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {legend: {display: false}, tooltip: {displayColors: false, callbacks: {label: item => `${Math.round(item.raw).toLocaleString()} L`}}},
      scales: {
        x: {grid: {display: false}, border: {display: false}, ticks: {color: "#99a29a", maxTicksLimit: 6, font: {size: 9}}},
        y: {beginAtZero: true, border: {display: false, dash: [3, 4]}, grid: {color: "#edf0ed"}, ticks: {color: "#99a29a", font: {size: 9}, callback: value => `${value} L`}}
      }
    }
  });
}

$("#refreshButton").addEventListener("click", async () => {
  await refreshDashboard();
  showToast("Dashboard data refreshed.");
});
$("#autoMode").addEventListener("click", async () => {
  try { await postControl({mode: "auto"}); showToast("Automatic irrigation enabled."); }
  catch (error) { showToast(error.message, true); }
});
$("#manualMode").addEventListener("click", async () => {
  try { await postControl({mode: "manual"}); showToast("Manual mode enabled."); }
  catch (error) { showToast(error.message, true); }
});
$("#pumpSwitch").addEventListener("click", async () => {
  if (!cachedState) return;
  try { await postControl({pump_on: !cachedState.pump_on}); showToast("Pump setting updated."); }
  catch (error) { showToast(error.message, true); }
});
$("#clearAlerts").addEventListener("click", () => {
  $("#alertList").innerHTML = '<div class="loading">Alerts dismissed. New alerts will appear here.</div>';
  showToast("Alerts dismissed for this view.");
});
$("#viewZones").addEventListener("click", async () => {
  const zone = cachedState && cachedState.zones.find(item => item.enabled);
  if (!zone) { showToast("Enable a zone to change its crop.", true); return; }
  const crops = Object.keys(cachedState.crop_profiles);
  const selected = prompt(`Change ${zone.name} crop. Enter a crop: ${crops.join(", ")}`, zone.crop);
  if (!selected) return;
  const crop = crops.find(item => item.toLowerCase() === selected.trim().toLowerCase());
  if (!crop) { showToast("That crop is not in the crop profile list.", true); return; }
  try {
    await postControl({zone_id: zone.id, crop});
    showToast(`${zone.name} now uses the ${crop} moisture profile.`);
  } catch (error) { showToast(error.message, true); }
});
$("#chartPeriod").addEventListener("change", async event => {
  try {
    const response = await fetch("/api/history");
    const history = await response.json();
    renderChart(history);
  } catch (error) { showToast("Could not load usage history.", true); }
});
$("#profileCrop").addEventListener("change", () => {
  const profile = cachedState.crop_profiles[$("#profileCrop").value];
  $("#profileMin").value = profile.min;
  $("#profileTarget").value = profile.target;
});
$("#saveProfile").addEventListener("click", async () => {
  const crop_name = $("#profileCrop").value;
  const profile = {min: Number($("#profileMin").value), target: Number($("#profileTarget").value)};
  try {
    await postControl({crop_name, profile});
    showToast(`${crop_name} moisture profile saved.`);
  } catch (error) { showToast(error.message, true); }
});
$("#sensorTestButton").addEventListener("click", async () => {
  if (!cachedState) return;
  const disconnected = cachedState.zones.find(zone => !zone.sensor_connected);
  const zone = disconnected || cachedState.zones[0];
  try {
    await postControl({zone_id: zone.id, sensor_connected: Boolean(disconnected)});
    showToast(disconnected ? `${zone.name} sensor restored.` : `${zone.name} sensor fault simulated.`);
  } catch (error) { showToast(error.message, true); }
});
$("#abnormalTestButton").addEventListener("click", async () => {
  if (!cachedState) return;
  const abnormal = cachedState.zones.find(zone => zone.sensor_abnormal);
  const zone = abnormal || cachedState.zones.find(item => item.sensor_connected);
  if (!zone) { showToast("Reconnect a sensor before testing its reading.", true); return; }
  try {
    await postControl({zone_id: zone.id, sensor_abnormal: !abnormal});
    showToast(abnormal ? `${zone.name} normal reading restored.` : `${zone.name} abnormal reading simulated.`);
  } catch (error) { showToast(error.message, true); }
});
$("#leakTestButton").addEventListener("click", async () => {
  if (!cachedState) return;
  if (!cachedState.pump_on) {
    showToast("Switch to manual mode and turn on the pump to test flow alerts.", true);
    return;
  }
  try {
    await postControl({leak_simulated: !cachedState.leak_simulated});
    showToast(cachedState.leak_simulated ? "Simulated flow anomaly stopped." : "Flow anomaly simulated; check Recent alerts.");
  } catch (error) { showToast(error.message, true); }
});
$("#menuToggle").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
document.querySelectorAll(".nav-link").forEach(link => link.addEventListener("click", () => $("#sidebar").classList.remove("open")));
$("#dismissNote").addEventListener("click", () => $(".simulation-note").remove());
$(".more").addEventListener("click", () => showToast("Signed in as Ravi Kumar · Farm administrator."));

const now = new Date();
$("#todayDate").textContent = now.toLocaleDateString("en-US", {weekday: "long", day: "numeric", month: "long"}).toUpperCase();
refreshDashboard();
setInterval(refreshDashboard, 12000);

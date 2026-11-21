"use strict";
const $ = selector => document.querySelector(selector);
const dialog = $("#login-dialog"), volume = $("#volume"), match = $("#match-level");
const quantization = location.pathname.replace(/\/$/, "") === "/quantisierung";
const catalogueEndpoint = quantization ? "/api/qwen-quantization" : "/api/voice-comparison";
if (quantization) {
  document.title = "EVA · Qwen-Quantisierung testen";
  document.body.classList.add("quantization-page");
  $("#comparison-eyebrow").textContent = "QWEN 1.7B · KLANG UND TEMPO";
  $("#comparison-heading").replaceChildren(document.createTextNode("Ohne Quantisierung."), document.createElement("br"));
  const accent = document.createElement("span"); accent.textContent = "Mit Quantisierung."; $("#comparison-heading").append(accent);
  $("#comparison-lead").textContent = "Deine bisherige Qwen-Stimme (FP16) und Qwen mit Q8-Quantisierung. Vergleiche eine kurze und eine lange Antwort: gleicher Text, beide Stimmen und die gemessene Erzeugungszeit.";
  document.querySelectorAll(".comparison-nav a").forEach(link => {
    link.removeAttribute("aria-current"); if (link.getAttribute("href") === "/quantisierung") link.setAttribute("aria-current", "page");
  });
}
let token = localStorage.getItem("evaWebToken") || "";
let catalogue = null, cards = [], urls = [], loadController = null, generation = 0, catalogueRequest = 0;
let playbackRun = 0, sequenceActive = false, sequenceCurrent = null, finishSequenceItem = null;
const shortSampleId = "02-fehleranalyse", longSampleId = "06-durchgehend";
let selectedSampleId = new URLSearchParams(location.search).get("text") === "lang" ? longSampleId : shortSampleId;

function visibleModels() {
  if (!quantization || $("#advanced-quantization").checked) return catalogue.models;
  return catalogue.models.filter(model => ["original", "q8"].includes(model.id)).map(model => ({
    ...model,
    name: model.id === "original" ? "Ohne Quantisierung" : "Mit Quantisierung · Q8",
    description: model.id === "original" ? "Deine bisherige Qwen-Stimme · FP16" : "Qwen 1.7B · Q8-Quantisierung",
  }));
}
function visibleSamples() {
  if (!quantization || $("#advanced-quantization").checked) return catalogue.samples;
  return catalogue.samples.filter(sample => [shortSampleId, longSampleId].includes(sample.id)).map(sample => ({
    ...sample, label: sample.id === shortSampleId ? "Kurze Antwort" : "Lange Antwort",
  }));
}
function formatTime(seconds) { return `${seconds.toFixed(2).replace(".", ",")} s`; }
function renderSummary() {
  if (!quantization) return;
  $("#quantization-summary").hidden = false; $("#advanced-quantization-label").hidden = false;
  $("#generation-summary").replaceChildren();
  for (const [id, label] of [[shortSampleId, "Kurze Antwort"], [longSampleId, "Lange Antwort"]]) {
    const sample = catalogue.samples.find(item => item.id === id);
    if (!sample) continue;
    const row = document.createElement("tr"), title = document.createElement("th"); title.scope = "row";
    const button = document.createElement("button"); button.className = "summary-sample"; button.textContent = label;
    button.addEventListener("click", () => { $("#advanced-quantization").checked = false; renderOptions(id); });
    title.append(button); row.append(title);
    for (const model of ["original", "q8"]) {
      const cell = document.createElement("td"), seconds = sample.variants[model]?.generation_seconds;
      cell.textContent = Number.isFinite(seconds) ? formatTime(seconds) : "Keine Messung"; row.append(cell);
    }
    $("#generation-summary").append(row);
  }
}
function renderOptions(preferredId = selectedSampleId) {
  const samples = visibleSamples();
  document.body.classList.toggle("advanced-quantization-view", quantization && $("#advanced-quantization").checked);
  $("#reference-note").textContent = quantization && !$("#advanced-quantization").checked
    ? "Beide Aufnahmen nutzen deine Smith-Referenz. Q8 verwendet eine andere Laufzeit und wurde ohne geladenes Textmodell gemessen; beim bisherigen Modell ist der lokale API-Transport enthalten. Die Zeiten vergleichen die gesamte Spracherzeugung beider Ausführungen."
    : catalogue.reference_note;
  $("#sample-options").replaceChildren();
  for (const sample of samples) {
    const button = document.createElement("button"); button.textContent = sample.label; button.dataset.id = sample.id;
    button.setAttribute("aria-pressed", "false"); button.addEventListener("click", () => selectSample(sample));
    $("#sample-options").append(button);
  }
  return selectSample(samples.find(sample => sample.id === preferredId) || samples[0]);
}

function notice(text = "") { $("#notice").textContent = text; $("#notice").hidden = !text; }
function status(text) { $("#playback-status").textContent = text; }
function showLogin() { $("#logout").hidden = !token; if (!dialog.open) dialog.showModal(); }
function updateControls() {
  $("#play-all").disabled = !cards.length || cards.some(card => !card.ready) || sequenceActive;
  $("#stop").disabled = !sequenceActive && !cards.some(card => !card.audio.paused);
}
function invalidateSequence() {
  playbackRun++; sequenceActive = false; sequenceCurrent = null;
  if (finishSequenceItem) { const finish = finishSequenceItem; finishSequenceItem = null; finish(); }
}
function stopAll(announce = true) {
  invalidateSequence();
  for (const card of cards) {
    card.audio.pause(); card.audio.currentTime = 0;
    card.element.classList.remove("is-playing"); card.playing.hidden = true;
  }
  if (announce) status("Wiedergabe beendet.");
  updateControls();
}
function clearAudio() {
  stopAll(false); generation++;
  if (loadController) loadController.abort();
  for (const card of cards) { card.audio.removeAttribute("src"); card.audio.load(); }
  cards = []; urls.splice(0).forEach(url => URL.revokeObjectURL(url));
  $("#model-cards").replaceChildren(); updateControls();
}
function applyVolume() {
  $("#volume-value").textContent = `${volume.value} %`;
  for (const card of cards) {
    const gain = Number(match.checked ? card.info.gain_matched : card.info.gain_original);
    card.audio.volume = Math.min(1, Math.max(0, Number(volume.value) / 100 * (Number.isFinite(gain) ? gain : 1)));
  }
}
async function api(path, options = {}) {
  const requestToken = token;
  const response = await fetch(path, { ...options, headers: { Authorization: `Bearer ${requestToken}` } });
  if (response.status === 401) {
    if (token === requestToken) {
      token = ""; catalogueRequest++; localStorage.removeItem("evaWebToken"); clearAudio();
      $("#comparison").hidden = true; $("#loading").hidden = true;
      $("#connection").textContent = "Verbinden"; showLogin();
    }
    throw new Error("Zugangscode nicht akzeptiert.");
  }
  if (!response.ok) {
    let text = "Die Hörprobe konnte nicht geladen werden.";
    try { text = (await response.json()).error || text; } catch (_) {}
    throw new Error(text);
  }
  return response;
}

async function playOne(card) {
  stopAll(false); notice();
  try { await card.audio.play(); }
  catch (error) { if (error.name !== "AbortError") notice("Drücke im Audioplayer auf Play, um die Wiedergabe freizugeben."); }
}
function makeCard(model, info) {
  const element = document.createElement("article"); element.className = "model-card"; element.dataset.model = model.id;
  const heading = document.createElement("div"); heading.className = "model-heading";
  const title = document.createElement("h2"); title.textContent = model.name;
  const playing = document.createElement("span"); playing.className = "playing-label"; playing.textContent = "Spielt"; playing.hidden = true;
  heading.append(title, playing);
  const description = document.createElement("p"); description.className = "model-description"; description.textContent = model.description;
  const button = document.createElement("button"); button.className = "secondary listen"; button.textContent = "Wird geladen …"; button.disabled = true;
  button.setAttribute("aria-label", model.name + " anhören");
  const audio = document.createElement("audio"); audio.controls = true; audio.preload = "metadata";
  audio.setAttribute("aria-label", model.name + " Audioplayer");
  const footer = document.createElement("div"); footer.className = "model-footer";
  const duration = document.createElement("span"); duration.textContent = `${Number(info.duration).toFixed(1).replace(".", ",")} s`;
  if (quantization) duration.textContent = `Audio: ${Number(info.duration).toFixed(1).replace(".", ",")} s`;
  const download = document.createElement("a"); download.textContent = "WAV speichern"; download.hidden = true;
  footer.append(duration, download);
  const error = document.createElement("p"); error.className = "model-error"; error.hidden = true;
  element.append(heading, description);
  if (quantization && Number.isFinite(info.generation_seconds)) {
    const timing = document.createElement("div"); timing.className = "generation-metric";
    const label = document.createElement("span"); label.textContent = "Erzeugungszeit";
    const value = document.createElement("strong"); value.textContent = formatTime(info.generation_seconds); timing.append(label, value);
    element.append(timing);
  }
  element.append(button, audio, footer, error);
  const card = { model, info, element, playing, button, audio, download, error, ready: false };
  button.addEventListener("click", () => {
    if (card.ready) playOne(card);
    else loadCard(card, generation, loadController.signal).then(updateControls);
  });
  audio.addEventListener("play", () => {
    if (sequenceActive && sequenceCurrent !== card) invalidateSequence();
    for (const other of cards) if (other !== card) { other.audio.pause(); other.audio.currentTime = 0; }
    element.classList.add("is-playing"); playing.hidden = false;
    notice(); status(model.name + " wird abgespielt."); updateControls();
  });
  const paused = () => {
    element.classList.remove("is-playing"); playing.hidden = true; updateControls();
    if (!sequenceActive && cards.every(item => item.audio.paused)) status("Bereit zum Vergleichen.");
  };
  audio.addEventListener("pause", paused);
  audio.addEventListener("ended", () => {
    paused();
    if (sequenceCurrent === card && finishSequenceItem) {
      const finish = finishSequenceItem; finishSequenceItem = null; finish();
    }
  });
  audio.addEventListener("error", () => {
    if (!card.ready || !audio.getAttribute("src")) return;
    stopAll(); notice(model.name + ": Die Audiodatei konnte nicht abgespielt werden.");
  });
  return card;
}
async function loadCard(card, version, signal) {
  card.button.disabled = true; card.button.textContent = "Wird geladen …"; card.error.hidden = true;
  try {
    const response = await api(card.info.url, { signal });
    const blob = await response.blob();
    if (version !== generation || signal.aborted) return;
    const url = URL.createObjectURL(blob); urls.push(url);
    card.audio.src = url; card.download.href = url; card.download.hidden = false;
    card.download.download = `${card.model.id}-${card.sampleId}.wav`;
    card.ready = true; card.button.textContent = "Anhören"; card.button.disabled = false;
    applyVolume();
  } catch (error) {
    if (version !== generation || error.name === "AbortError") return;
    card.error.textContent = error.message; card.error.hidden = false;
    card.button.textContent = "Erneut laden"; card.button.disabled = false;
  }
  updateControls();
}
async function selectSample(sample) {
  clearAudio(); notice(); loadController = new AbortController();
  selectedSampleId = sample.id;
  const version = generation, signal = loadController.signal;
  for (const button of $("#sample-options").children) button.setAttribute("aria-pressed", String(button.dataset.id === sample.id));
  $("#sample-text").textContent = sample.text;
  status("Die Aufnahmen werden geladen …");
  cards = visibleModels().map(model => {
    const card = makeCard(model, sample.variants[model.id]); card.sampleId = sample.id; return card;
  });
  $("#model-cards").append(...cards.map(card => card.element));
  await Promise.all(cards.map(card => loadCard(card, version, signal)));
  if (version !== generation) return;
  status(cards.every(card => card.ready) ? "Bereit. Wähle eine Stimme oder höre alle nacheinander." : "Einzelne Aufnahmen fehlen. Du kannst das Laden erneut versuchen.");
}
async function loadCatalogue() {
  if (!token) { $("#loading").hidden = true; showLogin(); return false; }
  const request = ++catalogueRequest;
  clearAudio(); notice(); $("#loading").hidden = false; $("#retry").hidden = true; $("#comparison").hidden = true;
  try {
    const data = await (await api(catalogueEndpoint)).json();
    if (request !== catalogueRequest || !token) return false;
    if (!data.models?.length || !data.samples?.length) throw new Error("Es sind noch keine Vergleichsproben vorhanden.");
    catalogue = data; renderSummary();
    $("#reference-note").textContent = data.reference_note;
    $("#connection").textContent = "Verbunden"; $("#comparison").hidden = false;
    await renderOptions(quantization ? selectedSampleId : data.samples[0].id); return request === catalogueRequest && Boolean(token);
  } catch (error) {
    if (request === catalogueRequest) { notice(error.message); $("#retry").hidden = !token; }
    return false;
  } finally { if (request === catalogueRequest) $("#loading").hidden = true; }
}

$("#play-all").addEventListener("click", async () => {
  stopAll(false); notice();
  const run = playbackRun; sequenceActive = true; updateControls();
  for (const card of cards) {
    if (run !== playbackRun) return;
    sequenceCurrent = card; card.audio.currentTime = 0;
    const ended = new Promise(resolve => { finishSequenceItem = resolve; });
    try { await card.audio.play(); }
    catch (error) {
      if (run === playbackRun && error.name !== "AbortError") {
        stopAll(); notice("Der Browser blockiert die automatische Folge. Spiele die Stimmen einzeln ab.");
      }
      return;
    }
    await ended;
    if (run !== playbackRun) return;
    await new Promise(resolve => window.setTimeout(resolve, 300));
  }
  if (run === playbackRun) { sequenceActive = false; sequenceCurrent = null; status(cards.length === 2 ? "Beide Varianten wurden abgespielt." : cards.length === 3 ? "Alle drei Stimmen wurden abgespielt." : "Alle Varianten wurden abgespielt."); updateControls(); }
});
$("#stop").addEventListener("click", () => stopAll());
volume.addEventListener("input", applyVolume); match.addEventListener("change", applyVolume);
$("#advanced-quantization").addEventListener("change", () => { if (catalogue) renderOptions(); });
$("#retry").addEventListener("click", loadCatalogue);
$("#connection").addEventListener("click", showLogin);
$("#close-login").addEventListener("click", () => dialog.close());
$("#login-form").addEventListener("submit", async event => {
  event.preventDefault(); $("#login-error").hidden = true; $("#login-submit").disabled = true;
  token = $("#token-input").value.trim();
  try {
    if (!await loadCatalogue()) { $("#login-error").textContent = "Verbindung fehlgeschlagen. Prüfe Zugangscode und Server."; $("#login-error").hidden = false; return; }
    localStorage.setItem("evaWebToken", token); $("#token-input").value = ""; dialog.close();
  } finally { $("#login-submit").disabled = false; }
});
$("#logout").addEventListener("click", () => {
  token = ""; catalogueRequest++; localStorage.removeItem("evaWebToken"); clearAudio(); catalogue = null;
  $("#comparison").hidden = true; $("#retry").hidden = true; $("#logout").hidden = true;
  $("#connection").textContent = "Verbinden"; showLogin();
});
window.addEventListener("pagehide", () => { catalogueRequest++; clearAudio(); });
window.addEventListener("pageshow", event => { if (event.persisted) loadCatalogue(); });
applyVolume(); loadCatalogue();

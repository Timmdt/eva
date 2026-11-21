"use strict";
const $ = selector => document.querySelector(selector);
const input = $("#message"), form = $("#composer"), send = $("#send"), stop = $("#stop");
const dialog = $("#login-dialog"), login = $("#login-form"), tokenInput = $("#token-input");
const volume = $("#volume"), list = $("#recordings-list");
const emptyRecordings = $("#empty-recordings");
const samples = {
  greeting: "Da bist du ja. Was nehmen wir uns heute vor?",
  task: "Ich habe den Fehler gefunden. Die Verbindung bricht beim Laden der Konfiguration ab.",
  humor: "Das könnte funktionieren. Ein kleines Detail sollten wir vorher allerdings noch klären."
};
let token = localStorage.getItem("evaWebToken") || "";
let audioMode = "complete";
let responseBuffering = true;
let mode = "tts", ready = false, busy = false, remoteBusy = false;
let controller = null, player = null, sequence = 0;
let history = [], recordings = [];
let lastAbortAt = -Infinity;
let comparisonLoaded = false;
const comparisonUrls = [];

function notice(message = "") { $("#notice").textContent = message; $("#notice").hidden = !message; }
function status(text, kind = "ready") { $("#status-text").textContent = text; $("#status-dot").className = kind; }
function anyAudio() { return [...document.querySelectorAll("audio")].some(audio => !audio.paused); }
function updateButtons() {
  send.disabled = busy || !ready || remoteBusy || !input.value.trim();
  input.disabled = busy;
  document.querySelectorAll(".mode, [data-sample]").forEach(button => { button.disabled = busy; });
  stop.disabled = !busy && !(player && player.sources.size) && !anyAudio();
  $("#clear").disabled = busy || !recordings.length;
  $("#char-count").textContent = `${input.value.length} / 4000`;
}
function idle() {
  if (busy || (player && player.sources.size) || anyAudio()) return;
  document.body.classList.remove("playing");
  status(ready ? (remoteBusy ? "EVA antwortet gerade …" : "Bereit zum Vorlesen") : "Nicht verbunden", ready ? "ready" : "error");
  updateButtons();
}
function pauseOtherAudio(except = null) {
  document.querySelectorAll("audio").forEach(audio => { if (audio !== except) audio.pause(); });
}
function stopPlayback() {
  const previous = player; player = null;
  if (previous) previous.stop();
  pauseOtherAudio();
  document.body.classList.remove("playing");
}
function stopAll() {
  abortRequest();
  stopPlayback();
  $("#timing").textContent = "Wiedergabe beendet";
  idle();
}
function abortRequest() {
  if (controller && !controller.signal.aborted) {
    lastAbortAt = performance.now(); controller.abort();
    for (const delay of [500, 1500, 3000]) window.setTimeout(refreshStatus, delay);
  }
}
function showLogin() {
  $("#logout").hidden = !token;
  if (!dialog.open) dialog.showModal();
}
async function api(path, options = {}) {
  let response;
  const retryUntil = performance.now() + 3000;
  while (true) {
    if (options.signal?.aborted) throw new DOMException("Anfrage beendet.", "AbortError");
    response = await fetch(path, { ...options, headers: { ...options.headers, Authorization: `Bearer ${token}` } });
    // An aborted stream can take one final audio chunk to release the server's gate.
    if (response.status !== 409 || options.method !== "POST" || performance.now() - lastAbortAt > 5000 || performance.now() >= retryUntil) break;
    await response.text(); await new Promise(resolve => window.setTimeout(resolve, 150));
  }
  if (response.status === 401) {
    token = ""; ready = false; localStorage.removeItem("evaWebToken"); showLogin(); updateButtons();
    throw new Error("Zugangscode nicht akzeptiert.");
  }
  if (!response.ok) {
    let message = "Die Verbindung zu EVA ist unterbrochen.";
    try { message = (await response.json()).error || message; } catch (_) {}
    throw new Error(message);
  }
  return response;
}
async function refreshStatus() {
  if (!token) { ready = false; status("Bitte mit EVA verbinden", "error"); updateButtons(); showLogin(); return false; }
  try {
    const response = await api("/api/status");
    const data = await response.json();
    ready = Boolean(data.ready); remoteBusy = Boolean(data.busy && !busy);
    audioMode = data.audio_mode || "complete";
    responseBuffering = data.response_buffering !== false;
    updateModeHint();
    $("#voice-model-label").textContent = data.voice_model_label || "Qwen · Smith-Stimme";
    if (!comparisonLoaded && $("#voice-comparison").dataset.enabled === "true") refreshComparison().catch(() => {});
    $("#connection").textContent = "Verbunden";
    if (!busy && !(player && player.sources.size) && !anyAudio()) {
      status(ready ? (remoteBusy ? "EVA antwortet gerade …" : "Stimme bereit") : "Stimme wird geladen …", ready && !remoteBusy ? "ready" : "busy");
    }
    updateButtons(); return true;
  } catch (error) {
    ready = false;
    if (!busy) status("EVA nicht erreichbar", "error");
    updateButtons(); return false;
  }
}

async function refreshComparison() {
  const section = $("#voice-comparison");
  const data = await (await api(section.dataset.endpoint)).json();
  if (!data.samples?.length || comparisonLoaded) return;
  comparisonLoaded = true; section.hidden = false;
  for (const sample of data.samples) {
    const card = document.createElement("article"); card.className = "recording";
    const title = document.createElement("strong"); title.textContent = sample.label;
    const text = document.createElement("p"); text.textContent = sample.text;
    const button = document.createElement("button"); button.className = "secondary"; button.textContent = "Hörprobe laden";
    card.append(title, text, button); $("#comparison-samples").append(card);
    button.addEventListener("click", async () => {
      stopAll(); notice(); button.disabled = true; button.textContent = "Wird geladen …";
      try {
        const response = await api(section.dataset.endpoint + "/" + encodeURIComponent(sample.id));
        const url = URL.createObjectURL(await response.blob()); comparisonUrls.push(url);
        const audio = document.createElement("audio"); audio.controls = true; audio.src = url;
        audio.dataset.level = "1"; audio.volume = Number(volume.value) / 100;
        audio.addEventListener("play", () => {
          notice();
          abortRequest(); const previous = player; player = null; if (previous) previous.stop();
          pauseOtherAudio(audio); status(section.dataset.name + "-Hörprobe wird abgespielt", "busy"); updateButtons();
        });
        audio.addEventListener("ended", idle); audio.addEventListener("pause", idle);
        const download = document.createElement("a"); download.href = url; download.download = `${section.dataset.prefix}-${sample.id}.wav`;
        download.className = "download"; download.textContent = "WAV speichern ↗";
        const controls = document.createElement("div"); controls.className = "recording-footer"; controls.append(audio, download);
        button.replaceWith(controls); audio.play().catch(error => {
          if (error.name !== "AbortError") notice("Drücke bei der Hörprobe auf Play.");
        });
      } catch (error) { notice(error.message); button.disabled = false; button.textContent = "Erneut laden"; }
    });
  }
}

function clearComparison() {
  $("#comparison-samples").replaceChildren(); $("#voice-comparison").hidden = true;
  comparisonUrls.splice(0).forEach(url => URL.revokeObjectURL(url)); comparisonLoaded = false;
}

class PcmPlayer {
  static sharedContext = null;
  static closeContext() {
    const context = PcmPlayer.sharedContext; PcmPlayer.sharedContext = null;
    if (context && context.state !== "closed") context.close().catch(() => {});
  }
  constructor() {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!PcmPlayer.sharedContext || PcmPlayer.sharedContext.state === "closed") {
      PcmPlayer.sharedContext = new Context({ latencyHint: "playback" });
    }
    this.context = PcmPlayer.sharedContext; this.nextTime = 0; this.sources = new Set(); this.finished = false;
    this.stopped = false; this.hasAudio = false; this.primer = null;
    this.gain = this.context.createGain(); this.gain.connect(this.context.destination);
    this.setVolume();
  }
  setVolume() { this.gain.gain.value = Number(volume.value) / 100; }
  async resume() {
    await this.context.resume();
    if (this.stopped) return;
    if (this.context.state !== "running") throw new Error("Audio ist noch gesperrt.");
    // An active silent source opens the output while TTS is generating. A running
    // but empty context alone need not wake a sleeping Bluetooth audio route.
    if (!this.primer) {
      this.primer = this.context.createBufferSource();
      this.primer.buffer = this.context.createBuffer(1, 128, this.context.sampleRate);
      this.primer.loop = true; this.primer.connect(this.gain); this.primer.start();
    }
  }
  push(bytes, rate, level) {
    if (this.stopped || !bytes.length) return;
    // One startup guard per response, before any speech. Preserve every PCM sample
    // and keep subsequent segments contiguous; downloads retain the original WAV.
    const padding = this.hasAudio ? 0 : Math.round(rate * 0.5);
    const buffer = this.context.createBuffer(1, bytes.length / 2 + padding, rate);
    const channel = buffer.getChannelData(0), view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for (let i = 0; i < bytes.length / 2; i++) channel[padding + i] = view.getInt16(i * 2, true) / 32768 * level;
    const source = this.context.createBufferSource(); source.buffer = buffer; source.connect(this.gain);
    this.sources.add(source);
    source.onended = () => {
      this.sources.delete(source); source.disconnect();
      if (this.finished) { if (!this.sources.size) this.releaseOutput(); idle(); }
    };
    this.nextTime = Math.max(this.nextTime, this.context.currentTime + 0.08);
    source.start(this.nextTime); this.nextTime += buffer.duration;
    this.hasAudio = true;
    document.body.classList.add("playing");
  }
  releaseOutput() {
    if (this.primer) {
      try { this.primer.stop(); } catch (_) {}
      this.primer.disconnect(); this.primer = null;
    }
    this.gain.disconnect();
  }
  finish() { this.finished = true; if (!this.sources.size) this.releaseOutput(); idle(); }
  stop() {
    this.stopped = true; this.finished = true;
    for (const source of this.sources) { try { source.stop(); } catch (_) {} }
    this.sources.clear(); this.releaseOutput();
  }
}

function wavBlob(frames, rate) {
  const size = frames.reduce((total, frame) => total + frame.length, 0);
  const header = new ArrayBuffer(44), view = new DataView(header);
  const text = (offset, value) => [...value].forEach((char, i) => view.setUint8(offset + i, char.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, size + 36, true); text(8, "WAVE"); text(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true);
  view.setUint16(34, 16, true); text(36, "data"); view.setUint32(40, size, true);
  return new Blob([header, ...frames], { type: "audio/wav" });
}
function newRecording(text, selectedMode) {
  $("#empty-recordings")?.remove();
  const item = document.createElement("article"); item.className = "recording";
  const header = document.createElement("div"); header.className = "recording-header";
  const title = document.createElement("strong"), meta = document.createElement("span");
  title.textContent = `${selectedMode === "tts" ? "Hörprobe" : "Gespräch"} ${++sequence} · Smith`;
  meta.textContent = new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  header.append(title, meta); item.append(header);
  if (selectedMode === "chat") {
    const user = document.createElement("p"); user.className = "user-text"; user.textContent = text; item.append(user);
  }
  const content = document.createElement("p"); content.textContent = selectedMode === "tts" ? text : "EVA denkt nach …";
  item.append(content); list.prepend(item);
  const record = { item, content, meta, url: null };
  recordings.unshift(record);
  while (recordings.length > 6) { const old = recordings.pop(); old.item.remove(); if (old.url) URL.revokeObjectURL(old.url); }
  updateButtons(); return record;
}
function attachAudio(record, frames, rate, level, firstMs, synthesisMs = null) {
  const size = frames.reduce((total, frame) => total + frame.length, 0);
  record.url = URL.createObjectURL(wavBlob(frames, rate));
  const audio = document.createElement("audio"); audio.controls = true; audio.preload = "metadata"; audio.src = record.url;
  audio.dataset.level = String(level); audio.volume = Number(volume.value) / 100 * level;
  audio.addEventListener("play", () => {
    abortRequest();
    const previous = player; player = null; if (previous) previous.stop();
    pauseOtherAudio(audio); status("Hörprobe wird abgespielt", "busy"); document.body.classList.add("playing"); updateButtons();
  });
  audio.addEventListener("ended", idle); audio.addEventListener("pause", idle);
  const link = document.createElement("a"); link.href = record.url; link.download = `eva-smith-${Date.now()}.wav`; link.className = "download"; link.textContent = "WAV speichern ↗";
  const controls = document.createElement("div"); controls.className = "recording-footer"; controls.append(audio, link); record.item.append(controls);
  const generation = Number.isFinite(synthesisMs) ? ` · Erzeugung ${(synthesisMs / 1000).toFixed(2).replace(".", ",")} s` : "";
  record.meta.textContent = `Audio ${(size / (rate * 2)).toFixed(1).replace(".", ",")} s${generation} · Bis zum ersten Audio ${(firstMs / 1000).toFixed(2).replace(".", ",")} s`;
  return audio;
}

async function run(text) {
  if (busy || !ready) return;
  busy = true; remoteBusy = false; stopPlayback(); notice(); updateButtons();
  const selectedMode = mode, record = newRecording(text, mode), started = performance.now();
  const frames = []; let rate = null, level = 1, firstMs = null, synthesisMs = null, totalBytes = 0, answer = "", completed = false, audioFailed = false;
  let liveFrames = [];
  const playSegment = () => {
    if (!liveFrames.length) return;
    const joined = new Uint8Array(liveFrames.reduce((n, frame) => n + frame.length, 0));
    let offset = 0;
    for (const frame of liveFrames) { joined.set(frame, offset); offset += frame.length; }
    liveFrames = [];
    if (player) { player.push(joined, rate, level); status("EVA spricht …", "busy"); updateButtons(); }
  };
  const requestController = new AbortController(); controller = requestController;
  status(selectedMode === "tts" ? "Stimme wird vorbereitet …" : "EVA denkt nach …", "busy");
  $("#timing").textContent = "Warte auf das erste Audiostück …";
  try {
    try { player = new PcmPlayer(); await player.resume(); }
    catch (_) { if (player) player.stop(); player = null; notice("Live-Audio ist im Browser gesperrt. Die fertige Hörprobe lässt sich unten abspielen."); }
    const response = await api(selectedMode === "tts" ? "/api/tts" : "/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: requestController.signal,
      body: JSON.stringify({ message: text, history: selectedMode === "chat" ? history.slice(-8) : [] })
    });
    if (!response.body) throw new Error("Dieser Browser unterstützt die laufende Ausgabe nicht.");
    const reader = response.body.getReader(), decoder = new TextDecoder(); let pending = "";
    const accept = event => {
      if (event.type === "delta") { answer += event.text || ""; if (selectedMode === "chat") record.content.textContent = answer; }
      if (event.type === "audio") {
        const bytes = Uint8Array.from(atob(event.pcm), char => char.charCodeAt(0));
        if (bytes.length % 2 || !Number.isInteger(event.sample_rate) || event.sample_rate < 8000 || event.sample_rate > 48000) throw new Error("Ungültige Audiodaten erhalten.");
        if (rate !== null && rate !== event.sample_rate) throw new Error("Das Audioformat hat sich geändert.");
        rate = event.sample_rate; level = Number(event.volume ?? 1);
        if (!Number.isFinite(level) || level < 0 || level > 1) throw new Error("Ungültiger Audiopegel.");
        totalBytes += bytes.length; if (totalBytes > 24000000) throw new Error("Diese Hörprobe ist zu lang. Bitte einen kürzeren Text testen.");
        frames.push(bytes);
        if (firstMs === null) { firstMs = performance.now() - started; $("#timing").textContent = `Erstes Audiostück nach ${(firstMs / 1000).toFixed(2).replace(".", ",")} s`; }
        if (audioMode === "complete") liveFrames.push(bytes);
        else if (player) player.push(bytes, rate, level);
        status(audioMode === "complete" ? "Hörprobe wird vorbereitet …" : (player ? "EVA spricht …" : "Hörprobe wird erzeugt …"), "busy"); updateButtons();
      }
      if (event.type === "audio_segment_end") playSegment();
      if (event.type === "audio_end" && Number.isFinite(event.metrics?.tts_synthesis_ms)) synthesisMs = event.metrics.tts_synthesis_ms;
      if (event.type === "audio_error") { audioFailed = true; notice(event.error || "Die Sprachausgabe wurde unterbrochen."); }
      if (event.type === "error") throw new Error(event.error || "Die Ausgabe wurde unterbrochen.");
      if (event.type === "done") completed = true;
    };
    try {
      while (true) {
        const part = await reader.read(); pending += decoder.decode(part.value || new Uint8Array(), { stream: !part.done });
        const lines = pending.split("\n"); pending = lines.pop();
        for (const line of lines) if (line.trim()) accept(JSON.parse(line));
        if (pending.length > 1000000) throw new Error("Die Antwort ist ungültig.");
        if (part.done) { if (pending.trim()) accept(JSON.parse(pending)); break; }
      }
    } finally { reader.releaseLock(); }
    if (!completed) throw new Error("Die Verbindung wurde vor Abschluss getrennt.");
    playSegment();
    if (selectedMode === "chat" && answer.trim()) history = [...history, { role: "user", content: text }, { role: "assistant", content: answer }].slice(-8);
    if (player) player.finish();
    if (frames.length) {
      const audio = attachAudio(record, frames, rate, level, firstMs, synthesisMs);
      if (audioFailed) record.meta.textContent += " · unvollständig";
      if (!player) audio.play().catch(() => notice("Die Hörprobe ist fertig. Drücke unten auf Play."));
    } else if (!audioFailed) throw new Error("Es wurde kein Audio erzeugt. Bitte einen anderen Text testen.");
  } catch (error) {
    if (error.name === "AbortError") { record.meta.textContent = "Abgebrochen"; if (selectedMode === "chat" && !answer) record.content.textContent = "Anfrage beendet."; }
    else { record.meta.textContent = "Ausgabe unterbrochen"; notice(error.message || "Die Verbindung zu EVA ist unterbrochen."); stopPlayback(); }
  } finally {
    if (controller === requestController) controller = null;
    busy = false; updateButtons(); idle(); input.focus();
    if (player && player.sources.size) status("Hörprobe wird abgespielt", "busy");
  }
}

form.addEventListener("submit", event => { event.preventDefault(); const text = input.value.trim(); if (text && !busy) run(text); });
input.addEventListener("input", updateButtons);
input.addEventListener("keydown", event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); form.requestSubmit(); } });
stop.addEventListener("click", stopAll);
$("#connection").addEventListener("click", showLogin);
document.querySelectorAll("[data-sample]").forEach(button => button.addEventListener("click", () => { input.value = samples[button.dataset.sample]; updateButtons(); input.focus(); }));
function selectMode(value) {
  mode = value;
  for (const selected of ["tts", "chat"]) { const active = selected === mode; $(`#mode-${selected}`).classList.toggle("active", active); $(`#mode-${selected}`).setAttribute("aria-pressed", String(active)); }
  $("#send-label").textContent = mode === "tts" ? "Vorlesen" : "Senden & anhören";
  updateModeHint();
  $("#input-label").textContent = mode === "tts" ? "Was möchtest du hören?" : "Was möchtest du EVA sagen?";
}
function updateModeHint() {
  $("#mode-hint").textContent = mode === "tts"
    ? "EVA liest deinen Text vor. Ideal, um Klang und Aussprache zu testen."
    : responseBuffering
      ? "Schreib EVA eine Nachricht. Ihre Antwort erscheint als Text und wird vorgelesen."
      : "EVA spricht in zusammenhängenden Satzgruppen, während die restliche Antwort entsteht.";
}
$("#mode-tts").addEventListener("click", () => selectMode("tts"));
$("#mode-chat").addEventListener("click", () => selectMode("chat"));
volume.addEventListener("input", () => {
  $("#volume-value").textContent = `${volume.value} %`;
  if (player) player.setVolume();
  document.querySelectorAll("audio").forEach(audio => { audio.volume = Number(volume.value) / 100 * Number(audio.dataset.level || 1); });
});
function clearRecordings() {
  stopAll(); for (const record of recordings) { record.item.remove(); if (record.url) URL.revokeObjectURL(record.url); }
  recordings = []; history = []; list.replaceChildren(emptyRecordings); updateButtons();
}
$("#clear").addEventListener("click", clearRecordings);
login.addEventListener("submit", async event => {
  event.preventDefault(); token = tokenInput.value.trim(); $("#login-error").hidden = true; $("#login-submit").disabled = true;
  try {
    if (!await refreshStatus()) { $("#login-error").textContent = "Verbindung fehlgeschlagen. Bitte Zugangscode und Server prüfen."; $("#login-error").hidden = false; return; }
    localStorage.setItem("evaWebToken", token); tokenInput.value = ""; dialog.close(); notice(); input.focus();
  } finally { $("#login-submit").disabled = false; }
});
$("#logout").addEventListener("click", () => {
  clearRecordings(); clearComparison(); token = ""; ready = false; localStorage.removeItem("evaWebToken"); $("#connection").textContent = "Verbinden"; $("#logout").hidden = true; updateButtons(); status("Bitte mit EVA verbinden", "error");
});
window.addEventListener("pagehide", () => { stopAll(); PcmPlayer.closeContext(); recordings.forEach(record => { if (record.url) URL.revokeObjectURL(record.url); }); comparisonUrls.forEach(url => URL.revokeObjectURL(url)); });
updateButtons(); refreshStatus(); window.setInterval(refreshStatus, 10000);

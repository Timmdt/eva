"use strict";

(() => {
  const toggle = $("eva-voice");
  const volume = $("eva-volume");
  const voiceState = $("voice-state");
  const card = voiceState.closest(".eva-card");
  let context;
  let output;
  let primer;
  let nextTime = 0;
  let sources = new Set();
  let finished = false;
  let streamError = "";
  let status = null;
  let generation = 0;

  function gainValue() {
    if (output) output.gain.value = Number(volume.value) / 100;
  }

  function readyText() {
    if (!toggle.checked) return "Stumm";
    if (status === null) return "Stimme wird geprüft …";
    return status.available ? "Stimme bereit" : "Sprachdienst nicht bereit";
  }

  function release() {
    if (primer) {
      primer.stop();
      primer.disconnect();
      primer = null;
    }
    output?.disconnect();
    output = null;
    card.classList.remove("speaking");
  }

  function stop() {
    generation += 1;
    for (const source of sources) {
      source.onended = null;
      source.stop();
      source.disconnect();
    }
    sources.clear();
    release();
    nextTime = 0;
    finished = false;
    streamError = "";
  }

  function finish() {
    finished = true;
    if (!sources.size) {
      release();
      voiceState.textContent = streamError || readyText();
    }
  }

  function start() {
    stop();
    if (!toggle.checked) return;
    const id = generation;
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) throw new Error("Web Audio ist in diesem Browser nicht verfügbar.");
      context ??= new AudioContextClass({latencyHint: "playback"});
      output = context.createGain();
      output.connect(context.destination);
      gainValue();
      voiceState.textContent = "Warte auf EVAs Stimme …";
      context.resume().then(() => {
        if (id !== generation || !output || context.state !== "running") return;
        primer = context.createBufferSource();
        primer.buffer = context.createBuffer(1, 128, context.sampleRate);
        primer.loop = true;
        primer.connect(output);
        primer.start();
      }).catch(() => {
        if (id !== generation) return;
        stop();
        voiceState.textContent = "Der Browser hat den Ton gesperrt.";
      });
    } catch (error) {
      stop();
      voiceState.textContent = error.message;
    }
  }

  function play(event) {
    if (!output || !toggle.checked || !event.pcm) return;
    const rate = event.sample_rate;
    const binary = atob(event.pcm);
    if (!Number.isInteger(rate) || rate < 8000 || rate > 96000 || !binary.length || binary.length % 2) return;
    const frames = binary.length / 2;
    const delay = nextTime ? 0 : Math.round(rate * 0.5);
    const buffer = context.createBuffer(1, frames + delay, rate);
    const channel = buffer.getChannelData(0);
    const level = Number.isFinite(event.volume) ? Math.max(0, Math.min(1, event.volume)) : 1;
    for (let index = 0; index < frames; index += 1) {
      const low = binary.charCodeAt(index * 2);
      const high = binary.charCodeAt(index * 2 + 1);
      channel[index + delay] = ((high << 24 | low << 16) >> 16) / 32768 * level;
    }
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(output);
    sources.add(source);
    source.onended = () => {
      sources.delete(source);
      source.disconnect();
      if (finished) finish();
    };
    nextTime = Math.max(nextTime, context.currentTime + 0.08);
    source.start(nextTime);
    nextTime += buffer.duration;
    voiceState.textContent = "EVA spricht";
    card.classList.add("speaking");
  }

  document.addEventListener("eva-voice-start", start);
  document.addEventListener("eva-voice-done", finish);
  document.addEventListener("eva-audio", event => {
    try {
      if (event.detail.type === "audio") play(event.detail);
      if (event.detail.type === "audio_end") finish();
      if (event.detail.type === "audio_error") {
        if (toggle.checked) streamError = "Die Sprachausgabe wurde unterbrochen.";
        finish();
      }
    } catch {
      stop();
      streamError = "Die Audioausgabe konnte nicht abgespielt werden.";
      voiceState.textContent = streamError;
    }
  });
  document.addEventListener("eva-tab", async event => {
    if (event.detail !== "chat" || chatSending) return;
    voiceState.textContent = readyText();
    try {
      status = await api("/api/voice");
    } catch {
      status = {available: false};
    }
    if (!chatSending) voiceState.textContent = readyText();
  });
  document.addEventListener("eva-logout", () => {
    stop();
    status = null;
    if (context) context.close().catch(() => {});
    context = null;
  });
  toggle.addEventListener("change", () => {
    if (toggle.checked && chatSending) start();
    else {
      stop();
      voiceState.textContent = readyText();
    }
  });
  volume.addEventListener("input", gainValue);
})();

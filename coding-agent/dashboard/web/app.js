"use strict";

const $ = id => document.getElementById(id);
const states = {pending: "Wartet", running: "Läuft", ready: "Fertig", blocked: "Blockiert", cancelled: "Gestoppt"};
const fileNames = {"source.zip": "Quelltext als ZIP", "report.json": "Bericht", "changes.patch": "Patch", "pull-request.md": "PR-Entwurf", "agent.log": "Agentenlog"};
let state = null;
let currentTab = "work";
let taskMode = "text";
let selectedJob = null;
let parentJob = null;
let projectSignature = "";
let jobSignature = "";
let poll = null;
let refreshing = false;
let chatSending = false;
let restarting = false;

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function notice(message, error = false) {
  const bar = $("notice");
  bar.textContent = message;
  bar.classList.toggle("error", error);
  bar.hidden = !message;
}

async function api(path, data, login = false) {
  const request = data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
  };
  const response = await fetch(path, request);
  const payload = await response.json();
  if (response.status === 401 && !login) showLogin();
  if (!response.ok) throw new Error(payload.error || "Die Anfrage konnte nicht ausgeführt werden.");
  return payload;
}

function showLogin() {
  clearInterval(poll);
  poll = null;
  state = null;
  selectedJob = null;
  parentJob = null;
  jobSignature = "";
  projectSignature = "";
  document.dispatchEvent(new Event("eva-logout"));
  $("access-code").value = "";
  $("app-view").hidden = true;
  $("login-view").hidden = false;
}

async function showDashboard() {
  $("login-view").hidden = true;
  $("login-restart-status").hidden = true;
  $("app-view").hidden = false;
  $("access-code").value = "";
  switchTab(location.hash === "#ideen" ? "ideas" : "work");
  await refresh();
  clearInterval(poll);
  poll = setInterval(refresh, 4500);
}

function switchTab(tab) {
  currentTab = tab;
  if (tab === "ideas" && location.hash !== "#ideen") history.replaceState(null, "", "#ideen");
  if (tab !== "ideas" && location.hash === "#ideen") history.replaceState(null, "", location.pathname + location.search);
  for (const button of document.querySelectorAll("[data-tab]")) {
    const active = button.dataset.tab === tab;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
    $("tab-" + button.dataset.tab).hidden = !active;
  }
  if (tab === "chat" && !chatSending) refreshChat().catch(error => notice(error.message, true));
  document.dispatchEvent(new CustomEvent("eva-tab", {detail: tab}));
}

function badge(target, status, customText) {
  target.className = "badge " + status;
  target.textContent = customText || states[status] || status;
}

function button(text, action, options = {}) {
  const el = node("button", text, "button " + (options.className || "secondary"));
  el.type = "button";
  el.disabled = Boolean(options.disabled);
  el.addEventListener("click", async () => {
    el.disabled = true;
    try {
      await action();
    } catch (error) {
      notice(error.message, true);
    } finally {
      el.disabled = Boolean(options.disabled);
    }
  });
  return el;
}

function timeLabel(seconds) {
  if (seconds === undefined || seconds === null) return "";
  if (seconds < 60) return Math.round(seconds) + " Sek.";
  return Math.floor(seconds / 60) + " Min. " + (Math.round(seconds) % 60) + " Sek.";
}

function estimateLabel(estimate) {
  return estimate.minutes.join("–") + " Min.";
}

async function refreshEstimate() {
  const estimate = await api("/api/estimate?effort=" + encodeURIComponent($("effort-select").value));
  $("compose-estimate").textContent = estimateLabel(estimate);
  $("compose-estimate-note").textContent = estimate.basis;
}

function chooseMode(mode) {
  taskMode = mode;
  if (mode === "issue") clearParent();
  for (const option of document.querySelectorAll("[data-task-mode]")) {
    const active = option.dataset.taskMode === mode;
    option.classList.toggle("active", active);
    option.setAttribute("aria-pressed", String(active));
  }
  $("text-fields").hidden = mode !== "text";
  $("issue-fields").hidden = mode !== "issue";
  $("instructions").required = mode === "text";
  $("issue-number").required = mode === "issue";
  renderProjects();
}

function clearParent() {
  parentJob = null;
  $("follow-up").hidden = true;
  $("project-select").disabled = false;
  $("job-base-field").hidden = false;
}

function followUp(job) {
  chooseMode("text");
  parentJob = job;
  $("project-select").value = job.repo;
  $("project-select").disabled = true;
  $("job-base-field").hidden = true;
  $("follow-up-label").textContent = "Weiterarbeit an „" + job.title + "“";
  $("follow-up").hidden = false;
  $("job-title").value = "";
  $("instructions").value = "";
  $("instructions").focus();
  $("compose-title").scrollIntoView({block: "nearest"});
}

function renderProjects() {
  if (!state) return;
  const previous = $("project-select").value;
  const projects = state.projects.filter(p => taskMode !== "issue" || !p.id.startsWith("local/"));
  $("project-select").replaceChildren();
  for (const project of projects) {
    const option = node("option", project.label);
    option.value = project.id;
    $("project-select").append(option);
  }
  if (projects.some(item => item.id === previous)) $("project-select").value = previous;
  if (parentJob) $("project-select").value = parentJob.repo;
  if (previous && previous !== $("project-select").value) $("job-base").value = "";
  if (!projects.length) {
    const option = node("option", "Zuerst GitHub-Projekt in den Einstellungen hinzufügen");
    option.value = "";
    $("project-select").append(option);
  }
  $("create-job").disabled = projects.length === 0;
  setBasePlaceholder();
  const list = $("projects-list");
  list.replaceChildren();
  for (const project of state.projects) {
    const line = node("li");
    const title = node("strong", project.label);
    const description = project.id === "local/project"
      ? "Isolierter Git-Arbeitsbereich · Python-Syntaxprüfung"
      : "Basis " + project.base + " · " + project.checks.length + " Prüfungen";
    line.append(title, node("span", description));
    if (project.id !== "local/project") {
      line.append(button("Bearbeiten", () => {
        $("repository").value = project.id;
        $("branch").value = project.base;
        $("checks").value = JSON.stringify(project.checks, null, 2);
        $("branch").focus();
      }, {className: "quiet"}));
    }
    list.append(line);
  }
}

function setBasePlaceholder() {
  const project = state?.projects.find(item => item.id === $("project-select").value);
  $("job-base").placeholder = project?.base || "Standard des Projekts";
}

function openTaskDraft(project, base, idea = null) {
  if (idea && $("instructions").value.trim() &&
      !window.confirm("Den aktuellen Auftragsentwurf durch diese Idee ersetzen?")) return;
  clearParent();
  chooseMode("text");
  if (project) $("project-select").value = project.id;
  $("job-base").value = project ? base || "" : "";
  setBasePlaceholder();
  if (idea) {
    $("job-title").value = idea.title;
    $("instructions").value = idea.task;
    $("effort-select").value = idea.effort || "medium";
    refreshEstimate().catch(error => notice(error.message, true));
  }
  $("run-now").checked = false;
  switchTab("work");
  $("instructions").focus();
  $("compose-title").scrollIntoView({block: "nearest"});
}

function renderModels(models) {
  const list = $("model-list");
  list.replaceChildren();
  if (!models.length) {
    list.append(node("li", "Im Moment ist kein Modell geladen."));
    return;
  }
  for (const model of models) {
    const item = node("li");
    item.append(node("strong", model.name), node("span", model.owner + " · " + Math.round(model.vram / 1048576) + " MiB VRAM"));
    list.append(item);
  }
}

function renderQueue() {
  const pending = state.jobs.filter(job => job.state === "pending").length;
  const running = state.jobs.filter(job => job.state === "running").length;
  $("queue-count").textContent = pending + " wartend · " + running + " aktiv";
  $("start-queue").disabled = !pending || state.coding || state.eva_busy;
  const signature = JSON.stringify([state.jobs, selectedJob]);
  if (signature === jobSignature) return;
  jobSignature = signature;
  const list = $("queue-list");
  list.replaceChildren();
  const rows = [...state.jobs].reverse().sort((a, b) =>
    (a.state === "running" ? -2 : a.state === "pending" ? -1 : 0) -
    (b.state === "running" ? -2 : b.state === "pending" ? -1 : 0));
  if (!rows.length) list.append(node("p", "Deine freigegebenen Aufträge erscheinen hier.", "empty"));
  for (const job of rows) {
    const entry = node("button", undefined, "queue-item");
    entry.type = "button";
    entry.setAttribute("aria-pressed", String(job.id === selectedJob));
    const text = node("span");
    text.append(node("strong", job.title), node("small", job.repo === "local/project" ? "Lokales Projekt" : job.repo));
    const marker = node("span");
    badge(marker, job.state, job.cancel_requested ? "Wird gestoppt" : undefined);
    entry.append(text, marker);
    entry.addEventListener("click", () => selectJob(job.id));
    list.append(entry);
  }
}

async function selectJob(id) {
  selectedJob = id;
  renderQueue();
  try { await refreshDetail(); } catch (error) { notice(error.message, true); }
}

async function updateJob(path, id, message) {
  await api(path, {job: id});
  notice(message);
  await refresh();
}

let detailSignature = "";
let runtimeSignature = "";

async function refreshDetail() {
  const id = selectedJob;
  if (!id) {
    $("job-detail").hidden = true;
    return;
  }
  const job = await api("/api/jobs/" + id);
  if (id !== selectedJob) return;
  $("job-detail").hidden = false;
  $("detail-title").textContent = job.title;
  $("detail-meta").textContent = (job.repo === "local/project" ? "Lokales Projekt" : job.repo) +
    (job.base_branch ? " · Basis " + job.base_branch : job.parent_job ? " · Basis coding-agent/task-" + job.parent_job : "") +
    (job.attempts ? " · Versuch " + job.attempts : "");
  badge($("detail-state"), job.state, job.cancel_requested ? "Wird gestoppt" : undefined);
  $("detail-instructions").textContent = job.instructions;
  const elapsed = timeLabel(job.result.elapsed);
  const duration = timeLabel(job.result.seconds);
  const upper = job.estimate.minutes[1] * 60;
  $("detail-estimate").textContent = elapsed ? "Läuft seit " + elapsed + " · " +
    (job.result.elapsed >= upper ? "Richtwert überschritten" : "Richtwert " + estimateLabel(job.estimate))
    : duration ? "Bearbeitet in " + duration : "Geschätzt " + estimateLabel(job.estimate) + " · " + job.estimate.basis;

  const controlsKey = JSON.stringify([job.id, job.state, job.cancel_requested, state.coding, state.eva_busy]);
  if (detailSignature !== controlsKey) {
    detailSignature = controlsKey;
    const actions = $("detail-controls");
    actions.replaceChildren();
    if (job.state === "pending") {
      actions.append(button("Jetzt starten", () => updateJob("/api/run", id, "Start angefordert."),
                            {className: "primary", disabled: state.coding || state.eva_busy}));
    }
    if (["pending", "running"].includes(job.state) && !job.cancel_requested) {
      actions.append(button("Stoppen", () => updateJob("/api/cancel", id, job.state === "running" ? "Stopp angefordert." : "Auftrag aus der Warteschlange genommen."),
                            {className: "danger"}));
    }
    if (["blocked", "cancelled"].includes(job.state)) {
      actions.append(button("Erneut einreihen", () => updateJob("/api/retry", id, "Auftrag wieder eingereiht.")));
    }
    if (job.state === "ready" && state.projects.some(p => p.id === job.repo)) {
      actions.append(button("Auf diesem Stand weiterarbeiten", () => followUp(job)));
    }
  }
  const result = $("detail-result");
  result.replaceChildren();
  if (job.result.commit) result.append(node("p", "Commit " + job.result.commit.slice(0, 12) + " · " + job.result.branch));
  if (job.result.files?.length) result.append(node("p", "Dateien " + job.result.files.join(", ")));
  if (job.result.checks?.length) {
    let passed = job.result.checks.filter(check => check.passed).length;
    result.append(node("p", passed + " von " + job.result.checks.length + " Prüfungen bestanden"));
  }
  result.hidden = !result.childNodes.length;
  $("agent-summary").textContent = job.summary;
  $("agent-summary-section").hidden = !job.summary;
  $("detail-error").textContent = job.result.failure || "";
  $("detail-error").hidden = !job.result.failure;
  $("detail-log").textContent = job.recent;
  $("detail-activity").hidden = !job.recent;
  $("detail-downloads").replaceChildren();
  for (const file of job.downloads) {
    const link = node("a", fileNames[file] || file, "button quiet");
    link.href = "/api/jobs/" + id + "/files/" + encodeURIComponent(file);
    link.download = file;
    $("detail-downloads").append(link);
  }
}

function applyState(update) {
  state = update;
  if (selectedJob === null && state.jobs.length) {
    selectedJob = (state.jobs.find(job => job.state === "running") || state.jobs.at(-1)).id;
  }
  badge($("agent-state"), state.coding ? "running" : "ready", state.coding ? "Agent arbeitet" : "Agent bereit");
  $("night-state").textContent = state.timer ? state.schedule.start + "–" + state.schedule.end + " " + state.schedule.timezone : "Nachtbetrieb aus";
  $("coding-model").textContent = state.coding_model;
  if (JSON.stringify(state.projects) !== projectSignature) {
    projectSignature = JSON.stringify(state.projects);
    renderProjects();
  }
  renderModels(state.models);
  if (!$("schedule-form").contains(document.activeElement) && !$("schedule-form").dataset.dirty) {
    $("window-start").value = state.schedule.start;
    $("window-end").value = state.schedule.end;
    $("timezone").value = state.schedule.timezone;
  }
  if (!$("timer-toggle").disabled) $("timer-toggle").checked = state.timer;
  const settingsKey = JSON.stringify([state.available_models, state.coding_model, state.runtime]);
  if (state.runtime && runtimeSignature !== settingsKey && !$("runtime-form").dataset.dirty) {
    runtimeSignature = settingsKey;
    $("runtime-model").replaceChildren();
    for (const model of [...new Set([state.coding_model, ...(state.available_models || [])])]) {
      const option = node("option", model);
      option.value = model;
      $("runtime-model").append(option);
    }
    $("runtime-model").value = state.coding_model;
    $("attempt-minutes").value = state.runtime.attempt_minutes;
    $("request-minutes").value = state.runtime.request_minutes;
    $("attempt-count").value = state.runtime.attempts;
  }
  renderQueue();
  refreshChatAvailability();
  document.dispatchEvent(new Event("eva-update"));
}

async function refresh() {
  if (refreshing || restarting || $("app-view").hidden) return;
  refreshing = true;
  try {
    const update = await api("/api/state");
    if ($("app-view").hidden) return;
    applyState(update);
    $("connection-state").textContent = "Verbunden";
    $("connection-state").parentElement.classList.remove("offline");
    if (selectedJob && currentTab === "work") await refreshDetail();
  } catch (error) {
    $("connection-state").textContent = "Verbindung unterbrochen";
    $("connection-state").parentElement.classList.add("offline");
  } finally {
    refreshing = false;
  }
}

async function waitForRestart(instance) {
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 750));
    try {
      const response = await fetch("/api/session", {signal: AbortSignal.timeout(2500)});
      if (!response.ok) continue;
      const session = await response.json();
      if (typeof session.instance === "string" && session.instance !== instance) return;
    } catch {
      // The service may be offline while systemd starts it again.
    }
  }
  throw new Error("Der Neustart konnte noch nicht bestätigt werden. Lade die Seite in einem Moment neu.");
}

function refreshChatAvailability() {
  const coding = state?.coding || false;
  const analyzing = state?.ideas_busy || false;
  $("chat-blocked").hidden = !coding && !analyzing;
  $("chat-blocked").textContent = analyzing ? "EVA analysiert gerade ein Repository." : "Der Coding-Agent arbeitet. EVA ist danach wieder verfügbar.";
  $("chat-input").disabled = coding || analyzing || chatSending;
  $("send-chat").disabled = coding || analyzing || chatSending;
  $("clear-chat").disabled = coding || chatSending || state?.eva_busy;
  badge($("eva-state"), coding || analyzing ? "blocked" : chatSending ? "running" : "ready",
        coding ? "Agent arbeitet" : analyzing ? "Ideenanalyse läuft" : chatSending ? "EVA antwortet" : "Chat bereit");
}

function messageBubble(role, content) {
  const box = node("article", undefined, "message " + (role === "user" ? "user" : "eva"));
  const text = node("p", content);
  box.append(node("strong", role === "user" ? "Du" : "EVA"), text);
  $("chat-messages").append(box);
  $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
  return text;
}

async function refreshChat() {
  if (chatSending) return;
  const response = await api("/api/chat");
  if (chatSending) return;
  $("chat-messages").replaceChildren();
  if (!response.messages.length) {
    $("chat-messages").append(node("p", "Hier beginnt deine Unterhaltung mit EVA.", "empty"));
  }
  for (const item of response.messages) messageBubble(item.role, item.content);
}

async function sendChat(message) {
  if (chatSending || state?.coding || state?.ideas_busy || !message.trim()) return;
  chatSending = true;
  refreshChatAvailability();
  notice("");
  $("chat-messages").querySelector(".empty")?.remove();
  messageBubble("user", message);
  const answer = messageBubble("assistant", "…");
  document.dispatchEvent(new Event("eva-voice-start"));
  let complete = false;
  try {
    const response = await fetch("/api/chat", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({message}),
    });
    if (!response.ok) throw new Error((await response.json()).error);
    $("chat-input").value = "";
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    answer.textContent = "";
    let buffer = "";
    while (true) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, {stream: !chunk.done});
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const event = JSON.parse(line);
        if (event.type === "delta") answer.textContent += event.text;
        if (event.type === "done") complete = true;
        if (event.type.startsWith("audio")) document.dispatchEvent(new CustomEvent("eva-audio", {detail: event}));
        if (event.type === "error") throw new Error(event.error);
      }
      $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
      if (chunk.done) break;
    }
    if (!complete) throw new Error("EVAs Antwort wurde unterbrochen.");
  } catch (error) {
    notice(error.message, true);
  } finally {
    document.dispatchEvent(new Event("eva-voice-done"));
    chatSending = false;
    refreshChatAvailability();
    await refreshChat().catch(() => {});
    await refresh();
  }
}

for (const button of document.querySelectorAll("[data-tab]")) {
  button.addEventListener("click", () => switchTab(button.dataset.tab));
}
for (const button of document.querySelectorAll("[data-task-mode]")) {
  button.addEventListener("click", () => chooseMode(button.dataset.taskMode));
}
$("clear-parent").addEventListener("click", clearParent);
$("project-select").addEventListener("change", () => {
  $("job-base").value = "";
  setBasePlaceholder();
});
$("effort-select").addEventListener("change", () => refreshEstimate().catch(error => notice(error.message, true)));

$("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  $("login-error").hidden = true;
  const submit = $("login-form").querySelector("button");
  submit.disabled = true;
  try {
    await api("/api/login", {code: $("access-code").value.trim()}, true);
    await showDashboard();
  } catch (error) {
    $("login-error").textContent = error.message;
    $("login-error").hidden = false;
  } finally {
    submit.disabled = false;
  }
});

$("logout-button").addEventListener("click", async () => {
  try { await api("/api/logout", {}); } finally { showLogin(); }
});

$("job-form").addEventListener("submit", async event => {
  event.preventDefault();
  const data = {repo: $("project-select").value, effort: $("effort-select").value};
  if (!parentJob && $("job-base").value.trim()) data.base = $("job-base").value.trim();
  if (taskMode === "issue") data.issue = Number($("issue-number").value);
  else {
    data.title = $("job-title").value.trim();
    data.instructions = $("instructions").value.trim();
    if (parentJob) data.parent = parentJob.id;
  }
  $("create-job").disabled = true;
  try {
    const result = await api("/api/jobs", data);
    selectedJob = result.id;
    $("job-title").value = "";
    $("instructions").value = "";
    $("issue-number").value = "";
    $("job-base").value = "";
    clearParent();
    if ($("run-now").checked) {
      try {
        await api("/api/run", {job: result.id});
        notice("Auftrag freigegeben. Start angefordert.");
      } catch (error) {
        notice("Auftrag eingereiht. " + error.message, true);
      }
    } else notice("Auftrag in die Warteschlange aufgenommen.");
    $("run-now").checked = false;
    await refresh();
  } catch (error) {
    notice(error.message, true);
  } finally {
    if (!$("app-view").hidden) $("create-job").disabled = !$("project-select").value;
  }
});

$("start-queue").addEventListener("click", async () => {
  $("start-queue").disabled = true;
  try {
    await api("/api/run", {});
    notice("Start der Warteschlange angefordert.");
  } catch (error) { notice(error.message, true); }
  await refresh();
});

$("chat-form").addEventListener("submit", event => {
  event.preventDefault();
  sendChat($("chat-input").value);
});
$("clear-chat").addEventListener("click", async () => {
  if (!window.confirm("EVA-Chatverlauf löschen?")) return;
  try {
    await api("/api/chat/clear", {});
    await refreshChat();
    notice("Der Chatverlauf wurde gelöscht.");
  } catch (error) { notice(error.message, true); }
});

for (const [id, form] of [["instructions", "job-form"], ["chat-input", "chat-form"]]) {
  $(id).addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      $(form).requestSubmit();
    }
  });
}

$("dashboard-restart").addEventListener("click", async event => {
  const control = event.currentTarget;
  control.disabled = true;
  restarting = true;
  try {
    const {instance} = await api("/api/dashboard/restart", {});
    notice("Das Dashboard startet neu …");
    await waitForRestart(instance);
    notice("");
    showLogin();
    const status = $("login-restart-status");
    status.textContent = "Das Dashboard ist wieder erreichbar. Melde dich erneut an.";
    status.hidden = false;
    $("access-code").focus();
  } catch (error) { notice(error.message, true); }
  finally {
    restarting = false;
    control.disabled = false;
  }
});

$("timer-toggle").addEventListener("change", async event => {
  const toggle = event.target;
  const enabled = toggle.checked;
  toggle.disabled = true;
  try {
    await api("/api/timer", {enabled});
    notice(enabled ? "Nachtbetrieb aktiviert." : "Nachtbetrieb deaktiviert.");
  } catch (error) { notice(error.message, true); }
  finally {
    toggle.disabled = false;
    await refresh();
  }
});

$("schedule-form").addEventListener("input", () => { $("schedule-form").dataset.dirty = "1"; });
$("schedule-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await api("/api/schedule", {start: $("window-start").value, end: $("window-end").value, timezone: $("timezone").value.trim()});
    delete $("schedule-form").dataset.dirty;
    notice("Zeitfenster gespeichert.");
    await refresh();
  } catch (error) { notice(error.message, true); }
});

$("project-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const checks = JSON.parse($("checks").value);
    const project = await api("/api/projects", {repo: $("repository").value.trim(), base: $("branch").value.trim(), checks});
    notice(project.repo + " gespeichert.");
    await refresh();
  } catch (error) { notice(error.message, true); }
});

$("runtime-form").addEventListener("input", () => { $("runtime-form").dataset.dirty = "1"; });
$("runtime-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await api("/api/runtime", {model: $("runtime-model").value, attempts: Number($("attempt-count").value),
      attempt_minutes: Number($("attempt-minutes").value), request_minutes: Number($("request-minutes").value)});
    delete $("runtime-form").dataset.dirty;
    runtimeSignature = "";
    notice("Modell und Laufzeitlimits für die nächsten Aufträge gespeichert.");
    await refresh();
  } catch (error) { notice(error.message, true); }
});

$("refresh-journal").addEventListener("click", async () => {
  try {
    $("journal").textContent = (await api("/api/journal")).log || "Im Journal stehen noch keine Läufe.";
    $("journal").hidden = false;
  } catch (error) { notice(error.message, true); }
});

chooseMode("text");
api("/api/session").then(session => session.authenticated ? showDashboard() : showLogin()).catch(showLogin);

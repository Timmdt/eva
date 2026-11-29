"use strict";

(() => {
  let catalog = null;
  let repo = null;
  let branch = "";
  let path = "";
  let viewRequest = 0;
  let listRequest = 0;
  let activeJob = null;
  let trackingKey = "";
  let projectsKey = "";

  const ideas = [
    {title: "EVA-Sprachnotizbuch", area: "EVA", effort: "medium",
      summary: "Sprachnotizen mit Zeitstempel, Tags und Volltextsuche.",
      task: "Baue ein lokales Sprachnotizbuch mit einer Liste, Tags und Volltextsuche. Nutze EVAs vorhandene Transkription, sofern sie im gewählten Projekt verfügbar ist. Speichere Notizen in SQLite und ergänze einen Markdown-Export. Prüfe, dass Suche und Export auch mit Umlauten funktionieren."},
    {title: "Skyline Weather · Regenradar", area: "Skyline_Weather", effort: "medium",
      summary: "Eine animierte Radar-Zeitleiste für deinen Ort, inklusive Offline-Zustand.",
      task: "Ergänze Skyline Weather um eine Radar-Zeitleiste mit Start, Pause und Zeitschieber. Baue zuerst mit lokalen Beispieldaten und zeige die Zeit des letzten verfügbaren Bildes an. Prüfe das Verhalten bei fehlenden Zeitschritten und auf einem schmalen Handy-Display."},
    {title: "StreamHub · Merkliste", area: "StreamHub", effort: "small",
      summary: "Kanäle sammeln und pro Kanal eine lokale Notiz speichern.",
      task: "Ergänze StreamHub um eine lokale Merkliste für Kanäle. Unterstütze Hinzufügen, Entfernen, Suche und kurze Notizen. Speichere alles dauerhaft im Browser und zeige einen leeren Zustand. Prüfe Duplikate und dass die Liste nach einem Neuladen erhalten bleibt."},
    {title: "EVA Desktop Pet · Stimmungen", area: "EVA_desktop_pet", effort: "medium",
      summary: "Die Figur reagiert sichtbar auf Zuhören, Denken und Sprechen.",
      task: "Baue für EVA Desktop Pet drei sichtbare Zustände: zuhören, denken und sprechen. Nutze vorhandene Assets des Projekts und ergänze einen Vorschau-Schalter zum Testen der Übergänge ohne laufenden Sprachdienst. Respektiere die Einstellung für reduzierte Bewegungen."},
    {title: "Tic-Tac-Toe · Rätselmodus", area: "Spielentwicklung", effort: "small",
      summary: "Stellungen mit genau einem Gewinnzug und einer Erklärung nach jedem Rätsel.",
      task: "Erweitere ein vorhandenes Tic-Tac-Toe um einen Rätselmodus oder baue einen eigenständigen Prototyp. Liefere zehn kuratierte Stellungen, zeige nach der Lösung den Gewinnweg und speichere den Fortschritt lokal. Prüfe automatisch, dass jede Stellung genau einen sofortigen Gewinnzug hat."},
    {title: "Agentenlauf im Vergleich", area: "Coding-Agent", effort: "medium",
      summary: "Laufzeit, Prüfergebnisse und Änderungen zweier Aufträge nebeneinander.",
      task: "Ergänze die EVA-Zentrale um einen Vergleich zweier abgeschlossener Coding-Aufträge. Zeige Dauer, Anzahl der Modellaufrufe, geänderte Dateien und Prüfergebnisse. Verwende vorhandene Laufberichte und prüfe die Darstellung, wenn ältere Berichte einzelne Felder nicht enthalten."},
  ];

  const isLocal = name => name.toLowerCase().startsWith("local/");
  const isSame = (a, b) => a && b && a.toLowerCase() === b.toLowerCase();
  const projectFor = name => state?.projects.find(project => isSame(project.id, name));

  const matchingIdeaRepo = {EVA: "timmdt/eva", Skyline_Weather: "timmdt/skyline_weather",
    StreamHub: "timmdt/streamhub", EVA_desktop_pet: "timmdt/eva_desktop_pet", "Coding-Agent": "timmdt/eva"};
  for (const idea of ideas) {
    const card = node("article", undefined, "panel idea-card");
    card.dataset.project = matchingIdeaRepo[idea.area] || "";
    const meta = node("p", idea.area + " · " + (idea.effort === "small" ? "Klein" : "Mittel"), "muted");
    const action = button("Als Entwurf öffnen", () => {
      const project = projectFor(matchingIdeaRepo[idea.area]);
      openTaskDraft(project, null, idea);
      if (currentTab === "work" && !project && matchingIdeaRepo[idea.area]) notice("Idee übernommen. Wähle das Projekt für den Auftrag.");
    });
    card.append(meta, node("h3", idea.title), node("p", idea.summary), action);
    $("ideas-grid").append(card);
  }

  function track() {
    activeJob = state?.jobs.find(job => job.state === "running") || null;
    const key = JSON.stringify(activeJob && [activeJob.id, activeJob.repo, activeJob.base_branch, activeJob.parent_job]);
    if (trackingKey !== key) {
      trackingKey = key;
      renderList();
    }
    let location = "Momentan läuft kein Coding-Auftrag.";
    if (activeJob) {
      const base = activeJob.parent_job ? "coding-agent/task-" + activeJob.parent_job
        : activeJob.base_branch || projectFor(activeJob.repo)?.base;
      location = activeJob.repo + (base ? " · Basis " + base : "") + " · Arbeitet lokal auf coding-agent/task-" + activeJob.id;
    }
    $("tracking-location").textContent = location;
    $("tracking-dot").classList.toggle("running", Boolean(activeJob));
    $("tracking-open").hidden = !activeJob;
  }

  function renderList() {
    const target = $("repo-list");
    target.replaceChildren();
    if (!catalog) return;
    const query = $("repo-search").value.trim().toLowerCase();
    const repos = catalog.repositories.filter(item => item.name.toLowerCase().includes(query));
    if (!repos.length) target.append(node("p", "Keine passenden Repositories.", "empty"));
    for (const item of repos) {
      const selected = isSame(item.name, repo?.name);
      const label = node("span");
      label.append(node("strong", item.name),
        node("small", (isLocal(item.name) ? "Lokal" : item.private ? "GitHub · Privat" : "GitHub") + " · " + item.base));
      const row = node("button", undefined, "queue-item");
      row.type = "button";
      row.setAttribute("aria-pressed", String(Boolean(selected)));
      row.append(label);
      if (isSame(item.name, activeJob?.repo)) row.append(node("span", "Aktiv", "badge running"));
      row.addEventListener("click", () => selectRepo(item));
      target.append(row);
    }
  }

  function renderConnections() {
    if (!catalog) return;
    const source = catalog.source === "live" ? "Live von GitHub"
      : catalog.source === "snapshot" ? "GitHub-Bestand aus dem letzten Import" : "Lokal und manuell eingetragen";
    $("repo-source").textContent = (catalog.login ? "@" + catalog.login + " · " : "") + source;
    $("github-connection").textContent = "Lesetoken " + (catalog.read_connected ? "gespeichert" : "fehlt")
      + " · Schreibtoken " + (catalog.write_connected ? "gespeichert" : "fehlt")
      + (catalog.warning ? " · " + catalog.warning : "");
    updateCreateForm();
    updateBranchForm();
  }

  async function loadCatalog(force = false) {
    const id = ++listRequest;
    if (!catalog) $("repo-source").textContent = "Lädt …";
    const result = await api("/api/repositories" + (force ? "?refresh=1" : ""));
    if (id !== listRequest) return;
    catalog = result;
    renderConnections();
    renderList();
    if (!repo && currentTab === "repos") {
      const first = catalog.repositories.find(item => isSame(item.name, activeJob?.repo)) || catalog.repositories[0];
      if (first) await selectRepo(first);
    }
  }

  function repoActions() {
    if (!repo) return;
    const actionBar = $("repo-actions");
    actionBar.replaceChildren();
    const selected = projectFor(repo.name);
    if (selected) {
      actionBar.append(button("Auftrag auf diesem Branch", () => openTaskDraft(selected, branch), {disabled: !branch}));
    } else if (!isLocal(repo.name) && !repo.archived) {
      actionBar.append(button("Für den Agenten freigeben", () => {
        switchTab("settings");
        $("repository").value = repo.name;
        $("branch").value = branch || repo.base;
        $("branch").focus();
        notice("Wähle die Prüfbefehle und speichere dieses Projekt.");
      }));
    }
    actionBar.append(button("Projektideen", () => {
      document.dispatchEvent(new CustomEvent("eva-idea-project", {detail: repo.name}));
    }, {className: "quiet"}));
  }

  function updateBranchForm() {
    if (!repo) return;
    const canCreate = isLocal(repo.name) || (catalog?.write_connected && !repo.archived);
    $("branch-form").querySelector("button").disabled = !canCreate;
    $("branch-editor").hidden = !canCreate;
  }

  async function selectRepo(item) {
    repo = item;
    branch = "";
    path = "";
    $("repo-detail-title").textContent = item.name;
    $("repo-detail-description").textContent = item.description || "";
    $("repo-detail").hidden = false;
    $("repo-github-link").hidden = isLocal(item.name);
    if (!isLocal(item.name)) {
      $("repo-github-link").href = "https://github.com/" + item.name.split("/").map(encodeURIComponent).join("/");
    }
    $("branch-base").value = item.base;
    $("known-branches").replaceChildren();
    $("repo-branch").replaceChildren();
    $("branch-editor").open = false;
    $("new-branch-name").value = "";
    updateBranchForm();
    renderList();
    await loadView();
  }

  async function loadView() {
    const id = ++viewRequest;
    const name = repo.name;
    $("repo-view-error").hidden = true;
    $("repo-preview").hidden = true;
    $("repo-files").replaceChildren(node("p", "Lädt …", "empty"));
    $("repo-path").textContent = path || "/";
    $("repo-parent").hidden = !path;
    repoActions();
    try {
      const params = new URLSearchParams({repo: name, branch, path});
      const result = await api("/api/repository?" + params);
      if (id !== viewRequest) return;
      branch = result.branch;
      const branchSelect = $("repo-branch");
      branchSelect.replaceChildren();
      $("known-branches").replaceChildren();
      for (const value of result.branches) {
        const choice = node("option", value);
        choice.value = value;
        branchSelect.append(choice);
        const suggestion = document.createElement("option");
        suggestion.value = value;
        $("known-branches").append(suggestion);
      }
      branchSelect.value = branch;
      $("branch-base").value = branch;
      repoActions();
      const files = $("repo-files");
      files.replaceChildren();
      if (result.file) {
        $("repo-preview").hidden = false;
        $("repo-preview").textContent = result.file.text ?? "Für diese Datei gibt es keine Textvorschau.";
      } else if (!result.entries.length) {
        files.append(node("p", result.empty ? "Dieses Repository hat noch keinen Commit." : "Dieser Ordner ist leer.", "empty"));
      } else {
        for (const entry of result.entries) {
          const row = node("button", undefined, "file-row");
          row.type = "button";
          row.append(node("span", entry.name), node("span", entry.type === "dir" ? "Ordner" : "Datei", "muted"));
          row.addEventListener("click", () => {
            path = entry.path;
            loadView();
          });
          files.append(row);
        }
      }
    } catch (error) {
      if (id !== viewRequest) return;
      $("repo-files").replaceChildren();
      $("repo-view-error").textContent = repo.private && !catalog?.read_connected
        ? "Hinterlege in den Einstellungen ein Lesetoken, um private Branches und Dateien zu öffnen."
        : error.message;
      $("repo-view-error").hidden = false;
    }
  }

  function updateCreateForm() {
    const github = $("repo-target").value === "github";
    $("repo-local-field").hidden = github;
    $("repo-local-base").required = !github;
    $("repo-owner-field").hidden = !github;
    $("repo-remote-fields").hidden = !github;
    $("repo-write-info").hidden = !github || Boolean(catalog?.write_connected);
    $("repo-create-submit").disabled = github && !catalog?.write_connected;
  }

  $("tracking-open").addEventListener("click", () => {
    if (activeJob) {
      switchTab("work");
      selectJob(activeJob.id);
      $("job-detail").scrollIntoView({block: "nearest"});
    }
  });
  $("open-ideas").addEventListener("click", () => switchTab("ideas"));
  $("repo-search").addEventListener("input", renderList);
  $("repo-branch").addEventListener("change", () => {
    branch = $("repo-branch").value;
    path = "";
    loadView();
  });
  $("repo-parent").addEventListener("click", () => {
    path = path.split("/").slice(0, -1).join("/");
    loadView();
  });
  $("new-repo").addEventListener("click", () => {
    $("new-repo-panel").hidden = false;
    updateCreateForm();
    $("repo-name").focus();
  });
  $("close-new-repo").addEventListener("click", () => {
    $("new-repo-panel").hidden = true;
    $("new-repo").focus();
  });
  $("repo-target").addEventListener("change", updateCreateForm);
  $("reload-repos").addEventListener("click", async () => {
    try {
      await loadCatalog(true);
      if (repo) await loadView();
    } catch (error) { notice(error.message, true); }
  });

  $("new-repo-form").addEventListener("submit", async event => {
    event.preventDefault();
    const data = {target: $("repo-target").value, name: $("repo-name").value.trim(),
      base: $("repo-local-base").value.trim(), owner: $("repo-owner").value.trim(),
      description: $("repo-description").value.trim(), private: $("repo-private").checked,
      initialize: $("repo-initialize").checked};
    if (data.target === "github" && !data.private &&
        !window.confirm("Das Repository „" + data.name + "“ öffentlich auf GitHub anlegen?")) return;
    $("repo-create-submit").disabled = true;
    try {
      const result = await api("/api/repositories", data);
      notice(result.name + " wurde erstellt.");
      $("new-repo-panel").hidden = true;
      $("new-repo-form").reset();
      $("repo-search").value = "";
      await refresh();
      await loadCatalog(true);
      await selectRepo(catalog?.repositories.find(item => isSame(item.name, result.name)) || result);
    } catch (error) { notice(error.message, true); }
    finally { updateCreateForm(); }
  });

  $("branch-form").addEventListener("submit", async event => {
    event.preventDefault();
    const selected = repo;
    const submit = event.currentTarget.querySelector("button");
    submit.disabled = true;
    try {
      const result = await api("/api/branches", {repo: selected.name,
        base: $("branch-base").value.trim(), branch: $("new-branch-name").value.trim()});
      notice("Branch " + result.branch + " wurde erstellt.");
      if (repo === selected) {
        branch = result.branch;
        path = "";
        $("branch-editor").open = false;
        $("new-branch-name").value = "";
        await loadView();
      }
    } catch (error) { notice(error.message, true); }
    finally { updateBranchForm(); }
  });

  async function saveToken(remove) {
    const field = $("github-token");
    const token = remove ? "" : field.value.trim();
    if (!remove && !token) {
      notice("Gib ein GitHub-Token ein.", true);
      field.focus();
      return;
    }
    for (const control of $("github-token-form").elements) control.disabled = true;
    try {
      const result = await api("/api/github-token", {mode: $("github-token-mode").value, token});
      notice(remove ? "GitHub-Token entfernt." : "Token für @" + result.login + " gespeichert.");
      await loadCatalog(true);
    } catch (error) { notice(error.message, true); }
    finally {
      field.value = "";
      for (const control of $("github-token-form").elements) control.disabled = false;
    }
  }

  $("github-token-form").addEventListener("submit", event => {
    event.preventDefault();
    saveToken(false);
  });
  $("remove-token").addEventListener("click", () => saveToken(true));
  document.addEventListener("eva-tab", event => {
    if (event.detail === "repos" || event.detail === "settings") {
      loadCatalog().then(() => {
        if (event.detail === "repos" && repo && $("repo-view-error").hidden === false) loadView();
      }).catch(error => notice(error.message, true));
    }
  });
  document.addEventListener("eva-update", () => {
    track();
    const key = JSON.stringify(state?.projects);
    if (projectsKey !== key) {
      projectsKey = key;
      repoActions();
    }
  });
  document.addEventListener("eva-logout", () => {
    ++viewRequest;
    ++listRequest;
    catalog = null;
    repo = null;
    $("github-token").value = "";
    $("repo-list").replaceChildren();
    $("repo-files").replaceChildren();
    $("repo-preview").textContent = "";
    $("repo-detail-title").textContent = "Repository auswählen";
    $("repo-detail-description").textContent = "";
    $("repo-detail").hidden = true;
    $("repo-github-link").hidden = true;
  });
})();

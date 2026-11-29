"use strict";

(() => {
  const phases = [
    ["backlog", "Ideen", "Hier kannst du eine eigene Idee hinzufügen oder Vorschläge von EVA sammeln."],
    ["doing", "In Arbeit", "Verschiebe hierher, woran du gerade arbeitest."],
    ["done", "Fertig", "Abgeschlossene Ideen erscheinen hier."],
  ];
  const overview = new Intl.DateTimeFormat("de-DE", {dateStyle: "medium", timeStyle: "short"});
  const GENERAL = "unassigned";
  const projectKey = name => name ? name.toLowerCase() : GENERAL;
  const same = (left, right) => left?.toLowerCase() === right?.toLowerCase();
  let loadId = 0;
  let timer = null;
  let view = null;
  let editing = null;
  let selected = null;
  let startingIdea = null;
  let projects = new Map();
  let signatures = {};

  function dateLabel(value) {
    const parsed = new Date(value);
    return value && Number.isFinite(parsed.valueOf()) ? overview.format(parsed) : "";
  }

  function sectionChanged(key, data) {
    const next = JSON.stringify(data);
    if (signatures[key] === next) return false;
    signatures[key] = next;
    return true;
  }

  function empty(text) {
    return node("p", text, "empty");
  }

  async function loadIdeas() {
    const id = ++loadId;
    const params = new URLSearchParams();
    if (selected === GENERAL) params.set("unassigned", "1");
    else if (selected) params.set("repo", selected);
    const data = await api("/api/ideas" + (params.size ? "?" + params : ""));
    if (id !== loadId || currentTab !== "ideas") return;
    view = data;
    render();
  }

  function refresh() {
    loadIdeas().catch(error => notice(error.message, true));
  }

  function renderScan({scan, last_scan: last}) {
    const progress = $("scan-progress");
    const target = $("scan-status");
    const button = $("scan-ideas");
    const warning = $("scan-warning");
    button.disabled = Boolean(scan);
    button.textContent = scan ? "Scan läuft …" : last ? "Erneut analysieren" : "Repositories analysieren";
    progress.hidden = !scan;
    const text = scan
      ? (scan.phase === "sync" ? "Lese Repositorys" : "Lokale KI analysiert") +
        (scan.total ? " · " + scan.checked + " von " + scan.total : "") + (scan.repo ? " · " + scan.repo : "")
      : last ? "Letzter Scan " + dateLabel(last.finished) + " · " + last.synced + " von " + last.total +
        " Repositorys gelesen · " + last.analyzed + " KI-Analysen" +
        (last.commits ? " · " + last.commits + " neu erkannte Commits" : "") +
        (last.suggestions ? " · " + last.suggestions + " neue Ideen" : "")
      : "Starte einen Scan, um Änderungen und neue Ideen zu sehen.";
    if (target.textContent !== text) target.textContent = text;
    if (scan?.total) {
      progress.max = scan.total;
      progress.value = scan.checked;
    } else progress.removeAttribute("value");
    const messages = [];
    if (last && !scan) {
      if (last.warning) messages.push(last.warning);
      if (last.pending) messages.push(last.pending + " KI-Analysen warten. Starte erneut, wenn EVA und der Agent frei sind.");
      if (last.errors) messages.push(last.errors + " Einträge konnten nicht vollständig gelesen oder analysiert werden.");
    }
    warning.hidden = messages.length === 0;
    warning.textContent = messages.join(" ");
  }

  function renderLevel(progress) {
    $("level-mark").textContent = progress.level;
    $("level-number").textContent = progress.level;
    $("total-xp").textContent = progress.xp + " XP";
    $("level-progress").max = progress.goal;
    $("level-progress").value = progress.level_xp;
    $("level-copy").textContent = (progress.goal - progress.level_xp) + " XP bis Level " +
      (progress.level + 1) + " · 25 XP je Abschluss";
  }

  function indexProjects(data) {
    const next = new Map();
    function ensure(name) {
      const key = projectKey(name);
      if (!next.has(key)) {
        const title = key === GENERAL ? "Ohne Projekt" : key === "local/project" ? "Lokales Projekt" : name.split("/")[1];
        next.set(key, {key, title, name, counts: {}});
      }
      return next.get(key);
    }
    ensure(null);
    for (const row of data.repositories) ensure(row.name);
    for (const row of state?.projects || []) ensure(row.id);
    for (const row of data.projects || []) ensure(row.repo).counts[row.status] = row.count;
    for (const card of $("ideas-grid").children) ensure(card.dataset.project || null);
    if (selected && selected !== GENERAL) ensure(selected);
    projects = next;
    const names = [...next.values()].flatMap(item => item.name ? [item.name] : []).sort((a, b) => a.localeCompare(b));
    if (!sectionChanged("project-options", names)) return;
    const datalist = $("idea-projects");
    datalist.replaceChildren();
    for (const name of names) {
      const suggestion = document.createElement("option");
      suggestion.value = name;
      datalist.append(suggestion);
    }
  }

  function projectCounts({counts}) {
    return [[counts.backlog || 0, "Ideen"], [counts.doing || 0, "in Arbeit"], [counts.done || 0, "fertig"]];
  }

  function renderProjectPicker() {
    const query = $("idea-project-search").value.trim().toLowerCase();
    const rows = [...projects.values()]
      .filter(item => [item.title, item.name || ""].some(text => text.toLowerCase().includes(query)))
      .sort((a, b) => Number(a.key === GENERAL) - Number(b.key === GENERAL)
        || (b.counts.doing || 0) - (a.counts.doing || 0)
        || (b.counts.backlog || 0) - (a.counts.backlog || 0)
        || a.title.localeCompare(b.title, "de"));
    if (!sectionChanged("project-grid", [query, rows])) return;
    const grid = $("idea-project-grid");
    grid.replaceChildren();
    if (!rows.length) grid.append(empty("Keine passenden Projekte."));
    for (const item of rows) {
      const card = node("button", undefined, "idea-project-card");
      card.type = "button";
      card.dataset.project = item.key;
      card.append(node("strong", item.title));
      card.append(node("span", item.name || "Allgemeine Ideen", "muted"));
      const metadata = node("span", undefined, "idea-project-counts");
      for (const [count, label] of projectCounts(item)) {
        const stat = node("span");
        stat.append(node("b", count), document.createTextNode(" " + label));
        metadata.append(stat);
      }
      card.append(metadata);
      card.addEventListener("click", () => chooseProject(item.key));
      grid.append(card);
    }
  }

  function renderProjectLayout() {
    const item = selected ? projects.get(selected) : null;
    const title = item?.title || (selected === GENERAL ? "Ohne Projekt" : selected || "Projektübersicht");
    $("idea-board-title").textContent = title;
    $("board-count").textContent = selected ? (item?.name ? item.name + " · " : "") +
      (item ? projectCounts(item).map(([count, label]) => count + " " + label).join(" · ") : "Lädt …")
      : projects.size ? (projects.size - 1) + " Projekte" : "";
    $("idea-project-back").hidden = !selected;
    $("idea-project-picker").hidden = Boolean(selected);
    $("idea-project-board").hidden = !selected;
    $("idea-project-context").hidden = !selected || selected === GENERAL || !view;
    const starters = [...$("ideas-grid").children];
    for (const card of starters) card.hidden = !selected || projectKey(card.dataset.project) !== selected;
    $("idea-starters").hidden = !starters.some(card => !card.hidden);
    if (!selected) renderProjectPicker();
  }

  function chooseProject(key) {
    closeIdeaStart();
    selected = key;
    editing = null;
    view = null;
    signatures.board = null;
    $("idea-archived").checked = false;
    $("idea-board").replaceChildren();
    renderProjectLayout();
    if (currentTab === "ideas") refresh();
    else switchTab("ideas");
    $("idea-board-title").focus({preventScroll:true});
    $("idea-board-title").scrollIntoView({block:"nearest"});
  }

  async function updateIdea(entry, fields) {
    const {earned} = await api("/api/ideas/update", {id: entry.id, ...fields});
    if (earned) {
      notice("Abgeschlossen · +" + earned + " XP");
      const level = $("level-mark");
      level.classList.remove("reward");
      requestAnimationFrame(() => level.classList.add("reward"));
    }
    if (fields.status === "doing" && entry.status !== "doing" && !startingIdea &&
        currentTab === "ideas" && selected === projectKey(entry.repo)) {
      $("idea-archived").checked = false;
      showIdeaStart(entry);
    }
    if ("repo" in fields && projectKey(fields.repo) !== selected) chooseProject(projectKey(fields.repo));
    else await loadIdeas();
  }

  function ideaStartError(message = "") {
    const target = $("idea-start-error");
    target.textContent = message;
    target.hidden = !message;
  }

  function showIdeaStart(entry) {
    startingIdea = entry;
    $("idea-start-name").textContent = entry.title;
    const form = $("idea-branch-form");
    form.reset();
    form.hidden = true;
    for (const control of form.elements) control.disabled = false;
    $("choose-idea-branch").disabled = false;
    $("skip-idea-branch").disabled = false;
    ideaStartError();
    $("idea-start-view").hidden = false;
    $("idea-start-title").focus();
  }

  function closeIdeaStart() {
    startingIdea = null;
    $("idea-start-view").hidden = true;
  }

  function setIdeaBranchBase() {
    const [option] = $("idea-branch-repo").selectedOptions;
    $("idea-branch-base").value = option?.dataset.base || "";
  }

  async function showIdeaBranchForm() {
    const entry = startingIdea;
    const choice = $("choose-idea-branch");
    choice.disabled = true;
    ideaStartError();
    let repositories = [];
    try {
      ({repositories} = await api("/api/repositories"));
    } catch (error) {
      if (startingIdea !== entry) return;
      if (!entry.repo) {
        ideaStartError(error.message);
        choice.disabled = false;
        return;
      }
    }
    if (startingIdea !== entry) return;
    const repo = $("idea-branch-repo");
    const placeholder = node("option", "Repository auswählen");
    placeholder.value = "";
    placeholder.disabled = true;
    repo.replaceChildren(placeholder);
    if (entry.repo) {
      const known = repositories.find(item => same(item.name, entry.repo));
      const project = state?.projects.find(item => same(item.id, entry.repo));
      const scanned = view?.repositories.find(item => same(item.name, entry.repo));
      repositories = [known || {name: entry.repo, base: project?.base || scanned?.branch || "main"}];
    }
    for (const {name, base} of repositories) {
      const option = node("option", name);
      option.value = name;
      option.dataset.base = base;
      repo.append(option);
    }
    repo.value = repositories.length && entry.repo ? repositories[0].name : "";
    setIdeaBranchBase();
    $("idea-branch-repo-field").hidden = Boolean(entry.repo);
    $("idea-branch-project").textContent = entry.repo || "";
    $("idea-branch-project").hidden = !entry.repo;
    $("idea-branch-form").hidden = false;
    (entry.repo ? $("idea-branch-name") : repo).focus();
  }

  function returnToIdeaBoard() {
    closeIdeaStart();
    $("idea-board-title").focus();
  }

  function editField(label, type, value, maxLength) {
    const wrapper = node("label", label);
    const field = node(type);
    field.maxLength = maxLength;
    field.value = value;
    if (type === "textarea") field.rows = 3;
    wrapper.append(field);
    return [wrapper, field];
  }

  function makeEditor(entry) {
    const form = node("form", undefined, "form idea-editor");
    const [titleLabel, title] = editField("Titel", "input", entry.title, 120);
    const [detailLabel, detail] = editField("Beschreibung", "textarea", entry.detail, 1600);
    const [notesLabel, notes] = editField("Notizen", "textarea", entry.notes, 4000);
    title.required = true;
    const save = node("button", "Speichern", "button primary");
    save.type = "submit";
    const cancel = button("Abbrechen", () => {
      editing = null;
      renderBoard(view.entries, true);
    }, {className: "quiet"});
    const actions = node("div", undefined, "actions");
    actions.append(save, cancel);
    form.append(titleLabel, detailLabel, notesLabel);
    let repoField;
    if (entry.source === "manual") {
      const [repoLabel, repo] = editField("Projekt (optional)", "input", entry.repo || "", 150);
      repo.setAttribute("list", "idea-projects");
      repo.placeholder = "owner/repository";
      repoField = repo;
      form.append(repoLabel);
    }
    form.append(actions);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      save.disabled = true;
      try {
        const fields = {title: title.value, detail: detail.value, notes: notes.value};
        if (repoField) fields.repo = repoField.value.trim();
        await updateIdea(entry, fields);
        editing = null;
        if (view) renderBoard(view.entries, true);
      } catch (error) { notice(error.message, true); }
      finally { save.disabled = false; }
    });
    return form;
  }

  function openDraft(entry) {
    const project = state?.projects.find(item => same(item.id, entry.repo));
    if (entry.repo && !project) {
      switchTab("settings");
      $("repository").value = entry.repo;
      $("branch").value = view.repositories.find(item => same(item.name, entry.repo))?.branch || "main";
      $("branch").focus();
      notice("Speichere zuerst das Repository als Agent-Projekt und öffne danach die Idee erneut.");
      return;
    }
    openTaskDraft(project, null, {title: entry.title, task: [entry.detail || entry.title, entry.notes].filter(Boolean).join("\n\n")});
  }

  function makeCard(entry) {
    const card = node("article", undefined, "idea-board-card");
    const meta = entry.source === "ai" ? "EVA-Vorschlag" : "Eigene Idee";
    card.append(node("p", meta, "muted"), node("h3", entry.title));
    if (entry.detail) card.append(node("p", entry.detail, "idea-detail"));
    if (entry.notes) card.append(node("p", entry.notes, "idea-notes"));
    if (entry.completed) card.append(node("p", "Abgeschlossen " + dateLabel(entry.completed), "muted"));
    if (entry.source_head && /^[a-f0-9]{40}$/.test(entry.source_head)) {
      const link = commitLink(entry.repo, entry.source_head, "Analysegrundlage " + entry.source_head.slice(0, 7));
      if (link) card.append(link);
    }
    if (editing === entry.id) {
      card.append(makeEditor(entry));
      return card;
    }
    const controls = node("div", undefined, "idea-card-controls");
    const move = node("select");
    move.setAttribute("aria-label", "Status für " + entry.title);
    for (const [id, label] of [...phases, ["archived", "Archiv"]]) {
      const choice = node("option", label);
      choice.value = id;
      move.append(choice);
    }
    move.value = entry.status;
    move.addEventListener("change", async () => {
      move.disabled = true;
      try { await updateIdea(entry, {status: move.value}); }
      catch (error) { move.value = entry.status; notice(error.message, true); }
      finally { move.disabled = false; }
    });
    if (entry.status !== "archived" && entry.status !== "done") {
      controls.append(button("Auftrag vorbereiten", () => openDraft(entry), {className: "quiet"}));
    }
    controls.append(button("Bearbeiten", () => {
      editing = entry.id;
      renderBoard(view.entries, true);
      $("idea-board").querySelector(".idea-editor input")?.focus();
    }, {className: "quiet"}), move);
    card.append(controls);
    return card;
  }

  function renderBoard(entries, force = false) {
    if (!force && editing !== null) return;
    const archive = $("idea-archived").checked;
    if (!sectionChanged("board", [entries, archive]) && !force) return;
    const target = $("idea-board");
    target.replaceChildren();
    const lanes = archive ? [["archived", "Archiv", "Dein Archiv ist leer."]] : phases;
    target.classList.toggle("archive", archive);
    for (const [id, title, emptyText] of lanes) {
      const lane = node("section", undefined, "idea-lane " + id);
      const items = entries.filter(entry => entry.status === id);
      const header = node("header");
      header.append(node("h3", title), node("span", items.length, "idea-count"));
      lane.append(header);
      const stack = node("div", undefined, "idea-lane-items");
      for (const entry of items) stack.append(makeCard(entry));
      if (!items.length) stack.append(empty(emptyText));
      lane.append(stack);
      target.append(lane);
    }
  }

  function commitLink(repo, sha, label) {
    if (!repo || repo.toLowerCase().startsWith("local/") || !/^[a-f0-9]{40}$/.test(sha)) return null;
    const link = node("a", label, "commit-link");
    link.href = "https://github.com/" + repo.split("/").map(encodeURIComponent).join("/") + "/commit/" + sha;
    link.target = "_blank";
    link.rel = "noreferrer";
    return link;
  }

  function renderFeed(commits) {
    if (!sectionChanged("feed", commits)) return;
    const target = $("idea-feed");
    target.replaceChildren();
    if (!commits.length) target.append(empty("Für diese Auswahl wurden noch keine Commits erfasst."));
    for (const commit of commits) {
      const item = node("article", undefined, "commit-row");
      const header = node("header");
      header.append(node("strong", commit.repo), node("span", commit.branch, "muted"));
      if (commit.is_new) header.append(node("span", "Nach Erstscan entdeckt", "commit-new"));
      const excerpt = commitLink(commit.repo, commit.sha, commit.subject) || node("span", commit.subject);
      item.append(header, excerpt, node("p", dateLabel(commit.committed) + " · " + commit.sha.slice(0, 7), "muted"));
      target.append(item);
    }
  }

  function renderInsights(repositories) {
    const rows = selected ? repositories.filter(item => same(item.name, selected)) : repositories;
    if (!sectionChanged("insights", [selected, rows])) return;
    const target = $("idea-insights");
    const open = new Set([...target.querySelectorAll("details[open]")].map(entry => entry.dataset.repo));
    target.replaceChildren();
    if (!rows.length) target.append(empty("Nach dem Scan findest du hier den Stand jedes Repositorys."));
    for (const item of rows) {
      const details = node("details");
      details.dataset.repo = item.name;
      details.open = Boolean(selected) || open.has(item.name);
      const heading = node("summary");
      const pending = Boolean(item.head && (item.head !== item.analyzed_head || item.branch !== item.analyzed_branch));
      const status = item.error ? "Zugriff prüfen" : item.analysis_error ? "Analyse offen" :
        pending ? "Wartet auf KI" : item.head ? "Analysiert" : "Ohne Commits";
      heading.append(node("strong", item.name), node("span", status, "muted"));
      details.append(heading);
      if (item.branch) details.append(node("p", item.branch + (item.watched ? " · " + dateLabel(item.watched) : ""), "muted"));
      if (item.error || item.analysis_error) details.append(node("p", item.error || item.analysis_error, "idea-insight-error"));
      if (item.summary) details.append(node("p", item.summary, "idea-detail"));
      if (item.files?.length) {
        const names = node("ul", undefined, "idea-files");
        for (const name of item.files) names.append(node("li", name));
        details.append(node("p", "Zuletzt geänderte Pfade", "muted"), names);
      }
      target.append(details);
    }
  }

  function renderJobs(jobs) {
    if (!sectionChanged("jobs", jobs)) return;
    const list = $("idea-jobs");
    list.replaceChildren();
    if (!jobs.length) list.append(empty("Hier stehen laufende und abgeschlossene Agent-Aufträge."));
    for (const job of jobs) {
      const item = node("button", undefined, "queue-item");
      item.type = "button";
      const info = node("span");
      const status = node("span");
      badge(status, job.state);
      info.append(node("strong", job.title), node("small", job.repo));
      item.append(info, status);
      item.addEventListener("click", () => {
        switchTab("work");
        selectJob(job.id);
      });
      list.append(item);
    }
  }

  function render() {
    indexProjects(view);
    renderScan(view);
    renderLevel(view.progress);
    renderProjectLayout();
    if (selected) {
      renderBoard(view.entries);
      renderFeed(view.commits);
      renderInsights(view.repositories);
      renderJobs(view.jobs);
    }
  }

  $("scan-ideas").addEventListener("click", async () => {
    $("scan-ideas").disabled = true;
    try {
      await api("/api/ideas/scan", {});
      await loadIdeas();
    } catch (error) {
      notice(error.message, true);
      $("scan-ideas").disabled = false;
    }
  });
  $("new-idea").addEventListener("click", () => {
    $("new-idea-panel").hidden = false;
    if (!selected || selected === GENERAL) $("idea-project").value = "";
    else $("idea-project").value = projects.get(selected)?.name || selected;
    $("idea-name").focus();
  });
  $("close-new-idea").addEventListener("click", () => {
    $("new-idea-panel").hidden = true;
    $("new-idea").focus();
  });
  $("new-idea-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector("button[type=submit]");
    submit.disabled = true;
    try {
      const repo = $("idea-project").value.trim();
      await api("/api/ideas", {title: $("idea-name").value, detail: $("idea-description").value,
        repo});
      form.reset();
      $("new-idea-panel").hidden = true;
      $("idea-archived").checked = false;
      notice("Idee gespeichert.");
      if (projectKey(repo) === selected) await loadIdeas();
      else chooseProject(projectKey(repo));
    } catch (error) { notice(error.message, true); }
    finally { submit.disabled = false; }
  });
  $("idea-project-back").addEventListener("click", () => chooseProject(null));
  $("idea-project-search").addEventListener("input", renderProjectPicker);
  $("choose-idea-branch").addEventListener("click", showIdeaBranchForm);
  $("skip-idea-branch").addEventListener("click", returnToIdeaBoard);
  $("idea-branch-repo").addEventListener("change", setIdeaBranchBase);
  $("idea-branch-form").addEventListener("submit", async event => {
    event.preventDefault();
    const entry = startingIdea;
    const form = event.currentTarget;
    const data = {repo: $("idea-branch-repo").value, base: $("idea-branch-base").value.trim(),
      branch: $("idea-branch-name").value.trim()};
    for (const control of form.elements) control.disabled = true;
    $("skip-idea-branch").disabled = true;
    ideaStartError();
    try {
      const {branch} = await api("/api/branches", data);
      notice("Branch " + branch + " wurde erstellt.");
      if (startingIdea === entry) returnToIdeaBoard();
    } catch (error) {
      if (startingIdea === entry) ideaStartError(error.message);
    } finally {
      if (startingIdea === entry) {
        for (const control of form.elements) control.disabled = false;
        $("skip-idea-branch").disabled = false;
      }
    }
  });
  document.addEventListener("eva-idea-project", event => chooseProject(projectKey(event.detail)));
  $("idea-archived").addEventListener("change", () => {
    editing = null;
    if (view) renderBoard(view.entries, true);
  });
  document.addEventListener("eva-tab", event => {
    clearInterval(timer);
    if (event.detail === "ideas") {
      refresh();
      timer = setInterval(refresh, 2800);
    }
  });
  document.addEventListener("eva-logout", () => {
    clearInterval(timer);
    loadId += 1;
    view = null;
    editing = null;
    selected = null;
    closeIdeaStart();
    projects = new Map();
    signatures = {};
    $("new-idea-form").reset();
    $("new-idea-panel").hidden = true;
    $("idea-project-search").value = "";
    for (const key of ["idea-project-grid", "idea-board", "idea-feed", "idea-insights", "idea-jobs"]) $(key).replaceChildren();
    renderProjectLayout();
  });
})();

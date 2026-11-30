"use strict";

(() => {
  const sections = ["overview", "paths", "practice", "skills", "explorer", "goals"];
  const codeModes = new Set(["fix", "build", "refactor", "boss"]);
  const writtenModes = new Set(["explain", "architect"]);
  const dateFormat = new Intl.DateTimeFormat("de-DE", {day: "numeric", month: "short", timeZone: "UTC"});
  const tokens = /(#.*|\/\/.*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b(?:return|def|function|class|static|int|let|const|var|while|for|foreach|if|else|import|from|new|public|raise|in|of|as|pass|True|False|true|false|null|None)\b|\b\d+(?:\.\d+)?\b)/g;
  const drafts = new Map();
  let current = "overview";
  let learning = null;
  let library = null;
  let mission = null;
  let selectedRepo = "";
  let session = 0;
  let repoRequest = 0;
  let missionRequest = 0;
  let poll = null;
  let libraryLimit = 18;

  const formatDate = value => value ? dateFormat.format(new Date(value)) : "";
  const empty = text => node("p", text, "empty");
  const names = (type, key) => learning?.[type]?.[key] || key;
  const put = (id, text) => { $(id).textContent = text; };
  const preferredLanguage = () => Object.keys(learning.languages).reduce((first, language) =>
    learning.goals.weights[language] > learning.goals.weights[first] ? language : first, "python");

  function canStart(item) {
    return item.mode === "example" || item.level <= learning.paths[item.language].level;
  }

  function show(section) {
    current = section;
    for (const link of document.querySelectorAll("[data-learn-tab]")) {
      const active = link.dataset.learnTab === section;
      link.classList.toggle("active", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const key of sections) $("learn-" + key).hidden = key !== section;
    if (section === "explorer" || section === "goals") refreshLibrary().catch(showError);
  }

  function showError(error) {
    if (currentTab === "learning") notice(error.message, true);
  }

  function rowButton(title, detail, action) {
    const item = button("", action);
    item.className = "queue-item";
    const text = node("span");
    text.append(node("strong", title), node("small", detail));
    item.append(text);
    return item;
  }

  function stat(label, value, maximum, formatted = value + " / " + maximum) {
    const display = node("div", undefined, "learn-stat");
    const description = node("div");
    description.append(node("strong", label), node("span", formatted));
    const progress = node("progress");
    progress.max = maximum;
    progress.value = value;
    progress.setAttribute("aria-label", label);
    display.append(description, progress);
    return display;
  }

  function renderOverview() {
    const {progress, goals, daily, history} = learning;
    put("learn-level", "RPG-Level " + progress.level);
    put("learn-xp", progress.xp + " XP");
    const language = preferredLanguage();
    const path = learning.paths[language];
    put("learn-current-path", names("languages", language) + " · Stufe " + path.level + " · " + path.stages[path.level].title);
    put("learn-daily-copy", progress.today ? "Bestanden" : (path.level === 0 && !daily ? "Erster Schritt · Eine Variable ändern" : "Nächste passende Übung") + " · " + goals.duration + " Min. geplant");
    const boss = $("learn-start-boss");
    boss.disabled = !learning.curriculum.some(item => item.mode === "boss" && canStart(item) && goals.weights[item.language]);
    boss.title = boss.disabled ? "Bosskämpfe werden in späteren Kompetenzstufen freigeschaltet." : "";
    put("learn-start-daily", daily ? "Tagesmission öffnen" : "Tagesmission starten");
    put("learn-completed", progress.completed + " bestanden");
    $("learn-quests").replaceChildren(stat("Heute · Tagesmission", progress.today, 1),
      stat("Diese Woche · Missionen", Math.min(progress.week, 5), 5, progress.week >= 5 ? "Erfüllt" : progress.week + " / 5"));
    const chart = $("learn-chart");
    chart.replaceChildren();
    const maximum = Math.max(1, ...progress.days.map(day => day.xp));
    for (const day of progress.days) {
      const column = node("div", undefined, "learn-chart-day");
      const bar = node("progress");
      bar.value = day.xp;
      bar.max = maximum;
      bar.setAttribute("aria-label", formatDate(day.date) + " · " + day.xp + " XP");
      const track = node("div", undefined, "learn-chart-track");
      track.append(bar);
      const date = node("time", formatDate(day.date));
      date.dateTime = day.date;
      column.append(node("b", day.xp), track, date);
      chart.append(column);
    }
    $("learn-achievements").replaceChildren(...progress.achievements.map(item => {
      const entry = node("li", undefined, item.earned ? "earned" : "");
      entry.append(node("strong", item.label), node("span", item.earned ? "Erreicht" : item.goal, "muted"));
      return entry;
    }));
    $("learn-history").replaceChildren(...(history.length ? history.map(item => rowButton(item.title,
      [names("languages", item.language), names("modes", item.mode), formatDate(item.created),
        item.mode === "example" ? "Angesehen" : item.passed ? "Bestanden" : "Offen"].join(" · "), () => openMission(item.id))) :
      [empty("Deine begonnenen Missionen erscheinen hier.")]));
  }

  function renderPath() {
    const language = $("learn-path-language").value || preferredLanguage();
    const path = learning.paths[language];
    put("learn-path-summary", names("languages", language) + " · Kompetenzstufe " + path.level
      + " · " + path.passed + " / " + path.attempts + " Übungen bestanden");
    const verified = new Set(path.stages.flatMap(stage => stage.units).filter(unit => unit.verified).map(unit => unit.id));
    const transferable = new Set();
    for (const [other, result] of Object.entries(learning.paths)) {
      if (other !== language) {
        for (const unit of result.stages.flatMap(stage => stage.units)) {
          if (unit.verified && !verified.has(unit.id)) transferable.add(unit.label);
        }
      }
    }
    $("learn-transfer").hidden = !transferable.size;
    put("learn-transfer", transferable.size ? "Das kennst du aus einer anderen Sprache · " + [...transferable].slice(0, 4).join(", ") : "");
    $("learn-stages").replaceChildren(...path.stages.map(stage => {
      const item = node("li", undefined, stage.level === path.level ? "current" : "");
      const verifiedCount = stage.units.filter(unit => unit.verified).length;
      const heading = node("div", undefined, "learn-stage-heading");
      heading.append(node("strong", "Stufe " + stage.level + " · " + stage.title),
        node("span", stage.locked ? "Gesperrt" : verifiedCount + " / " + stage.units.length + " nachgewiesen", "muted"));
      item.append(heading);
      const units = node("ul");
      for (const unit of stage.units) {
        const row = node("li", unit.label + (unit.verified ? " · nachgewiesen" : ""), unit.verified ? "verified" : "");
        units.append(row);
      }
      item.append(units);
      if (stage.level === path.level && !path.complete) {
        item.append(button("Auf dieser Stufe üben", () => startMission({kind: "extra", language, stage: stage.level})));
      }
      return item;
    }));
  }

  function renderSkills() {
    const tree = $("learn-skill-grid");
    tree.replaceChildren();
    for (const [language, label] of Object.entries(learning.languages)) {
      const panel = node("section", undefined, "panel learn-skill-panel");
      panel.append(node("h2", label));
      const core = ["functions", "conditions", "loops", "collections", "testing", "architecture"];
      const observed = learning.skills.filter(skill => skill.language === language);
      const topics = new Set([...core, ...observed.map(skill => skill.topic)]);
      for (const topic of topics) {
        const skill = observed.find(item => item.topic === topic);
        const row = node("div", undefined, "learn-topic");
        row.append(stat(names("topics", topic), skill?.mastery || 0, 100, (skill?.mastery || 0) + " %"));
        if (skill) row.append(node("small", skill.due <= learning.day
          ? "Wiederholung fällig" : "Wiederholen am " + formatDate(skill.due), "muted"));
        panel.append(row);
      }
      tree.append(panel);
    }
  }

  function options(select, entries, placeholder) {
    const before = select.value;
    select.replaceChildren();
    if (placeholder) {
      const all = node("option", placeholder);
      all.value = "";
      select.append(all);
    }
    for (const [value, label] of entries) {
      const choice = node("option", label);
      choice.value = value;
      select.append(choice);
    }
    if ([...select.options].some(item => item.value === before)) select.value = before;
  }

  function filters(prefix) {
    for (const [field, source, label] of [["language", "languages", "Alle Sprachen"], ["topic", "topics", "Alle Themen"],
      ["mode", "modes", "Alle Modi"], ["difficulty", "difficulties", "Alle Stufen"]]) {
      options($("learn-" + prefix + "-" + field), Object.entries(learning[source]), label);
    }
  }

  function cards(missions, prefix, target) {
    const preferred = preferredLanguage();
    const list = missions.filter(item => ["language", "topic", "mode", "difficulty"].every(field => {
      const filter = $("learn-" + prefix + "-" + field).value;
      return !filter || String(item[field]) === filter;
    })).sort((a, b) => Number(canStart(b)) - Number(canStart(a))
      || Number(b.language === preferred) - Number(a.language === preferred) || a.level - b.level);
    const visible = prefix === "library" ? list.slice(0, libraryLimit) : list;
    if (prefix === "library") {
      put("learn-library-count", visible.length + " von " + list.length + " Übungen");
      $("learn-more").hidden = visible.length === list.length;
    }
    $(target).replaceChildren(...(list.length ? visible.map(item => {
      const unlocked = canStart(item);
      const control = rowButton(item.title,
        [names("languages", item.language), "Stufe " + item.level, names("modes", item.mode),
          unlocked ? item.minutes + " Min." : "Voraussetzungen im Lernpfad"].join(" · "),
        () => startMission({kind: item.mode === "boss" ? "boss" : "extra", key: item.key}));
      control.disabled = !unlocked;
      return control;
    }) : [empty("Keine passenden Missionen.")]));
  }

  function updateWeight() {
    const total = [...$("learn-weights").querySelectorAll("input")].reduce((sum, input) => sum + Number(input.value), 0);
    put("learn-weight-total", "Summe " + total + " / 100 %");
  }

  function choices(target, values, selected, field) {
    $(target).replaceChildren(...Object.entries(values).map(([value, label]) => {
      const wrapper = node("label", undefined, "checkbox");
      const input = node("input");
      input.type = "checkbox";
      input.value = value;
      input.name = field;
      input.checked = selected.includes(value);
      wrapper.append(input, document.createTextNode(label));
      return wrapper;
    }));
  }

  function renderGoals() {
    const form = $("learn-goals-form");
    const goals = learning.goals;
    if (!form.dataset.dirty) {
      $("learn-weights").replaceChildren(...Object.entries(learning.languages).map(([key, name]) => {
        const label = node("label", name + " (%)");
        const input = node("input");
        input.type = "number";
        input.name = key;
        input.min = 0;
        input.max = 100;
        input.required = true;
        input.value = goals.weights[key];
        label.append(input);
        return label;
      }));
      options($("learn-goal-difficulty"), [["0", "Adaptiv"], ...Object.entries(learning.difficulties)]);
      $("learn-goal-difficulty").value = goals.difficulty;
      $("learn-goal-duration").value = goals.duration;
      $("learn-goal-timezone").value = goals.timezone;
      choices("learn-goal-topics", learning.topics, goals.topics, "topics");
      choices("learn-goal-modes", Object.fromEntries(Object.entries(learning.modes).filter(([mode]) => codeModes.has(mode) || writtenModes.has(mode))),
        goals.modes, "modes");
    }
    const choicesBefore = [...form.querySelectorAll('input[name="repos"]:checked')].map(item => item.value);
    const repositoryChoices = Object.fromEntries((library?.repositories || []).filter(item => item.enabled)
      .map(item => [item.repo, item.name]));
    choices("learn-goal-repos", repositoryChoices,
      form.dataset.dirty && form.querySelector('input[name="repos"]') ? choicesBefore : goals.repos, "repos");
    if (!Object.keys(repositoryChoices).length) $("learn-goal-repos").append(empty("Aktiviere Lernquellen im GitHub Explorer."));
    updateWeight();
  }

  async function refresh() {
    const id = session;
    const data = await api("/api/learning");
    if (id !== session || currentTab !== "learning") return;
    learning = data;
    renderOverview();
    renderSkills();
    options($("learn-path-language"), Object.entries(learning.languages));
    renderPath();
    renderGoals();
    for (const prefix of ["library", "explorer"]) filters(prefix);
    cards(learning.curriculum, "library", "learn-library-list");
    if (library) renderRepositories();
  }

  async function refreshLibrary() {
    const id = ++repoRequest;
    const data = await api("/api/learning/repositories");
    if (id !== repoRequest || currentTab !== "learning" || !learning) return;
    library = data;
    renderGoals();
    renderRepositories();
    clearTimeout(poll);
    if (library.sync?.running && ["explorer", "goals"].includes(current)) {
      poll = setTimeout(() => refreshLibrary().catch(showError), 1700);
    }
  }

  function renderRepositories() {
    const query = $("learn-repo-search").value.toLowerCase().trim();
    put("learn-repos-status", library.sync?.running ? "Synchronisierung läuft …" :
      library.sync?.warning || library.warning || (library.connected ? "Mit GitHub verbunden" : "GitHub-Lesetoken unter Einstellungen"));
    $("learn-sync").disabled = Boolean(library.sync?.running);
    const rows = library.repositories.filter(item => item.name.toLowerCase().includes(query));
    $("learn-repo-list").replaceChildren(...(rows.length ? rows.map(item => {
      const row = rowButton(item.name, [item.enabled ? "Lernquelle aktiv" : "Lernquelle inaktiv", item.private ? "Privat" : "Öffentlich"].join(" · "), () => {
        selectedRepo = item.repo;
        renderRepositories();
      });
      row.setAttribute("aria-pressed", String(item.repo === selectedRepo));
      return row;
    }) : [empty("Keine passenden Repositories.")]));
    const repo = library.repositories.find(item => item.repo === selectedRepo);
    put("learn-repo-title", repo?.name || "Repository auswählen");
    put("learn-repo-description", repo?.description || "");
    put("learn-repo-details", repo ? [repo.languages?.map(key => names("languages", key)).join(", "), repo.technologies?.join(", "),
      repo.difficulty && names("difficulties", repo.difficulty), repo.updated && "Aktualisiert am " + formatDate(repo.updated),
      repo.synced && "Synchronisiert am " + formatDate(repo.synced), repo.error].filter(Boolean).join(" · ") : "");
    const toggle = $("learn-toggle-repo");
    toggle.hidden = !repo;
    toggle.textContent = repo?.enabled ? "Deaktivieren" : "Als Lernquelle aktivieren";
    const progress = $("learn-repo-progress");
    progress.replaceChildren();
    $("learn-repo-architecture").hidden = !repo?.components?.length;
    if (repo?.components?.length) {
      const studies = learning.repositories.filter(item => item.repo === repo.repo);
      const started = studies.reduce((sum, row) => sum + row.started, 0);
      const passed = studies.reduce((sum, row) => sum + row.passed, 0);
      const understood = studies.filter(item => item.passed).map(item => names("topics", item.topic));
      const open = (repo.topics || []).filter(key => !studies.some(item => item.topic === key && item.passed));
      progress.append(stat("Repository-Fortschritt", passed, Math.max(1, started), passed + " / " + started + " Missionen"));
      if (understood.length) progress.append(node("p", "Bearbeitet · " + understood.join(", "), "muted learn-repo-gap"));
      if (open.length) progress.append(node("p", "Offen · " + open.map(key => names("topics", key)).join(", "), "muted learn-repo-gap"));
      if (repo.truncated) progress.append(node("p", "GitHub hat für dieses große Repository nur einen Teil der Struktur geliefert.", "muted learn-repo-gap"));
      const structure = node("ul", undefined, "learn-criteria");
      for (const component of repo.component_details || []) {
        structure.append(node("li", component.name + " · " + component.files + " Dateien"
          + (component.difficulty ? " · " + names("difficulties", component.difficulty) : "")));
      }
      $("learn-repo-components").replaceChildren(structure, node("pre", repo.paths.join("\n")));
    } else $("learn-repo-components").replaceChildren();
    const missions = library.missions.filter(item => item.source.repo === repo?.repo);
    $("learn-explorer-filters").hidden = !missions.length;
    if (repo) cards(missions, "explorer", "learn-repo-missions");
    else $("learn-repo-missions").replaceChildren();
  }

  async function startMission(config) {
    const id = session;
    const result = await api("/api/learning/missions", config);
    if (id !== session) return;
    await openMission(result.id);
    await refresh();
  }

  function highlightedCode(code) {
    const output = document.createDocumentFragment();
    let cursor = 0;
    for (const token of code.matchAll(tokens)) {
      output.append(document.createTextNode(code.slice(cursor, token.index)));
      const character = token[0][0];
      const kind = character === "#" || token[0].startsWith("//") ? "comment" :
        character === '"' || character === "'" ? "string" : /[0-9]/.test(character) ? "number" : "key";
      output.append(node("span", token[0], "learn-token-" + kind));
      cursor = token.index + token[0].length;
    }
    output.append(document.createTextNode(code.slice(cursor)));
    return output;
  }

  function renderHighlight() {
    const code = $("learn-code").value;
    $("learn-highlight").replaceChildren(highlightedCode(code + "\n"));
    put("learn-lines", code.split("\n").map((_, index) => index + 1).join("\n"));
    syncEditorScroll();
  }

  function syncEditorScroll() {
    const editor = $("learn-code");
    $("learn-highlight").scrollTop = editor.scrollTop;
    $("learn-highlight").scrollLeft = editor.scrollLeft;
    $("learn-lines").scrollTop = editor.scrollTop;
  }

  function saveDraft() {
    if (mission) drafts.set(mission.id, $(codeModes.has(mission.mode) ? "learn-code" : "learn-writing").value);
  }

  async function openMission(id) {
    const request = ++missionRequest;
    const data = await api("/api/learning/missions/" + id);
    if (request !== missionRequest || currentTab !== "learning") return;
    saveDraft();
    mission = data;
    show("practice");
    $("learn-library").hidden = true;
    $("learn-workspace").hidden = false;
    put("learn-mission-title", mission.title);
    put("learn-mission-meta", [names("languages", mission.language), "Stufe " + mission.level, names("modes", mission.mode),
      mission.independent ? "Selbstständig" : "", mission.minutes + " Min."].filter(Boolean).join(" · "));
    put("learn-mission-prompt", mission.prompt);
    const link = $("learn-mission-source");
    link.hidden = !mission.source;
    if (mission.source) {
      const {repo, commit, path} = mission.source;
      const encode = value => value.split("/").map(encodeURIComponent).join("/");
      link.href = "https://github.com/" + encode(repo) + "/blob/" + encodeURIComponent(commit) + "/" + encode(path);
      link.textContent = repo + " · " + path + " · " + commit.slice(0, 7);
    } else link.removeAttribute("href");
    const coding = codeModes.has(mission.mode);
    const writing = writtenModes.has(mission.mode);
    const sample = coding ? mission.example : mission.starter;
    $("learn-example").hidden = !sample;
    $("learn-sample").replaceChildren(highlightedCode(sample || ""));
    put("learn-explanation", mission.independent ? "" : mission.explanation || "");
    $("learn-explanation").hidden = mission.independent || !mission.explanation;
    $("learn-change-title").hidden = !coding && !writing;
    put("learn-change-title", writing ? "Deine Erklärung" : "Deine Änderung");
    $("learn-practice-example").hidden = !mission.practice_key;
    $("learn-answer-form").hidden = $("learn-mentor").hidden = !coding && !writing;
    $("learn-code-field").hidden = !coding;
    $("learn-writing-field").hidden = !writing;
    $("learn-compare").hidden = !coding;
    $("learn-diff").hidden = true;
    put("learn-compare", "Änderungen zeigen");
    const criteria = $("learn-criteria");
    criteria.replaceChildren(...mission.criteria.map(item => node("li", item)));
    criteria.hidden = !mission.criteria.length;
    const files = Object.entries(mission.files || {});
    $("learn-files").hidden = !files.length;
    $("learn-files").open = false;
    $("learn-file-list").replaceChildren(...files.flatMap(([filename, file]) =>
      [node("strong", filename), node("pre", file, "learn-sample")]));
    options($("learn-mission-language"), Object.entries(learning?.languages || {}));
    $("learn-mission-language").value = mission.language;
    $("learn-language-switch").hidden = Boolean(mission.source);
    const draft = drafts.get(mission.id);
    $("learn-code").value = coding ? draft ?? mission.starter : "";
    $("learn-writing").value = writing ? draft || "" : "";
    put("learn-submit", writing ? "Erklärung prüfen" : "Code testen");
    $("learn-submit").disabled = Boolean(mission.passed);
    $("learn-hint-code").hidden = true;
    $("learn-mentor-feedback").replaceChildren(...(mission.help_level >= 3
      ? [node("li", "Du kannst danach eine ähnliche Aufgabe selbstständig lösen.")] : []));
    for (const control of document.querySelectorAll("[data-learn-hint]")) {
      control.setAttribute("aria-pressed", String(control.dataset.learnHint === "0"));
      control.hidden = control.dataset.learnHint === "4" && !mission.has_solution;
    }
    $("learn-adaptive-hint").hidden = !coding;
    $("learn-result").hidden = true;
    if (mission.result) renderResult(mission.result);
    renderHighlight();
    $("learn-mission-title").focus();
  }

  function renderResult(result) {
    const target = $("learn-result");
    const details = result.total ? result.passed_tests + " / " + result.total + " Tests" : result.score + " / 100 Punkte";
    put("learn-result-title", (result.passed ? "Bestanden" : "Noch nicht bestanden") + " · " + details
      + (result.earned ? " · +" + result.earned + " XP" : ""));
    $("learn-result-feedback").replaceChildren(...result.feedback.map(line => node("li", line)));
    const criteria = $("learn-result-criteria");
    criteria.replaceChildren(...(result.criteria || []).map(item =>
      node("li", (item.met ? "Erfüllt · " : "Noch offen · ") + item.label)));
    criteria.hidden = !result.criteria?.length;
    put("learn-followup-question", result.question || "");
    $("learn-followup-question").hidden = !result.question;
    const next = $("learn-followup");
    next.dataset.key = result.followup || "";
    next.hidden = !result.followup;
    next.textContent = result.passed ? "Ähnliche Aufgabe selbst lösen" : "Kleinere Zwischenaufgabe öffnen";
    $("learn-output-wrapper").hidden = !result.output;
    put("learn-output", result.output || "");
    target.classList.toggle("passed", Boolean(result.passed));
    target.classList.remove("reward");
    target.hidden = false;
    if (result.earned) requestAnimationFrame(() => target.classList.add("reward"));
  }

  async function hint(config) {
    if (!mission) return;
    const id = mission.id;
    const result = await api("/api/learning/mentor", {id, ...config});
    if (mission?.id !== id) return;
    $("learn-mentor-feedback").replaceChildren(...result.feedback.map(line => node("li", line)));
    $("learn-hint-code").hidden = !result.code;
    $("learn-hint-code").replaceChildren(highlightedCode(result.code || ""));
    if (result.level !== undefined) {
      for (const control of document.querySelectorAll("[data-learn-hint]")) {
        control.setAttribute("aria-pressed", String(Number(control.dataset.learnHint) === result.level));
      }
    }
  }

  function compareCode() {
    const before = mission.starter.split("\n");
    const after = $("learn-code").value.split("\n");
    let start = 0;
    let end = 0;
    while (start < Math.min(before.length, after.length) && before[start] === after[start]) start += 1;
    while (end < Math.min(before.length, after.length) - start && before.at(-1 - end) === after.at(-1 - end)) end += 1;
    const changes = $("learn-diff");
    changes.replaceChildren();
    const rows = [
      ...before.slice(start, before.length - end).map(line => ["– ", line, "learn-removed"]),
      ...after.slice(start, after.length - end).map(line => ["+ ", line, "learn-added"]),
    ];
    if (!rows.length) changes.textContent = "Der Code entspricht der Vorlage.";
    for (const [prefix, line, style] of rows) changes.append(node("span", prefix + line + "\n", style));
  }

  for (const button of document.querySelectorAll("[data-learn-tab]")) {
    button.addEventListener("click", () => show(button.dataset.learnTab));
  }
  for (const kind of ["daily", "extra", "boss"]) {
    $("learn-start-" + kind).addEventListener("click", async event => {
      const control = event.currentTarget;
      control.disabled = true;
      try { await startMission({kind}); }
      catch (error) { showError(error); }
      finally { control.disabled = false; }
    });
  }
  for (const field of ["language", "topic", "mode", "difficulty"]) {
    $("learn-library-" + field).addEventListener("change", () => {
      libraryLimit = 18;
      cards(learning.curriculum, "library", "learn-library-list");
    });
    $("learn-explorer-" + field).addEventListener("change", renderRepositories);
  }
  $("learn-path-language").addEventListener("change", renderPath);
  $("learn-more").addEventListener("click", () => {
    libraryLimit += 18;
    cards(learning.curriculum, "library", "learn-library-list");
  });
  $("learn-followup").addEventListener("click", event => startMission({kind: "extra", key: event.currentTarget.dataset.key})
    .catch(showError));
  $("learn-compare").addEventListener("click", () => {
    const diff = $("learn-diff");
    diff.hidden = !diff.hidden;
    put("learn-compare", diff.hidden ? "Änderungen zeigen" : "Änderungen ausblenden");
    if (!diff.hidden) compareCode();
  });
  $("learn-close-mission").addEventListener("click", () => {
    saveDraft();
    mission = null;
    $("learn-workspace").hidden = true;
    $("learn-library").hidden = false;
  });
  $("learn-practice-example").addEventListener("click", async event => {
    const control = event.currentTarget;
    control.disabled = true;
    try { await startMission({kind: "extra", key: mission.practice_key}); }
    catch (error) { showError(error); }
    finally { control.disabled = false; }
  });
  $("learn-mission-language").addEventListener("change", event => {
    const language = event.currentTarget.value;
    const mode = mission.mode;
    startMission({kind: mode === "boss" ? "boss" : "extra", language, mode}).catch(error => {
      $("learn-mission-language").value = mission.language;
      showError(error);
    });
  });
  $("learn-code").addEventListener("input", () => {
    renderHighlight();
    if (!$("learn-diff").hidden) compareCode();
  });
  $("learn-code").addEventListener("scroll", syncEditorScroll);
  $("learn-code").addEventListener("keydown", event => {
    const input = event.currentTarget;
    if (event.key !== "Enter" || event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    const currentLine = input.value.slice(0, input.selectionStart).split("\n").at(-1);
    const indent = currentLine.match(/^\s*/)[0] + (/[:{]\s*$/.test(currentLine) ? "    " : "");
    event.preventDefault();
    input.setRangeText("\n" + indent, input.selectionStart, input.selectionEnd, "end");
    renderHighlight();
  });
  $("learn-answer-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!mission || (!codeModes.has(mission.mode) && !writtenModes.has(mission.mode))) return;
    const id = mission.id;
    const writing = writtenModes.has(mission.mode);
    const control = $("learn-submit");
    control.disabled = true;
    control.textContent = "Prüfung läuft …";
    try {
      const result = await api("/api/learning/submit", {id, answer: $(writing ? "learn-writing" : "learn-code").value});
      if (mission?.id === id) {
        mission.passed = result.passed;
        renderResult(result);
      }
      await refresh();
    } catch (error) { showError(error); }
    finally {
      control.textContent = writtenModes.has(mission?.mode) ? "Erklärung prüfen" : "Code testen";
      control.disabled = Boolean(mission?.passed);
    }
  });
  for (const control of document.querySelectorAll("[data-learn-hint]")) {
    control.addEventListener("click", () => hint({level: Number(control.dataset.learnHint)}).catch(showError));
  }
  $("learn-adaptive-hint").addEventListener("click", async event => {
    const control = event.currentTarget;
    control.disabled = true;
    try {
      const editor = $("learn-code");
      const start = editor.value.lastIndexOf("\n", Math.max(0, editor.selectionStart - 1)) + 1;
      const line = editor.value.slice(start).split("\n", 1)[0].slice(0, 300);
      await hint({adaptive: true, draft: editor.value.slice(0, 2400), line});
    }
    catch (error) { showError(error); }
    finally { control.disabled = false; }
  });
  $("learn-repo-search").addEventListener("input", () => { if (library) renderRepositories(); });
  $("learn-sync").addEventListener("click", async event => {
    const control = event.currentTarget;
    control.disabled = true;
    try {
      await api("/api/learning/sync", {});
      await refreshLibrary();
    } catch (error) { control.disabled = false; showError(error); }
  });
  $("learn-toggle-repo").addEventListener("click", async event => {
    const repo = library?.repositories.find(item => item.repo === selectedRepo);
    if (!repo) return;
    const authorizePrivate = repo.private && !repo.enabled;
    if (authorizePrivate && !window.confirm("„" + repo.name + "“ als private Lernquelle freigeben?")) return;
    const control = event.currentTarget;
    control.disabled = true;
    try {
      await api("/api/learning/repositories", {repo: repo.repo, enabled: !repo.enabled, authorize_private: authorizePrivate});
      await refreshLibrary();
    } catch (error) { showError(error); }
    finally { control.disabled = false; }
  });
  $("learn-goals-form").addEventListener("input", event => {
    event.currentTarget.dataset.dirty = "1";
    updateWeight();
  });
  $("learn-goals-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const weights = Object.fromEntries(Object.keys(learning.languages).map(language => [language, Number(data.get(language))]));
    try {
      await api("/api/learning/goals", {weights, topics: data.getAll("topics"), modes: data.getAll("modes"),
        repos: data.getAll("repos"), timezone: $("learn-goal-timezone").value, duration: Number($("learn-goal-duration").value),
        difficulty: Number($("learn-goal-difficulty").value)});
      delete form.dataset.dirty;
      notice("Lernziele gespeichert.");
      await refresh();
    } catch (error) { showError(error); }
  });
  document.addEventListener("eva-tab", event => {
    if (event.detail === "learning") refresh().then(() => show(current)).catch(showError);
    else clearTimeout(poll);
  });
  document.addEventListener("eva-logout", () => {
    session += 1;
    repoRequest += 1;
    missionRequest += 1;
    clearTimeout(poll);
    learning = library = mission = null;
    selectedRepo = "";
    drafts.clear();
    delete $("learn-goals-form").dataset.dirty;
    $("learn-workspace").hidden = true;
    $("learn-library").hidden = false;
    $("learn-code").value = "";
    $("learn-writing").value = "";
    for (const id of ["learn-sample", "learn-highlight", "learn-mentor-feedback", "learn-result-feedback",
      "learn-output", "learn-repo-list", "learn-repo-components", "learn-repo-missions", "learn-history"]) $(id).replaceChildren();
    show("overview");
  });
})();

import { crawlOptions, fetchRuns, managePreset, startCrawl } from "./api.js";
import { openDialog } from "./dialog.js";
import { bindForm, checkboxes, setNumberRules } from "./form.js";
import { bindSelect } from "./select.js";

function bindSeeds(form, items, file) {
  const { seeds } = form.elements;
  const expand = form.elements["expand-seeds"];
  const platforms = form.querySelector("#search-platforms");
  const choose = form.querySelector("#choose-seeds");
  const name = form.querySelector("#seed-name");
  checkboxes(platforms.querySelector(".check-row"), "platform", items);

  function update() {
    const selected = file.files[0];
    seeds.hidden = seeds.disabled = !!selected;
    name.hidden = !selected;
    name.textContent = selected?.name ?? "";
    choose.textContent = selected ? "remove file" : "choose JSON file";
    platforms.hidden = !expand.checked || !!selected || !!seeds.value.trim();
    for (const input of platforms.querySelectorAll("input")) input.disabled = platforms.hidden;
  }

  choose.onclick = () => {
    if (!file.files.length) return file.click();
    file.value = "";
    update();
  };
  file.onchange = seeds.oninput = expand.onchange = update;
  return update;
}

function buildOptions(form, defaults) {
  const selects = new Map();
  for (const [name, field] of Object.entries(defaults.limits)) {
    setNumberRules(form.elements[name], field);
  }
  for (const [name, values] of Object.entries(defaults.choices)) {
    const select = form.elements[name];
    for (const value of values) select.add(new Option(value, value));
    selects.set(select, bindSelect(select));
  }
  return selects;
}

function bindCrawlForm(form, defaults) {
  const selects = buildOptions(form, defaults);
  const seedFile = form.querySelector("#seed-file");
  const updateSeeds = bindSeeds(form, defaults.platforms, seedFile);
  const { draining } = form.elements;
  const pages = form.elements["page-budget"];
  let presetUnlimited = false;
  let lastPageLimit;
  const sessions = form.querySelector("#preset-sessions");
  const sessionList = form.querySelector("#crawl-sessions");

  const saving = form.querySelector("#preset-saving");
  const save = form.elements["save-preset"];

  function syncSaving() {
    save.hidden = save.disabled = form.elements.saving.value !== "new";
  }

  function clearSaving() {
    save.value = "";
    form.elements.saving.value = "none";
    syncSaving();
  }

  saving.onchange = syncSaving;

  function listSessions(items) {
    const saved = Object.entries(items)
      .filter(([, session]) => session.exists)
      .map(([name, session]) => [name, session.label]);
    checkboxes(sessionList, "session", Object.fromEntries(saved));
  }

  function updateSessions() {
    sessionList.hidden = sessions.checked;
  }

  function updateBudget() {
    pages.disabled = draining.checked;
    if (!draining.checked && pages.valueAsNumber === 0) pages.value = lastPageLimit;
  }

  sessions.onchange = updateSessions;
  draining.onchange = updateBudget;
  pages.oninput = () => {
    if (pages.valueAsNumber === 0) {
      draining.checked = true;
      updateBudget();
    } else if (pages.valueAsNumber > 0 && pages.validity.valid) {
      lastPageLimit = pages.value;
    }
  };

  function fill(values, presetName = "") {
    seedFile.value = "";
    for (const input of form.querySelectorAll("[name]")) {
      if (input.name === "preset" || input.type === "radio") continue;
      const value = values[input.name];
      if (input.type === "checkbox") {
        input.checked = Array.isArray(value) ? value.includes(input.value) : !!value;
      } else {
        input.value = value ?? "";
        if (input.type === "number") {
          input.placeholder = value ?? defaults.limits[input.name].default;
        }
        selects.get(input)?.();
      }
    }
    saving.querySelector('[value="update"]').closest("label").hidden = !presetName;
    form.querySelector("#update-name").textContent = presetName;
    clearSaving();
    const paths = values.session ?? [];
    sessions.checked = paths.length > 0;
    sessions.closest("label").hidden = !sessions.checked;
    sessions.nextElementSibling.textContent = "use preset sessions · " + paths.join(", ");
    presetUnlimited = values["page-budget"] === 0;
    draining.checked = presetUnlimited;
    lastPageLimit = values["page-budget"] || defaults.limits["page-budget"].default;
    pages.placeholder = lastPageLimit;
    updateSessions();
    updateBudget();
    updateSeeds();
  }

  function reset() {
    fill({ ...defaults.switches, ...defaults.choice_defaults });
  }

  function refreshDefaults(next) {
    for (const [select, sync] of selects) {
      if (!form.elements.preset.value && select.value === defaults.choice_defaults[select.name]) {
        select.value = next.choice_defaults[select.name];
        sync();
      }
    }
    defaults = next;
    listSessions(next.sessions);
  }

  async function read(data = new FormData(form)) {
    const options = Object.fromEntries(data);
    // Omitting a cleared limit would restore an unlimited preset.
    if (presetUnlimited && options["page-budget"] === "") {
      options["page-budget"] = String(defaults.limits["page-budget"].default);
    }
    if (!options.preset) {
      for (const [name, value] of Object.entries(defaults.choice_defaults)) {
        if (options[name] === value) delete options[name];
      }
    }
    if (options.saving === "update") options["update-preset"] = "on";
    delete options.saving;
    for (const name of Object.keys(defaults.switches)) {
      options[name] = data.has(name) ? "on" : "off";
    }
    for (const name of ["session", "platform"]) options[name] = data.getAll(name);
    if (sessions.checked) delete options.session;
    const file = seedFile.files[0];
    if (file) {
      if (file.size > 1024 * 1024) throw new Error("Choose a JSON file up to 1 MB.");
      try {
        options["seed-file"] = JSON.parse(await file.text());
      } catch {
        throw new Error("Could not read the seed file. Choose a valid JSON file.");
      }
    } else if (options.preset && options.seeds.includes(",")) {
      // A URL loaded from a JSON seed file can itself contain commas.
      options["seed-file"] = options.seeds.split("\n").map(url => url.trim()).filter(Boolean);
      delete options.seeds;
    }
    return options;
  }

  listSessions(defaults.sessions);
  reset();
  return { fill, reset, read, refreshDefaults, clearSaving };
}

const PRESET_PAGE_SIZE = 20;
const MORE_PRESETS = ":more"; // Colons cannot occur in preset names.

function bindPresetList(manager, load, remove) {
  const list = manager.querySelector("#saved-presets");
  const search = manager.querySelector("#find-preset");
  const pages = manager.querySelector("#preset-pages");
  const [prev, next] = pages.querySelectorAll("button");
  let names = [];
  let matches = [];
  let start = 0;

  function button(label, value, action) {
    const control = document.createElement("button");
    control.type = "button";
    control.className = "text-button";
    control.textContent = label === "load" ? value : label;
    control.setAttribute("aria-label", label + " " + value);
    control.onclick = () => action(value);
    return control;
  }

  function render() {
    const page = matches.slice(start, start + PRESET_PAGE_SIZE);
    list.replaceChildren(...page.map(value => {
      const row = document.createElement("li");
      row.append(button("load", value, load), button("delete", value, remove));
      return row;
    }));
    list.scrollTop = 0;
    manager.querySelector("#preset-empty").textContent = page.length ? "" :
      names.length ? "No matching presets." : "No saved presets yet.";
    pages.hidden = matches.length <= PRESET_PAGE_SIZE;
    prev.disabled = start === 0;
    next.disabled = start + page.length >= matches.length;
    pages.querySelector("span").textContent = (start + 1) + "–" + (start + page.length) + " of " + matches.length;
  }

  function filter() {
    const query = search.value.trim().toLowerCase();
    matches = query ? names.filter(name => name.toLowerCase().includes(query)) : names;
    if (start >= matches.length) start = Math.max(0, start - PRESET_PAGE_SIZE);
    render();
  }

  prev.onclick = () => { start -= PRESET_PAGE_SIZE; render(); };
  next.onclick = () => { start += PRESET_PAGE_SIZE; render(); };
  search.oninput = () => { start = 0; filter(); };
  return (items, reset) => {
    names = items;
    search.hidden = names.length <= PRESET_PAGE_SIZE;
    if (reset || search.hidden) {
      search.value = "";
      start = 0;
    }
    filter();
  };
}

function bindPresets(form, crawl, names, request) {
  const { preset } = form.elements;
  const dialog = document.querySelector("#preset-dialog");
  const manager = dialog.querySelector("#preset-manager");
  const showList = bindPresetList(manager, loadPreset, deletePreset);
  const task = manager.querySelector("#preset-task");
  const name = manager.querySelector("#task-preset-name");
  const save = manager.querySelector("#save-task-preset");
  const fields = form.querySelector("fieldset");
  const submit = form.querySelector('[type="submit"]');
  const sync = bindSelect(preset);
  bindSelect(task);
  let current = "";

  function list(items) {
    names = items;
    const choices = names.slice(0, PRESET_PAGE_SIZE);
    if (current && !choices.includes(current)) choices.unshift(current);
    preset.replaceChildren(new Option("no preset", ""), ...choices.map(value => new Option(value, value)));
    if (current && !names.includes(current)) preset.options[1].text = current + " (missing)";
    if (names.length > PRESET_PAGE_SIZE) preset.add(new Option("find more presets…", MORE_PRESETS));
    preset.value = current;
    sync();
    if (dialog.open) showList(names, false);
  }

  function select(name, values) {
    if (name) crawl.fill(values, name);
    else crawl.reset();
    current = name;
    list(names);
  }

  async function run(action) {
    const status = dialog.open ? manager.querySelector('[role="status"]') : form.querySelector("#preset-status");
    fields.disabled = submit.disabled = true;
    manager.inert = true;
    status.classList.remove("error");
    status.textContent = "loading…";
    try {
      await action();
      status.textContent = "";
    } catch (error) {
      preset.value = current;
      sync();
      status.classList.add("error");
      status.textContent = error.message;
    } finally {
      manager.inert = false;
      fields.disabled = submit.disabled = false;
    }
  }

  function loadPreset(value) {
    return run(async () => {
      select(value, value ? await request("load", value) : null);
      if (dialog.open) dialog.close();
    });
  }

  preset.onchange = () => {
    if (preset.value !== MORE_PRESETS) return loadPreset(preset.value);
    preset.value = current;
    sync();
    openManager();
  };

  function deletePreset(value) {
    if (!confirm('Delete preset "' + value + '"? Existing runs will be kept.')) return;
    run(async () => {
      const result = await request("delete", value);
      names = result.presets;
      if (current === value) select("");
      else list(names);
    });
  }

  async function openManager() {
    showList(names, true);
    manager.querySelector('[role="status"]').textContent = "";
    name.value = "";
    save.disabled = true;
    task.replaceChildren(new Option("loading…", ""));
    openDialog(dialog);
    try {
      const runs = await fetchRuns();
      task.replaceChildren(new Option(runs.length ? "choose a run" : "no runs yet", ""),
        ...runs.map(run => new Option(run.run + " · " + run.prompt.slice(0, 80), run.task_id)));
    } catch (error) {
      task.replaceChildren(new Option(error.message, ""));
    }
  }
  form.querySelector("#manage-presets").onclick = openManager;
  task.onchange = () => { save.disabled = !task.value; };
  manager.querySelector("form").onsubmit = event => {
    event.preventDefault();
    if (!task.value) return;
    run(async () => {
      const selected = name.value.trim();
      const result = await request("save", selected, task.value);
      names = result.presets;
      select(selected, result.form);
      dialog.close();
    });
  };
  list(names);
  return list;
}

async function loadOptions() {
  const result = await crawlOptions();
  if (!result.data.choice_defaults) {
    throw new Error("Restart the dashboard and refresh this page to load crawl defaults.");
  }
  return result;
}

export function initCrawl() {
  return bindForm("#new-crawl", async (form, fields, message) => {
    let { token, data: initial } = await loadOptions();
    const crawl = bindCrawlForm(form, initial);
    const list = bindPresets(form, crawl, initial.presets, (...args) => managePreset(token, ...args));
    message("");
    form.addEventListener("revisit", () => {
      loadOptions().then(result => {
        token = result.token;
        crawl.refreshDefaults(result.data);
        list(result.data.presets);
      }).catch(error => message(error.message, true));
    });
    return async data => {
      const options = await crawl.read(data);
      message("starting crawl…");
      await startCrawl(token, options);
      crawl.clearSaving();
      message("");
      location.hash = "#/jobs";
    };
  });
}

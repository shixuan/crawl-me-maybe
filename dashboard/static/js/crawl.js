import { crawlOptions, fetchRuns, managePreset, startCrawl } from "./api.js";
import { bindForm } from "./form.js";
import { bindSelect } from "./select.js";

function checkboxes(container, name, items) {
  const selected = new Set([...container.querySelectorAll(":checked")].map(input => input.value));
  container.replaceChildren();
  for (const [value, text] of Object.entries(items)) {
    const label = document.createElement("label");
    label.className = "check";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = name;
    input.value = value;
    input.checked = selected.has(value);
    label.append(input, text);
    container.append(label);
  }
}

function bindSeeds(form, items) {
  const { seeds } = form.elements;
  const expand = form.elements["expand-seeds"];
  const platforms = form.querySelector("#search-platforms");
  const file = form.querySelector("#seed-file");
  const choose = form.querySelector("#choose-seeds");
  const name = form.querySelector("#seed-name");
  checkboxes(platforms.querySelector(".check-row"), "platform", items);

  function update() {
    const selected = file.files[0];
    seeds.hidden = seeds.disabled = !!selected;
    name.hidden = !selected;
    name.textContent = selected?.name ?? "";
    choose.textContent = selected ? "Remove file" : "Choose JSON file";
    platforms.hidden = !expand.checked || !!selected || !!seeds.value.trim();
    for (const input of platforms.querySelectorAll("input")) input.disabled = platforms.hidden;
  }

  choose.onclick = () => {
    if (!file.files.length) return file.click();
    file.value = "";
    update();
  };
  file.onchange = seeds.oninput = expand.onchange = update;
  update();
}

function buildOptions(form, options) {
  const limits = form.querySelector("#crawl-limits");
  for (const [name, field] of Object.entries(options.limits)) {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "number";
    input.min = "0";
    input.name = name;
    input.placeholder = field.default;
    label.append(field.label, input);
    limits.append(label);
  }
  form.elements["analyzer-max-chars"].placeholder = options.analyzer_chars;
  for (const [name, values] of Object.entries(options.choices)) {
    const select = form.elements[name];
    select.add(new Option("Default", ""));
    for (const value of values) select.add(new Option(value, value));
    bindSelect(select);
  }
  for (const [name, checked] of Object.entries(options.switches)) {
    form.elements[name].checked = checked;
  }
  bindSeeds(form, options.platforms);
  const { draining } = form.elements;
  draining.onchange = () => {
    form.elements["page-budget"].disabled = draining.checked;
  };
  draining.onchange();
}

function bindPresets(form, defaults, request) {
  const { preset, draining } = form.elements;
  const remove = form.querySelector("#delete-preset");
  const fromRun = form.querySelector("#from-run");
  const task = form.querySelector("#preset-task");
  const name = form.querySelector("#task-preset-name");
  const sessions = form.querySelector("#preset-sessions");
  const status = form.querySelector("#preset-status");
  const fields = form.querySelector("fieldset");
  const submit = form.querySelector('[type="submit"]');
  const sync = bindSelect(preset);
  bindSelect(task);
  let current = "";

  function list(names) {
    preset.replaceChildren(new Option("No preset", ""), ...names.map(value => new Option(value, value)));
    if (current && !names.includes(current)) preset.add(new Option(current + " (missing)", current));
    preset.value = current;
    sync();
  }

  sessions.onchange = () => {
    form.querySelector("#crawl-sessions").hidden = sessions.checked;
  };

  function fill(selected, values) {
    current = selected;
    preset.value = current;
    sync();
    remove.hidden = !selected;
    form.querySelector("#seed-file").value = "";
    for (const input of form.querySelectorAll("[name]")) {
      if (input.name === "preset") continue;
      const value = values[input.name];
      if (input.type === "checkbox") {
        input.checked = Array.isArray(value) ? value.includes(input.value) : !!value;
      } else {
        input.value = value ?? "";
        if (input.type === "number") {
          input.placeholder = value ?? defaults.limits[input.name]?.default ?? defaults.analyzer_chars;
        }
        if (input.tagName === "SELECT") {
          input.options[0].text = selected ? "Use preset" : "Default";
          input.dispatchEvent(new Event("change"));
        }
      }
    }
    const paths = values.session ?? [];
    sessions.checked = paths.length > 0;
    sessions.closest("label").hidden = !sessions.checked;
    sessions.nextElementSibling.textContent = "Use preset sessions · " + paths.join(", ");
    sessions.onchange();
    draining.checked = values["page-budget"] === 0;
    draining.onchange();
    form.elements["expand-seeds"].onchange();
  }

  async function run(action) {
    fields.disabled = submit.disabled = true;
    status.classList.remove("error");
    status.textContent = "Loading…";
    try {
      await action();
      status.textContent = "";
    } catch (error) {
      preset.value = current;
      sync();
      status.classList.add("error");
      status.textContent = error.message;
    } finally {
      fields.disabled = submit.disabled = false;
    }
  }

  preset.onchange = () => run(async () => {
    const selected = preset.value;
    fill(selected, selected ? await request("load", selected) : defaults.switches);
  });
  remove.onclick = () => {
    if (!confirm('Delete preset "' + current + '"? Existing runs will be kept.')) return;
    run(async () => {
      const result = await request("delete", current);
      fill("", defaults.switches);
      list(result.presets);
    });
  };
  fromRun.ontoggle = async () => {
    if (!fromRun.open) return;
    task.replaceChildren(new Option("Loading…", ""));
    try {
      const runs = await fetchRuns();
      task.replaceChildren(new Option(runs.length ? "Choose a run" : "No runs yet", ""),
        ...runs.map(run => new Option(run.run + " · " + run.prompt.slice(0, 80), run.task_id)));
    } catch (error) {
      task.replaceChildren(new Option(error.message, ""));
    }
  };
  const save = form.querySelector("#save-task-preset");
  name.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      save.click();
    }
  };
  save.onclick = () => run(async () => {
    const selected = name.value.trim();
    const result = await request("save", selected, task.value);
    list(result.presets);
    fill(selected, result.form);
    name.value = "";
    fromRun.open = false;
  });
  list(defaults.presets);
  return list;
}

export function initCrawl() {
  return bindForm("#new-crawl", async (form, fields, message) => {
    let token;
    async function refresh() {
      const result = await crawlOptions();
      token = result.token;
      const saved = Object.entries(result.data.sessions)
        .filter(([, session]) => session.exists)
        .map(([name, session]) => [name, session.label]);
      checkboxes(form.querySelector("#crawl-sessions"), "session", Object.fromEntries(saved));
      return result.data;
    }
    const initial = await refresh();
    buildOptions(form, initial);
    const list = bindPresets(form, initial, (...args) => managePreset(token, ...args));
    message("");
    form.addEventListener("revisit", () => {
      refresh().then(data => list(data.presets)).catch(error => message(error.message, true));
    });
    return async data => {
      const options = Object.fromEntries(data);
      for (const name of Object.keys(initial.switches)) {
        options[name] = data.has(name) ? "on" : "off";
      }
      for (const name of ["session", "platform"]) options[name] = data.getAll(name);
      if (form.querySelector("#preset-sessions").checked) delete options.session;
      const file = form.querySelector("#seed-file").files[0];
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
      message("Starting crawl…");
      await startCrawl(token, options);
      form.elements["save-preset"].value = "";
      message("");
      location.hash = "#/jobs";
    };
  });
}

import { crawlOptions, startCrawl } from "./api.js";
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
    message("");
    form.addEventListener("revisit", () => refresh().catch(error => message(error.message, true)));
    return async data => {
      const options = Object.fromEntries(data);
      for (const name of Object.keys(initial.switches)) {
        options[name] = data.has(name) ? "on" : "off";
      }
      for (const name of ["session", "platform"]) options[name] = data.getAll(name);
      const file = form.querySelector("#seed-file").files[0];
      if (file) {
        if (file.size > 1024 * 1024) throw new Error("Choose a JSON file up to 1 MB.");
        try {
          options["seed-file"] = JSON.parse(await file.text());
        } catch {
          throw new Error("Could not read the seed file. Choose a valid JSON file.");
        }
      }
      message("Starting crawl…");
      await startCrawl(token, options);
      message("");
      location.hash = "#/jobs";
    };
  });
}

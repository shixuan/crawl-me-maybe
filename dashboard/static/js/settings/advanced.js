import { bindSelect } from "../select.js";
import { readSettings, writeSettings } from "../api.js";
import { bindForm } from "../form.js";

function settingField(field) {
  const label = document.createElement("label");
  label.textContent = field.label.toLowerCase();
  const control = document.createElement(field.choices.length ? "select" : "input");
  if (field.choices.length) {
    for (const choice of field.choices) control.add(new Option(choice || "provider default", choice));
    if (!field.choices.includes(field.value)) control.add(new Option(field.value, field.value));
  } else {
    control.type = "number";
    control.step = field.decimal ? "any" : "1";
    control.min = field.allow_zero || field.decimal ? "0" : "1";
    control.required = true;
  }
  control.name = field.name;
  control.value = field.value;
  label.append(control);
  return label;
}

export function initAdvanced() {
  return bindForm("#advanced-settings", async (form, fields, message) => {
    const { data, token } = await readSettings("advanced");
    for (const [title, group] of Object.entries(data)) {
      const section = document.createElement("fieldset");
      const legend = document.createElement("legend");
      legend.textContent = title.toLowerCase();
      const grid = document.createElement("div");
      grid.className = "settings-grid";
      grid.append(...group.map(settingField));
      section.append(legend, grid);
      fields.append(section);
    }
    fields.querySelectorAll("select").forEach(select => bindSelect(select));
    const saved = Object.fromEntries(Object.values(data).flat().map(field => [field.name, field.value]));
    message("");
    return async () => {
      const changes = {};
      for (const [name, value] of Object.entries(saved)) {
        if (form.elements[name].value !== value) changes[name] = form.elements[name].value;
      }
      if (!Object.keys(changes).length) return message("No changes to save.");
      await writeSettings("advanced", token, changes);
      Object.assign(saved, changes);
      message("Saved to .env.");
    };
  });
}

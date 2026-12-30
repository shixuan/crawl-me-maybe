import { bindSelect } from "../select.js";
import { readSettings, writeSettings } from "../api.js";
import { bindForm, setNumberRules } from "../form.js";

const groups = {
  "model limits": {
    llm_concurrency: "parallel requests",
    llm_max_output_tokens: "output tokens per request",
    llm_max_batch_chars: "ranking batch characters",
    llm_dedup_max_chars: "dedup input characters",
  },
  "reasoning effort": {
    llm_goal_reasoning_effort: "goal",
    llm_seeds_reasoning_effort: "seeds",
    llm_rank_reasoning_effort: "rank",
    llm_analyze_reasoning_effort: "analyze",
    llm_dedup_reasoning_effort: "dedup",
  },
  "fetching": {
    fetch_concurrency: "parallel downloads",
    fetch_timeout_connect: "connect timeout (seconds)",
    fetch_timeout_read: "read timeout (seconds)",
    fetch_max_retries: "retries",
    browser_max_payload_bytes: "browser payload (bytes)",
    feed_scrolls: "feed scrolls",
    extract_timeout: "extraction timeout (seconds)",
  },
  "discovery": {
    expand_seeds_count: "extra seeds",
    expand_search_count: "searches per platform",
    candidate_buffer_size: "candidate buffer size",
  },
  "logging": {
    log_level: "level",
    log_format: "format",
  },
};

function settingField(name, title, field) {
  const label = document.createElement("label");
  label.textContent = title;
  const control = document.createElement(field.choices.length ? "select" : "input");
  if (field.choices.length) {
    for (const choice of field.choices) control.add(new Option(choice || "provider default", choice));
    if (!field.choices.includes(field.value)) control.add(new Option(field.value, field.value));
  }
  control.value = field.value;
  if (!field.choices.length) {
    setNumberRules(control, field);
    control.required = true;
  }
  control.name = name;
  label.append(control);
  return label;
}

export function initAdvanced() {
  return bindForm("#advanced-settings", async (form, fields, message) => {
    const { data, token } = await readSettings("advanced");
    const saved = {};
    for (const [title, group] of Object.entries(groups)) {
      const section = document.createElement("fieldset");
      const legend = document.createElement("legend");
      legend.textContent = title;
      const grid = document.createElement("div");
      grid.className = "settings-grid";
      for (const [name, label] of Object.entries(group)) {
        grid.append(settingField(name, label, data[name]));
        saved[name] = data[name].value;
      }
      section.append(legend, grid);
      fields.append(section);
    }
    fields.querySelectorAll("select").forEach(select => bindSelect(select));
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

import { escape, when, WHEN_LABELS } from "./format.js";
import { TITLE_KEY, ANY_FIELD } from "./results.js";
import { bindSelect } from "./select.js";

const $ = sel => document.querySelector(sel);

function chips(box, keys, counts, selected, label, onChange) {
  // Preserve focus when a filter changes and the same choices remain available.
  if (box.children.length !== keys.length) box.replaceChildren();
  keys.forEach((key, index) => {
    const button = box.children[index] || document.createElement("button");
    button.className = "chip";
    button.type = "button";
    button.textContent = `${label(key)} · ${counts.get(key)}`;
    button.setAttribute("aria-pressed", String(selected.has(key)));
    button.onclick = () => {
      const next = new Set(selected);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      onChange(next);
    };
    if (!box.children[index]) box.append(button);
  });
}

export function renderChips({ classes, times }, state, update) {
  const order = state.classifications;
  const rank = key => order.includes(key) ? order.indexOf(key) : order.length;
  const keys = [...classes.keys()].sort((a, b) => rank(a) - rank(b) || classes.get(b) - classes.get(a));
  chips($("#chips"), keys, classes, state.classes, key => key.toLowerCase(), classes => update({ classes }));
  $("#when-chips").hidden = !state.timeEnabled;
  chips($("#when-chips"), Object.keys(WHEN_LABELS).filter(key => times.has(key)), times,
    state.whens, key => WHEN_LABELS[key], whens => update({ whens }));
}

function fillFieldSelect(sel, leading, fields, current) {
  const options = [...leading];
  for (const f of fields) options.push({ key: f, label: f.replace(/_/g, " ") });
  sel.innerHTML = options
    .map((o) => {
      const on = o.key === current ? " selected" : "";
      return `<option value="${escape(o.key)}"${on}>${escape(o.label)}</option>`;
    })
    .join("");
  // Nothing to choose between when the goal declared no fields.
  sel.closest(".field").hidden = options.length <= leading.length;
}

export function showGoal(data, state, chooseGoal) {
  const { goal } = state;
  $("#goal-prompt").textContent = goal?.prompt || "";
  $("#goal-block").hidden = !goal?.prompt;
  $("#during").closest(".field").hidden = !state.timeEnabled;
  fillFieldSelect($("#headline"), [{ key: TITLE_KEY, label: "page title" }], data.fields, state.headline);
  fillFieldSelect($("#has-field"), [
    { key: "", label: "anything" }, { key: ANY_FIELD, label: "any field" },
  ], data.fields, state.hasField);
  const goals = $("#goal");
  goals.closest(".field").hidden = data.goals.length < 2;
  goals.innerHTML = data.goals.map(g => {
    const on = g.goal_id === data.goal_id ? " selected" : "";
    const prompt = (g.prompt || "").trim().replace(/\s+/g, " ");
    const preview = prompt.length > 72 ? prompt.slice(0, 72) + "…" : prompt;
    const label = [when(g.analyzed_at) || "not analysed", g.goal_id, preview].filter(Boolean).join(" · ");
    return `<option value="${escape(g.goal_id)}"${on}>${escape(label)}</option>`;
  }).join("");
  goals.onchange = () => chooseGoal(goals.value);
}

export function bindFilters(update) {
  document.querySelectorAll(".filters select").forEach(select => bindSelect(select));
  const filters = $("#toggle-filters");
  filters.onclick = () => {
    filters.setAttribute("aria-expanded", String(filters.getAttribute("aria-expanded") !== "true"));
  };
  $("#q").oninput = e => update({ query: e.target.value });
  $("#has-field").onchange = e => update({ hasField: e.target.value });
  $("#sort").onchange = e => update({ sort: e.target.value });
  $("#during").onchange = e => update({ during: e.target.value });
  $("#headline").onchange = e => update({ headline: e.target.value });
}

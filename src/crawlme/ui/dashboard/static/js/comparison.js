import { bindTooltips, openDialog } from "./dialog.js";
import { newSourceUrls, sourceUrls } from "./results.js";
import { fetchRun } from "./api.js";
import { escape, when } from "./format.js";

export function createComparison(onChange) {
  let candidates = [];
  let rows = [];
  let baselineUrls = null;
  const $ = sel => document.querySelector(sel);
  let comparisonRequest = null;
  let baseline = null;

  function resetComparison() {
    comparisonRequest?.abort();
    comparisonRequest = null;
    baseline = null;
    baselineUrls = null;
    $("#new-only").checked = false;
    $("#new-only").disabled = true;
    $("#source-count").textContent = "";
    $("#baseline-name").textContent = "";
  }

  async function compareWith(candidate) {
    const hadBaseline = baselineUrls !== null;
    resetComparison();
    if (hadBaseline) onChange({ baselineUrls: null, newOnly: false });
    if (!candidate) return;
    baseline = candidate;
    $("#baseline-name").textContent = candidate.task_id || candidate.run;
    const request = new AbortController();
    comparisonRequest = request;
    $("#source-count").textContent = "comparing…";
    let data;
    try {
      data = await fetchRun(candidate.run, candidate.goal_id, request.signal);
    } catch (e) {
      if (comparisonRequest === request) $("#source-count").textContent = `Could not compare: ${e.message}`;
      return;
    }
    if (comparisonRequest !== request) return;
    baselineUrls = new Set(data.rows.flatMap(sourceUrls));
    showCount();
    $("#new-only").disabled = false;
    $("#new-only").checked = true;
    onChange({ baselineUrls, newOnly: true });
  }

  function openComparison() {
    const dialog = $("#compare-dialog");
    const list = $("#baseline-list");
    list.replaceChildren();
    for (const r of candidates) {
      const row = document.createElement("div");
      row.className = "baseline-row";
      const select = document.createElement("button");
      select.type = "button";
      select.className = "run baseline-choice";
      select.innerHTML = `<span class="run-when">${escape(when(r.started))}</span><span class="run-sub run-id">${escape(r.task_id || r.run)}</span>`;
      select.onclick = () => { dialog.close(); return compareWith(r); };
      row.append(select);
      if (r.prompt) {
        const info = document.createElement("button");
        info.type = "button";
        info.className = "info-button";
        info.textContent = "i";
        info.setAttribute("aria-label", `show prompt for ${r.task_id || r.run}`);
        const prompt = document.createElement("div");
        prompt.className = "info-tip field-label";
        prompt.setAttribute("role", "tooltip");
        prompt.id = `prompt-${list.children.length}`;
        prompt.textContent = r.prompt;
        info.setAttribute("aria-describedby", prompt.id);
        info.setAttribute("aria-controls", prompt.id);
        info.setAttribute("aria-expanded", "false");
        row.append(info, prompt);
      }
      list.append(row);
    }
    $("#clear-baseline").hidden = !baseline;
    openDialog(dialog);
  }

  function bind() {
    bindTooltips($("#compare-dialog"));
    $("#choose-baseline").onclick = openComparison;
    $("#clear-baseline").onclick = () => { $("#compare-dialog").close(); compareWith(null); };
    $("#new-only").onchange = e => {
      onChange({ baselineUrls, newOnly: e.target.checked });
    };
  }

  function showCount() {
    const urls = newSourceUrls(rows, baselineUrls);
    $("#source-count").textContent = `${urls.size} new source${urls.size === 1 ? "" : "s"}`;
  }

  function setRun(runs, current, results) {
    rows = results;
    if (baselineUrls) showCount();
    candidates = runs.filter(r => r.run !== current);
    $("#comparison").hidden = !candidates.length;
  }

  bind();
  return { setRun, reset: resetComparison };
}

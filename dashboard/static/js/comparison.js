import { openDialog } from "./dialog.js";
import { newSourceUrls, sourceUrls } from "./results.js";
import { fetchRun } from "./api.js";
import { escape, when } from "./format.js";

export function createComparison(onChange) {
  let candidates = [];
  let rows = [];
  let baselineUrls = null;
  const $ = sel => document.querySelector(sel);
  let comparisonRequest = null;
  let baseline = "";

  function resetComparison() {
    comparisonRequest?.abort();
    comparisonRequest = null;
    baseline = "";
    baselineUrls = null;
    $("#new-only").checked = false;
    $("#new-only").disabled = true;
    $("#source-count").textContent = "";
    $("#baseline-name").textContent = "";
  }

  async function compareWith(run) {
    const hadBaseline = baselineUrls !== null;
    resetComparison();
    if (hadBaseline) onChange({ baselineUrls: null, newOnly: false });
    baseline = run;
    $("#baseline-name").textContent = candidates.find(r => r.run === run)?.task_id || run;
    if (!run) return;
    const request = new AbortController();
    comparisonRequest = request;
    $("#source-count").textContent = "Comparing…";
    let data;
    try {
      data = await fetchRun(run, null, request.signal);
    } catch (e) {
      if (comparisonRequest === request) $("#source-count").textContent = `Could not compare: ${e.message}`;
      return;
    }
    if (comparisonRequest !== request) return;
    baselineUrls = new Set(data.rows.flatMap(sourceUrls));
    const urls = newSourceUrls(rows, baselineUrls);
    $("#source-count").textContent = `${urls.size} new source${urls.size === 1 ? "" : "s"}`;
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
      select.onclick = () => { dialog.close(); return compareWith(r.run); };
      row.append(select);
      if (r.prompt) {
        const info = document.createElement("button");
        info.type = "button";
        info.className = "prompt-info";
        info.textContent = "i";
        info.setAttribute("aria-label", `Show prompt for ${r.task_id || r.run}`);
        const prompt = document.createElement("div");
        prompt.className = "baseline-prompt field-label";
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
    const dialog = $("#compare-dialog");
    dialog.onclick = event => {
      if (event.target.closest(".baseline-prompt")) return;
      const active = dialog.querySelector('.prompt-info[aria-expanded="true"]');
      const info = event.target.closest(".prompt-info");
      active?.setAttribute("aria-expanded", "false");
      if (event.pointerType === "mouse" && matchMedia("(hover: hover) and (pointer: fine)").matches) return;
      if (info && info !== active) info.setAttribute("aria-expanded", "true");
    };
    $("#choose-baseline").onclick = openComparison;
    $("#clear-baseline").onclick = () => { $("#compare-dialog").close(); compareWith(""); };
    $("#new-only").onchange = e => {
      onChange({ baselineUrls, newOnly: e.target.checked });
    };
  }

  function setRun(runs, current, results) {
    rows = results;
    candidates = runs.filter(r => r.run !== current);
    $("#comparison").hidden = !candidates.length;
  }

  bind();
  return { setRun, reset: resetComparison };
}

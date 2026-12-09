import { newSourceUrls, sourceUrls } from "./results.js";

export function createComparison({ state, api, render, when, escape }) {
  const $ = sel => document.querySelector(sel);
  let comparisonRequest = null;
  let baseline = "";

  function resetComparison() {
    comparisonRequest?.abort();
    comparisonRequest = null;
    baseline = "";
    state.baselineUrls = null;
    state.newOnly = false;
    $("#new-only").checked = false;
    $("#new-only").disabled = true;
    $("#source-count").textContent = "";
    $("#baseline-name").textContent = "";
  }

  async function compareWith(run) {
    resetComparison();
    render();
    baseline = run;
    $("#baseline-name").textContent = state.runs.find(r => r.run === run)?.task_id || run;
    if (!run) return;
    const request = new AbortController();
    comparisonRequest = request;
    $("#source-count").textContent = "Comparing…";
    try {
      const data = await api(`/api/run/${encodeURIComponent(run)}`, request.signal);
      if (comparisonRequest !== request) return;
      state.baselineUrls = new Set(data.rows.flatMap(sourceUrls));
      const urls = newSourceUrls(state.rows, state.baselineUrls);
      $("#source-count").textContent = `${urls.size} new source${urls.size === 1 ? "" : "s"}`;
      $("#new-only").disabled = false;
      $("#new-only").checked = state.newOnly = true;
      render();
    } catch (e) {
      if (comparisonRequest === request) $("#source-count").textContent = `Could not compare: ${e.message}`;
    }
  }

  function openComparison() {
    const dialog = $("#compare-dialog");
    const list = $("#baseline-list");
    list.replaceChildren();
    for (const r of state.runs.filter(candidate => candidate.run !== state.run)) {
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
        info.className = "select prompt-info";
        info.textContent = "i";
        info.setAttribute("aria-label", `Show prompt for ${r.task_id || r.run}`);
        const prompt = document.createElement("div");
        prompt.className = "baseline-prompt field-label";
        prompt.setAttribute("role", "tooltip");
        prompt.id = `prompt-${list.children.length}`;
        prompt.textContent = r.prompt;
        info.setAttribute("aria-describedby", prompt.id);
        info.onclick = () => info.focus();
        row.append(info, prompt);
      }
      list.append(row);
    }
    $("#clear-baseline").hidden = !baseline;
    dialog.showModal();
  }

  function bind() {
    $("#choose-baseline").onclick = openComparison;
    $("#clear-baseline").onclick = () => { $("#compare-dialog").close(); compareWith(""); };
    $("#new-only").onchange = e => {
      state.newOnly = e.target.checked;
      render();
    };
  }

  return { reset: resetComparison, bind };
}

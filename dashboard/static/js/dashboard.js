import { fetchRun, fetchRuns } from "./api.js";
import { bindRuns, renderRuns } from "./runs.js";
import { bindFilters, renderChips, showGoal } from "./filters.js";
import { renderCards, showMessage } from "./cards.js";
import { createComparison } from "./comparison.js";
import { resultState, buildResults } from "./results.js";

export async function initDashboard() {
  let runs;
  try {
    runs = await fetchRuns();
  } catch (error) {
    showMessage(`could not load runs: ${error.message}`);
    return;
  }

  if (!runs.length) {
    document.querySelector(".rail").hidden = true;
    document.querySelector(".results").hidden = true;
    document.querySelector("#no-runs").hidden = false;
    return;
  }

  let current = null;
  let request = null;
  let state = null;
  const filters = document.querySelector(".filters");
  const comparison = createComparison(update);

  function update(changes) {
    if (!state || filters.hidden) return;
    Object.assign(state, changes);
    const results = buildResults(state);
    renderChips(results, state, update);
    renderCards(results, { headline: state.headline, baselineUrls: state.baselineUrls });
  }

  function refreshRuns() {
    renderRuns(runs, current, loadRun);
  }

  async function loadRun(run, goalId) {
    request?.abort();
    const controller = new AbortController();
    request = controller;
    current = run;
    comparison.reset();
    filters.hidden = true;
    showMessage("reading...", true);
    refreshRuns();

    let data;
    try {
      data = await fetchRun(run, goalId, controller.signal);
    } catch (error) {
      if (controller.signal.aborted) return;
      request = null;
      showMessage(`could not read this run: ${error.message}`);
      return;
    }
    if (controller.signal.aborted) return;
    request = null;
    state = resultState(data, state);
    showGoal(data, state, id => loadRun(run, id));
    comparison.setRun(runs, run, data.rows);
    filters.hidden = false;
    update({});
  }

  bindRuns(refreshRuns);
  bindFilters(update);
  const first = runs.find(r => r.analyses > 0) || runs[0];
  await loadRun(first.run);
}

import { fetchRun, fetchRuns } from "./api.js";
import { bindReplay, bindRuns, renderRuns } from "./runs.js";
import { bindFilters, renderChips, showGoal } from "./filters.js";
import { renderCards, showMessage } from "./cards.js";
import { createComparison } from "./comparison.js";
import { resultState, buildResults } from "./results.js";

export async function initDashboard() {
  let runs = [];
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
  bindReplay(() => {
    if (request || filters.hidden) return;
    const run = runs.find(run => run.run === current);
    return run && { ...run, prompt: state.goal?.prompt ?? run.prompt };
  });
  bindFilters(update);
  let refreshId = 0;
  async function refresh(taskId, goalId) {
    const id = ++refreshId;
    let latest;
    try {
      latest = await fetchRuns();
    } catch (error) {
      if (id === refreshId) showMessage(`could not load runs: ${error.message}`);
      return;
    }
    if (id !== refreshId) return;
    const previous = runs.find(run => run.run === current);
    const selected = latest.find(run => run.run === current);
    const newestChanged = latest[0]?.run !== runs[0]?.run;
    runs = latest;
    document.querySelector(".rail").hidden = !runs.length;
    document.querySelector(".results").hidden = !runs.length;
    document.querySelector("#no-runs").hidden = !!runs.length;
    if (taskId) {
      const target = runs.find(run => run.task_id === taskId);
      if (target) return loadRun(target.run, goalId);
      if (runs.length) showMessage("This task has no saved results.");
      return;
    }
    if (!runs.length) return;
    if (!selected || newestChanged) {
      const first = previous ? runs[0] : runs.find(run => run.analyses > 0) || runs[0];
      await loadRun(first.run);
    } else if (previous?.ended !== selected.ended || previous?.analyses !== selected.analyses) {
      await loadRun(current);
    } else {
      refreshRuns();
    }
  }

  function openResults() {
    const query = globalThis.location?.hash.split("?")[1];
    const params = new URLSearchParams(query);
    return refresh(params.get("task"), params.get("goal"));
  }
  const page = document.querySelector('[data-page="dashboard"]');
  document.addEventListener("crawl-finished", () => {
    if (!page.hidden) openResults();
  });
  page.addEventListener("revisit", openResults);
  await openResults();
}

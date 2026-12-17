import "./select.js";
import { createComparison } from "./comparison.js";
import { TITLE_KEY, ANY_FIELD, groupedRows, visible, sourceUrls, headlineOf,
  horizonISO, whenOf, withinHorizon, valueOf } from "./results.js";

/* Render fields from the run's extraction spec and filter loaded results locally. */

const $ = (sel) => document.querySelector(sel);

const state = {
  runs: [],
  baselineUrls: null,
  newOnly: false,
  run: null,
  goalId: null,
  rows: [],
  groups: [],
  timeEnabled: false,
  fields: [],
  classifications: [], // the analyzer's own order, so the chips never re-sort
  classes: new Set(), // empty means every class
  whens: new Set(), // same, over the four ways a result sits in time
  during: "", // furthest future start to show; "" is no limit
  query: "",
  // "" = no requirement, ANY_FIELD = at least one field, otherwise the
  // name of the one field a result has to carry.
  hasField: "",
  headline: TITLE_KEY,
  sort: "published",
  loading: false,
  error: "",
};

async function api(path, signal) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(cancel, 15000);
  try {
    if (signal?.aborted) controller.abort();
    const r = await fetch(path, { cache: "no-store", signal: controller.signal });
    if (!r.ok) throw new Error((await r.json()).error || r.statusText);
    return await r.json();
  } catch (e) {
    if (controller.signal.aborted && !signal?.aborted) {
      throw new Error("request timed out; check that the dashboard server is running and try selecting the run again");
    }
    if (e instanceof TypeError) {
      throw new Error("cannot connect to the dashboard server; check that it is running and try selecting the run again");
    }
    throw e;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

function escape(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso).slice(0, 16).replace("T", " ");
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/* -- when a result runs --------------------------------------------

   The server already said whether each row is undated, over or open.
   All that is left here is where the reader draws the line ahead of
   them, which is a knob and needs no round trip. */

const WHEN_LABELS = { open: "ongoing", later: "upcoming", undated: "validity unknown", over: "past" };

function day(iso) {
  const d = new Date(`${iso}T00:00:00`);
  return isNaN(d) ? iso : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function runsFor(r) {
  // Said the way the page said it, one end or two.
  if (r.starts_on && r.ends_on) {
    return r.starts_on === r.ends_on ? day(r.ends_on) : `${day(r.starts_on)} to ${day(r.ends_on)}`;
  }
  if (r.ends_on) return `until ${day(r.ends_on)}`;
  if (r.starts_on) return `from ${day(r.starts_on)}`;
  return "";
}

/* -- runs ----------------------------------------------------------- */

function runSummary(r) {
  return `<span class="run-when">${when(r.started)}</span>
    <span class="run-sub run-id">${escape(r.task_id || r.run)}</span>
    <span class="run-sub">${r.analyses} analysed &middot; ${r.pages} pages</span>`;
}

function renderRuns() {
  const current = state.runs.find(r => r.run === state.run);
  if (current) $("#run-summary").innerHTML = runSummary(current);
  const list = $("#runs");
  const onlyWith = $("#only-with-results").checked;
  const runs = state.runs.filter((r) => !onlyWith || r.analyses > 0);
  list.innerHTML = "";
  if (!runs.length) {
    list.innerHTML = '<li class="empty">no runs</li>';
    return;
  }
  for (const r of runs) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.className = "run";
    b.type = "button";
    b.setAttribute("aria-current", String(r.run === state.run));
    b.innerHTML = runSummary(r);
    b.title = r.prompt || r.run;
    b.onclick = () => {
      if ($("#run-dialog").open) $("#run-dialog").close();
      loadRun(r.run);
    };
    li.append(b);
    list.append(li);
  }
}

/* -- filters -------------------------------------------------------- */

function renderChips() {
  const box = $("#chips");
  box.innerHTML = "";
  // Counted off the rows rather than from a list kept here, because a
  // class nobody predicted would otherwise be invisible and unfilterable.
  // Ordered by what the analyzer declares, so relevant leads whatever the
  // counts are; anything it did not declare follows, still shown.
  const counts = new Map();
  for (const r of groupedRows(state)) counts.set(r.classification, (counts.get(r.classification) || 0) + 1);
  const declared = state.classifications;
  const rank = (c) => (declared.indexOf(c) < 0 ? declared.length : declared.indexOf(c));
  const present = [...counts.keys()].sort((a, b) => rank(a) - rank(b) || counts.get(b) - counts.get(a));
  for (const c of present) {
    const b = document.createElement("button");
    b.className = "chip";
    b.type = "button";
    b.innerHTML = `${escape(c.toLowerCase())} &middot; ${counts.get(c)}`;
    b.setAttribute("aria-pressed", String(state.classes.has(c)));
    b.onclick = () => {
      state.classes.has(c) ? state.classes.delete(c) : state.classes.add(c);
      renderChips();
      renderCards();
    };
    box.append(b);
  }
}

function renderWhenChips() {
  const box = $("#when-chips");
  box.innerHTML = "";
  const horizon = horizonISO(state.during);
  const counts = new Map();
  for (const r of groupedRows(state)) {
    if (state.timeEnabled && !withinHorizon(r, horizon)) continue;
    const w = whenOf(r, horizon);
    counts.set(w, (counts.get(w) || 0) + 1);
  }
  // Temporal controls apply only to goals with time semantics.
  box.hidden = !state.timeEnabled;
  for (const w of ["open", "later", "undated", "over"]) {
    if (!counts.has(w)) continue;
    const b = document.createElement("button");
    b.className = "chip";
    b.type = "button";
    b.innerHTML = `${escape(WHEN_LABELS[w])} &middot; ${counts.get(w)}`;
    b.setAttribute("aria-pressed", String(state.whens.has(w)));
    b.onclick = () => {
      state.whens.has(w) ? state.whens.delete(w) : state.whens.add(w);
      renderWhenChips();
      renderCards();
    };
    box.append(b);
  }
}

function renderFieldChoices() {
  // Two selects over the same list of declared fields, answering two
  // different questions: which field leads a card, and which field a
  // result has to carry to be shown at all.
  fillFieldSelect($("#headline"), [{ key: TITLE_KEY, label: "page title" }], state.headline);
  fillFieldSelect(
    $("#has-field"),
    [
      { key: "", label: "anything" },
      { key: ANY_FIELD, label: "any field" },
    ],
    state.hasField,
  );
}

function fillFieldSelect(sel, leading, current) {
  const options = [...leading];
  for (const f of state.fields) options.push({ key: f, label: f.replace(/_/g, " ") });
  sel.innerHTML = options
    .map((o) => {
      const on = o.key === current ? " selected" : "";
      return `<option value="${escape(o.key)}"${on}>${escape(o.label)}</option>`;
    })
    .join("");
  // Nothing to choose between when the goal declared no fields.
  sel.closest(".field").hidden = options.length <= leading.length;
}

/* -- result cards --------------------------------------------------- */

function headerDetail(r) {
  if (r.classification === "IRRELEVANT") return '<span class="class-tag">irrelevant</span>';
  const dates = runsFor(r);
  return dates ? `<span class="when-range">${escape(dates)}</span>` : "";
}

function card(r) {
  if (r.members) return groupCard(r);
  const el = document.createElement("article");
  el.className = "result";

  // Every field keeps its row even when its value is also the headline:
  // the headline is for scanning, the row carries the evidence, and the
  // evidence is the only reason to trust either of them.
  const fields = Object.entries(r.extracted || {})
    .map(([name, v]) => {
      const evidence = v && v.evidence ? `<div class="evidence">${escape(v.evidence)}</div>` : "";
      return `<div class="field-row">
        <div class="field-name">${escape(name.replace(/_/g, " "))}</div>
        <div class="field-value">${escape(valueOf(v))}</div>
        ${evidence}
      </div>`;
    })
    .join("");

  const tags = (r.tags || []).map((t) => `<span class="tag">${escape(t)}</span>`).join("");
  const headline = headlineOf(r, state.headline);
  const group = whenOf(r, horizonISO(state.during));
  if (group === "over") el.className += " result-ended";
  const mark = group === "later" ? WHEN_LABELS[group] : "";
  const newUrls = state.baselineUrls ? sourceUrls(r).filter(url => !state.baselineUrls.has(url)) : [];
  const subtitle = r.title && r.title !== headline ? r.title : "";

  el.innerHTML = `
    <div class="result-head">
      <h3 class="result-title"><a href="${escape(r.url)}" target="_blank" rel="noopener">${escape(headline)}</a></h3>
      ${headerDetail(r)}
      ${mark ? `<span class="when-tag">${escape(mark)}</span>` : ""}
    </div>
    <p class="result-sub">
      <a class="action open" href="${escape(r.url)}" target="_blank" rel="noopener" title="${escape(r.url)}">open</a>
      ${subtitle ? `<span>${escape(subtitle)}</span>` : ""}
      ${r.published_at ? `<span>published ${escape(when(r.published_at))}</span>` : ""}
    </p>
    ${newUrls.length ? `<p class="result-sub">New source: ${[...new Set(newUrls)].map(escape).join(", ")}</p>` : ""}
    ${r.summary ? `<p class="summary">${escape(r.summary)}</p>` : ""}
    ${(r.evidence || []).length ? `<details class="source-evidence"><summary><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5 5 5-5 5" /></svg>Source evidence</summary>${r.evidence.map(q => `<div class="evidence">${escape(q)}</div>`).join("")}</details>` : ""}
    ${fields ? `<div class="fields">${fields}</div>` : ""}
    ${tags ? `<div class="tags">${tags}</div>` : ""}`;
  return el;
}

function groupCard(r) {
  const el = document.createElement("article");
  el.className = "result result-group";
  el.innerHTML = `<div class="result-head">
    <h3 class="result-title">${escape(r.title)}
      <span class="source-count">${r.title ? "· " : ""}${r.members.length} sources</span>
    </h3>
    </div><p class="summary">${escape(r.summary)}</p>`;
  r.members.forEach((member, i) => {
    if (i < 2) { el.append(card(member)); return; }
    if (i === 2) {
      const details = document.createElement("details");
      details.className = "group-more";
      details.innerHTML = `<summary>show ${r.members.length - 2} more sources</summary>`;
      r.members.slice(2).forEach(m => details.append(card(m)));
      el.append(details);
    }
  });
  return el;
}

function renderCards() {
  const box = $("#cards");
  if (state.loading || state.error) {
    box.innerHTML = state.loading
      ? '<p class="loading">reading...</p>'
      : `<p class="empty">could not read this run: ${escape(state.error)}</p>`;
    $("#tally").textContent = "";
    $("#empty").hidden = true;
    return;
  }
  const rows = visible(state);
  box.innerHTML = "";
  rows.forEach((r) => box.append(card(r)));
  $("#empty").hidden = rows.length > 0;
  const withFields = rows.filter((r) => (r.members || [r]).some(m => Object.keys(m.extracted || {}).length)).length;
  const extra = withFields ? ` &middot; ${withFields} with extracted fields` : "";
  const pages = new Set(state.rows.map(r => r.url_key || r.url)).size;
  const items = state.rows.filter(r => r.classification === "RELEVANT").length;
  $("#tally").innerHTML = `${rows.length} of ${groupedRows(state).length} results · ${items} items · ${pages} pages${extra}`;
}

/* -- loading -------------------------------------------------------- */

function adopt(data) {
  state.goalId = data.goal_id;
  state.rows = data.rows;
  state.groups = data.groups || [];
  state.timeEnabled = data.time_enabled ?? state.rows.some(r => r.starts_on || r.ends_on);
  $("#during").closest(".field").hidden = !state.timeEnabled;
  state.fields = data.fields;
  state.classifications = data.classifications || [];
  // The spec's first field leads unless the reader says otherwise; with
  // no spec at all there is nothing to lead with but the page's title.
  state.headline = data.fields.length ? data.fields[0] : TITLE_KEY;
  const goal = data.goals.find((g) => g.goal_id === data.goal_id) || {};
  $("#goal-prompt").textContent = goal.prompt || "";
  $("#goal-block").hidden = !goal.prompt;
  state.classes = new Set(["RELEVANT"]);
  state.whens = new Set(state.timeEnabled ? ["open", "later", "undated"] : []);
  renderFieldChoices();
  renderChips();
  renderWhenChips();
  renderCards();
}

const comparison = createComparison({ state, api, when, escape, render() {
  renderChips();
  renderWhenChips();
  renderCards();
} });
let runRequest = null;

async function loadRun(run, goalId) {
  runRequest?.abort();
  const request = new AbortController();
  runRequest = request;
  comparison.reset();
  $("#comparison").hidden = true;
  state.run = run;
  state.loading = true;
  state.error = "";
  renderCards();
  renderRuns();
  try {
    const base = `/api/run/${encodeURIComponent(run)}`;
    const data = await api(goalId ? `${base}/${encodeURIComponent(goalId)}` : base, request.signal);
    if (runRequest !== request) return;
    state.loading = false;
    adopt(data);
    const candidates = state.runs.filter(r => r.run !== run);
    $("#comparison").hidden = !candidates.length;

    // A replay analyses the same pages under a new goal, so one run can
    // hold several. Offered only when there is a choice to make.
    const goals = $("#goal");
    goals.hidden = data.goals.length < 2;
    goals.innerHTML = data.goals
      .map((g) => {
        const on = g.goal_id === data.goal_id ? " selected" : "";
        return `<option value="${escape(g.goal_id)}"${on}>${escape((g.prompt || g.goal_id).slice(0, 48))}</option>`;
      })
      .join("");
    goals.onchange = () => loadRun(run, goals.value);
  } catch (e) {
    if (runRequest !== request) return;
    state.error = e.message;
  } finally {
    if (runRequest === request) {
      state.loading = false;
      renderCards();
    }
  }
}

// Measure the title in em so the mobile layout can fit the loaded font.
document.fonts?.ready.then(() => {
  const title = $(".wordmark");
  const range = document.createRange();
  range.selectNodeContents(title);
  const widthEm = range.getBoundingClientRect().width / parseFloat(getComputedStyle(title).fontSize);
  if (widthEm > 0) title.style.setProperty("--title-width-em", widthEm);
});

async function boot() {
  comparison.bind();
  const runDialog = $("#run-dialog");
  $("#choose-run").onclick = () => {
    runDialog.append($(".rail-card"));
    runDialog.showModal();
    runDialog.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
  };
  runDialog.onclose = () => $(".rail").append($(".rail-card"));
  const filters = $("#toggle-filters");
  filters.onclick = () => {
    filters.setAttribute("aria-expanded", String(filters.getAttribute("aria-expanded") !== "true"));
  };
  $("#q").oninput = (e) => { state.query = e.target.value; renderCards(); };
  $("#has-field").onchange = (e) => { state.hasField = e.target.value; renderCards(); };
  $("#sort").onchange = (e) => { state.sort = e.target.value; renderCards(); };
  // Moving the line only re-groups what is already here.
  $("#during").onchange = (e) => { state.during = e.target.value; renderWhenChips(); renderCards(); };
  $("#headline").onchange = (e) => { state.headline = e.target.value; renderCards(); };
  $("#only-with-results").onchange = renderRuns;

  const { runs } = await api("/api/runs");
  state.runs = runs;
  renderRuns();
  // Open the newest run that analysed anything: an empty page on arrival
  // reads as a broken dashboard rather than an idle one.
  const first = runs.find((r) => r.analyses > 0) || runs[0];
  if (first) await loadRun(first.run);
}

document.addEventListener("DOMContentLoaded", boot);

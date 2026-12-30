import { crawlOptions, runAction } from "./api.js";
import { bindForm } from "./form.js";
import { bindSelect } from "./select.js";
import { bindTooltips, openDialog } from "./dialog.js";
import { escape, when } from "./format.js";

const $ = sel => document.querySelector(sel);

function runSummary(r) {
  return `<span class="run-when">${escape(when(r.started))}</span>
    <span class="run-sub run-id">${escape(r.task_id || r.run)}</span>
    <span class="run-sub">${r.analyses} analysed &middot; ${r.pages} pages</span>`;
}

export function renderRuns(runs, selected, loadRun) {
  const current = runs.find(r => r.run === selected);
  $("#run-actions").hidden = current?.state !== "COMPLETED";
  if (current) $("#run-summary").innerHTML = runSummary(current);
  const list = $("#runs");
  const onlyWith = $("#only-with-results").checked;
  const choices = runs.filter((r) => !onlyWith || r.analyses > 0);
  list.innerHTML = "";
  if (!choices.length) {
    list.innerHTML = '<li class="empty">no runs</li>';
    return;
  }
  for (const r of choices) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.className = "run";
    b.type = "button";
    b.setAttribute("aria-current", String(r.run === selected));
    b.innerHTML = runSummary(r);
    b.title = r.prompt || r.run;
    b.onclick = () => {
      if ($("#run-dialog").open) $("#run-dialog").close();
      return loadRun(r.run);
    };
    li.append(b);
    list.append(li);
  }
}

export function bindRuns(refresh) {
  const runDialog = $("#run-dialog");
  $("#choose-run").onclick = () => {
    runDialog.append($(".rail-card"));
    openDialog(runDialog);
    runDialog.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
  };
  runDialog.onclose = () => $(".rail").append($(".rail-card"));
  $("#only-with-results").onchange = refresh;
}

export function bindActions(currentRun) {
  const actions = $("#run-actions");
  const usage = $("#open-usage");
  usage.addEventListener("click", () => bindSelect($("#usage-entry")), { once: true });
  usage.onclick = () => openDialog($("#token-usage"));
  document.addEventListener("click", event => {
    if (!actions.contains(event.target)) actions.open = false;
  });
  actions.onkeydown = event => {
    if (event.key === "Escape") actions.open = false;
  };
  for (const command of ["replay", "dedup"]) {
    bindAction(command, actions, currentRun);
  }
}

function bindAction(command, actions, currentRun) {
  const dialog = $(`#${command}-dialog`);
  bindTooltips(dialog);
  const replay = command === "replay";
  const form = $(`#${command}-form`);
  let initialized = false;
  let run;
  $(`#open-${command}`).onclick = () => {
    actions.open = false;
    run = currentRun();
    if (!run || run.state !== "COMPLETED") return;
    form.reset();
    if (replay) {
      syncForce(form);
      form.elements.prompt.value = run.prompt;
    }
    $(`#${command}-source`).textContent = [when(run.started), run.task_id, run.pages + " pages"].join(" · ");
    openDialog(dialog);
    if (initialized) {
      form.elements["log-level"].dispatchEvent(new Event("change"));
      form.dispatchEvent(new Event("input"));
      return;
    }
    initialized = true;
    bindForm(`#${command}-form`, async (form, _, message) => {
      const { data, token } = await crawlOptions();
      const level = form.elements["log-level"];
      level.replaceChildren(new Option("default", ""), ...data.choices["log-level"].map(value => new Option(value)));
      bindSelect(level);
      if (replay) form.elements["analyzer-max-chars"].placeholder = data.limits["analyzer-max-chars"].default;
      message("");
      return async fields => {
        const options = Object.fromEntries(fields);
        options.task = run.task_id;
        if (replay) {
          options.dedup = fields.has("dedup") ? "on" : "off";
        } else {
          options.goal = run.goal_id;
        }
        await runAction(command, token, options);
        dialog.close();
        location.hash = "#/jobs";
      };
    });
  };
}

function syncForce(form) {
  const { force, reextract } = form.elements;
  force.disabled = false;
  let previousForce = force.checked;
  reextract.onchange = () => {
    if (reextract.checked) previousForce = force.checked;
    force.checked = reextract.checked || previousForce;
    force.disabled = reextract.checked;
  };
}

function usageStats(usage) {
  const stats = [
    ["input", usage.input_tokens], ["output", usage.output_tokens],
    ["cached input", usage.cached_input_tokens], ["thinking", usage.reasoning_tokens],
    ["calls", usage.calls],
  ];
  return '<dl class="usage-stats">' + stats.map(([label, count]) =>
    `<div><dt>${label}</dt><dd>${Number(count).toLocaleString()}</dd></div>`).join("") + "</dl>";
}

function renderUsage({ command, usage }) {
  const total = Number(usage.used);
  const label = command === "resume" ? "resume · cumulative" : command;
  $("#usage-total").textContent = label + " · " + total.toLocaleString();
  const breakdown = $("#usage-breakdown");
  if (!usage.by_stage) {
    breakdown.textContent = "This run saved only the crawl total.";
    return;
  }
  const stages = Object.entries(usage.by_stage).map(([name, stats]) => ({
    name, stats, used: Number(stats.input_tokens) + Number(stats.output_tokens),
  })).sort((a, b) => b.used - a.used);
  breakdown.innerHTML = usageStats(usage) + stages.map(({ name, stats, used }) => {
    const share = total ? 100 * used / total : 0;
    return `<details class="usage-stage">
      <summary><span>${escape(name)}</span>
        <progress aria-hidden="true" max="100" value="${share}"></progress>
        <span>${share.toFixed(1)}%</span><strong>${used.toLocaleString()}</strong>
      </summary>
      ${usageStats(stats)}
    </details>`;
  }).join("");
}

export function showUsage(history = []) {
  $("#open-usage").hidden = !history.length;
  if (!history.length) return;
  const select = $("#usage-entry");
  $("#usage-history").hidden = history.length < 2;
  select.replaceChildren(...history.map(({ command, at }, index) =>
    new Option(`${command} · ${when(at)} · #${history.length - index}`, index)));
  select.onchange = () => renderUsage(history[select.selectedIndex]);
  renderUsage(history[0]);
}

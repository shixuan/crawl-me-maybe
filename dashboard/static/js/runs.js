import { crawlOptions, replayJob } from "./api.js";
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

export function bindReplay(currentRun) {
  const actions = $("#run-actions");
  const dialog = $("#replay-dialog");
  bindTooltips(dialog);
  let initialized = false;
  let run;
  document.addEventListener("click", event => {
    if (!actions.contains(event.target)) actions.open = false;
  });
  actions.onkeydown = event => {
    if (event.key === "Escape") actions.open = false;
  };
  $("#open-replay").onclick = () => {
    actions.open = false;
    run = currentRun();
    if (!run || run.state !== "COMPLETED") return;
    const form = $("#replay-form");
    form.reset();
    const { force, reextract } = form.elements;
    force.disabled = false;
    let previousForce = force.checked;
    reextract.onchange = () => {
      if (reextract.checked) previousForce = force.checked;
      force.checked = reextract.checked || previousForce;
      force.disabled = reextract.checked;
    };
    form.elements.prompt.value = run.prompt;
    $("#replay-source").textContent = [when(run.started), run.task_id, run.pages + " pages"].join(" · ");
    openDialog(dialog);
    if (initialized) {
      form.elements["log-level"].dispatchEvent(new Event("change"));
      form.dispatchEvent(new Event("input"));
      return;
    }
    initialized = true;
    bindForm("#replay-form", async (form, _, message) => {
      const { data, token } = await crawlOptions();
      const level = form.elements["log-level"];
      level.replaceChildren(new Option("Default", ""), ...data.choices["log-level"].map(value => new Option(value)));
      bindSelect(level);
      form.elements["analyzer-max-chars"].placeholder = data.analyzer_chars;
      message("");
      return async fields => {
        const options = Object.fromEntries(fields);
        options.task = run.task_id;
        options.dedup = fields.has("dedup") ? "on" : "off";
        await replayJob(token, options);
        dialog.close();
        location.hash = "#/jobs";
      };
    });
  };
}

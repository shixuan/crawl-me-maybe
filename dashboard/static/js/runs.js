import { openDialog } from "./dialog.js";
import { escape, when } from "./format.js";

const $ = sel => document.querySelector(sel);

function runSummary(r) {
  return `<span class="run-when">${escape(when(r.started))}</span>
    <span class="run-sub run-id">${escape(r.task_id || r.run)}</span>
    <span class="run-sub">${r.analyses} analysed &middot; ${r.pages} pages</span>`;
}

export function renderRuns(runs, selected, loadRun) {
  const current = runs.find(r => r.run === selected);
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

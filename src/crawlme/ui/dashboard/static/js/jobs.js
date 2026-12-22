import { fetchJob, resumeJob, resumeOptions, stopJob } from "./api.js";
import { when } from "./format.js";
import { checkboxes } from "./form.js";
import { bindLog } from "./log.js";
import { bindSelect } from "./select.js";

function bindResume(panel, refresh) {
  const form = panel.querySelector("form");
  const fields = form.querySelector("fieldset");
  const button = form.querySelector("button[type=submit]");
  const status = form.querySelector('[role="status"]');
  const task = form.elements.task;
  const level = form.elements["log-level"];
  const replaceSessions = form.querySelector("#replace-sessions");
  const original = form.querySelector("#original-sessions");
  const sessions = form.querySelector("#resume-sessions");
  const help = form.querySelector("#resume-help");
  bindSelect(task);
  bindSelect(level);
  let token;
  let sequence = 0;

  function showSessions(data) {
    const files = data.runs.find(run => run.task_id === task.value).sessions;
    const available = Object.entries(data.sessions);
    const saved = available.filter(([, item]) => item.exists);
    replaceSessions.checked = false;
    original.textContent = files.length ? "" : "no sessions used";
    for (const file of files) {
      const match = available.find(([, item]) => item.path === file.path);
      const line = document.createElement("span");
      line.textContent = match ? match[1].label : file.path;
      if (!file.exists) {
        line.className = "missing";
        line.textContent += " · Session file missing";
      }
      if (original.childElementCount) original.append(" · ");
      original.append(line);
    }
    sessions.replaceChildren();
    checkboxes(sessions, "session", Object.fromEntries(saved.map(([name, item]) => [name, item.label])));

    function update() {
      const replace = replaceSessions.checked;
      sessions.hidden = !replace;
      const missing = files.some(file => !file.exists);
      button.disabled = replace ? !sessions.querySelector(":checked") : missing;
      help.hidden = !replace && !missing;
      help.querySelector("span").textContent = replace
        ? saved.length ? "Select all sessions to use for this run." : "No saved sessions available."
        : "Restore the missing file or choose different sessions.";
    }
    form.querySelector("#resume-logins").onchange = update;
    update();
  }

  async function load() {
    const request = ++sequence;
    if (!panel.open) return;
    fields.disabled = button.disabled = true;
    fields.hidden = true;
    status.classList.remove("error");
    status.textContent = "checking saved runs…";
    try {
      const data = await resumeOptions();
      if (request !== sequence) return;
      token = data.token;
      if (!data.runs.length) {
        status.textContent = "No inactive runs with a compatible checkpoint.";
        return;
      }
      const selected = task.value;
      task.replaceChildren(...data.runs.map(run =>
        new Option([when(run.started), run.task_id, run.prompt.slice(0, 80)].join(" · "), run.task_id)));
      level.replaceChildren(new Option("keep it as is", ""), ...data.levels.map(value => new Option(value)));
      if (data.runs.some(run => run.task_id === selected)) task.value = selected;
      fields.hidden = fields.disabled = false;
      task.onchange = () => showSessions(data);
      showSessions(data);
      status.textContent = "Continue from the last checkpoint with the remaining budget.";
    } catch (error) {
      if (request !== sequence) return;
      status.classList.add("error");
      status.textContent = error.message;
    }
  }
  panel.ontoggle = load;
  panel.closest("[data-page]").addEventListener("revisit", load);

  form.onsubmit = async event => {
    event.preventDefault();
    if (button.disabled) return;
    const session = replaceSessions.checked ? new FormData(form).getAll("session") : [];
    fields.disabled = button.disabled = true;
    status.textContent = "resuming…";
    try {
      await resumeJob(token, { task: task.value, "log-level": level.value, session });
      panel.open = false;
      await refresh();
    } catch (error) {
      status.classList.add("error");
      status.textContent = error.message;
      fields.disabled = button.disabled = false;
    }
  };
}

function elapsed(seconds) {
  const pad = value => String(value).padStart(2, "0");
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(pad).join(":");
}

export function initJobs() {
  const page = document.querySelector("#jobs");
  const status = page.querySelector('[role="status"]');
  const stop = page.querySelector("#stop-job");
  const results = page.querySelector("#job-results");
  const resume = page.querySelector("#resume-panel");
  const showLog = bindLog(page, "job output", { color: true });
  let timer;
  let sequence = 0;
  let lastFinished;
  let current;

  function render(job) {
    current = job;
    const busy = job.state === "running" || job.state === "stopping";
    const replay = job.command === "replay";
    const dedup = job.command === "dedup";
    const action = dedup ? "Dedup" : replay ? "Replay" : null;
    page.querySelector("#job-pages").parentElement.hidden = dedup;
    page.querySelector("#job-tokens").parentElement.hidden = dedup;
    page.querySelector("#job-goal").textContent = job.prompt;
    page.querySelector("#job-pages-label").textContent = replay ? "pages analysed" : "pages fetched";
    page.querySelector("#job-tokens-label").textContent = replay ? "analysis tokens" : "tokens";
    stop.textContent = action ? "stop " + job.command : "stop crawl";
    page.querySelector("#job-stats").hidden = !job.task_id;
    page.querySelector("#job-task").textContent = job.task_id || "";
    page.querySelector("#job-time").textContent = job.seconds == null ? "—" : elapsed(job.seconds);
    page.querySelector("#job-pages").textContent = (replay ? job.analyzed : job.pages_fetched)?.toLocaleString() ?? "—";
    page.querySelector("#job-tokens").textContent = job.tokens_used?.toLocaleString() ?? "—";
    status.textContent = action ? {
      running: dedup ? "grouping duplicate items…" : "replaying saved pages…",
      stopping: `stopping ${job.command}…`,
      interrupted: dedup ? "Dedup stopped." : "Replay stopped. Run replay again to process remaining pages.",
      completed: `${action} finished.`,
      failed: `${action} failed. Check the output below.`,
    }[job.state] : {
      idle: "No jobs started from this dashboard yet.",
      running: {
        CREATED: "Preparing the crawl. Stopping before the first checkpoint may require a new crawl.",
        RUNNING: "crawling…",
      }[job.task_state] || "starting crawl…",
      stopping: "stopping crawl…",
      interrupted: job.task_state === "CREATED"
        ? "Stopped during startup. Check for a saved checkpoint below."
        : "Crawl stopped. Only runs with a saved checkpoint can be resumed below.",
      completed: "Crawl finished.",
      failed: "Crawl failed. Check the output below.",
    }[job.state];
    stop.hidden = job.state !== "running";
    stop.disabled = false;
    if (busy) resume.open = false;
    resume.hidden = busy;
    results.hidden = busy || !job.task_id || (action
      ? job.state !== "completed"
      : !job.task_state || job.task_state === "CREATED");
    if (!results.hidden) {
      const query = new URLSearchParams({ task: job.task_id });
      if (job.goal_id) query.set("goal", job.goal_id);
      results.href = "#/dashboard?" + query;
    }
    showLog(job.lines);
    if (busy) {
      timer = setTimeout(refresh, 2000);
    } else if (job.id && job.id !== lastFinished) {
      lastFinished = job.id;
      document.dispatchEvent(new Event("crawl-finished"));
    }
  }

  async function refresh() {
    clearTimeout(timer);
    const request = ++sequence;
    try {
      const job = await fetchJob();
      if (request === sequence) render(job);
    } catch (error) {
      if (request !== sequence) return;
      status.textContent = error.message;
      timer = setTimeout(refresh, 3000);
    }
  }

  stop.onclick = async () => {
    if (!current || stop.disabled) return;
    stop.disabled = true;
    clearTimeout(timer);
    const request = ++sequence;
    try {
      await stopJob(current.token, current.id);
      if (request === sequence) await refresh();
    } catch (error) {
      if (request !== sequence) return;
      status.textContent = error.message;
      timer = setTimeout(refresh, 3000);
    }
  };

  bindResume(resume, refresh);
  page.addEventListener("revisit", refresh);
  return refresh();
}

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
  const sessions = form.querySelector("#resume-sessions");
  bindSelect(task);
  bindSelect(level);
  let token;
  let sequence = 0;

  panel.ontoggle = async () => {
    const request = ++sequence;
    if (!panel.open) return;
    fields.disabled = button.disabled = true;
    fields.hidden = true;
    status.classList.remove("error");
    status.textContent = "Checking saved runs…";
    try {
      const data = await resumeOptions();
      if (request !== sequence) return;
      token = data.token;
      if (!data.runs.length) {
        status.textContent = "No inactive runs with a compatible checkpoint.";
        return;
      }
      task.replaceChildren(...data.runs.map(run =>
        new Option([when(run.started), run.task_id, run.prompt.slice(0, 80)].join(" · "), run.task_id)));
      level.replaceChildren(new Option("Use checkpoint", ""), ...data.levels.map(value => new Option(value)));
      const saved = Object.entries(data.sessions).filter(([, item]) => item.exists);
      sessions.replaceChildren();
      checkboxes(sessions, "session", Object.fromEntries(saved.map(([name, item]) => [name, item.label])));
      fields.hidden = fields.disabled = button.disabled = false;
      status.textContent = "Continue from the last checkpoint with the remaining budget.";
    } catch (error) {
      if (request !== sequence) return;
      status.classList.add("error");
      status.textContent = error.message;
    }
  };

  form.onsubmit = async event => {
    event.preventDefault();
    if (button.disabled) return;
    const data = new FormData(form);
    fields.disabled = button.disabled = true;
    status.textContent = "Resuming…";
    try {
      await resumeJob(token, { task: task.value, "log-level": level.value, session: data.getAll("session") });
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
  const showLog = bindLog(page, "Crawl output", { color: true });
  let timer;
  let sequence = 0;
  let lastFinished;
  let current;

  function render(job) {
    current = job;
    const busy = job.state === "running" || job.state === "stopping";
    page.querySelector("#job-goal").textContent = job.prompt;
    page.querySelector("#job-stats").hidden = !job.task_id;
    page.querySelector("#job-task").textContent = job.task_id || "";
    page.querySelector("#job-time").textContent = job.seconds == null ? "—" : elapsed(job.seconds);
    page.querySelector("#job-pages").textContent = job.pages_fetched?.toLocaleString() ?? "—";
    page.querySelector("#job-tokens").textContent = job.tokens_used?.toLocaleString() ?? "—";
    status.textContent = {
      idle: "No crawls started from this dashboard yet.",
      running: {
        CREATED: "Preparing the crawl. Stopping before the first checkpoint may require a new crawl.",
        RUNNING: "Crawling…",
      }[job.task_state] || "Starting crawl…",
      stopping: "Stopping crawl…",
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
    results.hidden = busy || !job.task_id || !job.task_state || job.task_state === "CREATED";
    if (!results.hidden) results.href = "#/dashboard?task=" + encodeURIComponent(job.task_id);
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

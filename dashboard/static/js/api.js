async function api(path, signal, options) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(cancel, 15000);
  try {
    if (signal?.aborted) controller.abort();
    const r = await fetch(path, { ...options, cache: "no-store", signal: controller.signal });
    if (!r.ok) throw new Error((await r.json()).error || r.statusText);
    return await r.json();
  } catch (e) {
    if (controller.signal.aborted && !signal?.aborted) {
      throw new Error("request timed out; check that the dashboard server is running");
    }
    if (e instanceof TypeError) {
      throw new Error("cannot connect to the dashboard server; check that it is running");
    }
    throw e;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

export async function fetchRuns() {
  const { runs } = await api("/api/runs");
  return runs;
}

export function fetchRun(run, goalId, signal) {
  const base = `/api/run/${encodeURIComponent(run)}`;
  return api(goalId ? `${base}/${encodeURIComponent(goalId)}` : base, signal);
}

export async function fetchVersion() {
  const { version } = await api("/api/version");
  return version;
}

export function fetchSetup() {
  return api("/api/setup");
}

export function startInstall(token) {
  return api("/api/setup", undefined, { method: "POST", headers: { "X-Setup-Token": token } });
}

export function readSettings(section) {
  return api("/api/settings/" + section);
}

function post(path, token, data) {
  return api(path, undefined, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Setup-Token": token },
    body: JSON.stringify(data),
  });
}

export function writeSettings(section, token, data) {
  return post("/api/settings/" + section, token, data);
}

export function crawlOptions() {
  return api("/api/crawl-options");
}

export function managePreset(token, action, name, task) {
  return post("/api/presets", token, { action, name, task });
}

export function startCrawl(token, data) {
  return post("/api/jobs", token, data);
}

export function fetchJob() {
  return api("/api/jobs");
}

export function stopJob(token, id) {
  return post("/api/jobs/stop", token, { id });
}

export function resumeOptions() {
  return api("/api/jobs/resume");
}

export function resumeJob(token, data) {
  return post("/api/jobs/resume", token, data);
}

export function runAction(command, token, data) {
  return post("/api/jobs/" + command, token, data);
}

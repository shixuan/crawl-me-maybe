import { readSettings, writeSettings } from "../api.js";
import { bindSelect } from "../select.js";

const busy = new Set(["opening", "waiting", "saving", "cancelling"]);

function failure({ error, port }) {
  const messages = {
    browser_unavailable: port
      ? "Could not connect. Check the debugging port and profile."
      : "Could not open Chromium. Check browser support and your desktop display.",
    desktop_missing: "Chrome or Edge was not found. Install one of them and try again.",
    desktop_unavailable: "Could not start or connect to the local browser. Check desktop access and local networking.",
    dependency_missing: "Browser support is missing.",
    session_unreadable: "Keep the browser and login tab open until saving finishes.",
    session_empty: "No cookies found. Log in before saving.",
    login_timeout: "Login timed out. Start again.",
    session_exists: "A session file already exists. Refresh and confirm replacement.",
    session_io: "Could not save the session. Check project permissions.",
  };
  return messages[error] || "Could not complete login. Check the browser and try again.";
}

export function initSessions() {
  const form = document.querySelector("#session-settings");
  const { source, port, replace } = form.elements;
  const fields = form.querySelector("fieldset");
  const status = form.querySelector('[role="status"]');
  const submit = form.querySelector('[type="submit"]');
  const cancel = form.querySelector("#cancel-login");
  const info = form.querySelector("#session-info");
  const syncSource = bindSelect(source);
  const help = form.querySelector("#login-help");
  const options = form.querySelector("#login-options");
  const desktop = form.querySelector("#launch-desktop");
  const dependencies = form.querySelector("#browser-deps");
  let token, snapshot, timer;
  let sequence = 0;

  function showMethod(cdp) {
    const { state, error } = snapshot;
    const running = busy.has(state);
    const missing = error === "dependency_missing";
    form.querySelector("#cdp-options").hidden = port.disabled = !cdp;
    dependencies.hidden = !missing && !(error === "browser_unavailable" && !snapshot.port);
    help.hidden = cdp || missing || (running && state !== "waiting");
    options.hidden = running;
    form.querySelector("#cancel-hint").hidden = !running;
    submit.textContent = running ? "save" : cdp ? "connect" : "open browser";
  }

  function describe() {
    const platform = snapshot.platforms[source.value];
    info.textContent = "Required for " + platform.required_for.join(" and ") + " · " + platform.path;
    replace.checked = false;
    replace.closest("label").hidden = !platform.exists || busy.has(snapshot.state);
    replace.required = platform.exists;
    replace.disabled = !platform.exists;
  }

  function render(data) {
    const { state, platforms } = data;
    const running = busy.has(state);
    const selected = running ? data.source : source.value || data.source;
    if (data.port) port.value = data.port;
    if (state === "saved" || state === "opening") help.open = false;
    if (state === "failed" && (data.desktop || (!data.port && ["browser_unavailable", "session_empty"].includes(data.error)))) {
      help.open = true;
    }
    if (!snapshot || !running) {
      source.replaceChildren(...Object.entries(platforms).map(([name, platform]) =>
        new Option(platform.label + (platform.exists ? " · saved" : ""), name)
      ));
    }
    snapshot = data;
    if (selected) source.value = selected;
    syncSource();
    describe();
    fields.disabled = running;
    cancel.hidden = state !== "opening" && state !== "waiting";
    cancel.disabled = desktop.disabled = false;
    submit.disabled = running && state !== "waiting";
    showMethod(!!data.port && (running || state === "failed"));
    status.classList.toggle("error", state === "failed");
    status.textContent = {
      opening: data.desktop ? "opening Chrome or Edge…" : data.port ? "connecting…" : "opening browser…",
      waiting: "Finish logging in, then choose save.",
      saving: "saving session…",
      cancelling: "cancelling…",
      cancelled: "Cancelled. No changes saved.",
      saved: "Saved " + (platforms[data.source]?.path || ""),
      failed: failure(data),
    }[state] || "";
    if (running) timer = setTimeout(() => request(), 1000);
  }

  async function request(data) {
    clearTimeout(timer);
    const requestId = ++sequence;
    if (data || !snapshot) submit.disabled = cancel.disabled = fields.disabled = desktop.disabled = true;
    try {
      const result = data
        ? await writeSettings("sessions", token, data)
        : await readSettings("sessions");
      if (requestId !== sequence) return;
      if (result.token) token = result.token;
      render(result.data);
    } catch (error) {
      if (requestId !== sequence) return;
      // Never retry an action automatically. Read the latest state first.
      fields.disabled = true;
      snapshot = null;
      status.classList.add("error");
      status.textContent = error.message;
      cancel.hidden = help.hidden = true;
      submit.disabled = false;
      submit.textContent = "refresh";
    }
  }

  function switchMethod(cdp) {
    help.open = false;
    status.textContent = "";
    status.classList.remove("error");
    showMethod(cdp);
    if (snapshot.error !== "dependency_missing") dependencies.hidden = true;
  }

  source.onchange = () => {
    switchMethod(false);
    describe();
  };
  function startLogin(useDesktop = false) {
    const data = { action: "start", source: source.value, replace: replace.checked };
    if (useDesktop) data.desktop = true;
    else if (!port.disabled) data.port = port.valueAsNumber;
    request(data);
  }

  desktop.onclick = () => {
    if (form.reportValidity()) startLogin(true);
  };
  form.querySelector("#use-cdp").onclick = () => switchMethod(true);
  form.querySelector("#use-new").onclick = () => switchMethod(false);
  cancel.onclick = () => request({ action: "cancel", id: snapshot.id });
  form.onsubmit = event => {
    event.preventDefault();
    if (!snapshot) return request();
    if (snapshot.state === "waiting") return request({ action: "save", id: snapshot.id });
    if (busy.has(snapshot.state)) return;
    startLogin();
  };
  return request();
}

import { fetchSetup, startInstall } from "./api.js";

const setup = document.querySelector("#setup");
const heading = setup.querySelector("h2");
const button = setup.querySelector("button");
const runtime = setup.querySelector("#runtime");
const status = setup.querySelector("#status");
const log = setup.querySelector("#log");

function render({ state, python, lines, error }) {
  setup.hidden = false;
  runtime.textContent = "Python " + python;
  const follow = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
  log.hidden = state === "idle";
  heading.textContent = {
    idle: "Install crawl me maybe?",
    failed: "Installation failed",
    installing: "Installing crawl me maybe",
    starting: "Installing crawl me maybe",
  }[state];
  const output = lines.join("\n");
  if (log.textContent !== output) log.textContent = output;
  if (follow) log.scrollTop = log.scrollHeight;
  status.textContent = {
    idle: error || "",
    failed: "Check the log below and retry.",
    installing: "Installing…",
    starting: "Checking installation…",
  }[state];
}

function waitForClick(label) {
  button.textContent = label;
  button.hidden = false;
  button.disabled = false;
  return new Promise(resolve => {
    button.onclick = () => {
      button.disabled = true;
      button.onclick = null;
      resolve();
    };
  });
}

const pause = () => new Promise(resolve => setTimeout(resolve, 700));

async function readStatus(installing) {
  // A successful install briefly releases the port while switching interpreters.
  for (let attempt = 0; ; attempt++) {
    try {
      return await fetchSetup();
    } catch (error) {
      if (installing && attempt < 19) {
        await pause();
        continue;
      }
      setup.hidden = false;
      status.textContent = error.message;
      await waitForClick("retry");
    }
  }
}

export async function ensureSetup() {
  let snapshot = await readStatus(false);
  if (snapshot.state === "ready") {
    setup.remove();
    return true;
  }

  while (snapshot.state !== "ready") {
    render(snapshot);
    if (snapshot.state === "idle" || snapshot.state === "failed") {
      await waitForClick(snapshot.state === "failed" ? "retry" : "install");
      render({ ...snapshot, state: "installing", lines: ["Starting installation…"] });
      try {
        snapshot = await startInstall(snapshot.token);
      } catch (error) {
        // The server may already have accepted the request. Never replay a POST.
        snapshot = await readStatus(true);
        if (snapshot.state === "idle") snapshot.error = error.message;
      }
      continue;
    }
    button.hidden = false;
    button.disabled = true;
    button.textContent = "install";
    await pause();
    snapshot = await readStatus(true);
  }

  heading.textContent = "Installation complete";
  status.textContent = "Refresh to open the dashboard.";
  await waitForClick("refresh");
  location.reload();
  return false;
}

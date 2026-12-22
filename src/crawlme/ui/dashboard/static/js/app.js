import { initCrawl } from "./crawl.js";
import { initJobs } from "./jobs.js";
import { initDashboard } from "./dashboard.js";
import { bindNavigation } from "./navigation.js";
import { ensureSetup } from "./setup.js";
import { initModel } from "./settings/model.js";
import { initAdvanced } from "./settings/advanced.js";
import { initSessions } from "./settings/sessions.js";
import { initEnv } from "./settings/env.js";

if (await ensureSetup()) {
  document.querySelector("#menu").hidden = false;
  bindNavigation({
    dashboard: initDashboard,
    new: initCrawl,
    jobs: initJobs,
    "settings/model": initModel,
    "settings/env": initEnv,
    "settings/sessions": initSessions,
    "settings/advanced": initAdvanced,
  });
}

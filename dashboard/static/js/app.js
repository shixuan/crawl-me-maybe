import { initDashboard } from "./dashboard.js";
import { bindNavigation } from "./navigation.js";
import { ensureSetup } from "./setup.js";

if (await ensureSetup()) {
  document.querySelector("#menu").hidden = false;
  bindNavigation({ dashboard: initDashboard });
}

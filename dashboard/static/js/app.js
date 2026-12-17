import { initDashboard } from "./dashboard.js";
import { bindNavigation } from "./navigation.js";

// Measure the title in em so the mobile layout can fit the loaded font.
document.fonts?.ready.then(() => {
  const title = document.querySelector(".wordmark");
  const range = document.createRange();
  range.selectNodeContents(title);
  const widthEm = range.getBoundingClientRect().width / parseFloat(getComputedStyle(title).fontSize);
  if (widthEm > 0) title.style.setProperty("--title-width-em", widthEm);
});

bindNavigation({ dashboard: initDashboard });

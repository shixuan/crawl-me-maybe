import { fetchJob } from "./api.js";
import { bindLog } from "./log.js";

export function initJobs() {
  const page = document.querySelector("#jobs");
  const goal = page.querySelector("#job-goal");
  const status = page.querySelector('[role="status"]');
  const showLog = bindLog(page, "Crawl output");
  let timer;
  let sequence = 0;
  let lastFinished;

  async function refresh() {
    clearTimeout(timer);
    const request = ++sequence;
    try {
      const job = await fetchJob();
      if (request !== sequence) return;
      goal.textContent = job.prompt;
      status.textContent = {
        idle: "No crawls started from this dashboard yet.",
        running: "Crawling…",
        completed: "Crawl finished. Open the dashboard to review results.",
        failed: "Crawl failed. Check the output below.",
      }[job.state];
      showLog(job.lines);
      if (job.state === "running") {
        timer = setTimeout(refresh, 1000);
      } else if (job.id && job.id !== lastFinished) {
        lastFinished = job.id;
        document.dispatchEvent(new Event("crawl-finished"));
      }
    } catch (error) {
      status.textContent = error.message;
    }
  }

  page.addEventListener("revisit", refresh);
  return refresh();
}

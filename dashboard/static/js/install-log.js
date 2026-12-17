// Keep the same log when a form retries loading after a lost connection.
export function installLog(container) {
  let log = container.querySelector(".setup-output pre");
  if (!log) {
    const output = document.createElement("div");
    output.className = "setup-output";
    log = document.createElement("pre");
    log.className = "card";
    log.setAttribute("aria-label", "Installation log");
    log.tabIndex = 0;
    log.hidden = true;
    output.append(log);
    container.append(output);
  }

  return lines => {
    const follow = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
    log.hidden = !lines.length;
    const text = lines.join("\n");
    if (log.textContent !== text) log.textContent = text;
    if (follow) log.scrollTop = log.scrollHeight;
  };
}

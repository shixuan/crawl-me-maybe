// Keep the same log when a form retries loading after a lost connection.
export function bindLog(container, label = "Installation log") {
  let log = container.querySelector(".log-output pre");
  if (!log) {
    const output = document.createElement("div");
    output.className = "log-output";
    log = document.createElement("pre");
    log.className = "card";
    log.setAttribute("aria-label", label);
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

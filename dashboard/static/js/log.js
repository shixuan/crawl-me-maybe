// Interpret foreground colors only. Log messages remain literal text.
function renderColors(log, text) {
  const output = document.createDocumentFragment();
  let color = "";
  let start = 0;
  function append(part) {
    if (!part) return;
    if (!color) return output.append(part);
    const span = document.createElement("span");
    span.className = "ansi-" + color;
    span.textContent = part;
    output.append(span);
  }
  for (const match of text.matchAll(/\x1b\[([\d;]*)m/g)) {
    append(text.slice(start, match.index));
    for (const code of match[1].split(";")) {
      if (!code || code === "0" || code === "39") color = "";
      else if (/^(3[0-7]|9[0-7])$/.test(code)) color = code;
    }
    start = match.index + match[0].length;
  }
  append(text.slice(start));
  log.replaceChildren(output);
}

// Keep the same log when a form retries loading after a lost connection.
export function bindLog(container, label = "Installation log", { color = false } = {}) {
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

  let previous;
  return lines => {
    const follow = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
    log.hidden = !lines.length;
    const text = lines.join("\n");
    if (text === previous) return;
    previous = text;
    if (color) renderColors(log, text);
    else log.textContent = text;
    if (follow) log.scrollTop = log.scrollHeight;
  };
}

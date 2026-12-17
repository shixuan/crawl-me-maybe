/* Keep selects as the value source while rendering their choices as buttons. */
export function bindSelects() {
  const dropdowns = Array.from(document.querySelectorAll(".filters select.select"), enhance);
  document.addEventListener("click", event => {
    for (const { wrap, close } of dropdowns) {
      if (!wrap.contains(event.target)) close();
    }
  });
}

function enhance(select) {
  const wrap = document.createElement("div");
  wrap.className = "dropdown";
  wrap.id = `${select.id}-dropdown`;
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "select";
  const value = document.createElement("span");
  value.className = "select-label";
  trigger.append(value);
  trigger.setAttribute("role", "combobox");
  const menu = document.createElement("div");
  menu.className = "select-menu";
  menu.id = `${select.id}-choices`;
  menu.setAttribute("role", "listbox");
  trigger.setAttribute("aria-controls", menu.id);
  select.before(wrap);
  wrap.append(trigger, menu);

  let active;

  function highlight(option) {
    active?.classList.remove("active");
    active = option;
    if (!active) {
      trigger.removeAttribute("aria-activedescendant");
      return;
    }
    trigger.setAttribute("aria-activedescendant", active.id);
    active.classList.add("active");
    active.scrollIntoView({ block: "nearest" });
  }

  function close() {
    highlight(null);
    menu.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
  }

  function sync() {
    wrap.hidden = select.hidden;
    value.textContent = select.selectedOptions[0]?.textContent || "choose";
    const label = select.closest("label")?.querySelector("span")?.textContent || select.id;
    trigger.setAttribute("aria-label", `${label}: ${trigger.textContent}`);
    menu.setAttribute("aria-label", label);
    menu.replaceChildren();
    for (const option of select.options) {
      const button = document.createElement("button");
      button.id = menu.id + "-" + option.index;
      button.type = "button";
      button.tabIndex = -1;
      button.onmousedown = event => event.preventDefault();
      button.className = "select-option";
      button.textContent = option.textContent;
      button.disabled = option.disabled;
      button.setAttribute("role", "option");
      button.setAttribute("aria-selected", String(option.selected));
      button.onclick = () => {
        select.value = option.value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
        close();
      };
      menu.append(button);
    }
    close();
  }

  function open() {
    menu.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
  }

  trigger.onclick = () => menu.hidden ? open() : close();
  trigger.onkeydown = event => {
    const key = event.key;
    if (key === "Escape" && !menu.hidden) {
      event.preventDefault();
      close();
    } else if ((key === "Enter" || key === " ") && active) {
      event.preventDefault();
      active.click();
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(key)) {
      event.preventDefault();
      open();
      const choices = [...menu.querySelectorAll("button:not(:disabled)")];
      const current = active || menu.querySelector('[aria-selected="true"]');
      const index = choices.indexOf(current);
      const last = choices.length - 1;
      const next = key === "Home" ? 0 : key === "End" ? last
        : key === "ArrowDown" ? Math.min(index + 1, last) : Math.max(index - 1, 0);
      highlight(choices[next]);
    }
  };
  wrap.addEventListener("focusout", event => {
    if (!wrap.contains(event.relatedTarget)) close();
  });
  select.addEventListener("change", sync);
  new MutationObserver(sync).observe(select, { childList: true, subtree: true, attributes: true });
  sync();
  return { wrap, close };
}

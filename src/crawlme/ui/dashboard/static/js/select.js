// One open listbox at a time, including controls on lazily initialized pages.
let closeOpenMenu;

function positionMenu(trigger, menu) {
  const box = trigger.getBoundingClientRect();
  const viewport = window.visualViewport;
  const top = viewport?.offsetTop || 0;
  const above = box.top - top;
  const below = top + (viewport?.height || window.innerHeight) - box.bottom;
  const flip = above > below && below < Math.min(menu.scrollHeight, 300) + 16;
  menu.classList.toggle("above", flip);
  menu.style.maxHeight = Math.min(300, Math.max(80, (flip ? above : below) - 16)) + "px";
}

function nextOption(menu, active, key) {
  const choices = [...menu.querySelectorAll('[role="option"]:not([aria-disabled])')];
  if (key === "Home") return choices[0];
  if (key === "End") return choices.at(-1);
  const index = choices.indexOf(active || menu.querySelector('[aria-selected="true"]'));
  const step = key === "ArrowDown" ? 1 : -1;
  return choices[Math.max(0, Math.min(index + step, choices.length - 1))];
}

// A select owns its options and value. A text input accepts free text and
// asks for suggestions only when the user opens or filters the menu.
export function bindSelect(control, suggestions) {
  const editable = !!suggestions;
  const id = control.id || control.name;
  const parent = control.closest("label");
  const caption = parent?.querySelector(".field-label") || parent?.firstChild;
  const label = control.getAttribute("aria-label") || caption?.textContent.trim() || id;
  const wrap = document.createElement("div");
  wrap.className = "dropdown";
  wrap.id = id + "-dropdown";
  control.before(wrap);

  const trigger = editable ? control : document.createElement("button");
  if (!editable) {
    trigger.type = "button";
    trigger.id = id + "-trigger";
    control.classList.add("select-source");
  } else {
    trigger.setAttribute("aria-autocomplete", "list");
  }
  trigger.classList.add("select");
  trigger.setAttribute("role", "combobox");
  trigger.setAttribute("aria-label", label);
  const menu = document.createElement("div");
  menu.className = "select-menu";
  menu.id = id + "-choices";
  menu.setAttribute("role", "listbox");
  menu.setAttribute("aria-label", label);
  trigger.setAttribute("aria-controls", menu.id);
  wrap.append(trigger, menu);

  const reposition = () => positionMenu(trigger, menu);
  let active;
  function highlight(item) {
    active?.classList.remove("active");
    active = item;
    if (!item) {
      trigger.removeAttribute("aria-activedescendant");
      return;
    }
    trigger.setAttribute("aria-activedescendant", item.id);
    item.classList.add("active");
    item.scrollIntoView({ block: "nearest" });
  }

  function close() {
    highlight(null);
    menu.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (closeOpenMenu === close) {
      closeOpenMenu = null;
      window.visualViewport?.removeEventListener("resize", reposition);
      document.removeEventListener("pointerdown", outside);
    }
  }

  function outside(event) {
    if (!wrap.contains(event.target)) close();
  }

  function sync() {
    close();
    wrap.hidden = control.hidden;
    trigger.disabled = control.disabled;
    if (!editable) trigger.textContent = control.selectedOptions[0]?.textContent || "choose";
    else trigger.classList.toggle("no-options", !suggestions().length);
  }

  function choose(item) {
    control.value = item.dataset.value;
    close();
    control.dispatchEvent(new Event("input", { bubbles: true }));
    control.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function open(query = "") {
    closeOpenMenu?.();
    const search = query.toLowerCase();
    const choices = editable
      ? suggestions().filter(name => name.toLowerCase().includes(search))
      : Array.from(control.options);
    if (!choices.length) return;

    menu.replaceChildren(...choices.map((choice, index) => {
      const item = document.createElement("div");
      item.id = menu.id + "-" + index;
      item.className = "select-option";
      item.textContent = editable ? choice : choice.label;
      item.dataset.value = editable ? choice : choice.value;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(item.dataset.value === control.value));
      if (choice.disabled) item.setAttribute("aria-disabled", "true");
      return item;
    }));

    closeOpenMenu = close;
    window.visualViewport?.addEventListener("resize", reposition);
    document.addEventListener("pointerdown", outside);
    trigger.setAttribute("aria-expanded", "true");
    menu.hidden = false;
    reposition();
    menu.scrollTop = 0;
    const selected = menu.querySelector('[aria-selected="true"]');
    if (selected) menu.scrollTop = selected.offsetTop - menu.clientHeight / 2;
  }

  menu.onmousedown = event => event.preventDefault();
  menu.onclick = event => {
    event.preventDefault();
    const item = event.target.closest('[role="option"]:not([aria-disabled])');
    if (item) choose(item);
  };
  trigger.onclick = () => menu.hidden ? open() : close();
  trigger.onblur = close;
  if (editable) trigger.oninput = event => {
    if (event.isTrusted) open(control.value);
  };
  trigger.onkeydown = event => {
    if (event.isComposing) return;
    const key = event.key;
    if (key === "Escape" && !menu.hidden) {
      event.preventDefault();
      close();
    } else if (active && (key === "Enter" || (!editable && key === " "))) {
      event.preventDefault();
      choose(active);
    } else if (key === "ArrowDown" || key === "ArrowUp" || (!editable && ["Home", "End"].includes(key))) {
      event.preventDefault();
      if (menu.hidden) open();
      if (!menu.hidden) highlight(nextOption(menu, active, key));
    }
  };
  if (!editable) {
    control.addEventListener("change", sync);
    new MutationObserver(sync).observe(control, { childList: true, subtree: true, attributes: true });
  }
  sync();
  return sync;
}

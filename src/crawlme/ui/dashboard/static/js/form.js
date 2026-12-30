// Keep the submit button locked until the form has loaded or a write has finished.
export async function bindForm(selector, load) {
  const form = document.querySelector(selector);
  const fields = form.querySelector("fieldset");
  const button = form.querySelector('button[type="submit"]');
  const status = form.querySelector('[role="status"]');
  const action = button.textContent;
  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle("error", error);
  }
  let submit;
  async function run() {
    const data = submit ? new FormData(form) : null;
    fields.disabled = button.disabled = true;
    message(submit ? "" : "loading…");
    try {
      if (submit) await submit(data);
      else submit = await load(form, fields, message);
    } catch (error) {
      message(error.message, true);
    } finally {
      fields.disabled = !submit;
      button.disabled = false;
      button.textContent = submit ? action : "retry";
    }
  }
  form.onsubmit = event => {
    event.preventDefault();
    if (!button.disabled) run();
  };
  form.oninput = () => message("");
  await run();
}

export function checkboxes(container, name, items) {
  const selected = new Set([...container.querySelectorAll(":checked")].map(input => input.value));
  container.replaceChildren();
  for (const [value, text] of Object.entries(items)) {
    const label = document.createElement("label");
    label.className = "check";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = name;
    input.value = value;
    input.checked = selected.has(value);
    label.append(input, text);
    container.append(label);
  }
}

export function setNumberRules(input, { type, minimum, exclusiveMinimum, maximum }) {
  input.type = "number";
  input.step = type === "integer" ? "1" : "any";
  if (minimum != null) input.min = String(minimum);
  if (maximum != null) input.max = String(maximum);
  if (exclusiveMinimum != null) {
    const validate = () => input.setCustomValidity(input.valueAsNumber <= exclusiveMinimum
      ? `Enter a value greater than ${exclusiveMinimum}.` : "");
    input.addEventListener("input", validate);
    validate();
  }
}

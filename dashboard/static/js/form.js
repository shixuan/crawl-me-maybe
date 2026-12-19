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
    message(submit ? "" : "Loading…");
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

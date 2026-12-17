import { installLog } from "../install-log.js";
import { readSettings, writeSettings } from "../api.js";
import { bindForm } from "./form.js";

export function initEnv() {
  return bindForm("env", async (form, fields, message) => {
    const [{ data, token }, current] = await Promise.all([readSettings("sources"), readSettings("env")]);
    const showLog = installLog(form);
    fields.replaceChildren();
    for (const [name, source] of Object.entries(data)) {
      const label = document.createElement("label");
      label.className = "check";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = name;
      const text = document.createElement("span");
      const detail = document.createElement("small");
      detail.textContent = source.components.join(", ");
      text.append(source.label, detail);
      label.append(checkbox, text);
      fields.append(label);
    }
    async function monitor(snapshot) {
      while (true) {
        showLog(snapshot.lines);
        if (snapshot.state !== "installing") break;
        message("Installing…");
        await new Promise(resolve => setTimeout(resolve, 700));
        snapshot = (await readSettings("env")).data;
      }
      const failed = snapshot.state === "failed";
      message(failed ? "Installation failed. Check the log and retry." :
        snapshot.state === "complete" ? "Installed in .venv." : "", failed);
    }
    await monitor(current.data);
    fields.onchange = () => showLog([]);
    return async () => {
      const sources = [...fields.querySelectorAll("input:checked")].map(input => input.value);
      if (!sources.length) return message("Choose at least one source.", true);
      message("Installing…");
      showLog(["Starting installation…"]);
      try {
        const result = await writeSettings("env", token, { sources });
        await monitor(result.data);
      } catch (error) {
        showLog([]);
        throw error;
      }
    };
  });
}

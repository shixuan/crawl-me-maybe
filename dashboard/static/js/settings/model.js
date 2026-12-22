import { bindSelect } from "../select.js";
import { readSettings, writeSettings } from "../api.js";
import { bindForm } from "../form.js";

export function initModel() {
  return bindForm("#model-settings", async (form, fields, message) => {
    const { data, token } = await readSettings("model");
    const { provider, model, base, key, remove } = form.elements;
    const { data: catalog } = await readSettings("catalog").catch(() => ({ data: {} }));
    for (const name of Object.keys(catalog)) provider.add(new Option(name, name));

    const syncProvider = bindSelect(provider);
    const syncModel = bindSelect(model, () => catalog[provider.value] || []);

    function updateOptions() {
      syncModel();
      model.placeholder = provider.value ? "choose or enter a model" : "openai/gpt-4o-mini";
      model.required = !!provider.value;
    }

    function populate(saved) {
      provider.value = Object.hasOwn(catalog, saved.provider) ? saved.provider : "";
      syncProvider();
      updateOptions();
      model.value = provider.value ? saved.model : saved.id;
      base.value = saved.base;
      key.value = "";
      key.disabled = remove.checked = false;
      key.placeholder = saved.has_key ? "key saved" : "no key saved";
      remove.closest("label").hidden = !saved.has_key;
    }

    populate(data);
    provider.onchange = () => {
      model.value = base.value = key.value = "";
      updateOptions();
    };
    remove.onchange = () => {
      key.disabled = remove.checked;
      key.value = "";
    };
    message(Object.keys(catalog).length ? "" : "Catalog unavailable. Enter a custom model ID.");
    return async () => {
      const changes = { provider: provider.value, model: model.value, base: base.value };
      if (remove.checked || key.value.trim()) changes.key = key.value.trim();
      const result = await writeSettings("model", token, changes);
      populate(result.data);
      message("Saved to .env.");
    };
  });
}

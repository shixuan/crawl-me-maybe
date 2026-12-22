// Native dialogs pick the first focusable child. Keep controls out of that
// initial selection, then make them available for normal keyboard navigation.
export function openDialog(dialog) {
  const controls = [...dialog.children].filter(child => !child.inert);
  for (const child of controls) child.inert = true;
  try {
    dialog.showModal();
  } finally {
    for (const child of controls) child.inert = false;
  }
}

export function bindTooltips(dialog) {
  dialog.addEventListener("click", event => {
    if (event.target.closest(".info-tip")) return;
    const active = dialog.querySelector('.info-button[aria-expanded="true"]');
    const info = event.target.closest(".info-button");
    active?.setAttribute("aria-expanded", "false");
    if (event.pointerType === "mouse" && matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    if (info && info !== active) info.setAttribute("aria-expanded", "true");
  });
  dialog.addEventListener("close", () => {
    dialog.querySelector('.info-button[aria-expanded="true"]')?.setAttribute("aria-expanded", "false");
  });
}

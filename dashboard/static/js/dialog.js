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

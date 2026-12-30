export function escape(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

export function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso).slice(0, 16).replace("T", " ");
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const WHEN_LABELS = { open: "ongoing", later: "upcoming", undated: "validity unknown", over: "past" };

function day(iso) {
  const d = new Date(`${iso}T00:00:00`);
  return isNaN(d) ? iso : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function runsFor(r) {
  // Said the way the page said it, one end or two.
  if (r.starts_on && r.ends_on) {
    return r.starts_on === r.ends_on ? day(r.ends_on) : `${day(r.starts_on)} to ${day(r.ends_on)}`;
  }
  if (r.ends_on) return `until ${day(r.ends_on)}`;
  if (r.starts_on) return `from ${day(r.starts_on)}`;
  return "";
}

const TITLE_KEY = " title"; // not a legal field name, so it cannot collide
const ANY_FIELD = " any"; // same trick: cannot collide with a real field

// Retain cross-run controls only when the new goal can still apply them.
export function resultState(data, previous, sameGoal = false) {
  const timeEnabled = data.time_enabled ?? data.rows.some(r => r.starts_on || r.ends_on);
  const field = previous?.hasField;
  const valid = field === ANY_FIELD ? data.fields.length > 0 : data.fields.includes(field);
  const keep = sameGoal ? previous : null;
  return {
    goal: data.goals?.find(goal => goal.goal_id === data.goal_id),
    rows: data.rows,
    groups: data.groups || [],
    classifications: data.classifications || [],
    timeEnabled,
    headline: keep?.headline ?? data.fields[0] ?? TITLE_KEY,
    classes: keep?.classes ?? new Set(["RELEVANT"]),
    whens: keep?.timeEnabled === timeEnabled ? keep.whens : new Set(timeEnabled ? ["open", "later", "undated"] : []),
    hasField: valid ? field : "",
    query: previous?.query ?? "",
    sort: previous?.sort ?? "published",
    during: previous?.during ?? "",
    baselineUrls: keep?.baselineUrls ?? null,
    newOnly: keep?.newOnly ?? false,
  };
}

function horizonISO(during) {
  if (!during) return "";
  const d = new Date();
  d.setDate(d.getDate() + Number(during));
  // Built from the local parts on purpose. toISOString would convert to
  // UTC first, which moves the line a day for anyone west of it.
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function whenOf(r) {
  if (r.members) {
    const dates = r.members.map(whenOf);
    if (dates.every(w => w === "over")) return "over";
    if (dates.includes("open")) return "open";
    if (dates.includes("undated")) return "undated";
    return "later";
  }
  return r.when;
}

function withinHorizon(r, horizon) {
  return !horizon ||
    (r.members || [r]).some(m => !m.starts_on || m.starts_on <= horizon);
}

function sourceUrls(row) {
  return row.source_urls?.length ? row.source_urls : row.url ? [row.url] : [];
}

function groupedRows(state) {
  const filtered = state.newOnly && state.baselineUrls;
  const rows = filtered
    ? state.rows.filter(row => sourceUrls(row).some(url => !state.baselineUrls.has(url)))
    : state.rows;
  const byId = new Map(rows.map(r => [r.item_id || r.analysis_id, r]));
  const assigned = new Set();
  const groups = [];
  for (const g of state.groups) {
    const members = g.members.map(id => byId.get(id));
    if (members.some(m => !m)) continue;
    members.forEach(m => assigned.add(m.item_id || m.analysis_id));
    if (members.length === 1) { groups.push(members[0]); continue; }
    groups.push({
      members, title: groupTitle(members, state.headline), summary: g.overview, classification: "RELEVANT",
      published_at: members.map(m => m.published_at || "").sort().at(-1),
      ends_on: members.every(m => m.ends_on === members[0].ends_on) ? members[0].ends_on : "",
    });
  }
  return [...groups, ...rows.filter(r => !assigned.has(r.item_id || r.analysis_id))];
}

function valueOf(field) {
  // A field is {value, evidence}; older rows may hold the bare value.
  return field && typeof field === "object" ? field.value : field;
}

function visible(state, candidates) {
  const q = state.query.trim().toLowerCase();
  let rows = candidates;
  if (state.classes.size) rows = rows.filter((r) => state.classes.has(r.classification));
  if (state.timeEnabled && state.whens.size) rows = rows.filter((r) => state.whens.has(whenOf(r)));
  if (state.hasField === ANY_FIELD) {
    rows = rows.filter((r) => (r.members || [r]).some(m => Object.keys(m.extracted || {}).length));
  } else if (state.hasField) {
    // A field is present when it survived the evidence check, which is
    // what makes "only the ones with a launch date" a claim about the
    // pages rather than about the model's willingness to guess.
    rows = rows.filter((r) => (r.members || [r]).some(m => valueOf((m.extracted || {})[state.hasField])));
  }
  if (q) {
    rows = rows.filter((r) => {
      const hay = [r.summary, ...(r.members || [r]).flatMap(m => [
        m.title, m.summary, m.url, m.text,
        ...(m.tags || []),
        ...Object.entries(m.extracted || {}).flatMap(([k, v]) => [k, valueOf(v), v && v.evidence]),
      ])];
      return hay.some((s) => typeof s === "string" && s.toLowerCase().includes(q));
    });
  }
  const headline = state.headline;
  const by = {
    published: (a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")),
    title: (a, b) => String(headlineOf(a, headline)).localeCompare(String(headlineOf(b, headline))),
    // Soonest first, and anything with no end after everything that has one.
    ends: (a, b) => (a.ends_on || "9999").localeCompare(b.ends_on || "9999"),
  }[state.sort];
  return [...rows].sort(by);
}

function groupTitle(members, headline) {
  const counts = new Map();
  for (const member of members) {
    const value = headline === TITLE_KEY ? member.title : valueOf(member.extracted?.[headline]);
    const title = String(value ?? "").trim();
    if (!title) continue;
    const key = title.toLowerCase();
    if (!counts.has(key)) counts.set(key, { title, count: 0 });
    counts.get(key).count++;
  }

  // Map iteration follows source order, so the first spelling wins ties.
  let best;
  for (const candidate of counts.values()) {
    if (!best || candidate.count > best.count) best = candidate;
  }
  return best?.title || members.find(m => m.title?.trim())?.title.trim() || "";
}

function headlineOf(r, headline) {
  const chosen = headline === TITLE_KEY ? null : valueOf((r.extracted || {})[headline]);
  return chosen || r.title || r.url || r.url_key;
}

function newSourceUrls(rows, baselineUrls) {
  return new Set(rows.flatMap(sourceUrls).filter(url => !baselineUrls.has(url)));
}

export function buildResults(state) {
  const grouped = groupedRows(state);
  const horizon = state.timeEnabled ? horizonISO(state.during) : "";
  const candidates = grouped.filter(row => withinHorizon(row, horizon));
  const rows = visible(state, candidates);
  const classes = new Map();
  const times = new Map();
  for (const row of grouped) {
    classes.set(row.classification, (classes.get(row.classification) || 0) + 1);
  }
  if (state.timeEnabled) {
    for (const row of candidates) {
      const status = whenOf(row);
      times.set(status, (times.get(status) || 0) + 1);
    }
  }
  return {
    rows, classes, times, total: grouped.length,
    pages: new Set(state.rows.map(r => r.url_key || r.url)).size,
    items: state.rows.filter(r => r.classification === "RELEVANT").length,
    withFields: rows.filter(r => (r.members || [r]).some(m => Object.keys(m.extracted || {}).length)).length,
  };
}

export { TITLE_KEY, ANY_FIELD, groupedRows, sourceUrls, newSourceUrls, headlineOf, whenOf, valueOf };

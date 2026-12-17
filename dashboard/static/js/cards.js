import { escape, when, runsFor, WHEN_LABELS } from "./format.js";
import { headlineOf, sourceUrls, valueOf } from "./results.js";

const $ = sel => document.querySelector(sel);

function headerDetail(r) {
  if (r.classification === "IRRELEVANT") return '<span class="class-tag">irrelevant</span>';
  const dates = runsFor(r);
  return dates ? `<span class="when-range">${escape(dates)}</span>` : "";
}

function card(r, options) {
  const el = document.createElement("article");
  el.className = "result";

  // Every field keeps its row even when its value is also the headline:
  // the headline is for scanning, the row carries the evidence, and the
  // evidence is the only reason to trust either of them.
  const fields = Object.entries(r.extracted || {})
    .map(([name, v]) => {
      const evidence = v && v.evidence ? `<div class="evidence">${escape(v.evidence)}</div>` : "";
      return `<div class="field-row">
        <div class="field-name">${escape(name.replace(/_/g, " "))}</div>
        <div class="field-value">${escape(valueOf(v))}</div>
        ${evidence}
      </div>`;
    })
    .join("");

  const tags = (r.tags || []).map((t) => `<span class="tag">${escape(t)}</span>`).join("");
  const headline = headlineOf(r, options.headline);
  const group = r.when;
  if (group === "over") el.className += " result-ended";
  const mark = group === "later" ? WHEN_LABELS[group] : "";
  const newUrls = options.baselineUrls ? sourceUrls(r).filter(url => !options.baselineUrls.has(url)) : [];
  const subtitle = r.title && r.title !== headline ? r.title : "";

  el.innerHTML = `
    <div class="result-head">
      <h3 class="result-title"><a href="${escape(r.url)}" target="_blank" rel="noopener">${escape(headline)}</a></h3>
      ${headerDetail(r)}
      ${mark ? `<span class="when-tag">${escape(mark)}</span>` : ""}
    </div>
    <p class="result-sub">
      <a class="action open" href="${escape(r.url)}" target="_blank" rel="noopener" title="${escape(r.url)}">open</a>
      ${subtitle ? `<span>${escape(subtitle)}</span>` : ""}
      ${r.published_at ? `<span>published ${escape(when(r.published_at))}</span>` : ""}
    </p>
    ${newUrls.length ? `<p class="result-sub">New source: ${[...new Set(newUrls)].map(escape).join(", ")}</p>` : ""}
    ${r.summary ? `<p class="summary">${escape(r.summary)}</p>` : ""}
    ${(r.evidence || []).length ? `<details class="source-evidence"><summary><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5 5 5-5 5" /></svg>Source evidence</summary>${r.evidence.map(q => `<div class="evidence">${escape(q)}</div>`).join("")}</details>` : ""}
    ${fields ? `<div class="fields">${fields}</div>` : ""}
    ${tags ? `<div class="tags">${tags}</div>` : ""}`;
  return el;
}

function groupCard(r, options) {
  const el = document.createElement("article");
  el.className = "result result-group";
  el.innerHTML = `<div class="result-head">
    <h3 class="result-title">${escape(r.title)}
      <span class="source-count">${r.title ? "· " : ""}${r.members.length} sources</span>
    </h3>
    </div><p class="summary">${escape(r.summary)}</p>`;
  for (const member of r.members.slice(0, 2)) el.append(card(member, options));
  if (r.members.length > 2) {
    const details = document.createElement("details");
    details.className = "group-more";
    details.innerHTML = `<summary>show ${r.members.length - 2} more sources</summary>`;
    details.ontoggle = () => {
      if (!details.open) return;
      details.ontoggle = null;
      for (const member of r.members.slice(2)) details.append(card(member, options));
    };
    el.append(details);
  }
  return el;
}

export function showMessage(message, loading = false) {
  $("#cards").innerHTML = `<p class="${loading ? "loading" : "empty"}">${escape(message)}</p>`;
  $("#tally").textContent = "";
  $("#empty").hidden = true;
}

export function renderCards({ rows, total, items, pages, withFields }, options) {
  const box = $("#cards");
  box.replaceChildren();
  for (const row of rows) box.append(row.members ? groupCard(row, options) : card(row, options));
  $("#empty").hidden = rows.length > 0;
  const extra = withFields ? ` &middot; ${withFields} with extracted fields` : "";
  $("#tally").innerHTML = `${rows.length} of ${total} results · ${items} items · ${pages} pages${extra}`;
}

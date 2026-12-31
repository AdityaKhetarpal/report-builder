// Turns a report into HTML. Used by the page and by build.mjs, so both show the same thing.

const escape = (text) =>
  String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const MARK = { Passed: "✓", Warning: "!", Failed: "✕" };

export function render(result) {
  if (result.problem) {
    return `<div class="verdict stopped"><h3>This needs fixing first</h3>
      <p>${escape(result.problem)}</p></div>`;
  }
  return verdict(result) + `<div class="outcome">${checks(result)}${workbook(result)}</div>`;
}

function verdict({ written, checks, file }) {
  const warnings = checks.filter((c) => c.status === "Warning").length;
  if (!written) {
    const why = checks.filter((c) => c.status === "Failed");
    return `<div class="verdict stopped"><h3>Stopped. No file was made.</h3>
      ${why.map((c) => `<p><b>${escape(c.sheet)}:</b> ${escape(c.detail)}</p>`).join("")}</div>`;
  }
  const note = warnings
    ? `Made with ${warnings} warning${warnings > 1 ? "s" : ""}, which the Checks sheet shows.`
    : checks.length
      ? `All ${checks.length} checks passed.`
      : "This report has no checks.";
  return `<div class="verdict ${warnings ? "warned" : "made"}"><div><h3>${escape(file)}</h3>
    <p>${note}</p></div>
    <a class="button" id="download" download="${escape(file)}" href="/sample/${escape(file)}">Download the Excel file</a></div>`;
}

function checks(result) {
  const items = result.checks.map(
    (c) => `<li class="${c.status.toLowerCase()}"><span class="mark" aria-hidden="true">${MARK[c.status]}</span>
      <div><b><span class="hidden">${c.status}. </span>${escape(c.sheet)}</b> ${escape(c.rule)}
      <small>${escape(c.detail)}</small></div></li>`,
  );
  return `<section class="checks" aria-label="Checks"><h4>What was checked</h4><ul>${items.join("")}</ul></section>`;
}

function workbook({ sheets, written }) {
  const tabs = sheets.map(
    (s, i) => `<button type="button" role="tab" id="tab-${i}" aria-controls="sheet-${i}"
      aria-selected="${i === 0}" tabindex="${i ? -1 : 0}">${escape(s.name)}</button>`,
  );
  const label = written ? "What is in the file" : "What would have been sent without the checks";
  return `<section class="book${written ? "" : " unsent"}" aria-label="${label}"><h4>${label}</h4>
    <div class="pages">${sheets.map(page).join("")}</div>
    <div class="tabs" role="tablist" aria-label="Sheets">${tabs.join("")}</div></section>`;
}

function page(sheet, i) {
  const cls = (c) => [c.number && "n", !c.key && "extra"].filter(Boolean).join(" ");
  const cells = (tag, values) =>
    values.map((v, c) => `<${tag} class="${cls(sheet.columns[c])}">${escape(v)}</${tag}>`).join("");
  const shown = sheet.rows.length;
  return `<div class="page" role="tabpanel" id="sheet-${i}" aria-labelledby="tab-${i}"${i ? " hidden" : ""}>
    ${sheet.note ? `<p class="note">${escape(sheet.note)}</p>` : ""}
    <table><thead><tr>${cells("th", sheet.columns.map((c) => c.title))}</tr></thead>
    <tbody>${sheet.rows.map((r) => `<tr>${cells("td", r)}</tr>`).join("")}</tbody>
    ${sheet.total ? `<tfoot><tr>${cells("td", sheet.total)}</tr></tfoot>` : ""}</table>
    ${sheet.count > shown ? `<p class="note">The first ${shown} of ${sheet.count} rows.</p>` : ""}
    ${sheet.count === 0 ? `<p class="note">No rows.</p>` : ""}
    ${sheet.chart ? chart(sheet.chart) : ""}</div>`;
}

function chart({ type, title, points }) {
  const most = Math.max(...points.map((p) => p[1]), 1);
  if (type === "line" && points.length > 1) {
    const at = (p, i) =>
      `${((i / (points.length - 1)) * 600).toFixed(1)},${(118 - (Math.max(p[1], 0) / most) * 110).toFixed(1)}`;
    const [first, last] = [points[0], points.at(-1)];
    const top = points.find((p) => p[1] === most) ?? first;
    return `<figure><figcaption>${escape(title)}. Highest: ${escape(top[2])} on ${escape(top[0])}.</figcaption>
      <svg viewBox="0 0 600 120" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 118H600" class="base"/><polyline points="${points.map(at).join(" ")}"/></svg>
      <div class="ends"><span>${escape(first[0])}</span><span>${escape(last[0])}</span></div></figure>`;
  }
  return `<figure><figcaption>${escape(title)}</figcaption>${points
    .slice(0, 12)
    .map(
      (p) => `<div class="bar"><span>${escape(p[0])}</span>
      <i style="--w:${((Math.max(p[1], 0) / most) * 100).toFixed(1)}%"></i><span class="n">${escape(p[2])}</span></div>`,
    )
    .join("")}</figure>`;
}

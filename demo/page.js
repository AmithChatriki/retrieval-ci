// Page wiring. Everything computed here comes from demo/engine.js running on
// the export inlined below; recorded material (the pull request, the model
// answers, the harness scorecard) is rendered as recorded and labelled so.

const DATA = JSON.parse(document.getElementById("demo-data").textContent);
const EXHIBIT = JSON.parse(document.getElementById("exhibit-data").textContent);
const ANSWERS = JSON.parse(document.getElementById("answers-data").textContent);

const FAULT_INFO = {
  none: ["Correct ingest", "The update path as written."],
  no_retire: ["Old versions stay", "An edited article's old chunks stay current."],
  orphan_on_delete: ["Deletes left behind", "A deleted article's chunks stay in the index."],
  mixed_embed: ["Second model", "Changed articles are embedded by another 384-dimension model."],
  no_current_filter: ["No current filter", "The index is right; search ignores the current flag."],
  table_split: ["Tables split", "Table rows lose their title, heading and header row."],
};
const STEP_TITLES = {
  2: "Credit Line launched",
  3: "Limits and charges changed",
  4: "Three offers withdrawn",
  5: "Lite renamed Pocket",
  6: "Charge tables reformatted",
};
const CHECKS = [
  ["preconditions", "The index is not empty, every article has current chunks, every question ran."],
  ["current_versions", "Each article has exactly one current version, the one in the corpus."],
  ["embedding_model", "Every current chunk came from the same pinned model."],
  ["against_rebuild", "Articles the change touched match a clean rebuild, chunk for chunk."],
  ["chunker_drift", "Unchanged articles chunk the same way before and after the change."],
  ["stale_results", "No retired version or deleted article in any top 5."],
  ["flips", "Two questions in one segment going from hit to miss fail the run; one warns."],
  ["mrr", "Mean reciprocal rank falling by more than 0.05 in a segment warns."],
];
const SEG_STYLE = { identifier: "", paraphrase: "7 5", context: "1.2 5" };
const SVG = "http://www.w3.org/2000/svg";

const demo = new Demo(DATA);
const versions = demo.versions;
const steps = versions.slice(1).map((v, i) => [versions[i], v]);
const state = { method: "bm25", fault: null, step: steps.length - 1, question: null };

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const node = tag.startsWith("svg:") ? document.createElementNS(SVG, tag.slice(4)) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") node.textContent = v;
    else if (k === "class") node.setAttribute("class", v);
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
};

// ---- runs --------------------------------------------------------------------

const reports = (fault) => steps.map(([a, b]) => demo.run(a, b, fault));
const segScore = (scores, method, segment) => scores.find((s) => s.method === method && s.segment === segment);
const isStale = (hit, corpus) => !corpus[hit.doc_id] || corpus[hit.doc_id].doc_version !== hit.doc_version;

function versionChange(a, b) {
  const before = demo.corpus(a);
  const after = demo.corpus(b);
  const added = Object.keys(after).filter((d) => !(d in before)).length;
  const deleted = Object.keys(before).filter((d) => !(d in after)).length;
  const edited = Object.keys(after).filter((d) => d in before && before[d].doc_version !== after[d].doc_version).length;
  return [added && `${added} added`, edited && `${edited} edited`, deleted && `${deleted} deleted`].filter(Boolean).join(", ");
}

// ---- chart -------------------------------------------------------------------

let drawToken = 0;

function drawChart(animate) {
  const svg = $("chart");
  const width = Math.max(340, svg.parentElement.clientWidth);
  const narrow = width < 640;
  const height = narrow ? 360 : 410;
  const m = { l: narrow ? 40 : 54, r: narrow ? 84 : 132, t: 16, b: narrow ? 96 : 100 };
  const plotW = width - m.l - m.r;
  const plotH = height - m.t - m.b;
  const x = (i) => m.l + (plotW * i) / (versions.length - 1);
  const y = (frac) => m.t + plotH * (1 - frac);
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.replaceChildren(el("svg:desc", { id: "chart-desc" }));

  const clean = reports(null);
  const faulted = state.fault ? reports(state.fault) : null;

  // printed grid
  const grid = el("svg:g", { "aria-hidden": "true" });
  for (let p = 0; p <= 100; p += 5) {
    const major = p % 50 === 0;
    grid.append(el("svg:line", { x1: m.l, x2: m.l + plotW, y1: y(p / 100), y2: y(p / 100), stroke: major ? "var(--grid-major)" : "var(--grid)", "stroke-width": major ? 1.2 : 1 }));
    if (p % 25 === 0) grid.append(el("svg:text", { x: m.l - 8, y: y(p / 100) + 4, "text-anchor": "end", "font-size": 13, fill: "var(--scale)", text: `${p}%` }));
  }
  const cols = (versions.length - 1) * 4;
  for (let c = 0; c <= cols; c++) {
    const major = c % 4 === 0;
    const gx = m.l + (plotW * c) / cols;
    grid.append(el("svg:line", { x1: gx, x2: gx, y1: m.t, y2: m.t + plotH, stroke: major ? "var(--grid-major)" : "var(--grid)", "stroke-width": major ? 1.2 : 1 }));
  }
  svg.append(grid);

  // selected step: the column it ends on
  const sx = x(state.step + 1);
  svg.append(el("svg:rect", { x: x(state.step), y: m.t, width: sx - x(state.step), height: plotH, fill: "var(--pen)", opacity: 0.06 }));

  // traces
  const series = (reps) => ["identifier", "paraphrase", "context"].map((segment) => {
    const first = segScore(reps[0].baseScores, state.method, segment);
    const pts = [first.hit_at_5 / first.questions, ...reps.map((r) => {
      const s = segScore(r.scores, state.method, segment);
      return s.hit_at_5 / s.questions;
    })];
    return { segment, pts };
  });
  const path = (pts) => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p).toFixed(1)}`).join(" ");
  const drawSeries = (list, color, width, cls) => {
    const g = el("svg:g", { class: cls });
    for (const s of list) {
      g.append(el("svg:path", { d: path(s.pts), fill: "none", stroke: color, "stroke-width": width, "stroke-dasharray": SEG_STYLE[s.segment] || null, "stroke-linecap": "round", "stroke-linejoin": "round" }));
      // the pen at rest on the last version
      const n = s.pts.length - 1;
      g.append(el("svg:circle", { cx: x(n), cy: y(s.pts[n]), r: width + 1.4, fill: color }));
    }
    return g;
  };
  const cleanSeries = series(clean);
  svg.append(drawSeries(cleanSeries, "var(--pen)", 2, ""));
  let faultSeries = null;
  if (faulted) {
    faultSeries = series(faulted);
    const clipId = `reveal-${++drawToken}`;
    const clipRect = el("svg:rect", { x: 0, y: 0, height, width: animate ? 0 : width });
    svg.append(el("svg:clipPath", { id: clipId }, clipRect));
    const g = drawSeries(faultSeries, "var(--red)", 2.4, "");
    g.setAttribute("clip-path", `url(#${clipId})`);
    svg.append(g);
    if (animate && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const start = performance.now();
      const token = drawToken;
      const tick = (now) => {
        if (token !== drawToken) return;
        const t = Math.min(1, (now - start) / 950);
        clipRect.setAttribute("width", (1 - Math.pow(1 - t, 4)) * width);
        if (t < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    } else {
      clipRect.setAttribute("width", width);
    }
  }

  // end labels, spread so they never overlap
  const labels = cleanSeries.map((s, i) => {
    const last = s.pts[s.pts.length - 1];
    const red = faultSeries ? faultSeries[i].pts[faultSeries[i].pts.length - 1] : null;
    return { s, last, red, yy: y(last) };
  }).sort((a, b) => a.yy - b.yy);
  for (let i = 1; i < labels.length; i++) labels[i].yy = Math.max(labels[i].yy, labels[i - 1].yy + (narrow ? 30 : 34));
  const lx = m.l + plotW + 10;
  for (const l of labels) {
    const sw = narrow ? 12 : 22;
    const tx = lx + sw + (narrow ? 5 : 6);
    svg.append(el("svg:line", { x1: lx, x2: lx + sw, y1: l.yy - 4, y2: l.yy - 4, stroke: "var(--pen)", "stroke-width": 2, "stroke-dasharray": SEG_STYLE[l.s.segment] || null, "stroke-linecap": "round" }));
    svg.append(el("svg:text", { x: tx, y: l.yy, "font-size": narrow ? 12 : 14, "font-weight": 600, fill: "var(--pen)", "letter-spacing": "0.05em", text: (narrow ? { identifier: "ident", paraphrase: "para", context: "context" }[l.s.segment] : l.s.segment).toUpperCase() }));
    const value = `${Math.round(l.last * 100)}%` + (l.red !== null && Math.round(l.red * 100) !== Math.round(l.last * 100) ? ` / ${Math.round(l.red * 100)}%` : "");
    svg.append(el("svg:text", { x: tx, y: l.yy + 15, "font-size": 13, fill: l.red !== null && l.red !== l.last ? "var(--red)" : "var(--scale)", text: value }));
  }

  // x axis: versions and what changed
  const axisY = m.t + plotH;
  versions.forEach((v, i) => {
    svg.append(el("svg:text", { x: x(i), y: axisY + 22, "text-anchor": i === 0 ? "start" : "middle", "font-size": 19, "font-weight": 600, fill: "var(--pen)", text: `v${v}` }));
    if (!narrow) {
      svg.append(el("svg:text", { x: x(i), y: axisY + 39, "text-anchor": i === 0 ? "start" : "middle", "font-size": 12.5, fill: "var(--scale)", "letter-spacing": "0.03em", text: (i === 0 ? "42 articles" : STEP_TITLES[v] || "").toUpperCase() }));
    }
  });

  // event pen: one mark per step, on the version it ends on
  const ev = axisY + (narrow ? 44 : 58);
  svg.append(el("svg:line", { x1: m.l, x2: m.l + plotW, y1: ev + 28, y2: ev + 28, stroke: "var(--pen)", "stroke-width": 1 }));
  svg.append(el("svg:text", { x: m.l - 8, y: ev + 32, "text-anchor": "end", "font-size": 13, fill: "var(--scale)", "letter-spacing": "0.06em", text: "CI" }));
  (faulted || clean).forEach((r, i) => {
    const ex = x(i + 1);
    const fails = r.findings.filter((f) => f.severity === "fail").length;
    const warns = r.findings.length - fails;
    const inert = state.fault && !r.applicable;
    const g = el("svg:g", {});
    if (fails) {
      g.append(el("svg:line", { x1: ex, x2: ex, y1: ev + 28, y2: ev + 4, stroke: "var(--red)", "stroke-width": 3 }));
      g.append(el("svg:text", { x: ex + 6, y: ev + 14, "font-size": 14, "font-weight": 600, fill: "var(--red)", text: narrow ? String(fails) : `FAIL ${fails}` }));
    } else {
      g.append(el("svg:line", { x1: ex, x2: ex, y1: ev + 28, y2: ev + 20, stroke: "var(--pen)", "stroke-width": 2 }));
      g.append(el("svg:text", { x: ex + 6, y: ev + 22, "font-size": 13, "font-weight": 600, fill: inert ? "var(--scale)" : "var(--pen)", text: inert ? (narrow ? "N/A" : "NO EFFECT") : warns && !narrow ? `PASS, ${warns} WARN` : "PASS" }));
    }
    svg.append(g);
  });

  // step targets: the whole column between two versions selects that step
  steps.forEach(([a, b], i) => {
    const hit = el("svg:rect", {
      x: x(i), y: m.t, width: x(i + 1) - x(i), height: height - m.t, fill: "transparent",
      tabindex: 0, role: "button", "aria-label": `Step v${a} to v${b}`, "aria-pressed": i === state.step ? "true" : "false",
      style: "cursor:pointer", onclick: () => selectStep(i),
      onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectStep(i); } },
    });
    svg.append(hit);
  });

  const r = (faulted || clean)[state.step];
  $("chart-desc").textContent = `Share of answerable questions with the current answer in the ${state.method === "bm25" ? "BM25" : "dense"} top 5, per segment, from v1 to v${versions.at(-1)}. ` +
    (state.fault ? `Red traces repeat each step with the fault ${FAULT_INFO[state.fault][0]}. ` : "") +
    `Selected step v${steps[state.step][0]} to v${steps[state.step][1]}: ${r.passed ? "pass" : "fail"}.`;
}

// ---- readout -----------------------------------------------------------------

function renderReadout() {
  const [a, b] = steps[state.step];
  const r = demo.run(a, b, state.fault);
  const fails = r.findings.filter((f) => f.severity === "fail");
  const warns = r.findings.filter((f) => f.severity === "warn");
  const out = $("readout");
  out.replaceChildren();
  out.append(el("div", { class: "label", text: `Step v${a} to v${b}: ${STEP_TITLES[b] || ""}` }));
  out.append(el("p", { class: "note", text: `${versionChange(a, b)}. ${state.fault ? `Fault: ${FAULT_INFO[state.fault][0].toLowerCase()}.` : "Correct ingest."}` }));
  out.append(el("div", { class: `verdict ${r.passed ? "pass" : "fail"}` },
    el("span", { class: "mark", text: r.passed ? "PASS" : "FAIL" }),
    el("span", { class: "sub", text: `${fails.length} failing\n${warns.length} warning${warns.length === 1 ? "" : "s"}` })));
  if (state.fault && !r.applicable) {
    out.append(el("p", { class: "note", text: "This fault changes nothing at this step: the update never reaches the code it breaks. Pick another step." }));
  }

  // scores beside the findings: the point of the page
  const t = el("table", { class: "plain" });
  t.append(el("tr", {}, el("th", { text: state.method === "bm25" ? "BM25 top 5" : "Dense top 5" }), el("th", { text: `v${a}` }), el("th", { text: `v${b}` })));
  for (const seg of ["identifier", "paraphrase", "context"]) {
    const before = segScore(r.baseScores, state.method, seg);
    const after = segScore(r.scores, state.method, seg);
    t.append(el("tr", {}, el("td", { text: seg }), el("td", { class: "n", text: `${before.hit_at_5} of ${before.questions}` }),
      el("td", { class: "n", style: after.hit_at_5 < before.hit_at_5 ? "color:var(--red)" : null, text: `${after.hit_at_5} of ${after.questions}` })));
  }
  out.append(t);

  // Checks with findings open as rows; the clear ones are named on one line.
  const list = el("ul", { class: "checks" });
  const clear = [];
  for (const [name, why] of CHECKS) {
    const mine = r.findings.filter((f) => f.check === name);
    if (!mine.length) { clear.push(name.replace("_", " ")); continue; }
    const bad = mine.some((f) => f.severity === "fail");
    const ol = el("ol", {});
    for (const f of mine.slice(0, 40)) ol.append(el("li", { text: f.message }));
    if (mine.length > 40) ol.append(el("li", { text: `and ${mine.length - 40} more` }));
    const det = el("details", {},
      el("summary", {}, el("span", { class: "cname", text: name.replace("_", " ") }), el("span", { class: "count", text: `${mine.length} ${bad ? "fail" : "warn"}` })),
      el("p", { class: "why", text: why }), ol);
    list.append(el("li", { class: bad ? "bad" : "warn" }, det));
  }
  if (list.children.length) out.append(list);
  out.append(el("p", { class: "note" }, el("span", { class: "label", text: "Clear  " }), clear.join(", ") || "none"));
}

// ---- switches ----------------------------------------------------------------

function renderSwitches() {
  const bank = $("switches");
  bank.replaceChildren();
  for (const key of ["none", ...DATA.faults]) {
    const fault = key === "none" ? null : key;
    const on = state.fault === fault;
    const [name, what] = FAULT_INFO[key];
    bank.append(el("button", {
      type: "button", role: "radio", class: `switch${fault ? " fault" : ""}`, "aria-checked": on ? "true" : "false", tabindex: on ? 0 : -1,
      onclick: () => selectFault(fault),
      onkeydown: (e) => {
        const order = [null, ...DATA.faults];
        const i = order.indexOf(state.fault);
        if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); selectFault(order[(i + 1) % order.length], true); }
        if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); selectFault(order[(i + order.length - 1) % order.length], true); }
      },
    }, el("span", { class: "rocker", "aria-hidden": "true" }), el("span", { class: "name" }, name, el("span", { class: "what", text: what }))));
  }
}

// ---- chunk text --------------------------------------------------------------

// Chunks are markdown. Shown formatted, with the title and heading lines the
// chunker writes into every chunk stated above the body, since whether they
// are there is part of what the checks judge.
function inline(text) {
  const out = [];
  const re = /\*\*(.+?)\*\*|\[([^\]]+)\]\([^)]+\)/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(m[1] !== undefined ? el("strong", { text: m[1] }) : el("span", { class: "ref", text: m[2] }));
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function renderChunk(hit) {
  const lines = hit.text.split("\n");
  const box = el("div", { class: "body" });
  let bodyLines = lines;
  if (hit.carries_heading) {
    box.append(el("p", { class: "label chunk-head", text: `Indexed with its title and heading: ${lines[0]}, ${lines[1]}` }));
    bodyLines = lines.slice(2);
  } else {
    box.append(el("p", { class: "label chunk-head stale-text", text: "Indexed without its title or section heading" }));
  }
  const blocks = bodyLines.join("\n").split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean);
  for (const block of blocks) {
    const rows = block.split("\n");
    if (rows.every((r) => r.trim().startsWith("|"))) {
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const isRule = (r) => /^\|?\s*:?-{3,}/.test(r.trim()) && /^[|\s:-]+$/.test(r.trim());
      const ruleAt = rows.findIndex(isRule);
      const table = el("table", { class: "chunk-table" });
      if (ruleAt === 1) table.append(el("thead", {}, el("tr", {}, cells(rows[0]).map((c) => el("th", {}, inline(c))))));
      const body = el("tbody", {});
      rows.forEach((r, i) => {
        if (isRule(r) || (ruleAt === 1 && i === 0)) return;
        body.append(el("tr", {}, cells(r).map((c) => el("td", {}, inline(c)))));
      });
      table.append(body);
      box.append(el("div", { class: "chunk-table-wrap" }, table));
    } else if (rows.every((r) => /^(\s*[-*] |\s*\d+\. )/.test(r))) {
      const ordered = /^\s*\d+\. /.test(rows[0]);
      box.append(el(ordered ? "ol" : "ul", {}, rows.map((r) => el("li", {}, inline(r.replace(/^\s*([-*]|\d+\.) /, ""))))));
    } else {
      box.append(el("p", {}, inline(rows.join(" "))));
    }
  }
  return box;
}

// ---- inspector ---------------------------------------------------------------

function fillQuestions() {
  const select = $("question");
  for (const seg of ["identifier", "paraphrase", "context"]) {
    const group = el("optgroup", { label: seg[0].toUpperCase() + seg.slice(1) });
    for (const q of DATA.questions.filter((q) => q.segment === seg)) {
      group.append(el("option", { value: q.id, text: `${q.id}  ${q.text}` }));
    }
    select.append(group);
  }
  select.addEventListener("change", () => { state.question = select.value; renderInspector(); renderGrid(); });
}

function pickQuestion(r) {
  // Prefer a question the fault hurts, so the inspector opens on evidence.
  const corpus = demo.corpus(steps[state.step][1]);
  const leaked = r.results.find((x) => x.method === state.method && x.hits.some((h) => isStale(h, corpus)));
  const base = new Map(r.baseResults.map((x) => [`${x.question_id}/${x.method}`, x]));
  const flipped = r.results.find((x) => x.method === state.method && x.hit_rank === null && base.get(`${x.question_id}/${x.method}`)?.hit_rank);
  return (leaked || flipped || r.results.find((x) => x.answerable)).question_id;
}

function renderInspector() {
  const [a, b] = steps[state.step];
  const r = demo.run(a, b, state.fault);
  if (!state.question) state.question = pickQuestion(r);
  $("question").value = state.question;
  const q = DATA.questions.find((x) => x.id === state.question);
  const corpus = demo.corpus(b);
  $("inspector-step").textContent = `Step v${a} to v${b}, ${state.fault ? FAULT_INFO[state.fault][0].toLowerCase() : "correct ingest"}`;
  $("qtext").textContent = q.text;
  const expected = r.results.find((x) => x.question_id === q.id).expected;
  $("qmeta").textContent = `${q.segment} question. ` + (expected.length
    ? `Answer at v${b}: ${expected.map((e) => `${corpus[e.doc_id]?.title || e.doc_id}, ${e.section}`).join(" or ")}`
    : `No article answers it at v${b}.`);
  const base = new Map(r.baseResults.map((x) => [`${x.question_id}/${x.method}`, x]));

  for (const method of ["bm25", "dense"]) {
    const res = r.results.find((x) => x.question_id === q.id && x.method === method);
    const was = base.get(`${q.id}/${method}`);
    $(`rank-${method}`).textContent = !res.answerable ? "no answer expected"
      : `${res.hit_rank ? `answer at rank ${res.hit_rank}` : "answer not in top 5"}, v${a}: ${was?.hit_rank ? `rank ${was.hit_rank}` : "missed"}`;
    const ol = $(`hits-${method}`);
    ol.replaceChildren();
    for (const h of res.hits) {
      const doc = corpus[h.doc_id];
      const stale = isStale(h, corpus);
      const isAnswer = res.hit_rank === h.rank;
      const tags = [];
      if (isAnswer) tags.push(el("span", { class: "tag answer", text: "current answer" }));
      if (!doc) tags.push(el("span", { class: "tag stale", text: "deleted article" }));
      else if (stale) tags.push(el("span", { class: "tag stale", text: `retired, v${doc.doc_version} is current` }));
      if (!h.carries_heading) tags.push(el("span", { class: stale ? "tag stale" : "tag", text: "no title or heading" }));
      const docTitle = DATA.docs[`${h.doc_id}@${h.doc_version}`]?.title || h.doc_id;
      const body = renderChunk(h);
      body.hidden = true;
      const li = el("li", {
        class: `hit${stale ? " stale" : ""}`, tabindex: 0, role: "button", "aria-expanded": "false",
        onclick: () => toggle(), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } },
      },
      el("span", { class: "r", text: h.rank }),
      el("span", {}, el("span", { class: "where", text: `${docTitle}, ${h.section}` }), el("br"), el("span", { class: "cid", text: h.chunk_id })),
      el("span", { class: "sc", text: h.score.toFixed(3) }),
      tags.length ? el("span", { class: "tags" }, tags) : null,
      body);
      function toggle() {
        const open = li.getAttribute("aria-expanded") !== "true";
        li.setAttribute("aria-expanded", String(open));
        body.hidden = !open;
      }
      ol.append(li);
    }
    if (!res.hits.length) ol.append(el("li", { class: "note", text: "No chunk shares a term with the question." }));
  }
}

// ---- question grid -----------------------------------------------------------

function renderGrid() {
  const table = $("qgrid");
  table.replaceChildren();
  const runs = reports(state.fault);
  const head = el("tr", {}, el("th", { scope: "col", text: `Question, ${state.method === "bm25" ? "BM25" : "dense"}` }));
  steps.forEach(([a, b], i) => head.append(el("th", { scope: "col", text: `v${a} to v${b}`, style: i === state.step ? "color:var(--pen)" : null })));
  table.append(el("thead", {}, head));
  const lookup = runs.map((r, i) => {
    const corpus = demo.corpus(steps[i][1]);
    const base = new Map(r.baseResults.map((x) => [`${x.question_id}/${x.method}`, x]));
    const by = new Map(r.results.filter((x) => x.method === state.method).map((x) => [x.question_id, x]));
    return { corpus, base, by };
  });
  const onlyChanged = $("only-changed").checked;
  const touched = (q) => lookup.some((L) => {
    const res = L.by.get(q.id);
    const was = L.base.get(`${q.id}/${state.method}`);
    return res.hits.some((h) => isStale(h, L.corpus)) || (was && was.hit_rank !== res.hit_rank);
  });
  const shown = DATA.questions.filter((q) => !onlyChanged || touched(q) || q.id === state.question);
  $("grid-count").textContent = onlyChanged ? `${shown.length} of ${DATA.questions.length} questions shown` : `${DATA.questions.length} questions`;
  const body = el("tbody", {});
  for (const seg of ["identifier", "paraphrase", "context"]) {
    if (!shown.some((q) => q.segment === seg)) continue;
    body.append(el("tr", { class: "seg" }, el("th", { colspan: steps.length + 1, scope: "rowgroup", text: seg })));
    for (const q of shown.filter((x) => x.segment === seg)) {
      const row = el("tr", {}, el("th", { scope: "row" }, el("span", { class: "id", text: q.id }), q.text));
      lookup.forEach((L, i) => {
        const res = L.by.get(q.id);
        const was = L.base.get(`${q.id}/${state.method}`);
        const leak = res.hits.some((h) => isStale(h, L.corpus));
        const flip = res.answerable && was?.answerable && was.hit_rank && !res.hit_rank;
        const sel = i === state.step && q.id === state.question;
        const cls = ["cell", !res.answerable || !res.hit_rank ? "miss" : "", flip ? "flip" : "", leak ? "leak" : "", sel ? "sel" : ""].filter(Boolean).join(" ");
        const label = !res.answerable ? "n/a" : res.hit_rank ? String(res.hit_rank) : (flip ? "miss" : "·");
        const desc = `${q.id}, step v${steps[i][0]} to v${steps[i][1]}: ` + (!res.answerable ? "no answer at this version" : res.hit_rank ? `answer at rank ${res.hit_rank}` : "answer not in the top 5") + (leak ? ", stale chunk in the top 5" : "");
        row.append(el("td", {}, el("button", {
          type: "button", class: cls, "aria-label": desc, title: desc, text: label,
          onclick: () => { state.step = i; state.question = q.id; renderAll(false); $("inspector").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); },
        })));
      });
      body.append(row);
    }
  }
  table.append(body);
}

// ---- recorded: pull request, answers, scorecard ------------------------------

function provLine(parts) {
  return el("p", { class: "prov" }, ...parts);
}

function renderExhibit() {
  const host = $("pr-body");
  if (!EXHIBIT) {
    $("pr-intro").textContent = "The recorded reports for this section have not been added to the build.";
    return;
  }
  const [bad, good] = EXHIBIT.runs;
  const failing = bad.findings.filter((f) => f.severity === "fail");
  const leakedQuestions = new Set(failing.filter((f) => f.check === "stale_results").map((f) => f.message.split(" ")[0]));
  const hitMoved = bad.scores.some((x) => x.head !== x.base);
  const mrrDrop = Math.max(...bad.scores.map((x) => x.mrr_base - x.mrr_head));
  $("pr-intro").textContent =
    `${EXHIBIT.title}: a one-figure edit to one article, pushed with a bug that stopped edited articles from retiring their old version. ` +
    `The CI failed it with ${failing.length} findings, retired chunks in the top 5 of ${leakedQuestions.size} questions, ` +
    `while hit@5 ${hitMoved ? "moved" : "did not move in any segment"} and MRR fell by at most ${mrrDrop.toFixed(3)}.`;

  const wrap = el("div", { class: "recorded" });
  for (const run of EXHIBIT.runs) {
    const col = el("div", {});
    col.append(el("p", { class: `big${run.passed ? "" : " red"}`, style: "margin:0 0 4px", text: run.passed ? "PASS" : "FAIL" }));
    col.append(el("div", { class: "label", style: "margin-bottom:8px", text: `${run.label}, ${run.when}` }));
    col.append(el("p", { class: "note", style: "margin-bottom:14px" },
      `Branch commit ${run.branch_sha}, corpus v${run.base_version} to v${run.head_version}. ${run.summary} `,
      el("a", { href: `https://github.com/AmithChatriki/retrieval-ci/actions/runs/${run.run_id}`, text: "Workflow run" })));
    const t = el("table", { class: "plain" }, el("tr", {}, el("th", { text: "Top 5" }), el("th", { text: "hit@5 base" }), el("th", { text: "hit@5 head" }), el("th", { text: "MRR" })));
    for (const x of run.scores) {
      t.append(el("tr", {}, el("td", { text: `${x.method === "bm25" ? "BM25" : "Dense"} ${x.segment}` }),
        el("td", { class: "n", text: `${x.base} of ${x.questions}` }),
        el("td", { class: "n", style: x.head < x.base ? "color:var(--red)" : null, text: `${x.head} of ${x.questions}` }),
        el("td", { class: "n", style: x.mrr_head < x.mrr_base ? "color:var(--red)" : null, text: `${x.mrr_base.toFixed(3)} to ${x.mrr_head.toFixed(3)}` })));
    }
    col.append(t);
    if (run.findings.length) {
      const counts = {};
      for (const f of run.findings) counts[f.check] = (counts[f.check] || 0) + 1;
      const ol = el("ol", {});
      for (const f of run.findings) ol.append(el("li", { text: `${f.check.replace("_", " ")}: ${f.message}` }));
      col.append(el("ul", { class: "checks", style: "margin-top:16px" }, el("li", { class: "bad" }, el("details", {},
        el("summary", {}, el("span", { class: "cname", text: Object.entries(counts).map(([c, n]) => `${c.replace("_", " ")} ${n}`).join(", ") }), el("span", { class: "count", text: `${run.findings.length} fail` })),
        ol))));
    }
    wrap.append(col);
  }
  host.append(wrap);
  host.append(provLine([
    "Both reports are the comment the CI posted on ", el("a", { href: EXHIBIT.url, text: `pull request #${EXHIBIT.number}` }),
    ", downloaded from the workflow runs' artifacts and kept unedited in demo/exhibit/. Hit@5 counts questions with the current answer in the top 5. The pull request is left open as an example.",
  ]));
}

function renderAnswers() {
  const host = $("answers-body");
  if (!ANSWERS) {
    host.append(el("p", { class: "loading", text: "Recorded answers have not been added to the build." }));
    return;
  }
  const tabs = el("div", { class: "ans-tabs", role: "tablist", "aria-label": "Recorded questions" });
  const panel = el("div", { role: "tabpanel" });
  const show = (i) => {
    const item = ANSWERS.items[i];
    [...tabs.children].forEach((b, j) => { b.setAttribute("aria-selected", String(i === j)); b.tabIndex = i === j ? 0 : -1; });
    const q = DATA.questions.find((x) => x.id === item.question_id);
    panel.replaceChildren(
      el("p", { class: "qtext", text: q.text }),
      el("p", { class: "qmeta label", text: `Step ${item.step.replace("-", " to ")}, ${FAULT_INFO[item.fault][0].toLowerCase()} on the right, ${item.method === "bm25" ? "BM25" : "dense"} top 5 as context` }),
      el("div", { class: "answer-pair" },
        el("div", {}, el("div", { class: "label", text: "Correct index" }), el("blockquote", { text: item.clean.answer }), el("p", { class: "from", text: `Context: ${item.clean.chunks.join(", ")}` })),
        el("div", { class: "bad" }, el("div", { class: "label", style: "color:var(--red)", text: FAULT_INFO[item.fault][0] }), el("blockquote", { text: item.faulted.answer }), el("p", { class: "from", text: `Context: ${item.faulted.chunks.join(", ")}` }))),
    );
  };
  ANSWERS.items.forEach((item, i) => tabs.append(el("button", {
    type: "button", role: "tab", text: item.question_id, onclick: () => show(i),
    onkeydown: (e) => {
      const n = ANSWERS.items.length;
      if (e.key === "ArrowRight") { e.preventDefault(); show((i + 1) % n); tabs.children[(i + 1) % n].focus(); }
      if (e.key === "ArrowLeft") { e.preventDefault(); show((i + n - 1) % n); tabs.children[(i + n - 1) % n].focus(); }
    },
  })));
  host.append(tabs, panel);
  show(0);
  host.append(provLine([`Answers recorded ${ANSWERS.date} with ${ANSWERS.model} at commit `, el("code", { text: ANSWERS.commit }), `, ${ANSWERS.calls} calls in all. ${ANSWERS.note}`]));
}

function renderScorecard() {
  const host = $("score-body");
  const H = DATA.meta.harness;
  if (!H) {
    host.append(el("p", { class: "loading", text: "No recorded harness run in this build." }));
    return;
  }
  const s = H.summary;
  const faults = Object.keys(s.faults);
  const caught = faults.reduce((n, f) => n + s.faults[f]["held-out"].caught, 0);
  const applicable = faults.reduce((n, f) => n + s.faults[f]["held-out"].applicable, 0);
  const gates = Object.values(s.gates);
  const clean = s.clean["held-out"];

  const wrap = el("div", { class: "recorded" });
  $("score-lede").textContent = ` On the held-out split, ${caught} of ${applicable} faulted runs failed, as they should, and ${clean.failed.length} of ${clean.runs} clean runs did.`;
  const left = el("div", {});
  const t = el("table", { class: "plain" }, el("tr", {}, el("th", { text: "Fault" }), el("th", { text: "Held-out" }), el("th", { text: "Dev" })));
  for (const f of faults) {
    const h = s.faults[f]["held-out"];
    const d = s.faults[f].dev;
    t.append(el("tr", {}, el("td", { text: FAULT_INFO[f][0] }), el("td", { class: "n", text: `${h.caught} of ${h.applicable}` }), el("td", { class: "n", text: `${d.caught} of ${d.applicable}` })));
  }
  left.append(t);

  const right = el("div", {});
  const lat = H.meta.latency_ms;
  const rows = [
    ["Clean held-out runs that failed", `${clean.failed.length} of ${clean.runs}`],
    ["Clean held-out runs that warned", `${clean.warned.length} of ${clean.runs}`],
    ["Gates passed", `${gates.filter(Boolean).length} of ${gates.length}`],
    ["Same verdicts on a second run", s.deterministic ? "yes" : "no"],
    ["BM25 search, p95", `${lat.bm25.p95.toFixed(2)} ms`],
    ["Dense search, p95", `${lat.dense.p95.toFixed(2)} ms`],
    ["Query embedding, p95", `${lat.embed_query.p95.toFixed(1)} ms`],
    ["Whole harness", `${Math.round(H.meta.seconds)} s on a laptop CPU`],
    ["Model API spend", "₹0"],
  ];
  const t2 = el("table", { class: "plain" }, el("tr", {}, el("th", { text: "Measure" }), el("th", { text: "Held-out" })));
  for (const [k, v] of rows) t2.append(el("tr", {}, el("td", { text: k }), el("td", { class: "n", text: v })));
  right.append(t2);
  wrap.append(left, right);
  host.append(wrap);
  host.append(provLine([`Recorded ${H.meta.date} at commit `, el("code", { text: H.meta.commit }), ` with ${H.meta.model}; the fault model is ${H.meta.fault_model}. Full table in eval/results/latest.md.`]));
}

// ---- wiring ------------------------------------------------------------------

function selectStep(i) {
  state.step = i;
  state.question = null;
  renderAll(false);
}

function selectFault(fault, focus = false) {
  state.fault = fault;
  state.question = null;
  renderSwitches();
  renderAll(true);
  if (focus) $("switches").querySelector('[aria-checked="true"]').focus();
}

function renderAll(animate) {
  drawChart(animate);
  renderReadout();
  renderInspector();
  renderGrid();
}

document.querySelectorAll(".method button").forEach((b) => b.addEventListener("click", () => {
  state.method = b.dataset.method;
  document.querySelectorAll(".method button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  state.question = null;
  renderAll(false);
}));

$("only-changed").addEventListener("change", renderGrid);

let resizeTimer;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => drawChart(false), 120); });

const meta = DATA.meta;
$("provenance").textContent =
  `Index data exported ${meta.exported} at commit ${meta.commit} with ${meta.model}, and ${meta.fault_model} for the second-model fault. ` +
  "Kesar Pay is a fictional company; its help centre and the questions are synthetic. Chunking, ingest, search and every check on this page run in your browser on that export, and a test holds them to the Python results.";

fillQuestions();
renderSwitches();
requestAnimationFrame(() => {
  renderAll(false);
  $("recorder").removeAttribute("aria-busy");
  renderExhibit();
  renderAnswers();
  renderScorecard();
});

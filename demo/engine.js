// The Python pipeline, ported for the browser: chunking, ingest, retrieval,
// question scoring and every check. Each section names the module it mirrors.
// Only the embedding model is not here; vectors come precomputed in the export,
// keyed by a hash of the chunk text. tests/test_demo_parity.py runs this file
// under Node over every version step and fault and expects the Python results.

// ---- demo.py: text_key -------------------------------------------------------

const FNV_OFFSET = 0xcbf29ce484222325n;
const FNV_PRIME = 0x100000001b3n;
const MASK64 = 0xffffffffffffffffn;
const utf8 = new TextEncoder();

export function textKey(text) {
  let h = FNV_OFFSET;
  for (const byte of utf8.encode(text)) h = ((h ^ BigInt(byte)) * FNV_PRIME) & MASK64;
  return h.toString(16).padStart(16, "0");
}

// ---- chunking.py -------------------------------------------------------------

const MAX_SECTION_CHARS = 1500;
const INTRO_SECTION = "Overview";
const LINE_BREAK = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;

const charLength = (s) => [...s].length;
const pyStrip = (s) => s.replace(/^\s+|\s+$/gu, "");

function splitLines(text) {
  // Python's str.splitlines(): no empty string after a final line break.
  if (text === "") return [];
  const lines = text.split(LINE_BREAK);
  if (lines[lines.length - 1] === "") lines.pop();
  return lines;
}

function sections(body) {
  const out = [[INTRO_SECTION, []]];
  for (const line of splitLines(body)) {
    if (line.startsWith("# ")) continue;
    if (line.startsWith("## ")) out.push([pyStrip(line.slice(3)), []]);
    else out[out.length - 1][1].push(line);
  }
  return out
    .map(([name, lines]) => [name, pyStrip(lines.join("\n"))])
    .filter(([, text]) => text);
}

function blocks(sectionText) {
  return sectionText.split(/\n\s*\n/u).map(pyStrip).filter(Boolean);
}

function pack(bs) {
  const parts = [];
  let current = [];
  for (const block of bs) {
    if (current.length && charLength([...current, block].join("\n\n")) > MAX_SECTION_CHARS) {
      parts.push(current.join("\n\n"));
      current = [];
    }
    current.push(block);
  }
  if (current.length) parts.push(current.join("\n\n"));
  return parts;
}

const isTable = (block) => block.replace(/^\s+/u, "").startsWith("|");

function splitTableRows(text) {
  const parts = [];
  for (const block of blocks(text)) {
    if (isTable(block)) {
      const rows = splitLines(block).filter((r) => r.startsWith("|"));
      parts.push(...rows.slice(2));
    } else {
      parts.push(block);
    }
  }
  return parts;
}

export function chunkDocument(doc, splitTables = false) {
  const chunks = [];
  for (const [section, text] of sections(doc.body)) {
    if (splitTables && blocks(text).some(isTable)) {
      for (const part of splitTableRows(text)) {
        const body = isTable(part) ? part : `${doc.title}\n${section}\n\n${part}`;
        chunks.push({ doc_id: doc.doc_id, doc_version: doc.doc_version, ordinal: chunks.length, section, text: body });
      }
      continue;
    }
    const parts = charLength(text) <= MAX_SECTION_CHARS ? [text] : pack(blocks(text));
    for (const part of parts) {
      chunks.push({
        doc_id: doc.doc_id,
        doc_version: doc.doc_version,
        ordinal: chunks.length,
        section,
        text: `${doc.title}\n${section}\n\n${part}`,
      });
    }
  }
  return chunks;
}

// ---- embedding.py: vectors from the export -----------------------------------

function decodeVectors(b64, dims) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const all = new Float32Array(bytes.buffer);
  const rows = [];
  for (let i = 0; i < all.length; i += dims) rows.push(all.subarray(i, i + dims));
  return rows;
}

export class Embedder {
  constructor(table) {
    this.model_id = table.model_id;
    const rows = decodeVectors(table.data, table.dims);
    this.byKey = new Map(table.keys.map((k, i) => [k, rows[i]]));
  }

  embed(texts) {
    return texts.map((t) => {
      const v = this.byKey.get(textKey(t));
      if (!v) throw new Error(`no ${this.model_id} vector exported for chunk: ${t.slice(0, 60)}`);
      return v;
    });
  }
}

// ---- records.py --------------------------------------------------------------

const chunkId = (docId, version, ordinal) => `${docId}@${version}#${String(ordinal).padStart(2, "0")}`;

function toRecord(chunk, vector, modelId) {
  return {
    chunk_id: chunkId(chunk.doc_id, chunk.doc_version, chunk.ordinal),
    doc_id: chunk.doc_id,
    doc_version: chunk.doc_version,
    section: chunk.section,
    text: chunk.text,
    // The Python side stores a SHA-256; within one run the text itself
    // compares the same way and needs no async digest.
    content_hash: chunk.text,
    embed_model_id: modelId,
    is_current: true,
    vector,
  };
}

// ---- ingest.py ---------------------------------------------------------------

export const FAULTS = ["no_retire", "orphan_on_delete", "mixed_embed", "no_current_filter", "table_split"];

const byKey = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const sortedKeys = (obj) => Object.keys(obj).sort(byKey);

function embedDocuments(docs, embedder, splitTables) {
  const chunks = docs.flatMap((d) => chunkDocument(d, splitTables));
  if (!chunks.length) return { add: [] };
  const vectors = embedder.embed(chunks.map((c) => c.text));
  return { add: chunks.map((c, i) => toRecord(c, vectors[i], embedder.model_id)) };
}

export function planRebuild(corpus, embedder, faults = new Set()) {
  return [embedDocuments(Object.values(corpus), embedder, faults.has("table_split"))];
}

export function planUpdate(indexedVersions, corpus, embedder, faults = new Set(), faultEmbedder = null) {
  const changed = sortedKeys(corpus)
    .map((id) => corpus[id])
    .filter((doc) => indexedVersions[doc.doc_id] !== doc.doc_version);
  const updateEmbedder = faults.has("mixed_embed") ? faultEmbedder : embedder;
  const ops = [embedDocuments(changed, updateEmbedder, faults.has("table_split"))];
  for (const doc of changed) {
    if (doc.doc_id in indexedVersions && !faults.has("no_retire")) {
      ops.push({ retire: doc.doc_id, keep: doc.doc_version });
    }
  }
  if (!faults.has("orphan_on_delete")) {
    for (const id of Object.keys(indexedVersions).filter((d) => !(d in corpus)).sort(byKey)) {
      ops.push({ remove: id });
    }
  }
  return ops;
}

// ---- index.py ----------------------------------------------------------------

export function currentVersions(records) {
  const versions = {};
  for (const r of records) {
    if (r.is_current) versions[r.doc_id] = Math.max(r.doc_version, versions[r.doc_id] ?? r.doc_version);
  }
  return versions;
}

export class MemoryIndex {
  constructor() {
    this.rows = new Map();
  }

  apply(ops) {
    for (const op of ops) {
      if (op.add) {
        for (const r of op.add) this.rows.set(r.chunk_id, r);
      } else if (op.retire) {
        for (const [id, r] of this.rows) {
          if (r.doc_id === op.retire && r.doc_version !== op.keep && r.is_current) {
            this.rows.set(id, { ...r, is_current: false });
          }
        }
      } else if (op.remove) {
        for (const [id, r] of [...this.rows]) if (r.doc_id === op.remove) this.rows.delete(id);
      }
    }
  }

  records() {
    return [...this.rows.values()].sort((a, b) => byKey(a.chunk_id, b.chunk_id));
  }
}

// ---- retrieval.py ------------------------------------------------------------

const TOKEN = /[a-z0-9]+(?:[.,/-][a-z0-9]+)*/g;
const STOPWORDS = new Set(
  "a an and are as at be by can do does for from how i if in is it its my of on or the to what when where which who will with you your".split(" "),
);
const BM25_K1 = 1.2;
const BM25_B = 0.75;
const SCORE_DECIMALS = 6;

export function tokenize(text) {
  return (text.toLowerCase().match(TOKEN) || []).filter((t) => !STOPWORDS.has(t));
}

const roundScore = (x) => Number(x.toFixed(SCORE_DECIMALS));

// Python 3.12's sum() of floats is compensated (Neumaier), so a plain
// left-to-right sum can differ from it in the last bits, enough to move a
// value printed to three decimals. Every sum() the Python checks print goes
// through this.
export function pySum(xs) {
  let s = 0;
  let c = 0;
  for (const x of xs) {
    const t = s + x;
    c += Math.abs(s) >= Math.abs(x) ? s - t + x : x - t + s;
    s = t;
  }
  return c ? s + c : s;
}

export class Retriever {
  constructor(records, currentOnly = true) {
    this.records = records.filter((r) => r.is_current || !currentOnly);
    this.tokens = this.records.map((r) => tokenize(r.text));
    this.counts = this.tokens.map((ts) => {
      const m = new Map();
      for (const t of ts) m.set(t, (m.get(t) || 0) + 1);
      return m;
    });
    this.avgLen = this.tokens.length ? this.tokens.reduce((s, t) => s + t.length, 0) / this.tokens.length : 0;
    const df = new Map();
    for (const m of this.counts) for (const t of m.keys()) df.set(t, (df.get(t) || 0) + 1);
    const n = this.records.length;
    this.idf = new Map([...df].map(([t, d]) => [t, Math.log((n - d + 0.5) / (d + 0.5) + 1.0)]));
  }

  bm25(query, k) {
    const terms = tokenize(query);
    const scores = this.counts.map((counts, i) => {
      const norm = BM25_K1 * (1 - BM25_B + (BM25_B * this.tokens[i].length) / this.avgLen);
      let score = 0;
      for (const term of terms) {
        const tf = counts.get(term) || 0;
        if (tf) score += (this.idf.get(term) * tf * (BM25_K1 + 1)) / (tf + norm);
      }
      return score;
    });
    return this.top(scores, k, true);
  }

  dense(queryVector, k) {
    // Summed in double precision. numpy sums float32 in its own order, so the
    // last bits can differ; scores are rounded to 6 decimals before ranking on
    // both sides for that reason.
    const scores = this.records.map((r) => {
      let s = 0;
      for (let i = 0; i < queryVector.length; i++) s += r.vector[i] * queryVector[i];
      return s;
    });
    return this.top(scores, k, false);
  }

  top(scores, k, requirePositive) {
    return scores
      .map((score, i) => [roundScore(score), this.records[i], score])
      .filter(([, , raw]) => raw > 0 || !requirePositive)
      .sort((a, b) => b[0] - a[0] || byKey(a[1].chunk_id, b[1].chunk_id))
      .slice(0, k)
      .map(([score, r], i) => ({
        rank: i + 1,
        chunk_id: r.chunk_id,
        doc_id: r.doc_id,
        doc_version: r.doc_version,
        section: r.section,
        is_current: r.is_current,
        score,
        carries_heading: r.text.split("\n")[1] === r.section,
        text: r.text,
      }));
  }
}

// ---- labels.py and evaluate.py -----------------------------------------------

export const SEGMENTS = ["identifier", "paraphrase", "context"];
export const METHODS = ["bm25", "dense"];
const TOP_K = 5;

export const expectedAt = (q, version) =>
  q.expect.filter((e) => e.from <= version && (e.to === null || version <= e.to));

function hitRank(hits, expected, corpus, needsHeading) {
  const wanted = new Set(expected.map((e) => `${e.doc_id}\u0000${e.section}`));
  for (const hit of hits) {
    const doc = corpus[hit.doc_id];
    if (
      doc &&
      wanted.has(`${hit.doc_id}\u0000${hit.section}`) &&
      hit.doc_version === doc.doc_version &&
      (hit.carries_heading || !needsHeading)
    ) {
      return hit.rank;
    }
  }
  return null;
}

export function runQuestions(records, questions, corpus, version, queryVectors, currentOnly = true) {
  const retriever = new Retriever(records, currentOnly);
  const results = [];
  questions.forEach((q, qi) => {
    const expected = expectedAt(q, version);
    for (const method of METHODS) {
      const hits = method === "bm25" ? retriever.bm25(q.text, TOP_K) : retriever.dense(queryVectors[q.id], TOP_K);
      results.push({
        question_id: q.id,
        segment: q.segment,
        method,
        expected,
        hits,
        answerable: expected.length > 0,
        hit_rank: hitRank(hits, expected, corpus, q.segment === "context"),
      });
    }
  });
  return results;
}

export function score(results) {
  const out = [];
  for (const method of METHODS) {
    for (const segment of SEGMENTS) {
      const answerable = results.filter((r) => r.method === method && r.segment === segment && r.answerable);
      if (!answerable.length) continue;
      const ranks = answerable.map((r) => r.hit_rank);
      out.push({
        method,
        segment,
        questions: answerable.length,
        hit_at_1: ranks.filter((x) => x === 1).length,
        hit_at_5: ranks.filter((x) => x !== null).length,
        mrr: pySum(ranks.filter((x) => x).map((x) => 1 / x)) / ranks.length,
      });
    }
  }
  return out;
}

// ---- checks.py ---------------------------------------------------------------

const FLIPS_TO_FAIL = 2;
const MRR_DROP_TO_WARN = 0.05;
const finding = (check, message, severity = "fail") => ({ check, message, severity });
const pyList = (xs) => `[${xs.join(", ")}]`;

export function checkPreconditions(records, corpus, questions, results) {
  const out = [];
  if (!records.length) out.push(finding("preconditions", "the index is empty"));
  const indexed = new Set(records.filter((r) => r.is_current).map((r) => r.doc_id));
  for (const id of sortedKeys(corpus).filter((d) => !indexed.has(d))) {
    out.push(finding("preconditions", `${id} is in the corpus but has no current chunks`));
  }
  const ran = new Set(results.map((r) => `${r.question_id}/${r.method}`));
  for (const q of questions) {
    for (const m of METHODS) {
      if (!ran.has(`${q.id}/${m}`)) out.push(finding("preconditions", `${q.id} did not run with ${m}`));
    }
  }
  return out;
}

export function checkCurrentVersions(records, corpus) {
  const current = {};
  for (const r of records) if (r.is_current) (current[r.doc_id] ??= new Set()).add(r.doc_version);
  const out = [];
  for (const id of sortedKeys(current)) {
    const versions = [...current[id]].sort((a, b) => a - b);
    if (!(id in corpus)) {
      out.push(finding("current_versions", `${id} is not in the corpus but has current chunks`));
    } else if (versions.length !== 1 || versions[0] !== corpus[id].doc_version) {
      out.push(
        finding(
          "current_versions",
          `${id} has current chunks for versions ${pyList(versions)}; the corpus is at version ${corpus[id].doc_version}`,
        ),
      );
    }
  }
  return out;
}

export function checkStaleResults(results, corpus) {
  const out = [];
  for (const r of results) {
    for (const hit of r.hits) {
      const doc = corpus[hit.doc_id];
      let reason;
      if (!doc) reason = "a deleted document";
      else if (hit.doc_version !== doc.doc_version) reason = `version ${hit.doc_version}, retired by version ${doc.doc_version}`;
      else continue;
      out.push(finding("stale_results", `${r.question_id} (${r.method}) rank ${hit.rank}: ${hit.chunk_id} is ${reason}`));
    }
  }
  return out;
}

export function checkEmbeddingModel(records) {
  const byModel = {};
  for (const r of records) if (r.is_current) (byModel[r.embed_model_id] ??= new Set()).add(r.doc_id);
  const models = sortedKeys(byModel);
  if (models.length <= 1) return [];
  const parts = models
    .map((m) => `${m}: ${byModel[m].size} documents, such as ${[...byModel[m]].sort(byKey)[0]}`)
    .join("; ");
  return [finding("embedding_model", `current chunks come from ${models.length} models: ${parts}`)];
}

export function checkAgainstRebuild(updated, rebuilt, touched) {
  const current = (records) => {
    const rows = {};
    for (const r of records) {
      if (r.is_current && touched.has(r.doc_id)) {
        (rows[r.doc_id] ??= new Set()).add(`${r.chunk_id}\u0000${r.content_hash}\u0000${r.embed_model_id}`);
      }
    }
    return rows;
  };
  const got = current(updated);
  const want = current(rebuilt);
  const out = [];
  for (const id of [...touched].sort(byKey)) {
    const g = got[id] ?? new Set();
    const w = want[id] ?? new Set();
    const extra = [...g].filter((x) => !w.has(x)).length;
    const missing = [...w].filter((x) => !g.has(x)).length;
    if (extra || missing) {
      out.push(
        finding(
          "against_rebuild",
          `${id}: ${extra} current chunk(s) not in a clean rebuild, ${missing} chunk(s) from the rebuild missing`,
        ),
      );
    }
  }
  return out;
}

export function checkFlips(base, head) {
  const baseByKey = new Map(base.map((r) => [`${r.question_id}/${r.method}`, r]));
  const flips = new Map();
  const mrr = new Map();
  for (const r of head) {
    const b = baseByKey.get(`${r.question_id}/${r.method}`);
    if (!b || !b.answerable || !r.answerable) continue;
    const key = `${r.method}/${r.segment}`;
    if (!mrr.has(key)) mrr.set(key, []);
    mrr.get(key).push([b.hit_rank ? 1 / b.hit_rank : 0, r.hit_rank ? 1 / r.hit_rank : 0]);
    if (b.hit_rank !== null && r.hit_rank === null) {
      if (!flips.has(key)) flips.set(key, []);
      flips.get(key).push(r.question_id);
    }
  }
  const out = [];
  for (const method of METHODS) {
    for (const segment of SEGMENTS) {
      const key = `${method}/${segment}`;
      const ids = flips.get(key) || [];
      if (ids.length) {
        out.push(
          finding(
            "flips",
            `${method} ${segment}: ${ids.length} question(s) went from hit to miss: ${ids.join(", ")}`,
            ids.length >= FLIPS_TO_FAIL ? "fail" : "warn",
          ),
        );
      }
      const pairs = mrr.get(key) || [];
      if (pairs.length) {
        const drop = (pySum(pairs.map(([b]) => b)) - pySum(pairs.map(([, h]) => h))) / pairs.length;
        if (drop > MRR_DROP_TO_WARN) out.push(finding("mrr", `${method} ${segment}: MRR fell by ${drop.toFixed(3)}`, "warn"));
      }
    }
  }
  return out;
}

export function chunkingChanges(base, baseChunks, headChunker) {
  return sortedKeys(base).filter((id) => {
    const got = headChunker(base[id]).map((c) => c.text);
    const want = baseChunks[id];
    return !want || got.length !== want.length || got.some((t, i) => t !== want[i]);
  });
}

export function checkChunkerDrift(base, baseChunks, headChunker) {
  const changed = chunkingChanges(base, baseChunks, headChunker);
  if (!changed.length) return [];
  return [
    finding(
      "chunker_drift",
      `the change chunks ${changed.length} unchanged base article(s) differently, such as ${changed.slice(0, 3).join(", ")}; ` +
        "a new chunker needs a full reindex, not an incremental update",
    ),
  ];
}

// ---- run.py ------------------------------------------------------------------

export function buildBase(corpus, version, questions, embedder, queryVectors) {
  const index = new MemoryIndex();
  index.apply(planRebuild(corpus, embedder));
  const records = index.records();
  const results = runQuestions(records, questions, corpus, version, queryVectors);
  const chunks = {};
  for (const id of Object.keys(corpus)) chunks[id] = chunkDocument(corpus[id]).map((c) => c.text);
  return { version, records, results, chunks };
}

const headChunker = (faults) => (doc) => chunkDocument(doc, faults.has("table_split"));

export function checkUpdate(base, baseCorpus, head, headVersion, questions, embedder, queryVectors, faults, faultEmbedder) {
  const index = new MemoryIndex();
  index.apply([{ add: base.records }]);
  index.apply(planUpdate(currentVersions(index.records()), head, embedder, faults, faultEmbedder));
  const rebuilt = new MemoryIndex();
  rebuilt.apply(planRebuild(head, embedder, new Set([...faults].filter((f) => f === "table_split"))));

  const records = index.records();
  const results = runQuestions(records, questions, head, headVersion, queryVectors, !faults.has("no_current_filter"));
  const baseVersions = currentVersions(base.records);
  const touched = new Set(
    [...new Set([...Object.keys(baseVersions), ...Object.keys(head)])].filter(
      (d) => !(d in baseVersions) || !(d in head) || baseVersions[d] !== head[d].doc_version,
    ),
  );
  const findings = [
    ...checkPreconditions(records, head, questions, results),
    ...checkCurrentVersions(records, head),
    ...checkEmbeddingModel(records),
    ...checkAgainstRebuild(records, rebuilt.records(), touched),
    ...checkChunkerDrift(baseCorpus, base.chunks, headChunker(faults)),
    ...checkStaleResults(results, head),
    ...checkFlips(base.results, results),
  ];
  return {
    version: headVersion,
    records,
    results,
    findings,
    scores: score(results),
    baseScores: score(base.results),
    passed: !findings.some((f) => f.severity === "fail"),
  };
}

// ---- harness.py: version steps and the fault matrix --------------------------

function fingerprint(report) {
  const index = report.records
    .map((r) => [r.chunk_id, r.is_current, r.embed_model_id, r.content_hash].join("\u0000"))
    .sort(byKey)
    .join("\u0001");
  const results = report.results.map((r) => `${r.question_id}/${r.method}:${r.hits.map((h) => h.chunk_id).join(",")}`).join("\u0001");
  return `${index}\u0002${results}`;
}

export class Demo {
  constructor(data) {
    this.data = data;
    this.primary = new Embedder(data.vectors.primary);
    this.fault = new Embedder(data.vectors.fault);
    const rows = decodeVectors(data.query_vectors, data.vectors.primary.dims);
    this.queryVectors = Object.fromEntries(data.questions.map((q, i) => [q.id, rows[i]]));
    this.versions = Object.keys(data.versions).map(Number).sort((a, b) => a - b);
    this.baseCache = new Map();
  }

  corpus(version) {
    const out = {};
    for (const key of this.data.versions[String(version)]) {
      const d = this.data.docs[key];
      out[d.doc_id] = d;
    }
    return out;
  }

  // harness._questions_for: a withdrawn article stops being a correct answer.
  questionsFor(base, head) {
    const withdrawn = new Set(Object.keys(base).filter((d) => !(d in head)));
    if (!withdrawn.size) return this.data.questions;
    return this.data.questions.map((q) => ({ ...q, expect: q.expect.filter((e) => !withdrawn.has(e.doc_id)) }));
  }

  step(baseVersion, headVersion) {
    const key = `${baseVersion}-${headVersion}`;
    if (!this.baseCache.has(key)) {
      const base = this.corpus(baseVersion);
      const head = this.corpus(headVersion);
      const questions = this.questionsFor(base, head);
      this.baseCache.set(key, {
        base, head, questions,
        state: buildBase(base, baseVersion, questions, this.primary, this.queryVectors),
      });
    }
    return this.baseCache.get(key);
  }

  run(baseVersion, headVersion, fault = null) {
    const s = this.step(baseVersion, headVersion);
    const cacheKey = fault || "none";
    s.reports ??= {};
    if (s.reports[cacheKey]) return s.reports[cacheKey];
    const faults = new Set(fault ? [fault] : []);
    const report = checkUpdate(s.state, s.base, s.head, headVersion, s.questions, this.primary, this.queryVectors, faults, this.fault);
    if (fault) {
      const clean = this.run(baseVersion, headVersion, null);
      report.applicable =
        fingerprint(report) !== fingerprint(clean) || chunkingChanges(s.base, s.state.chunks, headChunker(faults)).length > 0;
    } else {
      report.applicable = false;
    }
    report.baseResults = s.state.results;
    s.reports[cacheKey] = report;
    return report;
  }
}

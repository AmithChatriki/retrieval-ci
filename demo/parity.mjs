// Runs demo/engine.js over an export and compares it with what Python produced.
// Usage: node demo/parity.mjs <dir with demo.json and parity.json>
// Prints one line per mismatch and exits 1 if there is any.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Demo, FAULTS } from "./engine.js";

const dir = process.argv[2] ?? "demo/data";
const data = JSON.parse(readFileSync(join(dir, "demo.json"), "utf8"));
const expected = JSON.parse(readFileSync(join(dir, "parity.json"), "utf8"));
const demo = new Demo(data);

const problems = [];
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
let compared = 0;

for (const step of expected.steps) {
  for (const fault of [null, ...FAULTS]) {
    const want = step.runs[fault ?? "none"];
    const got = demo.run(step.base_version, step.head_version, fault);
    const label = `${step.id}/${fault ?? "none"}`;
    compared++;

    const base = got.baseResults.map((r) => [r.question_id, r.method, r.hit_rank]);
    if (fault === null && !same(base, step.base_outcomes)) problems.push(`${label}: base outcomes differ`);

    const findings = got.findings.map((f) => [f.check, f.severity, f.message]);
    if (!same(findings, want.findings)) {
      const extra = findings.filter((f) => !want.findings.some((w) => same(w, f)));
      const missing = want.findings.filter((w) => !findings.some((f) => same(w, f)));
      problems.push(`${label}: findings differ`);
      for (const f of extra.slice(0, 3)) problems.push(`  only in JS: ${f.join(" | ")}`);
      for (const f of missing.slice(0, 3)) problems.push(`  only in Python: ${f.join(" | ")}`);
      if (!extra.length && !missing.length) problems.push("  same findings in a different order");
    }
    const outcomes = got.results.map((r) => [r.question_id, r.method, r.hit_rank]);
    if (!same(outcomes, want.outcomes)) problems.push(`${label}: outcomes differ`);
    got.results.forEach((r, i) => {
      const ids = r.hits.map((h) => h.chunk_id);
      if (!same(ids, want.hits[i])) problems.push(`${label}: ${r.question_id} ${r.method} hits ${ids} vs ${want.hits[i]}`);
    });
    if (got.records.length !== want.chunk_rows) problems.push(`${label}: ${got.records.length} rows vs ${want.chunk_rows}`);
    if (got.applicable !== want.applicable) problems.push(`${label}: applicable ${got.applicable} vs ${want.applicable}`);
  }
}

for (const p of problems) console.log(p);
console.log(`${compared} runs compared, ${problems.length} mismatch line(s)`);
process.exit(problems.length ? 1 : 0);

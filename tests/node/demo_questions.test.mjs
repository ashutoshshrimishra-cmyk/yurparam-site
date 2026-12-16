import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import { MAX_QUESTIONS, MIN_QUESTIONS, buildJson, buildMarkdown, isSafeCandidate, measure, pickQuestions, returnsResults } from "../../tools/check_demo_questions.mjs";

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));

describe("sample questions", () => {
  it("candidates are plain questions with no dose or treatment wording", () => {
    const { questions } = read("../../tools/demo_question_candidates.json");
    assert.ok(questions.length >= MIN_QUESTIONS && questions.length <= MAX_QUESTIONS + 5, String(questions.length));
    assert.equal(new Set(questions.map((row) => row.q)).size, questions.length);
    for (const row of questions) assert.ok(isSafeCandidate(row.q), row.q);
    assert.equal(isSafeCandidate("What dose of ashwagandha is right?"), false);
    assert.equal(isSafeCandidate("How to treat insomnia?"), false);
    assert.equal(isSafeCandidate("What is doṣa theory and the three doshas?"), true);   // "dosha" is not "dose"
  });

  it("the chips file holds only measured questions (empty until the checker has run)", () => {
    const data = read("../../assets/demo_questions.json");
    assert.ok(Array.isArray(data.questions));
    if (data.questions.length === 0) assert.equal(data.measured_at, null);
    for (const row of data.questions) {
      assert.ok(isSafeCandidate(row.q));
      assert.ok(Number.isInteger(row.modern) && Number.isInteger(row.classical) && row.modern + row.classical > 0, row.q);
    }
    assert.ok(data.questions.length <= MAX_QUESTIONS);
  });

  it("measure() records counts from the real handler's payload and survives failures", async () => {
    const ok = await measure("q", async (req, res) => {
      assert.deepEqual(req.body, { data: ["q"] });
      res.status(200).json({ sources: [{}, {}], classical_refs: [{}], withheld_records: { count: 3 }, lanes: { classical: { second_pass: true }, modern: {} }, mode: "retrieval_only" });
    });
    assert.deepEqual([ok.status, ok.modern, ok.classical, ok.notDisplayed, ok.secondPassClassical, ok.secondPassModern], [200, 2, 1, 3, true, false]);
    const bad = await measure("q", async (req, res) => res.status(502).json({ error: "down" }));
    assert.deepEqual([bad.status, bad.error], [502, "down"]);
    const thrown = await measure("q", async () => { throw new Error("boom"); });
    assert.equal(thrown.status, 0);
    assert.equal(returnsResults(bad), false);
    assert.equal(returnsResults({ status: 200, modern: 0, classical: 0 }), false);
    assert.equal(returnsResults({ status: 200, modern: 0, classical: 1 }), true);
    assert.equal(returnsResults({ status: 200, modern: 1, classical: 1, emergency: true }), false);
  });

  it("keeps only questions with results, both-lane questions first, at most the limit", () => {
    const rows = [
      { question: "a", status: 200, modern: 2, classical: 0 }, { question: "b", status: 200, modern: 0, classical: 0 },
      { question: "c", status: 200, modern: 1, classical: 1 }, { question: "d", status: 503 }, { question: "e", status: 200, modern: 0, classical: 4 }
    ];
    assert.deepEqual(pickQuestions(rows).map((r) => r.question), ["c", "a", "e"]);
    assert.deepEqual(pickQuestions(rows, 2).map((r) => r.question), ["c", "a"]);
    const json = JSON.parse(buildJson(pickQuestions(rows), { measuredAt: "2026-01-01 00:00 UTC" }));
    assert.deepEqual(json.questions, [{ q: "c", modern: 1, classical: 1 }, { q: "a", modern: 2, classical: 0 }, { q: "e", modern: 0, classical: 4 }]);
  });

  it("the document says 'not measured' until measured, and then lists every candidate with its count", () => {
    const rows = [{ question: "a|b", kind: "english" }];
    assert.match(buildMarkdown(rows, { measuredAt: null }), /Status: not measured yet/);
    assert.ok(!/\| 0 \|/.test(buildMarkdown(rows, { measuredAt: null })));
    const measured = [{ question: "a", kind: "english", status: 200, modern: 3, classical: 2, notDisplayed: 1, secondPassClassical: true, ms: 2500 },
      { question: "z", kind: "iast", status: 503, error: "down", ms: 100 }];
    const md = buildMarkdown(measured, { measuredAt: "2026-01-01 00:00 UTC", secondPass: true });
    assert.match(md, /\| 1 \| a \| english \| 3 \| 2 \| 1 \| classical \| 2\.5 \| yes \|/);
    assert.match(md, /\| 2 \| z \| iast \| failed \| failed \|/);
    assert.match(md, /1 candidates?|2 candidates, 1 returned results, 1 kept/);
    assert.match(md, /Only 1 questions returned results/);
    assert.ok(!/hf\.space|https?:\/\//.test(md), "no host or URL in the document");
  });
});

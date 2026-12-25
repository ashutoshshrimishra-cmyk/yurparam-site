/* assets/plain-layout.js writes the main view. Loaded here with the smallest stubs it needs at load time:
   it touches no DOM until a render function is called, and plainGaps touches none at all. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

const SOURCE = readFileSync(new URL("../../assets/plain-layout.js", import.meta.url), "utf8");

function load() {
  const window = {}, document = {};
  new Function("window", "document", SOURCE)(window, document);
  assert.ok(window.__plainLayout, "plain-layout.js should export its helpers on window.__plainLayout");
  return window;
}

const study = (n) => ({ number: n, title: `TEST study ${n}`, year: 2024, study_type: "other" });
const verse = (n) => ({ work: "TEST Carakasaṃhitā", reference: `TEST 1.${n}` });

describe("plain-layout: research gap lines", () => {
  it("says nothing when the search itself retrieved nothing", () => {
    const w = load();
    const payload = { sources: [], classical_refs: [], gaps: ["No modern study was retrieved for this question."] };
    w.__lastResearch = payload;
    assert.deepEqual(w.__plainLayout.plainGaps(payload), [], "an empty search shows no gap card");
  });

  it("a filter that hides every study must not make the page claim none was found", () => {
    /* assets/filters.js hands this renderer a copy with sources/findings/classical_refs filtered and gaps left
       untouched. Counting the copy made the card state that no study exists for a question that retrieved four. */
    const w = load();
    const full = { sources: [study(1), study(2), study(3), study(4)], classical_refs: [], findings: [], gaps: [] };
    w.__lastResearch = full;
    const filtered = { ...full, sources: [], findings: [] };
    const lines = w.__plainLayout.plainGaps(filtered);
    assert.ok(!lines.some((l) => /No modern study on this exact topic was found yet/.test(l)),
      `claimed nothing was found while four studies were retrieved: ${JSON.stringify(lines)}`);
  });

  it("keeps a line about study quality when the studies were retrieved but filtered away", () => {
    const w = load();
    const full = {
      sources: [study(1), study(2)], classical_refs: [], findings: [],
      gaps: ["None of the retrieved studies is labelled as a randomized controlled trial, systematic review or meta-analysis in its metadata."]
    };
    w.__lastResearch = full;
    const lines = w.__plainLayout.plainGaps({ ...full, sources: [] });
    assert.deepEqual(lines, ["No strong study, such as a randomised trial, has tested this yet."]);
  });

  it("does not revive the no-verse line when a filter hides verses the search did find", () => {
    const w = load();
    const full = { sources: [study(1)], classical_refs: [verse(1), verse(2)], findings: [], gaps: ["No classical passage was retrieved for this question."] };
    w.__lastResearch = full;
    const lines = w.__plainLayout.plainGaps({ ...full, classical_refs: [] });
    assert.ok(!lines.some((l) => /No classical verse was found/.test(l)), JSON.stringify(lines));
  });

  it("unfiltered payloads behave exactly as before", () => {
    const w = load();
    const payload = {
      sources: [study(1)], classical_refs: [verse(1)], findings: [],
      gaps: ["None of the retrieved studies states the intervention or exposure in the abstract."]
    };
    w.__lastResearch = payload;
    assert.deepEqual(w.__plainLayout.plainGaps(payload), ["The studies found do not clearly say what was given or tested."]);
  });

  it("works when no payload was ever stored globally", () => {
    const w = load();
    const payload = { sources: [study(1)], classical_refs: [], findings: [], gaps: ["No classical passage was retrieved for this question."] };
    assert.deepEqual(w.__plainLayout.plainGaps(payload), ["No classical verse was found that explains this idea."]);
  });
});

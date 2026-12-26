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

  it("never says that no randomised trial exists above a list that holds one", () => {
    const w = load();
    const gaps = ["None of the retrieved studies is a randomised controlled trial."];
    const trial = { number: 1, title: "TEST an open labeled randomized trial", year: 2019, study_type: "rct" };
    assert.deepEqual(w.__plainLayout.plainGaps({ sources: [trial], classical_refs: [], gaps }), []);
    assert.equal(w.__plainLayout.plainGaps({ sources: [study(1)], classical_refs: [], gaps }).length, 1);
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

/* The shape /api/chat really returns, taken from a live answer to "Ashwagandha and sleep?" on 25 Dec 2026:
   23 records screened, 2 kept, 1 study shown and 1 dropped as off-topic, 6 classical passages. */
const livePayload = () => ({
  sources: [{ number: 1, title: "Ayurveda Treatments for Insomnia: A Narrative Review.", year: 2026, study_type: "review", pmid: "42739755" }],
  classical_refs: [{ number: null, work: "Aṣṭāṅgahṛdayasaṃhitā", reference: "AH U. 2.55" }, { number: null, work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61" }],
  findings: [{ source: 1, text: "Sleep efficiency (SE) scores improved by over 9% [1]." }],
  gaps: [],
  gap_candidates: [
    { rule_id: "OUT-1", category: "outcome", statement: "None of the retrieved studies states its outcomes in the abstract.", evidence_ids: ["S1", "S2"], status: "candidate", basis_note: null }
  ],
  search_log: {
    date: "2026-12-25T17:38:11+00:00",
    databases: [
      { name: "Europe PMC", collection: "modern", index_query: "TITLE_ABS:(Ayurveda)", index_built_at: "2026-12-14T15:51:59.996611+00:00" },
      { name: "SARIT / Saktumiva 2 (TEI)", collection: "classical", index_query: null, index_built_at: "2026-12-14T15:51:59.996611+00:00" }
    ],
    queries: [{ variant: "original", text: "Ashwagandha and sleep?" }, { variant: "expanded", text: "Ashwagandha and sleep? Withania somnifera" }],
    counts: { screened: 23, included: 2, excluded: 21 }
  },
  search_stats: { studies_found: 2, studies_shown: 1, studies_off_topic: 1, passages_found: 6 }
});

const flat = (steps) => steps.flatMap((s) => s.lines);

describe("plain-layout: how a gap line was reached", () => {
  it("builds the four steps from the payload, with the real numbers", () => {
    const w = load();
    const d = livePayload();
    w.__lastResearch = d;
    const row = w.__plainLayout.gapRows(d)[0];
    const steps = w.__plainLayout.gapChain(d, row);
    assert.deepEqual(steps.map((s) => s.heading),
      ["What was searched", "How many were found", "What was counted as evidence", "How this line was reached"]);
    const lines = flat(steps);
    assert.ok(lines.some((l) => l.includes("Ashwagandha and sleep?")), "the question itself");
    assert.ok(lines.some((l) => /Related words were added: .*Withania somnifera/.test(l)), "the widened query");
    assert.ok(lines.some((l) => /Europe PMC, in a copy of it made on 2026-12-14/.test(l)), "database and the date of the copy");
    assert.ok(lines.some((l) => l.startsWith("23 records were read")), "the screened count");
    assert.ok(lines.some((l) => l.includes("2 were kept and 21 were set aside")), "kept and set aside");
    assert.ok(lines.some((l) => /1 further study was left out/.test(l)), "the off-topic study");
    assert.ok(lines.some((l) => l.includes("Ayurveda Treatments for Insomnia: A Narrative Review. (2026)")), "the study that counted");
    assert.ok(lines.some((l) => l === "It states: Sleep efficiency (SE) scores improved by over 9%."), "what it states, citation numbers stripped");
    assert.ok(lines.some((l) => l.includes("What each study measured was looked for")), "the check in plain words");
    assert.ok(lines.some((l) => l.startsWith("Written in full: None of the retrieved studies states its outcomes")), "the rule's own sentence");
    assert.ok(lines.some((l) => /candidate, not a settled finding/.test(l)), "the standing caveat");
  });

  it("names no rule code, category or internal field anywhere in the chain", () => {
    const w = load();
    const d = livePayload();
    w.__lastResearch = d;
    const text = flat(w.__plainLayout.gapChain(d, w.__plainLayout.gapRows(d)[0])).join(" | ");
    for (const leak of ["OUT-1", "outcome_", "rule_id", "evidence_ids", "gap_candidates", "search_log", "basis_note", "S1", "S2", "candidate\""]) {
      assert.ok(!text.includes(leak), `the reader should never see "${leak}": ${text}`);
    }
  });

  it("counts a record that the page does not list, instead of passing over it", () => {
    /* S2 is the study the chat proxy dropped as off-topic: the rule still counted it, so the chain says so. */
    const w = load();
    const d = livePayload();
    w.__lastResearch = d;
    const lines = flat(w.__plainLayout.gapChain(d, w.__plainLayout.gapRows(d)[0]));
    assert.ok(lines.some((l) => l === "1 record counted here is not listed on this page."), JSON.stringify(lines));
  });

  it("leaves a step out when the payload carries nothing for it, inventing no numbers", () => {
    const w = load();
    const bare = { sources: [{ number: 1, title: "TEST study", year: 2024 }], classical_refs: [], findings: [], gaps: [], gap_candidates: [] };
    w.__lastResearch = bare;
    const steps = w.__plainLayout.gapChain(bare, { text: "x", rules: [] });
    assert.deepEqual(steps.map((s) => s.heading), ["How this line was reached"], "no search log, so no searched/found/evidence steps");
    assert.ok(flat(steps).some((l) => l.includes("comes from the search itself")), "a line with no check behind it says so");
  });

  it("one shown sentence keeps every check that produced it", () => {
    const w = load();
    const d = livePayload();
    d.gap_candidates = [
      { rule_id: "OUT-1", statement: "None of the retrieved studies states its outcomes in the abstract.", evidence_ids: ["S1"], status: "candidate" },
      { rule_id: "OUT-2", statement: "The stated outcomes are laboratory or surrogate markers only; no clinical outcome is stated.", evidence_ids: ["S1"], status: "candidate" }
    ];
    w.__lastResearch = d;
    const rows = w.__plainLayout.gapRows(d);
    assert.equal(rows.length, 1, "both map onto the one sentence about outcomes");
    assert.deepEqual(rows[0].rules.map((r) => r.rule_id), ["OUT-1", "OUT-2"], "and the row carries both checks");
  });
});

describe("plain-layout: limits of the page, told rather than dropped", () => {
  const shown = { sources: [{ number: 1, title: "TEST study", year: 2024 }], classical_refs: [{ work: "TEST work", reference: "TEST 1.1" }], findings: [], gap_candidates: [] };

  it("says that classical verses are held back for a licence check", () => {
    /* rag/research_api_config.json gaps.classical_withheld. The renderer's NOT_A_GAP pattern matched "not cleared"
       and "licence", so this was dropped: verses had matched and the reader was never told they existed. */
    const w = load();
    const d = { ...shown, gaps: ["3 classical passage(s) matched but are not cleared for public display (licence review pending)."] };
    w.__lastResearch = d;
    assert.deepEqual(w.__plainLayout.pageLimits(d),
      ["3 classical verse(s) matched your question but cannot be shown yet, because their licence is still being checked."]);
    assert.deepEqual(w.__plainLayout.plainGaps(d), [], "a licence hold is not a gap in research");
  });

  it("says when the search did not finish", () => {
    const w = load();
    const d = { ...shown, gaps: ["Some retrieval steps did not finish in time; results may be incomplete."] };
    w.__lastResearch = d;
    assert.deepEqual(w.__plainLayout.pageLimits(d), ["The search did not finish in time, so something may be missing from this page."]);
  });

  it("says that studies exist which may be listed by title only", () => {
    /* payload.withheld_records is rendered by lanes-panel.js into the board, and this renderer hides that board,
       so in the main view the count was invisible. */
    const w = load();
    const d = { ...shown, gaps: [], withheld_records: { count: 2, label: "TEST label", records: [] } };
    w.__lastResearch = d;
    assert.deepEqual(w.__plainLayout.pageLimits(d),
      ["2 study(ies) that matched can be listed only by title and journal for now, while their licence is being checked."]);
  });

  it("reads the number back out of the sentence and never invents one", () => {
    const w = load();
    const noNumber = { ...shown, gaps: ["Modern records were retrieved, but none covered the question well enough to display."] };
    w.__lastResearch = noNumber;
    const lines = w.__plainLayout.pageLimits(noNumber);
    assert.deepEqual(lines, ["Records were found, but none matched your question closely enough to show here."]);
    assert.ok(!/\d/.test(lines[0]), "no count was in the sentence, so none is written");
  });

  it("a page with no limits lists none", () => {
    const w = load();
    const d = { ...shown, gaps: ["None of the retrieved studies states its outcomes in the abstract."] };
    w.__lastResearch = d;
    assert.deepEqual(w.__plainLayout.pageLimits(d), []);
    assert.deepEqual(w.__plainLayout.plainGaps(d), ["The studies found do not clearly report their results."], "a real gap still shows");
  });

  it("coverage limits stop being counted as research gaps", () => {
    const w = load();
    for (const sentence of [
      "No retrieved source covers the question well enough; there is not enough evidence to answer it.",
      "The retrieved sources are related but cover only part of the question.",
      "Retrieved records did not match the question closely enough to display.",
      "2 classical passage(s) matched but have no verifiable verse number, so they are not cited."
    ]) {
      const d = { ...shown, gaps: [sentence] };
      w.__lastResearch = d;
      assert.deepEqual(w.__plainLayout.plainGaps(d), [], `still shown as a gap: ${sentence}`);
      assert.equal(w.__plainLayout.pageLimits(d).length, 1, `not carried over as a limit: ${sentence}`);
    }
  });
});

describe("plain-layout: studies that were found and set aside", () => {
  it("tells the reader, where NOT_A_GAP used to drop the note", () => {
    /* api/topic.mjs:103 writes this note. NOT_A_GAP matches both "matched a word of the question" and "not shown",
       so the main page dropped it: studies had been retrieved and the reader was told nothing about them. */
    const w = load();
    const d = {
      sources: [], classical_refs: [{ work: "TEST work", reference: "TEST 1.1" }], findings: [], gap_candidates: [],
      gaps: ["2 study(ies) matched a word of the question but were about another topic, so they are not shown."]
    };
    w.__lastResearch = d;
    assert.deepEqual(w.__plainLayout.pageLimits(d),
      ["2 study(ies) matched a word of your question but were about another topic, so they are not shown."]);
  });

  it("the gap line and the limit line say different things, and both are true", () => {
    const w = load();
    const d = {
      sources: [], classical_refs: [{ work: "TEST work", reference: "TEST 1.1" }], findings: [], gap_candidates: [],
      gaps: ["No modern study on this topic was found in the index; this may be a research gap.",
             "1 study(ies) matched a word of the question but were about another topic, so they are not shown."]
    };
    w.__lastResearch = d;
    assert.deepEqual(w.__plainLayout.plainGaps(d), ["No modern study on this exact topic was found yet."]);
    assert.equal(w.__plainLayout.pageLimits(d).length, 1);
  });
});

describe("plain-layout: an answer the sentence check rejected", () => {
  it("the note says the check failed, not only that it is not medical advice", () => {
    const w = load();
    const d = { model_status: "unchecked", model_text: "Ojas is the essence of all the dhatus [1].", sources: [], classical_refs: [], findings: [] };
    const answer = w.__plainLayout.plainAnswer(d);
    assert.match(answer, /^Ojas is the essence of all the dhatus\./, "the text itself is shown, citation numbers stripped");
    assert.match(answer, /could not be checked against the sources shown here/i, "and the reader is told the check did not pass");
    assert.match(answer, /may not support what it says/i, "and that the sources may not back it");
  });

  it("an answer that passed the check carries no such note", () => {
    const w = load();
    const d = { mode: "grounded_answer", grounded_claims: [{ text: "Sleep is praised in the verses [1]." }], sources: [], classical_refs: [], findings: [] };
    assert.equal(w.__plainLayout.plainAnswer(d), "Sleep is praised in the verses.");
  });
});

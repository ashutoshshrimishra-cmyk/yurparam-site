import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { createMentorHandler, mentorInput, mentorMessage, studyKind, tidyMentorText } from "../../api/mentor.mjs";

function fakeResponse() {
  const res = { statusCode: null, payload: null, headers: {}, setHeader(n, v) { res.headers[n.toLowerCase()] = v; }, status(c) { res.statusCode = c; return res; }, json(p) { res.payload = p; } };
  return res;
}

const ENV = { AYURPARAM_CHAT_API_URL: "https://example.gradio.live", AYURPARAM_MODEL_WRITES_ANSWER: "1" };
const RESEARCH = {
  sources: [{ title: "Protocol for a randomised trial of virecana", year: 2025 }, { title: "Virecana in psoriasis: a randomized controlled trial", year: 2023, journal: "J Ayu" }],
  classical_refs: [{ work: "Carakasaṃhitā", reference: "Ca. Si. 1.1", text: "vamanaṃ virecanam" }]
};

describe("research mentor", () => {
  it("tells a protocol, a trial and an editorial apart", () => {
    assert.equal(studyKind({ title: "Protocol for a randomised trial of virecana" }), "protocol");
    assert.equal(studyKind({ title: "Virecana in psoriasis: a randomized controlled trial" }), "randomised trial");
    assert.equal(studyKind({ title: "Editorial insights on CONSORT 2025" }), "editorial");
  });

  it("numbers studies first, then verses, and asks for the step", () => {
    const message = mentorMessage(mentorInput({ topic: "Panchakarma", step: "verdict", research: RESEARCH }));
    assert.match(message, /\[1\] STUDY \(protocol; indirectly relevant\)/);
    assert.match(message, /\[2\] STUDY \(randomised trial; indirectly relevant\)/);
    assert.match(message, /\[3\] VERSE: Carakasaṃhitā, Ca\. Si\. 1\.1/);
    assert.match(message, /1 protocol\(s\) with no results yet/);
    assert.match(message, /GO, REVISE or NO-GO/);
  });

  it("the first review steps send one short question, with only the sources that step needs and the same numbers", () => {
    const ask = (step) => mentorMessage(mentorInput({ topic: "Panchakarma", step, research: RESEARCH, memory: "MEMORY", context: "CONTEXT" }));
    assert.match(ask("concept"), /\[3\] VERSE:/);
    assert.doesNotMatch(ask("concept"), /STUDY/);
    assert.match(ask("gaps"), /\[1\] STUDY[\s\S]*Gap 1:/);
    assert.match(ask("topics"), /Topic 3:/);
    for (const step of ["concept", "gaps", "connections", "topics"]) assert.doesNotMatch(ask(step), /MEMORY|CONTEXT/);
  });

  it("drops invented ids, links, percentages and verses that are not in the list, and keeps each part's heading", () => {
    const input = mentorInput({ topic: "Panchakarma", step: "gaps", research: RESEARCH });
    const out = tidyMentorText("Gap 1: Known: only a protocol [1]. It showed 40% benefit. Gap 2: Known: Ca. Sū. 1.1 says so. Not studied: long-term safety. Gap 3: Known: Ca. Si. 1.1 names it [3]. See PMID 12345 and https://x.org. Cited [9].", input);
    assert.equal(out, "Gap 1: Known: only a protocol [1].\nGap 2: Not studied: long-term safety.\nGap 3: Known: Ca. Si. 1.1 names it [3]. Cited.");
  });

  it("a verdict starts with GO, REVISE or NO-GO, or is not shown", () => {
    const input = mentorInput({ topic: "Panchakarma", step: "verdict", research: RESEARCH });
    assert.equal(tidyMentorText("My decision: NO-GO. Only one protocol [1].", input), "NO-GO\nOnly one protocol [1].");
    assert.equal(tidyMentorText("It depends on many things.", input), "");
  });

  it("asks the model once for a step and returns the cleaned text", async () => {
    const calls = [];
    const connectGradio = async () => ({ predict: async (endpoint, args) => { calls.push({ endpoint, args }); return { data: ["Topic 1: A [1]. Topic 2: B [2]. Topic 3: C [3]."] }; } });
    const handler = createMentorHandler({ env: ENV, logger: { warn() {}, error() {} }, connectGradio });
    const res = fakeResponse();
    await handler({ method: "POST", body: { topic: "Panchakarma", step: "topics", research: RESEARCH, context: "Gap 1: x" } }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.model_status, "working");
    assert.equal(res.payload.text, "Topic 1: A [1].\nTopic 2: B [2].\nTopic 3: C [3].");
    assert.equal(calls.length, 1);
    assert.match(calls[0].args[0], /three PhD research questions on Panchakarma/);
  });

  it("drops home-treatment examples, unsupported 'studies show' claims, echoes and unfinished sentences", () => {
    const research = { sources: [{ title: "Tryambak Gogate: a pioneer of Panchakarma", relevance: "C" }], classical_refs: RESEARCH.classical_refs };
    const concept = mentorInput({ topic: "Panchakarma", step: "concept", research });
    assert.equal(
      tidyMentorText("1. Panchakarma removes vitiated doshas [1]. 2. Vamana: therapeutic emesis for Kapha. Drinking milk and turmeric induces vomiting. An example is taking castor oil at bedtime. Virechana: It is the purgation therapy that", concept),
      "1. Panchakarma removes vitiated doshas [1].\n2. Vamana: therapeutic emesis for Kapha.");
    const connections = mentorInput({ topic: "Panchakarma", step: "connections", research });
    assert.equal(
      tidyMentorText("[A. Classical:] The verses describe basti [1]. [B. Hypothesis:] Basti may change the gut microbiome. [C. Supported:] Studies have shown that basti improves gut microbiota.", connections),
      "A. Classical: The verses describe basti [1].\nB. Hypothesis: Basti may change the gut microbiome.\nC. Supported: none of the studies found tests this yet.");
    const explain = mentorInput({ topic: "Panchakarma", step: "explain", research, context: "Panchakarma is a set of five detoxification procedures that eliminate vitiated doshas from the body." });
    assert.equal(
      tidyMentorText("The text below is a research summary. I will explain it simply. Panchakarma is a set of five detoxification procedures that eliminate vitiated doshas from the body. Put simply, it means five cleaning treatments done in a clinic.", explain),
      "Put simply, it means five cleaning treatments done in a clinic.");
  });

  it("never sends background records to the model, and drops copied prompt text and unsupported 'well-documented' claims", () => {
    const research = { sources: [{ title: "A biography", relevance: "C" }, { title: "Melatonin and early rising: a trial", relevance: "A" }], classical_refs: RESEARCH.classical_refs };
    const input = mentorInput({ topic: "Brahma Muhurta", step: "gaps", research });
    assert.equal(input.studies.length, 1);
    assert.doesNotMatch(mentorMessage(input), /STUDY \([^)]*\): A biography/);
    assert.equal(
      tidyMentorText("Gap 1: Known: many studies have explored early rising. Not studied: melatonin timing [1]. 0 ⚙: [1] STUDY (editorial): x. 4. STEP 4. Give exactly 3 research questions, as 'Question 1:'. Gap 2: Known: the circadian influence of Vata is well-documented. Not studied: cortisol.", input),
      "Gap 1: Not studied: melatonin timing [1].\nGap 2: Not studied: cortisol.");
  });

  it("answers a follow-up with the research memory and the question", () => {
    const message = mentorMessage(mentorInput({ topic: "Panchakarma", step: "answer", question: "Which basti trials exist?", memory: "Gaps discussed: basti in prameha.", research: RESEARCH }));
    assert.match(message, /RESEARCH MEMORY \(what has been discussed so far\):\nGaps discussed: basti in prameha\./);
    assert.match(message, /RESEARCHER'S QUESTION: Which basti trials exist\?/);
    assert.match(message, /'Direct answer:'/);
  });

  it("refuses an unknown step", async () => {
    const handler = createMentorHandler({ env: ENV, logger: { warn() {}, error() {} }, connectGradio: async () => ({}) });
    const res = fakeResponse();
    await handler({ method: "POST", body: { topic: "x", step: "hack" } }, res);
    assert.equal(res.statusCode, 400);
  });
});

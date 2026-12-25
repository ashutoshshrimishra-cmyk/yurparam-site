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
    const message = mentorMessage(mentorInput({ topic: "Panchakarma", step: "gaps", research: RESEARCH }));
    assert.match(message, /\[1\] STUDY \(protocol\)/);
    assert.match(message, /\[2\] STUDY \(randomised trial\)/);
    assert.match(message, /\[3\] VERSE: Carakasaṃhitā, Ca\. Si\. 1\.1/);
    assert.match(message, /1 protocol\(s\) with no results yet/);
    assert.match(message, /Gap 1:/);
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
    assert.match(calls[0].args.message, /EARLIER ANSWER OR TEXT FROM THE READER:\nGap 1: x/);
  });

  it("refuses an unknown step", async () => {
    const handler = createMentorHandler({ env: ENV, logger: { warn() {}, error() {} }, connectGradio: async () => ({}) });
    const res = fakeResponse();
    await handler({ method: "POST", body: { topic: "x", step: "hack" } }, res);
    assert.equal(res.statusCode, 400);
  });
});

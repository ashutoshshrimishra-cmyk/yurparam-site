import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { readableReference, tidyModelText, withGlossary } from "../../api/chat.mjs";
import { createHealthHandler } from "../../api/health.mjs";

function fakeResponse() {
  const res = { statusCode: null, payload: null, headers: {}, setHeader(n, v) { res.headers[n.toLowerCase()] = v; }, status(c) { res.statusCode = c; return res; }, json(p) { res.payload = p; } };
  return res;
}

describe("model text clean-up", () => {
  it("stops a repeating loop and drops the questions the model asks itself", () => {
    const looped = "Dinacharya is a daily routine that is meant to help you live a healthier life.  1. What is Dinacharya? 2. Why is Dinacharya important? "
      + "3. What are the benefits of Dinacharya? 0. What is Dinacharya? 1. What is Dinacharya? 2. Why is";
    assert.equal(tidyModelText(looped), "Dinacharya is a daily routine that is meant to help you live a healthier life.");
    assert.equal(tidyModelText("A [1]. B [2]. A [1]. C."), "A [1]. B [2].");
    assert.equal(tidyModelText(""), "");
    assert.equal(tidyModelText("Sahadevi is a plant that is used in Ayurveda. Sahadevi is also known as Sahadevi, Sahadevi, Sahadevi, Sahadevi, Sah"),
      "Sahadevi is a plant that is used in Ayurveda.");
  });

  it("drops subtitle-style junk and the repeated summary after it", () => {
    const text = "Ojas is the essence of all Dhatus. Its role in immunity is under-explored.   000000\n00:47:56.7\nThe dialogue suggests that research could explore Ojas.\nThe dialogue suggests that research could explore Ojas.";
    assert.equal(tidyModelText(text), "Ojas is the essence of all Dhatus. Its role in immunity is under-explored.");
  });

  it("drops a promised count the answer may not keep", () => {
    assert.equal(tidyModelText("The following are three promising areas of research: the effect of Rasayana on the ageing brain."),
      "The following are promising areas of research: the effect of Rasayana on the ageing brain.");
  });

  it("drops the word-meaning note when the model repeats it", () => {
    assert.equal(tidyModelText('Brahma Muhurta is the period of time 96 minutes before sunrise. (Word meanings: "brahma" means "creator" and "muhurta" means "48 minutes".'),
      "Brahma Muhurta is the period of time 96 minutes before sunrise.");
  });

  it("tells the model what a Hindi word means, so it does not guess", () => {
    const asked = withGlossary("What is sahad or madhu?");
    assert.match(asked, /"sahad" means honey \(madhu\)/);
    assert.equal(withGlossary("What is pain?"), "What is pain?");
  });
});

describe("verse references", () => {
  it("drop the digital edition's own id in brackets", () => {
    assert.equal(readableReference("Ca. Śā. 1.85 (SARIT Ca.4.1.85)"), "Ca. Śā. 1.85");
    assert.equal(readableReference("Suśrutasaṃhitā, Su. Ni. 1.71ab (Saktumiva 2 SS.2.1.71ab)"), "Suśrutasaṃhitā, Su. Ni. 1.71ab");
    assert.equal(readableReference("AH U. 35.12"), "AH U. 35.12");
  });
});

describe("GET /api/health", () => {
  it("says whether the research search is set up and finds something, with no address or secret", async () => {
    const env = { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "SECRET-TOKEN", HF_TOKEN: "HF-SECRET" };
    const fetchImpl = async () => new Response(JSON.stringify({ classical_refs: [{ text: "x" }], sources: [] }), { status: 200 });
    const res = fakeResponse();
    await createHealthHandler({ fetchImpl, env })({ method: "GET" }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.research.working, true);
    assert.deepEqual(res.payload.research.test_search, { question: "nidrā sleep", passages: 1, studies: 0 });
    assert.equal(res.payload.model.kind, "Hugging Face Space");
    assert.ok(!JSON.stringify(res.payload).includes("SECRET") && !JSON.stringify(res.payload).includes("example-rag"));
  });

  it("reports an empty search, a missing setting and a server that does not answer", async () => {
    let res = fakeResponse();
    await createHealthHandler({ fetchImpl: async () => new Response(JSON.stringify({ classical_refs: [], sources: [] })), env: { AYURPARAM_RAG_API_URL: "https://x.example" } })({ method: "GET" }, res);
    assert.equal(res.payload.research.working, false);
    res = fakeResponse();
    await createHealthHandler({ fetchImpl: async () => { throw new Error("down"); }, env: {} })({ method: "GET" }, res);
    assert.equal(res.payload.research.configured, false);
    res = fakeResponse();
    await createHealthHandler({ fetchImpl: async () => { throw new Error("down"); }, env: { AYURPARAM_RAG_API_URL: "https://x.example", AYURPARAM_CHAT_API_URL: "https://abc.gradio.live" } })({ method: "GET" }, res);
    assert.equal(res.payload.research.problem, "could not connect");
    assert.match(res.payload.model.kind, /gradio\.live/);
  });
});

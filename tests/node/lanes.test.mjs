import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import { EXPLAIN_LABEL, SUGGESTED_QUESTIONS, keepOnTopicStudies, suggestionsFor, plainAnswer, topicStems, verseSummary, verseTerms } from "../../api/topic.mjs";
import {
  BRAIN_PREFIX,
  MODEL_NO_RESPONSE_LINE,
  MODEL_UNCHECKED_LINE,
  cleanQuestion,
  createChatHandler,
  createSummaryHandler,
  researchMessage
} from "../../api/chat.mjs";
import {
  classicalQuery,
  englishTokens,
  gapLane,
  iastHints,
  mergeLanes,
  modernQuery,
  numberedPassages,
  classicalOnTopic,
  keepOnTopicVerses,
  planPasses,
  retrievalLine
} from "../../api/lanes.mjs";

const silentLogger = { error() {}, warn() {}, info() {} };
// The topic check is on by default; these tests use TEST titles that name no topic, so they switch it off.
const RAG_ENV = { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN", AYURPARAM_TOPIC_CHECK: "0", AYURPARAM_CLASSICAL_SECOND_PASS: "0" };
const ON = { AYURPARAM_CLASSICAL_SECOND_PASS: "1" };
const MODEL_ON = { AYURPARAM_MODEL_WRITES_ANSWER: "1" };

function fakeResponse() {
  const res = { statusCode: null, payload: null, headers: {}, setHeader(n, v) { res.headers[n.toLowerCase()] = v; }, status(c) { res.statusCode = c; return res; }, json(p) { res.payload = p; } };
  return res;
}
async function call(handler, question) {
  const res = fakeResponse();
  await handler({ method: "POST", body: { data: [question] } }, res);
  return res;
}

// TEST DATA only.
const MODERN = (n = 1) => Array.from({ length: n }, (_, i) => ({
  number: i + 1, title: `TEST trial ${i + 1}`, journal: "TEST J", year: 2024, study_type: "rct",
  url: `https://europepmc.org/article/MED/${i + 1}`, pmid: String(i + 1), doi: null
}));
const CLASSICAL = (n = 1) => Array.from({ length: n }, (_, i) => ({
  work: "TESTWORK", reference: `T ${i + 1}.1`, text: `TEST nidrā verse ${i + 1}`, licence: "CC-BY-SA-3.0", attribution: "TEST", url: "https://github.com/test/repo/blob/main/t.xml"
}));
const body = ({ modern = 0, classical = 0, gaps = [], withheld = null, emergency = null } = {}) => ({
  answer: modern || classical ? `Retrieved ${modern} modern studies and ${classical} classical passages; see the sources below. This is a retrieval result, not a generated summary.` : "",
  sources: MODERN(modern),
  classical_refs: CLASSICAL(classical),
  findings: modern ? [{ text: "TEST sleep quality improved.", source: 1 }] : [],
  gaps: [...(modern ? [] : ["No modern study was retrieved for this question."]), ...(classical ? [] : ["No classical passage was retrieved for this question."]), ...gaps],
  withheld_records: withheld,
  emergency
});

// A fake RAG API. `search(question)` returns a body (or {status}); `verify(payload)` the check result.
function fakeRag({ search, verify, calls = [] }) {
  return async (url, options = {}) => {
    const payload = JSON.parse(options.body);
    calls.push({ url, payload });
    if (String(url).endsWith("/verify")) {
      const out = verify ? verify(payload) : { status: 404, body: {} };
      return new Response(JSON.stringify(out.body ?? {}), { status: out.status ?? 200 });
    }
    const out = search(payload.question);
    if (out.status) return new Response("{}", { status: out.status });
    return new Response(JSON.stringify(out), { status: 200 });
  };
}
const searches = (calls) => calls.filter((c) => !String(c.url).endsWith("/verify"));

function fakeGradio({ answer = "TEST nidrā matters [1].", calls = [], predict, api } = {}) {
  return async () => ({
    ...(api ? { view_api: async () => api } : {}),
    predict: async (endpoint, args) => {
      calls.push({ endpoint, args });
      if (predict) return predict(endpoint, args);
      return { data: [answer] };
    }
  });
}

describe("lane queries", () => {
  it("uses whole words for the fixed IAST list", () => {
    assert.equal(iastHints("ashwagandha for sleep"), "aśvagandhā nidrā");
    assert.equal(iastHints("a chair by the fireplace"), "");          // "hair", "eye" and others never match inside a word
    assert.equal(iastHints("herbal teas and sleeping habits"), "nidrā auṣadha dravya");   // but a word that starts with the key does
    assert.equal(iastHints("Brahma Muhurta and routine"), "brāhme muhūrta dinacaryā");
  });

  it("builds a classical query from IAST words, work names and the English word list", () => {
    assert.equal(classicalQuery("What does the research say about ashwagandha for sleep?"), "aśvagandhā nidrā");
    assert.equal(classicalQuery("nidrā doṣa Carakasaṃhitā"), "nidrā doṣa carakasaṃhitā");
    assert.equal(classicalQuery("What is a pencil?"), "");
  });

  it("builds a modern query only for questions that contain IAST", () => {
    assert.equal(modernQuery("ashwagandha for sleep"), "");              // an English question is not searched twice
    assert.equal(modernQuery("nidrā doṣa Carakasaṃhitā"), "sleep dosha");
    assert.equal(modernQuery("Does ashwagandha (aśvagandhā) help sleep nidrā?"), "ashwagandha help sleep");
    assert.deepEqual(englishTokens("Does the study say sleep?"), ["study", "sleep"]);
  });

  it("plans a second search only for an empty lane", () => {
    const q = "ashwagandha for sleep";
    assert.deepEqual(planPasses(q, { sources: MODERN(2), classical_refs: [] }), { classical: "aśvagandhā nidrā", modern: "", wantsClassical: true, wantsModern: false });
    assert.equal(planPasses(q, { sources: MODERN(2), classical_refs: CLASSICAL(1) }).classical, "");   // both lanes present: no second search
    assert.deepEqual(planPasses(q, { sources: [], classical_refs: [], emergency: { is_emergency: true } }), { classical: "", modern: "", wantsClassical: false, wantsModern: false });
  });
});

describe("mergeLanes", () => {
  it("takes each lane from the search that supplied it and drops the contradicting gap line", () => {
    const first = body({ modern: 2 });
    const classical = body({ classical: 2 });
    const merged = mergeLanes({ ...first, mode: "retrieval_only" }, { classical, classicalQuery: "nidrā" });
    assert.equal(merged.sources.length, 2);
    assert.equal(merged.classical_refs.length, 2);
    assert.ok(!merged.gaps.some((line) => /classical/i.test(line)), merged.gaps.join("|"));
    assert.equal(merged.lanes.classical.second_pass, true);
    assert.equal(merged.lanes.classical.searched_as, "nidrā");
    assert.equal(merged.lanes.modern.second_pass, false);
    assert.match(merged.answer, /^Retrieved 2 modern studies and 2 classical passages; see the sources below\./);
  });

  it("keeps the first result when the second search found nothing", () => {
    const first = body({ modern: 1 });
    const merged = mergeLanes(first, { classical: body({}), classicalQuery: "nidrā" });
    assert.deepEqual(merged.gaps, first.gaps);
    assert.equal(merged.answer, first.answer);
    assert.equal(merged.lanes.classical.count, 0);
  });

  it("takes sources, findings and review-lane metadata together from the modern search", () => {
    const first = { ...body({ classical: 1 }), findings: [], withheld_records: null };
    const modern = body({ modern: 2, withheld: { count: 3, label: "3 records not displayed (licence review)", records: [] } });
    const merged = mergeLanes(first, { modern, modernQuery: "sleep" });
    assert.equal(merged.sources.length, 2);
    assert.equal(merged.findings[0].source, 1);
    assert.equal(merged.withheld_records.count, 3);
    assert.ok(!merged.gaps.some((line) => /^No modern study/.test(line)));
    assert.match(merged.answer, /3 records not displayed \(licence review\); for these only the title, journal, year and link are listed, not the abstract\.$/);
  });

  it("sorts gap lines by lane", () => {
    assert.equal(gapLane("No classical passage was retrieved for this question."), "classical");
    assert.equal(gapLane("No modern study was retrieved for this question."), "modern");
    assert.equal(gapLane("No retrieved source covers the question well enough; there is not enough evidence to answer it."), "overall");
    assert.equal(gapLane("Some retrieval steps did not finish in time; results may be incomplete."), "partial");
  });

  it("writes the same fixed retrieval line as rag/research_api_config.json", () => {
    const config = JSON.parse(readFileSync(new URL("../../rag/research_api_config.json", import.meta.url), "utf8"));
    const expected = config.answer_template.replace("{studies}", "1 modern study").replace("{passages}", "2 classical passages");
    const line = retrievalLine({ sources: MODERN(1), classical_refs: CLASSICAL(2), findings: [{ text: "T.", source: 1 }] });
    assert.equal(line, `${expected} ${config.answer_finding_template.replace("{n}", "1").replace("{text}", "T.")}`);
    const withheld = retrievalLine({ sources: [], classical_refs: [], withheld_records: { label: "2 records not displayed (licence review)" } });
    assert.equal(withheld, config.public_review_metadata.answer_text.replace("{label}", "2 records not displayed (licence review)"));
    assert.deepEqual(config.count_words.study, ["modern study", "modern studies"]);
    assert.deepEqual(config.count_words.passage, ["classical passage", "classical passages"]);
  });
});

describe("both lanes through the proxy", () => {
  const run = async ({ question, search, env = ON, extra = {} }) => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: fakeRag({ search, calls, ...extra }), connectGradio: fakeGradio({ calls: [] }), env: { ...RAG_ENV, ...env }, logger: silentLogger });
    const res = await call(handler, question);
    return { res, calls, searched: searches(calls) };
  };

  it("English question, no classical passage: one extra search, only because the classical lane was empty", async () => {
    const { res, searched } = await run({
      question: "What does research say about ashwagandha and sleep?",
      search: (q) => (/aśvagandhā/.test(q) ? body({ classical: 2 }) : body({ modern: 3 }))
    });
    assert.equal(res.statusCode, 200);
    assert.equal(searched.length, 2);
    assert.equal(searched[1].payload.question, "aśvagandhā nidrā");
    assert.equal(res.payload.sources.length, 3);
    assert.equal(res.payload.classical_refs.length, 2);
    assert.equal(res.payload.classical_refs[0].url, "https://github.com/test/repo/blob/main/t.xml");
    assert.equal(res.payload.lanes.classical.second_pass, true);
    assert.ok(!res.payload.gaps.some((line) => /No classical passage/.test(line)));
  });

  it("question that already returns both lanes costs one search", async () => {
    const { res, searched } = await run({ question: "ashwagandha and sleep", search: () => body({ modern: 2, classical: 1 }) });
    assert.equal(searched.length, 1);
    assert.equal(res.payload.lanes.classical.second_pass, false);
    assert.equal(res.payload.lanes.modern.second_pass, false);
  });

  it("with the switch set to 0 nothing is searched twice", async () => {
    const { res, searched } = await run({ question: "ashwagandha and sleep", env: {}, search: () => body({ modern: 2 }) });
    assert.equal(searched.length, 1);
    assert.equal(res.payload.classical_refs.length, 0);
    assert.ok(res.payload.gaps.some((line) => /No classical passage/.test(line)));   // still said plainly
  });

  it("the second search is on when the switch is not set", async () => {
    const { searched } = await run({ question: "ashwagandha and sleep", env: { AYURPARAM_CLASSICAL_SECOND_PASS: "" }, search: () => body({ modern: 2 }) });
    assert.equal(searched.length, 2);
  });

  it("IAST question with no study: a modern search written in English", async () => {
    const { res, searched } = await run({
      question: "nidrā doṣa Carakasaṃhitā",
      search: (q) => (q === "sleep dosha" ? body({ modern: 2 }) : body({ classical: 2 }))
    });
    assert.equal(searched.length, 2);
    assert.equal(searched[1].payload.question, "sleep dosha");
    assert.equal(res.payload.sources.length, 2);
    assert.equal(res.payload.classical_refs.length, 2);
    assert.ok(!res.payload.gaps.some((line) => /No modern study/.test(line)));
  });

  it("mixed question that returns neither lane: one search per lane, each worded for its lane", async () => {
    const { res, searched } = await run({
      question: "Does ashwagandha (aśvagandhā) help sleep nidrā?",
      search: (q) => {
        if (/^ashwagandha help sleep$/.test(q)) return body({ modern: 2 });
        if (/aśvagandhā/.test(q) && !/Does/.test(q)) return body({ classical: 1 });
        return body({});
      }
    });
    const asked = searched.map((c) => c.payload.question);
    assert.equal(asked.length, 3);
    assert.ok(asked.includes("ashwagandha help sleep") && asked.includes("aśvagandhā nidrā"), asked.join(" | "));
    assert.equal(res.payload.sources.length, 2);
    assert.equal(res.payload.classical_refs.length, 1);
  });

  it("a failing second search leaves the first result as it was", async () => {
    const { res } = await run({
      question: "ashwagandha and sleep",
      search: (q) => (/aśvagandhā/.test(q) ? { status: 503 } : body({ modern: 2 }))
    });
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.sources.length, 2);
    assert.equal(res.payload.classical_refs.length, 0);
    assert.equal(res.payload.lanes.classical.second_pass, false);
  });

  it("an emergency answer is never searched again", async () => {
    const { searched } = await run({
      question: "chest pain and sleep",
      search: () => ({ ...body({}), emergency: { is_emergency: true, message_approved: true } })
    });
    assert.equal(searched.length, 1);
  });

  it("asks AyurParam for classical search words only when the fixed list has none, and keeps only IAST words", async () => {
    const gradioCalls = [];
    const calls = [];
    const handler = createChatHandler({
      fetchImpl: fakeRag({ calls, search: (q) => (/nidrā/.test(q) ? body({ classical: 1 }) : body({ modern: 1 })) }),
      connectGradio: fakeGradio({ calls: gradioCalls, answer: "Keywords: nidrā, sleep, hello" }),
      env: { ...RAG_ENV, ...ON }, logger: silentLogger
    });
    const res = await call(handler, "What is a regular bedtime?");
    assert.equal(gradioCalls.length, 1);
    assert.match(gradioCalls[0].args[0], /search keywords for an Ayurveda text database/);
    assert.equal(searches(calls)[1].payload.question, "nidrā");
    assert.equal(res.payload.classical_refs.length, 1);
  });
});

describe("AyurParam summary in the middle", () => {
  const verified = (text = "TEST sleep quality improved [1].", sources = [1]) => ({
    body: { claims: [{ text, sources }], answer: text, answer_label: "TEST label: written by AyurParam from the sources below." }
  });
  const make = ({ search, verify, gradio, env = {}, calls = [], gradioCalls = [] }) => ({
    handler: createChatHandler({
      fetchImpl: fakeRag({ search, verify, calls }),
      connectGradio: fakeGradio({ calls: gradioCalls, ...gradio }),
      env: { ...RAG_ENV, ...MODEL_ON, ...env }, logger: silentLogger
    }),
    calls, gradioCalls
  });

  it("shows the sentences that passed the check, with their label and source numbers", async () => {
    const { handler, calls, gradioCalls } = make({ search: () => body({ modern: 1, classical: 1 }), verify: () => verified() });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.mode, "grounded_answer");
    assert.equal(res.payload.answer, "TEST sleep quality improved [1].");
    assert.deepEqual(res.payload.grounded_claims, [{ text: "TEST sleep quality improved [1].", sources: [1] }]);
    assert.match(res.payload.answer_label, /^TEST label/);
    assert.equal(res.payload.model_status, "working");
    assert.equal(res.payload.retrieval_answer.startsWith("Retrieved 1 modern"), true);
    // the model saw numbered passages from the retrieved records only
    assert.equal(gradioCalls[0].endpoint, "/chat");
    assert.match(gradioCalls[0].args[0], /\[1\] TEST trial 1\. TEST J, 2024\. PMID 1\./);
    assert.match(gradioCalls[0].args[0], /Abstract: TEST sleep quality improved\./);
    assert.match(gradioCalls[0].args[0], /\[2\] TESTWORK T 1\.1\.\nText: TEST nidrā verse 1/);
    // the check got the same passages
    const verifyCall = calls.find((c) => String(c.url).endsWith("/verify"));
    assert.equal(verifyCall.url, "https://example-rag.hf.space/verify");
    assert.deepEqual(verifyCall.payload.sources.map((s) => s.number), [1, 2]);
  });

  it("licence-review text never reaches the model or the check", async () => {
    const withheld = { count: 1, label: "1 records not displayed (licence review)", records: [{ title: "TEST hidden title", journal: "J", year: 2020, pmid: "9", doi: null, url: "https://europepmc.org/article/MED/9" }], abstract: "TEST hidden abstract" };
    const { handler, calls, gradioCalls } = make({ search: () => body({ modern: 1, withheld }), verify: () => verified() });
    const res = await call(handler, "ashwagandha sleep");
    assert.ok(!JSON.stringify(gradioCalls).includes("TEST hidden"));
    assert.ok(!JSON.stringify(calls).includes("TEST hidden"));
    assert.ok(!JSON.stringify(res.payload).includes("TEST hidden abstract"));
    assert.equal(res.payload.withheld_records.count, 1);
  });

  it("model does not answer: exact line, retrieved evidence kept", async () => {
    const { handler } = make({ search: () => body({ modern: 2, classical: 1 }), gradio: { predict: async () => { throw new Error("boom"); } } });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(res.statusCode, 200);
    assert.equal(MODEL_NO_RESPONSE_LINE, "AyurParam model did not respond; showing retrieved evidence only.");
    assert.ok(res.payload.answer.startsWith(`${MODEL_NO_RESPONSE_LINE}\n\n`));
    assert.equal(res.payload.model_status, "not_working");
    assert.equal(res.payload.mode, "retrieval_only");
    assert.equal(res.payload.sources.length, 2);
    assert.equal(res.payload.classical_refs.length, 1);
  });

  it("model that never answers hits the timeout, same line", async () => {
    const { handler } = make({
      search: () => body({ modern: 1 }), env: { AYURPARAM_MODEL_TIMEOUT_MS: "1000" },
      gradio: { predict: () => new Promise(() => {}) }
    });
    const started = Date.now();
    const res = await call(handler, "ashwagandha sleep");
    assert.ok(Date.now() - started < 5000);
    assert.ok(res.payload.answer.startsWith(MODEL_NO_RESPONSE_LINE));
  });

  it("empty text from the model counts as no answer", async () => {
    const { handler } = make({ search: () => body({ modern: 1 }), gradio: { answer: "   " } });
    const res = await call(handler, "ashwagandha sleep");
    assert.ok(res.payload.answer.startsWith(MODEL_NO_RESPONSE_LINE));
  });

  it("nothing retrieved: the model explains the term as labelled background, with suggested questions", async () => {
    const { handler, gradioCalls } = make({ search: () => body({}), gradio: { answer: "TEST background text." } });
    const res = await call(handler, "xyz unknown thing");
    assert.equal(gradioCalls.length, 1);
    assert.match(gradioCalls[0].args[0], /No source passage was found/);
    assert.ok(!gradioCalls[0].args[0].includes("स्रोत / Sources:"));
    assert.equal(res.payload.mode, "model");
    assert.equal(res.payload.answer, "TEST background text.");
    assert.equal(res.payload.answer_label, EXPLAIN_LABEL);
    assert.equal(res.payload.suggestions.length, 3);
  });

  it("nothing retrieved and the model is busy: a plain line and suggested questions", async () => {
    const { handler } = make({ search: () => body({}), gradio: { predict: async () => { throw new Error("busy"); } } });
    const res = await call(handler, "xyz unknown thing");
    assert.ok(res.payload.answer.startsWith(MODEL_NO_RESPONSE_LINE));
    assert.match(res.payload.answer, /Not found\. Try one of the suggested questions/);
    assert.equal(res.payload.model_status, "not_working");
  });

  it("a busy model is asked once more, and the second answer is used", async () => {
    let tries = 0;
    const { handler, gradioCalls } = make({
      search: () => body({ modern: 1 }), verify: () => verified("TEST nidrā matters [1].", [1]),
      gradio: { predict: async () => { tries += 1; if (tries === 1) throw new Error("cold start"); return { data: ["TEST nidrā matters [1]."] }; } }
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(gradioCalls.length, 2);
    assert.equal(res.payload.model_status, "working");
  });

  it("model still busy: a short plain answer from the sources replaces the long retrieval text", async () => {
    const { handler } = make({ search: () => body({ modern: 1, classical: 2 }), gradio: { predict: async () => { throw new Error("boom"); } } });
    const res = await call(handler, "ashwagandha sleep");
    assert.ok(res.payload.answer.startsWith(`${MODEL_NO_RESPONSE_LINE}\n\n`));
    assert.match(res.payload.answer, /2 classical verses from TESTWORK/);
    assert.ok(!/Ask again/.test(res.payload.answer));
    assert.match(res.payload.answer, /Modern research: 1 study on this topic found/);
    assert.ok(!res.payload.answer.includes("This is a retrieval result"));
  });

  it("the reader's prakriti and age group go to the model only, never to the search", async () => {
    const calls = [];
    const gradioCalls = [];
    const handler = createChatHandler({ fetchImpl: fakeRag({ search: () => body({ modern: 1 }), verify: () => verified("TEST nidrā matters [1].", [1]), calls }),
      connectGradio: fakeGradio({ calls: gradioCalls }), env: { ...RAG_ENV, ...MODEL_ON }, logger: silentLogger });
    const res = fakeResponse();
    await handler({ method: "POST", body: { data: ["ashwagandha sleep"], profile: { prakriti: "Vata", age: "teen", other: "x" } } }, res);
    assert.match(gradioCalls[0].args[0], /vata prakriti, a teenager/);
    assert.ok(searches(calls).every((c) => c.payload.question === "ashwagandha sleep"));
    const bad = [];
    const h2 = createChatHandler({ fetchImpl: fakeRag({ search: () => body({ modern: 1 }) }), connectGradio: fakeGradio({ calls: bad }), env: { ...RAG_ENV, ...MODEL_ON }, logger: silentLogger });
    await h2({ method: "POST", body: { data: ["ashwagandha sleep"], profile: { prakriti: "<script>", age: 5 } } }, fakeResponse());
    assert.ok(!bad[0].args[0].includes("prakriti"), bad[0].args[0]);
  });

  it("when the check is unavailable or keeps nothing, the model text is not the answer; it travels apart as model_text", async () => {
    for (const verify of [undefined, () => ({ status: 500, body: {} }), () => ({ body: { claims: [], answer: "" } }),
      () => verified("TEST claim [7].", [7]), () => ({ body: "nonsense" })]) {
      const { handler } = make({ search: () => body({ modern: 1 }), verify, gradio: { answer: "TEST MODEL ONLY TEXT [1]." } });
      const res = await call(handler, "ashwagandha sleep");
      assert.equal(res.statusCode, 200);
      assert.ok(res.payload.answer.startsWith(MODEL_UNCHECKED_LINE), res.payload.answer);
      assert.ok(!res.payload.answer.includes("TEST MODEL ONLY TEXT"));
      assert.equal(res.payload.model_text, "TEST MODEL ONLY TEXT [1].");   // the page shows it with its own label
      assert.equal(res.payload.mode, "retrieval_only");
      assert.equal(res.payload.model_status, "unchecked");
    }
  });

  it("is off unless AYURPARAM_MODEL_WRITES_ANSWER is set", async () => {
    const gradioCalls = [];
    const handler = createChatHandler({ fetchImpl: fakeRag({ search: () => body({ modern: 1 }) }), connectGradio: fakeGradio({ calls: gradioCalls }), env: RAG_ENV, logger: silentLogger });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(gradioCalls.length, 0);
    assert.equal(res.payload.mode, "retrieval_only");
  });

  it("keeps an answer the RAG side already checked, without a second model call", async () => {
    const grounded = { ...body({ modern: 1 }), mode: "grounded_answer", answer: "TEST sleep quality improved [1].", retrieval_answer: "Retrieved 1 modern study and 0 classical passages.",
      answer_label: "TEST label", grounded_claims: [{ text: "TEST sleep quality improved [1].", sources: [1] }] };
    const { handler, gradioCalls } = make({ search: () => grounded, env: { AYURPARAM_GROUNDED_ANSWER: "1" } });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(gradioCalls.length, 0);
    assert.equal(res.payload.mode, "grounded_answer");
  });

  it("numbers classical passages after the modern studies, with only public text", () => {
    const passages = numberedPassages({ ...body({ modern: 2, classical: 2 }) });
    assert.deepEqual(passages.items.map((i) => [i.number, i.kind]), [[1, "modern"], [2, "modern"], [3, "classical"], [4, "classical"]]);
    assert.ok(passages.text.length <= 3400);
  });
});

describe("classical links", () => {
  it("passes an https link and drops anything else", async () => {
    const payload = { ...body({ classical: 2 }), classical_refs: [{ ...CLASSICAL(1)[0], url: "javascript:alert(1)" }, CLASSICAL(1)[0]] };
    const handler = createChatHandler({ fetchImpl: fakeRag({ search: () => payload }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger });
    const res = await call(handler, "nidrā");
    assert.deepEqual(res.payload.classical_refs.map((r) => r.url), [null, "https://github.com/test/repo/blob/main/t.xml"]);
  });
});

describe("plain summary of the verses", () => {
  const refs = [
    { work: "Carakasaṃhitā", text: "aśvagandhāghṛtaṃ balyaṃ rasāyanam uttamam" },
    { work: "Carakasaṃhitā", text: "aśvagandhā kṣīreṇa pītā nidrāṃ karoti" }
  ];
  it("names the ideas the verses use, in plain words, most frequent first", () => {
    assert.deepEqual(verseTerms(refs).slice(0, 2), ["ashwagandha (aśvagandhā)", "rejuvenation (rasāyana)"]);
    const line = verseSummary(refs);
    assert.match(line, /^The 2 classical verses from Carakasaṃhitā mention ashwagandha/);
    assert.ok(!line.includes("("+"This list"));
  });
  it("is empty without verses, and the busy answer has no count-only line or 'ask again'", () => {
    assert.equal(verseSummary([]), "");
    const text = plainAnswer({ classical_refs: refs, sources: [], findings: [] });
    assert.ok(!/passage\(s\)|Ask again/.test(text));
    assert.match(text, /no study on this topic was found/);
  });
  it("a study title's markup is shown as plain text", async () => {
    const search = () => ({ ...body({ modern: 1 }), sources: [{ number: 1, title: "Role of <i>Prakriti</i> &amp; yoga", year: 2024 }] });
    const res = await call(createChatHandler({ fetchImpl: fakeRag({ search }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger }), "yoga");
    assert.equal(res.payload.sources[0].title, "Role of Prakriti & yoga");
  });
  it("a quoted case report line is not shown as the research finding", () => {
    const text = plainAnswer({ classical_refs: [], sources: [{ number: 1, title: "T" }], findings: [{ text: "Case 3: The patient reported that he used to have reduced appetite.", source: 1 }] });
    assert.ok(!/patient/i.test(text));
    assert.match(text, /1 study on this topic found/);
  });
  it("a pain question keeps pain studies and drops unrelated ones", () => {
    const sources = [{ number: 1, title: "A Case Report on Management of Liver Cirrhosis Using Ayurveda" },
      { number: 2, title: "Ayurvedic Treatment for Lumbar Disc Herniation With Radiculopathy" }];
    const out = keepOnTopicStudies("WHAT IS PAIN?", { sources, findings: [], gaps: [] });
    assert.deepEqual(out.sources.map((s) => s.number), [2]);
  });
  it("a skewer (śūlaka) is not read as pain", () => {
    assert.ok(!verseTerms([{ text: "hāridra-śūlaka-prota-pācitam" }]).includes("pain (śūla)"));
  });
});

describe("topic check (AYURPARAM_TOPIC_CHECK)", () => {
  const CSR = { number: 1, title: "Prakriti phenotyping in Central Serous Retinopathy (CSR): case series on Ayurvedic therapeutic outcomes in Vata individuals.", year: 2025, pmid: "41488094" };
  const SLEEP = { number: 2, title: "Effect of Ashwagandha on sleep quality: a randomised trial", year: 2024, pmid: "2" };
  const result = { answer: "x", sources: [CSR, SLEEP], classical_refs: [], gaps: [],
    findings: [{ text: "The emphasis on lifestyle correction- timely sleep ...", source: 1 }, { text: "TEST sleep improved", source: 2 }] };

  it("drops a study whose title is about another topic, with its findings, and says how many", () => {
    const out = keepOnTopicStudies("What does Ayurveda say about good sleep?", result);
    assert.deepEqual(out.sources.map((s) => s.pmid), ["2"]);
    assert.deepEqual(out.findings.map((f) => f.source), [2]);
    assert.deepEqual(out.search_stats, { studies_found: 2, studies_shown: 1, studies_off_topic: 1, passages_found: 0 });
    assert.ok(out.gaps.some((g) => /1 study\(ies\) matched a word of the question but were about another topic/.test(g)));
  });

  it("insomnia and nidra count as the sleep topic; a question with no topic word changes nothing", () => {
    assert.ok(topicStems("good sleep").includes("insomn"));
    const nothing = keepOnTopicStudies("What does Ayurveda say?", result);
    assert.equal(nothing.sources.length, 2);
  });

  it("a herb's Latin name and a Hinglish question still count as the topic", () => {
    const withania = { number: 1, title: "Withania somnifera root extract and stress in adults", pmid: "11" };
    const knee = { number: 2, title: "Curcumin in knee osteoarthritis: a meta-analysis", pmid: "12" };
    const other = { number: 3, title: "Tulsi in fever", pmid: "13" };
    const hinglish = keepOnTopicStudies("Ashwagandha ke kya fayde hain?", { sources: [withania, other], findings: [], gaps: [] });
    assert.deepEqual(hinglish.sources.map((s) => s.pmid), ["11"]);
    const turmeric = keepOnTopicStudies("Turmeric for joint pain", { sources: [knee, other], findings: [], gaps: [] });
    assert.deepEqual(turmeric.sources.map((s) => s.pmid), ["12"]);
    for (const word of ["kya", "fayde", "hain"]) assert.ok(!topicStems("Ashwagandha ke kya fayde hain?").includes(word));
  });

  it("when every study is off topic, the gap says so", () => {
    const out = keepOnTopicStudies("good sleep", { ...result, sources: [CSR], findings: [result.findings[0]] });
    assert.equal(out.sources.length, 0);
    assert.ok(out.gaps.some((g) => /may be a research gap/.test(g)));
  });

  it("is on by default in the proxy, and off only when AYURPARAM_TOPIC_CHECK is 0", async () => {
    const search = () => ({ ...body({}), sources: [CSR, SLEEP], findings: result.findings, answer: "Retrieved 2 modern studies." });
    const off = await call(createChatHandler({ fetchImpl: fakeRag({ search }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger }), "good sleep");
    assert.equal(off.payload.sources.length, 2);
    const { AYURPARAM_TOPIC_CHECK: _off, ...DEFAULT_ENV } = RAG_ENV;
    const on = await call(createChatHandler({ fetchImpl: fakeRag({ search }), connectGradio: fakeGradio(), env: DEFAULT_ENV, logger: silentLogger }), "good sleep");
    assert.equal(on.payload.sources.length, 1);
    assert.equal(on.payload.search_stats.studies_off_topic, 1);
  });
});

describe("the message sent to the AyurParam Space", () => {
  const verified = (text = "TEST sleep quality improved [1].", sources = [1]) => ({
    body: { claims: [{ text, sources }], answer: text, answer_label: "TEST label" }
  });
  const make = ({ search, verify, gradio, env = {}, gradioCalls = [] }) => ({
    handler: createChatHandler({
      fetchImpl: fakeRag({ search, verify }),
      connectGradio: fakeGradio({ calls: gradioCalls, ...gradio }),
      env: { ...RAG_ENV, ...MODEL_ON, ...env }, logger: silentLogger
    }),
    gradioCalls
  });

  it("builds one complete prompt that the Space reads as the brain prompt", () => {
    const message = researchMessage("ashwagandha for sleep?", "[1] TEST trial 1. TEST sleep quality improved.");
    assert.ok(message.startsWith(BRAIN_PREFIX), message.slice(0, 40));
    assert.match(message, /\[1\] TEST trial 1\./);
    assert.match(message, /ashwagandha for sleep\?/);
    assert.match(message, /citation/);                       // the grounding rules are present
  });

  it("sends only the ask when there are no passages, so the lane planner is not given answer rules", () => {
    const message = researchMessage("Give only search keywords.\n\nQUESTION: nidrā", "");
    assert.ok(message.startsWith(BRAIN_PREFIX), message.slice(0, 40));
    assert.match(message, /QUESTION: nidrā/);
    assert.ok(!message.includes("स्रोत / Sources:"), message);
    for (const empty of [null, undefined, "   "]) assert.equal(researchMessage("ask", empty), researchMessage("ask", ""));
  });

  it("asks the /chat endpoint, which is the only one the Space has", async () => {
    const { handler, gradioCalls } = make({ search: () => body({ modern: 1 }), verify: () => verified() });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(res.payload.mode, "grounded_answer");
    const predicts = gradioCalls.filter((c) => c.endpoint === "/chat");
    assert.equal(predicts.length, gradioCalls.length);                     // nothing went to /research
    assert.equal(predicts[0].args.length, 2, "ChatInterface needs the message and the history");
    assert.deepEqual(predicts[0].args[1], [], "the history goes empty: one question must not colour the next");
    assert.ok(predicts[0].args[0].startsWith(BRAIN_PREFIX));
    assert.match(predicts[0].args[0], /ashwagandha sleep/);
    assert.match(predicts[0].args[0], /TEST trial 1/);                // the retrieved passage is in the prompt
  });

  it("sends the history alongside the message, which is what the Space actually requires", async () => {
    /* From the Space's own run log, on a call that sent the message alone:
         ValueError: An event handler (chat) didn't receive enough input values (needed: 2, got: 1).
         Wanted inputs: [Textbox, State]
       gr.ChatInterface checks the input count before the function runs, so the model was never reached and
       every answer fell back to "AyurParam model did not respond". Sending [message, []] returns a real answer. */
    const { handler, gradioCalls } = make({ search: () => body({ modern: 1 }), verify: () => verified() });
    await call(handler, "ashwagandha sleep");
    for (const predicted of gradioCalls.filter((c) => c.endpoint === "/chat")) {
      assert.ok(Array.isArray(predicted.args), "ChatInterface takes positional inputs, not a named message");
      assert.equal(predicted.args.length, 2, "needed: 2, got: 1 is exactly the failure this guards");
      assert.equal(typeof predicted.args[0], "string");
      assert.deepEqual(predicted.args[1], []);
    }
  });

  it("a notebook app with only /predict (plain gr.Interface, e.g. a gradio.live link) gets question and sources", async () => {
    const seen = [];
    const { handler } = make({
      search: () => body({ modern: 1 }), verify: () => verified(),
      gradio: { predict: (endpoint, args) => {
        seen.push(endpoint);
        if (endpoint !== "/predict") throw new Error("There is no endpoint matching that name of fn_index matching that number.");
        assert.ok(args.question && args.sources.includes("[1]"));
        return { data: ["TEST sleep quality improved [1]."] };
      } }
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.deepEqual(seen, ["/chat", "/research", "/predict"]);
    assert.equal(res.payload.mode, "grounded_answer");
  });

  it("a notebook app with another endpoint name is found from its own API list", async () => {
    const seen = [];
    const { handler } = make({
      search: () => body({ modern: 1 }), verify: () => verified(),
      gradio: {
        api: { named_endpoints: { "/answer_question": { parameters: [{ parameter_name: "question" }, { parameter_name: "sources" }] } } },
        predict: (endpoint, args) => {
          seen.push(endpoint);
          if (endpoint !== "/answer_question") throw new Error("There is no endpoint matching that name of fn_index matching that number.");
          assert.ok(args.question && args.sources.includes("[1]"));
          return { data: ["TEST sleep quality improved [1]."] };
        }
      }
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.deepEqual(seen, ["/chat", "/research", "/predict", "/answer_question"]);
    assert.equal(res.payload.mode, "grounded_answer");
  });

  it("falls back to /research only for a Space that reports no /chat", async () => {
    const seen = [];
    const { handler } = make({
      search: () => body({ modern: 1 }), verify: () => verified(),
      gradio: { predict: (endpoint) => {
        seen.push(endpoint);
        if (endpoint === "/chat") throw new Error("No endpoint matching /chat");
        return { data: ["TEST sleep quality improved [1]."] };
      } }
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.deepEqual(seen, ["/chat", "/research"]);
    assert.equal(res.payload.mode, "grounded_answer");
  });

  it("never falls back to /research on any other failure; a busy Space is asked once more on /chat", async () => {
    const seen = [];
    const { handler } = make({
      search: () => body({ modern: 1 }),
      gradio: { predict: (endpoint) => { seen.push(endpoint); throw new Error("GPU task aborted"); } }
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.deepEqual(seen, ["/chat", "/chat"]);
    assert.equal(res.payload.model_status, "not_working");
    assert.ok(res.payload.answer.startsWith(MODEL_NO_RESPONSE_LINE));
  });
});

describe("AyurParam answer in a second request (/api/summary)", () => {
  const ENV = { ...RAG_ENV, ...MODEL_ON };
  const verified = () => ({ body: { claims: [{ text: "TEST sleep quality improved [1].", sources: [1] }], answer: "TEST sleep quality improved [1].", answer_label: "TEST label" } });
  it("with summary: later, /api/chat searches only, gives a plain line and says the answer is pending", async () => {
    const gradioCalls = [];
    const handler = createChatHandler({ fetchImpl: fakeRag({ search: () => body({ modern: 1, classical: 2 }) }), connectGradio: fakeGradio({ calls: gradioCalls }), env: ENV, logger: silentLogger });
    const res = fakeResponse();
    await handler({ method: "POST", body: { data: ["ashwagandha sleep"], summary: "later" } }, res);
    assert.equal(gradioCalls.length, 0);
    assert.equal(res.payload.summary_pending, true);
    assert.equal(res.payload.model_status, "pending");
    assert.match(res.payload.answer, /2 classical verses from TESTWORK/);
  });

  it("a long task-like question is searched by its key words, and a refused or failed search still lets AyurParam answer", async () => {
    const long = "Identify a research gap in classical Ayurveda where an Ayurvedic concept is described in ancient texts, but its mechanism is not yet clearly established in modern biomedical research. Provide relevant Sanskrit references. Do not invent connections.";
    const calls = [];
    for (const search of [() => ({ status: 400 }), () => ({ status: 500 }), () => body({ modern: 1 })]) {
      const handler = createChatHandler({ fetchImpl: fakeRag({ search, calls }), connectGradio: fakeGradio({}), env: ENV, logger: silentLogger });
      const res = fakeResponse();
      await handler({ method: "POST", body: { data: [long], summary: "later" } }, res);
      assert.equal(res.statusCode, 200);
      assert.equal(res.payload.summary_pending, true);
    }
    const asked = searches(calls)[0].payload.question;
    assert.ok(asked.length < 160 && /research gap/.test(asked) && !/provide|invent/i.test(asked));
  });

  it("/api/summary asks the model with the whole budget and returns the checked answer", async () => {
    const gradioCalls = [];
    const handler = createSummaryHandler({ fetchImpl: fakeRag({ search: () => ({}), verify: () => verified() }), connectGradio: fakeGradio({ calls: gradioCalls }), env: ENV, logger: silentLogger });
    const res = fakeResponse();
    const research = body({ modern: 1, classical: 1 });
    await handler({ method: "POST", body: { question: "ashwagandha sleep", research, profile: { prakriti: "vata" } } }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(gradioCalls.length, 1);
    assert.ok(gradioCalls[0].args[0].includes("vata prakriti"));
    assert.equal(res.payload.mode, "grounded_answer");
    assert.equal(res.payload.model_status, "working");
    assert.ok(!("sources" in res.payload));
  });

  it("/api/summary: model busy -> not_working; switch off -> off; bad input -> 400", async () => {
    const busyHandler = createSummaryHandler({ fetchImpl: fakeRag({ search: () => ({}) }), connectGradio: fakeGradio({ predict: async () => { throw new Error("quota"); } }),
      env: { ...ENV, AYURPARAM_TOTAL_BUDGET_MS: "12000" }, logger: silentLogger });
    let res = fakeResponse();
    await busyHandler({ method: "POST", body: { question: "ashwagandha", research: body({ classical: 1 }) } }, res);
    assert.equal(res.payload.model_status, "not_working");
    const offHandler = createSummaryHandler({ fetchImpl: fakeRag({ search: () => ({}) }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger });
    res = fakeResponse();
    await offHandler({ method: "POST", body: { question: "ashwagandha", research: {} } }, res);
    assert.equal(res.payload.model_status, "off");
    res = fakeResponse();
    await offHandler({ method: "POST", body: { research: {} } }, res);
    assert.equal(res.statusCode, 400);
  });

  it("Hinglish and English questions get Sanskrit terms for the verses and English words for the studies", () => {
    assert.equal(classicalQuery("Ghee ke kya fayde hain?"), "ghṛta");
    assert.equal(modernQuery("Ghee ke kya fayde hain?"), "ghee");
    assert.equal(modernQuery("Haldi ke fayde"), "turmeric");
    assert.equal(classicalQuery("Haldi ke fayde"), "haridrā");
    assert.equal(classicalQuery("Turmeric for joint pain"), "haridrā sandhi sandhivāta śūla vedanā");
    assert.equal(modernQuery("What does Ayurveda say about digestion?"), "");   // plain English: the first search was already English
    assert.equal(iastHints("tell me about sleep"), "nidrā");
  });

  it("a Sanskrit word typed without accents finds its verses; 'defination' and other ask words are not searched", () => {
    assert.equal(classicalQuery("nidra defination"), "nidrā");
    assert.equal(modernQuery("nidra defination"), "sleep");
    assert.equal(classicalQuery("Ritucharya meaning"), "ṛtucaryā");
    assert.equal(modernQuery("ashwagandha for sleep"), "");   // English names are already in the list
  });

  it("suggested questions follow the question and change from question to question", () => {
    assert.deepEqual(suggestionsFor("nidra defination"), ["What is the right time to sleep in Ayurveda?", "Is sleeping in the day good, according to Ayurveda?", "Which foods help sleep in Ayurveda?"]);
    assert.ok(suggestionsFor("Ashwagandha ke kya fayde hain?").every((q) => /ashwagandha|rasayana/i.test(q)));
    assert.notDeepEqual(suggestionsFor("fgersgt"), suggestionsFor("xyzzy"));
    assert.ok(!suggestionsFor("What is Dinacharya?").includes("What is Dinacharya?"));
  });

  it("verses that do not name the question's term are dropped (Brahma Muhurta)", () => {
    const refs = [{ text: "ghṛtaṃ tailaṃ pathyam muhur muhuḥ" }, { text: "brāhme muhūrte uttiṣṭhet svastho rakṣārtham āyuṣaḥ" }];
    assert.equal(keepOnTopicVerses("What is Brahma Muhurta?", { classical_refs: refs }).classical_refs.length, 1);
    assert.equal(keepOnTopicVerses("hello there", { classical_refs: refs }).classical_refs.length, 2);   // no known term: unchanged
  });

  it("a pasted list number or code fence is not part of the question", () => {
    assert.equal(cleanQuestion("2. ```\nWhat does Ayurveda say about digestion (agni)?"), "What does Ayurveda say about digestion (agni)?");
  });

  it("verses that name none of the question's terms get one more classical search", () => {
    assert.equal(classicalOnTopic("Dinacharya ke niyam kya hain?", [{ text: "viṣayapravaṇaṃ sattvaṃ niyamātmikā" }]), false);
    assert.equal(classicalOnTopic("Turmeric for joint pain", [{ text: "haridrā-vahninā" }]), true);
    assert.equal(planPasses("Dinacharya ke niyam kya hain?", { sources: [], classical_refs: [{ text: "niyamātmikā" }] }).classical, "dinacaryā");
  });
});

describe("a question asked in the plural still finds its own topic", () => {
  // Live /api/chat for "What are the three doshas in Ayurveda?" set all three retrieved studies aside as being about
  // another topic. One of them was "Development of a reliable Dosha self-assessment questionnaire". The stem was cut at
  // more than six characters, so the six-letter "doshas" kept its s and no longer matched the singular in the title.
  it("keeps a study whose title names the topic in the singular", () => {
    const sources = [{ number: 1, title: "Development of a reliable Dosha self-assessment questionnaire" }];
    const out = keepOnTopicStudies("What are the three doshas in Ayurveda?", { sources, classical_refs: [], findings: [], gaps: [] });
    assert.equal(out.sources.length, 1, "the paper that names doshas is not about another topic");
    assert.ok(!(out.gaps || []).some((g) => /No modern study on this topic/.test(g)), "and no gap line claims none was found");
  });

  it("drops the plural ending on the short Sanskrit terms that are usually asked that way", () => {
    for (const [asked, want] of [["doshas", "dosha"], ["dhatus", "dhatu"], ["gunas", "guna"], ["nadis", "nadi"], ["malas", "mala"]]) {
      assert.ok(topicStems(`What are the ${asked}?`).includes(want), `${asked} should search for ${want}`);
    }
  });

  it("leaves a singular that ends in s alone", () => {
    // ojas and rasas are not plurals; four letters or fewer keep their ending.
    assert.deepEqual(topicStems("What is ojas in Ayurveda?"), ["ojas"]);
  });

  it("does not treat a count as the topic", () => {
    const stems = topicStems("What are the three doshas in Ayurveda?");
    assert.ok(!stems.includes("three"), "a paper that merely says three is not on topic");
    assert.deepEqual(stems, ["dosha"]);
  });

  it("still sets aside a study that genuinely names another topic", () => {
    const sources = [{ number: 1, title: "A trial of turmeric for knee pain" }];
    const out = keepOnTopicStudies("What are the three doshas in Ayurveda?", { sources, classical_refs: [], findings: [], gaps: [] });
    assert.equal(out.sources.length, 0);
    assert.equal(out.search_stats.studies_off_topic, 1);
  });
});

describe("SambaNova writes the answer when the Space does not", () => {
  // On the live site the AyurParam Space mostly does not answer, so every question fell through to "AyurParam model
  // did not respond". SambaNova is asked with the same prompt, so the format, the citation rules and the safety rules
  // do not change, and its text still goes through the sentence check.
  const KEY = { SAMBANOVA_API_KEY: "TEST-KEY" };
  const passes = () => ({ body: { claims: [{ text: "TEST sleep quality improved [1].", sources: [1] }],
    answer: "TEST sleep quality improved [1].", answer_label: "TEST label: written from the sources below." } });
  const silentSpace = { predict: () => { throw new Error("TEST space is down"); } };
  const withSamba = (ragFetch, content = "TEST sleep quality improved [1].") => async (url, options) => {
    if (String(url).startsWith("https://api.sambanova.ai/")) {
      return { ok: true, status: 200, json: async () => ({ choices: [{ message: { content } }] }) };
    }
    return ragFetch(url, options);
  };
  const make = ({ search, verify, env = {}, content, calls = [] } = {}) => createChatHandler({
    fetchImpl: withSamba(fakeRag({ search, verify, calls }), content),
    connectGradio: fakeGradio(silentSpace),
    env: { ...RAG_ENV, ...MODEL_ON, ...KEY, ...env }, logger: silentLogger
  });

  it("answers instead of saying the model did not respond", async () => {
    const res = await call(make({ search: () => body({ modern: 1 }), verify: passes }), "ashwagandha sleep");
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.model_status, "working");
    assert.equal(res.payload.answer_writer, "sambanova");
    assert.equal(res.payload.answer_model, "DeepSeek-V3.1");
    assert.ok(!String(res.payload.answer).includes(MODEL_NO_RESPONSE_LINE), res.payload.answer);
  });

  it("goes through the same sentence check: text it cannot pass is not the answer", async () => {
    const res = await call(make({ search: () => body({ modern: 1 }) }), "ashwagandha sleep");   // no verify: nothing passes
    assert.equal(res.payload.model_status, "unchecked");
    assert.equal(res.payload.answer_writer, "sambanova", "and the page is still told who wrote it");
    assert.ok(String(res.payload.answer).startsWith(MODEL_UNCHECKED_LINE));
  });

  it("is not asked at all without a key: nothing changes for a deploy that has none", async () => {
    const sent = [];
    const handler = createChatHandler({
      fetchImpl: async (url, options) => { sent.push(String(url)); return fakeRag({ search: () => body({ modern: 1 }) })(url, options); },
      connectGradio: fakeGradio(silentSpace), env: { ...RAG_ENV, ...MODEL_ON }, logger: silentLogger
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.ok(!sent.some((u) => u.includes("sambanova")), "no call is made");
    assert.equal(res.payload.model_status, "not_working");
    assert.equal(res.payload.answer_writer, undefined);
  });

  it("falls through to the plain answer when the day's free requests are used up", async () => {
    const handler = createChatHandler({
      fetchImpl: async (url, options) => (String(url).startsWith("https://api.sambanova.ai/")
        ? { ok: false, status: 429 }
        : fakeRag({ search: () => body({ modern: 1 }) })(url, options)),
      connectGradio: fakeGradio(silentSpace), env: { ...RAG_ENV, ...MODEL_ON, ...KEY }, logger: silentLogger
    });
    const res = await call(handler, "ashwagandha sleep");
    assert.equal(res.statusCode, 200, "a spent free tier is not an error for the reader");
    assert.equal(res.payload.model_status, "not_working");
    assert.ok(res.payload.sources.length, "the retrieved evidence is still shown");
  });

  it("writes the term explanation too, when nothing was retrieved", async () => {
    const res = await call(make({ search: () => body({}), content: "TEST ojas is vital strength." }), "what is ojas");
    assert.equal(res.payload.mode, "model");
    assert.equal(res.payload.answer_writer, "sambanova");
    assert.match(res.payload.answer, /TEST ojas is vital strength/);
  });
});

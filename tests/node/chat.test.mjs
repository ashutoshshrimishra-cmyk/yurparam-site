import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  DEFAULT_CHAT_API_URL,
  MAX_BODY_BYTES,
  createChatHandler,
  createSummaryHandler,
  extractQuestion,
  parseGradioEvents,
  readChatConfig,
  readGroundedConfig,
  readRagConfig,
  sanitizeResearch
} from "../../api/chat.mjs";
import { GREETING_LINE, SUGGESTED_QUESTIONS, suggestionsFor } from "../../api/topic.mjs";

function fakeResponse() {
  const res = {
    statusCode: null,
    payload: null,
    headers: {},
    setHeader(name, value) {
      res.headers[name.toLowerCase()] = value;
    },
    status(code) {
      res.statusCode = code;
      return res;
    },
    json(payload) {
      res.payload = payload;
    },
    body: "",
    ended: false,
    flushHeaders() {},
    write(chunk) { res.body += String(chunk); },
    end() { res.ended = true; }
  };
  return res;
}

const silentLogger = { error() {}, warn() {} };

// Stand-in for @gradio/client: records connect() and predict() calls. TEST DATA only.
function fakeGradio({ answer = "Dinacharya is a daily routine.", calls = [], predict } = {}) {
  return async (origin, options) => {
    calls.push({ kind: "connect", origin, options });
    return {
      predict: async (endpoint, payload) => {
        calls.push({ kind: "predict", endpoint, payload });
        if (predict) return predict(endpoint, payload);
        return { data: [answer] };
      }
    };
  };
}

const noFetch = async () => {
  throw new Error("fetch must not be called in clinical mode");
};

// The topic check is on by default; these tests use TEST titles that name no topic, so they switch it off.
const RAG_ENV = { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN", AYURPARAM_TOPIC_CHECK: "0", AYURPARAM_CLASSICAL_SECOND_PASS: "0" };
const RAG_BODY = {
  answer: "Retrieved 1 modern study and 1 classical passage; see the sources below.",
  sources: [{ number: 1, title: "TEST trial", journal: "TEST J", year: 2024, study_type: "rct", url: "https://europepmc.org/article/MED/1",
              pmid: "1", doi: null, abstract_only: false, flags: ["internal"] }],
  classical_refs: [{ work: "TESTWORK", reference: "T 1.1", text: "TEST verse", licence: "CC-BY-SA-3.0", attribution: "TEST" }],
  findings: [{ text: "TEST finding.", source: 1, kind: "verbatim_from_source" }],
  gaps: ["TEST gap"],
  gap_candidates: [{ category: "methodological", rule_id: "MET-1", statement: "TEST statement", evidence_ids: ["S1"], status: "verified", coverage: { x: 1 } }],
  concept_bridges: [{ classical_term: "TESTnidra", modern_term: "TEST sleep", label: "partial", reviewer: "internal",
                      confidence: { score: 0.734, band: "high", basis: { modern_sources: [1] } } }],
  meta: {
    request_id: "secret-internal",
    search_log: { date: "2026-12-14T00:00:00+00:00", databases: [{ name: "Europe PMC", collection: "modern", index_query: "TEST" }],
                  queries: [{ variant: "original", text: "Brahma Muhurta" }], screening: [{ id: "internal" }],
                  counts: { screened: 6, included: 2, excluded: 4 } }
  }
};

function ragFetch({ body = RAG_BODY, status = 200, calls = [] } = {}) {
  return async (url, options = {}) => {
    calls.push({ url, options });
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
  };
}

async function call(handler, req) {
  const res = fakeResponse();
  await handler(req, res);
  return res;
}

describe("extractQuestion", () => {
  it("accepts a parsed body and trims the question", () => {
    assert.equal(extractQuestion({ data: ["  Agni kya hai?  ", []] }), "Agni kya hai?");
  });

  it("accepts a JSON string or Buffer body, as Vercel may pass", () => {
    assert.equal(extractQuestion('{"data":["Dosha?",[]]}'), "Dosha?");
    assert.equal(extractQuestion(Buffer.from('{"data":["Dosha?",[]]}')), "Dosha?");
  });

  it("rejects missing, empty, non-string and over-long questions with 400", () => {
    for (const body of [undefined, null, {}, { data: [] }, { data: ["   "] }, { data: [42] }, { data: ["a".repeat(601)] }]) {
      assert.throws(() => extractQuestion(body), { statusCode: 400 }, JSON.stringify(body));
    }
  });

  it("allows exactly 600 characters", () => {
    assert.equal(extractQuestion({ data: ["a".repeat(600)] }).length, 600);
  });

  it("rejects invalid JSON strings with 400", () => {
    assert.throws(() => extractQuestion("{bad"), { statusCode: 400 });
  });

  it("rejects bodies over 64 KiB with 413, parsed or not", () => {
    const pad = "x".repeat(MAX_BODY_BYTES);
    assert.throws(() => extractQuestion({ data: ["hi"], pad }), { statusCode: 413 });
    assert.throws(() => extractQuestion(JSON.stringify({ data: ["hi"], pad })), { statusCode: 413 });
  });
});

describe("readChatConfig", () => {
  it("defaults to the current Space and a 55 s timeout", () => {
    assert.deepEqual(readChatConfig({}), { apiUrl: DEFAULT_CHAT_API_URL, timeoutMs: 55_000 });
  });

  it("reads URL and timeout from the environment", () => {
    const config = readChatConfig({
      AYURPARAM_CHAT_API_URL: "https://example.hf.space/gradio_api/call/chat/",
      AYURPARAM_CHAT_TIMEOUT_MS: "1200"
    });
    assert.deepEqual(config, { apiUrl: "https://example.hf.space/gradio_api/call/chat", timeoutMs: 1200 });
  });

  it("allows http only for localhost", () => {
    assert.equal(readChatConfig({ AYURPARAM_CHAT_API_URL: "http://127.0.0.1:9/chat" }).apiUrl, "http://127.0.0.1:9/chat");
    assert.throws(() => readChatConfig({ AYURPARAM_CHAT_API_URL: "http://example.com/chat" }));
  });

  it("rejects invalid timeouts", () => {
    for (const value of ["0", "-5", "1.5", "soon"]) {
      assert.throws(() => readChatConfig({ AYURPARAM_CHAT_TIMEOUT_MS: value }), undefined, value);
    }
  });
});

describe("parseGradioEvents", () => {
  it("returns the complete answer", () => {
    assert.equal(parseGradioEvents('event: generating\ndata: ["Dina"]\n\nevent: complete\ndata: ["Dinacharya"]\n\n'), "Dinacharya");
  });

  it("throws on an error event or malformed data", () => {
    assert.throws(() => parseGradioEvents("event: error\ndata: null\n\n"));
    assert.throws(() => parseGradioEvents("event: complete\ndata: {oops\n\n"));
    assert.throws(() => parseGradioEvents('event: complete\ndata: ["  "]\n\n'));
  });
});

describe("chat handler, clinical Space (no AYURPARAM_RAG_API_URL)", () => {
  it("returns 405 with an Allow header for non-POST requests", async () => {
    const res = await call(createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio(), env: {}, logger: silentLogger }), { method: "GET" });
    assert.equal(res.statusCode, 405);
    assert.equal(res.headers.allow, "POST");
  });

  it("validates before contacting the Space", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["a".repeat(601)] } });
    assert.equal(res.statusCode, 400);
    assert.equal(calls.length, 0);
  });

  it("answers greetings without calling the model", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["Hello"] } });
    assert.equal(res.statusCode, 200);
    assert.match(res.payload.answer, /AyurParam/);
    assert.equal(res.payload.mode, "greeting");
    assert.equal(calls.length, 0);
    for (const word of ["hiiii", "Hii!!", "hey there", "Good morning", "helloooo"]) {
      const again = await call(handler, { method: "POST", body: { data: [word] } });
      assert.equal(again.payload.mode, "greeting", word);
      assert.ok(again.payload.suggestions.length >= 3);
    }
  });

  it("does not treat a real Hindi question that starts with a greeting as a greeting", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["hi, वात दोष क्या है?"] } });
    assert.equal(res.statusCode, 200);
    assert.equal(calls.filter((c) => c.kind === "predict").length, 1);
    assert.equal(calls.find((c) => c.kind === "predict").payload[0], "hi, वात दोष क्या है?");
  });

  it("answers keyboard mash itself and does not call the model", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["fcdfcsd"] } });
    assert.equal(res.statusCode, 200);
    assert.match(res.payload.answer, /could not understand/);
    assert.equal(res.payload.mode, "model");
    assert.equal(calls.length, 0);
    const devanagari = [];
    await call(createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls: devanagari }), env: {}, logger: silentLogger }),
      { method: "POST", body: { data: ["वात"] } });
    assert.equal(devanagari.filter((c) => c.kind === "predict").length, 1);
  });

  it("warns when the research API URL is missing", async () => {
    const logged = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio(), env: {}, logger: { error() {}, warn: (m) => logged.push(m) } });
    await call(handler, { method: "POST", body: { data: ["Agni?"] } });
    assert.match(logged.join(" "), /AYURPARAM_RAG_API_URL is not set/);
  });

  it("sends only the trimmed question to /chat and returns the answer", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, {
      method: "POST",
      body: { data: ["  Dinacharya?  ", ["injected history"]], session_hash: "x", fn_index: 99 }
    });
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.payload, { answer: "Dinacharya is a daily routine.", mode: "model" });
    assert.equal(calls[0].origin, new URL(DEFAULT_CHAT_API_URL).origin);
    // The Space's /chat endpoint takes one input (message); client-sent history is dropped.
    assert.deepEqual(calls[1], { kind: "predict", endpoint: "/chat", payload: ["Dinacharya?", []] });
  });

  it("sends HF_TOKEN only to *.hf.space, never back to the browser", async () => {
    const calls = [];
    const env = { HF_TOKEN: "TEST-ONLY-NOT-A-TOKEN" };
    const res = await call(createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env, logger: silentLogger }),
      { method: "POST", body: { data: ["Agni?"] } });
    assert.equal(res.statusCode, 200);
    assert.equal(calls[0].options.token, "TEST-ONLY-NOT-A-TOKEN");
    assert.ok(!JSON.stringify(res.payload).includes("TEST-ONLY") && !JSON.stringify(res.headers).includes("TEST-ONLY"));
    const tunnel = [];
    await call(createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls: tunnel }), logger: silentLogger,
      env: { ...env, AYURPARAM_CHAT_API_URL: "https://abc.gradio.live/gradio_api/call/chat" } }), { method: "POST", body: { data: ["Agni?"] } });
    assert.deepEqual(tunnel[0].options, {});
  });

  it("returns 504 when the Space does not answer within the timeout", async () => {
    const hanging = fakeGradio({ predict: () => new Promise(() => {}) });
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: hanging, env: { AYURPARAM_CHAT_TIMEOUT_MS: "30" }, logger: silentLogger });
    const started = Date.now();
    const res = await call(handler, { method: "POST", body: { data: ["Agni?"] } });
    assert.equal(res.statusCode, 504);
    assert.ok(Date.now() - started < 2000);
    assert.deepEqual(Object.keys(res.payload), ["error"]);
  });

  it("never returns upstream detail to the browser", async () => {
    const secret = "INTERNAL-TRACE ZeroGPU quota user=abc";
    const cases = [
      fakeGradio({ predict: () => ({ data: ["   "] }) }),
      fakeGradio({ predict: () => ({ data: [] }) }),
      fakeGradio({ predict: () => { throw new Error(secret); } }),
      async () => { throw new Error(secret); }
    ];
    for (const connectGradio of cases) {
      const logged = [];
      const handler = createChatHandler({ fetchImpl: noFetch, connectGradio, env: {}, logger: { error: (...args) => logged.push(args.join(" ")) } });
      const res = await call(handler, { method: "POST", body: { data: ["Agni?"] } });
      assert.equal(res.statusCode, 502);
      assert.deepEqual(Object.keys(res.payload), ["error"]);
      assert.ok(!JSON.stringify(res.payload).includes(secret));
      assert.equal(logged.length, 1);
    }
  });

  it("returns 500 without detail when the configuration is invalid", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), logger: silentLogger,
      env: { AYURPARAM_CHAT_API_URL: "http://evil.example/chat" } });
    const res = await call(handler, { method: "POST", body: { data: ["Agni?"] } });
    assert.equal(res.statusCode, 500);
    assert.equal(calls.length, 0);
    assert.ok(!JSON.stringify(res.payload).includes("evil"));
  });
});

describe("readRagConfig", () => {
  it("is off without AYURPARAM_RAG_API_URL", () => {
    assert.equal(readRagConfig({}), null);
  });

  it("builds the /search URL and keeps the token only for *.hf.space", () => {
    assert.deepEqual(readRagConfig(RAG_ENV), { searchUrl: "https://example-rag.hf.space/search", timeoutMs: 20_000, token: "TEST-RAG-TOKEN" });
    assert.equal(readRagConfig({ ...RAG_ENV, AYURPARAM_RAG_API_URL: "https://other.example/api/" }).token, "");
    assert.equal(readRagConfig({ ...RAG_ENV, AYURPARAM_RAG_API_URL: "https://other.example/api/" }).searchUrl, "https://other.example/api/search");
  });

  it("rejects plain http except localhost, and bad timeouts", () => {
    assert.throws(() => readRagConfig({ AYURPARAM_RAG_API_URL: "http://example.com" }));
    assert.equal(readRagConfig({ AYURPARAM_RAG_API_URL: "http://127.0.0.1:7/" }).searchUrl, "http://127.0.0.1:7/search");
    assert.throws(() => readRagConfig({ ...RAG_ENV, AYURPARAM_RAG_TIMEOUT_MS: "soon" }));
  });
});

describe("chat handler, research API (AYURPARAM_RAG_API_URL set)", () => {
  it("posts the question and passes the research JSON through, known fields only", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: ragFetch({ calls }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["  Brahma Muhurta  "] } });
    assert.equal(res.statusCode, 200);
    assert.equal(calls[0].url, "https://example-rag.hf.space/search");
    assert.deepEqual(JSON.parse(calls[0].options.body), { question: "Brahma Muhurta" });
    assert.equal(calls[0].options.headers.Authorization, "Bearer TEST-RAG-TOKEN");
    assert.deepEqual(Object.keys(res.payload), ["mode", "answer", "sources", "classical_refs", "findings", "gaps", "gap_candidates", "concept_bridges", "withheld_records", "search_log", "emergency", "lanes", "verse_summary", "suggestions"]);
    assert.equal(res.payload.mode, "retrieval_only");
    assert.deepEqual(res.payload.lanes, { modern: { count: 1, second_pass: false, searched_as: null }, classical: { count: 1, second_pass: false, searched_as: null } });
    assert.equal(res.payload.emergency, null);
    assert.equal(res.payload.gap_candidates[0].status, "candidate");          // "verified" from upstream is not trusted
    assert.equal(res.payload.gap_candidates[0].coverage, undefined);
    assert.deepEqual(res.payload.concept_bridges, [{ classical_term: "TESTnidra", modern_term: "TEST sleep", label: "partial",
                                                     confidence: { score: 0.73, band: "high" } }]);
    assert.deepEqual(res.payload.search_log.counts, { screened: 6, included: 2, excluded: 4 });
    assert.equal(res.payload.search_log.screening, undefined);
    assert.equal(res.payload.sources[0].study_type, "rct");
    assert.equal(res.payload.sources[0].flags, undefined);
    assert.deepEqual(res.payload.findings, [{ text: "TEST finding.", source: 1 }]);
    assert.equal(res.payload.classical_refs[0].reference, "T 1.1");
    assert.ok(!JSON.stringify(res.payload).includes("TEST-RAG-TOKEN") && !JSON.stringify(res.payload).includes("secret-internal"));
  });

  it("drops unsafe URLs and odd types instead of passing them on", async () => {
    const body = { ...RAG_BODY, sources: [{ ...RAG_BODY.sources[0], url: "javascript:alert(1)", study_type: "<b>x</b>", year: "2024" }], gaps: [1, "ok"] };
    const res = await call(createChatHandler({ fetchImpl: ragFetch({ body }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger }),
      { method: "POST", body: { data: ["Brahma Muhurta"] } });
    assert.equal(res.statusCode, 200);
    assert.deepEqual([res.payload.sources[0].url, res.payload.sources[0].study_type, res.payload.sources[0].year], [null, null, null]);
    assert.deepEqual(res.payload.gaps, ["ok"]);
  });

  it("licence-review records pass as metadata only, never with text", async () => {
    const body = { ...RAG_BODY, withheld_records: { count: 2, label: "2 records not displayed (licence review)", fields: ["title"],
      records: [{ title: "TEST hidden trial", journal: "TEST J", year: 2020, pmid: "9", doi: null, url: "https://europepmc.org/article/MED/9",
                  text: "TEST hidden abstract", abstract: "TEST hidden abstract" }] } };
    const res = await call(createChatHandler({ fetchImpl: ragFetch({ body }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger }),
      { method: "POST", body: { data: ["Brahma Muhurta"] } });
    assert.deepEqual(res.payload.withheld_records, { count: 2, label: "2 records not displayed (licence review)",
      records: [{ title: "TEST hidden trial", journal: "TEST J", year: 2020, pmid: "9", doi: null, url: "https://europepmc.org/article/MED/9" }] });
    assert.ok(!JSON.stringify(res.payload).includes("TEST hidden abstract"));
  });

  it("empty retrieval stays empty", async () => {
    const body = { answer: "", sources: [], classical_refs: [], findings: [], gaps: ["No modern study was retrieved for this question."] };
    const res = await call(createChatHandler({ fetchImpl: ragFetch({ body }), connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger }),
      { method: "POST", body: { data: ["xyz unknown"] } });
    assert.deepEqual(res.payload, { ...body, gap_candidates: [], concept_bridges: [], withheld_records: null, search_log: null, mode: "retrieval_only", emergency: null,
      suggestions: suggestionsFor("xyz unknown"),
      lanes: { modern: { count: 0, second_pass: false, searched_as: null }, classical: { count: 0, second_pass: false, searched_as: null } } });
  });

  it("maps upstream errors to fixed messages", async () => {
    for (const [fetchImpl, status] of [
      [ragFetch({ status: 503, body: "INTERNAL" }), 502],
      [ragFetch({ body: "not json" }), 502],
      [ragFetch({ body: { sources: [] } }), 502],
      [ragFetch({ status: 400, body: { error: "empty" } }), 400]
    ]) {
      const res = await call(createChatHandler({ fetchImpl, connectGradio: fakeGradio(), env: RAG_ENV, logger: silentLogger }),
        { method: "POST", body: { data: ["Brahma Muhurta"] } });
      assert.equal(res.statusCode, status);
      assert.deepEqual(Object.keys(res.payload), ["error"]);
      assert.ok(!JSON.stringify(res.payload).includes("INTERNAL"));
    }
  });

  it("returns 504 on a research API timeout", async () => {
    const hanging = (_url, { signal }) => new Promise((_resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
    // AbortSignal.timeout() does not keep the event loop alive, so without a timer the test runner sees a pending promise and cancels the file.
    const keepAlive = setInterval(() => {}, 20);
    try {
      const res = await call(createChatHandler({ fetchImpl: hanging, connectGradio: fakeGradio(), logger: silentLogger,
        env: { ...RAG_ENV, AYURPARAM_RAG_TIMEOUT_MS: "30" } }), { method: "POST", body: { data: ["Brahma Muhurta"] } });
      assert.equal(res.statusCode, 504);
    } finally {
      clearInterval(keepAlive);
    }
  });
});

// --- grounded answers (AyurParam writes from the retrieved sources; every sentence checked upstream) ---------

const GROUNDED_ENV = { ...RAG_ENV, AYURPARAM_GROUNDED_ANSWER: "1" };
const SENTENCE = "TEST early waking reduced fatigue scores compared with placebo [1].";
const GROUNDED_BODY = {
  ...RAG_BODY,
  mode: "grounded_answer",
  answer: SENTENCE,
  retrieval_answer: RAG_BODY.answer,
  answer_label: "AyurParam wrote this answer only from the sources listed below; every sentence was checked against its source.",
  grounded_claims: [{ text: SENTENCE, sources: [1] }]
};

function sequence(...steps) {
  const calls = [];
  const fetchImpl = async (url, options = {}) => {
    calls.push({ url, options, body: JSON.parse(options.body) });
    const step = steps[Math.min(calls.length - 1, steps.length - 1)];
    if (step instanceof Error) throw step;
    return new Response(typeof step.body === "string" ? step.body : JSON.stringify(step.body), { status: step.status ?? 200 });
  };
  return { calls, fetchImpl };
}

const ask = (fetchImpl, env = GROUNDED_ENV, question = "Brahma Muhurta") =>
  call(createChatHandler({ fetchImpl, connectGradio: fakeGradio(), env, logger: silentLogger }), { method: "POST", body: { data: [question] } });

describe("grounded answers through the proxy", () => {
  it("is off unless AYURPARAM_GROUNDED_ANSWER is set: the request is exactly what it was", async () => {
    const { calls, fetchImpl } = sequence({ body: RAG_BODY });
    const res = await ask(fetchImpl, RAG_ENV);
    assert.deepEqual(calls[0].body, { question: "Brahma Muhurta" });
    assert.equal(res.payload.mode, "retrieval_only");
    assert.deepEqual(readGroundedConfig(RAG_ENV, { timeoutMs: 20_000 }), { enabled: false, extraMs: 0 });
  });

  it("asks for generation when switched on and shows a grounded answer with its label and sources", async () => {
    const { calls, fetchImpl } = sequence({ body: GROUNDED_BODY });
    const res = await ask(fetchImpl);
    assert.deepEqual(calls[0].body, { question: "Brahma Muhurta", generate: true });
    assert.equal(calls.length, 1);
    assert.equal(res.payload.mode, "grounded_answer");
    assert.equal(res.payload.answer, SENTENCE);
    assert.match(res.payload.answer_label, /^AyurParam wrote this answer only from the sources listed below/);
    assert.deepEqual(res.payload.grounded_claims, [{ text: SENTENCE, sources: [1] }]);
    assert.equal(res.payload.sources.length, 1);
    assert.equal(res.payload.retrieval_answer, undefined);
  });

  it("retrieval_only responses keep today's fields and answer", async () => {
    const { fetchImpl } = sequence({ body: { ...RAG_BODY, mode: "retrieval_only" } });
    const res = await ask(fetchImpl);
    assert.equal(res.payload.mode, "retrieval_only");
    assert.equal(res.payload.answer, RAG_BODY.answer);
    assert.equal(res.payload.answer_label, undefined);
    assert.equal(res.payload.grounded_claims, undefined);
  });

  it("no sources: the answer stays empty and the mode is retrieval_only", async () => {
    const body = { answer: "", sources: [], classical_refs: [], findings: [], gaps: ["No modern study was retrieved for this question."], mode: "retrieval_only" };
    const res = await ask(sequence({ body }).fetchImpl);
    assert.equal(res.payload.mode, "retrieval_only");
    assert.equal(res.payload.answer, "");
  });

  it("falls back to a retrieval-only request when the grounded call fails", async () => {
    for (const first of [
      Object.assign(new Error("slow"), { name: "TimeoutError" }),
      { status: 503, body: "INTERNAL" },
      { body: "not json" },
      { body: { sources: [] } },
      { body: { ...GROUNDED_BODY, grounded_claims: [], retrieval_answer: undefined } }   // says grounded, nothing usable, no retrieval line
    ]) {
      const { calls, fetchImpl } = sequence(first, { body: RAG_BODY });
      const res = await ask(fetchImpl);
      assert.equal(res.statusCode, 200);
      assert.deepEqual(calls.map((c) => c.body), [{ question: "Brahma Muhurta", generate: true }, { question: "Brahma Muhurta" }]);
      assert.equal(res.payload.mode, "retrieval_only");
      assert.equal(res.payload.answer, RAG_BODY.answer);
    }
  });

  it("still fails with the fixed message when the fallback fails too", async () => {
    const res = await ask(sequence({ status: 503, body: "INTERNAL" }).fetchImpl);
    assert.equal(res.statusCode, 502);
    assert.deepEqual(Object.keys(res.payload), ["error"]);
  });

  it("does not retry a rejected question", async () => {
    const { calls, fetchImpl } = sequence({ status: 400, body: { error: "empty" } });
    const res = await ask(fetchImpl);
    assert.equal(res.statusCode, 400);
    assert.equal(calls.length, 1);
  });

  it("never shows a grounded label for text it cannot tie to the displayed sources", () => {
    const base = { ...GROUNDED_BODY };
    const downgraded = [
      { ...base, grounded_claims: [{ text: SENTENCE, sources: [2] }] },                     // cites a source that is not displayed
      { ...base, grounded_claims: [{ text: SENTENCE, sources: [] }] },                      // no citation
      { ...base, grounded_claims: [{ text: SENTENCE, sources: [1] }, { text: "", sources: [1] }] },
      { ...base, answer: `${SENTENCE} Extra unchecked sentence.` },                         // answer is not exactly the checked sentences
      { ...base, answer_label: "" },
      { ...base, grounded_claims: [] },
      { ...base, grounded_claims: "x" }
    ];
    for (const payload of downgraded) {
      const out = sanitizeResearch(payload);
      assert.equal(out.mode, "retrieval_only");
      assert.equal(out.answer, RAG_BODY.answer);
      assert.equal(out.answer_label, undefined);
      assert.equal(out.grounded_claims, undefined);
    }
  });

  it("does not pass unknown fields or internal metadata of a grounded response", () => {
    const out = sanitizeResearch({ ...GROUNDED_BODY, generation: { detail: "secret" }, meta: { ...RAG_BODY.meta, generation: { detail: "secret" } },
      grounded_claims: [{ text: SENTENCE, sources: [1], internal: "secret" }] });
    assert.equal(out.mode, "grounded_answer");
    assert.ok(!JSON.stringify(out).includes("secret"));
  });

  it("an upstream cannot make a retrieval response look grounded", () => {
    assert.equal(sanitizeResearch({ ...RAG_BODY, mode: "something_else" }).mode, "retrieval_only");
    assert.equal(sanitizeResearch({ ...RAG_BODY, answer_label: "AyurParam wrote this", grounded_claims: [{ text: "x [1]", sources: [1] }] }).mode, "retrieval_only");
  });

  it("limits the extra wait and ignores bad values", () => {
    assert.deepEqual(readGroundedConfig(GROUNDED_ENV, { timeoutMs: 20_000 }), { enabled: true, extraMs: 25_000 });
    assert.deepEqual(readGroundedConfig({ ...GROUNDED_ENV, AYURPARAM_GROUNDED_TIMEOUT_MS: "soon" }, { timeoutMs: 20_000 }), { enabled: true, extraMs: 25_000 });
    assert.deepEqual(readGroundedConfig({ ...GROUNDED_ENV, AYURPARAM_GROUNDED_TIMEOUT_MS: "90000" }, { timeoutMs: 20_000 }), { enabled: true, extraMs: 35_000 });
    assert.deepEqual(readGroundedConfig(GROUNDED_ENV, { timeoutMs: 54_500 }), { enabled: false, extraMs: 0 });
    assert.deepEqual(readGroundedConfig(GROUNDED_ENV, null), { enabled: false, extraMs: 0 });
  });

  it("keyboard mash is fixed text with mode retrieval_only and calls nobody; a greeting word is searched", async () => {
    const mash = await ask(async () => { throw new Error("fetch must not be called"); }, GROUNDED_ENV, "fcdfcsd");
    assert.equal(mash.payload.mode, "retrieval_only");
    const searched = [];
    const res = await ask(async (url, options) => { searched.push(JSON.parse(options.body).question); return new Response(JSON.stringify({ answer: "", sources: [], classical_refs: [], findings: [], gaps: [] }), { status: 200 }); }, GROUNDED_ENV, "Namaste!");
    assert.equal(searched[0], "Namaste");
    assert.equal(res.payload.mode, "greeting");   // nothing found: the friendly reply, not "Not found."
    assert.match(res.payload.answer, /^Namaste! I am AyurParam/);
    const found = await ask(async () => new Response(JSON.stringify({ answer: "Retrieved 0 modern studies and 1 classical passage; see the sources below. This is a retrieval result, not a generated summary.", sources: [],
      classical_refs: [{ work: "TESTWORK", reference: "T 1", text: "TEST namaskāra", licence: "CC" }], findings: [], gaps: [] }), { status: 200 }), GROUNDED_ENV, "namaste");
    assert.ok(found.payload.answer.startsWith(GREETING_LINE));
  });
});

describe("chat handler, Brahma Muhurta (topic check on)", () => {
  it("searches again when the first verses only share the word muhūrta, so brāhme muhūrta and wake-time studies are found", async () => {
    const queries = [];
    const fetchImpl = async (url, init) => {
      const q = JSON.parse(init.body).question;
      queries.push(q);
      const body = /brāhme/.test(q)
        ? { answer: "TEST", sources: [], classical_refs: [{ work: "Aṣṭāṅgahṛdayasaṃhitā", reference: "Ah.1.2.001a", text: "brāhme muhūrta uttiṣṭhet svastho rakṣārtham āyuṣaḥ |" }], findings: [] }
        : /chronotype/.test(q)
          ? { answer: "TEST", sources: [{ number: 1, title: "TEST chronotype and early awakening in adults", authors: "TEST A, TEST B" }], classical_refs: [], findings: [] }
          : { answer: "TEST", sources: [{ number: 1, title: "TEST Brahmi and memory" }], classical_refs: [{ work: "Carakasaṃhitā", reference: "T 1.1", text: "muhūrtaṃ ca tataḥ sthitvā" }], findings: [] };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    };
    const env = { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN" };
    const res = await call(createChatHandler({ fetchImpl, connectGradio: fakeGradio(), env, logger: { ...silentLogger, info() {} } }),
      { method: "POST", body: { data: ["What does Brahma Muhurta mean?"] } });
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.payload.classical_refs.map((r) => r.reference), ["Ah.1.2.001a"]);
    assert.deepEqual(res.payload.sources.map((s) => s.title), ["TEST chronotype and early awakening in adults"]);
    assert.equal(res.payload.classical_refs[0].gist, "Mentions rising at Brahma Muhurta (brāhme muhūrta), long life (āyus).");
    assert.equal(res.payload.sources[0].authors, "TEST A, TEST B");
    assert.ok(queries.length >= 3);
  });
});

describe("chat handler, PubMed when the index has no study", () => {
  it("adds PubMed studies with their abstracts when no study on the topic is found", async () => {
    const pubmedUrls = [];
    const fetchImpl = async (url, init) => {
      if (String(url).startsWith("https://eutils.ncbi.nlm.nih.gov/")) {
        pubmedUrls.push(url);
        if (url.includes("esearch")) return { ok: true, json: async () => ({ esearchresult: { idlist: ["111"] } }) };
        if (url.includes("esummary")) return { ok: true, json: async () => ({ result: { 111: { uid: "111", title: "TEST sleep consensus", source: "TEST Sleep", pubdate: "2015",
          authors: [{ name: "TEST A" }], articleids: [{ idtype: "doi", value: "10.1/test" }], pubtype: ["Review"] } } }) };
        return { ok: true, text: async () => '<PubmedArticle><PMID Version="1">111</PMID><AbstractText>TEST adults need 7 hours.</AbstractText></PubmedArticle>' };
      }
      const body = { answer: "TEST", sources: [], findings: [],
        classical_refs: [{ work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61", text: "yebhyo yadā hitā nidrā yebhyaścāpyahitā yadā" }] };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    };
    const env = { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN" };
    const res = await call(createChatHandler({ fetchImpl, connectGradio: fakeGradio(), env, logger: { ...silentLogger, info() {} } }),
      { method: "POST", body: { data: ["What does Ayurveda say about good sleep?"] } });
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.payload.sources.map((s) => [s.number, s.pmid, s.authors, s.doi]), [[1, "111", "TEST A", "10.1/test"]]);
    assert.ok(res.payload.findings.some((f) => f.source === 1 && f.text === "TEST adults need 7 hours."));
    assert.equal(res.payload.classical_refs[0].gist, "Mentions sleep (nidrā).");
    assert.ok(pubmedUrls.every((u) => !/ayurveda/i.test(decodeURIComponent(u))));
  });
});

describe("chat handler, a PubMed study about another topic", () => {
  // PubMed ranks by its own relevance and answered "Agni?" with a trial of breathing exercises in haemodialysis. The
  // index lane went through keepOnTopicStudies; this lane did not, so the page listed that study under the question.
  const pubmedFetch = (title, abstract, indexSources = []) => async (url) => {
    if (String(url).startsWith("https://eutils.ncbi.nlm.nih.gov/")) {
      if (url.includes("esearch")) return { ok: true, json: async () => ({ esearchresult: { idlist: ["222"] } }) };
      if (url.includes("esummary")) return { ok: true, json: async () => ({ result: { 222: { uid: "222", title, source: "TEST Journal", pubdate: "2024",
        authors: [{ name: "TEST A" }], articleids: [{ idtype: "doi", value: "10.1/test" }], pubtype: ["Journal Article"] } } }) };
      return { ok: true, text: async () => `<PubmedArticle><PMID Version="1">222</PMID><AbstractText>${abstract}</AbstractText></PubmedArticle>` };
    }
    const body = { answer: "TEST", sources: indexSources, findings: [], classical_refs: [] };
    return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
  };
  const ask = async (fetchImpl) => call(
    createChatHandler({ fetchImpl, connectGradio: fakeGradio(), env: { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN" }, logger: { ...silentLogger, info() {} } }),
    { method: "POST", body: { data: ["What does Ayurveda say about good sleep?"] } });

  it("is set aside, not listed under the question", async () => {
    const res = await ask(pubmedFetch("TEST breathing exercises in haemodialysis", "TEST unrelated abstract."));
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.payload.sources, [], "a study that names another topic is not shown as modern evidence");
    assert.notEqual(res.payload.modern_from, "pubmed", "and the page is not told the modern lane came from PubMed");
    assert.ok(!(res.payload.findings || []).some((f) => /unrelated/.test(f.text || "")), "its abstract is not quoted either");
  });

  it("a study that does name the topic is still kept", async () => {
    const res = await ask(pubmedFetch("TEST sleep in older adults", "TEST adults need 7 hours."));
    assert.deepEqual(res.payload.sources.map((s) => s.pmid), ["222"]);
    assert.equal(res.payload.modern_from, "pubmed");
  });

  it("does not show a study and deny finding one in the same breath", async () => {
    // The index lane must really write its two lines for this to mean anything, so it is given an off-topic study of
    // its own: keepOnTopicStudies drops it, says "no modern study on this topic" and counts it. PubMed then answers,
    // and both lines are about a search that has been superseded.
    const indexSources = [{ number: 1, title: "TEST turmeric for knee pain", journal: "TEST J", year: 2021 }];
    const bare = await ask(pubmedFetch("TEST sleep in older adults", "TEST adults need 7 hours.", indexSources));
    const gaps = (bare.payload.gaps || []).map(String);
    assert.equal(bare.payload.sources.length, 1, "the PubMed study is shown");
    assert.equal(bare.payload.modern_from, "pubmed");
    assert.ok(!gaps.some((g) => /^No modern study on this topic was found in the index/.test(g)),
      "so no line may claim none was found");
    assert.ok(!gaps.some((g) => /study\(ies\) matched a word of the question/.test(g)),
      "and the index lane's count, about a search this lane replaced, is gone");
  });

  it("adds PubMed to a topic the index knows little about, each paper once and each finding on its own paper", async () => {
    const own = { sources: [{ number: 1, title: "TEST rheumatoid arthritis and Virechana", pmid: "999", year: 2026 }],
      findings: [{ text: "TEST index finding", source: 1 }] };
    const base = pubmedFetch("TEST Ayurveda trial in rheumatoid arthritis", "TEST pubmed abstract.", own.sources);
    const fetchImpl = async (url, options) => {
      if (String(url).startsWith("https://eutils")) return base(url);
      const body = { answer: "TEST", ...own, classical_refs: [] };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    };
    const res = await call(createChatHandler({ fetchImpl, connectGradio: fakeGradio(), env: { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN" }, logger: { ...silentLogger, info() {} } }),
      { method: "POST", body: { data: ["research gap in amavata"] } });
    assert.deepEqual(res.payload.sources.map((s) => [s.number, s.pmid]), [[1, "222"], [2, "999"]]);
    const by = Object.fromEntries(res.payload.findings.map((f) => [f.text, f.source]));
    assert.equal(by["TEST pubmed abstract."], 1);
    assert.equal(by["TEST index finding"], 2);
    assert.ok(res.payload.topic_words.names.includes("amavata"));
  });

  it("still says so when the set-aside leaves nothing to show", async () => {
    const res = await ask(pubmedFetch("TEST breathing exercises in haemodialysis", "TEST unrelated abstract."));
    const gaps = (res.payload.gaps || []).map(String);
    assert.equal(res.payload.sources.length, 0);
    assert.ok(gaps.some((g) => /study\(ies\) matched a word of the question/.test(g)),
      "the reader is told studies were found and set aside");
  });
});

// Reads back what the handler wrote as server-sent events.
const streamEvents = (body) => String(body).split("\n\n").filter(Boolean).map((frame) => ({
  name: (frame.match(/^event: (.*)$/m) || [])[1],
  data: JSON.parse((frame.match(/^data: (.*)$/m) || [])[1] || "null")
}));

describe("the answer can be read as it is written", () => {
  const RESEARCH = { sources: [], findings: [], classical_refs: [{ work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61", text: "yebhyo yadā hitā nidrā" }] };
  const SUMMARY_ENV = { ...RAG_ENV, AYURPARAM_MODEL_WRITES_ANSWER: "1" };

  // A Gradio function that yields sends its partial text as it goes. One that returns sends only the finished text.
  const yielding = (parts) => async (origin) => ({
    submit: (endpoint, payload) => (async function* () {
      for (const text of parts) yield { type: "data", data: [text], endpoint, payload, origin };
    })(),
    // The same app asked without a stream answers in one piece, as every app does today.
    predict: async () => ({ data: [parts[parts.length - 1]] })
  });

  const askSummary = async ({ gradio, body = {}, verified = true }) => {
    const fetchImpl = async (url) => {
      if (String(url).endsWith("/verify")) {
        return { ok: true, status: 200, json: async () => (verified
          ? { claims: [{ text: "Sleep is praised in the classical texts [1].", sources: [1] }], answer_label: "Checked against the retrieved passages" }
          : { claims: [] }) };
      }
      throw new Error(`unexpected fetch: ${url}`);
    };
    return call(createSummaryHandler({ fetchImpl, connectGradio: gradio, env: SUMMARY_ENV, logger: silentLogger }),
      { method: "POST", body: { question: "What does Ayurveda say about good sleep?", research: RESEARCH, ...body } });
  };

  it("sends the text as it grows, then says it is checking, then the checked answer", async () => {
    const res = await askSummary({ gradio: yielding(["Sleep", "Sleep is praised", "Sleep is praised in the classical texts [1]."]), body: { stream: true } });
    const events = streamEvents(res.body);
    assert.deepEqual(events.map((e) => e.name), ["writing", "writing", "writing", "checking", "done"]);
    assert.deepEqual(events.slice(0, 3).map((e) => e.data.text), ["Sleep", "Sleep is praised", "Sleep is praised in the classical texts [1]."]);
    assert.equal(res.ended, true, "the stream is closed");
  });

  it("says of every streamed piece that it is not checked", async () => {
    const res = await askSummary({ gradio: yielding(["Sleep", "Sleep is praised"]), body: { stream: true } });
    for (const event of streamEvents(res.body).filter((e) => e.name === "writing")) {
      assert.equal(event.data.unchecked, true, "nothing streamed may be taken for a checked answer");
    }
  });

  it("the done event carries the answer the page keeps", async () => {
    const res = await askSummary({ gradio: yielding(["Sleep is praised in the classical texts [1]."]), body: { stream: true } });
    const done = streamEvents(res.body).find((e) => e.name === "done");
    assert.ok(done, "a done event is always sent");
    assert.equal(done.data.model_status, "working");
    assert.match(done.data.answer, /Sleep is praised/);
  });

  it("the check can still drop what was streamed, and the done event says so", async () => {
    const res = await askSummary({ gradio: yielding(["Sleep cures every disease."]), body: { stream: true }, verified: false });
    const events = streamEvents(res.body);
    assert.ok(events.some((e) => e.name === "writing"), "it was streamed");
    const done = events.find((e) => e.name === "done");
    assert.equal(done.data.model_status, "unchecked", "and then not kept");
  });

  it("is sent as one JSON reply when the stream was not asked for", async () => {
    const res = await askSummary({ gradio: yielding(["Sleep is praised in the classical texts [1]."]) });
    assert.equal(res.body, "", "nothing is streamed");
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.model_status, "working");
  });

  it("works with a model that cannot stream, by sending the finished text once", async () => {
    // A Gradio app that returns instead of yielding has no submit for us to iterate; predict still answers.
    const res = await askSummary({ gradio: fakeGradio({ answer: "Sleep is praised in the classical texts [1]." }), body: { stream: true } });
    const events = streamEvents(res.body);
    assert.deepEqual(events.map((e) => e.name), ["done"], "no partial text to show, so none is claimed");
    assert.equal(events[0].data.model_status, "working");
  });

  it("still ends the stream when the model fails", async () => {
    const res = await askSummary({ gradio: async () => { throw new Error("the Space is down"); }, body: { stream: true } });
    const done = streamEvents(res.body).find((e) => e.name === "done");
    assert.ok(done, "a done event is sent even on failure");
    assert.equal(res.ended, true);
  });

  it("asks a proxy not to hold the events back", async () => {
    const res = await askSummary({ gradio: yielding(["Sleep"]), body: { stream: true } });
    assert.match(res.headers["content-type"], /text\/event-stream/);
    assert.equal(res.headers["x-accel-buffering"], "no");
  });
});

describe("a verse's English rendering reaches the sentence check", () => {
  // The check decides by word overlap against the cited text. If only the IAST travels, an English answer overlaps it
  // at about zero and no classical claim can ever pass.
  const VERSE = "yebhyo yadā hitā nidrā yebhyaścāpyahitā yadā";
  const ENGLISH = "When sleep is good for some and when it is harmful for others.";

  const KEY = "carakasamhita|casu2161";
  const ask = async (store) => {
    const ref = { work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61", text: VERSE };
    const posted = [];
    const fetchImpl = async (url, init) => {
      posted.push({ url: String(url), body: init?.body ? JSON.parse(init.body) : null });
      if (String(url).endsWith("/verify")) return { ok: true, status: 200, json: async () => ({ claims: [], answer: "" }) };
      const body = { answer: "TEST", sources: [], findings: [], classical_refs: [ref] };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    };
    const res = await call(createChatHandler({
      fetchImpl, connectGradio: fakeGradio({ answer: "TEST sleep is praised [1]." }),
      env: { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "T", AYURPARAM_MODEL_WRITES_ANSWER: "1" },
      logger: silentLogger, renderings: store
    }), { method: "POST", body: { data: ["What does Ayurveda say about good sleep?"] } });
    return { res, verify: posted.find((p) => p.url.endsWith("/verify")) };
  };

  it("travels with the verse, so the check has English to match", async () => {
    const { verify } = await ask({ [KEY]: { english: ENGLISH, model: "TEST-MODEL", made: "2026-12-26" } });
    assert.ok(verify, "the check was asked");
    const cited = JSON.stringify(verify.body.sources);
    assert.ok(cited.includes(VERSE), "the verse is cited");
    assert.ok(cited.includes(ENGLISH), "and so is its rendering");
  });

  it("is labelled even in the text only the model and the check read", async () => {
    const { verify } = await ask({ [KEY]: { english: ENGLISH } });
    assert.match(JSON.stringify(verify.body.sources), /not a scholar's translation/i);
  });

  it("does not change the verse the page is given", async () => {
    const { res } = await ask({ [KEY]: { english: ENGLISH, model: "TEST-MODEL", made: "2026-12-26" } });
    assert.equal(res.payload.classical_refs[0].text, VERSE, "the page still gets the verse on its own");
    assert.equal(res.payload.classical_refs[0].rendering, ENGLISH, "with the rendering beside it");
  });

  it("sends the verse alone when no rendering has been made", async () => {
    const { verify } = await ask({});
    assert.ok(JSON.stringify(verify.body.sources).includes(VERSE));
    assert.ok(!JSON.stringify(verify.body.sources).includes("rendering"));
  });
});

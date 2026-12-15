import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  DEFAULT_CHAT_API_URL,
  MAX_BODY_BYTES,
  PDF_CONTEXT_CLOSE,
  PDF_CONTEXT_OPEN,
  PDF_QUESTION_MARKER,
  buildPdfAnswerPrompt,
  buildPdfRetrievalQuery,
  createChatHandler,
  extractChatInput,
  extractQuestion,
  NO_RAG_FALLBACK_PREFIX,
  parseGradioEvents,
  readChatConfig,
  readGroundedConfig,
  readRagConfig,
  sanitizeResearch
} from "../../api/chat.mjs";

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
    }
  };
  return res;
}

const silentLogger = { error() {}, warn() {}, info() {} };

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

const RAG_ENV = { AYURPARAM_RAG_API_URL: "https://example-rag.hf.space", AYURPARAM_RAG_TOKEN: "TEST-RAG-TOKEN" };
const RAG_BODY = {
  answer: "Retrieved 1 modern study and 1 classical passage; see the sources below.",
  sources: [{ number: 1, title: "TEST trial", journal: "TEST J", year: 2024, study_type: "rct", url: "https://europepmc.org/article/MED/1",
              pmid: "1", doi: null, abstract_only: false, flags: ["internal"] }],
  classical_refs: [{ work: "TESTWORK", reference: "T 1.1", text: "TEST verse", licence: "CC-BY-SA-3.0", attribution: "TEST" }],
  findings: [{ text: "TEST finding.", source: 1, kind: "verbatim_from_source" }],
  gaps: ["TEST gap"],
  gap_candidates: [{ category: "methodological", rule_id: "MET-1", statement: "TEST statement", evidence_ids: ["S1"], status: "verified", coverage: { x: 1 } }],
  concept_bridges: [{ classical_term: "TESTnidra", modern_term: "TEST sleep", label: "partial", reviewer: "internal" }],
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

  it("extracts a bounded PDF context separately from the user's question", () => {
    const body = `${PDF_CONTEXT_OPEN}\nवात दोषः\n${PDF_CONTEXT_CLOSE}\n${PDF_QUESTION_MARKER}\nExplain this simply`;
    assert.deepEqual(extractChatInput({ data: [body], pdf_search_terms: ["vāta", "sūtrasthāna", "वात", "term123"] }), {
      question: "Explain this simply", pdfContext: "वात दोषः", pdfSearchTerms: ["vāta", "sūtrasthāna"]
    });
    assert.throws(() => extractChatInput({ data: [`${PDF_CONTEXT_OPEN}\nmissing markers`] }), { statusCode: 400 });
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
    assert.equal(res.payload.mode, "model");
    assert.equal(calls.length, 0);
  });

  it("does not treat a real Hindi question that starts with a greeting as a greeting", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: noFetch, connectGradio: fakeGradio({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["hi, वात दोष क्या है?"] } });
    assert.equal(res.statusCode, 200);
    assert.equal(calls.filter((c) => c.kind === "predict").length, 1);
    assert.equal(calls.find((c) => c.kind === "predict").payload.message, "hi, वात दोष क्या है?");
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
    assert.deepEqual(calls[1], { kind: "predict", endpoint: "/chat", payload: { message: "Dinacharya?" } });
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
    assert.deepEqual(Object.keys(res.payload), ["mode", "answer", "sources", "classical_refs", "findings", "gaps", "gap_candidates", "concept_bridges", "withheld_records", "search_log", "emergency"]);
    assert.equal(res.payload.mode, "retrieval_only");
    assert.equal(res.payload.emergency, null);
    assert.equal(res.payload.gap_candidates[0].status, "candidate");          // "verified" from upstream is not trusted
    assert.equal(res.payload.gap_candidates[0].coverage, undefined);
    assert.deepEqual(res.payload.concept_bridges, [{ classical_term: "TESTnidra", modern_term: "TEST sleep", label: "partial" }]);
    assert.deepEqual(res.payload.search_log.counts, { screened: 6, included: 2, excluded: 4 });
    assert.equal(res.payload.search_log.screening, undefined);
    assert.equal(res.payload.sources[0].study_type, "rct");
    assert.equal(res.payload.sources[0].flags, undefined);
    assert.deepEqual(res.payload.findings, [{ text: "TEST finding.", source: 1 }]);
    assert.equal(res.payload.classical_refs[0].reference, "T 1.1");
    assert.ok(!JSON.stringify(res.payload).includes("TEST-RAG-TOKEN") && !JSON.stringify(res.payload).includes("secret-internal"));
  });

  it("retrieves evidence for a PDF question and asks AyurParam to explain it simply", async () => {
    const fetchCalls = [];
    const modelCalls = [];
    const context = "वातः शरीरस्य गतिं नियच्छति। This scanned verse describes vata.";
    const body = `${PDF_CONTEXT_OPEN}\n${context}\n${PDF_CONTEXT_CLOSE}\n${PDF_QUESTION_MARKER}\nExplain the verse simply`;
    const handler = createChatHandler({
      fetchImpl: ragFetch({ calls: fetchCalls }),
      connectGradio: fakeGradio({ calls: modelCalls, answer: "A simple explanation [C1]." }),
      env: RAG_ENV,
      logger: silentLogger
    });
    const res = await call(handler, { method: "POST", body: { data: [body], pdf_search_terms: ["vāta", "sūtra", "Caraka"] } });

    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.mode, "pdf_rag_model");
    assert.equal(res.payload.answer, "A simple explanation [C1].");
    const ragQuestion = JSON.parse(fetchCalls[0].options.body).question;
    assert.equal(ragQuestion, "verse simply vāta sūtra Caraka");
    assert.ok(!ragQuestion.includes("वातः"));
    assert.ok(!ragQuestion.includes("This scanned verse describes vata"));
    assert.equal(res.payload.search_log, null);
    const prompt = modelCalls.find((entry) => entry.kind === "predict").payload.message;
    assert.match(prompt, /OCR text/);
    assert.match(prompt, /TEST finding/);
    assert.match(prompt, /TEST verse/);
    assert.match(prompt, /Explain the verse simply/);
    assert.match(prompt, /Do not diagnose/);
  });

  it("does not answer PDF questions from the model when RAG is not configured", async () => {
    const modelCalls = [];
    const body = `${PDF_CONTEXT_OPEN}\nवातः\n${PDF_CONTEXT_CLOSE}\n${PDF_QUESTION_MARKER}\nExplain this`;
    const res = await call(createChatHandler({
      fetchImpl: noFetch,
      connectGradio: fakeGradio({ calls: modelCalls }),
      env: {},
      logger: silentLogger
    }), { method: "POST", body: { data: [body] } });
    assert.equal(res.statusCode, 503);
    assert.match(res.payload.error, /require the research database/);
    assert.equal(modelCalls.length, 0);
  });

  it("retries with the first three IAST terms, then discloses an AyurParam-only fallback", async () => {
    const fetchCalls = [];
    const modelCalls = [];
    const logs = [];
    const emptyBody = { answer: "", sources: [], classical_refs: [], findings: [], gaps: ["No relevant source was retrieved."] };
    const responses = [emptyBody, emptyBody];
    const context = "Visible PDF text: dīrghañjīvitīya.";
    const body = `${PDF_CONTEXT_OPEN}\n${context}\n${PDF_CONTEXT_CLOSE}\n${PDF_QUESTION_MARKER}\nSummarise this PDF and explain the Ayurvedic terms in it.`;
    const res = await call(createChatHandler({
      fetchImpl: async (url, options) => {
        fetchCalls.push({ url, options });
        return new Response(JSON.stringify(responses.shift()));
      },
      connectGradio: fakeGradio({ calls: modelCalls, answer: "A simplified account of the visible text." }),
      env: RAG_ENV,
      logger: { ...silentLogger, info: (message) => logs.push(message) }
    }), {
      method: "POST",
      body: { data: [body], pdf_search_terms: ["dīrghañjīvitīya", "Caraka", "sūtrasthāna", "Bharadvāja", "Indra", "āyus"] }
    });
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.mode, "pdf_model_no_sources");
    assert.ok(res.payload.answer.startsWith(NO_RAG_FALLBACK_PREFIX));
    assert.match(res.payload.answer, /A simplified account/);
    assert.equal(res.payload.search_log, null);
    assert.equal(fetchCalls.length, 2);
    assert.equal(JSON.parse(fetchCalls[0].options.body).question, "dīrghañjīvitīya Caraka sūtrasthāna Bharadvāja Indra āyus");
    assert.equal(JSON.parse(fetchCalls[1].options.body).question, "dīrghañjīvitīya Caraka sūtrasthāna");
    assert.equal(logs.length, 1);
    assert.equal(logs[0], "Final PDF RAG query: dīrghañjīvitīya Caraka sūtrasthāna");
    const prompt = modelCalls.find((entry) => entry.kind === "predict").payload.message;
    assert.match(prompt, /Visible PDF text/);
    assert.doesNotMatch(prompt, /retrieved database evidence|TEST finding/);
  });

  it("retries with three IAST terms and uses AyurParam with evidence when the retry succeeds", async () => {
    const fetchCalls = [];
    const emptyBody = { answer: "", sources: [], classical_refs: [], findings: [], gaps: [] };
    const responses = [emptyBody, RAG_BODY];
    const modelCalls = [];
    const body = `${PDF_CONTEXT_OPEN}\nPDF text\n${PDF_CONTEXT_CLOSE}\n${PDF_QUESTION_MARKER}\nExplain this`;
    const res = await call(createChatHandler({
      fetchImpl: async (url, options) => {
        fetchCalls.push({ url, options });
        return new Response(JSON.stringify(responses.shift()));
      },
      connectGradio: fakeGradio({ calls: modelCalls, answer: "Grounded [C1]." }),
      env: RAG_ENV,
      logger: silentLogger
    }), { method: "POST", body: { data: [body], pdf_search_terms: ["Caraka", "sūtrasthāna", "Bharadvāja", "Indra"] } });
    assert.equal(res.statusCode, 200);
    assert.equal(fetchCalls.length, 2);
    assert.equal(JSON.parse(fetchCalls[1].options.body).question, "Caraka sūtrasthāna Bharadvāja");
    assert.equal(res.payload.mode, "pdf_rag_model");
    assert.equal(res.payload.answer, "Grounded [C1].");
    assert.equal(modelCalls.filter((entry) => entry.kind === "predict").length, 1);
  });

  it("builds a bounded RAG query from question words and separate IAST terms only", () => {
    const query = buildPdfRetrievalQuery("Explain this verse", ["vāta", "sūtrasthāna", "Caraka"]);
    assert.equal(query, "verse vāta sūtrasthāna Caraka");
    assert.ok(query.length <= 300);
    assert.ok(query.split(/\s+/).length <= 40);
    assert.equal(
      buildPdfRetrievalQuery("Summarise this PDF and explain the Ayurvedic terms in it.", ["dīrghañjīvitīya", "Caraka"]),
      "dīrghañjīvitīya Caraka"
    );
    assert.throws(() => buildPdfRetrievalQuery("x".repeat(301), []), { statusCode: 400 });
  });

  it("builds a grounded prompt from retrieved findings and classical passages", () => {
    const prompt = buildPdfAnswerPrompt("Explain this verse", "रामः", {
      sources: [{ number: 1, title: "Test paper" }],
      findings: [{ source: 1, text: "A retrieved finding." }],
      classical_refs: [{ work: "Test text", reference: "1.1", text: "A classical passage." }],
      gaps: []
    });
    assert.match(prompt, /\[M1\].*A retrieved finding/);
    assert.match(prompt, /\[C1\].*A classical passage/);
    assert.match(prompt, /OCR text \(reference only/);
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
    assert.deepEqual(res.payload, { ...body, gap_candidates: [], concept_bridges: [], withheld_records: null, search_log: null, mode: "retrieval_only", emergency: null });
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

  it("greetings and keyboard mash are fixed text with mode retrieval_only, and call nobody", async () => {
    const res = await ask(async () => { throw new Error("fetch must not be called"); }, GROUNDED_ENV, "hello");
    assert.equal(res.payload.mode, "retrieval_only");
  });
});

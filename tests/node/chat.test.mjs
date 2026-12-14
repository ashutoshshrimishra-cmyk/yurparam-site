import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  DEFAULT_CHAT_API_URL,
  MAX_BODY_BYTES,
  createChatHandler,
  extractQuestion,
  parseGradioEvents,
  readChatConfig,
  readRagConfig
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
    assert.deepEqual(Object.keys(res.payload), ["answer", "sources", "classical_refs", "findings", "gaps", "gap_candidates", "concept_bridges", "withheld_records", "search_log", "mode", "emergency"]);
    assert.equal(res.payload.mode, "research");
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
    assert.deepEqual(res.payload, { ...body, gap_candidates: [], concept_bridges: [], withheld_records: null, search_log: null, mode: "research", emergency: null });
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
    const res = await call(createChatHandler({ fetchImpl: hanging, connectGradio: fakeGradio(), logger: silentLogger,
      env: { ...RAG_ENV, AYURPARAM_RAG_TIMEOUT_MS: "30" } }), { method: "POST", body: { data: ["Brahma Muhurta"] } });
    assert.equal(res.statusCode, 504);
  });
});

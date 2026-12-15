import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  MAX_LITERATURE_RECORDS,
  createLiteratureHandler,
  readLiteratureConfig,
  sanitizeLiterature
} from "../../api/literature.mjs";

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
const ENV = { AYURPARAM_RAG_API_URL: "https://example.hf.space", AYURPARAM_RAG_TOKEN: "TEST-TOKEN-NOT-REAL" };

// TEST DATA only: a payload in the shape of rag/literature_search.public_payload plus fields that must never pass.
function payload(overrides = {}) {
  return {
    schema: "anvesha-literature/1.0",
    question: "Nasya in migraine",
    pending: false,
    plan: { kind: "concept", vocabulary: "starter", context_terms: ["migraine"], concepts: [], terms: [{ text: "Nasya", role: "ayurvedic_name", status: "proposed", source: "starter" }], spelling_variant_count: 2 },
    databases: [{ source: "pubmed", name: "PubMed", queries: 4, pages_read: 4, records_returned: 100, hits_reported: 120, exhausted: false, status: "ok", error: null }],
    queries: [],
    counts: { retrieved: 10, unique: 8, relevant: 5, not_relevant: 3, core: 4, in_title: 3, displayed: 1, year_min: 2001, year_max: 2025, by_category: { direct: 4, formulation: 1, related_contemporary: 0 } },
    categories: [{ id: "direct", label: "Direct Ayurvedic research", count: 4, note: null }],
    records: [{
      id: "L0123456789", title: "A study", year: 2020, journal: "J", authors: "A B", doi: "10.1/x", pmid: "1", url: "https://doi.org/10.1/x",
      sources: ["PubMed"], category: "direct", study_type: "rct", study_type_basis: "title", population: "human", matched_terms: ["Nasya"],
      relevance: 0.8, context_match: true, match_in: "title", abstract_available: true,
      abstract: "SECRET ABSTRACT TEXT", mesh: ["Humans"], publication_types: ["Journal Article"]
    }],
    coverage: { status: "adequate", label: "Adequate for gap analysis", gap_analysis_enabled: true, calibrated: false, semantic_ranking: false, criteria: [], reasons: [], disclaimer: "d", gap_withheld_note: null },
    semantic: { used: false, name: null },
    generated_by: "rules and database metadata; no language model",
    initial_per_category: 10,
    gap_analysis: { schema: "anvesha-gap-analysis/1.0", enabled: true, withheld_note: null, topic: "Nasya", calibrated: false, workflow: [], opportunity_cards: [], injected: "x" },
    unexpected_field: "must not pass",
    ...overrides
  };
}

function fetchReturning(status, body, calls = []) {
  return async (url, options) => {
    calls.push({ url, options });
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  };
}

async function call(handler, req) {
  const res = fakeResponse();
  await handler(req, res);
  return res;
}

describe("sanitizeLiterature", () => {
  it("keeps whitelisted fields and drops abstracts, MeSH, publication types and unknown keys", () => {
    const out = sanitizeLiterature(payload());
    assert.equal(out.records.length, 1);
    assert.equal(out.records[0].title, "A study");
    assert.equal("abstract" in out.records[0], false);
    assert.equal("mesh" in out.records[0], false);
    assert.equal("publication_types" in out.records[0], false);
    assert.equal("unexpected_field" in out, false);
    assert.equal("injected" in out.gap_analysis, false);
    assert.ok(!JSON.stringify(out).includes("SECRET ABSTRACT TEXT"));
  });

  it("accepts only https links", () => {
    const bad = payload();
    bad.records[0].url = "javascript:alert(1)";
    assert.equal(sanitizeLiterature(bad).records[0].url, null);
    bad.records[0].url = "http://example.org/x";
    assert.equal(sanitizeLiterature(bad).records[0].url, null);
  });

  it("caps the number of records and checks enum values", () => {
    const many = payload();
    many.records = Array.from({ length: MAX_LITERATURE_RECORDS + 50 }, (_, i) => ({ ...many.records[0], id: `L${i}` }));
    many.records[0].category = "something_else";
    const out = sanitizeLiterature(many);
    assert.equal(out.records.length, MAX_LITERATURE_RECORDS);
    assert.equal(out.records[0].category, null);
  });

  it("rejects an unknown schema and passes the emergency skip through", () => {
    assert.throws(() => sanitizeLiterature({ schema: "other/9" }), /unknown schema/);
    assert.throws(() => sanitizeLiterature(null), /no object/);
    assert.deepEqual(sanitizeLiterature({ skipped: "emergency_route" }), { skipped: "emergency_route" });
  });
});

describe("readLiteratureConfig", () => {
  it("is off without a research API URL and derives the literature URL from it", () => {
    assert.equal(readLiteratureConfig({}), null);
    const config = readLiteratureConfig(ENV);
    assert.equal(config.url, "https://example.hf.space/literature");
    assert.equal(config.waitMs, 8000);
    assert.equal(config.token, "TEST-TOKEN-NOT-REAL");
  });

  it("rejects a wait that is not an integer in range and an http URL that is not local", () => {
    assert.throws(() => readLiteratureConfig({ ...ENV, AYURPARAM_LITERATURE_WAIT_MS: "99999" }), /WAIT_MS/);
    assert.throws(() => readLiteratureConfig({ ...ENV, AYURPARAM_LITERATURE_WAIT_MS: "abc" }), /WAIT_MS/);
    assert.throws(() => readLiteratureConfig({ AYURPARAM_RAG_API_URL: "http://example.com" }), /https/);
  });
});

describe("literature handler", () => {
  it("answers 405 to GET", async () => {
    const res = await call(createLiteratureHandler({ env: ENV, logger: silentLogger }), { method: "GET" });
    assert.equal(res.statusCode, 405);
    assert.equal(res.headers.allow, "POST");
  });

  it("answers 400 to a missing or oversized question without calling the API", async () => {
    const calls = [];
    const handler = createLiteratureHandler({ env: ENV, logger: silentLogger, fetchImpl: fetchReturning(200, payload(), calls) });
    assert.equal((await call(handler, { method: "POST", body: { data: [""] } })).statusCode, 400);
    assert.equal((await call(handler, { method: "POST", body: { data: ["x".repeat(601)] } })).statusCode, 400);
    assert.equal(calls.length, 0);
  });

  it("answers 503 when no research API is configured", async () => {
    const res = await call(createLiteratureHandler({ env: {}, logger: silentLogger }), { method: "POST", body: { data: ["Nasya"] } });
    assert.equal(res.statusCode, 503);
  });

  it("forwards the question with a short wait and a token for hf.space, and returns the sanitized payload", async () => {
    const calls = [];
    const handler = createLiteratureHandler({ env: ENV, logger: silentLogger, fetchImpl: fetchReturning(200, payload(), calls) });
    const res = await call(handler, { method: "POST", body: { data: ["Nasya in migraine"] } });
    assert.equal(res.statusCode, 200);
    assert.equal(calls[0].url, "https://example.hf.space/literature");
    assert.deepEqual(JSON.parse(calls[0].options.body), { question: "Nasya in migraine", wait_s: 8 });
    assert.equal(calls[0].options.headers.Authorization, "Bearer TEST-TOKEN-NOT-REAL");
    assert.ok(!JSON.stringify(res.payload).includes("SECRET ABSTRACT TEXT"));
  });

  it("maps upstream 400, 429, 500, invalid schema and timeouts to fixed messages", async () => {
    const run = (fetchImpl) => call(createLiteratureHandler({ env: ENV, logger: silentLogger, fetchImpl }), { method: "POST", body: { data: ["Nasya"] } });
    assert.equal((await run(fetchReturning(400, {}))).statusCode, 400);
    const busy = await run(fetchReturning(429, {}));
    assert.equal(busy.statusCode, 429);
    assert.equal(busy.headers["retry-after"], "30");
    const failed = await run(fetchReturning(500, {}));
    assert.equal(failed.statusCode, 502);
    assert.ok(!JSON.stringify(failed.payload).includes("HTTP 500"));
    assert.equal((await run(fetchReturning(200, { schema: "wrong" }))).statusCode, 502);
    // AbortSignal.timeout() does not keep the event loop alive by itself, so the stand-in holds a timer until it aborts.
    const hanging = (_url, { signal }) =>
      new Promise((_resolve, reject) => {
        const keepAlive = setTimeout(() => {}, 5000);
        signal.addEventListener("abort", () => {
          clearTimeout(keepAlive);
          reject(signal.reason);
        });
      });
    const timed = await call(createLiteratureHandler({ env: { ...ENV, AYURPARAM_LITERATURE_WAIT_MS: "0", AYURPARAM_LITERATURE_TIMEOUT_MS: "30" }, logger: silentLogger, fetchImpl: hanging }), { method: "POST", body: { data: ["Nasya"] } });
    assert.equal(timed.statusCode, 504);
  });

  it("passes the emergency skip through", async () => {
    const handler = createLiteratureHandler({ env: ENV, logger: silentLogger, fetchImpl: fetchReturning(200, { skipped: "emergency_route" }) });
    const res = await call(handler, { method: "POST", body: { data: ["chest pain"] } });
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.payload, { skipped: "emergency_route" });
  });
});

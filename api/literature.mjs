// Proxy for the literature search (POST /literature on the research API).
// Shared by the Vercel function (default export) and the local server (server.js).
//
// The research API keeps searching in the background, so one call waits only a few seconds and returns
// `pending: true` while databases are still running; the page repeats the call to refresh.
// Only whitelisted fields with checked types are passed on. No abstract text is ever forwarded.

import { ChatRequestError, extractQuestion, readRagConfig } from "./chat.mjs";

export const DEFAULT_LITERATURE_WAIT_MS = 8_000;
export const MAX_LITERATURE_WAIT_MS = 25_000;
export const MAX_LITERATURE_RECORDS = 400;

class UpstreamError extends Error {
  constructor(message) {
    super(message);
    this.name = "UpstreamError";
  }
}

// ---- tiny typed-whitelist toolkit -------------------------------------------------------------------------
const S = (max = 300) => (v) => (typeof v === "string" ? v.slice(0, max) : null);
const N = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const B = (v) => v === true;
const U = (v) => {
  if (typeof v !== "string") return null;
  try {
    const url = new URL(v);
    return url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
};
const E = (...allowed) => (v) => (allowed.includes(v) ? v : null);
const A = (item, max) => (v) => (Array.isArray(v) ? v.slice(0, max).map(item).filter((x) => x !== null) : []);
const O = (shape) => (v) =>
  v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(shape).map(([key, fn]) => [key, fn(v[key])])) : null;
// Object with free keys (for example counts per database): keys are cut, values are checked.
const M = (valueFn, maxKeys = 20) => (v) =>
  v && typeof v === "object" && !Array.isArray(v)
    ? Object.fromEntries(Object.entries(v).slice(0, maxKeys).map(([key, value]) => [key.slice(0, 60), valueFn(value)]))
    : {};

const STATUS = E("ok", "partial", "error");
const CATEGORY = E("direct", "formulation", "related_contemporary");
const GAP_STATUS = E("candidate", "checked_none", "not_assessable", "withheld");
const CONFIDENCE = O({
  level: E("well_supported", "limited", "preliminary", "insufficient"),
  label: S(60), reason: S(400), records: N, trials: N, syntheses: N, human_records: N, calibrated: B
});
const BRIEF = O({ id: S(20), title: S(500), year: N, journal: S(200), doi: S(200), pmid: S(20), url: U, sources: A(S(40), 6), note: S(80) });
const DIRECTION = O({ question: S(600), design: S(600), population: S(400), outcomes: S(400), label: S(300) });
const CARD = O({
  id: S(40), category: S(40), category_label: S(60), title: S(200), statement: S(500), label: S(300), rationale: S(500), limits: S(300),
  evidence: O({
    matching: N, assessed: N, threshold: N, basis: S(600), detail: S(600), support_kind: E("exhibiting", "assessed"), supporting_count: N,
    supporting: A(BRIEF, 10), support_note: S(300)
  }),
  direction: DIRECTION
});

const PLAN = O({
  kind: E("concept", "free_text"), vocabulary: S(80), context_terms: A(S(80), 10),
  concepts: A(O({ key: S(80), source: S(80), status: S(40), label: S(20), label_note: S(400) }), 6),
  terms: A(O({ text: S(120), role: S(40), status: S(40), source: S(120) }), 80), spelling_variant_count: N
});

const RECORD = O({
  id: S(20), title: S(500), year: N, journal: S(200), authors: S(300), doi: S(200), pmid: S(20), url: U, sources: A(S(40), 6),
  category: CATEGORY, study_type: S(40), study_type_basis: S(40), population: S(40), matched_terms: A(S(80), 8), relevance: N,
  context_match: B, match_in: E("title", "abstract"), abstract_available: B
});

const GAP_ANALYSIS = O({
  schema: S(40), enabled: B, withheld_note: S(800), topic: S(200), calibrated: B,
  workflow: A(O({ id: S(20), label: S(60), state: E("done", "current", "pending", "blocked"), detail: S(200) }), 10),
  evidence_landscape: O({
    records_relevant: N, records_core: N, by_category: M(N), by_database: M(N), match_in: M(N),
    designs: A(O({ id: S(40), label: S(120), count: N, share: N }), 16),
    populations: A(O({ id: S(40), label: S(120), count: N, share: N }), 6),
    years: O({ first: N, latest: N, histogram: A(O({ year: N, count: N }), 80), last_n_years: N, last_n_count: N }),
    themes: A(O({ label: S(120), count: N, source: S(40) }), 24),
    outcomes: A(O({ id: S(20), label: S(120), count: N, assessed: N, share: N }), 8),
    note: S(300)
  }),
  reporting_notes: A(O({ id: S(40), label: S(120), count: N, of: N, text: S(400) }), 12),
  categories: A(O({
    id: S(40), label: S(60), status: GAP_STATUS, status_text: S(120), gap_ids: A(S(40), 12),
    checks: A(O({ rule: S(40), status: GAP_STATUS, reason: S(300), assessed: N, matching: N }), 8)
  }), 8),
  gaps: A(CARD, 12),
  future_directions: A(O({ gap_id: S(40), title: S(200), question: S(600), design: S(600), population: S(400), outcomes: S(400), label: S(300) }), 12),
  opportunity_cards: A(CARD, 12),
  evidence_confidence: O({ overall: CONFIDENCE, by_category: M(CONFIDENCE, 4), calibrated: B, note: S(400) }),
  labels: O({ candidate: S(300), potential: S(300), reporting: S(200), absence: S(300) })
});

const PAYLOAD = O({
  schema: S(40), question: S(600), pending: B, plan: PLAN,
  databases: A(O({
    source: S(30), name: S(60), queries: N, pages_read: N, records_returned: N, hits_reported: N, exhausted: B, status: STATUS, error: S(200)
  }), 6),
  queries: A(O({
    database: S(60), query_id: S(30), label: S(80), text: S(900), status: STATUS, hits_reported: N, records_returned: N, pages_read: N,
    exhausted: B, error: S(200)
  }), 60),
  counts: O({
    retrieved: N, unique: N, relevant: N, not_relevant: N, core: N, in_title: N, displayed: N, year_min: N, year_max: N,
    by_category: M(N, 4)
  }),
  categories: A(O({ id: CATEGORY, label: S(100), count: N, note: S(300) }), 4),
  records: A(RECORD, MAX_LITERATURE_RECORDS),
  coverage: O({
    status: E("adequate", "limited", "insufficient"), label: S(80), gap_analysis_enabled: B, calibrated: B, semantic_ranking: B,
    criteria: A(O({ id: S(20), met: B, text: S(300), detail: S(200) }), 6), reasons: A(S(300), 8), disclaimer: S(400), gap_withheld_note: S(600)
  }),
  semantic: O({ used: B, name: S(80) }),
  generated_by: S(120), initial_per_category: N,
  gap_analysis: GAP_ANALYSIS
});

export function sanitizeLiterature(payload) {
  if (!payload || typeof payload !== "object") throw new UpstreamError("Literature API returned no object");
  if (payload.skipped === "emergency_route") return { skipped: "emergency_route" };
  if (payload.schema !== "anvesha-literature/1.0") throw new UpstreamError("Literature API returned an unknown schema");
  return PAYLOAD(payload);
}

export function readLiteratureConfig(env = process.env) {
  const rag = readRagConfig(env);
  if (!rag) return null;
  const rawWait = (env.AYURPARAM_LITERATURE_WAIT_MS || "").trim();
  const waitMs = rawWait ? Number(rawWait) : DEFAULT_LITERATURE_WAIT_MS;
  if (!Number.isInteger(waitMs) || waitMs < 0 || waitMs > MAX_LITERATURE_WAIT_MS) {
    throw new Error(`AYURPARAM_LITERATURE_WAIT_MS must be an integer from 0 to ${MAX_LITERATURE_WAIT_MS}`);
  }
  const rawTimeout = (env.AYURPARAM_LITERATURE_TIMEOUT_MS || "").trim();
  const timeoutMs = rawTimeout ? Number(rawTimeout) : waitMs + 15_000;
  if (!Number.isInteger(timeoutMs) || timeoutMs <= 0) throw new Error("AYURPARAM_LITERATURE_TIMEOUT_MS must be a positive integer");
  return { url: rag.searchUrl.replace(/\/search$/, "/literature"), waitMs, timeoutMs, token: rag.token };
}

async function askLiterature(question, config, fetchImpl) {
  const headers = { "Content-Type": "application/json" };
  if (config.token) headers.Authorization = `Bearer ${config.token}`;
  const response = await fetchImpl(config.url, {
    method: "POST",
    headers,
    body: JSON.stringify({ question, wait_s: config.waitMs / 1000 }),
    signal: AbortSignal.timeout(config.timeoutMs)
  });
  if (response.status === 400) return { rejected: true };
  if (response.status === 429) return { busy: true };
  if (!response.ok) throw new UpstreamError(`Literature API returned HTTP ${response.status}`);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new UpstreamError("Literature API response is not JSON");
  }
  return sanitizeLiterature(payload);
}

const isTimeout = (error) => error?.name === "TimeoutError" || error?.name === "AbortError";
const send = (res, statusCode, payload) => res.status(statusCode).json(payload);

export function createLiteratureHandler({ fetchImpl = globalThis.fetch, env = process.env, logger = console } = {}) {
  return async function handler(req, res) {
    if (req.method !== "POST") {
      res.setHeader?.("Allow", "POST");
      send(res, 405, { error: "Method not allowed" });
      return;
    }
    let question;
    try {
      question = extractQuestion(req.body);
    } catch (error) {
      if (error instanceof ChatRequestError) {
        send(res, error.statusCode, { error: error.message });
        return;
      }
      throw error;
    }
    let config;
    try {
      config = readLiteratureConfig(env);
    } catch (error) {
      logger.error("AyurParam literature proxy is misconfigured:", error.message);
      send(res, 500, { error: "The literature service is not configured." });
      return;
    }
    if (!config) {
      send(res, 503, { error: "The literature service is not enabled on this deployment." });
      return;
    }
    try {
      const result = await askLiterature(question, config, fetchImpl);
      if (result.rejected) {
        send(res, 400, { error: "Please rephrase the question." });
        return;
      }
      if (result.busy) {
        res.setHeader?.("Retry-After", "30");
        send(res, 429, { error: "Many literature searches are running. Please try again in a moment." });
        return;
      }
      send(res, 200, result);
    } catch (error) {
      if (isTimeout(error)) {
        logger.error(`AyurParam literature API timed out after ${config.timeoutMs} ms`);
        send(res, 504, { error: "The literature search took too long to respond. Please try again." });
        return;
      }
      logger.error("AyurParam literature API failed:", error?.message ?? String(error));
      send(res, 502, { error: "The literature service is unavailable right now. Please try again shortly." });
    }
  };
}

export default createLiteratureHandler();

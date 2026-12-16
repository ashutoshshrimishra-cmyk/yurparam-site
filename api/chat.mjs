// Proxy between the website and the AyurParam Gradio Space.
// Shared by the Vercel function (default export) and the local server (server.js).

export const DEFAULT_CHAT_API_URL = "https://25f3001314-ayurparam-api.hf.space/gradio_api/call/chat";
export const DEFAULT_CHAT_TIMEOUT_MS = 55_000;
export const DEFAULT_RAG_TIMEOUT_MS = 20_000;
// Grounded answers (opt-in): extra time on top of the retrieval timeout for the model, and the most one request may take
// in total (the Vercel function limit is 60 s).
export const DEFAULT_GROUNDED_EXTRA_MS = 25_000;
export const MAX_RESEARCH_TOTAL_MS = 55_000;
export const MAX_QUESTION_CHARS = 600;
export const MAX_BODY_BYTES = 64 * 1024;

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);

export class ChatRequestError extends Error {
  constructor(statusCode, message) {
    super(message);
    this.name = "ChatRequestError";
    this.statusCode = statusCode;
  }
}

class UpstreamError extends Error {
  constructor(message) {
    super(message);
    this.name = "UpstreamError";
  }
}

function byteLength(value) {
  return Buffer.byteLength(value, "utf8");
}

// Vercel hands the function an already-parsed object for JSON requests, and a string or
// Buffer otherwise. The local server always passes a parsed object.
export function extractQuestion(body) {
  let payload = body;
  if (Buffer.isBuffer(payload)) payload = payload.toString("utf8");
  if (typeof payload === "string") {
    if (byteLength(payload) > MAX_BODY_BYTES) throw new ChatRequestError(413, "Request body is too large");
    try {
      payload = JSON.parse(payload);
    } catch {
      throw new ChatRequestError(400, "Request body must be valid JSON");
    }
  } else if (payload !== null && payload !== undefined) {
    let serialized;
    try {
      serialized = JSON.stringify(payload);
    } catch {
      throw new ChatRequestError(400, "Request body must be valid JSON");
    }
    if (serialized !== undefined && byteLength(serialized) > MAX_BODY_BYTES) {
      throw new ChatRequestError(413, "Request body is too large");
    }
  }

  const question = Array.isArray(payload?.data) ? payload.data[0] : undefined;
  if (typeof question !== "string") {
    throw new ChatRequestError(400, `A question of 1 to ${MAX_QUESTION_CHARS} characters is required`);
  }
  const trimmed = question.trim();
  if (!trimmed || trimmed.length > MAX_QUESTION_CHARS) {
    throw new ChatRequestError(400, `A question of 1 to ${MAX_QUESTION_CHARS} characters is required`);
  }
  return trimmed;
}

export function readChatConfig(env = process.env) {
  const rawUrl = (env.AYURPARAM_CHAT_API_URL || "").trim() || DEFAULT_CHAT_API_URL;
  let apiUrl;
  try {
    apiUrl = new URL(rawUrl);
  } catch {
    throw new Error("AYURPARAM_CHAT_API_URL is not a valid URL");
  }
  const isLocal = LOCAL_HOSTS.has(apiUrl.hostname);
  if (apiUrl.protocol !== "https:" && !(apiUrl.protocol === "http:" && isLocal)) {
    throw new Error("AYURPARAM_CHAT_API_URL must use https (http is allowed only for localhost)");
  }

  const rawTimeout = (env.AYURPARAM_CHAT_TIMEOUT_MS || "").trim();
  let timeoutMs = DEFAULT_CHAT_TIMEOUT_MS;
  if (rawTimeout) {
    timeoutMs = Number(rawTimeout);
    if (!Number.isInteger(timeoutMs) || timeoutMs <= 0) {
      throw new Error("AYURPARAM_CHAT_TIMEOUT_MS must be a positive integer");
    }
  }

  return { apiUrl: apiUrl.href.replace(/\/+$/, ""), timeoutMs };
}

// Research API (M2, retrieval only). Enabled when AYURPARAM_RAG_API_URL is set; the Space is
// private, so AYURPARAM_RAG_TOKEN (read token of the Space owner) is sent to *.hf.space only.
export function readRagConfig(env = process.env) {
  const rawUrl = (env.AYURPARAM_RAG_API_URL || "").trim();
  if (!rawUrl) return null;
  let url;
  try {
    url = new URL(rawUrl);
  } catch {
    throw new Error("AYURPARAM_RAG_API_URL is not a valid URL");
  }
  const isLocal = LOCAL_HOSTS.has(url.hostname);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && isLocal)) {
    throw new Error("AYURPARAM_RAG_API_URL must use https (http is allowed only for localhost)");
  }
  const rawTimeout = (env.AYURPARAM_RAG_TIMEOUT_MS || "").trim();
  const timeoutMs = rawTimeout ? Number(rawTimeout) : DEFAULT_RAG_TIMEOUT_MS;
  if (!Number.isInteger(timeoutMs) || timeoutMs <= 0) throw new Error("AYURPARAM_RAG_TIMEOUT_MS must be a positive integer");
  const token = url.hostname.endsWith(".hf.space") ? (env.AYURPARAM_RAG_TOKEN || "").trim() : "";
  return { searchUrl: `${url.origin}${url.pathname.replace(/\/+$/, "")}/search`, timeoutMs, token };
}

// Opt-in switch for grounded answers. Off unless AYURPARAM_GROUNDED_ANSWER is 1/true/on: then the question is sent
// with {"generate": true} and the RAG API (which has its own switch) may let AyurParam write an answer from the
// retrieved sources. Bad values never break the site: they fall back to the default.
export function readGroundedConfig(env = process.env, rag = null) {
  const enabled = /^(1|true|on|yes)$/i.test((env.AYURPARAM_GROUNDED_ANSWER || "").trim());
  if (!enabled || !rag) return { enabled: false, extraMs: 0 };
  const raw = Number((env.AYURPARAM_GROUNDED_TIMEOUT_MS || "").trim());
  const wanted = Number.isInteger(raw) && raw > 0 ? raw : DEFAULT_GROUNDED_EXTRA_MS;
  const extraMs = Math.min(wanted, MAX_RESEARCH_TOTAL_MS - rag.timeoutMs);
  return extraMs >= 1000 ? { enabled: true, extraMs } : { enabled: false, extraMs: 0 };
}

const text = (value, max) => (typeof value === "string" ? value.slice(0, max) : null);
const int = (value) => (Number.isInteger(value) ? value : null);
const httpsUrl = (value) => {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
};
const list = (value, max) => (Array.isArray(value) ? value.slice(0, max) : []);

// Pass the research JSON through, keeping only known fields with checked types.
export function sanitizeResearch(payload) {
  if (!payload || typeof payload !== "object" || typeof payload.answer !== "string") {
    throw new UpstreamError("Research API returned no answer field");
  }
  const sources = list(payload.sources, 12)
      .filter((item) => item && typeof item === "object")
      .map((item) => ({
        number: int(item.number),
        title: text(item.title, 500),
        journal: text(item.journal, 200),
        year: int(item.year),
        study_type: typeof item.study_type === "string" && /^[a-z_]{1,40}$/.test(item.study_type) ? item.study_type : null,
        url: httpsUrl(item.url),
        pmid: text(item.pmid, 20),
        doi: text(item.doi, 200),
        retracted: item.retracted === true,
        preprint: item.preprint === true,
        abstract_only: item.abstract_only === true
      }));
  const grounded = groundedAnswer(payload, sources.length);
  return {
    // "grounded_answer" only when the RAG API says so AND the sentences are consistent with the displayed sources;
    // anything else is "retrieval_only", with the fixed retrieval line as the answer.
    mode: grounded ? "grounded_answer" : "retrieval_only",
    answer: grounded ? grounded.answer : retrievalAnswer(payload),
    ...(grounded ? { answer_label: grounded.label, grounded_claims: grounded.claims } : {}),
    sources,
    classical_refs: list(payload.classical_refs, 12)
      .filter((item) => item && typeof item === "object")
      .map((item) => ({
        work: text(item.work, 200),
        reference: text(item.reference, 200),
        text: text(item.text, 2000),
        licence: text(item.licence, 60),
        attribution: text(item.attribution, 600)
      })),
    findings: list(payload.findings, 12)
      .filter((item) => item && typeof item === "object" && typeof item.text === "string")
      .map((item) => ({ text: item.text.slice(0, 600), source: int(item.source) })),
    gaps: list(payload.gaps, 12).filter((item) => typeof item === "string").map((item) => item.slice(0, 300)),
    gap_candidates: list(payload.gap_candidates, 20)
      .filter((item) => item && typeof item === "object" && typeof item.statement === "string")
      .map((item) => ({
        category: text(item.category, 40),
        rule_id: text(item.rule_id, 20),
        statement: item.statement.slice(0, 400),
        evidence_ids: list(item.evidence_ids, 20).filter((id) => typeof id === "string").map((id) => id.slice(0, 20)),
        // Only an expert flag can change this; anything else is shown as a candidate.
        status: ["expert_confirmed", "expert_rejected"].includes(item.status) ? item.status : "candidate",
        basis_note: text(item.basis_note, 200)
      })),
    concept_bridges: list(payload.concept_bridges, 12)
      .filter((item) => item && typeof item === "object")
      .map((item) => ({
        classical_term: text(item.classical_term, 120),
        modern_term: text(item.modern_term, 120),
        label: ["direct", "partial", "distinct", "conflicting", "unclear"].includes(item.label) ? item.label : "unclear"
      })),
    withheld_records: withheldRecords(payload.withheld_records),
    search_log: searchLog(payload.meta?.search_log),
    emergency: emergencyFlag(payload.emergency)
  };
}

// The fixed retrieval line. When upstream claims a grounded answer, that line travels separately; if it is missing,
// the response is not usable (the caller then asks again without generation).
function retrievalAnswer(payload) {
  if (payload.mode !== "grounded_answer") return payload.answer.slice(0, 4000);
  if (typeof payload.retrieval_answer !== "string") throw new UpstreamError("Research API grounded answer has no retrieval line");
  return payload.retrieval_answer.slice(0, 4000);
}

// A grounded answer is shown only if every sentence cites displayed sources and the answer is exactly those sentences.
function groundedAnswer(payload, sourceCount) {
  if (payload.mode !== "grounded_answer") return null;
  const raw = list(payload.grounded_claims, 12);
  const claims = raw
    .filter((claim) => claim && typeof claim === "object" && typeof claim.text === "string" && claim.text.trim()
      && Array.isArray(claim.sources) && claim.sources.length > 0
      && claim.sources.every((n) => Number.isInteger(n) && n >= 1 && n <= sourceCount))
    .map((claim) => ({ text: claim.text.slice(0, 700), sources: claim.sources.slice(0, 6) }));
  const label = text(payload.answer_label, 300);
  if (!claims.length || claims.length !== raw.length || !label || !label.trim()) return null;
  if (payload.answer !== claims.map((claim) => claim.text).join(" ")) return null;
  return { answer: payload.answer.slice(0, 4000), label, claims };
}

function emergencyFlag(value) {
  if (!value || typeof value !== "object" || value.is_emergency !== true) return null;
  return { is_emergency: true, message_approved: value.message_approved === true };
}

export function isGreeting(question) {
  const english = question.trim().toLowerCase().replace(/[.!?]+$/g, "").trim();
  if (/^(hi+|hello|hey|namaste|how can you help( me)?|what can you do|who are you)$/.test(english)) return true;
  const hindi = question.trim().replace(/[।!?]+$/g, "").trim();
  return /^(नमस्ते|नमस्कार)$/.test(hindi);
}

// Latin text with no vowel in any word of 3+ letters is not a question (e.g. "fcdfcsd").
// Devanagari is never blocked. Same rule as tools/patch_chat_input_check.py.
export function isGibberish(question) {
  if (/[\u0900-\u097F]/.test(question)) return false;
  const words = question.toLowerCase().match(/[a-z]{3,}/g) || [];
  return words.length > 0 && !words.some((word) => /[aeiouy]/.test(word));
}

export const GIBBERISH_ANSWER = "I could not understand that. Please ask a question about Ayurveda, for example: What is Dinacharya?";
export const GREETING_ANSWER = "Namaste! I am AyurParam. Ask me about Ayurveda concepts such as Dinacharya, doshas or Brahma Muhurta.";

// Licence-review records: metadata only. No text field is ever passed, whatever upstream sends.
function withheldRecords(block) {
  if (!block || typeof block !== "object" || !Number.isInteger(block.count) || block.count < 1) return null;
  return {
    count: block.count,
    label: text(block.label, 120),
    records: list(block.records, 12).filter((r) => r && typeof r === "object").map((r) => ({
      title: text(r.title, 500),
      journal: text(r.journal, 200),
      year: int(r.year),
      pmid: text(r.pmid, 20),
      doi: text(r.doi, 200),
      url: httpsUrl(r.url)
    }))
  };
}

function searchLog(log) {
  if (!log || typeof log !== "object") return null;
  const counts = log.counts && typeof log.counts === "object" ? log.counts : {};
  return {
    date: text(log.date, 40),
    databases: list(log.databases, 6).filter((d) => d && typeof d === "object").map((d) => ({
      name: text(d.name, 80), collection: text(d.collection, 20), index_query: text(d.index_query, 300), index_built_at: text(d.index_built_at, 40)
    })),
    queries: list(log.queries, 4).filter((q) => q && typeof q.text === "string").map((q) => ({ variant: text(q.variant, 20), text: q.text.slice(0, 600) })),
    counts: { screened: int(counts.screened), included: int(counts.included), excluded: int(counts.excluded) }
  };
}

async function askResearch(question, rag, fetchImpl, { generate = false, timeoutMs = rag.timeoutMs } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (rag.token) headers.Authorization = `Bearer ${rag.token}`;
  const response = await fetchImpl(rag.searchUrl, {
    method: "POST",
    headers,
    body: JSON.stringify(generate ? { question, generate: true } : { question }),
    signal: AbortSignal.timeout(timeoutMs)
  });
  if (response.status === 400) return { rejected: true };
  if (!response.ok) throw new UpstreamError(`Research API returned HTTP ${response.status}`);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new UpstreamError("Research API response is not JSON");
  }
  return sanitizeResearch(payload);
}

async function defaultConnectGradio(origin, options) {
  const { Client } = await import("@gradio/client");
  return Client.connect(origin, options);
}

// Gradio streams Server-Sent Events. Returns the answer string from the `complete` event.
export function parseGradioEvents(text) {
  let answer = null;
  let errorDetail = null;
  for (const event of text.split(/\r?\n\r?\n/)) {
    const lines = event.split(/\r?\n/);
    const name = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
    const data = lines
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trim())
      .join("\n");
    if (name === "complete" && data) {
      let parsed;
      try {
        parsed = JSON.parse(data);
      } catch {
        throw new UpstreamError("Gradio sent a complete event that is not JSON");
      }
      const value = Array.isArray(parsed) ? parsed[0] : parsed;
      if (typeof value === "string" && value.trim()) answer = value.trim();
    }
    if (name === "error") errorDetail = data || "null";
  }
  if (answer) return answer;
  throw new UpstreamError(`Gradio returned no answer (error event: ${errorDetail ?? "none"})`);
}

// Grounded answers are asked for first (when switched on). If that call fails for any reason (timeout, error, a
// response that cannot be trusted), the same question is asked again without generation, so the user still gets the
// retrieval-only result and the site does not break because of the model.
async function askResearchWithFallback(question, rag, grounded, fetchImpl, logger) {
  if (!grounded.enabled) return askResearch(question, rag, fetchImpl);
  const started = Date.now();
  try {
    return await askResearch(question, rag, fetchImpl, { generate: true, timeoutMs: rag.timeoutMs + grounded.extraMs });
  } catch (error) {
    const left = MAX_RESEARCH_TOTAL_MS - (Date.now() - started);
    if (left < 3000) throw error;
    logger.warn?.("AyurParam grounded answer failed, using retrieval only:", error?.message ?? String(error));
    return askResearch(question, rag, fetchImpl, { timeoutMs: Math.min(rag.timeoutMs, left) });
  }
}

const IAST_HINTS = {
  ashwagandha: "aśvagandhā", turmeric: "haridrā", curcumin: "haridrā", triphala: "triphalā",
  brahmi: "brāhmī", guduchi: "guḍūcī", neem: "nimba", tulsi: "tulasī", ginger: "śuṇṭhī",
  amla: "āmalakī", shatavari: "śatāvarī", ghee: "ghṛta", sleep: "nidrā", insomnia: "anidrā nidrā",
  "brahma muhurta": "brāhme muhūrta", routine: "dinacaryā", dinacharya: "dinacaryā",
  season: "ṛtucaryā", digestion: "agni jaṭharāgni", dosha: "doṣa", vata: "vāta", pitta: "pitta",
  kapha: "kapha", prakriti: "prakṛti", rasayana: "rasāyana", panchakarma: "pañcakarma",
  massage: "abhyaṅga", diet: "āhāra pathya", fever: "jvara", diabetes: "prameha madhumeha",
  obesity: "sthaulya", arthritis: "āmavāta", skin: "tvak kuṣṭha", anxiety: "cittodvega manas",
  stress: "cittodvega", memory: "medhya", heart: "hṛdaya", asthma: "śvāsa", cough: "kāsa",
  immunity: "ojas", eye: "netra", hair: "keśa", toxin: "āma", herb: "auṣadha dravya"
};

const IAST_MARK = /[āīūṛṝḷḹṃḥṭḍṇśṣñṅ]/;

function iastHints(question) {
  const q = String(question || "").toLowerCase();
  const out = [];
  for (const key of Object.keys(IAST_HINTS)) {
    if (!q.includes(key)) continue;
    for (const term of IAST_HINTS[key].split(" ")) {
      if (term && !out.includes(term)) out.push(term);
    }
  }
  return out.slice(0, 8).join(" ");
}

async function modelSearchTerms(question, env, connectGradio, logger) {
  let config;
  try {
    config = readChatConfig(env);
  } catch {
    return "";
  }
  const ask = `Give only search keywords for an Ayurveda text database. Write Sanskrit terms in IAST, no sentences, no explanation.\n\nQUESTION: ${question}`;
  let timer;
  try {
    const text = await Promise.race([
      (async () => {
        const client = await connectGradio(new URL(config.apiUrl).origin, {});
        const out = await client.predict("/research", { question: ask, sources: "" });
        return out?.data?.[0];
      })(),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("planner timeout")), 30000); })
    ]);
    const words = String(text || "").match(/[A-Za-zāīūṛṝḷḹṃḥṭḍṇśṣñṅ]{3,}/g) || [];
    const picked = [];
    for (const word of words) {
      if (!IAST_MARK.test(word)) continue;
      if (!picked.includes(word)) picked.push(word);
      if (picked.length === 8) break;
    }
    if (picked.length) logger.info?.(`Query planner terms: ${picked.join(" ")}`);
    return picked.join(" ");
  } catch (error) {
    logger.warn?.(`Query planner failed: ${error?.message || error}`);
    return "";
  } finally {
    clearTimeout(timer);
  }
}

async function addClassical(question, result, rag, fetchImpl, env, connectGradio, logger) {
  if (!/^(1|true|on|yes)$/i.test((env.AYURPARAM_CLASSICAL_SECOND_PASS || "").trim())) return result;
  if ((result.classical_refs || []).length) return result;
  const hints = (await modelSearchTerms(question, env, connectGradio, logger)) || iastHints(question);
  if (!hints) return result;
  try {
    const second = await askResearch(hints, rag, fetchImpl);
    const refs = second?.classical_refs || [];
    if (!refs.length) return result;
    logger.info?.(`Classical second pass: ${hints} -> ${refs.length} passages`);
    return { ...result, classical_refs: refs, classical_query: hints };
  } catch (error) {
    logger.warn?.(`Classical second pass failed: ${error?.message || error}`);
    return result;
  }
}

async function writeAnswerFromSources(question, result, env, connectGradio, logger) {
  if (!/^(1|true|on|yes)$/i.test((env.AYURPARAM_MODEL_WRITES_ANSWER || "").trim())) return result;
  const passages = [
    ...(result.classical_refs || []).map((c) => `${c.work || ""} ${c.reference || ""}: ${c.text || ""}`),
    ...(result.sources || []).map((m) => `${m.title || ""} (${m.year || ""})`)
  ].filter((line) => line.trim().length > 3).join("\n").slice(0, 3000);
  if (!passages) return result;
  let config;
  try {
    config = readChatConfig(env);
  } catch {
    return { ...result, model_status: "not_configured" };
  }
  let timer;
  try {
    const text = await Promise.race([
      (async () => {
        const client = await connectGradio(new URL(config.apiUrl).origin, {});
        const out = await client.predict("/research", { question, sources: passages });
        return out?.data?.[0];
      })(),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("model timeout")), 120000); })
    ]);
    if (typeof text !== "string" || !text.trim()) throw new Error("the model returned no text");
    logger.info?.("AyurParam wrote the answer from retrieved sources");
    return { ...result, answer: text.trim(), mode: "research", model_status: "working" };
  } catch (error) {
    logger.warn?.(`AyurParam model did not answer: ${error?.message || error}`);
    return {
      ...result,
      model_status: "not_working",
      answer: `AyurParam model did not respond; showing retrieved evidence only.\n\n${result.answer || ""}`.trim()
    };
  } finally {
    clearTimeout(timer);
  }
}

function isTimeout(error) {
  return error?.name === "TimeoutError" || error?.name === "AbortError";
}

function send(res, statusCode, payload) {
  res.status(statusCode).json(payload);
}

export function createChatHandler({
  fetchImpl = globalThis.fetch,
  env = process.env,
  logger = console,
  connectGradio = defaultConnectGradio
} = {}) {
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

    let rag;
    try {
      rag = readRagConfig(env);
    } catch (error) {
      logger.error("AyurParam research proxy is misconfigured:", error.message);
      send(res, 500, { error: "The chat service is not configured." });
      return;
    }
    const mode = rag ? "retrieval_only" : "model";   // greetings and gibberish replies are fixed strings, no model text
    if (!rag) {
      if (typeof logger.warn === "function") {
        logger.warn("AYURPARAM_RAG_API_URL is not set; /api/chat is using the ungrounded AyurParam model (not checked against sources).");
      }
    }
    if (isGibberish(question)) {
      send(res, 200, { answer: GIBBERISH_ANSWER, mode });
      return;
    }
    if (isGreeting(question)) {
      send(res, 200, { answer: GREETING_ANSWER, mode });
      return;
    }
    if (rag) {
      try {
        const result = await askResearchWithFallback(question, rag, readGroundedConfig(env, rag), fetchImpl, logger);
        if (result.rejected) {
          send(res, 400, { error: "Please rephrase the question." });
          return;
        }
        send(res, 200, await writeAnswerFromSources(question, await addClassical(question, result, rag, fetchImpl, env, connectGradio, logger), env, connectGradio, logger));
      } catch (error) {
        if (isTimeout(error)) {
          logger.error(`AyurParam research API timed out after ${rag.timeoutMs} ms`);
          send(res, 504, { error: "The research service took too long to respond. Please try again." });
          return;
        }
        logger.error("AyurParam research API failed:", error?.message ?? String(error));
        send(res, 502, { error: "The research service is unavailable right now. Please try again shortly." });
      }
      return;
    }

    let config;
    try {
      config = readChatConfig(env);
    } catch (error) {
      logger.error("AyurParam chat proxy is misconfigured:", error.message);
      send(res, 500, { error: "The chat service is not configured." });
      return;
    }

    // The HF token goes only to Hugging Face Spaces, never to a tunnel such as *.gradio.live.
    const hfToken = new URL(config.apiUrl).hostname.endsWith(".hf.space") ? (env.HF_TOKEN || "").trim() : "";
    let timer;
    try {
      const work = (async () => {
        const options = hfToken ? { token: hfToken, hf_token: hfToken } : {};
        const client = await connectGradio(new URL(config.apiUrl).origin, options);
        let result;
        try {
          result = await client.predict("/chat", { message: question });
        } catch (firstError) {
          if (!/No endpoint matching/i.test(firstError?.message || "")) throw firstError;
          result = await client.predict("/research", { question, sources: "" });
        }
        const value = result?.data?.[0];
        if (typeof value !== "string" || !value.trim()) throw new UpstreamError("Gradio returned no answer");
        return value.trim();
      })();
      const deadline = new Promise((_, reject) => {
        timer = setTimeout(() => reject(Object.assign(new Error("timeout"), { name: "TimeoutError" })), config.timeoutMs);
      });
      work.catch(() => {}); // a late failure after the deadline must not become an unhandled rejection
      const answer = await Promise.race([work, deadline]);
      send(res, 200, { answer, mode: "model" });
    } catch (error) {
      if (isTimeout(error)) {
        logger.error(`AyurParam upstream timed out after ${config.timeoutMs} ms`);
        send(res, 504, { error: "The model took too long to respond. Please try again." });
        return;
      }
      // Upstream detail stays in server logs; the browser receives a fixed message.
      logger.error("AyurParam upstream failed:", error?.message ?? String(error));
      send(res, 502, { error: "The model service is unavailable right now. Please try again shortly." });
    } finally {
      clearTimeout(timer);
    }
  };
}

export default createChatHandler();

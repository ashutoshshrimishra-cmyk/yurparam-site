// Proxy between the website and the AyurParam Gradio Space.
// Shared by the Vercel function (default export) and the local server (server.js).

export const DEFAULT_CHAT_API_URL = "https://25f3001314-ayurparam-api.hf.space/gradio_api/call/chat";
export const DEFAULT_CHAT_TIMEOUT_MS = 55_000;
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

function isTimeout(error) {
  return error?.name === "TimeoutError" || error?.name === "AbortError";
}

function send(res, statusCode, payload) {
  res.status(statusCode).json(payload);
}

export function createChatHandler({ fetchImpl = globalThis.fetch, env = process.env, logger = console } = {}) {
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

    const small = question.toLowerCase().replace(/[^a-z ]/g, " ").replace(/\s+/g, " ").trim();
    if (/^(hi+|hello|hey|namaste|how (can )?you (can )?help( me)?|what can you do|who are you)$/.test(small)) {
      send(res, 200, { answer: "Namaste! I am AyurParam. Ask me about Ayurveda concepts such as Dinacharya, doshas or Brahma Muhurta." });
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

    const hfToken = (env.HF_TOKEN || "").trim();
    let timer;
    try {
      const work = (async () => {
        const { Client } = await import("@gradio/client");
        const options = hfToken ? { token: hfToken, hf_token: hfToken } : {};
        const client = await Client.connect(new URL(config.apiUrl).origin, options);
        const result = await client.predict("/chat", { message: question });
        const value = result?.data?.[0];
        if (typeof value !== "string" || !value.trim()) throw new UpstreamError("Gradio returned no answer");
        return value.trim();
      })();
      const deadline = new Promise((_, reject) => {
        timer = setTimeout(() => reject(Object.assign(new Error("timeout"), { name: "TimeoutError" })), config.timeoutMs);
      });
      const answer = await Promise.race([work, deadline]);
      clearTimeout(timer);
      send(res, 200, { answer });
    } catch (error) {
      if (isTimeout(error)) {
        logger.error(`AyurParam upstream timed out after ${config.timeoutMs} ms`);
        send(res, 504, { error: "The model took too long to respond. Please try again." });
        return;
      }
      // Upstream detail stays in server logs; the browser receives a fixed message.
      logger.error("AyurParam upstream failed:", error?.message ?? String(error));
      send(res, 502, { error: "The model service is unavailable right now. Please try again shortly." });
    }
  };
}

export default createChatHandler();

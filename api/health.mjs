// GET /api/health: whether this deploy's research search and model are set up and answer. Shows no address or secret:
// only yes/no, the HTTP status, how long it took and how many results a test search found.
import { readChatConfig, readRagConfig } from "./chat.mjs";
import { readGeminiModel } from "./upload.mjs";

const on = (env, name, byDefault) => {
  const value = String(env[name] || "").trim();
  if (!value) return byDefault;
  return /^(1|true|on|yes)$/i.test(value);
};

function modelKind(apiUrl) {
  const host = new URL(apiUrl).hostname;
  if (host.endsWith(".gradio.live")) return "temporary notebook link (gradio.live)";
  if (host.endsWith(".hf.space")) return "Hugging Face Space";
  return "other";
}

export function createHealthHandler({ fetchImpl = globalThis.fetch, env = process.env } = {}) {
  return async function handler(req, res) {
    if (req.method !== "GET") {
      res.setHeader?.("Allow", "GET");
      res.status(405).json({ error: "Method not allowed" });
      return;
    }
    const out = { site: "ok" };
    let rag = null;
    try {
      rag = readRagConfig(env);
      out.research = { configured: Boolean(rag) };
    } catch (error) {
      out.research = { configured: false, problem: error.message };
    }
    if (rag) {
      const started = Date.now();
      try {
        const headers = { "Content-Type": "application/json" };
        if (rag.token) headers.Authorization = `Bearer ${rag.token}`;
        const response = await fetchImpl(rag.searchUrl, {
          method: "POST", headers, body: JSON.stringify({ question: "nidrā sleep" }), signal: AbortSignal.timeout(15000)
        });
        out.research.status = response.status;
        out.research.ms = Date.now() - started;
        if (response.ok) {
          const body = await response.json().catch(() => null);
          out.research.test_search = body
            ? { question: "nidrā sleep", passages: (body.classical_refs || []).length, studies: (body.sources || []).length }
            : "the answer was not JSON";
        }
        out.research.working = Boolean(response.ok && out.research.test_search && (out.research.test_search.passages || out.research.test_search.studies));
      } catch (error) {
        out.research.working = false;
        out.research.ms = Date.now() - started;
        out.research.problem = error?.name === "TimeoutError" ? "no answer within 15 s" : "could not connect";
      }
    }
    try {
      const apiUrl = new URL(readChatConfig(env).apiUrl);
      // The first 6 letters of the link name only, so the owner can see which notebook link is set, not the address.
      out.model = { kind: modelKind(apiUrl.href), link_starts_with: apiUrl.hostname.split(".")[0].slice(0, 6), hf_token_set: Boolean(String(env.HF_TOKEN || "").trim()) };
      const started = Date.now();
      try {
        const token = apiUrl.hostname.endsWith(".hf.space") ? String(env.HF_TOKEN || "").trim() : "";
        const response = await fetchImpl(`${apiUrl.origin}/config`, { headers: token ? { Authorization: `Bearer ${token}` } : {}, signal: AbortSignal.timeout(10000) });
        out.model.status = response.status;
        out.model.reachable = response.ok;
      } catch (error) {
        out.model.reachable = false;
        out.model.problem = error?.name === "TimeoutError" ? "no answer within 10 s" : "could not connect (the notebook link may have changed)";
      }
      out.model.ms = Date.now() - started;
    } catch (error) {
      out.model = { problem: error.message };
    }
    out.pdf_reading = { key_set: Boolean(String(env.GEMINI_API_KEY || "").trim()), model: readGeminiModel(env) };
    // Asks about the model only, which uses none of the reading quota: tells a wrong key or model name from a working one.
    if (out.pdf_reading.key_set) {
      try {
        const reply = await fetchImpl(`https://generativelanguage.googleapis.com/v1beta/models/${out.pdf_reading.model}`,
          { headers: { "x-goog-api-key": String(env.GEMINI_API_KEY).trim() }, signal: AbortSignal.timeout(8000) });
        out.pdf_reading.status = reply.status;
      } catch { out.pdf_reading.status = "could not connect"; }
    }
    out.switches = {
      model_writes_answer: on(env, "AYURPARAM_MODEL_WRITES_ANSWER", false),
      second_search: on(env, "AYURPARAM_CLASSICAL_SECOND_PASS", true),
      topic_check: on(env, "AYURPARAM_TOPIC_CHECK", true)
    };
    res.setHeader?.("Cache-Control", "no-store");
    res.status(200).json(out);
  };
}

export default createHealthHandler();

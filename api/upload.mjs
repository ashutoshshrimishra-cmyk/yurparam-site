// Upload & Research. PDF only, magic-byte checked, 4 MB max.
// Gemini reads the file with the user's template. A rule-based Sanskrit check
// then flags unmatched words. It does not silently correct them.
// Queries are sent to the research engine when AYURPARAM_RAG_API_URL is set.

import { readRagConfig } from "./chat.mjs";
import { analyseSanskrit, queriesFromTranscript } from "./sanskrit_check.mjs";
import { TEMPLATES, mergeKeywords, templateById } from "./upload_templates.mjs";

export const MAX_PDF_BYTES = 4 * 1024 * 1024;
export const MAX_BODY_BYTES = Math.floor(4.5 * 1024 * 1024);
const GEMINI_MODEL = "gemini-2.0-flash";

export function isPdf(bytes) {
  return bytes.length >= 5
    && bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44 && bytes[3] === 0x46 && bytes[4] === 0x2d;
}

export function parseMultipart(buffer, contentType) {
  const match = /boundary="?([^";]+)"?/i.exec(contentType || "");
  if (!match) {
    const error = new Error("Upload must be multipart form data.");
    error.statusCode = 400;
    throw error;
  }
  const boundary = Buffer.from(`--${match[1]}`);
  const parts = [];
  let start = buffer.indexOf(boundary);
  while (start !== -1) {
    const next = buffer.indexOf(boundary, start + boundary.length);
    if (next === -1) break;
    let chunk = buffer.subarray(start + boundary.length, next);
    if (chunk.subarray(0, 2).equals(Buffer.from("\r\n"))) chunk = chunk.subarray(2);
    if (chunk.length >= 2 && chunk.subarray(chunk.length - 2).equals(Buffer.from("\r\n"))) {
      chunk = chunk.subarray(0, chunk.length - 2);
    }
    const sep = chunk.indexOf(Buffer.from("\r\n\r\n"));
    if (sep !== -1) {
      const head = chunk.subarray(0, sep).toString("utf8");
      const body = chunk.subarray(sep + 4);
      parts.push({
        name: /name="([^"]+)"/.exec(head)?.[1] || "",
        filename: /filename="([^"]*)"/.exec(head)?.[1] || "",
        body
      });
    }
    start = next;
  }
  return parts;
}

export async function callGemini({ pdf, prompt, apiKey, fetchImpl, model = GEMINI_MODEL }) {
  const response = await fetchImpl(
    `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": apiKey },
      body: JSON.stringify({
        contents: [{
          parts: [
            { text: prompt },
            { inline_data: { mime_type: "application/pdf", data: Buffer.from(pdf).toString("base64") } }
          ]
        }]
      })
    }
  );
  if (!response.ok) {
    const error = new Error("The OCR service could not read that PDF.");
    error.statusCode = 502;
    throw error;
  }
  const payload = await response.json();
  const text = payload?.candidates?.[0]?.content?.parts?.map((part) => part.text || "").join("\n").trim();
  if (!text) {
    const error = new Error("The OCR service returned no text.");
    error.statusCode = 502;
    throw error;
  }
  return text;
}

async function researchQueries(queries, env, fetchImpl) {
  const rag = readRagConfig(env);
  if (!rag) return { ran: false, reason: "research_api_not_configured", results: [] };
  const results = [];
  for (const query of queries) {
    const headers = { "Content-Type": "application/json" };
    if (rag.token) headers.Authorization = `Bearer ${rag.token}`;
    const response = await fetchImpl(rag.searchUrl, { method: "POST", headers, body: JSON.stringify({ question: query }) });
    const payload = response.ok ? await response.json() : {};
    results.push({
      query,
      answer: typeof payload.answer === "string" ? payload.answer.slice(0, 2000) : "",
      gaps: Array.isArray(payload.gaps) ? payload.gaps.filter((item) => typeof item === "string").slice(0, 6) : []
    });
  }
  return { ran: true, results };
}

export function createUploadHandler({
  fetchImpl = globalThis.fetch,
  env = process.env,
  dictionary = []
} = {}) {
  return async function handler(req, res) {
    if (req.method === "GET") {
      res.status(200).json({ templates: TEMPLATES.map((item) => ({ id: item.id, title: item.title, text: item.text })) });
      return;
    }
    if (req.method !== "POST") {
      res.setHeader?.("Allow", "GET, POST");
      res.status(405).json({ error: "Method not allowed" });
      return;
    }
    const raw = Buffer.isBuffer(req.body) ? req.body : Buffer.from(req.body || "");
    if (raw.length > MAX_BODY_BYTES) {
      res.status(413).json({ error: "The upload is larger than 4.5 MB." });
      return;
    }
    let parts;
    try {
      parts = parseMultipart(raw, req.headers?.["content-type"] || req.headers?.get?.("content-type") || "");
    } catch (error) {
      res.status(error.statusCode || 400).json({ error: error.message });
      return;
    }
    const file = parts.find((part) => part.name === "file");
    const promptField = parts.find((part) => part.name === "prompt")?.body.toString("utf8") || "";
    const keywords = parts.find((part) => part.name === "keywords")?.body.toString("utf8") || "";
    const templateId = parts.find((part) => part.name === "template_id")?.body.toString("utf8").trim() || "";
    if (!file || !file.body.length) {
      res.status(400).json({ error: "Choose a PDF file." });
      return;
    }
    if (file.body.length > MAX_PDF_BYTES) {
      res.status(413).json({ error: "The PDF must be 4 MB or smaller." });
      return;
    }
    if (!isPdf(file.body)) {
      res.status(400).json({ error: "That file is not a PDF." });
      return;
    }
    const fallback = templateById(templateId);
    const prompt = mergeKeywords(promptField || fallback?.text || "", keywords).trim();
    if (prompt.length < 40) {
      res.status(400).json({ error: "Choose a template and keep the instruction text." });
      return;
    }
    const apiKey = String(env.GEMINI_API_KEY || "").trim();
    if (!apiKey) {
      res.status(503).json({ error: "OCR is not configured. Set GEMINI_API_KEY on the server. The key is not stored in the repository." });
      return;
    }
    try {
      const transcript = await callGemini({ pdf: file.body, prompt, apiKey, fetchImpl });
      const sanskrit = analyseSanskrit(transcript, dictionary);
      const queries = queriesFromTranscript(transcript, sanskrit);
      const research = await researchQueries(queries, env, fetchImpl);
      res.status(200).json({
        template_id: templateId || null,
        transcript,
        sanskrit,
        queries,
        research,
        note: "OCR text is the model's transcript. Unmatched Sanskrit words are marked uncertain and were not corrected."
      });
    } catch (error) {
      res.status(error.statusCode || 502).json({ error: error.statusCode ? error.message : "The OCR service could not read that PDF." });
    }
  };
}

export default createUploadHandler();

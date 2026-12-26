// Upload & Research. PDF only, magic-byte checked, 4 MB max.
// Gemini reads the file with the user's template. Vidyut analyzes Sanskrit words;
// this flow never silently corrects OCR text.
// The OCR text and separate IAST terms go to /api/chat; RAG retrieves evidence,
// then AyurParam writes the answer or a clearly labelled PDF-only fallback.

import { analyseSanskrit, analyseSanskritWithVidyut } from "./sanskrit_check.mjs";
import { termsInText } from "./terms.mjs";
import { TEMPLATES, mergeKeywords, templateById } from "./upload_templates.mjs";

export const MAX_PDF_BYTES = 4 * 1024 * 1024;
export const MAX_BODY_BYTES = Math.floor(4.5 * 1024 * 1024);
export const FALLBACK_GEMINI_MODEL = "gemini-flash-lite-latest";
export const DEFAULT_GEMINI_MODEL = "gemini-3.6-flash";

export function readGeminiModel(env = process.env) {
  return String(env.GEMINI_MODEL || "").trim() || DEFAULT_GEMINI_MODEL;
}

export function isPdf(bytes) {
  return bytes.length >= 5
    && bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44 && bytes[3] === 0x46 && bytes[4] === 0x2d;
}

export function parseOcrOutput(output) {
  const text = String(output || "");
  const marker = /^[ \t]*SEARCH_TERMS[ \t]*:[ \t]*$/im.exec(text);
  if (!marker) return { transcript: text.trim(), searchTerms: [] };

  const transcript = text.slice(0, marker.index).trim();
  const terms = [];
  const seen = new Set();
  for (const line of text.slice(marker.index + marker[0].length).split(/\r?\n/)) {
    const term = line.trim().replace(/^(?:[-*•]|\d+[.)])\s*/, "").normalize("NFC");
    if (!term) continue;
    if (!/^\p{Script=Latin}+(?:[ '\u2019-]\p{Script=Latin}+)*$/u.test(term) || term.length > 80) continue;
    const key = term.toLocaleLowerCase("en");
    if (seen.has(key)) continue;
    seen.add(key);
    terms.push(term);
    if (terms.length === 8) break;
  }
  return { transcript, searchTerms: terms };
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

export async function runLocalOcr(pdf, logger = console) {
  if (String(process.env.OCR_LOCAL ?? "1").trim() === "0") return "";
  try {
    const { execFile } = await import("node:child_process");
    const { promisify } = await import("node:util");
    const fs = await import("node:fs");
    const os = await import("node:os");
    const path = await import("node:path");
    const { fileURLToPath } = await import("node:url");
    const run = promisify(execFile);
    const here = path.dirname(fileURLToPath(import.meta.url));
    const ocrScript = path.join(here, "..", "tools", "ocr_pdf.py");
    const termScript = path.join(here, "..", "tools", "ocr_terms.py");
    if (!fs.existsSync(ocrScript)) return "";
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "anv-ocr-"));
    const pdfPath = path.join(dir, "in.pdf");
    const textPath = path.join(dir, "out.txt");
    try {
      fs.writeFileSync(pdfPath, Buffer.from(pdf));
      await run("python3", ["-I", ocrScript, pdfPath, "-o", textPath, "--lang", "Devanagari", "--dpi", "400", "--psm", "6"], { timeout: 180000 });
      const transcript = fs.readFileSync(textPath, "utf8").trim();
      if (transcript.length < 20) return "";
      let list = [];
      if (fs.existsSync(termScript)) {
        const { stdout } = await run("python3", ["-I", termScript, textPath], { timeout: 60000 });
        list = String(stdout).split(/\r?\n/).map((line) => line.trim()).filter(Boolean).slice(0, 8);
      }
      logger.info?.(`Local OCR used: ${transcript.length} chars, ${list.length} search terms`);
      return list.length ? `${transcript}\n\nSEARCH_TERMS:\n${list.join("\n")}` : transcript;
    } finally {
      try { fs.rmSync(dir, { recursive: true, force: true }); } catch {}
    }
  } catch (error) {
    logger.info?.(`Local OCR skipped: ${error?.message || error}`);
    return "";
  }
}

export async function callGemini({ pdf, prompt, apiKey, fetchImpl, model = readGeminiModel(), logger = console }) {
  const local = await runLocalOcr(pdf, logger);
  if (local) return local;
  logger.info?.(`OCR Gemini model used: ${model}`);
  const timeoutMs = Math.min(Number(process.env.GEMINI_TIMEOUT_MS) || 52000, 55000)   /* the function itself ends at 60 s */;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response;
  try {
    response = await fetchImpl(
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
      }),
      signal: controller.signal
    }
    );
  } catch (fetchError) {
    logger.error?.(`OCR Gemini fetch failed: ${fetchError?.name || ""} ${fetchError?.message || ""}`);
    const error = new Error(fetchError?.name === "AbortError"
      ? `The OCR service did not answer within ${Math.round(timeoutMs / 1000)} seconds.`
      : "The OCR service could not be reached.");
    error.statusCode = 504;
    throw error;
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok) {
    const body = await response.text();
    let message = body;
    try {
      const payload = JSON.parse(body);
      message = payload?.error?.message || body;
    } catch {
      // Some upstream error responses are not JSON.
    }
    if (response.status === 404 || /\bmodels?\b.{0,100}\bnot found\b|\bmodel\b.{0,100}\bdoes not exist\b/i.test(message)) {
      const error = new Error(`Gemini model "${model}" was not found or is unavailable. Set GEMINI_MODEL to an available model.`);
      error.statusCode = 502;
      error.code = "GEMINI_MODEL_NOT_FOUND";
      throw error;
    }
    logger.error?.(`OCR Gemini HTTP ${response.status}: ${String(message).slice(0, 300)}`);
    const error = new Error("The OCR service could not read that PDF.");
    error.statusCode = 502;
    // Why, in one word and without the service's own text: the page then reads the PDF itself.
    error.reason = response.status === 429 ? "quota" : /api key|permission|unauthori[sz]ed|credential/i.test(message) || [401, 403].includes(response.status) ? "key" : response.status >= 500 ? "busy" : `http_${response.status}`;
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

export function createUploadHandler({
  fetchImpl = globalThis.fetch,
  env = process.env,
  dictionary,
  logger = console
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
    let raw;
    if (Buffer.isBuffer(req.body)) {
      raw = req.body;
    } else if (typeof req.on === "function" && req.readable !== false && (req.body === undefined || req.body === null || typeof req.body === "object")) {
      const chunks = [];
      let size = 0;
      try {
        for await (const chunk of req) {
          size += chunk.length;
          if (size > MAX_BODY_BYTES + 1024) break;
          chunks.push(Buffer.from(chunk));
        }
      } catch {
        chunks.length = 0;
      }
      raw = Buffer.concat(chunks);
    } else {
      raw = Buffer.from(req.body || "");
    }
    if (raw.length > MAX_BODY_BYTES) {
      res.status(413).json({ error: "The upload is larger than 4.5 MB." });
      return;
    }
    // Text the browser has read itself: only its topics are wanted.
    if (/application\/json/i.test(req.headers?.["content-type"] || "")) {
      let text = "";
      try { text = JSON.parse(raw.toString("utf8")).text; } catch { /* answered below */ }
      if (typeof text !== "string" || !text.trim()) { res.status(400).json({ error: "No text was sent." }); return; }
      res.status(200).json({ search_terms: termsInText(text.slice(0, 60_000)) });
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
    const model = readGeminiModel(env);
    let ocrOutput;
    try {
      try {
        ocrOutput = await callGemini({ pdf: file.body, prompt, apiKey, fetchImpl, model, logger });
      } catch (error) {
        // Over its limit or busy: the lighter model has a limit of its own. Nothing else is worth a second try.
        if (error.reason !== "quota" && error.reason !== "busy") throw error;
        logger.warn?.(`OCR model ${model}: ${error.reason}; trying ${FALLBACK_GEMINI_MODEL}`);
        try { ocrOutput = await callGemini({ pdf: file.body, prompt, apiKey, fetchImpl, model: FALLBACK_GEMINI_MODEL, logger }); }
        catch { throw error; }
      }
    } catch (error) {
      if (error.code === "GEMINI_MODEL_NOT_FOUND") {
        logger.error?.(error.message);
        res.status(502).json({ error: error.message });
        return;
      }
      res.status(error.statusCode || 502).json({
        error: error.statusCode ? error.message : "The OCR service could not read that PDF.",
        ...(error.reason ? { reason: error.reason } : {})
      });
      return;
    }

    const { transcript, searchTerms } = parseOcrOutput(ocrOutput);
    let sanskrit;
    try {
      sanskrit = dictionary === undefined
        ? await analyseSanskritWithVidyut(transcript, { env })
        : analyseSanskrit(transcript, dictionary);
    } catch (error) {
      logger.error?.(`Sanskrit checker failed, continuing without it: ${error.message}`);
      try {
        sanskrit = dictionary === undefined
          ? await analyseSanskritWithVidyut("", { env })
          : analyseSanskrit("", dictionary);
      } catch {
        sanskrit = null;
      }
    }

    res.status(200).json({
      template_id: templateId || null,
      transcript,
      search_terms: searchTerms,
      sanskrit,
      note: `OCR text is the model's transcript. ${sanskrit.note}`
    });
  };
}

export default createUploadHandler();

export const config = { api: { bodyParser: false } };

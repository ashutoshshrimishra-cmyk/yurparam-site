// POST /api/render_verse: a working English rendering of ONE classical verse.
//
// Why this is an endpoint and not a local script. The SambaNova key sits in this project's environment on Vercel and
// nowhere else, and it must stay there: nobody should have to paste it anywhere, and this repository must never hold
// it. So the model call happens here, where the key already is, and the tool that fills rag/verse_renderings.json
// calls this route per verse. The key never leaves the deployment; the rendering comes back as text.
//
// What this route is NOT allowed to become: a general way to put a prompt through somebody else's paid account.
// Three things stop that.
//   1. It refuses unless RENDER_VERSE_TOKEN is set, and then refuses any caller without that exact token. With no
//      token configured the route is closed, not open -- the safe direction to fail in.
//   2. It accepts only verse-shaped input: Devanagari, or Latin carrying the diacritics of IAST transliteration.
//      An English sentence is refused, so the route cannot carry an instruction of someone's choosing.
//   3. It asks for one verse at a time, and caps what it will read and return.
//
// The rendering is a model's working gloss. It is labelled as that wherever it is shown, never as a scholar's
// translation, and the prompt forbids naming any chapter or verse number -- the fabricated citation
// ("Charaka Chikitsasthana 15.10-11" for a verse that was Suśruta Sūtrasthāna 21) came from exactly that.

import { timingSafeEqual } from "node:crypto";

const MAX_VERSE_CHARS = 1200;
const MAX_RENDERING_CHARS = 700;
const DEVANAGARI = /[\u0900-\u097F]/;
const IAST_MARK = /[āīūṛṝḷḹṃḥśṣṭḍṇñṅ]/i;
// A number beside a word, or a chapter-and-verse pair: the shapes a made-up citation takes.
const CITATION = /\b\d+\s*[.:]\s*\d+|\b(chapter|adhyaya|adhyāya|sutra|sūtra|sthana|sthāna|samhita|saṃhitā|verse|shloka|śloka)\b\s*\d|\b\d+\s*[-–]\s*\d+\b/i;
const REFUSAL = /\b(i (cannot|can't|am unable)|as an ai|i do not have|sorry)\b/i;

export function looksLikeVerse(text) {
  const verse = String(text || "").trim();
  if (!verse || verse.length > MAX_VERSE_CHARS) return false;
  return DEVANAGARI.test(verse) || IAST_MARK.test(verse);
}

export function renderPrompt(verse) {
  return [
    "You are helping a research tool read one verse of a classical Ayurvedic text.",
    "Give a plain working English rendering of the verse below, in one or two sentences.",
    "Rules you must follow:",
    "- Render only what the verse says. Add no explanation, no commentary, no advice.",
    "- Name no text, chapter, verse or number anywhere in your answer, not even the one you were given.",
    "- Do not say what the verse is from, and do not number anything.",
    "- Give no treatment, dose or remedy as instruction to a reader.",
    "- Answer with the rendering alone, nothing before or after it.",
    "",
    "Verse:",
    String(verse).trim(),
  ].join("\n");
}

/** Whether a rendering may be stored. Returns the reason it may not, or "" when it may. */
export function checkRendering(text) {
  const english = String(text || "").trim();
  if (!english) return "the model returned nothing";
  if (english.length > MAX_RENDERING_CHARS) return "the rendering is too long to be one verse";
  if (CITATION.test(english)) return "the rendering names a chapter or verse number, which it must never do";
  if (REFUSAL.test(english)) return "the model refused or spoke about itself instead of rendering";
  if (DEVANAGARI.test(english)) return "the rendering came back in Devanagari, not English";
  return "";
}

function sameToken(given, wanted) {
  const a = Buffer.from(String(given || ""), "utf8");
  const b = Buffer.from(String(wanted || ""), "utf8");
  if (!a.length || a.length !== b.length) return false;
  return timingSafeEqual(a, b);
}

function readBody(req) {
  let payload = req.body;
  if (Buffer.isBuffer(payload)) payload = payload.toString("utf8");
  if (typeof payload === "string") {
    try { payload = JSON.parse(payload); } catch { return null; }
  }
  return payload && typeof payload === "object" ? payload : null;
}

export function createRenderVerseHandler({ fetchImpl = globalThis.fetch, env = process.env, logger = console } = {}) {
  return async function handler(req, res) {
    if (req.method !== "POST") {
      res.setHeader?.("Allow", "POST");
      res.status(405).json({ error: "Method not allowed" });
      return;
    }
    const wanted = String(env.RENDER_VERSE_TOKEN || "").trim();
    if (!wanted) {
      // Closed until someone sets the token. Never open to everyone by default.
      res.status(503).json({ error: "This route is not configured on this deployment." });
      return;
    }
    const given = req.headers?.["x-render-token"] ?? req.headers?.["X-Render-Token"];
    if (!sameToken(Array.isArray(given) ? given[0] : given, wanted)) {
      res.status(401).json({ error: "A valid x-render-token header is required." });
      return;
    }
    const key = String(env.SAMBANOVA_API_KEY || "").trim();
    if (!key) {
      res.status(503).json({ error: "No model key is set on this deployment." });
      return;
    }
    const body = readBody(req);
    if (!body) {
      res.status(400).json({ error: "Request body must be a JSON object." });
      return;
    }
    const verse = String(body.verse || "").trim();
    if (!looksLikeVerse(verse)) {
      res.status(400).json({
        error: "A single classical verse is required, in Devanagari or in IAST transliteration.",
      });
      return;
    }
    const model = String(env.SAMBANOVA_MODEL || "Meta-Llama-3.3-70B-Instruct").trim();
    try {
      const response = await fetchImpl("https://api.sambanova.ai/v1/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
        body: JSON.stringify({
          model,
          messages: [{ role: "user", content: renderPrompt(verse) }],
          temperature: 0.1,
          max_tokens: 320,
        }),
        signal: AbortSignal.timeout(45000),
      });
      if (response.status === 429) {
        // The daily allowance is spent. The caller stops rather than hammering it.
        res.status(429).json({ error: "The model's allowance for today is spent.", spent: true });
        return;
      }
      if (!response.ok) {
        logger.error?.(`SambaNova answered HTTP ${response.status}`);
        res.status(502).json({ error: `The model service answered HTTP ${response.status}.` });
        return;
      }
      const data = await response.json();
      const english = String(data?.choices?.[0]?.message?.content || "").trim();
      const problem = checkRendering(english);
      if (problem) {
        res.status(422).json({ error: problem, rejected: true });
        return;
      }
      res.status(200).json({
        english,
        model,
        made: new Date().toISOString(),
        note: "A model's working rendering, not a scholar's translation.",
      });
    } catch (error) {
      logger.error?.("Verse rendering failed:", error?.message ?? String(error));
      res.status(502).json({ error: "The model service did not answer." });
    }
  };
}

export default createRenderVerseHandler();

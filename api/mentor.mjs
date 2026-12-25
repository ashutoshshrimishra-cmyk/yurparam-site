// POST /api/mentor: the research mentor. The page searches once (/api/chat), then asks for one step at a time, so every
// step gets a whole request for AyurParam (Vercel stops a function at 60 s). Each step uses only the verses and studies
// that the page shows, numbered as the page numbers them: studies first ([1]..[s]), then verses ([s+1]..).
//
// Steps: concept (Step 1), gaps (Step 3), connections (Step 4), topics (Step 5), roadmap (Step 6), verdict (Step 7) and
// explain (Step 8, a pasted text or an earlier answer in simple Hindi). Steps 2 (existing research) and the verse list are
// built on the page from the records themselves, so they never depend on the model.
//
// What the model writes is cleaned: loops and repeats are cut, and a sentence that names a paper id, a DOI, a web
// address, a percentage or a verse that is not in the list is dropped, so nothing invented reaches the reader.
import { BRAIN_PREFIX, callModelMessage, defaultConnectGradio, readRagConfig, SUMMARY_MODEL_TIMEOUT_MS } from "./chat.mjs";

const MAX_BODY = 64_000;
const MAX_TOPIC = 600;
const MAX_CONTEXT = 3000;
export const STEPS = ["concept", "gaps", "connections", "topics", "roadmap", "verdict", "explain"];

const str = (value, max) => (typeof value === "string" ? value.replace(/\s+/g, " ").trim().slice(0, max) : "");
const int = (value) => (Number.isInteger(value) ? value : null);
const switchOn = (env, name) => /^(1|true|on|yes)$/i.test(String(env[name] || "").trim());

// The kind of a study, from its title and metadata: what the reader must not confuse.
export function studyKind(item) {
  const title = String(item?.title || "").toLowerCase();
  const type = String(item?.study_type || "").toLowerCase();
  if (/protocol/.test(title) || type === "protocol") return "protocol";
  if (/editorial|commentary|perspective|opinion|letter/.test(title) || /editorial|comment|letter/.test(type)) return "editorial";
  if (/systematic review|meta-analys|scoping review/.test(title) || /systematic|meta/.test(type)) return "systematic review";
  if (/review|roadmap|overview/.test(title) || type === "review") return "review";
  if (/randomi[sz]ed|controlled trial|\brct\b/.test(title) || /rct|randomized/.test(type)) return "randomised trial";
  if (/trial|clinical study|pilot|feasibility/.test(title) || /trial|clinical/.test(type)) return "clinical study";
  if (/case report|case series/.test(title) || /case/.test(type)) return "case report";
  if (/\brats?\b|\bmice\b|in vitro|in vivo|animal/.test(title)) return "laboratory study";
  return "study";
}

export function mentorInput(body) {
  let payload = body;
  if (Buffer.isBuffer(payload)) payload = payload.toString("utf8");
  if (typeof payload === "string") {
    if (payload.length > MAX_BODY) throw Object.assign(new Error("Request body is too large"), { statusCode: 413 });
    try { payload = JSON.parse(payload); } catch { throw Object.assign(new Error("Request body must be valid JSON"), { statusCode: 400 }); }
  }
  if (!payload || typeof payload !== "object") throw Object.assign(new Error("Request body must be a JSON object"), { statusCode: 400 });
  const topic = str(payload.topic, MAX_TOPIC);
  const step = STEPS.includes(payload.step) ? payload.step : "";
  if (!topic || !step) throw Object.assign(new Error("A topic and a known step are required"), { statusCode: 400 });
  const research = payload.research && typeof payload.research === "object" ? payload.research : {};
  const studies = (Array.isArray(research.sources) ? research.sources : []).slice(0, 8).filter((x) => x && typeof x === "object")
    .map((x) => ({ title: str(x.title, 300), journal: str(x.journal, 120), year: int(x.year), study_type: str(x.study_type, 40), abstract: str(x.abstract, 600) }));
  const verses = (Array.isArray(research.classical_refs) ? research.classical_refs : []).slice(0, 6).filter((x) => x && typeof x === "object")
    .map((x) => ({ work: str(x.work, 120), reference: str(x.reference, 120), text: str(x.text, 700) }));
  const findings = (Array.isArray(research.findings) ? research.findings : []).slice(0, 12)
    .filter((x) => x && typeof x.text === "string" && Number.isInteger(x.source)).map((x) => ({ source: x.source, text: str(x.text, 500) }));
  return { topic, step, studies, verses, findings, context: str(payload.context, MAX_CONTEXT) };
}

// The numbered list the model reads: studies first, then verses, numbered exactly as the page shows them.
export function sourceList({ studies, verses }) {
  const lines = [];
  studies.forEach((s, i) => {
    lines.push(`[${i + 1}] STUDY (${studyKind(s)}): ${s.title}${s.journal ? `. ${s.journal}` : ""}${s.year ? `, ${s.year}` : ""}.${s.abstract ? ` Abstract: ${s.abstract}` : ""}`);
  });
  verses.forEach((v, i) => {
    lines.push(`[${studies.length + i + 1}] VERSE: ${[v.work, v.reference].filter(Boolean).join(", ")}: ${v.text}`);
  });
  return lines.join("\n");
}

export function evidenceFacts({ studies, verses }) {
  const kinds = studies.map(studyKind);
  const count = (k) => kinds.filter((x) => x === k).length;
  const years = studies.map((s) => s.year).filter(Boolean);
  return `Found by the search: ${verses.length} classical verse(s); ${studies.length} modern record(s): ` +
    `${count("randomised trial")} randomised trial(s), ${count("clinical study")} other clinical study(ies), ${count("laboratory study")} laboratory study(ies), ` +
    `${count("systematic review") + count("review")} review(s), ${count("protocol")} protocol(s) with no results yet, ${count("editorial")} editorial(s)` +
    `${years.length ? `; newest ${Math.max(...years)}` : ""}. This is only what one search found, not the whole literature.`;
}

const RULES = `नियम / Rules:
- केवल नीचे दिए गए स्रोतों [n] का उपयोग करो। हर तथ्य के बाद [n] लगाओ। Only use the numbered sources; put [n] after each fact.
- कोई paper, author, DOI, PMID, श्लोक, आँकड़ा या प्रतिशत मत बनाओ। Never invent a paper, verse, number or statistic.
- Protocol का मतलब है अभी नतीजे नहीं हैं; उसे सिद्ध प्रमाण मत कहो। A protocol has no results yet.
- परंपरागत आयुर्वेदिक व्याख्या को प्रयोग से सिद्ध तंत्र (mechanism) मत कहो।
- अगर स्रोत काफ़ी नहीं हैं तो साफ़ कहो। If the sources are not enough, say so.
- सरल हिंदी में लिखो, ज़रूरी वैज्ञानिक शब्द English में रहने दो। कोई वाक्य मत दोहराओ।`;

const ASK = {
  concept: "STEP 1. Explain this Ayurvedic concept and why it matters in classical Ayurveda, in at most 6 short sentences. Explain each difficult Sanskrit term in simple Hindi with one everyday example. Cite the VERSE numbers you use.",
  gaps: "STEP 3. Give exactly 3 research gaps, as 'Gap 1:', 'Gap 2:', 'Gap 3:'. For each, in 4 short parts: Known: what the sources already show [n]. Not studied: what is missing. Why: why the gap exists (for example only protocols, small samples, no validated tool). Study: what a new researcher could test with technology available today. A gap is not 'unexplored' just because one paper was found; prefer gaps where an important question is unsolved and earlier work has a clear limitation.",
  connections: "STEP 4. Connect the topic with modern science (immunology, microbiome, metabolomics, neuroscience, genetics, clinical medicine or AI) only where there is a defensible basis. Write three parts: 'A. Classical:' what the verses describe [n]. 'B. Hypothesis:' a modern scientific hypothesis, clearly called a hypothesis. 'C. Supported:' only findings a STUDY in the list actually reports [n]; if none, write 'C. Supported: none of the studies found tests this yet.'",
  topics: "STEP 5. Suggest exactly 3 specific, testable PhD topics, as 'Topic 1:', 'Topic 2:', 'Topic 3:'. For each, in short parts: Title. Problem: the exact research question. Gap: what earlier work [n] left open. New: what is genuinely new. Method: study design. Challenge: one main limitation. No generic topics.",
  roadmap: "STEP 6. For the most promising topic in the earlier answer, give a short roadmap as numbered points 1 to 12: literature review, gap, hypothesis, objectives, study design, population or lab model, data collection, instruments and technology, statistics, ethics and safety, expected results and limits, publication plan. Mark any duration or cost as an estimate.",
  verdict: "STEP 7. Judge whether the topic is worth pursuing for a PhD on: novelty, strength of existing evidence, importance, feasibility, data and technology, practical relevance, publication potential, time, cost and ethics. Start with exactly one word: GO, REVISE or NO-GO. Then give 3 to 5 reasons with [n]. Do not be positive just to encourage.",
  explain: "STEP 8. Explain the text below like a research supervisor, in simple Hindi with English science terms: break long sentences into small parts, explain each hard term with a practical example, say why it matters for Ayurveda research and how the reader can use it, and point out any misunderstanding."
};

export function mentorMessage(input) {
  const sources = sourceList(input);
  const parts = [
    `${BRAIN_PREFIX}, एक PhD स्तर के आयुर्वेद research mentor। You are a careful PhD-level Ayurveda research mentor.`,
    RULES,
    `TOPIC: ${input.topic}`,
    ["gaps", "topics", "verdict", "roadmap"].includes(input.step) ? evidenceFacts(input) : "",
    input.context ? `EARLIER ANSWER OR TEXT FROM THE READER:\n${input.context}` : "",
    sources ? `SOURCES:\n${sources}` : "SOURCES: none were found by the search. Say so, and only explain general concepts; give no references.",
    ASK[input.step]
  ];
  return parts.filter(Boolean).join("\n\n");
}

// Clean the model's text for one step. Lines that start a part ("Gap 2:", "Topic 1:", "A. Classical:", "3.") begin a new
// line on the page. Invented-looking references are dropped with their sentence.
export function tidyMentorText(raw, input) {
  let flat = String(raw ?? "").replace(/\r/g, "").replace(/[ \t]+/g, " ").trim();
  if (!flat) return "";
  const junk = flat.search(/\s0{5,}(?:\s|$)|\b\d{1,2}:\d{2}:\d{2}\.\d/);
  if (junk > 0) flat = flat.slice(0, junk).trim();
  const loop = flat.match(/(^|[\s,;:(])((?:[\p{L}\p{M}\d'-]+\s*){1,4}?)(?:[\s,;]+\2){2,}/u);
  if (loop) flat = flat.slice(0, loop.index).replace(/[\s,;:(]+$/, "");
  const known = new Set(input.verses.map((v) => String(v.reference || "").toLowerCase().replace(/\s+/g, "")));
  const verseRef = /\b(?:Ca|Su|AH|Ah|A\.?\s?H)\.?\s?(?:Sū|Su|Ni|Vi|Śā|Sa|In|Ci|Ka|Si|U|Utt)\.?\s?\d+[.:]\d+/g;
  const total = input.studies.length + input.verses.length;
  // A verse reference keeps its dots out of the sentence split; one that is not in the list marks its sentence.
  flat = flat.replace(verseRef, (ref) => (known.has(ref.toLowerCase().replace(/\s+/g, "")) ? ref.replace(/\./g, "\u2024") : "\u2063BADREF\u2063"));
  const sentences = flat.split(/(?<=[.!?।])\s+|\n+/).map((s) => s.trim()).filter(Boolean);
  const kept = [];
  const seen = new Set();
  const LABEL = /^(Gap \d+:|Topic \d+:|Step \d+:|[ABC]\. (?:Classical|Hypothesis|Supported):)/;
  for (let sentence of sentences) {
    const bad = /\bPMID\b|\bdoi\b|10\.\d{4,9}\/|https?:\/\/|www\.|\d\s?%|\bp\s?[<=]\s?0?\.\d/i.test(sentence) || sentence.includes("\u2063BADREF\u2063");
    if (bad) {
      const label = sentence.match(LABEL);   // the part keeps its heading even when its first sentence goes
      if (label) kept.push(label[1]);
      continue;
    }
    if (/\bPMID\b|\bdoi\b|10\.\d{4,9}\/|https?:\/\/|www\.|\d\s?%|\bp\s?[<=]\s?0?\.\d/i.test(sentence)) continue;
    if (sentence.includes("\u2063BADREF\u2063")) continue;
    sentence = sentence.replace(/\u2024/g, ".");
    // A citation number with no source behind it is removed.
    sentence = sentence.replace(/\s*\[(\d+)\]/g, (all, n) => (Number(n) >= 1 && Number(n) <= total ? all : ""));
    const key = sentence.toLowerCase().replace(/\[\d+\]/g, "").replace(/[^a-z0-9\u0900-\u097f]+/g, " ").trim();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    kept.push(sentence);
    if (kept.length >= 30) break;
  }
  let out = kept.join(" ")
    .replace(/\s*\b(Gap \d+:|Topic \d+:|Step \d+:|[ABC]\. (?:Classical|Hypothesis|Supported):)/g, "\n$1")
    .replace(/\s+(?=(?:1[0-2]|[1-9])\.\s+[A-Z\u0900-\u097f])/g, "\n")
    .trim();
  if (out.length > 3500) out = `${out.slice(0, 3497).replace(/\s+\S*$/, "")}...`;
  if (input.step === "verdict") {
    const word = (out.match(/\b(NO-GO|GO|REVISE)\b/) || [])[1];
    if (!word) return "";
    out = out.replace(/^[\s\S]*?\b(NO-GO|GO|REVISE)\b[:.\s-]*/, "");
    return `${word}\n${out}`.trim();
  }
  if (input.step === "connections" && !/C\. Supported:/.test(out)) out = `${out}\nC. Supported: none of the studies found tests this yet.`.trim();
  return out;
}

export function createMentorHandler({ env = process.env, logger = console, connectGradio = defaultConnectGradio } = {}) {
  return async function handler(req, res) {
    if (req.method !== "POST") {
      res.setHeader?.("Allow", "POST");
      res.status(405).json({ error: "Method not allowed" });
      return;
    }
    let input;
    try {
      input = mentorInput(req.body);
    } catch (error) {
      res.status(error.statusCode || 400).json({ error: error.message });
      return;
    }
    try {
      readRagConfig(env);
    } catch (error) {
      logger.error("AyurParam research proxy is misconfigured:", error.message);
    }
    if (!switchOn(env, "AYURPARAM_MODEL_WRITES_ANSWER")) {
      res.status(200).json({ step: input.step, model_status: "off" });
      return;
    }
    const raw = Number(String(env.AYURPARAM_MODEL_TIMEOUT_MS || "").trim());
    const timeoutMs = Number.isInteger(raw) && raw >= 5000 ? Math.min(raw, 55_000) : SUMMARY_MODEL_TIMEOUT_MS;
    try {
      const written = await callModelMessage(mentorMessage(input), env, connectGradio, timeoutMs);
      const text = tidyMentorText(written, input);
      res.setHeader?.("Cache-Control", "no-store");
      res.status(200).json(text ? { step: input.step, model_status: "working", text } : { step: input.step, model_status: "not_working" });
    } catch (error) {
      logger.warn?.(`Research mentor step ${input.step} failed: ${error?.message || error}`);
      res.status(200).json({ step: input.step, model_status: "not_working" });
    }
  };
}

export default createMentorHandler();

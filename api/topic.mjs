// Helpers for the chat answer: keep only studies on the question's topic, a short plain fallback answer when the model
// is busy, the reader's prakriti and age group, and what to show when nothing is found.

import { englishTokens } from "./lanes.mjs";

// English words that mean the same topic. A study is kept when its title has the question's word or one of these.
const SAME_TOPIC = {
  sleep: ["sleep", "insomnia", "nidra", "nidrā"],
  insomnia: ["sleep", "insomnia", "nidra", "nidrā"],
  stress: ["stress", "anxiety", "cortisol"],
  anxiety: ["stress", "anxiety"],
  digestion: ["digest", "gastro", "bowel", "gut", "dyspeps"],
  routine: ["routine", "dinacharya", "lifestyle"],
  diet: ["diet", "food", "nutrition"],
  memory: ["memory", "cognit"],
  immunity: ["immun"],
  skin: ["skin", "dermat"],
  diabetes: ["diabet", "glyc", "glucose"],
  obesity: ["obes", "weight"],
  hair: ["hair", "alopecia"],
  joint: ["joint", "arthrit"],
  arthritis: ["arthrit", "joint"]
};

// Words that ask a question but do not name its topic.
const NOT_TOPIC = new Set(["ayurveda", "ayurvedic", "say", "says", "tell", "about", "good", "best", "according", "explain",
  "meaning", "mean", "means", "help", "helps", "way", "ways", "tips", "benefit", "benefits", "use", "uses", "role"]);

const stem = (word) => (word.length > 6 ? word.slice(0, 6) : word);

export function topicStems(question) {
  const out = new Set();
  for (const word of englishTokens(question)) {
    if (NOT_TOPIC.has(word)) continue;
    out.add(stem(word));
    for (const [key, words] of Object.entries(SAME_TOPIC)) {
      if (word.startsWith(key) || key.startsWith(word)) words.forEach((w) => out.add(stem(w)));
    }
  }
  return [...out];
}

// Drops studies whose title has none of the question's topic words, and the findings quoted from them. Classical passages
// are not touched (their search is already by term). Returns the new result with `search_stats`.
export function keepOnTopicStudies(question, result) {
  const sources = Array.isArray(result.sources) ? result.sources : [];
  const classical = Array.isArray(result.classical_refs) ? result.classical_refs : [];
  const stems = topicStems(question);
  if (!stems.length || !sources.length) {
    return { ...result, search_stats: stats(sources.length, sources.length, classical.length) };
  }
  const onTopic = (source) => {
    const title = String(source.title || "").toLowerCase();
    return stems.some((s) => new RegExp(`(^|[^a-z])${s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(title));
  };
  const kept = sources.filter(onTopic);
  if (kept.length === sources.length) {
    return { ...result, search_stats: stats(sources.length, kept.length, classical.length) };
  }
  const keptNumbers = new Set(kept.map((s, i) => (Number.isInteger(s.number) ? s.number : i + 1)));
  const dropped = sources.length - kept.length;
  const note = `${dropped} study(ies) matched a word of the question but were about another topic, so they are not shown.`;
  return {
    ...result,
    sources: kept,
    findings: (result.findings || []).filter((f) => keptNumbers.has(f.source)),
    gaps: [...(result.gaps || []), ...(kept.length ? [] : ["No modern study on this topic was found in the index; this may be a research gap."]), note],
    search_stats: stats(sources.length, kept.length, classical.length)
  };
}

function stats(found, kept, passages) {
  return { studies_found: found, studies_shown: kept, studies_off_topic: found - kept, passages_found: passages };
}

// A short answer in plain words from what was found, for when the model is busy. No model text, nothing invented.
export function plainAnswer(result) {
  const findings = (result.findings || []).filter((f) => typeof f?.text === "string" && f.text.trim());
  const classical = (result.classical_refs || []).filter((r) => r && (r.work || r.reference));
  const works = [...new Set(classical.map((r) => r.work).filter(Boolean))].slice(0, 3);
  const lines = [];
  if (classical.length) lines.push(`Classical texts: ${classical.length} passage(s) found${works.length ? ` in ${works.join(", ")}` : ""}. Read them below.`);
  if (findings.length) {
    const first = findings[0].text.trim().replace(/\s+/g, " ");
    lines.push(`Modern research, in short: ${first.length > 220 ? `${first.slice(0, 217)}...` : first} [${findings[0].source}]`);
  } else if ((result.sources || []).length) {
    lines.push(`Modern research: ${(result.sources || []).length} study(ies) found; see the sources below.`);
  } else {
    lines.push("Modern research: no study on this topic was found.");
  }
  lines.push("Please ask again in a minute for a fuller answer written by AyurParam.");
  return lines.join("\n");
}

// The reader's prakriti and age group, from the request body's `profile` field. Only known values are kept.
const PRAKRITI = new Set(["vata", "pitta", "kapha", "vata-pitta", "pitta-kapha", "vata-kapha"]);
const AGE = new Set(["child", "teen", "adult", "older"]);
export function extractProfile(body) {
  let payload = body;
  if (Buffer.isBuffer(payload)) payload = payload.toString("utf8");
  if (typeof payload === "string") {
    try { payload = JSON.parse(payload); } catch { return null; }
  }
  const p = payload && typeof payload === "object" ? payload.profile : null;
  if (!p || typeof p !== "object") return null;
  const prakriti = typeof p.prakriti === "string" && PRAKRITI.has(p.prakriti.toLowerCase()) ? p.prakriti.toLowerCase() : null;
  const age = typeof p.age === "string" && AGE.has(p.age.toLowerCase()) ? p.age.toLowerCase() : null;
  return prakriti || age ? { prakriti, age } : null;
}

const AGE_WORDS = { child: "a child", teen: "a teenager", adult: "an adult", older: "an older adult (60+)" };
// Added to the question sent to the model only (not to the search). General lifestyle guidance only.
export function withProfile(question, profile) {
  if (!profile) return question;
  const who = [profile.prakriti ? `${profile.prakriti} prakriti` : "", profile.age ? AGE_WORDS[profile.age] : ""].filter(Boolean).join(", ");
  return `${question}\n\n(The reader is ${who}. Explain in simple words and point out which general daily-routine and lifestyle points suit them, using only the sources. No medicines, doses or diagnosis.)`;
}

// For a one-word greeting such as "namaste": search the word itself, and ask the model to explain it in plain words.
export function greetingQuestion(question) {
  const word = question.trim().replace(/[.!?।]+$/g, "").trim();
  return `What is the meaning of "${word}", and how is it connected to Ayurveda and daily life (dinacharya)? Explain in simple words.`;
}

export const GREETING_LINE = "Namaste! Here is what I found about your word:";

export const SUGGESTED_QUESTIONS = [
  "What does Ayurveda say about nidra (sleep)?",
  "What is Dinacharya?",
  "How does Ayurveda describe good digestion (agni)?"
];

// The model is asked to explain a term when nothing was retrieved. The text is labelled as not checked against sources.
export function explainQuestion(question) {
  return `${question}\n\nNo source passage was found. Explain the main Ayurveda term in this question in 3 to 4 simple sentences, say that this is general background, and suggest one related question to ask. No medicines, doses or diagnosis.`;
}

export const EXPLAIN_LABEL = "Written by AyurParam as general background; no source was found for this question, so it is not checked against sources. Not medical advice.";

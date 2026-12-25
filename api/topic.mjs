// Helpers for the chat answer: keep only studies on the question's topic, a short plain fallback answer when the model
// is busy, the reader's prakriti and age group, and what to show when nothing is found.

import { HINGLISH_FILLER, englishTokens } from "./lanes.mjs";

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
  joint: ["joint", "arthrit", "osteoarth", "rheumat"],
  arthritis: ["arthrit", "joint", "rheumat"],
  // Herbs: the plant's Latin name is what study titles use.
  ashwagandha: ["ashwagandha", "withania"],
  aswagandha: ["ashwagandha", "withania"],
  turmeric: ["turmeric", "curcum"],
  haldi: ["turmeric", "curcum"],
  curcumin: ["curcum", "turmeric"],
  tulsi: ["tulsi", "ocimum", "basil"],
  brahmi: ["brahmi", "bacopa"],
  guduchi: ["guduchi", "tinospora"],
  giloy: ["guduchi", "tinospora", "giloy"],
  neem: ["neem", "azadirachta"],
  amla: ["amla", "emblica", "phyllanthus"],
  ginger: ["ginger", "zingiber"],
  adrak: ["ginger", "zingiber"],
  shatavari: ["shatavari", "asparagus"],
  triphala: ["triphala"],
  agni: ["digest", "gastro", "agni"],
  nind: ["sleep", "insomnia"],
  ghee: ["ghee", "clarif", "ghrita", "ghrta"],
  honey: ["honey"],
  shahad: ["honey"],
  garlic: ["garlic", "allium"],
  lahsun: ["garlic", "allium"],
  meditation: ["medita", "mindful"],
  dhyan: ["medita", "mindful"],
  yoga: ["yoga"],
  fever: ["fever", "pyrex"],
  bukhar: ["fever"],
  cough: ["cough"],
  khansi: ["cough"],
  constipation: ["constip", "bowel"],
  kabz: ["constip", "bowel"],
  methi: ["fenugr", "trigon"],
  fenugreek: ["fenugr", "trigon"],
  dincharya: ["routine", "lifestyle", "dinach"],
  dinacharya: ["routine", "lifestyle", "dinach"],
  neend: ["sleep", "insomnia"]
};

// Words that ask a question but do not name its topic.
const NOT_TOPIC = new Set(["ayurveda", "ayurvedic", "say", "says", "tell", "about", "good", "best", "according", "explain",
  "meaning", "mean", "means", "help", "helps", "way", "ways", "tips", "benefit", "benefits", "use", "uses", "role",
  // Hinglish question words ("Ashwagandha ke kya fayde hain?")
  "kya", "hai", "hain", "hota", "hote", "hoti", "fayde", "faayde", "fayda", "faida", "labh", "laabh", "nuksan", "nuksaan",
  "kaise", "kaisa", "kaisi", "kab", "kyon", "kyun", "kyu", "batao", "bataiye", "bare", "baare", "mein", "aur", "liye", "kuch",
  "koi", "karta", "karte", "karne", "sakte", "chahiye", "wala", "wale", "ayurved", "pain", "problem", "problems"]);

const stem = (word) => (word.length > 6 ? word.slice(0, 6) : word);

export function topicStems(question) {
  const out = new Set();
  for (const word of englishTokens(question)) {
    if (NOT_TOPIC.has(word) || HINGLISH_FILLER.has(word)) continue;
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
  if (!stems.length || !sources.length) return result;
  const onTopic = (source) => {
    const title = String(source.title || "").toLowerCase();
    return stems.some((s) => new RegExp(`(^|[^a-z])${s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(title));
  };
  const kept = sources.filter(onTopic);
  if (kept.length === sources.length) return result;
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

// Plain words for common terms in the classical verses. Matched on the verse text with accents removed, at the start of a
// word (Sanskrit words take endings and join into compounds, so "ghṛtena" and "aśvagandhāghṛtam" both count as ghee).
// This only says which ideas the verses name; it is not a translation.
const VERSE_TERMS = [
  [/asvagandh/, "ashwagandha (aśvagandhā)"],
  [/(^|[^a-z])haridr/, "turmeric (haridrā)"],
  [/(^|[^a-z])rasayan/, "rejuvenation (rasāyana)"],
  [/ghrt/, "ghee (ghṛta)"],
  [/(^|[^a-z])sarpi/, "ghee (sarpis)"],
  [/(^|[^a-z])tail/, "oil (taila)"],
  [/(^|[^a-z])ksir/, "milk (kṣīra)"],
  [/(^|[^a-z])paya[sh]/, "milk (payas)"],
  [/(^|[^a-z])madhu(?!r)/, "honey (madhu)"],
  [/(^|[^a-z])curn/, "powder (cūrṇa)"],
  [/(^|[^a-z])kalk/, "paste (kalka)"],
  [/(^|[^a-z])kvath/, "decoction (kvātha)"],
  [/(^|[^a-z])nidr/, "sleep (nidrā)"],
  [/(^|[^a-z])svapn/, "sleep (svapna)"],
  [/(^|[^a-z])agni|agneh|analam?(?![a-z])|jatharagn/, "digestive fire (agni)"],
  [/(^|[^a-z])pacan/, "digestion (pācana)"],
  [/(^|[^a-z])ajirn/, "indigestion (ajīrṇa)"],
  [/(^|[^a-z])grahan/, "digestive disorder (grahaṇī)"],
  [/(^|[^a-z])ahar/, "food (āhāra)"],
  [/(^|[^a-z])pathy/, "suitable diet (pathya)"],
  [/(^|[^a-z])bal(a|y)/, "strength (bala)"],
  [/(^|[^a-z])vrsy/, "vitality (vṛṣya)"],
  [/(^|[^a-z])mams/, "meat or muscle (māṃsa)"],
  [/(^|[^a-z])medh/, "intellect and memory (medhā)"],
  [/(^|[^a-z])smrt/, "memory (smṛti)"],
  [/(^|[^a-z])ayu[sh]/, "long life (āyus)"],
  [/(^|[^a-z])jar(a|ah|am)(?![a-z])/, "old age (jarā)"],
  [/(^|[^a-z])oja/, "vital strength (ojas)"],
  [/(^|[^a-z])vat(a|ah|am|asya|aja|aharam)(?![a-z])/, "vāta"],
  [/(^|[^a-z])pitt/, "pitta"],
  [/(^|[^a-z])(kaph|slesm)/, "kapha"],
  [/(^|[^a-z])sandhi/, "joints (sandhi)"],
  [/(^|[^a-z])(sotha|sopha)/, "swelling (śotha)"],
  [/(^|[^a-z])sul(a|am|ah)(?![a-z])|vedan/, "pain (śūla)"],
  [/(^|[^a-z])jvar/, "fever (jvara)"],
  [/(^|[^a-z])kas(a|ah|am)(?![a-z])/, "cough (kāsa)"],
  [/(^|[^a-z])svas(a|ah|am)(?![a-z])/, "breathing trouble (śvāsa)"],
  [/(^|[^a-z])prameh/, "urinary disorders (prameha)"],
  [/(^|[^a-z])kusth/, "skin disease (kuṣṭha)"],
  [/(^|[^a-z])abhyang/, "oil massage (abhyaṅga)"],
  [/(^|[^a-z])vyayam/, "exercise (vyāyāma)"],
  [/(^|[^a-z])snan/, "bathing (snāna)"],
  [/(^|[^a-z])dinacar/, "daily routine (dinacaryā)"],
  [/(^|[^a-z])(hrd|hrday)/, "heart (hṛdaya)"],
  [/(^|[^a-z])manas/, "mind (manas)"]
];
const foldVerse = (value) => String(value || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

// The plain ideas the found verses name, most frequent first (counted once per verse), up to `max`.
export function verseTerms(classicalRefs, max = 6) {
  const counts = new Map();
  for (const ref of Array.isArray(classicalRefs) ? classicalRefs : []) {
    const text = foldVerse(ref && ref.text);
    if (!text) continue;
    const seen = new Set();
    for (const [pattern, plain] of VERSE_TERMS) {
      if (!seen.has(plain) && pattern.test(text)) { seen.add(plain); counts.set(plain, (counts.get(plain) || 0) + 1); }
    }
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, max).map(([plain]) => plain);
}

// One plain sentence about the found verses, from the words they use. "" when there are no verses.
export function verseSummary(classicalRefs) {
  const refs = (Array.isArray(classicalRefs) ? classicalRefs : []).filter((r) => r && (r.text || r.work || r.reference));
  if (!refs.length) return "";
  const works = [...new Set(refs.map((r) => r.work).filter(Boolean))].slice(0, 3);
  const where = `${refs.length} classical ${refs.length === 1 ? "verse" : "verses"}${works.length ? ` from ${works.join(", ")}` : ""}`;
  const terms = verseTerms(refs);
  if (!terms.length) return `${where} ${refs.length === 1 ? "was" : "were"} found; you can read ${refs.length === 1 ? "it" : "them"} below.`.replace(/^./, (c) => c.toUpperCase());
  return `The ${where} speak about ${terms.join(", ")}. (This list comes from the words in the verses; it is not a full translation.)`;
}

// A short answer in plain words from what was found, for when the model is busy. No model text, nothing invented.
export function plainAnswer(result) {
  const findings = (result.findings || []).filter((f) => typeof f?.text === "string" && f.text.trim());
  const lines = [];
  const verses = verseSummary(result.classical_refs);
  if (verses) lines.push(verses);
  if (findings.length) {
    const first = findings[0].text.trim().replace(/\s+/g, " ");
    lines.push(`Modern research, in short: ${first.length > 220 ? `${first.slice(0, 217)}...` : first} [${findings[0].source}]`);
  } else if ((result.sources || []).length) {
    const n = (result.sources || []).length;
    lines.push(`Modern research: ${n} ${n === 1 ? "study" : "studies"} on this topic found; see the list below.`);
  } else {
    lines.push("Modern research: no study on this topic was found.");
  }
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

export const EXPLAIN_LABEL = "General background; no source was found for this question, so it is not checked against sources. Not medical advice.";

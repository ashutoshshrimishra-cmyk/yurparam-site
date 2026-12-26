// Helpers for the chat answer: keep only studies on the question's topic, a short plain fallback answer when the model
// is busy, the reader's prakriti and age group, and what to show when nothing is found.

import { HINGLISH_FILLER, englishTokens } from "./lanes.mjs";
import { termsIn } from "./terms.mjs";

// English words that mean the same topic. A study is kept when its title has the question's word or one of these.
const SAME_TOPIC = {
  sleep: ["sleep", "insomnia", "nidra", "nidrā"],
  insomnia: ["sleep", "insomnia", "nidra", "nidrā"],
  stress: ["stress", "anxiety", "cortisol"],
  anxiety: ["stress", "anxiety"],
  digestion: ["digest", "gastro", "bowel", "gut", "dyspeps"],
  ritucharya: ["rituch", "rituca", "rutuch", "season"],
  routine: ["routine", "dinacharya", "lifestyle"],
  diet: ["diet", "food", "nutrition"],
  memory: ["memory", "cognit"],
  immunity: ["immun"],
  skin: ["skin", "dermat"],
  diabetes: ["diabet", "glyc", "glucose"],
  obesity: ["obes", "weight"],
  hair: ["hair", "alopecia"],
  joint: ["joint", "arthrit", "osteoarth", "rheumat"],
  pain: ["pain", "analges", "ache", "sciatic", "radicul", "neuralg", "migrain", "headach", "arthrit", "spondyl", "dysmenor"],
  dard: ["pain", "analges", "ache"],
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
  // Studies write dinacharya or dinacarya, or name one of its practices.
  dinacharya: ["routine", "lifestyle", "dinach", "dinacar", "abhyanga", "gandusha", "oil pulling", "tongue scraping", "tooth brushing"],
  // Brahma Muhurta: studies call it early rising, wake time or chronotype.
  muhurt: ["muhurt", "chrono", "circad", "waking", "wake", "awaken", "sunris"],
  neend: ["sleep", "insomnia"]
};

// Words that ask a question but do not name its topic.
const NOT_TOPIC = new Set(["ayurveda", "ayurvedic", "say", "says", "tell", "about", "good", "best", "according", "explain",
  "meaning", "mean", "means", "help", "helps", "way", "ways", "tips", "benefit", "benefits", "use", "uses", "role",
  // Hinglish question words ("Ashwagandha ke kya fayde hain?")
  "kya", "hai", "hain", "hota", "hote", "hoti", "fayde", "faayde", "fayda", "faida", "labh", "laabh", "nuksan", "nuksaan",
  "kaise", "kaisa", "kaisi", "kab", "kyon", "kyun", "kyu", "batao", "bataiye", "bare", "baare", "mein", "aur", "liye", "kuch",
  "koi", "karta", "karte", "karne", "sakte", "chahiye", "wala", "wale", "ayurved", "problem", "problems",
  // A count names no topic: "the three doshas" must not keep a paper whose title merely says "three".
  "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "ek", "do", "teen", "char", "paanch",
  // The kind of evidence asked for is not the topic: "Dinacharya clinical trial" must not keep every clinical trial.
  "clinical", "trial", "trials", "study", "studies", "research", "review", "reviews", "paper", "papers", "human", "humans", "daily"]);

// A stem is matched as a prefix of a word in the title, so a shorter stem matches more, never less. Cutting at six
// characters let a six-letter plural through whole: "doshas" kept its s and stopped matching the very paper it names
// ("Development of a reliable Dosha self-assessment questionnaire" was dropped as being about another topic). Sanskrit
// terms are short and often asked in the plural -- doshas, dhatus, gunas, nadis, malas -- so the ending comes off first.
// Words of four letters or fewer keep theirs, which leaves singulars like ojas and rasas alone.
const singular = (word) => (word.length > 4 && word.endsWith("s") ? word.slice(0, -1) : word);
const stem = (word) => {
  const base = singular(word);
  return base.length > 6 ? base.slice(0, 6) : base;
};

export function topicStems(question) {
  const out = new Set();
  for (const word of englishTokens(question)) {
    if (NOT_TOPIC.has(word) || HINGLISH_FILLER.has(word)) continue;
    out.add(stem(word));
    for (const [key, words] of Object.entries(SAME_TOPIC)) {
      if (word.startsWith(key) || key.startsWith(word)) words.forEach((w) => out.add(stem(w)));
    }
  }
  // Studies name the topic their own way ("arsha" is in papers on haemorrhoids).
  for (const term of termsIn(question)) [...term.names, ...term.modern].filter((w) => w.length > 2).forEach((w) => out.add(w.includes(" ") ? w : stem(w)));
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
  [/brahm[ea]? ?muhurt/, "rising at Brahma Muhurta (brāhme muhūrta)"],
  [/upastambh/, "the supports of life (upastambha)"],
  [/(^|[^a-z])brahmacar/, "disciplined living (brahmacarya)"],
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
  const refs = (Array.isArray(classicalRefs) ? classicalRefs : []).filter((r) => r && !r.chapter && (r.text || r.work || r.reference));
  if (!refs.length) return "";
  const works = [...new Set(refs.map((r) => r.work).filter(Boolean))].slice(0, 3);
  const where = `${refs.length} classical ${refs.length === 1 ? "verse" : "verses"}${works.length ? ` from ${works.join(", ")}` : ""}`;
  const terms = verseTerms(refs);
  if (!terms.length) return `${where} ${refs.length === 1 ? "was" : "were"} found; you can read ${refs.length === 1 ? "it" : "them"} below.`.replace(/^./, (c) => c.toUpperCase());
  return `The ${where} mention ${terms.join(", ")}.`;
}

// A sentence quoted from a case report ("Case 3: The patient reported that he ...") is not a research finding to show.
export function isCaseText(value) {
  return /^\W*(case\s*\d*\s*[:.-]|the patient|a patient|patient (was|had|reported|presented))|\b(he|she) (reported|presented|complained)\b/i.test(String(value || ""));
}

// A short answer in plain words from what was found, for when the model is busy. No model text, nothing invented.
export function plainAnswer(result) {
  const findings = (result.findings || []).filter((f) => typeof f?.text === "string" && f.text.trim() && !isCaseText(f.text));
  const lines = [];
  const verses = verseSummary(result.classical_refs);
  if (verses) lines.push(verses);
  // Only a count of the studies: a sentence cut out of an abstract ("Conclusion The survey…") reads as noise.
  if ((result.sources || []).length || findings.length) {
    const n = (result.sources || []).length || findings.length;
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

// Follow-up questions by topic: a word of the question (start of a word, any case) picks its list.
const FOLLOW_UPS = [
  [/sleep|nidr|neend|nind|insomn/, ["What is the right time to sleep in Ayurveda?", "Is sleeping in the day good, according to Ayurveda?", "Which foods help sleep in Ayurveda?"]],
  [/digest|agni|acidit|gas|constip|kabz|bloat/, ["What weakens agni (digestive fire)?", "What does Ayurveda say about eating late at night?", "What is ama in Ayurveda?"]],
  [/ashwagandh|aswagandh|withania/, ["Ashwagandha for sleep: what does research say?", "What is rasayana in Ayurveda?", "Ashwagandha for stress: what does research say?"]],
  [/turmeric|haldi|haridr|curcum/, ["Turmeric for skin: what does Ayurveda say?", "Turmeric with milk: what do the texts say?", "Curcumin for joint pain: what does research say?"]],
  [/ghee|ghrt|ghrit/, ["Ghee for digestion: what does Ayurveda say?", "Is ghee good in winter?", "Milk or ghee: which suits vata?"]],
  [/dinach|dinac|routine|morning/, ["What is Brahma Muhurta?", "What is abhyanga (oil massage)?", "What does Ayurveda say about exercise (vyayama)?"]],
  [/ritu|season|summer|winter|monsoon/, ["What should we eat in winter, according to Ayurveda?", "What is ritucharya?", "How should the routine change in summer?"]],
  [/stress|anxi|tension|mind|manas/, ["Meditation for stress: what does research say?", "What does Ayurveda say about the mind (manas)?", "Brahmi for memory: what does research say?"]],
  [/skin|acne|pimple|twak|tvak/, ["Turmeric for skin: what does Ayurveda say?", "What does Ayurveda say about skin diseases (kushtha)?", "Neem for skin: what does research say?"]],
  [/joint|arthrit|sandhi|knee/, ["Curcumin for joint pain: what does research say?", "What is amavata?", "Oil massage for joints: what do the texts say?"]],
  [/diabet|sugar|prameh|madhumeh/, ["What does Ayurveda say about prameha?", "Fenugreek for blood sugar: what does research say?", "Which foods does Ayurveda avoid in prameha?"]],
  [/vata|pitta|kapha|dosh|prakrit/, ["What is vata dosha?", "What is pitta dosha?", "What is kapha dosha?"]],
  [/yoga|medit|dhyan|pranayam/, ["Yoga for sleep: what does research say?", "Meditation for stress: what does research say?", "What is dinacharya?"]],
  [/immun|ojas|cold|cough|fever/, ["What is ojas in Ayurveda?", "Tulsi for cold and cough: what does research say?", "Giloy for fever: what does research say?"]]
];
const GENERAL = ["What is Dinacharya?", "What does Ayurveda say about nidra (sleep)?", "How does Ayurveda describe good digestion (agni)?",
  "What is rasayana?", "What is ojas in Ayurveda?", "Ashwagandha ke kya fayde hain?", "Turmeric for joint pain", "Ghee ke kya fayde hain?",
  "What is Brahma Muhurta?", "What is abhyanga (oil massage)?", "What is prakriti?", "What is ritucharya?"];

// Three questions to ask next, related to this question where possible, and never the question itself.
export function suggestionsFor(question) {
  const q = String(question || "").toLowerCase();
  const same = (text) => text.toLowerCase().replace(/[^a-z]/g, "") === q.replace(/[^a-z]/g, "");
  const out = [];
  for (const [pattern, list] of FOLLOW_UPS) {
    if (new RegExp(`(^|[^a-z])(${pattern.source})`).test(q)) list.forEach((item) => { if (!out.includes(item) && !same(item)) out.push(item); });
    if (out.length >= 3) break;
  }
  // Fill from the general list, starting at a place that depends on the question, so the chips change from question to question.
  let start = 0;
  for (const ch of q) start = (start * 31 + ch.charCodeAt(0)) % GENERAL.length;
  for (let i = 0; out.length < 3 && i < GENERAL.length; i += 1) {
    const item = GENERAL[(start + i) % GENERAL.length];
    if (!out.includes(item) && !same(item)) out.push(item);
  }
  return out.slice(0, 3);
}

// The model is asked to explain a term when nothing was retrieved. The text is labelled as not checked against sources.
export function explainQuestion(question) {
  return `${question}\n\nNo source passage was found. Explain the main Ayurveda term in this question in 3 to 4 simple sentences, say that this is general background, and suggest one related question to ask. No medicines, doses or diagnosis.`;
}

export const EXPLAIN_LABEL = "General background; no source was found for this question, so it is not checked against sources. Not medical advice.";

// Which sides of the answer the reader wants: "only Ayurveda" / "modern science mat batao" drops Modern Science,
// "only modern science" drops Ayurveda. Both when the question says neither (or both). Same rule in assets/explore.js.
const NO_MODERN = /\b(only|sirf|just|keval|bas)\s+(an?\s+)?(ayurved\w*|classical|shastra\w*)|\b(no|without|not|exclude|skip|bina)\s+(any\s+)?modern|\bmodern\s+(science\s+|research\s+|studies\s+)?(mat|nahi|nahin|nhi|na|not|ko\s+chhod\w*)\b/i;
const NO_AYURVEDA = /\b(only|sirf|just|keval|bas)\s+(the\s+)?(modern|science|scientific|research)\b|\b(no|without|not|exclude|skip|bina)\s+(any\s+)?ayurved\w*|\bayurved\w*\s+(mat|nahi|nahin|nhi|na|not)\b/i;
export function wantedSides(question) {
  const text = String(question || "");
  const noModern = NO_MODERN.test(text);
  const noAyurveda = NO_AYURVEDA.test(text);
  if (noModern && noAyurveda) return { ayurveda: true, modern: true };
  return { ayurveda: !noAyurveda, modern: !noModern };
}

// "explain deeply", "in detail", "vistar se": a longer answer (more sentences, more sources). Default stays short.
const DEPTH = /\b(deep|deeply|depth|in[- ]depth|details?|detailed|elaborat\w*|thorough\w*|explain (fully|completely|everything)|vistar|vistaar|vistrit|vishtar|poora|pura samjha\w*)\b|विस्तार|विस्तृत/i;
export function wantsDepth(question) {
  return DEPTH.test(String(question || ""));
}

// Common typing slips, fixed before the search and the model see the question ("what is blod explan in detailsa").
const TYPOS = { dincharya: "dinacharya", dincharaya: "dinacharya", dinacharaya: "dinacharya", dinchariya: "dinacharya", dinchrya: "dinacharya",
  dinacharia: "dinacharya", reserch: "research", resarch: "research", topis: "topics", blod: "blood", bload: "blood", bllod: "blood", explan: "explain", explian: "explain", expalin: "explain", eplain: "explain",
  detailsa: "details", detials: "details", deatils: "details", detial: "detail", deatil: "detail", detal: "detail", slep: "sleep", sleeep: "sleep",
  digesion: "digestion", digstion: "digestion", ayurvda: "ayurveda", ayurvea: "ayurveda", aurveda: "ayurveda", ayurvedha: "ayurveda",
  turmaric: "turmeric", tumeric: "turmeric", immunty: "immunity", imunity: "immunity", stres: "stress", anxeity: "anxiety", diabtes: "diabetes" };
export function fixTypos(question) {
  return String(question || "").replace(/[A-Za-z]+/g, (word) => {
    const fixed = TYPOS[word.toLowerCase()];
    if (!fixed) return word;
    return word[0] === word[0].toUpperCase() ? fixed[0].toUpperCase() + fixed.slice(1) : fixed;
  });
}

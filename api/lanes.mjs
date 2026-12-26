// Two evidence lanes for one question: "modern" (studies) and "classical" (Sanskrit passages).
// Pure helpers, no network: which lane is missing, what to search for it, and how to merge the passes.
// The first search uses the question as written; a second search runs only for a lane that came back empty
// (api/chat.mjs), so questions that already return both lanes stay as fast as before.

// English / romanised word → IAST search terms for the classical index. Fixed list, not a model output.
import { termsIn } from "./terms.mjs";

export const IAST_HINTS = {
  ashwagandha: "aśvagandhā", turmeric: "haridrā", curcumin: "haridrā", triphala: "triphalā",
  vaman: "vamana", vamana: "vamana", virechan: "virecana", virechana: "virecana",
  basti: "basti", nasya: "nasya", shirodhara: "śirodhārā", snehana: "snehana",
  swedana: "svedana", emesis: "vamana", purgation: "virecana", enema: "basti",
  brahmi: "brāhmī", guduchi: "guḍūcī", neem: "nimba", tulsi: "tulasī", ginger: "śuṇṭhī",
  amla: "āmalakī", shatavari: "śatāvarī", ghee: "ghṛta", sleep: "nidrā", insomnia: "anidrā nidrā",
  "brahma muhurta": "brāhme muhūrta", "brahma muhurat": "brāhme muhūrta", brahmamuhurta: "brāhme muhūrta", "brahm muhurt": "brāhme muhūrta", routine: "dinacaryā", dinacharya: "dinacaryā",
  season: "ṛtucaryā", digestion: "agni jaṭharāgni pācana", dosha: "doṣa", vata: "vāta", pitta: "pitta",
  kapha: "kapha", prakriti: "prakṛti", rasayana: "rasāyana", panchakarma: "pañcakarma vamana virecana basti nasya", panchkarma: "pañcakarma vamana virecana basti nasya", raktamokshana: "raktamokṣaṇa", bloodletting: "raktamokṣaṇa",
  massage: "abhyaṅga", diet: "āhāra pathya", fever: "jvara", diabetes: "prameha madhumeha",
  obesity: "sthaulya", arthritis: "āmavāta", skin: "tvak kuṣṭha", anxiety: "cittodvega manas",
  stress: "cittodvega cintā mānasa", memory: "medhya", heart: "hṛdaya", asthma: "śvāsa", cough: "kāsa",
  immunity: "ojas", eye: "netra", hair: "keśa", toxin: "āma", herb: "auṣadha dravya",
  // Hindi / Hinglish names and more English words, so an English or Hinglish question also finds the verses.
  agni: "agni jaṭharāgni pācana", haldi: "haridrā", giloy: "guḍūcī", adrak: "śuṇṭhī ārdraka", nind: "nidrā", neend: "nidrā",
  aswagandha: "aśvagandhā", joint: "sandhi sandhivāta", pain: "śūla vedanā", acidity: "amlapitta",
  constipation: "vibandha malabaddhatā", meditation: "dhyāna", indigestion: "ajīrṇa agnimāndya", swelling: "śotha", milk: "kṣīra", honey: "madhu",
  // Foods and everyday things
  "clarified butter": "ghṛta sarpis", butter: "navanīta", curd: "dadhi", yogurt: "dadhi", buttermilk: "takra", salt: "lavaṇa",
  sugar: "śarkarā", jaggery: "guḍa", rice: "śāli", wheat: "godhūma", barley: "yava", sesame: "tila", water: "jala", meat: "māṃsa",
  fasting: "laṅghana upavāsa", exercise: "vyāyāma", bath: "snāna", oil: "taila", wine: "madya", alcohol: "madya",
  // Herbs and spices
  garlic: "laśuna", onion: "palāṇḍu", pepper: "marica", "long pepper": "pippalī", cumin: "jīraka", fenugreek: "methikā",
  cardamom: "elā", licorice: "yaṣṭimadhu", liquorice: "yaṣṭimadhu", guggul: "guggulu", shilajit: "śilājatu", castor: "eraṇḍa",
  aloe: "kumārī", sandalwood: "candana", saffron: "kuṅkuma", haritaki: "harītakī", bibhitaki: "bibhītaka", pippali: "pippalī",
  // Conditions
  headache: "śiraḥśūla", piles: "arśas", hemorrhoids: "arśas", jaundice: "kāmalā", anemia: "pāṇḍu", anaemia: "pāṇḍu",
  diarrhea: "atisāra", diarrhoea: "atisāra", vomiting: "chardi", epilepsy: "apasmāra", wound: "vraṇa", poison: "viṣa",
  worms: "krimi", "kidney stone": "aśmarī", thirst: "tṛṣṇā", hiccup: "hikkā", weakness: "daurbalya", pregnancy: "garbhiṇī",
  menstruation: "ārtava rajas", period: "ārtava", infertility: "vandhyā", cold: "pratiśyāya", tuberculosis: "rājayakṣman",
  urine: "mūtra", liver: "yakṛt", spleen: "plīhan", blood: "rakta", bone: "asthi", child: "bāla", children: "bāla",
  "old age": "jarā", ageing: "jarā", aging: "jarā", mind: "manas", depression: "viṣāda", fatigue: "klama",
  // Seasons
  summer: "grīṣma", winter: "hemanta śiśira", monsoon: "varṣā", rainy: "varṣā", spring: "vasanta", autumn: "śarad",
  // Hinglish
  dahi: "dadhi", chhach: "takra", shahad: "madhu", sahad: "madhu", shehad: "madhu", shahd: "madhu", sehad: "madhu", namak: "lavaṇa", lahsun: "laśuna", pyaz: "palāṇḍu", jeera: "jīraka",
  methi: "methikā", elaichi: "elā", mulethi: "yaṣṭimadhu", doodh: "kṣīra", chawal: "śāli", gehu: "godhūma", jau: "yava",
  bukhar: "jvara", khansi: "kāsa", kabz: "vibandha", dast: "atisāra", bawasir: "arśas", piliya: "kāmalā", motapa: "sthaulya",
  sardi: "pratiśyāya", zukam: "pratiśyāya", sirdard: "śiraḥśūla", malish: "abhyaṅga", yog: "yoga", dhyan: "dhyāna"
};

// Hindi words written in Latin letters that only ask the question ("Ghee ke kya fayde hain?"). Not search words.
export const HINGLISH_FILLER = new Set(`kya hai hain ho hota hote hoti fayde faayde fayda faida labh laabh nuksan nuksaan kaise kaisa kaisi
kab kyon kyun kyu batao bataiye bare baare mein aur liye kuch koi karta karte karne sakte chahiye wala wale ke ka ki ko se me
mujhe hamein apne niyam tarika upay ilaj matlab arth`.split(/\s+/));

// Words that ask for an explanation, with common misspellings. Not search words.
export const ASK_WORDS = new Set(`definition defination defenition definiton define meaning meanings mean explanation explain
describe description concept concepts benefit benefits use uses`.split(/\s+/));

// Hinglish names → the English word that study titles use, for the modern search.
const HINGLISH_EN = { haldi: "turmeric", adrak: "ginger", giloy: "tinospora", lahsun: "garlic", shahad: "honey", sahad: "honey",
  shehad: "honey", shahd: "honey", sehad: "honey", doodh: "milk",
  dahi: "curd", neend: "sleep", nind: "sleep", bukhar: "fever", khansi: "cough", kabz: "constipation", motapa: "obesity",
  piliya: "jaundice", methi: "fenugreek", jeera: "cumin", elaichi: "cardamom", mulethi: "licorice", sardi: "common cold",
  zukam: "common cold", dast: "diarrhea", bawasir: "hemorrhoids", malish: "massage", yog: "yoga", dhyan: "meditation",
  pyaz: "onion", chawal: "rice", namak: "salt", dincharya: "daily routine", dinacharya: "daily routine" };

// A topic that has its own chapters, whose verses rarely use the topic's name: Dinacharya is described through rising at
// brāhma muhūrta, oil massage, exercise and bathing. Each query finds one part; a verse counts only when it comes from one
// of the chapters (Aṣṭāṅgahṛdaya Sū. 2, Suśruta Ci. 24, Caraka Sū. 5) or names the topic itself.
const CHAPTER_TOPICS = [{
  asks: /\bdinach?ar[iy]\w*|\bdaily (?:routine|regimen)\b|दिनचर्या/i,
  queries: ["brāhme muhūrta uttiṣṭhet svastho", "abhyaṅgam ācaren nityaṃ jarāśramavātahā", "vyāyāma lāghavaṃ karmasāmarthyaṃ dīpto 'gnir",
    "snāna dīpanaṃ vṛṣyam āyuṣyaṃ ūrjābalapradam"],
  chapters: /^(?:AH\.? ?Su\.? ?2\.|Su\.? ?Ci\.? ?24\.|Ca\.? ?Su\.? ?5\.)/i,
  names: /dinacar/,
  pubmed: '(dinacharya[tiab] OR dinacarya[tiab] OR (ayurved*[tiab] AND (abhyanga[ti] OR "oil pulling"[ti] OR gandusha[ti] OR "tongue scraping"[ti] OR "tooth brushing"[ti] OR "daily routine"[ti]))) AND english[la] AND hasabstract'
}, {
  // Ritucharya: Aṣṭāṅgahṛdaya Sū. 3, Caraka Sū. 6, Suśruta Sū. 6 and Utt. 64.
  asks: /\br[iu]?tuc[h]?ar[iy]\w*|\bseasonal (?:routine|regimen)\b|ऋतुचर्या/i,
  queries: ["śiśiro vasantaś ca grīṣmo varṣāḥ śarad himāḥ ṛtavaḥ", "balinaḥ śītasaṃrodhād hemante prabalo 'nalaḥ",
    "kaphaś cito hi śiśire vasante 'rkāṃśutāpitaḥ", "grīṣme varṣāsu ādānaglānavapuṣām agniḥ"],
  chapters: /^(?:AH\.? ?Su\.? ?3\.|Ca\.? ?Su\.? ?6\.|Su\.? ?Su\.? ?6\.|Su\.? ?U(?:tt)?\.? ?64\.)/i,
  names: /rtucar/,
  pubmed: '(ritucharya[tiab] OR ritucarya[tiab] OR rutucharya[tiab] OR (ayurved*[tiab] AND ("seasonal regimen"[tiab] OR season*[ti]))) AND english[la] AND hasabstract'
}];
export function chapterTopic(question) {
  const text = String(question || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  return CHAPTER_TOPICS.find((topic) => topic.asks.test(text) || topic.asks.test(String(question || ""))) || null;
}
export function fromTopicChapter(topic, ref) {
  return topic.chapters.test(fold(ref && ref.reference).trim()) || topic.names.test(fold(ref && ref.text));
}

export const IAST_MARK = /[āīūṛṝḷḹṃḥṭḍṇśṣñṅ]/i;

const MAX_TERMS = 8;
const WORD = /[\p{L}\p{M}]+/gu;

// Function words and the names of classical works. They do not help a search of the other lane.
const STOP = new Set(`a an and are as at be been being but by can could did do does for from had has have how i if in into is it its
may me more my no not of on or our should so some than that the their them then there these they this those to was we were what
when where which who whom whose why will with within would you your about according tell explain say says said describe describes
described mention mentions mentioned text texts classical ancient`.split(/\s+/));
const WORK_NAMES = new Set(`caraka charaka carakasamhita caraksamhita susruta sushruta suśruta suśrutasaṃhitā vagbhata vāgbhaṭa vagbhaṭa
ashtanga astanga aṣṭāṅga hridaya hṛdaya samhita saṃhitā sutrasthana sūtrasthāna`.split(/\s+/));

const fold = (value) => String(value || "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

function tokens(question) {
  return (String(question || "").normalize("NFC").match(WORD) || []).map((word) => word.toLowerCase());
}

const unique = (items) => [...new Set(items)];

export function iastTokens(question) {
  return unique(tokens(question).filter((word) => IAST_MARK.test(word) && word.length >= 3));
}

export function englishTokens(question) {
  return unique(tokens(question).filter((word) => !IAST_MARK.test(word) && word.length >= 3
    && /^[a-z]+$/.test(word) && !STOP.has(word) && !WORK_NAMES.has(word)));
}

function workTokens(question) {
  return unique(tokens(question).filter((word) => WORK_NAMES.has(word) || WORK_NAMES.has(fold(word))));
}

// English key found in the question: a word that starts with it ("sleep" finds "sleeping", "herb" finds "herbal"), or the
// phrase at the start of a word. Never inside a word, so "hair" does not match "chair".
function hintKeys(question) {
  const words = tokens(question);
  const text = ` ${words.join(" ")}`;
  return Object.keys(IAST_HINTS).filter((key) => (key.includes(" ") ? text.includes(` ${key}`) : words.some((word) => word.startsWith(key))));
}

// IAST terms for the English words of a question (up to 8, space separated). Same result shape as before: a string.
export function iastHints(question) {
  const out = termsIn(question).flatMap((term) => term.iast);
  for (const key of hintKeys(question)) {
    for (const term of IAST_HINTS[key].split(" ")) if (term && !out.includes(term)) out.push(term);
  }
  return out.slice(0, MAX_TERMS).join(" ");
}

// IAST term (accents ignored) → the English key it came from, for questions that are written in IAST only.
const REVERSE = (() => {
  const map = new Map();
  for (const [key, value] of Object.entries(IAST_HINTS)) {
    for (const term of value.split(" ")) if (term && !map.has(fold(term))) map.set(fold(term), key);
  }
  return map;
})();

// A Sanskrit word typed without accents ("nidra", "dinacharya", "abhyanga") → its IAST form, for the terms in the list above.
// Spellings are compared loosely: ch/c, sh/s, w/v, doubled vowels and a final "a" or "aa" are treated alike.
const loose = (word) => fold(word).replace(/ch/g, "c").replace(/sh/g, "s").replace(/w/g, "v").replace(/aa/g, "a").replace(/ee/g, "i")
  .replace(/oo/g, "u").replace(/ri/g, "r").replace(/a$/, "");
const ASCII_IAST = (() => {
  const map = new Map();
  for (const value of Object.values(IAST_HINTS)) {
    for (const term of value.split(" ")) if (term && term.length >= 3 && !map.has(loose(term))) map.set(loose(term), term);
  }
  return map;
})();
// Words that are keys of the list (English or Hinglish names such as "ashwagandha") are found by iastHints already.
const hasHintKey = (word) => Object.prototype.hasOwnProperty.call(IAST_HINTS, word);
export function asciiSanskrit(question) {
  return unique(tokens(question).filter((word) => /^[a-z]{3,}$/.test(word) && !STOP.has(word) && !hasHintKey(word))
    .map((word) => ASCII_IAST.get(loose(word))).filter(Boolean));
}

// Hindi or Sanskrit words of the question with their meaning, for the model ("sahad" means honey (madhu)), so that it
// does not guess a word it does not know. Only words from the lists above.
export function termGlossary(question) {
  const out = [];
  for (const word of unique(tokens(question))) {
    const english = HINGLISH_EN[word];
    const iast = (IAST_HINTS[word] || "").split(" ")[0] || ASCII_IAST.get(loose(word)) || "";
    if (english && iast) out.push(`"${word}" means ${english} (${iast})`);
    else if (!english && iast && !hasHintKey(word)) out.push(`"${word}" is the Sanskrit word ${iast}${REVERSE.get(fold(iast)) ? ` (${REVERSE.get(fold(iast))})` : ""}`);
  }
  return out;
}

// Search text for the classical lane: the IAST words of the question, the work names it mentions, then the terms
// for its English words. "" when there is nothing to search with.
export function classicalQuery(question) {
  const fromHints = iastHints(question).split(" ").filter(Boolean);
  return unique([...iastTokens(question), ...asciiSanskrit(question), ...workTokens(question), ...fromHints]).slice(0, MAX_TERMS).join(" ");
}

// Search text for the modern lane. Only questions that contain IAST words need it (the first search was written for
// English); an English question that found no study would just repeat itself. "" means: do not search again.
// Science words that modern studies use for a classical idea that has no English name in study titles.
const MODERN_TERMS = {
  "brahma muhurta": "early rising wake time chronotype circadian sleep", "brahma muhurat": "early rising wake time chronotype circadian sleep",
  brahmamuhurta: "early rising wake time chronotype circadian sleep", "brahm muhurt": "early rising wake time chronotype circadian sleep"
};
export function modernTerms(question) {
  return unique(hintKeys(question).flatMap((key) => (MODERN_TERMS[key] || "").split(" ").filter(Boolean))).join(" ");
}

export function modernQuery(question) {
  const extra = modernTerms(question);
  if (extra) return unique([...englishTokens(question).filter((w) => !ASK_WORDS.has(w) && !HINGLISH_FILLER.has(w)), ...extra.split(" ")]).slice(0, 10).join(" ");
  const iast = iastTokens(question);
  const all = tokens(question);
  // A question written in Hinglish ("Ghee ke kya fayde hain?") is searched again with its English words only.
  const hinglish = all.some((word) => HINGLISH_FILLER.has(word) || HINGLISH_EN[word] || ASK_WORDS.has(word));
  const ascii = asciiSanskrit(question);
  if (!iast.length && !hinglish && !ascii.length) return "";
  const reversed = [...iast, ...ascii].map((word) => REVERSE.get(fold(word))).filter(Boolean);
  const asciiWords = new Set(all.filter((word) => !hasHintKey(word) && ASCII_IAST.has(loose(word))));
  const english = englishTokens(question).filter((word) => !HINGLISH_FILLER.has(word) && !ASK_WORDS.has(word) && !asciiWords.has(word))
    .map((word) => HINGLISH_EN[word] || word);
  const words = unique([...english, ...reversed]).slice(0, 10);
  return words.length ? words.join(" ") : "";
}

export function laneState(result) {
  return {
    modern: Array.isArray(result?.sources) ? result.sources.length : 0,
    classical: Array.isArray(result?.classical_refs) ? result.classical_refs.length : 0
  };
}

// True when at least one verse names a Sanskrit term of the question (its IAST words, or the terms for its English and
// Hinglish words; the first 5 letters, accents ignored). True too when the question gives no term to check against.
export function classicalOnTopic(question, refs) {
  const terms = unique([...iastTokens(question), ...asciiSanskrit(question), ...iastHints(question).split(" ")].filter(Boolean).map((t) => fold(t).slice(0, 5)))
    .filter((t) => t.length >= 4);
  if (!terms.length) return true;
  return (Array.isArray(refs) ? refs : []).some((ref) => {
    const text = fold(ref && ref.text);
    return terms.some((t) => text.includes(t));
  });
}

// Verses that name none of the question's Sanskrit terms are dropped when at least one term is known (topic check).
// "What is Brahma Muhurta?" then shows only verses with brāhme muhūrta, not ones that only share a word like "is".
export function keepOnTopicVerses(question, result) {
  const refs = Array.isArray(result?.classical_refs) ? result.classical_refs : [];
  const topic = chapterTopic(question);
  if (topic) return refs.length ? { ...result, classical_refs: refs.filter((ref) => fromTopicChapter(topic, ref)) } : result;
  const stem = (t) => fold(t).slice(0, 6);
  const phraseStem = (t) => fold(t).slice(0, 5);   // brāhme / brāhma, muhūrta / muhūrte: sandhi changes the ending
  // A two-word name ("brahma muhurta" → brāhme muhūrta) needs both words in the verse; "muhur" alone is a common word.
  const phrases = hintKeys(question).filter((key) => key.includes(" "))
    .map((key) => IAST_HINTS[key].split(" ").filter(Boolean).map(phraseStem).filter((t) => t.length >= 4))
    .filter((group) => group.length > 1);
  const singles = phrases.length
    ? iastTokens(question)
    : [...iastTokens(question), ...asciiSanskrit(question), ...iastHints(question).split(" ")];
  const groups = [...phrases, ...unique(singles.filter(Boolean).map(stem).filter((t) => t.length >= 4)).map((t) => [t])];
  if (!groups.length || !refs.length) return result;
  const kept = refs.filter((ref) => {
    if (!ref || typeof ref.text !== "string" || !ref.text.trim()) return true;   // nothing to check: keep it
    const text = fold(ref.text);
    return groups.some((group) => group.every((t) => text.includes(t)));
  });
  if (kept.length === refs.length) return result;
  return { ...result, classical_refs: kept };
}

// Which second passes are worth running. Never for an emergency answer.
export function planPasses(question, result) {
  if (!result || result.emergency || result.rejected) return { classical: "", modern: "", wantsClassical: false, wantsModern: false };
  const have = laneState(result);
  const same = (query) => fold(query).replace(/\s+/g, " ").trim() === fold(question).replace(/\s+/g, " ").trim();
  // Verses that name none of the question's Sanskrit terms (e.g. "niyama" found for "Dinacharya ke niyam") count as
  // an empty lane, so the classical search is run once more with the terms themselves.
  const classical = have.classical && classicalOnTopic(question, result.classical_refs) ? "" : classicalQuery(question);
  const modern = have.modern ? "" : modernQuery(question);
  return {
    classical: classical && !same(classical) ? classical : "",
    modern: modern && !same(modern) ? modern : "",
    // The model may propose search terms for an empty lane when the fixed lists have none.
    wantsClassical: have.classical === 0,
    wantsModern: have.modern === 0 && iastTokens(question).length > 0
  };
}

// A gap line belongs to a lane by its wording (these lines are fixed templates in rag/research_api_config.json).
export function gapLane(line) {
  const value = String(line || "");
  if (/classical/i.test(value)) return "classical";
  if (/^No retrieved source covers the question|^The retrieved sources are related but cover only part/.test(value)) return "overall";
  if (/^Some retrieval steps did not finish/.test(value)) return "partial";
  return "modern";
}

// The fixed retrieval line, same words as answer_template / answer_finding_template / public_review_metadata.answer_text
// in rag/research_api_config.json (tests/node/lanes.test.mjs compares them with that file).
export function retrievalLine(result) {
  const studies = result.sources?.length || 0;
  const passages = result.classical_refs?.length || 0;
  let answer = "";
  if (studies || passages) {
    answer = `Retrieved ${studies} ${studies === 1 ? "modern study" : "modern studies"} and ${passages} ${passages === 1 ? "classical passage" : "classical passages"}; see the sources below. This is a retrieval result, not a generated summary.`;
    const first = (result.findings || [])[0];
    if (first && Number.isInteger(first.source)) answer += ` First reported result, quoted from [${first.source}]: "${first.text}"`;
  }
  const label = result.withheld_records?.label;
  if (label) answer = `${answer} ${label}; for these only the title, journal, year and link are listed, not the abstract.`.trim();
  return answer;
}

const bridgeKey = (item) => `${item.classical_term}|${item.modern_term}`;

// Combine the first search with the classical and/or modern pass. Each lane's fields come from the pass that supplied the lane,
// so numbers, findings and gap lines never mix. A pass that found nothing leaves the lane as the first search had it.
export function mergeLanes(first, { classical = null, modern = null, classicalQuery: cq = "", modernQuery: mq = "" } = {}) {
  const useClassical = Boolean(classical && (classical.classical_refs || []).length);
  const useModern = Boolean(modern && (modern.sources || []).length);
  const merged = { ...first };
  const gaps = { modern: [], classical: [], partial: [] };
  const sortGaps = (list, into) => {
    for (const line of list || []) {
      const lane = gapLane(line);
      if (lane === "classical" || lane === "modern" || lane === "partial") into[lane].push(line);
    }
  };
  const fromFirst = { modern: [], classical: [], partial: [] };
  sortGaps(first.gaps, fromFirst);
  const fromClassical = { modern: [], classical: [], partial: [] };
  sortGaps(classical?.gaps, fromClassical);
  const fromModern = { modern: [], classical: [], partial: [] };
  sortGaps(modern?.gaps, fromModern);

  if (useClassical) merged.classical_refs = classical.classical_refs;
  if (useModern) {
    merged.sources = modern.sources;
    merged.findings = modern.findings || [];
    merged.gap_candidates = modern.gap_candidates || [];
    merged.withheld_records = modern.withheld_records || null;
    const seen = new Set((first.concept_bridges || []).map(bridgeKey));
    merged.concept_bridges = [...(first.concept_bridges || []), ...(modern.concept_bridges || []).filter((item) => !seen.has(bridgeKey(item)))];
  }
  gaps.modern = useModern ? fromModern.modern : fromFirst.modern;
  gaps.classical = classical ? fromClassical.classical : fromFirst.classical;   // the pass that searched for this lane knows best
  gaps.partial = fromFirst.partial;
  const changed = useClassical || useModern;
  // After a merge the overall-tier lines of the first search are no longer a statement about what is shown: left out.
  merged.gaps = changed ? [...gaps.modern, ...gaps.classical, ...gaps.partial] : (first.gaps || []);

  if (changed) {
    // Sentences written by the RAG side cite the first search's sources; they stay only while those sources are unchanged.
    if (merged.mode === "grounded_answer" && !useModern) {
      // keep the grounded answer as it is
    } else {
      merged.mode = "retrieval_only";
      merged.answer = retrievalLine(merged);
      delete merged.answer_label;
      delete merged.grounded_claims;
    }
  }
  merged.lanes = {
    modern: { count: (merged.sources || []).length, second_pass: useModern, searched_as: modern ? mq : null },
    classical: { count: (merged.classical_refs || []).length, second_pass: useClassical, searched_as: classical ? cq : null }
  };
  return merged;
}

const STUDY_TYPE_WORDS = {
  rct: "randomized controlled trial", clinical_trial: "clinical trial", meta_analysis: "meta-analysis",
  systematic_review: "systematic review", review: "review", case_report: "case report",
  observational: "observational study", trial_protocol: "trial protocol"
};

const clip = (value, max) => (value.length > max ? `${value.slice(0, Math.max(0, max - 1)).trimEnd()}…` : value);

// The numbered passages AyurParam writes its summary from, and the same list for the sentence check. Modern studies keep their
// own numbers [1]..[n]; classical passages continue after them, the way the explorer numbers them. Text is limited to what is
// already public: the retrieved sentences of displayed studies (never an abstract of a licence-review record, those are not in
// ``sources``) and the cleared Sanskrit passage. Layout follows rag/research_prompt.py (v2 source block).
export function numberedPassages(result, { maxChars = 3000 } = {}) {
  const modern = result.sources || [];
  const classical = result.classical_refs || [];
  const total = Math.max(1, modern.length + classical.length);
  const share = Math.floor(maxChars / total);
  const PDF_CHARS = 1100;   // the reader's own PDF is what the question is about: its parts are not cut to a share
  const bySource = new Map();
  for (const finding of result.findings || []) {
    if (!finding || !Number.isInteger(finding.source) || typeof finding.text !== "string") continue;
    bySource.set(finding.source, [...(bySource.get(finding.source) || []), finding.text]);
  }
  const items = [];
  modern.forEach((source, index) => {
    const number = Number.isInteger(source.number) ? source.number : index + 1;
    const body = (bySource.get(number) || []).join(" ").trim();
    if (!body && !source.title) return;
    const head = [
      String(source.title || "").replace(/\.$/, ""),
      [source.journal, source.year].filter(Boolean).join(", "),
      source.pmid ? `PMID ${source.pmid}` : "",
      `Publication type (metadata or title): ${STUDY_TYPE_WORDS[source.study_type] || "not specified in metadata"}`
    ].filter(Boolean).join(". ");
    items.push({
      number, kind: "modern", title: source.title || null, study_type: source.study_type || null,
      pmid: source.pmid || null, doi: source.doi || null,
      block: `[${number}] ${head}.\nAbstract: ${clip(body, Math.max(80, share - head.length - 20))}`,
      text: body
    });
  });
  classical.forEach((ref, index) => {
    // A chapter reference has no verse text: the model reads what the chapter covers.
    const body = ref.text || (ref.chapter ? ref.gist : "");
    if (!body) return;
    const number = modern.length + index + 1;
    const head = [ref.work, ref.reference].filter(Boolean).join(" ");
    items.push({
      number, kind: "classical", title: head || null, study_type: null, pmid: null, doi: null,
      block: `[${number}] ${head}.\nText: ${clip(body, ref.pdf ? PDF_CHARS : Math.max(80, share - head.length - 20))}`,
      text: body
    });
  });
  return { items, text: items.map((item) => item.block).join("\n\n").slice(0, maxChars + 400) };
}

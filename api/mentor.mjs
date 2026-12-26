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
export const STEPS = ["concept", "gaps", "connections", "topics", "roadmap", "verdict", "explain", "answer"];
const MAX_MEMORY = 2000;
// How many sentences each step may keep: enough for its parts, and no long run-on text.
const MAX_SENTENCES = { concept: 8, gaps: 15, connections: 4, topics: 18, roadmap: 16, verdict: 6, explain: 10, answer: 12 };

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
  if (/trial|clinical (?:study|evaluation|efficacy)|pilot|feasibility/.test(title) || /trial|clinical/.test(type)) return "clinical study";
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
  const studies = (Array.isArray(research.sources) ? research.sources : []).slice(0, 8).filter((x) => x && typeof x === "object" && x.relevance !== "C")
    .map((x) => ({ title: str(x.title, 300), journal: str(x.journal, 120), year: int(x.year), study_type: str(x.study_type, 40), abstract: str(x.abstract, 300),
      relevance: ["A", "B", "C"].includes(x.relevance) ? x.relevance : "B" }));
  const verses = (Array.isArray(research.classical_refs) ? research.classical_refs : []).slice(0, 6).filter((x) => x && typeof x === "object")
    .map((x) => ({ work: str(x.work, 120), reference: str(x.reference, 120), text: str(x.text || x.gist, 700) }));
  const findings = (Array.isArray(research.findings) ? research.findings : []).slice(0, 12)
    .filter((x) => x && typeof x.text === "string" && Number.isInteger(x.source)).map((x) => ({ source: x.source, text: str(x.text, 500) }));
  return { topic, step, studies, verses, findings, context: str(payload.context, MAX_CONTEXT), memory: str(payload.memory, MAX_MEMORY),
    question: str(payload.question, MAX_TOPIC) };
}

// The numbered list the model reads: studies first, then verses, numbered exactly as the page shows them.
export function sourceList({ studies, verses }) {
  const lines = [];
  studies.forEach((s, i) => {
    const rel = { A: "directly relevant", B: "indirectly relevant", C: "background only" }[s.relevance] || "indirectly relevant";
    lines.push(`[${i + 1}] STUDY (${studyKind(s)}; ${rel}): ${s.title}${s.journal ? `. ${s.journal}` : ""}${s.year ? `, ${s.year}` : ""}.${s.abstract ? ` Abstract: ${s.abstract}` : ""}`);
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

const RULES = `Rules:
- Use only the numbered sources. Put [n] after each fact taken from them. Write in clear academic English.
- Never invent a paper, author, DOI, PMID, verse, number or statistic. Never write "studies show" unless a STUDY in the list shows it, with its [n].
- A protocol has no results yet; an editorial, a biography or a "background only" record is not evidence.
- Keep traditional explanations, scientific hypotheses and experimentally supported findings clearly apart.
- Panchakarma procedures (vamana, virecana, basti, nasya, raktamokṣaṇa, snehana, svedana) are clinical procedures done under a qualified physician. Never give home examples, doses, or instructions to drink, take or use anything.
- If the sources are not enough, say so plainly. Do not repeat a sentence. Do not repeat the instructions or the earlier text.`;

const ASK = {
  concept: "STEP 1. Explain this concept and why it matters in classical Ayurveda in at most 6 short sentences. Define each difficult Sanskrit term in plain English when it first appears. Cite the VERSE numbers you use. Describe procedures only by their purpose, never how to do them.",
  gaps: "STEP 3. Give exactly 3 research gaps, as 'Gap 1:', 'Gap 2:', 'Gap 3:'. For each, in 4 short parts: Known: what the listed sources show [n] (if no source shows it, say it is not established). Not studied: what is missing. Why: why the gap exists (for example only protocols, small samples, no validated tool). Study: what a new researcher could test with technology available today. Prefer gaps where an important question is unsolved and earlier work has a clear limitation. Do not call a topic unexplored because one search found little.",
  connections: "STEP 4. Connect the topic with modern science only where there is a defensible basis. Write three parts: 'A. Classical:' what the verses describe [n]. 'B. Hypothesis:' one modern scientific hypothesis, clearly called a hypothesis. 'C. Supported:' only a finding that a directly or indirectly relevant STUDY in the list reports, with its [n]; if none, write exactly 'C. Supported: none of the studies found tests this yet.'",
  topics: "STEP 5. Suggest exactly 3 specific, testable PhD topics, as 'Topic 1:', 'Topic 2:', 'Topic 3:', each different from any topic in the research memory. For each, in short parts: Title. Problem: the exact research question. Hypothesis: one testable statement. Gap: what earlier work [n] left open. Method: study design. Challenge: what could make it fail.",
  roadmap: "STEP 6. For the most promising topic in the research memory, give a short roadmap as numbered points 1 to 12: literature review, gap, hypothesis, objectives, study design, population or lab model, data collection, instruments and technology, statistics, ethics and safety, expected results and limits, publication plan. Mark any duration or cost as an estimate.",
  verdict: "STEP 7. Judge the most promising topic in the research memory for a PhD on novelty, strength of evidence, importance, feasibility, data and technology, practical relevance, publication potential, time, cost and ethics. Start with exactly one word: GO, REVISE or NO-GO. Then give 3 to 5 reasons with [n]. Challenge weak assumptions; do not be positive just to encourage.",
  explain: "STEP 8. Explain the earlier text again more simply, like a patient supervisor: short sentences, each technical term defined with a practical example, why it matters for the research, and any misunderstanding to avoid. Do not copy the earlier text.",
  answer: "Answer the researcher's question as their supervisor, continuing from the research memory without restarting. Use five short parts: 'Direct answer:', 'Evidence:' (sources [n], or say none was found), 'What this means:', 'What remains unknown:', 'Next step:' (the most useful thing to investigate next, and why). If the question rests on a weak assumption, say so."
};

// AyurParam is a small model: with the full rules, the memory and six abstracts in one message it copied the papers' wording
// or wrote nothing. The first review steps therefore get one short, direct question and only the sources that step needs.
// What they may say is still decided afterwards, by tidyMentorText.
const SHORT = {
  concept: (i) => ["verses", `Explain what ${i.topic} means in Ayurveda and why it matters for health, in 4 to 6 simple sentences. Explain each Sanskrit word in plain English. Give no treatment advice.`],
  gaps: (i) => ["studies", `These are the studies found on ${i.topic}. Write three things about ${i.topic} that they have not tested yet. One or two sentences each, starting with "Gap 1:", "Gap 2:" and "Gap 3:".`],
  connections: (i) => ["none", `Write two or three sentences, starting with "B. Hypothesis:", on how modern science could explain a health effect of ${i.topic}. Say clearly that it is a hypothesis that still has to be tested.`],
  topics: (i) => ["titles", `Write three PhD research questions on ${i.topic}, starting with "Topic 1:", "Topic 2:" and "Topic 3:". For each, say in one or two sentences who would be studied, what would be compared and what would be measured.`]
};

function shortMessage(input) {
  const [need, ask] = SHORT[input.step](input);
  const all = sourceList(input).split("\n").filter(Boolean);
  const list = need === "verses" ? all.filter((line) => line.includes("] VERSE:"))
    : need === "studies" ? all.filter((line) => line.includes("] STUDY ")).map((line) => line.slice(0, 420))
    : need === "titles" ? all.filter((line) => line.includes("] STUDY ")).map((line) => line.replace(/ Abstract:.*$/, "")) : [];
  return [`${BRAIN_PREFIX}. You are a careful Ayurveda research supervisor. Answer in clear English. Do not invent any paper, author, year, number or verse.`,
    list.length ? `Sources:\n${list.join("\n")}` : "", ask].filter(Boolean).join("\n\n");
}

export function mentorMessage(input) {
  if (SHORT[input.step]) return shortMessage(input);
  const sources = sourceList(input);
  const parts = [
    `${BRAIN_PREFIX}. You are a careful, proactive PhD-level Ayurveda research supervisor.`,
    RULES,
    `TOPIC: ${input.topic}`,
    input.memory ? `RESEARCH MEMORY (what has been discussed so far):\n${input.memory}` : "",
    input.question ? `${input.step === "answer" ? "RESEARCHER'S QUESTION" : "RESEARCHER'S REQUEST"}: ${input.question}` : "",
    ["gaps", "topics", "verdict", "roadmap"].includes(input.step) ? evidenceFacts(input) : "",
    input.context ? `EARLIER TEXT:\n${input.context}` : "",
    sources ? `SOURCES:\n${sources}` : "SOURCES: none were found by the search. Say so, and only explain general concepts; give no references.",
    ASK[input.step]
  ];
  return parts.filter(Boolean).join("\n\n");
}

// Clean the model's text for one step. Lines that start a part ("Gap 2:", "Topic 1:", "A. Classical:", "3.") begin a new
// line on the page. Dropped, with their sentence: invented-looking references (paper ids, DOIs, links, percentages,
// verses not in the list), "studies show" with no study cited, home-treatment instructions, the model repeating the
// instructions or the earlier text, near-repeats, and a last sentence the model did not finish.
const LABELS = "Gap \\d+:|Topic \\d+:|Step \\d+:|[ABC][.\u2024] (?:Classical|Hypothesis|Supported):|Direct answer:|Evidence:|What this means:|What remains unknown:|Next step:";
const LABEL_START = new RegExp(`^(${LABELS})`);
const HOME_TREATMENT = /\b(for example|an example|example is|e\.g\.|such as|simple example)\b[^.]*\b(drink|drinking|take|taking|consum\w*|use|using|apply|bath|steam|castor|enema|vomit\w*|purg\w*|at home|before bed|bedtime)\b|\b(induces? vomiting|castor oil|steam box|at bedtime|before bed|at home)\b|^(?:drink|take|consume|apply|use)\b/i;
const UNSUPPORTED = /\b(studies|research|trials?|evidence|data|literature)\s+(?:have\s+|has\s+)?(?:shown?|suggests?|indicates?|demonstrates?|proves?|supports?|confirms?|explored|found|reported)\b|\bhas been (?:shown|proven|demonstrated|explored|studied|reported)\b|\b(?:many|several|numerous|various|most|earlier|previous) (?:studies|trials|researchers|papers)\b|\bwell[- ](?:documented|established|known|studied|understood)\b|\bwidely (?:reported|accepted|studied)\b|\bit is known\b/i;
// Quoted Devanagari is never copied from our verses (they are listed in roman script), so the model made it up.
const INVENTED_VERSE = /['"\u2018\u201C][^'"\u2019\u201D]*[\u0900-\u097F]{3,}/;
// A paper named by author or year ("Sharma et al. (2018) found …") counts only with the number of a listed study.
const NAMED_PAPER = /\bet al\b|\b(?:study|trial|research|paper|review|work) (?:conducted |published |done )?by (?:Dr\.? )?[A-Z]|\(\s*(?:19|20)\d{2}\s*\)|\b(?:published|conducted) in (?:19|20)\d{2}\b/;
// "The Charaka Samhita states …" counts only with the number of a listed verse.
const NAMED_TEXT = /\b(?:c(?:h)?araka|su[sś](?:h)?ruta|a[sṣ](?:h)?[tṭ][aā][nṅ]ga|v[aā]gbha[tṭ]a|sa[mṃ]hit[aā]|classical texts?)\b/i;
const TEXT_SAYS = /\b(?:states?|stated|says?|describes?|described|mentions?|mentioned|emphasi[sz]es?|supported by|according to|recommends?|explains?|defines?)\b/i;
// The model must not name a cause of a disease as a fact ("caused by a specific type of bacteria") without a listed study.
const NAMED_CAUSE = /\b(?:is|are|was|were) (?:also |mainly |often )?caused by\b|\b(?:is|are) (?:also )?the (?:main |root )?cause of\b|\bby the fact that\b/i;
const META = /^(?:the text below|i will explain|i will also|text:|research summary:|here is|below is|as an ai|note:|step \d+\.?$)/i;
// Pieces of our own prompt that the model copied back.
const PROMPT_ECHO = /⚙|\bSTUDY \(|\bVERSE:|SOURCES:|RESEARCH MEMORY|EARLIER TEXT|RESEARCHER'S (?:REQUEST|QUESTION)|Found by the search:|\bGive exactly\b|\bSTEP \d+\.|as 'Gap|as 'Topic|as 'Question|in \d short parts|\bUse only the numbered sources\b|Never invent/;

const wordsOf = (text) => new Set(String(text).toLowerCase().replace(/\[\d+\]/g, "").replace(/[^a-z0-9\u0900-\u097f]+/g, " ").split(" ").filter((w) => w.length > 3));
const overlap = (a, b) => (a.size ? [...a].filter((w) => b.has(w)).length / a.size : 0);

export function tidyMentorText(raw, input) {
  let flat = String(raw ?? "").replace(/\r/g, "").replace(/\*\*/g, "").replace(/[ \t]+/g, " ").trim();
  if (!flat) return "";
  const junk = flat.search(/\s0{5,}(?:\s|$)|\b\d{1,2}:\d{2}:\d{2}\.\d/);
  if (junk > 0) flat = flat.slice(0, junk).trim();
  const loop = flat.match(/(^|[\s,;:(])((?:[\p{L}\p{M}\d'-]+\s*){1,4}?)(?:[\s,;]+\2){2,}/u);
  if (loop) flat = flat.slice(0, loop.index).replace(/[\s,;:(]+$/, "");
  // "[A. Classical:]" → "A. Classical:"; list markers like "0." or a bare "9" before a sentence go.
  flat = flat.replace(new RegExp(`\\[\\s*(${LABELS})\\s*\\]`, "g"), "$1").replace(/(^|\s)0\.\s+/g, "$1").replace(/(^|[.!?]\s+)\d{1,2}\s+(?=[A-Z])/g, "$1");
  // "A. Classical:" keeps its dot out of the sentence split (restored at the end).
  flat = flat.replace(/\b([ABC])\. (Classical|Hypothesis|Supported):/g, "$1\u2024 $2:");
  const known = new Set(input.verses.map((v) => String(v.reference || "").toLowerCase().replace(/\s+/g, "")));
  flat = flat.replace(/\bet al\./g, "et al\u2024");   // keeps "Sharma et al. found …" one sentence
  const verseRef = /\b(?:Ca|Su|AH|Ah|A\.?\s?H)\.?\s?(?:Sū|Su|Ni|Vi|Śā|Sa|In|Ci|Ka|Si|U|Utt)\.?\s?\d+[.:]\d+/g;
  flat = flat.replace(verseRef, (ref) => (known.has(ref.toLowerCase().replace(/\s+/g, "")) ? ref.replace(/\./g, "\u2024") : "\u2063BADREF\u2063"));
  const total = input.studies.length + input.verses.length;
  const evidence = new Set(input.studies.map((s, i) => (s.relevance === "C" ? 0 : i + 1)).filter(Boolean));
  const contextSentences = String(input.context || "").split(/(?<=[.!?])\s+|\n+/).map(wordsOf).filter((w) => w.size >= 4);
  // Split at sentence ends and before each part label, so a label always starts its own piece.
  const pieces = flat.replace(new RegExp(`\\s*\\b(${LABELS})`, "g"), "\n$1").split(/(?<=[.!?।])\s+|\n+/).map((x) => x.trim()).filter(Boolean);
  // The model was cut off mid-sentence: the unfinished end goes.
  if (pieces.length > 1 && !/[.!?।)\]:]$/.test(pieces[pieces.length - 1])) pieces.pop();
  // "Oil pulling with coconut oil has not been tested" is false when a listed paper is about exactly that.
  const titles = input.studies.map((s) => wordsOf(s.title));
  const deniesListed = (body, words) => input.step === "gaps" && /\b(?:not|never|no|lack\w*|yet to|unexplored|untested)\b/i.test(body)
    && titles.some((t) => [...words].filter((w) => t.has(w)).length >= 3);
  const kept = [];
  const keptWords = [];
  const limit = MAX_SENTENCES[input.step] || 10;
  let sentences = 0;
  let number = "";   // a list number ("2.") that the sentence split left on its own; it goes back on its sentence
  for (let sentence of pieces) {
    if (/^\d{1,2}\.$/.test(sentence)) { number = sentence; continue; }
    const label = sentence.match(LABEL_START);
    const body = label ? sentence.slice(label[1].length).trim() : sentence;
    const cites = (body.match(/\[(\d+)\]/g) || []).map((c) => Number(c.slice(1, -1)));
    const bad = /\bPMID\b|\bdoi\b|10\.\d{4,9}\/|https?:\/\/|www\.|\d\s?%|\bp\s?[<=]\s?0?\.\d/i.test(body)
      || body.includes("\u2063BADREF\u2063")
      || META.test(body)
      || PROMPT_ECHO.test(sentence)
      || HOME_TREATMENT.test(body)
      || INVENTED_VERSE.test(body)
      || (NAMED_PAPER.test(body) && !cites.some((n) => evidence.has(n)))
      || (NAMED_TEXT.test(body) && TEXT_SAYS.test(body) && !cites.some((n) => n > input.studies.length && n <= total))
      || (input.step === "connections" && NAMED_CAUSE.test(body) && !cites.some((n) => evidence.has(n)))
      || (UNSUPPORTED.test(body) && !cites.some((n) => evidence.has(n)))
      || (label && /^C[.\u2024] Supported:/.test(label[1]) && !/none of the studies/i.test(body) && !cites.some((n) => evidence.has(n)));
    const words = wordsOf(body);
    const echo = words.size >= 4 && contextSentences.some((c) => overlap(words, c) >= 0.7);
    const denied = deniesListed(body, words);
    const repeat = words.size >= 3 && keptWords.some((w) => overlap(words, w) >= 0.6);
    if (bad || echo || denied || repeat || !body) {
      number = "";   // the list number belonged to the dropped sentence
      if (label && !kept.includes(label[1])) {
        kept.push(/^C[.\u2024] Supported:/.test(label[1]) ? "C. Supported: none of the studies found tests this yet." : label[1]);
      }
      continue;
    }
    const cleaned = body.replace(/\s*\[(\d+)\]/g, (all, n) => (Number(n) >= 1 && Number(n) <= total ? all : "")).replace(/\u2024/g, ".");
    kept.push(`${number && !label ? `${number} ` : ""}${label ? `${label[1]} ${cleaned}` : cleaned}`);
    number = "";
    keptWords.push(words);
    sentences += 1;
    if (sentences >= limit) break;
  }
  // A heading left with nothing after it before the next heading is removed (except C, which says why it is empty).
  const lines = [];
  for (let i = 0; i < kept.length; i += 1) {
    const isBare = new RegExp(`^(${LABELS})$`).test(kept[i]);
    const nextIsLabel = i + 1 >= kept.length || LABEL_START.test(kept[i + 1]);
    if (isBare && nextIsLabel) continue;
    if (/^\d{1,2}\.$/.test(kept[i])) continue;   // a list number left alone
    lines.push(kept[i]);
  }
  let out = lines.join(" ")
    .replace(new RegExp(`\\s*\\b(${LABELS})`, "g"), "\n$1")
    .replace(/\s+(?=(?:1[0-2]|[1-9])\.\s+[A-Z])/g, "\n")
    .trim();
  out = out.replace(/\u2024/g, ".");
  // A part name with nothing after it, where the model was cut off.
  out = out.replace(/\s*\b(?:Known|Not studied|Why|Study|Problem|Hypothesis|Gap|Method|Challenge):\s*(?=\n|$)/g, "").trim();
  if (out.length > 3500) out = `${out.slice(0, 3497).replace(/\s+\S*$/, "")}...`;
  if (input.step === "verdict") {
    const word = (out.match(/\b(NO-GO|GO|REVISE)\b/) || [])[1];
    if (!word) return "";
    out = out.replace(/^[\s\S]*?\b(NO-GO|GO|REVISE)\b[:.\s-]*/, "");
    return `${word}\n${out}`.trim();
  }
  if (input.step === "connections" && !input.verses.length) {
    out = `A. Classical: no classical verse was found for this topic.\n${out.replace(/^A\. Classical:[^\n]*\n?/m, "")}`.trim();
  }
  if (input.step === "connections" && out && input.verses.length && !/A\. Classical:/.test(out)) out = `A. Classical: see the verses listed in Step 1.\n${out}`;
  if (input.step === "connections" && !/B\. Hypothesis:\s*\S/.test(out)) {
    const idea = `B. Hypothesis: ${input.topic} may be linked to a process that can be measured in the body, such as inflammation, digestion or sleep. This is only an idea: choose one marker and test it.`;
    out = /\n?C\. Supported:/.test(out) ? out.replace(/\n?C\. Supported:/, `\n${idea}\nC. Supported:`) : `${out}\n${idea}`;
  }
  // The short question does not ask the model to judge the studies, so nothing is claimed about them here.
  if (input.step === "connections" && !/C\. Supported:/.test(out)) {
    out = `${out}\n${input.studies.length ? supportedLine(input.studies) : "C. Supported: none of the studies found tests this yet."}`.trim();
  }
  return out;
}

// Part C says which of the papers found to check the hypothesis against first. It does not say that they support it.
function supportedLine(studies) {
  const numbered = studies.map((item, index) => ({ kind: studyKind(item).toLowerCase(), cite: `[${index + 1}]` }));
  const cites = (list) => list.map((item) => item.cite).join("");
  const trials = numbered.filter((item) => /random/.test(item.kind));
  const clinical = numbered.filter((item) => !/random/.test(item.kind) && /clinical|case/.test(item.kind));
  if (trials.length) return `C. Supported: check the hypothesis first against the randomised trials found ${cites(trials)}.`;
  if (clinical.length) return `C. Supported: check the hypothesis first against the clinical papers found ${cites(clinical)}. No randomised trial was found.`;
  return `C. Supported: no clinical study was found. Start with the papers in Step 2 ${cites(numbered)}.`;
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

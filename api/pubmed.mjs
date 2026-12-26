// When the index has no study on the question's topic, PubMed itself is searched (NCBI E-utilities, no key needed).
// Only the English topic words of the question are sent: no user data, no e-mail, a generic tool name.
// Reviews, meta-analyses, guidelines and consensus statements on humans come first; then any human study.

import { ASK_WORDS, HINGLISH_FILLER, englishTokens, modernTerms } from "./lanes.mjs";

const EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils";
const TOOL = "anvesha";
const NOT_SCIENCE = new Set(["ayurveda", "ayurvedic", "ayurved", "good", "best", "better", "say", "says", "tell", "about", "according",
  "help", "helps", "way", "ways", "tips", "benefit", "benefits", "use", "uses", "role", "does", "what", "how", "why", "which", "kya",
  "hai", "classical", "text", "texts", "charaka", "sushruta", "verse", "verses",
  // A count is not a search term. "What are the three doshas?" asked PubMed for three[tiab] AND doshas[tiab], so every
  // paper had to contain the word "three" as well, and what came back changed from one call to the next.
  "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "ek", "do", "teen", "char", "paanch"]);

// "What does Ayurveda say about good sleep?" -> ["sleep"]; Brahma Muhurta -> its wake-time words.
export function pubmedTerms(question) {
  const extra = modernTerms(question).split(" ").filter(Boolean);
  if (extra.length) return ["chronotype", "circadian", "wake time"].filter((t) => extra.join(" ").includes(t.split(" ")[0]));
  const HINDI_EN = { haldi: "turmeric", adrak: "ginger", lahsun: "garlic", shahad: "honey", sahad: "honey", neend: "sleep", nind: "sleep",
    nidra: "sleep", kabz: "constipation", khansi: "cough", bukhar: "fever", dard: "pain", methi: "fenugreek", giloy: "tinospora" };
  return [...new Set(englishTokens(question).filter((w) => !NOT_SCIENCE.has(w) && !ASK_WORDS.has(w) && !HINGLISH_FILLER.has(w))
    .filter((w) => !/^(fayd|faayd|faid|labh|laabh|nuksa)/.test(w)).map((w) => HINDI_EN[w] || w))].slice(0, 4);
}

// [tiab] matches whole words and does not stem, so dosha[tiab] misses "doshas" and doshas[tiab] misses "Dosha". The
// reader's plural or singular should not decide which papers exist, so a one-word term is asked for in both forms.
function wordForms(term) {
  if (term.includes(" ")) return [`"${term}"[tiab]`];
  const other = term.endsWith("s") ? term.slice(0, -1) : `${term}s`;
  // Not below four letters: ojas would ask for oja[tiab], which is no word.
  const forms = other.length > 3 ? [term, other] : [term];
  return forms.map((w) => `${w}[tiab]`);
}

export function pubmedQuery(terms, { reviewsOnly = true } = {}) {
  if (!terms.length) return "";
  const asked = terms.map((t) => {
    const forms = wordForms(t);
    return forms.length > 1 ? `(${forms.join(" OR ")})` : forms[0];
  });
  const topic = asked.join(terms.length > 1 && terms.some((t) => t.includes(" ")) ? " OR " : " AND ");
  const kinds = '(systematic review[pt] OR meta-analysis[pt] OR guideline[pt] OR practice guideline[pt] OR consensus[ti])';
  return `(${topic}) AND humans[mh] AND english[la] AND hasabstract${reviewsOnly ? ` AND ${kinds}` : ""}`;
}

// PubMed takes 3 requests a second without a key; one that comes too soon (429) is sent once more after a short wait.
async function politeFetch(fetchImpl, url, options) {
  const response = await fetchImpl(url, options);
  if (response.status !== 429) return response;
  await new Promise((resolve) => setTimeout(resolve, 1200));
  return fetchImpl(url, options);
}

async function getJson(fetchImpl, url, ms) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), ms);
  try {
    const response = await politeFetch(fetchImpl, url, { signal: stop.signal, headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`PubMed HTTP ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}
async function getText(fetchImpl, url, ms) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), ms);
  try {
    const response = await politeFetch(fetchImpl, url, { signal: stop.signal });
    if (!response.ok) throw new Error(`PubMed HTTP ${response.status}`);
    return await response.text();
  } finally { clearTimeout(timer); }
}

const decode = (s) => String(s || "").replace(/<[^>]+>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"')
  .replace(/&#x?([0-9a-f]+);/gi, (m, n) => { const c = parseInt(n, m.includes("x") ? 16 : 10); return Number.isFinite(c) ? String.fromCodePoint(c) : ""; })
  .replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();

// Abstracts by PMID from efetch's XML (only <AbstractText>, first 600 characters).
export function abstractsFromXml(xml) {
  const out = new Map();
  for (const article of String(xml || "").split(/<PubmedArticle[\s>]/).slice(1)) {
    const pmid = (article.match(/<PMID[^>]*>(\d+)<\/PMID>/) || [])[1];
    const parts = [...article.matchAll(/<AbstractText[^>]*>([\s\S]*?)<\/AbstractText>/g)].map((m) => decode(m[1])).filter(Boolean);
    if (pmid && parts.length) out.set(pmid, parts.join(" ").slice(0, 600));
  }
  return out;
}

export function studiesFromSummary(summary, ids) {
  const result = summary && summary.result ? summary.result : {};
  return ids.map((id) => result[id]).filter((r) => r && typeof r === "object" && r.title).map((r) => {
    const doi = ((r.articleids || []).find((a) => a && a.idtype === "doi") || {}).value || null;
    const types = (r.pubtype || []).map((t) => String(t).toLowerCase());
    const study_type = types.some((t) => /meta-analysis/.test(t)) ? "meta_analysis" : types.some((t) => /systematic review/.test(t)) ? "systematic_review"
      : types.some((t) => /guideline|consensus/.test(t)) || /consensus|guideline/i.test(r.title) ? "guideline" : types.some((t) => /randomized/.test(t)) ? "rct"
      : types.some((t) => /review/.test(t)) ? "review" : null;
    return {
      title: decode(r.title).replace(/\.$/, ""),
      journal: decode(r.fulljournalname || r.source) || null,
      year: Number((String(r.pubdate || r.epubdate || "").match(/\d{4}/) || [])[0]) || null,
      authors: (r.authors || []).map((a) => a && a.name).filter(Boolean).slice(0, 6).join(", ") || null,
      pmid: String(r.uid || ""), doi, study_type, url: `https://pubmed.ncbi.nlm.nih.gov/${r.uid}/`, from_pubmed: true
    };
  });
}

// Up to `max` studies with short abstracts, or [] (never throws). `ms` is the time for each call.
export async function searchPubmed(question, { fetchImpl = globalThis.fetch, max = 3, ms = 8000, logger = console, topicQuery = "" } = {}) {
  const terms = pubmedTerms(question);
  if (!terms.length && !topicQuery) return { studies: [], findings: [], query: "" };
  try {
    let query = topicQuery || pubmedQuery(terms);
    const search = async (q) => getJson(fetchImpl, `${EUTILS}/esearch.fcgi?db=pubmed&retmode=json&sort=relevance&retmax=${max}&tool=${TOOL}&term=${encodeURIComponent(q)}`, ms);
    let ids = ((await search(query)).esearchresult || {}).idlist || [];
    if (!ids.length && terms.length) { query = pubmedQuery(terms, { reviewsOnly: false }); ids = ((await search(query)).esearchresult || {}).idlist || []; }
    ids = ids.filter((id) => /^\d{1,9}$/.test(id)).slice(0, max);
    if (!ids.length) return { studies: [], findings: [], query };
    const [summary, xml] = await Promise.all([
      getJson(fetchImpl, `${EUTILS}/esummary.fcgi?db=pubmed&retmode=json&tool=${TOOL}&id=${ids.join(",")}`, ms),
      getText(fetchImpl, `${EUTILS}/efetch.fcgi?db=pubmed&rettype=abstract&retmode=xml&tool=${TOOL}&id=${ids.join(",")}`, ms).catch(() => "")
    ]);
    const abstracts = abstractsFromXml(xml);
    const studies = studiesFromSummary(summary, ids).map((s, i) => ({ ...s, number: i + 1 }));
    const findings = studies.filter((s) => abstracts.has(s.pmid)).map((s) => ({ text: abstracts.get(s.pmid), source: s.number, kind: "abstract_from_pubmed" }));
    return { studies, findings, query };
  } catch (error) {
    logger.warn?.(`PubMed search failed: ${error?.message || error}`);
    return { studies: [], findings: [], query: "" };
  }
}

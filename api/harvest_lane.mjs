// Reference data harvested from the public databases, offered beside an answer.
//
// What this lane is NOT: support for anything the model says. The sentence check in the classical and modern lanes
// works on numbered passages, and these facts are not passages -- a molecular formula cannot support a claim about
// what Ayurveda holds. So these are shown as reference data with their source and licence, and nothing here is
// counted as evidence. That is the honest place for them.
//
// A serverless function cannot read the harvest database: it is not deployed, and the filesystem is read-only. So it
// reads api/data/harvest_index.json, which tools/harvest_sources.py --export writes and the deployment carries.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const INDEX = fileURLToPath(new URL("./data/harvest_index.json", import.meta.url));

let cached = null;

export function loadHarvest(path = INDEX) {
  if (cached && cached.path === path) return cached.body;
  let body = { terms: {}, about: {}, facts: [], source_licences: {} };
  try {
    const parsed = JSON.parse(readFileSync(path, "utf8"));
    if (parsed && typeof parsed === "object") {
      body = {
        terms: parsed.terms && typeof parsed.terms === "object" ? parsed.terms : {},
        facts: Array.isArray(parsed.facts) ? parsed.facts : [],
        about: parsed.about && typeof parsed.about === "object" ? parsed.about : {},
        source_licences: parsed.source_licences && typeof parsed.source_licences === "object" ? parsed.source_licences : {},
        generated: typeof parsed.generated === "string" ? parsed.generated : null,
      };
    }
  } catch {
    // No export shipped, or it is not readable: the lane simply has nothing to offer, which is not an error.
  }
  cached = { path, body };
  return body;
}

export function forgetHarvest() {
  cached = null;
}

// The words of a question, lowercased, with the punctuation taken off. Two-word names such as "withania somnifera"
// are matched against the whole question instead, because splitting would lose them.
function words(question) {
  return String(question || "").toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, " ").split(/\s+/).filter(Boolean);
}

const LINKS = {
  chembl: (id) => `https://www.ebi.ac.uk/chembl/compound_report_card/${encodeURIComponent(id)}/`,
  pubchem: (id) => `https://pubchem.ncbi.nlm.nih.gov/compound/${encodeURIComponent(id)}`,
  mondo: (id) => `https://monarchinitiative.org/disease/${encodeURIComponent(id)}`,
  clinicaltrials_gov: (id) => `https://clinicaltrials.gov/study/${encodeURIComponent(id)}`,
  ncbi_taxonomy: (id) => `https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=${encodeURIComponent(String(id).replace(/^txid/i, ""))}`,
  open_targets: (id) => `https://platform.opentargets.org/search?q=${encodeURIComponent(id)}`,
  lotus: (id) => `https://lotus.naturalproducts.net/compound/${encodeURIComponent(id)}`,
};

export function factLink(source, record) {
  const make = LINKS[source];
  if (!make || record === null || record === undefined || record === "") return null;
  try { return make(String(record)); } catch { return null; }
}

// One line a page may show: what the thing is, which sources hold it, under what licence, with a link each.
function presentable(fact, licences) {
  const sources = (Array.isArray(fact.sources) ? fact.sources : []).map((entry) => ({
    source: entry.source,
    name: licences[entry.source]?.name || entry.source,
    licence: licences[entry.source]?.licence || fact.licence || null,
    url: factLink(entry.source, entry.record),
  }));
  return {
    kind: fact.kind,
    id: fact.id || null,
    name: fact.name || null,
    detail: fact.detail || null,
    formula: fact.formula || null,
    inchikey: fact.inchikey || null,
    rank: fact.rank || null,
    status: fact.status || null,
    phase: fact.phase || null,
    sources,
  };
}

/**
 * The reference data this question reaches. Returns at most `max`, the kinds a reader can use first.
 * No scoring and no guessing: a fact is offered only when the question actually names it.
 */
export function harvestFacts(question, { store = null, max = 8 } = {}) {
  const body = store || loadHarvest();
  const terms = body.terms || {};
  const asked = String(question || "").toLowerCase();
  const seen = new Set();
  const hits = [];
  const take = (at) => {
    if (seen.has(at)) return;
    seen.add(at);
    const fact = body.facts[at];
    if (fact) hits.push(fact);
  };
  // A name of two or more words has to be looked for in the question as it stands.
  const said = words(question);
  for (const [term, places] of Object.entries(terms)) {
    if (term.includes(" ") && asked.includes(term)) places.forEach(take);
  }
  // What a record is ABOUT is matched the other way round as well: a trial's condition is stored as the registry
  // writes it, "type 2 diabetes mellitus (t2dm)", which a question asking about "type 2 diabetes" does not contain.
  // This is done only for the "about" map, never for names and titles -- a trial's title holds "trial of ayurveda",
  // and matching a phrase inside titles made a question about psoriasis return a coronary artery disease trial.
  const phrases = [];
  for (let size = 2; size <= 4; size += 1) {
    for (let at = 0; at + size <= said.length; at += 1) {
      const phrase = said.slice(at, at + size).join(" ");
      if (phrase.length >= 8) phrases.push(phrase);
    }
  }
  for (const [term, places] of Object.entries(body.about || {})) {
    if (asked.includes(term) || phrases.some((phrase) => term.includes(phrase))) places.forEach(take);
    else if (!term.includes(" ") && said.includes(term)) places.forEach(take);
  }
  for (const word of said) {
    if (terms[word]) terms[word].forEach(take);
    // "doshas" should still reach "dosha": the plural is the common way to ask.
    else if (word.endsWith("s") && terms[word.slice(0, -1)]) terms[word.slice(0, -1)].forEach(take);
  }
  // Two records with the same name and the same formula tell a reader nothing twice -- ChEMBL alone returns several
  // entries named "curcumin". They are shown once, keeping every source and its own record link. A different formula
  // is a different substance and stays separate: LOTUS's C27H30O11 "curcumin" is not ChEMBL's C21H20O6.
  const byName = new Map();
  for (const fact of hits) {
    const at = [fact.kind, String(fact.name || "").toLowerCase(), fact.formula || "", fact.id && !fact.formula ? fact.id : ""].join("|");
    const held = byName.get(at);
    if (!held) byName.set(at, { ...fact, sources: [...(fact.sources || [])] });
    else for (const source of fact.sources || []) {
      if (!held.sources.some((s) => s.source === source.source && s.record === source.record)) held.sources.push(source);
    }
  }
  const merged = [...byName.values()];

  // Trials and taxonomy answer a reader's question sooner than a molecular formula does.
  const order = { trial: 0, taxon: 1, disease: 2, compound: 3, drug: 4, target: 5, text: 6 };
  // Within a kind the one the question actually named comes first: asked "psoriasis", a reader wants psoriasis, not
  // "impaired intellectual development and psoriasis".
  const named = (fact) => (asked.includes(String(fact.name || "").toLowerCase()) ? 0 : 1);
  merged.sort((a, b) => (order[a.kind] ?? 9) - (order[b.kind] ?? 9)
    || named(a) - named(b)
    || String(a.name || "").length - String(b.name || "").length);
  return merged.slice(0, max).map((fact) => presentable(fact, body.source_licences || {}));
}

// What the page says above the list, so no reader takes these for evidence.
export const FACTS_NOTE =
  "Reference data from public databases, shown with its source and licence. It is not evidence for anything above, "
  + "and no claim here rests on it.";

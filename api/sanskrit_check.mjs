// Rule-based check over an OCR transcript. This does not correct words.
// Allowed lexicons: Vidyut (MIT), Cologne Monier-Williams (CC BY-SA 4.0),
// DCS (CC-BY 4.0), WHO 2022, NAMASTE, BIS IS 18706.
// Ayurjnanam (IIT Kanpur, CC BY-NC-SA) is refused even if a row is supplied.

export const ALLOWED_SOURCES = {
  vidyut: { name: "Vidyut", licence: "MIT" },
  cologne_mw: { name: "Monier-Williams via Cologne Digital Sanskrit Dictionaries", licence: "CC BY-SA 4.0" },
  dcs: { name: "Digital Corpus of Sanskrit", licence: "CC-BY 4.0" },
  who_2022: { name: "WHO International Standard Terminologies on Ayurveda 2022", licence: "as stated on the WHO record" },
  namaste: { name: "NAMASTE", licence: "as stated on the NAMASTE record" },
  bis_is_18706: { name: "BIS IS 18706", licence: "as stated on the BIS record" }
};

const REFUSED = /ayurjnanam|iit\s*kanpur|iitk/i;
const DEVA_WORD = /[\u0900-\u097F]+/g;

export function dandaSuggestion(text) {
  return String(text || "").replaceAll("||", "॥").replaceAll("|", "।");
}

export function analyseSanskrit(text, dictionary = []) {
  const source = String(text || "");
  const refused = [];
  const usable = [];
  for (const row of dictionary) {
    const id = String(row?.source_id || "");
    if (!row?.word || REFUSED.test(id) || REFUSED.test(String(row?.source_name || ""))) {
      if (row?.word) refused.push(id || "refused");
      continue;
    }
    if (!ALLOWED_SOURCES[id]) {
      refused.push(id || "unknown");
      continue;
    }
    usable.push(row);
  }
  const byWord = new Map(usable.map((row) => [String(row.word).normalize("NFC"), row]));
  const seen = new Set();
  const words = [];
  for (const match of source.matchAll(DEVA_WORD)) {
    const word = match[0].normalize("NFC");
    if (seen.has(word)) continue;
    seen.add(word);
    const hit = byWord.get(word);
    if (!hit) {
      words.push({
        word,
        status: "uncertain",
        corrected: false,
        note: "No match in the loaded allow-listed lexicons. Not corrected."
      });
      continue;
    }
    words.push({
      word,
      status: "matched",
      corrected: false,
      source_id: hit.source_id,
      source_name: ALLOWED_SOURCES[hit.source_id].name,
      licence: ALLOWED_SOURCES[hit.source_id].licence,
      devanagari: hit.devanagari || word,
      iast: hit.iast || null,
      sandhi_split: hit.sandhi_split || null,
      samasa_split: hit.samasa_split || null,
      dhatu: hit.dhatu || null,
      vibhakti: hit.vibhakti || null,
      grammar: hit.dhatu || hit.vibhakti ? "from lexicon row" : "not inferred"
    });
  }
  return {
    original: source,
    danda_suggestion: dandaSuggestion(source),
    danda_applied_to_original: false,
    words,
    uncertain_count: words.filter((item) => item.status === "uncertain").length,
    refused_sources: [...new Set(refused)],
    lexicon_loaded: usable.length > 0,
    note: usable.length
      ? "Grammar is taken only from a lexicon row. Unmatched words stay uncertain."
      : "No allow-listed lexicon is loaded. Every Devanagari word is uncertain. Nothing was auto-corrected."
  };
}

export function queriesFromTranscript(transcript, analysis, limit = 5) {
  const text = String(transcript || "");
  const chunk = text.split(/QUERIES:\s*/i)[1] || "";
  const fromModel = chunk
    .split(/\r?\n/)
    .map((line) => line.replace(/^[\s>*\-–\d.)]+/, "").trim())
    .filter((line) => line.length >= 8 && !/^queries:?$/i.test(line));
  const fromTerms = (analysis?.words || [])
    .filter((item) => item.status === "matched" && item.word)
    .map((item) => item.word);
  const merged = [];
  for (const query of [...fromModel, ...fromTerms]) {
    if (!merged.includes(query)) merged.push(query);
    if (merged.length === limit) break;
  }
  return merged;
}

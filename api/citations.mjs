// A chapter and verse number is checkable, so a wrong one is worse than none: a reader who knows the texts finds that
// "Carakasaṃhitā Cikitsāsthāna 15.10-11" is about grahaṇī, not ṣaṭkriyākāla, and stops trusting the rest of the page.
// AyurParam writes such references from its own memory, with verse numbers and full confidence, whether or not the
// search retrieved that passage. Here a reference the retrieved passages do not carry is taken out of the text.

// Accents off, lower case: Suśrutasaṃhitā and "Sushruta Samhita" are then the same word, so the lists below are ASCII.
const plain = (word) => String(word || "").normalize("NFD").replace(/[\u0300-\u036F]/g, "").toLowerCase().replace(/[.,;:]+$/, "");

// The works the index holds, by the forms a reference takes: prose, IAST, and the abbreviation that classical_refs
// uses (Ca. Sū. 21.61, Su. Ci. 9.71, AH Ci. 7.50).
const WORKS = new Map(Object.entries({
  caraka: ["ca", "cs", "caraka", "charaka", "carakasamhita", "charakasamhita"],
  sushruta: ["su", "ss", "susruta", "sushruta", "susrutasamhita", "sushrutasamhita"],
  ashtanga: ["ah", "as", "astanga", "ashtanga", "astangahrdaya", "ashtangahridaya", "astangahrdayasamhita", "astangasamgraha", "ashtangasangraha"],
  madhava: ["mn", "madhava", "madhavanidana"],
  bhavaprakasha: ["bp", "bhavaprakasa", "bhavaprakasha"],
  sharngadhara: ["sd", "sarngadhara", "sharngadhara", "sarngadharasamhita"],
  kashyapa: ["kc", "ks", "kasyapa", "kashyapa", "kasyapasamhita"]
}).flatMap(([key, forms]) => forms.map((form) => [form, key])));

// The divisions of a saṃhitā, likewise.
const SECTIONS = new Map(Object.entries({
  sutra: ["su", "sutra", "sutrasthana"],
  nidana: ["ni", "nidana", "nidanasthana"],
  vimana: ["vi", "vimana", "vimanasthana"],
  sharira: ["sa", "sarira", "sharira", "sarirasthana", "sharirasthana"],
  indriya: ["in", "indriya", "indriyasthana"],
  chikitsa: ["ci", "chi", "cikitsa", "chikitsa", "cikitsasthana", "chikitsasthana"],
  kalpa: ["ka", "kalpa", "kalpasthana"],
  siddhi: ["si", "siddhi", "siddhisthana"],
  uttara: ["u", "ut", "uttara", "uttaratantra", "uttarasthana"]
}).flatMap(([key, forms]) => forms.map((form) => [form, key])));

// Words that may stand inside a reference and carry no number of their own.
const FILLER = new Set(["samhita", "sthana", "tantra", "hrdaya", "hridaya", "samgraha", "sangraha", "nidana",
  "chapter", "adhyaya", "ch", "adh", "verse", "verses", "sloka", "slokas", "shloka", "shlokas", "v", "vv", "and", "of", "the"]);

const WORD = /[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]+\.?/g;

// Every reference the text claims, as {text, start, end, work, section, chapter}. A work name must be present: a bare
// number, a year, a PMID or a DOI is not a reference. Reading starts only at a work name, so a word in front of one
// ("described in Madhava Nidana, Chapter 25") cannot swallow the reference and hide it.
export function citationsIn(text) {
  const body = String(text || "");
  const words = [...body.matchAll(WORD)];
  const out = [];
  let after = -1;
  for (let i = 0; i < words.length; i += 1) {
    const work = WORKS.get(plain(words[i][0]));
    if (!work || words[i].index < after) continue;
    let section = null;
    let bad = false;
    let j = i + 1;
    for (; j < words.length && j <= i + 4; j += 1) {
      // Stop before stepping over the chapter number: "Chapter 15, verses 10-11" must not read "verses" as part of the
      // name and then start counting at 10, which would leave "-11" behind in the text.
      const gap = body.slice(words[j - 1].index + words[j - 1][0].length, words[j].index);
      if (/\d/.test(gap)) break;
      const word = plain(words[j][0]);
      const found = SECTIONS.get(word);
      if (found && !section) section = found;
      else if (!FILLER.has(word) && !found) { bad = true; break; }
    }
    if (bad && j === i + 1) continue;                       // the next word is prose: not a reference
    // The chapter must follow the work and its section words, with nothing else in between.
    const from = words[Math.min(j, words.length - 1)] ? words[j - 1].index + words[j - 1][0].length : body.length;
    const rest = body.slice(from);
    const number = /^[\s,]*(\d{1,3})(?:\s*[.:]\s*(\d{1,3}(?:\s*[-\u2013]\s*\d{1,3})?))?(?:\s*,?\s*(?:verses?|slokas?|shlokas?)\s*(\d{1,3}(?:\s*[-\u2013]\s*\d{1,3})?))?/i.exec(rest);
    if (!number || !number[1]) continue;
    const start = words[i].index;
    const end = from + number[0].length;
    out.push({ text: body.slice(start, end).trim(), start, end, work, section, chapter: Number(number[1]) });
    after = end;
  }
  return out;
}

// What the retrieved passages actually carry, as "work/section/chapter" and "work/chapter".
export function retrievedPlaces(refs) {
  const places = new Set();
  for (const ref of Array.isArray(refs) ? refs : []) {
    const name = plain(ref?.work).replace(/samhita$/, "");
    const work = WORKS.get(name) || WORKS.get(plain(ref?.work));
    // "Su. Ci. 9.71" reads work, then section, then chapter.verse. The first token is the work and must not be read as
    // a section: su is both Suśruta and Sūtrasthāna, sa both Śārīra and Śārṅgadhara, so a scan from the start turns
    // Su. Ci. into sutra. The section is the token after the work.
    const parts = String(ref?.reference || "").split(/[\s.]+/).filter(Boolean);
    const section = parts.slice(1).map((part) => SECTIONS.get(plain(part))).find(Boolean) || null;
    const chapter = Number((String(ref?.reference || "").match(/(\d{1,3})(?:\.\d+)?\s*$/) || [])[1]);
    if (!work || !Number.isFinite(chapter)) continue;
    places.add(`${work}/${section}/${chapter}`);
    places.add(`${work}/${chapter}`);
  }
  return places;
}

export const UNCHECKED_REFERENCE = "[reference removed: not among the retrieved passages]";

// Takes out every reference the retrieved passages do not carry. Returns the text and what was taken out.
export function withoutInventedCitations(text, refs) {
  const body = String(text || "");
  const places = retrievedPlaces(refs);
  const bad = citationsIn(body).filter((c) => !places.has(`${c.work}/${c.section}/${c.chapter}`) && !places.has(`${c.work}/${c.chapter}`));
  if (!bad.length) return { text: body, removed: [] };
  let out = "";
  let at = 0;
  for (const cite of bad) {
    out += body.slice(at, cite.start) + UNCHECKED_REFERENCE;
    at = cite.end;
  }
  return { text: (out + body.slice(at)).replace(/\s+([.,;])/g, "$1"), removed: bad.map((c) => c.text) };
}

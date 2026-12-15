// English prompt templates for Upload & Research. The user can edit every word.
// {{keywords}} is replaced with the keyword box (chapter, verse, work name).

export const TEMPLATES = [
  {
    id: "t1",
    title: "T1 OCR and clean-up",
    text: `You are reading a scanned PDF that may contain Sanskrit shlokas (Devanagari and IAST), Hindi and English. Perform OCR and clean-up only.

Rules:
- Transcribe every page in order. Keep the original wording. Do not translate, summarise, or add missing words.
- Keep each shloka line by line, in the same order as the page. Do not join two verses onto one line.
- Use Sanskrit orthography (vowel length, anusvara, visarga, conjuncts and inflected forms) to disambiguate OCR only when the scan supports it. Never replace an inflected form with its stem.
- Repair only obvious OCR damage: a broken Devanagari conjunct (a halant separated from the following consonant by a space or a stray Latin letter), a danda printed as "|" or "l", and a double danda printed as "||".
- If a conjunct is ambiguous, leave the damaged form and mark it [uncertain conjunct].
- Mark any illegible stretch as [illegible], with the page number. Do not guess the aksharas.
- Preserve verse numbers, chapter headings and punctuation that are actually printed.
- Do not modernise spelling and do not apply sandhi or samasa changes in this step.

Keywords from the user (work, chapter, verse), use only as a heading, not as text to invent:
{{keywords}}

End with this block, one query per line, drawn only from words you actually transcribed:
QUERIES:
- `
  },
  {
    id: "t2",
    title: "T2 Sanskrit normalisation",
    text: `You are reading a scanned PDF of Sanskrit, Hindi and English. After OCR, normalise Sanskrit terms beside the original. Do not replace the original line.

For each Sanskrit term or shloka line:
- Line A: the original, as printed (Devanagari and IAST kept as they appear).
- Line B: the same term in Devanagari and in IAST.
- Line C: sandhi split and samasa split, each piece labelled. If you are not sure of a split, write [uncertain split] and do not invent a boundary.
- Line D: dhatu and vibhakti only when the form is unambiguous. Otherwise write [uncertain grammar].

Do not translate the shloka into an interpretation. A short English gloss is allowed only if it is labelled "gloss" and kept separate from the original.
Do not use or cite Ayurjnanam (IIT Kanpur).

Keywords (work, sthana, shloka), as a heading only:
{{keywords}}

End with retrieval queries based only on the terms you listed:
QUERIES:
- `
  },
  {
    id: "t3",
    title: "T3 Term extraction",
    text: `Read the PDF and list Ayurveda terms. Do not write an essay.

For every term, one block:
- term, in the script printed on the page
- page number
- the verbatim line it came from, copied, not paraphrased
- Devanagari and IAST forms
- if the page prints a chapter or verse number, copy that number; if it does not, write "reference not printed"

Skip ordinary English function words. Keep plant names, dravya, dosha, srotas, kriya and procedure names.
Do not correct a term that you cannot read. Mark it [uncertain] and still give the verbatim line.
Do not use Ayurjnanam (IIT Kanpur).

Keywords:
{{keywords}}

End with one retrieval query per important term (maximum 5):
QUERIES:
- `
  },
  {
    id: "t4",
    title: "T4 Research queries",
    text: `Read the PDF and turn the passage into retrieval queries for a research engine. The engine searches classical passages and modern studies. It does not need a summary.

Produce 3 to 5 queries. Each query must:
- name a term that is actually printed in the PDF (Sanskrit, IAST or English)
- include the work, sthana or shloka when the page prints it, otherwise do not invent a verse number
- be a single line a librarian could type
- stay specific. Do not emit the single word "Ayurveda" as a query.

Also list the verbatim line each query came from, with the page number.
Do not answer the clinical question. Do not add citations that are not printed.
Do not use Ayurjnanam (IIT Kanpur).

Keywords to include when they match the page:
{{keywords}}

End exactly with the queries, one per line:
QUERIES:
- `
  },
  {
    id: "t5",
    title: "T5 Shloka index",
    text: `Read the PDF and index every shloka. Do not translate the verses.

For each shloka:
- the verse, line by line, in the script printed on the page
- page number
- chapter and verse reference only if those numbers are printed on the page. If they are not printed, write "reference not printed". Never guess a sutra number from memory.
- first and last words of the verse, so the line can be checked against the scan

Keep danda marks. If a danda is broken or missing, write [danda uncertain] at that point and do not invent a verse boundary.
Do not use Ayurjnanam (IIT Kanpur).

Keywords (for example Ashtanga Hridaya, sutrasthana, shloka):
{{keywords}}

End with one retrieval query per shloka (maximum 5), using the printed reference when there is one:
QUERIES:
- `
  }
];

export function templateById(id) {
  return TEMPLATES.find((item) => item.id === id) || null;
}

const SEARCH_TERMS_INSTRUCTION = `

After the transcript and any QUERIES block, add a final block named SEARCH_TERMS:
SEARCH_TERMS:
- <one IAST term>
- <one IAST term>

List 6 to 8 terms, one per line, including the printed work name, chapter name and main Ayurvedic terms when legible. Use IAST for Sanskrit words, transliterating only text that is visibly printed on the page. Do not use the supplied keywords or outside knowledge to invent terms. Skip unreadable words; never guess.`;

export function mergeKeywords(templateText, keywords) {
  const value = String(keywords || "").trim();
  return String(templateText || "").replaceAll("{{keywords}}", value || "(none)") + SEARCH_TERMS_INSTRUCTION;
}

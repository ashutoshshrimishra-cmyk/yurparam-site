# Six-question check: research gap and evidence map sections (2026-12-16)

What was run, and what it shows. Nothing here is an accuracy measurement.

## Method

1. Each question was sent once to the deployed site's `POST /api/chat` (`yurparam-site-liard.vercel.app`). The six payloads were saved.
2. The same six questions were typed into the deployed page in a headless browser (1366 px) to record what its sections show today.
3. The six saved payloads were replayed into the page from this branch (served locally), with `POST /api/literature` answering 502, which is what
   the deployed site answers (`{"error":"The literature service is unavailable right now. ..."}`). This is a test of the page code with real payloads,
   not a test of the deployed site: the deployed site does not have these changes.
4. Two more replays: a payload with no gaps and no records (empty states), and a literature answer that works (gap analysis present but withheld) to
   confirm the existing behaviour is unchanged.

## What the deployed answers contain

The deployed `/api/chat` payload has `gaps`, `gap_candidates`, `sources`, `classical_refs`, `withheld_records` and `lanes`. It has **no `evidence_matrix`**:
`api/chat.mjs` does not pass that field on, so the page cannot use it (not changed here: that file belongs to another session).
Classical `url` is `null` on the deployed RAG API (it predates the `url` change).

| Question | classical passages | studies shown | not displayed | `gaps` | `gap_candidates` |
|---|---|---|---|---|---|
| Ashwagandha for anxiety and sleep | 6 | 2 | 0 | 1 | 4 |
| Curcumin for osteoarthritis randomized trial | 6 | 4 | 0 | 1 | 5 |
| Triphala for constipation clinical trial | 6 | 0 (a later run of the same question on the deployed page showed 3) | 0 | 2 | 0 |
| Daily routine and sleep in Ayurveda | 6 | 4 | 0 | 1 | 6 |
| Vamana in Panchakarma | 2 | 3 | 2 | 1 | 4 |
| Shirodhara for anxiety clinical trial | 0 | 3 | 4 | 2 | 5 |

Retrieval varies from run to run, so counts for the same question can differ between calls.

## Before: the deployed page

For all six questions `/api/literature` returned 502 and:

- **Research Gap & Future Directions** showed only "The literature search could not be reached. Please try again." The gaps in the answer were not shown.
- **Search Coverage** showed the same sentence.
- **Evidence Map tab** was filled when the answer arrived (not on tab click): the three summary lines and 5 to 7 cards, all gap candidates, concept bridges
  or the search log. It listed no classical passage and no study.

## After: this branch, same payloads, literature answering 502

- **Research Gap & Future Directions**: the sentence "The literature search could not be reached. Please try again.", then "These gaps come from the records
  retrieved for this answer, not from the literature search. They are candidates from rules: no expert has reviewed them, and any threshold behind them is
  uncalibrated.", then every `gaps` string and every `gap_candidates` statement as a "Candidate" (Ashwagandha 5 items, Curcumin 6, Triphala 2, Daily routine 7,
  Vamana 5, Shirodhara 7).
- **Evidence Map tab**: filled when the answer arrives, with the tab still hidden (checked: the grid already held 2 to 9 cards before the tab was opened).
  It now starts with "Classical passages (N)" (work and reference, link when the payload has one; no passage text) and "Modern studies (N)" (title, journal,
  year, study type, links; no abstract), then "N record(s) not displayed" for licence-review records, then the gap candidates, bridges and search log.
  Shirodhara has no classical card because the answer has no classical passage.
- **Search Coverage** is unchanged ("could not be reached").
- No console errors in any run.
- **Empty payload** (no gaps, no records): "No research gap was derived for this question." with "This means the rules found none in the retrieved records.
  It was not found in the searched sources; that does not mean no research exists." The Evidence Map tab shows "No evidence map was derived for this question.
  No classical passage or modern record was found in the searched sources."
- **Literature answering with a gap analysis** (withheld case): the page shows the literature sections exactly as before; the fallback is not shown.

## Not done

- The deployed site was not changed and has not been re-tested with these changes (no deploy was asked for).
- The deployed `/api/literature` is still 502 (the RAG API has no `/literature` route), so the literature-based gap analysis itself could not be seen working.
- `evidence_matrix.studies` is used when the payload carries it (study design, matched by PMID); on the deployed site it is absent, so the study type comes from `sources[].study_type`.

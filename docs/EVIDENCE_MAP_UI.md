# Evidence Map UI ("Topic Map" tab)

The "Topic Map" tab in `explore.html` shows one topic map. It reads the static files written by
`tools/build_evidence_map.py`, one per topic, from `/assets/evidence_maps/<slug>.json`
(`assets/evidence-map.js`, `assets/evidence-map.css`). The topic list in the drop-down comes from
`assets/evidence_maps/index.json`.

Open it from the tab bar, or with `explore.html?map=<slug>` (for example `?map=nidra`).

## What is on the page

1. Topic title, the search terms the file records, its source note, the total count, and one count card per section:
   Classical references and Ayurveda research. There is no third section.
2. A knowledge map in SVG (no library): the topic in the centre, one node per branch, and two lane nodes under each branch
   (Classical references, Ayurveda research). Every node carries its counts in its label. A lane whose count is 0 is drawn dashed and
   says "not found". The drawing is 1280 units wide, so it is shown at about its own size on a 1366 px screen; on a phone it scrolls
   sideways inside its own box instead of widening the page.
3. Click a node (or press Enter on it) to open the records behind it. A branch shows both lanes; a lane node shows one; the
   centre node says that records are listed per branch and lane.
4. "Level of evidence": one bar per `study_types` entry, in the order of the file, with its count and its share.
5. "Research gap candidates" and "Candidate research questions", labelled as candidates and not findings. Empty lists say so in words.
6. "Insights": the file's sentences as given.

## The file (as written by `tools/build_evidence_map.py`)

```json
{
  "topic": "Nidra (Sleep)", "slug": "nidra", "terms": ["nidrā", "sleep"],
  "counts": { "classical": 177, "modern": 72, "total": 249 },
  "study_types": [ { "label": "Other", "n": 26 } ],
  "branches": [ { "id": "concept", "label": "Concept and classification", "classical": 11, "modern": 8, "children": [],
                  "records": { "classical": ["classical_cafe…"], "modern": ["42656935"] } } ],
  "gaps": [ { "statement": "…", "kind": "candidate" } ],
  "questions": [], "insights": ["…"], "source": "counted from the ANVESHA index; thresholds uncalibrated"
}
```

All field names are read in one function, `normalize()` in `assets/evidence-map.js`. If the generator changes, change that function.

- `counts.modern` is shown as "Ayurveda research".
- `children` is empty in every generated file and is not read. The two lane nodes under a branch are built from the branch's own
  `classical` and `modern` counts and `records` lists.
- A branch's two counts are shown as two numbers. They are never added, because one passage or paper can match several branches.
- The current files list at most 8 record ids per lane. The panel says "Listed in the file: N of M" with both numbers from the file.
- A record is one string. A string of digits is a PMID and links to PubMed. A `classical_…` string is a passage id: shown as it is, with
  "Passage id. The map file gives no reference or link for it." Nothing else about a record is shown, so no abstract or passage text
  can appear, in any lane.

## Rules the code follows

- Every number on screen is read from the file. Nothing is summed. A share in "Level of evidence" is shown only when the study types
  add up to `counts.modern` (every generated file does); otherwise the rows show no share and the note says why.
  Bar length is relative to the largest group and is not a percentage.
- A missing count is shown as a dash with "No count in the file", never as zero.
- Empty states: "No research gap was derived for this topic." (with: "This means the rules found none in the counted records. It does not
  mean there is none."), "No candidate research question was derived for this topic.", "No insight sentence is provided for this topic.",
  "No study types are given for this topic.", "This map has no branches.", "The map file lists no records for this node.",
  "Not found in the searched sources." (lane count 0).
- Gaps say "not findings", "not expert confirmed" and "Any threshold behind them is uncalibrated." Every gap is shown as a candidate,
  whatever its `kind` says.
- No wording that claims a treatment works, no doses, no treatment advice. The test checks the source, the CSS, the topic list and the tab markup.
- Links are https only; all text is inserted with `textContent`; a file name that is not a plain slug (`^[a-z0-9][a-z0-9_-]{0,63}$`) is never requested.

## Things to know about the data (from reading the generator, not measured here)

- Study-type labels are assigned by `study_kind()` in `tools/build_evidence_map.py` from words in the paper title. A paper with no
  such word is "Other" (the largest group in every file). Treat the bars as counts of title wording, not as a graded level of evidence.
- A record belongs to a branch if its text contains one of the branch's keywords. The branch keywords and the topic terms are plain
  substring matches, so the counts are matches, not relevance judgements.
- The generator writes `reference or chunk_id` for classical passages. In the current files every classical entry is a chunk id, so
  the panel cannot show a reference or link for it. If the generator starts writing readable references, they are shown as given.
- `gaps` and `questions` are empty in all 13 current files; the gap rules in the generator only fire in three cases.

## Adding a map

Write `assets/evidence_maps/<slug>.json` with the generator and add `{ "slug", "topic" }` to `assets/evidence_maps/index.json`.
`tests/node/evidence_map.test.mjs` fails if the list and the folder differ, and runs every file through the reader and the layout.

## Tests and checks

- `tests/node/evidence_map.test.mjs`: all 13 generated files (reading, counts, shares, layout inside the drawing and no overlap), a small
  hand-written map, bad input, empty map, lane count 0, record views, wording rules, slug validation, topic list.
- `tests/node/server.test.mjs`: asset content types, the evidence-map route, 404 for odd names, `/data/...` and traversal.
- Browser check (headless Chromium, 1366 px and 390 px): tab opens, topic list loads, nidra/dinacharya/vamana/agni load, nodes are clickable
  and keyboard-operable, PubMed links open in a new tab with `rel=noopener noreferrer`, an empty map and an unknown slug show their messages,
  text stays inside every node, no page-level horizontal overflow on a phone.

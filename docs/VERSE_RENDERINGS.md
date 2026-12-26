# English renderings of classical verses

## Why

The sentence check (`rag/evidence_config.json`: `support_basis: "cited_text"`, `min_support: 0.6`, `nli_mode: "off"`) decides
by word overlap between a sentence of the answer and the text cited for it. A classical passage's cited text is raw IAST:

```
yathā hanti pravṛddhatvān kuṣṭham āturam
```

An English answer overlaps that at about zero, so a sentence resting on a verse could almost never pass, whatever it said.
That is why nearly every answer carried "could not be checked against the retrieved passages" even when the verse did
support it. The modern lane had English on both sides and passed; the classical lane never could.

An English rendering of the same verse, made once and kept, gives the check something to compare.

## What a rendering is, and is not

A rendering is a **machine rendering**: made by a model, kept as a working aid.

- It is **never** a translation of record. The IAST stays above it on the page and is never replaced.
- The label on the page says who made it and when: *"Working English rendering, made by DeepSeek-V3.1 on 2026-12-26.
  Not a scholar's translation; the verse above is the source."* The same label is in the text the model and the check read.
- A scholar's correction replaces it: edit `english` in the store by hand, and nothing else needs to change.

## It cannot invent a reference

The model is given **one verse and nothing else**. Not the question, not the work's name, not its chapter. It is told, in
so many words, not to name any text, chapter, section or verse number. So it has nothing to build a false citation from.

Anything that still names a text and a chapter is thrown away before it is kept, by `citationsIn` from
`api/citations.mjs` — the same reader that takes invented references out of answers. A refusal, a stub, a model talking
about itself, and anything far too long for one verse are thrown away too (`checkRendering` in `tools/render_verses.mjs`).

## Off the request path

SambaNova's free tier is roughly 20 requests a day per model. A site that called it per question would spend that in an
afternoon and then answer worse than before. So the model never sits in a request: it fills a store that every later
request reads, and the store is committed.

- Store: `rag/verse_renderings.json`, keyed by work and reference (`susrutasamhita|suci971`).
- A verse already rendered is never sent again.
- A 429 means the day is spent: the run stops and keeps what it already made. The rest wait for tomorrow. A verse with
  no rendering yet simply has none, and the page works as it did before.

## Running it

Needs `SAMBANOVA_API_KEY` in the environment. It is never read in a request, never logged, and never committed.

```bash
# See which verses the demo questions retrieve, and what would be rendered, without spending a request.
node tools/render_verses.mjs --from-questions docs/demo_questions.txt --dry-run

# Render them, at most 20 in a run.
node tools/render_verses.mjs --from-questions docs/demo_questions.txt --limit 20

# Or render a list of verses directly: [{"work": "...", "reference": "...", "text": "..."}, ...]
node tools/render_verses.mjs --verses verses.json
```

Then commit `rag/verse_renderings.json`. Nothing else has to be deployed: the API reads the file.

## What is not done here

- Only verses that have been run through the tool have a rendering. The store ships empty.
- The renderings are not reviewed by a scholar. The label says so on every one.
- Whether the check now passes more classical claims is not measured here. It is measurable once the store has verses
  in it: ask the same question before and after and compare `model_status`.

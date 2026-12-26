# Filling the verse renderings without anyone running a command

The problem this solves: a working English rendering of a classical verse needs a model, the model needs a key, and
the key sits in this project's environment on Vercel and must stay there. Nobody should have to paste it anywhere,
and this repository must never hold it. So the model call happens where the key already is.

## How it works

`POST /api/render_verse` takes one verse and returns one working English rendering. The key is read from the
deployment's own environment; it never travels. `tools/fill_renderings.mjs` calls that route once per verse and
writes `rag/verse_renderings.json`, which is committed.

```bash
RENDER_VERSE_TOKEN=... node tools/fill_renderings.mjs --site https://<the site> --verses <file.json> --limit 25
```

`--verses` takes `[{work, reference, text}]`. The run can be stopped and started again: a verse already rendered is
not asked for a second time, and whatever was made is written even when a run stops early.

## What stops this route being a free way to use someone's paid account

1. **It is closed unless a token is set.** With `RENDER_VERSE_TOKEN` unset the route answers 503 and calls nothing.
   That is the safe direction to fail in: no deployment is ever accidentally open.
2. **A caller must send that exact token** in `x-render-token`, compared without leaking its length by timing.
3. **Only verse-shaped input is accepted** — Devanagari, or Latin carrying IAST diacritics. An English sentence is
   refused *before* the model is called, so the route cannot carry an instruction of somebody's choosing and cannot
   spend the allowance on one.
4. **One verse at a time**, with a cap on what it reads (1200 characters) and what it returns (700).

## What the rendering is, and is not

It is a model's working gloss, labelled that way everywhere it is shown, and never a scholar's translation.

The prompt forbids naming any text, chapter, verse or number, and a rendering that names one is **thrown away
rather than stored**. That rule exists for a specific fault: an answer once cited "Charaka Chikitsasthana 15.10-11"
for a passage that was in fact Suśruta Sūtrasthāna 21. A rendering that invents a citation is worse than no
rendering, so it is refused, the verse is reported as left out, and the run carries on.

A spent daily allowance (HTTP 429) stops the run rather than hammering the service.

## To set it up

1. Set `RENDER_VERSE_TOKEN` in the Vercel project's environment variables, to any long random string.
   `SAMBANOVA_API_KEY` is already there. Optionally `SAMBANOVA_MODEL` to choose the model.
2. Deploy, so `/api/render_verse` exists.
3. Run `tools/fill_renderings.mjs` from anywhere that can reach the site, and commit `rag/verse_renderings.json`.

Until step 1 is done the route answers 503 on purpose, and nothing can be rendered.

## What has been tested, and what has not

Tested: the route's own behaviour, with the model faked — the closed default, a wrong token, an English prompt
refused before any model call, a rendering naming a chapter thrown away, a good rendering returned labelled, a
spent allowance reported as spent, and that no reply or stored file ever carries the key. The whole chain was also
run over real HTTP, with `tools/fill_renderings.mjs` against the real handler on a local server.

**Not tested: a real call to SambaNova.** That needs the key, which is on Vercel and is not in any session here.
The first real run will be the first time the model itself answers this prompt.

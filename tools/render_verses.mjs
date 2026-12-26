#!/usr/bin/env node
// Fills rag/verse_renderings.json: one English rendering per classical verse, made once and kept for ever.
//
// This runs BY HAND, off the request path. The free tier is about 20 requests a day per model, which a live site would
// spend in an afternoon, so the model never sits in a request: it fills a store that every later request reads.
//
// The model is given ONE VERSE and nothing else. Not the question, not the work's name, and never a request for a
// chapter or verse number -- so it has nothing to invent a reference from. Anything that still names a text and a
// chapter is thrown away by the check below, which is the same reader used on answers (api/citations.mjs).
//
//   node tools/render_verses.mjs --verses verses.json            # [{work, reference, text}, ...]
//   node tools/render_verses.mjs --from-questions questions.txt  # ask the site, collect the verses it retrieves
//   node tools/render_verses.mjs --verses verses.json --limit 20 --dry-run
//
// Needs SAMBANOVA_API_KEY in the environment. A 429 means the day is spent: the run stops and leaves the rest for
// tomorrow, having written what it already made.

import { readFileSync, writeFileSync } from "node:fs";

import { citationsIn } from "../api/citations.mjs";
import { verseKey } from "../api/renderings.mjs";
import { SambanovaSpent, askSambanova } from "./sambanova_client.mjs";

export const STORE = new URL("../rag/verse_renderings.json", import.meta.url);
export const CANNOT = "CANNOT RENDER";

// One verse, no question, no work name, and an explicit refusal to invent.
export function renderPrompt(verse) {
  return `Render this verse from a classical Ayurvedic text into plain English.

Rules:
- Translate only what the verse itself says. Add nothing that is not in it.
- Do NOT name any text, chapter, section or verse number. Do not cite anything.
- Keep a technical term in IAST and put a short gloss in brackets after it, e.g. ojas (vital essence).
- One or two sentences. No preamble, no explanation of what you are doing.
- If the verse is too fragmentary to render, reply with exactly: ${CANNOT}

Verse (IAST): ${String(verse || "").trim()}`;
}

// What a rendering must be before it is kept.
export function checkRendering(text) {
  const body = String(text || "").trim().replace(/^["'`]+|["'`]+$/g, "");
  if (!body || body === CANNOT) return { ok: false, why: "the model could not render this verse" };
  if (body.length < 10) return { ok: false, why: "too short to be a rendering" };
  if (body.length > 700) return { ok: false, why: "too long to be a rendering of one verse" };
  // The same reader used on answers: a rendering that names a text and a chapter is a reference the model invented.
  const named = citationsIn(body);
  if (named.length) return { ok: false, why: `it names a reference (${named[0].text}), which no rendering should` };
  if (/\b(I (cannot|can't)|as an AI|here is|here's) /i.test(body)) return { ok: false, why: "it answers about itself, not the verse" };
  return { ok: true, text: body };
}

const arg = (name, argv) => {
  const at = argv.indexOf(name);
  return at === -1 ? null : argv[at + 1] ?? null;
};

async function versesFromQuestions(file, site, fetchImpl) {
  const questions = readFileSync(file, "utf8").split("\n").map((q) => q.trim()).filter(Boolean);
  const found = new Map();
  for (const question of questions) {
    const response = await fetchImpl(`${site.replace(/\/$/, "")}/api/chat`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data: [question] })
    });
    if (!response.ok) { process.stderr.write(`  ${question}: HTTP ${response.status}\n`); continue; }
    const payload = await response.json();
    for (const ref of payload.classical_refs || []) if (ref?.text) found.set(verseKey(ref), ref);
    process.stderr.write(`  ${question}: ${(payload.classical_refs || []).length} verse(s)\n`);
  }
  return [...found.values()];
}

export async function main(argv = process.argv.slice(2), { env = process.env, fetchImpl = globalThis.fetch, log = console } = {}) {
  const key = String(env.SAMBANOVA_API_KEY || "").trim();
  const dry = argv.includes("--dry-run");
  if (!key && !dry) { log.error("SAMBANOVA_API_KEY is not set"); return 2; }
  const limit = Number(arg("--limit", argv) || 20);

  let verses;
  if (arg("--verses", argv)) verses = JSON.parse(readFileSync(arg("--verses", argv), "utf8"));
  else if (arg("--from-questions", argv)) {
    const site = arg("--site", argv) || env.ANVESHA_SITE || "https://yurparam-site-liard.vercel.app";
    log.error(`Asking ${site} for the verses these questions retrieve:`);
    verses = await versesFromQuestions(arg("--from-questions", argv), site, fetchImpl);
  } else { log.error("give --verses <file> or --from-questions <file>"); return 2; }

  const store = JSON.parse(readFileSync(STORE, "utf8"));
  store.renderings = store.renderings || {};
  const todo = verses.filter((ref) => ref?.text && !store.renderings[verseKey(ref)]).slice(0, limit);
  log.error(`${verses.length} verse(s) given, ${todo.length} without a rendering, doing at most ${limit}.`);
  if (dry) { todo.forEach((ref) => log.error(`  would render ${verseKey(ref)}`)); return 0; }

  let made = 0;
  let spent = false;
  for (const ref of todo) {
    let written;
    try {
      written = await askSambanova(renderPrompt(ref.text), { fetchImpl, key, logger: log, maxTokens: 300 });
    } catch (error) {
      if (error instanceof SambanovaSpent) { log.error("the day's free requests are used up; stopping"); spent = true; break; }
      throw error;
    }
    if (!written) { log.error(`  ${verseKey(ref)}: no answer`); continue; }
    const checked = checkRendering(written.text);
    if (!checked.ok) { log.error(`  ${verseKey(ref)}: kept out, ${checked.why}`); continue; }
    store.renderings[verseKey(ref)] = {
      english: checked.text, model: written.model, made: new Date().toISOString().slice(0, 10),
      verse: String(ref.text).trim(), work: ref.work || null, reference: ref.reference || null
    };
    made += 1;
    log.error(`  ${verseKey(ref)}: ${checked.text.slice(0, 70)}`);
  }
  if (made) writeFileSync(STORE, `${JSON.stringify(store, null, 2)}\n`);
  log.error(`${made} rendering(s) written to rag/verse_renderings.json${spent ? "; the rest are left for tomorrow" : ""}.`);
  return 0;
}

if (import.meta.url === `file://${process.argv[1]}`) process.exit(await main());

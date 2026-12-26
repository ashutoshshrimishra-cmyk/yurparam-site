#!/usr/bin/env node
// Fills rag/verse_renderings.json by asking the deployed site's /api/render_verse for one verse at a time.
//
// Nobody has to hold the model key for this. The key is in the project's environment on Vercel; this tool only
// knows the site's address and the route's own token, and gets back text. Run it from anywhere that can reach the
// site -- a laptop, a CI job, a cloud session -- and commit what it writes.
//
//   RENDER_VERSE_TOKEN=... node tools/fill_renderings.mjs --site https://<the site> --verses rag/verses.json
//   RENDER_VERSE_TOKEN=... node tools/fill_renderings.mjs --site https://<the site> --limit 20
//
// --verses takes a JSON file of [{work, reference, text}]. With none, it reads whatever is already in the store and
// renders the entries that have a verse but no rendering yet, so a run can be stopped and picked up again.

import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname } from "node:path";

const STORE = "rag/verse_renderings.json";

const plain = (value) => String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "");
export const verseKey = (work, reference) => `${plain(work)}|${plain(reference)}`;

function readJson(path, fallback) {
  try { return JSON.parse(readFileSync(path, "utf8")); } catch { return fallback; }
}

function readStore() {
  const body = readJson(STORE, null);
  if (body && typeof body === "object" && body.renderings && typeof body.renderings === "object") return body;
  return {
    note: "Working English renderings of classical verses, one per verse, made by a model through the site's "
      + "/api/render_verse route. Not a scholar's translation. Written by tools/fill_renderings.mjs.",
    renderings: {},
  };
}

function writeStore(body) {
  body.updated = new Date().toISOString();
  mkdirSync(dirname(STORE), { recursive: true });
  writeFileSync(STORE, `${JSON.stringify(body, null, 1)}\n`, "utf8");
}

function arg(name, fallback = null) {
  const at = process.argv.indexOf(`--${name}`);
  return at > -1 && process.argv[at + 1] ? process.argv[at + 1] : fallback;
}

async function renderOne(site, token, verse, fetchImpl) {
  const response = await fetchImpl(`${site.replace(/\/+$/, "")}/api/render_verse`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-render-token": token },
    body: JSON.stringify({ verse: verse.text, work: verse.work, reference: verse.reference }),
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 429) return { spent: true, why: data.error || "the allowance is spent" };
  if (!response.ok) return { why: data.error || `HTTP ${response.status}` };
  return { english: data.english, model: data.model, made: data.made };
}

export async function fill({ site, token, verses, limit = 25, fetchImpl = globalThis.fetch, log = console.log } = {}) {
  const store = readStore();
  const counts = { made: 0, held: 0, refused: 0, failed: 0 };
  let stopped = "";
  for (const verse of verses.slice(0, limit)) {
    const key = verseKey(verse.work, verse.reference);
    if (store.renderings[key]?.english) { counts.held += 1; continue; }
    if (!String(verse.text || "").trim()) { counts.failed += 1; continue; }
    const out = await renderOne(site, token, verse, fetchImpl);
    if (out.spent) { stopped = out.why; break; }
    if (out.english) {
      store.renderings[key] = {
        work: verse.work, reference: verse.reference, english: out.english,
        model: out.model, made: out.made,
        note: "A model's working rendering, not a scholar's translation.",
      };
      counts.made += 1;
      log(`  rendered ${verse.work} ${verse.reference}`);
    } else {
      // A refusal is a finding about that verse, not a reason to stop the run.
      counts[out.why && /names a chapter|too long|refused|Devanagari/.test(out.why) ? "refused" : "failed"] += 1;
      log(`  left out ${verse.work} ${verse.reference}: ${out.why}`);
    }
  }
  // Whatever was made is kept, even when the run stopped early.
  writeStore(store);
  return { ...counts, stopped, total: Object.keys(store.renderings).length };
}

async function main() {
  const site = arg("site", process.env.RENDER_VERSE_SITE);
  const token = process.env.RENDER_VERSE_TOKEN;
  if (!site || !token) {
    console.error("Need --site <url> (or RENDER_VERSE_SITE) and RENDER_VERSE_TOKEN in the environment.");
    process.exit(2);
  }
  const path = arg("verses");
  const verses = path
    ? readJson(path, [])
    : Object.values(readStore().renderings).filter((entry) => entry.text && !entry.english);
  if (!verses.length) {
    console.log("No verse to render. Give --verses <file> with [{work, reference, text}].");
    return;
  }
  console.log(`Rendering up to ${arg("limit", "25")} of ${verses.length} verse(s) through ${site}`);
  const out = await fill({ site, token, verses, limit: Number(arg("limit", "25")) });
  console.log(`\nMade ${out.made}, already held ${out.held}, left out ${out.refused}, failed ${out.failed}.`);
  if (out.stopped) console.log(`Stopped early: ${out.stopped}`);
  console.log(`${STORE} now holds ${out.total} rendering(s).`);
}

if (import.meta.url === `file://${process.argv[1]}`) main();

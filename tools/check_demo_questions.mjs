#!/usr/bin/env node
// Runs every candidate sample question through the website's own /api/chat handler (so the second search for an empty lane is
// included) against the live retrieval API, counts what comes back, and keeps only the questions that returned results.
//
//   node --env-file=.env.local tools/check_demo_questions.mjs            measure, then write assets/demo_questions.json
//                                                                          and docs/demo_questions.md
//   node tools/check_demo_questions.mjs --list                           write docs/demo_questions.md as "not measured"
//                                                                          (no network)
//   options: --delay 1000 (ms between questions)  --max 40  --no-second-pass  --dry (print, write nothing)
//
// Needs AYURPARAM_RAG_API_URL (and AYURPARAM_RAG_TOKEN for a private Space) in the environment. Nothing from the environment is
// written to the output. The AyurParam summary switches are turned off for this run: lane counts do not depend on them.

import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const CANDIDATES = `${ROOT}tools/demo_question_candidates.json`;
const OUT_JSON = `${ROOT}assets/demo_questions.json`;
const OUT_MD = `${ROOT}docs/demo_questions.md`;
export const MAX_QUESTIONS = 40;
export const MIN_QUESTIONS = 20;
const FORBIDDEN = /\b(dose|doses|dosage|mg|milligrams?|treat|treats|treatment|cure|cures|prescri\w*|how much|how many)\b/i;

export function laneCounts(payload) {
  const lanes = payload?.lanes || {};
  return {
    modern: Array.isArray(payload?.sources) ? payload.sources.length : 0,
    classical: Array.isArray(payload?.classical_refs) ? payload.classical_refs.length : 0,
    notDisplayed: Number.isInteger(payload?.withheld_records?.count) ? payload.withheld_records.count : 0,
    secondPassModern: lanes.modern?.second_pass === true,
    secondPassClassical: lanes.classical?.second_pass === true
  };
}

export function isSafeCandidate(question) {
  return typeof question === "string" && question.trim().length > 0 && question.length <= 300 && !FORBIDDEN.test(question);
}

// One question through the real handler. Never throws: a failure is recorded in the row.
export async function measure(question, handler) {
  const res = { statusCode: null, payload: null, status(code) { this.statusCode = code; return this; }, json(body) { this.payload = body; }, setHeader() {} };
  const started = Date.now();
  try {
    await handler({ method: "POST", body: { data: [question] } }, res);
  } catch (error) {
    return { question, status: 0, error: String(error?.message || error).slice(0, 120), ms: Date.now() - started };
  }
  const ms = Date.now() - started;
  if (res.statusCode !== 200) return { question, status: res.statusCode, error: String(res.payload?.error || "").slice(0, 120), ms };
  return { question, status: 200, ...laneCounts(res.payload), mode: res.payload?.mode, emergency: Boolean(res.payload?.emergency), ms };
}

// "Returns results" = HTTP 200, not an emergency answer, and at least one study or classical passage shown.
export function returnsResults(row) {
  return row.status === 200 && !row.emergency && (row.modern > 0 || row.classical > 0);
}

// Kept rows: questions with both lanes first (they show the two columns), then the rest, each in candidate order; at most `max`.
export function pickQuestions(rows, max = MAX_QUESTIONS) {
  const ok = rows.filter(returnsResults);
  const both = ok.filter((row) => row.modern > 0 && row.classical > 0);
  const one = ok.filter((row) => !(row.modern > 0 && row.classical > 0));
  return [...both, ...one].slice(0, max);
}

export function buildJson(kept, meta) {
  return JSON.stringify({
    measured_at: meta.measuredAt,
    note: "Written by tools/check_demo_questions.mjs. Each question returned at least one study or classical passage from the retrieval API when measured; see docs/demo_questions.md.",
    questions: kept.map((row) => ({ q: row.question, modern: row.modern, classical: row.classical }))
  }, null, 2) + "\n";
}

const cell = (value) => String(value).replace(/\|/g, "\\|");

export function buildMarkdown(rows, meta) {
  const lines = ["# Sample questions for the chat and the explorer", ""];
  if (!meta.measuredAt) {
    lines.push("**Status: not measured yet.** No count below has been measured. Run the checker against the live retrieval API:", "",
      "```bash", "node --env-file=.env.local tools/check_demo_questions.mjs", "```", "",
      "It runs each candidate through the website's `/api/chat` handler, keeps only the questions that returned results, writes them to",
      "`assets/demo_questions.json` (the chips) and replaces this file with the measured counts.", "");
    lines.push("| # | Question | Kind | Modern studies | Classical passages |", "|---|---|---|---|---|");
    rows.forEach((row, i) => lines.push(`| ${i + 1} | ${cell(row.question)} | ${row.kind || ""} | not measured | not measured |`));
    return `${lines.join("\n")}\n`;
  }
  const kept = new Set(pickQuestions(rows, meta.max || MAX_QUESTIONS).map((row) => row.question));
  const ok = rows.filter(returnsResults).length;
  lines.push(`Measured ${meta.measuredAt} against the live retrieval API (\`AYURPARAM_RAG_API_URL\`), through the website's \`/api/chat\` handler.`,
    `Second search for an empty lane: ${meta.secondPass ? "on" : "off"}. AyurParam summary: off for this run (counts do not depend on it).`, "",
    `${rows.length} candidates, ${ok} returned results, ${kept.size} kept as chips (limit ${meta.max || MAX_QUESTIONS}).`,
    `${rows.length - ok} did not return results or failed and are not chips; they are listed below with the reason.`, "",
    "Counts are what the API returned for that question at that time: studies shown, classical passages shown, and licence-review records",
    "that are counted but not displayed. They say nothing about accuracy or about how much research exists. A lane with 0 means",
    "*not found in the searched sources*.", "");
  lines.push("| # | Question | Kind | Modern studies | Classical passages | Not displayed | 2nd search | Time (s) | Chip |", "|---|---|---|---|---|---|---|---|---|");
  rows.forEach((row, i) => {
    if (row.status !== 200) {
      lines.push(`| ${i + 1} | ${cell(row.question)} | ${row.kind || ""} | failed | failed | | | ${(row.ms / 1000).toFixed(1)} | no (HTTP ${row.status}${row.error ? `: ${cell(row.error)}` : ""}) |`);
      return;
    }
    const second = [row.secondPassModern ? "modern" : "", row.secondPassClassical ? "classical" : ""].filter(Boolean).join(" + ") || "no";
    lines.push(`| ${i + 1} | ${cell(row.question)} | ${row.kind || ""} | ${row.modern} | ${row.classical} | ${row.notDisplayed} | ${second} | ${(row.ms / 1000).toFixed(1)} | ${kept.has(row.question) ? "yes" : "no"} |`);
  });
  if (kept.size < MIN_QUESTIONS) {
    lines.push("", `Only ${kept.size} questions returned results; the target was ${MIN_QUESTIONS} to ${MAX_QUESTIONS}. Add candidates to \`tools/demo_question_candidates.json\` and run the checker again.`);
  }
  return `${lines.join("\n")}\n`;
}

async function main(argv) {
  const flag = (name) => argv.includes(name);
  const value = (name, fallback) => {
    const at = argv.indexOf(name);
    return at >= 0 && argv[at + 1] ? Number(argv[at + 1]) : fallback;
  };
  const candidates = JSON.parse(await readFile(CANDIDATES, "utf8")).questions;
  const unsafe = candidates.filter((row) => !isSafeCandidate(row.q));
  if (unsafe.length) throw new Error(`Candidate list has questions that are empty, too long, or ask for a dose or treatment: ${unsafe.map((r) => r.q).join(" | ")}`);
  const rows = candidates.map((row) => ({ question: row.q, kind: row.kind }));

  if (flag("--list")) {
    await writeFile(OUT_MD, buildMarkdown(rows, { measuredAt: null }), "utf8");
    console.log(`Wrote ${OUT_MD} (not measured).`);
    return;
  }
  if (!(process.env.AYURPARAM_RAG_API_URL || "").trim()) {
    throw new Error("AYURPARAM_RAG_API_URL is not set. Run with: node --env-file=.env.local tools/check_demo_questions.mjs");
  }
  const secondPass = !flag("--no-second-pass");
  const env = { ...process.env, AYURPARAM_CLASSICAL_SECOND_PASS: secondPass ? "1" : "", AYURPARAM_MODEL_WRITES_ANSWER: "", AYURPARAM_GROUNDED_ANSWER: "" };
  const { createChatHandler } = await import("../api/chat.mjs");
  const handler = createChatHandler({ env, logger: { error() {}, warn() {}, info() {} } });
  const delay = value("--delay", 1000);
  const max = Math.min(value("--max", MAX_QUESTIONS), MAX_QUESTIONS);
  const measured = [];
  for (const row of rows) {
    const result = { ...(await measure(row.question, handler)), kind: row.kind };
    measured.push(result);
    console.log(`${result.status === 200 ? `modern ${result.modern}  classical ${result.classical}` : `failed (${result.status} ${result.error || ""})`}  ${(result.ms / 1000).toFixed(1)}s  ${row.question}`);
    if (delay > 0) await new Promise((resolve) => setTimeout(resolve, delay));
  }
  const meta = { measuredAt: new Date().toISOString().slice(0, 16).replace("T", " ") + " UTC", secondPass, max };
  const kept = pickQuestions(measured, max);
  console.log(`\n${measured.filter(returnsResults).length} of ${measured.length} returned results; ${kept.length} kept.`);
  if (flag("--dry")) return;
  await writeFile(OUT_JSON, buildJson(kept, meta), "utf8");
  await writeFile(OUT_MD, buildMarkdown(measured, meta), "utf8");
  console.log(`Wrote ${OUT_JSON} and ${OUT_MD}.`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  main(process.argv.slice(2)).catch((error) => {
    console.error(String(error?.message || error));
    process.exitCode = 1;
  });
}

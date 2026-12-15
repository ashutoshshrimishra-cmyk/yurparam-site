// Check OCR text without correcting words. Restricted or unlicensed sources are not loaded.

import { spawn } from "node:child_process";
import { access } from "node:fs/promises";
import { fileURLToPath } from "node:url";

export const SOURCE_CATALOG = {
  vidyut: {
    name: "Vidyut",
    licence: "MIT software; source-specific data licences",
    attribution: "Vidyut by Ambuda; bundled data sources as listed in the adjacent notices"
  },
  cologne_mw: {
    name: "Monier-Williams standalone headwords",
    licence: "CC BY-NC-SA 3.0 (upstream mwheader.xml)",
    attribution: "Monier-Williams, Sanskrit-English Dictionary (1899), digitized by the Cologne Digital Sanskrit Dictionaries"
  },
  dcs: {
    name: "Digital Corpus of Sanskrit word-form list",
    licence: "CC BY 4.0",
    attribution: "Digital Corpus of Sanskrit (DCS)"
  },
  who_2022: {
    name: "WHO International Standard Terminologies on Ayurveda 2022",
    licence: "CC BY-NC-SA 3.0 IGO",
    attribution: "WHO International Standard Terminologies on Ayurveda (2022)"
  },
  namaste: {
    name: "NAMASTE",
    licence: "No published licence found",
    attribution: "Ministry of Ayush, Government of India"
  },
  bis_is_18706: {
    name: "BIS IS 18706",
    licence: "Licence not verified",
    attribution: "Bureau of Indian Standards, IS 18706"
  }
};

const REFUSED = /ayurjnanam|iit\s*kanpur|iitk/i;
const DEVA_WORD = /[\u0900-\u097F]+/g;
const CHECKER_PATH = fileURLToPath(new URL("../tools/sanskrit_check.py", import.meta.url));

function sourceStatus(id, loaded = false, detail = "") {
  const source = SOURCE_CATALOG[id];
  return {
    id,
    name: source.name,
    licence: source.licence,
    attribution: source.attribution,
    status: loaded ? "loaded" : "missing",
    detail
  };
}

function sourceDetails(loadedIds = []) {
  const loaded = new Set(loadedIds);
  return [
    sourceStatus("vidyut", loaded.has("vidyut"), loaded.has("vidyut")
      ? "Morphological analyses loaded."
      : "Install vidyut and configure VIDYUT_DATA."),
    sourceStatus("cologne_mw", false, "No standalone SLP1/Devanagari headword list is loaded. Vidyut's aggregate data draws on this source; its upstream header says CC BY-NC-SA 3.0, not CC BY-SA 4.0."),
    sourceStatus("dcs", loaded.has("dcs"), "Optional word-form list is not installed."),
    sourceStatus("who_2022", false, "Not loaded: the recorded licence is non-commercial; redistribution permission is required."),
    sourceStatus("namaste", false, "Not loaded: no redistribution licence is recorded."),
    sourceStatus("bis_is_18706", loaded.has("bis_is_18706"), "Terminology file is not installed.")
  ];
}

function addCheckerUnavailable(report, detail) {
  const vidyut = report.source_status.find((source) => source.id === "vidyut");
  vidyut.detail = detail;
  report.missing_lexicons = report.source_status
    .filter((source) => source.status !== "loaded")
    .map((source) => source.name);
  return report;
}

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
    if (REFUSED.test(id) || !SOURCE_CATALOG[id] || ["cologne_mw", "who_2022", "namaste", "bis_is_18706"].includes(id)) {
      refused.push(id || "unknown");
      continue;
    }
    usable.push(row);
  }
  const byWord = new Map(usable.map((row) => [String(row.word).normalize("NFC"), row]));
  const words = [];
  for (const match of source.matchAll(DEVA_WORD)) {
    const word = match[0].normalize("NFC");
    const hit = byWord.get(word);
    if (!hit) {
      words.push({
        word,
        status: usable.length ? "uncertain" : "unavailable",
        corrected: false,
        note: usable.length
          ? "No match in the loaded allow-listed lexicons. Not corrected."
          : "No lexicon is loaded. This word has not been assessed."
      });
      continue;
    }
    words.push({
      word,
      status: "matched",
      corrected: false,
      lemma: hit.lemma || hit.stem || null,
      source_id: hit.source_id,
      source_name: SOURCE_CATALOG[hit.source_id].name,
      licence: SOURCE_CATALOG[hit.source_id].licence,
      devanagari: hit.devanagari || word,
      iast: hit.iast || null,
      sandhi_split: hit.sandhi_split || null,
      samasa_split: hit.samasa_split || null,
      dhatu: hit.dhatu || null,
      vibhakti: hit.vibhakti || null,
      grammar: hit.dhatu || hit.vibhakti ? "from lexicon row" : "not inferred"
    });
  }
  const loadedIds = [...new Set(usable.map((row) => row.source_id))];
  const source_status = sourceDetails(loadedIds);
  const loadedSources = source_status.filter((source) => source.status === "loaded");
  const missing_lexicons = source_status
    .filter((source) => source.status !== "loaded")
    .map((source) => source.name);
  return {
    original: source,
    danda_suggestion: dandaSuggestion(source),
    danda_applied_to_original: false,
    words,
    recognised_count: words.filter((item) => item.status === "matched").length,
    total_count: words.length,
    uncertain_count: words.filter((item) => item.status === "uncertain").length,
    refused_sources: [...new Set(refused)],
    lexicon_loaded: usable.length > 0,
    source_status,
    missing_lexicons,
    attribution_line: loadedSources.length
      ? `Lexicon attribution: ${loadedSources.map((source) => `${source.attribution} (${source.licence})`).join("; ")}.`
      : "Lexicon attribution: no source data was loaded.",
    note: usable.length
      ? "Grammar is taken only from a lexicon row. Unmatched words stay uncertain."
      : "No lexicon is loaded. Words are unassessed, not marked uncertain. Nothing was auto-corrected."
  };
}

export async function analyseSanskritWithVidyut(text, { env = process.env } = {}) {
  const unavailable = (detail) => addCheckerUnavailable(analyseSanskrit(text), detail);
  try {
    await access(CHECKER_PATH);
  } catch (error) {
    if (error.code === "ENOENT") return unavailable("The Sanskrit checker is not included in this runtime.");
    throw new Error(`Could not access the Sanskrit checker: ${error.message}`);
  }

  const python = String(env.PYTHON || process.env.PYTHON || "python3");
  const childEnv = { ...process.env };
  for (const key of ["VIDYUT_DATA"]) {
    if (env[key]) childEnv[key] = String(env[key]);
  }

  return new Promise((resolve, reject) => {
    const child = spawn(python, [CHECKER_PATH, "-", "--json-stdout"], { env: childEnv, stdio: ["pipe", "pipe", "pipe"] });
    let stdout = "";
    let stderr = "";
    let totalBytes = 0;
    const maxOutputBytes = 6 * 1024 * 1024;
    const timer = setTimeout(() => child.kill("SIGKILL"), 30_000);
    child.stdout.on("data", (chunk) => {
      totalBytes += chunk.length;
      if (totalBytes > maxOutputBytes) child.kill("SIGKILL");
      else stdout += chunk;
    });
    child.stderr.on("data", (chunk) => { stderr = (stderr + chunk.toString("utf8")).slice(-4096); });
    child.on("error", (error) => {
      clearTimeout(timer);
      if (error.code === "ENOENT") {
        resolve(unavailable("Python is not installed in this runtime."));
      } else {
        reject(new Error(`Could not start the Sanskrit checker: ${error.message}`));
      }
    });
    child.on("close", (code, signal) => {
      clearTimeout(timer);
      if (code !== 0) {
        if (stderr.includes("No such file or directory")) {
          resolve(unavailable("The Sanskrit checker is not included in this runtime."));
          return;
        }
        reject(new Error(`Sanskrit checker exited with ${signal || `code ${code}`}${stderr.trim() ? `: ${stderr.trim()}` : ""}`));
        return;
      }
      try {
        resolve(JSON.parse(stdout));
      } catch {
        reject(new Error("Sanskrit checker returned invalid JSON."));
      }
    });
    child.stdin.on("error", (error) => reject(new Error(`Could not send OCR text to the Sanskrit checker: ${error.message}`)));
    child.stdin.end(String(text || ""), "utf8");
  });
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

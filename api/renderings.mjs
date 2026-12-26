// The sentence check decides by word overlap between the answer and the cited text (rag/evidence_config.json:
// support_basis "cited_text", min_support 0.6, nli_mode "off"). A classical passage's cited text is raw IAST --
// "yathā hanti pravṛddhatvān kuṣṭham āturam" -- so an English answer overlaps it at about zero and the classical lane
// can almost never pass. That is why nearly every answer carries "could not be checked against the retrieved
// passages". An English rendering of the same verse, made once and kept, gives the check something to match.
//
// A rendering is a MACHINE RENDERING, never a translation of record. The IAST stays beside it, the model and the date
// it was made travel with it, and a scholar's correction replaces it.

import { readFileSync } from "node:fs";

const plain = (word) => String(word || "").normalize("NFD").replace(/[\u0300-\u036F]/g, "").toLowerCase().replace(/[\s.,;:]+/g, "");

// A verse is keyed by its work and its reference together: "Su. Ci. 9.71" already names the work, but a reference from
// another edition may not, so both are used.
export const verseKey = (ref) => `${plain(ref?.work)}|${plain(ref?.reference)}`;

let cache;

export function loadRenderings(path = new URL("../rag/verse_renderings.json", import.meta.url)) {
  if (cache) return cache;
  try {
    const body = JSON.parse(readFileSync(path, "utf8"));
    cache = body && typeof body.renderings === "object" && body.renderings ? body.renderings : {};
  } catch {
    cache = {};                      // no store yet, or it cannot be read: the page works exactly as it does today
  }
  return cache;
}

export const forgetRenderings = () => { cache = undefined; };

// Adds `rendering`, `rendering_model` and `rendering_made` to each verse that has one. The verse's own text is never
// touched: the page shows the IAST, and the rendering goes beside it under its own label.
export function withRenderings(refs, store = loadRenderings()) {
  if (!Array.isArray(refs)) return refs;
  return refs.map((ref) => {
    const held = ref && store[verseKey(ref)];
    if (!held || typeof held.english !== "string" || !held.english.trim()) return ref;
    return { ...ref, rendering: held.english.trim(), rendering_model: held.model || null, rendering_made: held.made || null };
  });
}

// What the model and the sentence check are given for a verse: the IAST, then the rendering under a label that says
// what it is. The check matches the answer against this whole text, so the English is what makes a classical claim
// checkable at all.
export function passageTextFor(ref) {
  const verse = String(ref?.text || "").trim();
  const english = String(ref?.rendering || "").trim();
  if (!english) return verse;
  return `${verse}\nWorking English rendering (made by a model, not a scholar's translation): ${english}`;
}

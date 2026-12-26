// Mādhavanidāna chapters: a named disease gets its own chapter, as a reference and a link, with no verse text.
import test from "node:test";
import assert from "node:assert/strict";
import { CHAPTERS, nidanaChapters } from "../../api/nidana.mjs";
import { numberedPassages } from "../../api/lanes.mjs";
import { verseSummary } from "../../api/topic.mjs";

test("a named disease gets its chapter", () => {
  const [ref] = nidanaChapters("research gap in amavata");
  assert.equal(ref.reference, "MN 25.1-12 (āmavātanidānam)");
  assert.equal(ref.text, "");
  assert.match(ref.url, /^https:\/\/sushrutaproject\.github\.io\/eTexts\/eMadhava\/nidanas\/25-amavatanidanam\/$/);
  assert.match(nidanaChapters("sandhigata vata")[0].reference, /^MN 22\./);
});

test("a word that only looks like a disease gets none", () => {
  for (const q of ["What is ama?", "amla benefits", "Dinacharya", "What is agni?", "rheumatoid arthritis", "sciatica", "diabetes"]) assert.deepEqual(nidanaChapters(q), []);
});

test("no name points to two chapters", () => {
  const names = CHAPTERS.flatMap((item) => item.names);
  assert.equal(new Set(names).size, names.length);
});

test("a chapter is a passage the model can cite, but is not counted as a verse", () => {
  const refs = nidanaChapters("amavata");
  const { items } = numberedPassages({ sources: [], classical_refs: refs });
  assert.equal(items.length, 1);
  assert.match(items[0].text, /joints/);
  assert.equal(verseSummary(refs), "");
});

import test from "node:test";
import assert from "node:assert/strict";
import { TERMS, termsIn, termsPubmed } from "../../api/terms.mjs";
import { chapterTopic, classicalQuery } from "../../api/lanes.mjs";

test("every line of the word table is complete, and no spelling is in it twice for different search words", () => {
  for (const term of TERMS) {
    assert.ok(term.names.length && term.iast.length, term.names[0]);
    assert.ok(term.names.every((n) => /^[a-z]+$/.test(n)), term.names.join(" "));
  }
  const names = TERMS.flatMap((t) => t.names);
  assert.deepEqual(names.filter((n, i) => names.indexOf(n) !== i), []);
});

test("topics that had no Sanskrit search words now have them", () => {
  for (const w of ["gridhrasi", "arsha", "arjuna", "manjistha", "pcos", "migraine", "vicharchika", "bhagandara", "gandusha", "shatkriyakala"]) {
    assert.ok(classicalQuery(`What is ${w}?`), w);
  }
});

test("a spelling is matched as a whole word only", () => {
  assert.deepEqual(termsIn("malaria and national health"), []);
  assert.equal(termsIn("Is arjuna good for the heart?").length, 1);
});

test("the PubMed query names the topic, Ayurveda, and both topics when two are asked", () => {
  const q = termsPubmed(termsIn("ashwagandha for infertility"));
  assert.match(q, /withania\[tiab\]/);
  assert.match(q, /\) AND \(.*infertility\[tiab\]/);
  assert.match(q, /ayurved\*\[tiab\]/);
  assert.equal(termsPubmed([]), "");
});

test("Ritucharya has its own chapters too", () => {
  assert.ok(chapterTopic("What is ritucharya?"));
  assert.ok(chapterTopic("rutucharya"));
  assert.equal(chapterTopic("What is prakriti?"), null);
});

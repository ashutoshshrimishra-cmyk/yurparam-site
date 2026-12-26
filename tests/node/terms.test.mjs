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

test("PubMed is asked once more when it says too many requests", async () => {
  const { searchPubmed } = await import("../../api/pubmed.mjs");
  let calls = 0;
  const fetchImpl = async (url) => {
    calls += 1;
    if (calls === 1) return { ok: false, status: 429 };
    if (url.includes("esearch")) return { ok: true, status: 200, json: async () => ({ esearchresult: { idlist: ["5"] } }) };
    if (url.includes("esummary")) return { ok: true, status: 200, json: async () => ({ result: { 5: { uid: "5", title: "T", pubdate: "2020" } } }) };
    return { ok: true, status: 200, text: async () => "" };
  };
  const out = await searchPubmed("sleep", { fetchImpl, logger: { warn() {} } });
  assert.equal(out.studies.length, 1);
});

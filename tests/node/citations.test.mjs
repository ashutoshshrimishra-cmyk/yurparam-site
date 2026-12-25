import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { UNCHECKED_REFERENCE, citationsIn, retrievedPlaces, withoutInventedCitations } from "../../api/citations.mjs";

// Question 4 of a scholar's test: "Explain the six stages of Shatkriyakala... which classical text and chapter
// describes this?" The answer named "Charaka Chikitsasthana, Chapter 15, verses 10-11" with full confidence. That
// chapter is about grahaṇī; ṣaṭkriyākāla is Suśruta Sūtrasthāna 21. Nothing had been retrieved to support either.
describe("a reference the search did not retrieve", () => {
  it("is taken out of the answer", () => {
    const out = withoutInventedCitations(
      "Shatkriyakala is described in Charaka Samhita, Chikitsasthana, Chapter 15, verses 10-11.", []);
    assert.deepEqual(out.removed, ["Charaka Samhita, Chikitsasthana, Chapter 15, verses 10-11"]);
    assert.equal(out.text, `Shatkriyakala is described in ${UNCHECKED_REFERENCE}.`);
    assert.ok(!/15/.test(out.text), "no chapter or verse number is left behind");
  });

  it("is taken out in its abbreviated form too", () => {
    const out = withoutInventedCitations("Ca. Chi. 15.10 describes this.", []);
    assert.deepEqual(out.removed, ["Ca. Chi. 15.10"]);
  });

  it("is taken out even when a word stands in front of it", () => {
    // Reading starts at the work name: "described in" must not swallow the reference and hide it.
    const out = withoutInventedCitations("Amavata is first described in Madhava Nidana, Chapter 25.", []);
    assert.deepEqual(out.removed, ["Madhava Nidana, Chapter 25"]);
  });

  it("goes, while a reference the search did retrieve stays", () => {
    const refs = [{ work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61" }];
    const out = withoutInventedCitations("Caraka Sutrasthana 21.61 praises sleep, and Ca. Chi. 15.10 does not.", refs);
    assert.deepEqual(out.removed, ["Ca. Chi. 15.10"]);
    assert.match(out.text, /^Caraka Sutrasthana 21\.61 praises sleep/);
  });

  it("is judged on the chapter, not only the work", () => {
    const refs = [{ work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61" }];
    assert.deepEqual(withoutInventedCitations("Caraka Sutrasthana 30 says so.", refs).removed, ["Caraka Sutrasthana 30"]);
    assert.deepEqual(withoutInventedCitations("Caraka Sutrasthana 21 says so.", refs).removed, []);
  });
});

describe("what is not a reference", () => {
  const untouched = (text) => assert.deepEqual(withoutInventedCitations(text, []), { text, removed: [] });

  it("leaves ordinary prose alone", () => {
    untouched("Vata, Pitta and Kapha are the three doshas.");
    untouched("Prana Vata is located in the head and chest.");
  });

  it("leaves a year, a PMID and a DOI alone", () => {
    untouched("An editorial (2026) on this question: Exploring the Prakriti of Stroke Patients.");
    untouched("See PMID 12345678 and DOI 10.7759/cureus.102368.");
  });

  it("leaves a number that follows an ordinary word alone", () => {
    untouched("The patient slept 7 hours in group 2.");
  });
});

describe("reading what the retrieved passages carry", () => {
  it("matches the abbreviation in classical_refs against the prose name", () => {
    const places = retrievedPlaces([{ work: "Suśrutasaṃhitā", reference: "Su. Ci. 9.71" }]);
    assert.ok(places.has("sushruta/chikitsa/9"));
    assert.ok(places.has("sushruta/9"));
  });

  it("ignores a passage with no usable reference", () => {
    assert.equal(retrievedPlaces([{ work: "Unknown work", reference: "" }, null]).size, 0);
  });

  it("reads the work, the section and the chapter out of a claim", () => {
    assert.deepEqual(citationsIn("See Ashtanga Hridaya Chikitsasthana 7.50.").map((c) => [c.work, c.section, c.chapter]),
      [["ashtanga", "chikitsa", 7]]);
  });
});

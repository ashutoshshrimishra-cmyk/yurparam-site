/* The chat drawer lives in assets/explore.js, which needs a canvas at load, so the one function under test is lifted
   out of the shipped file and run as it stands. Renaming or reshaping it fails this test rather than skipping it. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

const SRC = readFileSync(new URL("../../assets/explore.js", import.meta.url), "utf8");

function load() {
  const found = /\n {2}function noStudyLine\(payload\) \{[\s\S]*?\n {2}\}\n/.exec(SRC);
  assert.ok(found, "assets/explore.js should define noStudyLine(payload)");
  return new Function(`${found[0]}; return noStudyLine;`)();
}

describe("chat drawer: what it says when no study is listed", () => {
  it("says only that the searched sources held none, never that no research exists", () => {
    const noStudyLine = load();
    assert.equal(noStudyLine({ search_stats: { studies_found: 0, studies_shown: 0, studies_off_topic: 0, passages_found: 4 } }),
      "No modern study for this question was found in the sources that were searched.");
  });

  it("says so when one study was found and set aside", () => {
    /* Reported from the live drawer: "What does Ayurveda say about good sleep?" returned one study from the API and
       the panel still stated that none was found. api/topic.mjs had set it aside as being about another topic. */
    const noStudyLine = load();
    assert.equal(noStudyLine({ search_stats: { studies_found: 1, studies_shown: 0, studies_off_topic: 1, passages_found: 4 } }),
      "One study matched a word of your question but was about another topic, so it is not shown.");
  });

  it("counts them when several were set aside", () => {
    const noStudyLine = load();
    assert.equal(noStudyLine({ search_stats: { studies_found: 3, studies_shown: 0, studies_off_topic: 3, passages_found: 0 } }),
      "3 studies matched a word of your question but were about another topic, so they are not shown.");
  });

  it("falls back to the plain sentence when the payload carries no counts", () => {
    const noStudyLine = load();
    for (const payload of [undefined, null, {}, { search_stats: null }, { search_stats: { studies_off_topic: "2" } }]) {
      assert.equal(noStudyLine(payload), "No modern study for this question was found in the sources that were searched.", JSON.stringify(payload));
    }
  });
});

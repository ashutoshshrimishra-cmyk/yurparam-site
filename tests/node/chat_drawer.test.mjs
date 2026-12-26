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

describe("chat drawer: an answer the sentence check rejected", () => {
  const lift = (name) => {
    const found = new RegExp(`\\n {2}function ${name}\\(reply\\) \\{[\\s\\S]*?\\n {2}\\}\\n`).exec(SRC);
    assert.ok(found, `assets/explore.js should define ${name}(reply)`);
    return new Function(`${found[0]}; return ${name};`)();
  };

  it("keeps a caution the model wrote itself, instead of deleting it", () => {
    /* clean() strips "Not medical advice" because the panel footer repeats it. On text that failed the check that
       deletion removed the only warning the reader had, since the panel also dropped MODEL_UNCHECKED_LINE. */
    const summaryText = lift("summaryText");
    const text = "Ojas is the essence of all the dhatus. Not medical advice.";
    assert.equal(summaryText({ model_status: "unchecked", model_text: text }), text);
  });

  it("still tidies a duplicate caution out of an answer that passed the check", () => {
    const summaryText = lift("summaryText");
    assert.equal(summaryText({ model_status: "working", answer: "Sleep is praised in the verses. Not medical advice." }),
      "Sleep is praised in the verses.");
  });

  it("the panel carries a note that names what could not be checked", () => {
    const found = /const UNCHECKED_ANSWER_NOTE =\s*([\s\S]*?);\n/.exec(SRC);
    assert.ok(found, "assets/explore.js should define UNCHECKED_ANSWER_NOTE");
    const note = new Function(`return ${found[1]};`)();
    assert.match(note, /could not be checked/i, "the reader is told the check did not pass");
    assert.match(note, /verses and studies listed below/i, "and which references it was not checked against");
    assert.match(note, /may not support/i, "and that those references may not back it");
  });

  it("the note is shown exactly when the check rejected the answer", () => {
    const shown = /if \(payload && payload\.model_status === "unchecked"\) label\(UNCHECKED_ANSWER_NOTE, "drawer-unchecked"\);/.test(SRC);
    assert.ok(shown, "the note should be written into the answer bubble for model_status unchecked");
  });
});

describe("the chips under an answer belong to that answer", () => {
  // Asked for the three doshas, and again for the five types of Vata, the chips both times read "Learn about
  // Ojokshaya / Ojas / Kustha" - the terms of an earlier question about ojas. Neither answer spells a term with
  // accents or glosses one in brackets, so keyTerms found nothing and the call that shows chips was skipped, which
  // left the previous ones standing.
  const lift = () => {
    const parts = ["const NOT_TERMS = /", "  const CONCEPTS = /", "  function keyTerms("];
    const source = parts.map((head) => {
      const at = SRC.indexOf(head);
      assert.notEqual(at, -1, `assets/explore.js should still define ${head.trim()}`);
      const end = head.startsWith("  function")
        ? SRC.indexOf("\n  }\n", at) + 4
        : SRC.indexOf("\n", at) + 1;
      return SRC.slice(at, end);
    }).join("\n");
    return new Function(`${source}; return keyTerms;`)();
  };

  it("finds the terms an answer names in plain spelling", () => {
    const keyTerms = lift();
    const terms = keyTerms("The three doshas in Ayurveda are Vata, Pitta, and Kapha. Vata is the principle of movement.", []);
    // The three it names, rather than the three from a question two turns ago.
    assert.deepEqual(terms, ["Vata", "Pitta", "Kapha"]);
  });

  it("finds them for the five types of Vata too", () => {
    const keyTerms = lift();
    const terms = keyTerms("The five types of Vata are Prana, Udana, Vyana, Samana, and Apana.", []);
    assert.ok(terms.length, `expected a chip, got ${JSON.stringify(terms)}`);
  });

  it("still prefers an accented term or a gloss in brackets", () => {
    const keyTerms = lift();
    const terms = keyTerms("Rising at brāhme muhūrta supports long life (Trayopastambha).", []);
    assert.ok(terms.some((t) => /Trayopastambha|muh/i.test(t)), JSON.stringify(terms));
  });

  it("offers nothing for an answer that names no term", () => {
    const keyTerms = lift();
    assert.deepEqual(keyTerms("No modern study for this question was found in the sources that were searched.", []), []);
  });

  it("the panel takes the chips away rather than leaving the last answer's", () => {
    assert.match(SRC, /function clearSuggestions\(\)/, "assets/explore.js should define clearSuggestions");
    assert.match(SRC, /if \(!terms\.length\) \{ clearSuggestions\(\); return; \}/,
      "an answer with no term of its own should clear the chips, not skip the call");
  });
});

describe("what is shown while the answer is being written", () => {
  it("is labelled as unchecked, and says it may get shorter", () => {
    const at = SRC.indexOf("const WRITING_NOTE");
    assert.notEqual(at, -1, "assets/explore.js should carry the note shown over a streamed answer");
    const note = SRC.slice(at, SRC.indexOf(";", SRC.indexOf("taken out", at)));
    assert.match(note, /not checked yet/i, "it must not read as a checked answer");
    assert.match(note, /removed|taken out/i, "and must say what the check can do to it");
  });

  it("is replaced, never kept, when the reader stops it", () => {
    assert.match(SRC, /if \(reply\.model_status === "stopped"\) return "";/,
      "a stopped answer shows nothing written, since nothing was checked");
    assert.match(SRC, /STOPPED_ANSWER_NOTE/, "and says why");
    const note = SRC.slice(SRC.indexOf("const STOPPED_ANSWER_NOTE"), SRC.indexOf("const UNCHECKED_ANSWER_NOTE"));
    assert.match(note, /before it could be checked/i);
  });

  it("can be stopped while it is being written", () => {
    assert.match(SRC, /message\.stoppable = \(cancel\)/, "the bubble offers a Stop");
    assert.match(SRC, /onStoppable: \(cancel\) => typingMessage\.stoppable\(cancel\)/, "wired to the request");
    assert.match(SRC, /hooks\.onStoppable\?\.\(\(\) => \{ stopped = true; stop\.abort\(\); \}\)/, "which aborts it");
  });

  it("asks for a stream only when it can show one", () => {
    assert.match(SRC, /stream: hooks\.onWriting \? true : undefined/,
      "a caller with nowhere to show partial text gets the plain JSON reply");
  });

  it("says when a reference was taken out of the answer", () => {
    assert.match(SRC, /if \(payload && payload\.citation_note\) label\(payload\.citation_note/,
      "the note about a removed reference is shown with the answer it was removed from");
  });
});

describe("a verse's English rendering is shown as what it is", () => {
  it("goes under the verse, never in place of it, with the model and the date said", () => {
    const at = SRC.indexOf("if (item.rendering)");
    assert.notEqual(at, -1, "the drawer should show a verse's rendering");
    const block = SRC.slice(at, at + 1100);
    assert.match(block, /drawer-verse-rendering/, "under its own class, so it can be styled apart from the verse");
    assert.match(block, /Working English rendering/, "labelled as a rendering");
    assert.match(block, /Not a scholar's translation/, "and plainly not a translation of record");
    assert.match(block, /rendering_model/, "the model that made it travels with it");
    assert.match(block, /rendering_made/, "and the date");
    // The verse itself is appended before this block and is never replaced by the rendering.
    assert.ok(SRC.indexOf('verse.textContent = item.text') < at, "the verse is shown first");
  });
});

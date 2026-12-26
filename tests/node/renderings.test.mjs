import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import { passageTextFor, verseKey, withRenderings } from "../../api/renderings.mjs";
import { CANNOT, checkRendering, renderPrompt } from "../../tools/render_verses.mjs";

const SU = { work: "Suśrutasaṃhitā", reference: "Su. Ci. 9.71", text: "yathā hanti pravṛddhatvān kuṣṭham āturam" };
const ENGLISH = "As it destroys, by its increase, the patient afflicted with kuṣṭha (skin disease).";
const store = { [verseKey(SU)]: { english: ENGLISH, model: "TEST-MODEL", made: "2026-12-26" } };

// rag/evidence_config.json: support_basis "cited_text", min_support 0.6, nli_mode "off" - word overlap decides. An
// English answer against raw IAST overlaps at about zero, so the classical lane could almost never pass the sentence
// check, which is why nearly every answer carried "could not be checked against the retrieved passages".
describe("an English rendering makes a classical claim checkable", () => {
  it("is given to the model and to the sentence check, with the verse", () => {
    const ref = withRenderings([SU], store)[0];
    const text = passageTextFor(ref);
    assert.ok(text.includes(SU.text), "the verse itself is still there");
    assert.ok(text.includes(ENGLISH), "and the English is there to match against");
    assert.match(text, /not a scholar's translation/i, "labelled even where only the model reads it");
  });

  it("never replaces the verse the page shows", () => {
    const ref = withRenderings([SU], store)[0];
    assert.equal(ref.text, SU.text);
    assert.equal(ref.rendering, ENGLISH);
    assert.equal(ref.rendering_model, "TEST-MODEL");
    assert.equal(ref.rendering_made, "2026-12-26");
  });

  it("changes nothing for a verse that has none", () => {
    assert.deepEqual(withRenderings([SU], {})[0], SU);
    assert.equal(passageTextFor(SU), SU.text);
  });

  it("keys a verse by its work and its reference together", () => {
    assert.equal(verseKey({ work: "Suśrutasaṃhitā", reference: "Su. Ci. 9.71" }), verseKey({ work: "Susruta samhita", reference: "Su.Ci.9.71" }));
    assert.notEqual(verseKey(SU), verseKey({ work: "Carakasaṃhitā", reference: "Ca. Sū. 21.61" }));
  });

  it("the store that ships is valid and says what a rendering is", () => {
    const body = JSON.parse(readFileSync(new URL("../../rag/verse_renderings.json", import.meta.url), "utf8"));
    assert.equal(typeof body.renderings, "object");
    assert.match(body.note, /not a translation of record/i);
  });
});

describe("the model is given one verse and nothing to invent from", () => {
  it("is not told the question, the work, or to name a chapter", () => {
    const prompt = renderPrompt(SU.text);
    assert.ok(prompt.includes(SU.text));
    assert.ok(!prompt.includes(SU.work), "the work's name is not in the prompt");
    assert.ok(!prompt.includes(SU.reference), "nor its reference");
    assert.match(prompt, /Do NOT name any text, chapter, section or verse number/);
  });

  it("keeps a plain rendering", () => {
    assert.deepEqual(checkRendering(ENGLISH), { ok: true, text: ENGLISH });
  });

  it("throws away a rendering that names a reference", () => {
    // The same reader used on answers. A rendering has no business naming a chapter, so one that does is invented.
    const out = checkRendering("This verse is from Charaka Samhita Sutrasthana 21, which praises sleep.");
    assert.equal(out.ok, false);
    assert.match(out.why, /names a reference/);
  });

  it("throws away a refusal, a stub and a model talking about itself", () => {
    for (const text of [CANNOT, "", "ok", "Here is the translation: sleep is praised.", "As an AI I cannot do this."]) {
      assert.equal(checkRendering(text).ok, false, `should not keep: ${text}`);
    }
  });

  it("throws away something far too long to be one verse", () => {
    assert.equal(checkRendering("x".repeat(900)).ok, false);
  });
});

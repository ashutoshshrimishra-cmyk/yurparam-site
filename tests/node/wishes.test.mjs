import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { fixTypos, wantedSides, wantsDepth } from "../../api/topic.mjs";
import { researchMessage, tidyModelText } from "../../api/chat.mjs";

describe("what the reader asks for", () => {
  it("one side only when the question says so; both by default", () => {
    assert.deepEqual(wantedSides("What does Ayurveda say about good sleep?"), { ayurveda: true, modern: true });
    assert.deepEqual(wantedSides("sleep ke bare me sirf ayurveda batao"), { ayurveda: true, modern: false });
    assert.deepEqual(wantedSides("modern science mat batao, nidra kya hai"), { ayurveda: true, modern: false });
    assert.deepEqual(wantedSides("only modern science on good sleep"), { ayurveda: false, modern: true });
    assert.deepEqual(wantedSides("What does modern science say about sleep?"), { ayurveda: true, modern: true });
  });

  it("a deeper answer only for 'deeply', 'in detail', 'vistar se'", () => {
    assert.ok(wantsDepth("Explain agni deeply"));
    assert.ok(wantsDepth("what is blood explain in details"));
    assert.ok(wantsDepth("nidra ko vistar se samjhao"));
    assert.ok(!wantsDepth("What is agni?"));
    assert.match(researchMessage("Explain agni deeply", "[1] TEST"), /12 वाक्य/);
    assert.match(researchMessage("What is agni?", "[1] TEST"), /6 वाक्य/);
    const twelve = ["Agni digests food", "Jatharagni lives in the stomach", "Bhutagni works on the five elements", "Dhatvagni builds each tissue",
      "Weak fire leaves ama behind", "Strong appetite shows balanced fire", "Vata makes the fire irregular", "Pitta makes it sharp",
      "Kapha makes it slow", "Warm water supports it", "Fasting can reset it", "Late meals disturb it"].map((t) => `${t}.`).join(" ");
    assert.equal(tidyModelText(twelve).split(". ").length, 6);
    assert.equal(tidyModelText(twelve, { maxSentences: 12 }).split(". ").length, 12);
  });

  it("fixes common typing slips and drops a stray number at the end", () => {
    assert.equal(fixTypos("what is blod explan in detailsa"), "what is blood explain in details");
    assert.equal(fixTypos("Tumeric for Slep"), "Turmeric for Sleep");
    assert.equal(tidyModelText("Good sleep is a sign of health. It is also a sign of happiness. 0."), "Good sleep is a sign of health. It is also a sign of happiness.");
  });
});

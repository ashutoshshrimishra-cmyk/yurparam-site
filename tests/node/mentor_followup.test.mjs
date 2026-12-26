import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const SRC = readFileSync(new URL("../../assets/explore.js", import.meta.url), "utf8");
const between = (a, b) => SRC.slice(SRC.indexOf(a), SRC.indexOf(b, SRC.indexOf(a)));
const { projectTitle, topicTerms, wantsReferences } = new Function(`
${between("  const TOPIC_FAMILY", "  let mentor = null")}
${between("  function editDistance", "  function studyKindOf")}
${between("  function projectTitle", "  function newProject")}
${between("  function wantsReferences", "  async function showReferences")}
return { projectTitle, topicTerms, wantsReferences };`)();

test("a misspelt research request becomes the topic, not the sentence", () => {
  assert.equal(projectTitle("Reserch dincharya topis unexplored please compare"), "Dinacharya");
  assert.ok(topicTerms(projectTitle("reserch dincharya topis")).includes("daily routine"));
  assert.equal(projectTitle("research gaps in ritucharya"), "Ritucharya");
  assert.equal(projectTitle("panchkarma research"), "Panchakarma");
  assert.equal(projectTitle("Brahma muhurta and melatonin research"), "Brahma muhurta and melatonin");
});

test("a request for links or citations is recognised, other questions are not", () => {
  assert.ok(wantsReferences("how,can you please provide reserch paper link citation etc or key points"));
  assert.ok(wantsReferences("papers bhejo"));
  assert.ok(!wantsReferences("Which gap is the strongest?"));
  assert.ok(!wantsReferences("What do the studies not measure?"));
});

test("follow-up answers do not print the first question again", () => {
  assert.equal(SRC.split("`Research mentor: ${mentor.title}`").length - 1, 1);
});

const { tidyMentorText } = await import("../../api/mentor.mjs");
const empty = { studies: [], verses: [], context: "" };

test("invented Sanskrit is dropped when no verse was found", () => {
  const out = tidyMentorText("A. Classical: - 'स्नानं चैव मर्दनं चैव वस्त्रधारणं च। - 'अभ्यंगं स्नानं चैव।", { ...empty, step: "connections" });
  assert.match(out, /^A\. Classical: no classical verse was found for this topic\.\nB\. Hypothesis: .* only an idea.*\nC\. Supported: none of the studies found tests this yet\.$/);
});

test("a stray list number and a part left empty are removed", () => {
  const out = tidyMentorText("Gap 1: Mental health outcomes remain unclear here. 2. Gap 2: Prakriti types need separate comparison trials. Gap 3: Chronic disease prevention links need exploring. Not studied:", { ...empty, step: "gaps" });
  assert.equal(out, "Gap 1: Mental health outcomes remain unclear here.\nGap 2: Prakriti types need separate comparison trials.\nGap 3: Chronic disease prevention links need exploring.");
});

test("the reader's own first question gives the topic Dinacharya", () => {
  assert.equal(projectTitle("What is reserch gap you find in dincharya,what topis also unexplored please compare two all related reserch paper and tell what's missing now so I can stat reserch on it the topic previous take means Dincharya"), "Dinacharya");
  assert.ok(wantsReferences("Okay what evidence of these think can you provide link which you provide chat"));
});

test("a paper or a classical statement that no source backs is dropped", () => {
  const c = tidyMentorText("B. Hypothesis: A regular routine may lower evening cortisol. C. Supported: none of the studies found tests this yet. A study by Sharma et al. (2018) found that practicing Dinacharya improved sleep quality.", { ...empty, step: "connections" });
  assert.doesNotMatch(c, /Sharma|2018/);
  assert.match(c, /B\. Hypothesis: A regular routine/);
  assert.doesNotMatch(tidyMentorText("Routine is useful for health. Sharma et al. found better sleep in adults.", { ...empty, step: "concept" }), /sleep/);
  const g = tidyMentorText('It is a daily routine for health. The Charaka Samhita states that "Dinacharya is the foundation of longevity."', { ...empty, step: "concept" });
  assert.equal(g, "It is a daily routine for health.");
});

test("a named paper or text with its listed number is kept", () => {
  const input = { studies: [{ title: "Sleep and routine", relevance: "A" }], verses: [{ work: "Carakasaṃhitā", reference: "Ca.Sū.5.1", text: "x" }], context: "", step: "concept" };
  assert.match(tidyMentorText("Sharma et al. (2018) measured sleep timing in adults [1].", input), /Sharma/);
  assert.match(tidyMentorText("The Charaka Samhita describes eating in proper measure [2].", input), /Charaka/);
});

test("a gap that a listed paper has already studied is dropped", () => {
  const input = { ...empty, step: "gaps", studies: [{ title: "The effect of oil pulling with coconut oil to improve dental hygiene and oral health: A systematic review", relevance: "B" }] };
  assert.equal(tidyMentorText("Gap 1: The effect of oil pulling with coconut oil on dental hygiene and oral health has not been tested.", input), "");
  assert.match(tidyMentorText("Gap 1: Whether a full routine improves sleep over months has not been measured.", input), /sleep over months/);
});

test("a cause of a disease is not stated as a fact in the modern links", () => {
  const out = tidyMentorText("B. Hypothesis: Modern science could explain Amavata by the fact that the disease is caused by a specific type of bacteria.",
    { step: "connections", topic: "Amavata", studies: [{ title: "Virechana in rheumatoid arthritis", study_type: null, relevance: "A" }], verses: [] });
  assert.doesNotMatch(out, /bacteria/);
  assert.match(out, /B\. Hypothesis: Amavata may be linked .* only an idea/);
});

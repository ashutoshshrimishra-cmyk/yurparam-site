// The research mentor must keep the topic that was asked: "amavata" is a disease of its own, not "ama".
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(new URL("../../assets/explore.js", import.meta.url), "utf8");
const part = (from, to) => source.slice(source.indexOf(from), source.indexOf(to));
const { projectTitle } = new Function(`${part("  const TOPIC_FAMILY", "  function studyKindOf")}${part("  function projectTitle", "  function newProject")}; return { projectTitle };`)();

test("a topic is not cut down to a shorter topic it starts with", () => {
  for (const name of ["Amavata", "Amalaki", "Agnikarma", "Agnimandya", "Ama", "Agni", "Ojas", "Gridhrasi"]) {
    assert.equal(projectTitle(`research gap in ${name.toLowerCase()}`), name);
  }
});

test("a misspelt long topic is still recognised", () => {
  assert.equal(projectTitle("research gap in dincharya"), "Dinacharya");
  assert.equal(projectTitle("PhD topics on panchkarma"), "Panchakarma");
  assert.equal(projectTitle("research gaps in virechna"), "Virechana");
});

test("a long question is about the disease it names, not about a general idea beside it", () => {
  assert.equal(projectTitle("Explain the Samprapti of Amavata with its dosha, dushya, agni, srotas and site of disease."), "Amavata");
  assert.equal(projectTitle("What is agni?"), "Agni");
});

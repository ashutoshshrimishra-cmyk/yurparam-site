// "Caraka was the first to describe it" cannot be proved by the passages found, so it is not shown.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(new URL("../../assets/explore.js", import.meta.url), "utf8");
const { claimsFirst, asksFirst, claimsGap } = new Function(`${source.slice(source.indexOf("  function claimsFirst"), source.indexOf('  // "What is Kunapajala?"'))}; return { claimsFirst, asksFirst, claimsGap };`)();

test("a claim about which text came first is found", () => {
  assert.ok(claimsFirst("The disease is described in Caraka Samhita, which is the first classical text to describe Amavata."));
  assert.ok(claimsFirst("Mādhava was the earliest author to name it."));
});

test("ordinary sentences stay", () => {
  for (const line of ["First, wake before sunrise.", "Caraka Samhita describes agni in detail.", "The first sign is stiffness."]) assert.equal(claimsFirst(line), false);
});

test("the question about the first text is recognised", () => {
  assert.ok(asksFirst("Which classical text first describes it as a separate disease?"));
  assert.equal(asksFirst("What is agni?"), false);
});

test("a gap claimed without a source is not shown", () => {
  assert.ok(claimsGap("However, there are still many aspects that have not been studied, such as tissue metabolism."));
  assert.ok(claimsGap("Its effect on health remains an area of ongoing research."));
  assert.equal(claimsGap("A trial found that further research is needed [2]."), false);
  assert.equal(claimsGap("Mandagni is a weak digestive fire."), false);
});

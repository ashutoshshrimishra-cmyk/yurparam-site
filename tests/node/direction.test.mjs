// With no direct proof the chat still answers with a direction: searches on public sites, filled in with the topic.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(new URL("../../assets/explore.js", import.meta.url), "utf8");
const start = source.indexOf("  function placesToLook");
const { placesToLook } = new Function(`${source.slice(start, source.indexOf("  function lookNext"))}; return { placesToLook };`)();

test("only the side without a source gets directions", () => {
  assert.ok(placesToLook("Amavata", { classical: false, modern: true }).every(([href]) => !/eTexts|niimh/.test(href)));
  assert.ok(placesToLook("Amavata", { classical: true, modern: false }).every(([href]) => /eTexts|niimh/.test(href)));
  assert.equal(placesToLook("Amavata", { classical: false, modern: false }).length, 0);
});

test("the topic is put into the link safely", () => {
  const links = placesToLook('a&b="x"').map(([href]) => href);
  assert.ok(links.every((href) => href.startsWith("https://") && !/["<>]/.test(href)));
  assert.ok(links.some((href) => href.includes("a%26b%3D%22x%22")));
});

test("the chat has no dead end left", () => {
  assert.doesNotMatch(source, /Nothing was found for this\. Try a simpler word|I could not get a response right now/);
});

// The text read from a PDF has to reach the answer: it once was read, shown as attached, and never sent.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { numberedPassages } from "../../api/lanes.mjs";

const read = (name) => fs.readFileSync(new URL(`../../${name}`, import.meta.url), "utf8");
const page = read("explore.html");
const explore = read("assets/explore.js");

test("the chat sends the PDF's passages with the question", () => {
  assert.match(explore, /classical_refs: \[\.\.\.window\.anvPdf\.passages\(question\)/);
  assert.match(page, /assets\/pdf-chat\.js/);
  for (const id of ["anv-clip", "uploadFile", "anv-skip", "anv-pdfchip", "anv-pdfname", "anv-pdfclose"]) assert.ok(page.includes(`id="${id}"`), id);
});

test("a part of the reader's PDF is not cut down to a small share", () => {
  const text = "मन्दाग्नि ".repeat(100).trim();
  const refs = [{ work: "TEST.pdf", reference: "part 1", text, pdf: true }, { work: "TEST", reference: "1", text }];
  const sources = Array.from({ length: 6 }, (_, i) => ({ number: i + 1, title: "TEST" }));
  const items = numberedPassages({ sources, classical_refs: refs, findings: [] }).items;
  assert.ok(items[6].block.includes(text));
  assert.ok(!items[7].block.includes(text));
});

test("no button on the page is only a promise", () => {
  assert.doesNotMatch(page, /data-toast|signin|backend integration|user account is connected/i);
  assert.doesNotMatch(explore, /Connect an authentication backend|signIn/);
});

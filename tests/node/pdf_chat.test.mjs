// The text read from a PDF has to reach the answer: it once was read, shown as attached, and never sent.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { numberedPassages } from "../../api/lanes.mjs";

const read = (name) => fs.readFileSync(new URL(`../../${name}`, import.meta.url), "utf8");
const page = read("explore.html");
const explore = read("assets/explore.js");

test("the PDF starts the search and goes along as the passage asked about", () => {
  assert.match(explore, /window\.anvPdf\.searches\(question\)/);
  assert.match(explore, /classical_refs\.push\(\.\.\.window\.anvPdf\.passages\(question\)\)/);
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

const cut = (from, to) => explore.slice(explore.indexOf(from), explore.indexOf(to, explore.indexOf(from)));
const { joinFound, directionsFrom } = new Function(`${cut("  function joinFound", "  async function submitChatQuestion")}; return { joinFound, directionsFrom };`)();
const term = (iast) => ({ iast, plain: iast });

test("findings follow their study when several searches are joined, and nothing is listed twice", () => {
  const a = { sources: [{ number: 4, title: "TEST A", pmid: "1" }], findings: [{ source: 4, text: "a" }], classical_refs: [{ work: "W", reference: "1" }] };
  const b = { sources: [{ number: 1, title: "TEST A", pmid: "1" }, { number: 2, title: "TEST B", pmid: "2" }], findings: [{ source: 2, text: "b" }], classical_refs: [{ work: "W", reference: "1" }] };
  const out = joinFound([{ found: a }, { found: b }, { found: null }]);
  assert.deepEqual(out.sources.map((s) => [s.number, s.pmid]), [[1, "1"], [2, "2"]]);
  assert.deepEqual(out.findings, [{ source: 1, text: "a" }, { source: 2, text: "b" }]);
  assert.equal(out.classical_refs.length, 1);
  assert.equal(joinFound([{ found: null }]).research_status, "unavailable");
});

test("a direction says only what its own search returned", () => {
  const lines = directionsFrom([
    { term: term("a"), found: { sources: [{ study_type: "rct", year: 2019 }], classical_refs: [] } },
    { term: term("b"), found: { sources: [{ title: "TEST" }], classical_refs: [{}] } },
    { term: term("c"), found: { sources: [], classical_refs: [{}] } },
    { term: term("d"), found: { sources: [], classical_refs: [] } },
    { term: term("e"), found: null }
  ]).map((d) => d.text);
  assert.equal(lines.length, 4);
  assert.match(lines[0], /already there \(2019\)/);
  assert.match(lines[1], /None of these is a randomised trial/);
  assert.match(lines[2], /defined and measured/);
  assert.match(lines[3], /before calling it a gap/);
});

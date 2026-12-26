// The OCR reader: what is marked for the reader to check, which verse a page has, and what is written to the PDF.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";

const root = new URL("../../", import.meta.url);
const read = (name) => fs.readFileSync(new URL(name, root), "utf8");
const C = createRequire(import.meta.url)("../../assets/ocr/core.js");
const library = new C.Library(JSON.parse(read("assets/ocr/verses.json")), read("assets/ocr/words.txt"));
const page = (text, conf = 95) => ({ lines: text.split("\n").map((l) => ({ words: l.split(" ").map((t) => ({ text: t, raw: t, conf })) })) });
const marked = (p) => p.lines.flatMap((l) => l.words).filter((w) => w.doubt).map((w) => w.text);
const VERSE = "शरीरेन्द्रियसत्त्वात्मसंयोगो धारि जीवितम् ।\nनित्यगश्चानुबन्धश्च पर्यायैरायुरुच्यते ॥ ४२ ॥";

test("a printed verse is found with its chapter and verse, however the words are joined", () => {
  for (const text of [VERSE, "नित्यगश् चानुबन्धश् च शरीरेन्द्रियसत्त्वात्मसंयोगो धारि जीवितम् नित्यगश् चानुबन्धश् च पर्यायैर् आयुर् उच्यते"]) {
    const found = C.check(page(text), library).found;
    assert.equal(found[0]?.ref, "Ca. Sū. 1.42");
    assert.equal(found[0].same, 100);
  }
  assert.deepEqual(marked(C.check(page(VERSE), library)), []);
});

test("a word read wrongly inside a known verse is marked, with the reading of the text, and is not changed", () => {
  const p = C.check(page(VERSE.replace("जीवितम्", "जीवितस्")), library), word = p.lines[0].words[2];
  assert.equal(word.doubt, "verse");
  assert.equal(word.text, "जीवितस्");
  assert.equal(C.keyOf(word.other.text), C.keyOf("जीवितम्"));
});

test("text that is in none of the three books gets no verse", () => {
  assert.deepEqual(C.check(page("अथेदानीं श्लोकार्धेन शनिं साधयति खाग्न्युद्धृत इति दिनगणोऽहर्गणः खाग्निभिस्त्रिंशद्भिः"), library).found, []);
});

test("impossible letters, unknown words and unclear print are marked; checked words are not", () => {
  assert.deepEqual(marked(C.check(page("ज्वरः काास कफपित्तघ्नः"), library)), ["काास"]);
  assert.deepEqual(marked(C.check(page("ज्वरः टठडढब", 90), library)), ["टठडढब"]);
  assert.deepEqual(marked(C.check(page("ज्वरः", 40), library)), ["ज्वरः"]);
  const p = page("काास"); p.lines[0].words[0].fixed = true;
  assert.deepEqual(marked(C.check(p, library)), []);
});

test("the word meant is among the suggestions, and swaps learned in this book come first", () => {
  assert.ok(library.suggest("चिकित्यितम्", [], 5).includes("चिकित्सितम्"));
  assert.ok(library.suggest("सम्पाद्यते", [], 5).every((w) => !w.includes("ंप")));
  assert.equal(library.suggest("फळम्", [["ळ", "ल"]], 5)[0], "फलम्");
});

test("one word is found in any spelling", () => {
  assert.equal(C.fold("ज्वर"), C.fold("jwara"));
  assert.equal(C.fold("कुष्ठ"), C.fold("kushtha"));
  assert.equal(C.fold("कुष्ठ"), C.fold("kuṣṭha"));
  assert.equal(C.fold("संहिता"), C.fold("saṃhitā"));
});

test("page, section, chapter and verse numbers are taken as printed, and nothing is made up", () => {
  const s = C.structure(["१२४ चरकसंहिता [ सूत्रस्थानम्", "अथातो वातकलाकलीयमध्यायं व्याख्यास्यामः ॥ १ ॥", "इति ह स्माह भगवानात्रेयः ॥ २ ॥"]);
  assert.equal(s.page, "124");
  assert.equal(s.section, "सूत्रस्थानम्");
  assert.equal(s.chapter, "अथातो वातकलाकलीयमध्यायं व्याख्यास्यामः");
  assert.deepEqual(s.verses.map((v) => v.number), [1, 2]);
  assert.deepEqual(C.structure(["ज्वरः"]), { page: "", chapter: "", section: "", verses: [] });
});

test("a tilted page is levelled, uneven light is evened, and the letter height is found", () => {
  const w = 800, h = 600, g = new Uint8Array(w * h).fill(250);
  for (let line = 0; line < 8; line++) for (let word = 0; word < 6; word++) for (let y = 0; y < 24; y++) for (let x = 0; x < 80; x++) {
    const X = 60 + word * 110 + x, Y = 80 + line * 55 + y + Math.round(X * Math.tan(2 * Math.PI / 180));
    if (y < 4 || x % 16 < 4) g[Y * w + X] = 20;
  }
  assert.ok(Math.abs(C.skewAngle(g, w, h) - 2) <= 0.2);
  assert.ok(Math.abs(C.textHeight(g, w, h) - 26) <= 3);
  const dark = g.map((v, i) => v * (1 - 0.6 * (i % w) / w)), even = C.evenLight(dark, w, h);
  assert.ok(dark[40 * w + 780] < 110 && even[40 * w + 780] > 220);
});

test("the searchable PDF has the corrected words and the title in it", async () => {
  const blob = await C.searchablePdf([{ jpeg: new Uint8Array([255, 216, 255, 217]), w: 100, h: 140, words: [{ text: "ज्वरः", x0: 10, y0: 10, x1: 40, y1: 20 }] }], "चरक");
  const bytes = Buffer.from(await blob.arrayBuffer()), text = bytes.toString("latin1");
  assert.match(text, /^%PDF-1\.5/);
  assert.match(text, /FEFF091A09300915/);
  const { inflateSync } = await import("node:zlib");
  const at = bytes.indexOf("stream\n", bytes.indexOf("11 0 obj")) + 7;
  assert.match(inflateSync(bytes.subarray(at, bytes.indexOf("\nendstream", at))).toString(), /<091C094D0935093009030020> Tj/);
  const start = Number(/startxref\n(\d+)/.exec(text)[1]);
  assert.equal(text.slice(start, start + 4), "xref");
});

test("the reader page, its files and its licences are there, and the menu leads to it", () => {
  const html = read("ocr.html"), config = JSON.parse(read("vercel.json"));
  for (const [, src] of html.matchAll(/(?:src|href)="(assets\/[^"?]+)/g)) assert.ok(fs.existsSync(new URL(src, root)), src);
  assert.ok(fs.statSync(new URL("assets/ocr/anv.traineddata.gz", root)).size > 1e6);
  assert.match(read("explore.html"), /href="\/ocr"/);
  assert.ok(config.builds.some((b) => b.src === "ocr.html"));
  assert.ok(config.routes.some((r) => new RegExp(`^${r.src}$`).test("/ocr")));
  for (const name of ["SARIT", "Suśruta Project", "CC BY-SA", "Apache"]) assert.ok(read("assets/ocr/NOTICE.md").includes(name), name);
  const ids = new Set([...html.matchAll(/id="([^"]+)"/g)].map((m) => m[1]));
  for (const [, id] of read("assets/ocr/reader.js").matchAll(/\$\("([^"]+)"\)/g)) assert.ok(ids.has(id), id);
});

test("a verse number that breaks the order is marked with the number expected; a jump the book keeps to is not", () => {
  const run = (...n) => page(n.map((x) => `ज्वरः ॥ ${x} ॥`).join("\n"));
  const p = C.check(run("४५", "४६", "४४", "४८"), library), wrong = p.lines[2].words[2];
  assert.equal(wrong.doubt, "number");
  assert.equal(wrong.other.text, "४७");
  assert.deepEqual(marked(C.check(run("४५", "४६", "४८", "४९"), library)), []);
  assert.deepEqual(marked(C.check(run("१", "२", "३"), library)), []);
});

test("the chat takes photos and the camera, says when the phone closed the page, and lets doubtful words be corrected", () => {
  const html = read("explore.html"), chat = read("assets/pdf-chat.js"), server = read("server.js");
  assert.match(html, /id="uploadFile"[^>]*image\/\*/);
  assert.ok(html.indexOf("ocr/camera.js") < html.indexOf("pdf-chat.js"));
  for (const [, id] of chat.matchAll(/\$\("([^"]+)"\)/g)) assert.ok(html.includes(`id="${id}"`), id);
  for (const name of ["camera.js", "inchat.js"]) assert.ok(server.includes(`"${name}"`), name);
  assert.match(chat, /anvCamera\.lost/);
  assert.equal(C.edges("१२[पिशेषस्तु]", "विशेषस्तु"), "१२[विशेषस्तु]");
});

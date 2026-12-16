import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, it } from "node:test";

const require = createRequire(import.meta.url);
const EM = require("../../assets/evidence-map.js");
const dir = new URL("../../assets/evidence_maps/", import.meta.url);
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const slugs = readdirSync(dir).filter((f) => f.endsWith(".json") && f !== "index.json").map((f) => f.slice(0, -5));
const real = (slug) => JSON.parse(readFileSync(new URL(`${slug}.json`, dir), "utf8"));

// A small map written by hand, in the shape tools/build_evidence_map.py writes.
const small = () => ({
  topic: "Test topic", slug: "test-topic", terms: ["alpha", "beta"],
  counts: { classical: 3, modern: 4, total: 7 },
  study_types: [{ label: "Review", n: 1 }, { label: "Other", n: 3 }],
  branches: [
    { id: "concept", label: "Concept and classification", classical: 2, modern: 3, children: [],
      records: { classical: ["classical_00ab12", "Caraka Sūtra 21.35"], modern: ["12345678", "not-a-pmid", "9"] } },
    { id: "outcomes", label: "Clinical outcomes", classical: 0, modern: 1, children: [], records: { classical: [], modern: ["777"] } },
    { id: "causes", label: "Causes and mechanisms", classical: 1, modern: 0, children: [], records: { classical: ["classical_ff"], modern: [] } }
  ],
  gaps: [{ statement: "A candidate gap.", kind: "candidate" }, { statement: "Odd kind.", kind: "finding" }],
  questions: ["A candidate question?"], insights: ["One sentence."], source: "counted from the index; thresholds uncalibrated"
});
const empty = () => ({ topic: "Empty", slug: "empty", terms: [], counts: { classical: 0, modern: 0, total: 0 }, study_types: [], branches: [], gaps: [], questions: [], insights: [] });

describe("evidence map: the 13 generated files", () => {
  it("there are files, and the topic list matches them exactly", () => {
    assert.ok(slugs.length >= 13);
    const list = EM.normalizeIndex(JSON.parse(readFileSync(new URL("index.json", dir), "utf8")));
    assert.deepEqual(list.map((m) => m.slug).sort(), [...slugs].sort(), "update assets/evidence_maps/index.json when a map is added");
    for (const m of list) assert.equal(m.topic, real(m.slug).topic, m.slug);
  });

  for (const slug of slugs) {
    it(`${slug}: reads, every number comes from the file, layout fits`, () => {
      const raw = real(slug);
      const m = EM.normalize(raw);
      assert.equal(m.title, raw.topic);
      assert.equal(m.total, raw.counts.total);
      assert.deepEqual(m.sections.map((s) => [s.id, s.label, s.count]), [["classical", "Classical references", raw.counts.classical], ["modern", "Ayurveda research", raw.counts.modern]]);
      assert.equal(m.branches.length, raw.branches.length);
      raw.branches.forEach((b, i) => {
        assert.deepEqual(m.branches[i].lanes.map((l) => l.count), [b.classical, b.modern]);
        assert.deepEqual(m.branches[i].lanes.map((l) => l.ids), [b.records.classical, b.records.modern]);
      });
      // the study types add up to the research count, so the share is checkable from the file
      assert.equal(m.studyTypesTotal, raw.counts.modern);
      const rows = EM.evidenceRows(m);
      assert.deepEqual(rows.map((r) => [r.label, r.count]), raw.study_types.map((t) => [t.label, t.n]));
      assert.ok(rows.every((r) => /^\d+(\.\d)?%$/.test(r.shareText)));
      // layout: inside the drawing, no overlap
      const L = EM.layout(m);
      const boxes = [L.center, ...L.nodes];
      assert.equal(L.nodes.filter((n) => n.kind === "branch").length, raw.branches.length);
      assert.equal(L.nodes.filter((n) => n.kind === "lane").length, raw.branches.length * 2);
      for (const n of boxes) {
        assert.ok(n.x - n.w / 2 >= 0 && n.x + n.w / 2 <= L.width && n.y - n.h / 2 >= 0 && n.y + n.h / 2 <= L.height, `${n.id} outside the drawing`);
      }
      for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        assert.ok(Math.abs(a.x - b.x) >= (a.w + b.w) / 2 || Math.abs(a.y - b.y) >= (a.h + b.h) / 2, `${a.id} overlaps ${b.id}`);
      }
    });
  }
});

describe("evidence map: reading the file", () => {
  it("reads topic, terms, source, counts, branches and lanes as given; two sections only", () => {
    const m = EM.normalize(small());
    assert.equal(m.title, "Test topic");
    assert.deepEqual(m.terms, ["alpha", "beta"]);
    assert.equal(m.source, "counted from the index; thresholds uncalibrated");
    assert.deepEqual(m.sections.map((s) => s.label), ["Classical references", "Ayurveda research"]);
    assert.deepEqual(m.branches.map((b) => b.lanes.map((l) => [l.id, l.count])), [
      [["concept:classical", 2], ["concept:modern", 3]], [["outcomes:classical", 0], ["outcomes:modern", 1]], [["causes:classical", 1], ["causes:modern", 0]]
    ]);
  });

  it("does not invent a number: a missing count stays missing and nothing is summed", () => {
    const raw = small();
    delete raw.counts.total; delete raw.branches[0].classical; raw.counts.modern = "many";
    const m = EM.normalize(raw);
    assert.equal(m.total, null);
    assert.equal(m.branches[0].lanes[0].count, null);
    assert.equal(m.sections[1].count, null);
    assert.deepEqual(EM.countCards(m).totals, []);
    assert.equal(m.studyTypesTotal, null);
  });

  it("refuses a file that is not an evidence map", () => {
    for (const bad of [null, [], "x", 3, {}, { topic: "only a title" }, { branches: "no" }]) assert.throws(() => EM.normalize(bad), { code: "not_a_map" });
  });

  it("empty lists stay empty and say so in words", () => {
    const m = EM.normalize(empty());
    assert.deepEqual([m.gaps, m.questions, m.insights, m.studyTypes, m.branches], [[], [], [], [], []]);
    assert.equal(EM.EMPTY.gaps, "No research gap was derived for this topic.");
    assert.equal(EM.EMPTY.notFound, "Not found in the searched sources.");
    assert.deepEqual(EM.countCards(m).sections.map((s) => s.count), [0, 0]);
    assert.equal(EM.countCards(m).totals[0].value, 0);
  });

  it("every gap is shown as a candidate, whatever its kind says", () => {
    const m = EM.normalize(small());
    assert.deepEqual(m.gaps, [{ text: "A candidate gap." }, { text: "Odd kind." }]);
  });

  it("ignores record entries that are not plain ids (no object is ever turned into text)", () => {
    const raw = small();
    raw.branches[0].records.modern = ["1", { pmid: "2", abstract: "TEST HIDDEN ABSTRACT" }, ["3"], null, 4];
    const m = EM.normalize(raw);
    assert.deepEqual(m.branches[0].lanes[1].ids, ["1", "4"]);
    assert.ok(!JSON.stringify(m).includes("HIDDEN"));
  });
});

describe("evidence map: level of evidence", () => {
  it("keeps the order of the file, shows count and a share of the file's own research total", () => {
    const rows = EM.evidenceRows(EM.normalize(small()));
    assert.deepEqual(rows.map((r) => [r.label, r.count, r.shareText]), [["Review", 1, "25%"], ["Other", 3, "75%"]]);
    assert.deepEqual(rows.map((r) => r.bar), [1 / 3, 1]);   // bar length is relative to the largest group only
  });

  it("shows no share when the types do not add up to the file's research count", () => {
    const raw = small();
    raw.counts.modern = 5;
    assert.deepEqual(EM.evidenceRows(EM.normalize(raw)).map((r) => r.shareText), ["", ""]);
    raw.counts.modern = 4; raw.study_types[0].n = null;
    assert.deepEqual(EM.evidenceRows(EM.normalize(raw)).map((r) => r.shareText), ["", ""]);
    delete raw.counts.modern;
    assert.deepEqual(EM.evidenceRows(EM.normalize(raw)).map((r) => r.shareText), ["", ""]);
  });

  it("rounds a share to one decimal at most", () => {
    const raw = small();
    raw.counts.modern = 3; raw.study_types = [{ label: "A", n: 1 }, { label: "B", n: 2 }];
    assert.deepEqual(EM.evidenceRows(EM.normalize(raw)).map((r) => r.shareText), ["33.3%", "66.7%"]);
  });
});

describe("evidence map: records behind a node", () => {
  const model = () => EM.normalize(small());

  it("a branch lists both lanes with count and the number listed in the file", () => {
    const groups = EM.nodeGroups(model(), "concept");
    assert.deepEqual(groups.map((g) => [g.heading, g.count, g.listed]), [["Classical references", 2, 2], ["Ayurveda research", 3, 3]]);
    assert.deepEqual(EM.nodeGroups(model(), "concept:modern").map((g) => g.heading), ["Ayurveda research"]);
    assert.deepEqual(EM.nodeGroups(model(), "root"), []);
    assert.deepEqual(EM.nodeGroups(model(), "nope"), []);
  });

  it("a PMID links to PubMed; any other id is shown as given, with a note and no link", () => {
    const groups = EM.nodeGroups(model(), "concept");
    const modern = groups[1].records;
    assert.deepEqual(modern[0], { text: "PMID 12345678", href: "https://pubmed.ncbi.nlm.nih.gov/12345678/", note: "" });
    assert.equal(modern[1].href, "");
    assert.match(modern[1].note, /no PMID/);
    const classical = groups[0].records;
    assert.match(classical[0].note, /Passage id/);
    assert.equal(classical[1].text, "Caraka Sūtra 21.35");
    assert.equal(classical[1].href, "");
  });

  it("a lane with a count of 0 is marked not found; a count with nothing listed is not", () => {
    const m = model();
    assert.equal(EM.nodeGroups(m, "outcomes:classical")[0].notFound, true);
    const raw = small(); raw.branches[1].records.modern = [];
    assert.equal(EM.nodeGroups(EM.normalize(raw), "outcomes:modern")[0].notFound, false);
  });

  it("shows nothing about a record except its id: no abstract or passage text exists in what the panel is given", () => {
    const raw = small();
    raw.branches[0].records.modern = ["12345678"];
    raw.branches[0].abstract = "TEST HIDDEN ABSTRACT";
    raw.branches[0].text = "TEST HIDDEN TEXT";
    const shown = JSON.stringify(EM.nodeGroups(EM.normalize(raw), "concept"));
    assert.ok(!shown.includes("HIDDEN"));
  });
});

describe("evidence map: knowledge map layout", () => {
  const L = EM.layout(EM.normalize(small()));

  it("puts the topic in the centre, one node per branch and its two lanes under it", () => {
    assert.equal(L.center.x, L.width / 2);
    assert.equal(L.center.y, L.height / 2);
    assert.equal(L.center.detail, "7 records");
    assert.equal(L.nodes.filter((n) => n.kind === "branch").length, 3);
    assert.deepEqual(L.nodes.filter((n) => n.kind === "lane").map((n) => n.id), ["concept:classical", "concept:modern", "outcomes:classical", "outcomes:modern", "causes:classical", "causes:modern"]);
    assert.equal(L.edges.length, L.nodes.length);
  });

  it("labels carry the counts, as given", () => {
    const byId = Object.fromEntries(L.nodes.map((n) => [n.id, n]));
    assert.equal(byId.concept.detail, "2 classical · 3 research");
    assert.equal(byId["concept:modern"].detail, "3");
    assert.equal(byId["outcomes:classical"].detail, "0 · not found");
  });

  it("splits the branches over the two sides; a lane sits further out than its branch", () => {
    const sides = Object.fromEntries(L.nodes.filter((n) => n.kind === "branch").map((n) => [n.id, n.side]));
    assert.deepEqual(sides, { concept: "left", outcomes: "left", causes: "right" });
    const byId = Object.fromEntries(L.nodes.map((n) => [n.id, n]));
    assert.ok(byId["concept:classical"].x < byId.concept.x && byId["causes:modern"].x > byId.causes.x);
  });

  it("is 1280 units wide, so it is shown at about its own size on a 1366 px screen", () => {
    assert.equal(L.width, 1280);
  });

  it("handles one branch and no branches", () => {
    const one = small(); one.branches = one.branches.slice(0, 1);
    assert.equal(EM.layout(EM.normalize(one)).nodes.length, 3);
    assert.equal(EM.layout(EM.normalize(empty())).nodes.length, 0);
  });

  it("wraps and shortens long labels", () => {
    assert.deepEqual(EM.wrapLabel("Sleep outcomes in studies", 20, 2), ["Sleep outcomes in", "studies"]);
    const lines = EM.wrapLabel("A very long label that goes on and on without end", 20, 2);
    assert.equal(lines.length, 2);
    assert.ok(lines[1].endsWith("…") && lines.every((l) => l.length <= 20));
  });
});

describe("evidence map: wording rules and file names", () => {
  const FILES = ["../../assets/evidence-map.js", "../../assets/evidence-map.css", "../../assets/evidence_maps/index.json"];
  it("never writes 'proven' or 'effective' in the UI files or the tab markup", () => {
    for (const file of FILES) assert.ok(!/\b(proven|effective|effectiveness)\b/i.test(read(file)), file);
    const html = read("../../explore.html");
    const block = html.slice(html.indexOf('id="panel-topicmap"'), html.indexOf('id="panel-takeaways"'));
    assert.ok(block.length > 200 && !/\b(proven|effective)\b/i.test(block));
  });

  it("says 'uncalibrated' and 'not findings' next to the gap candidates", () => {
    const js = read("../../assets/evidence-map.js");
    assert.match(js, /uncalibrated/);
    assert.match(js, /not findings/);
    assert.match(js, /No research gap was derived for this topic\./);
    assert.match(js, /not found in the searched sources/i);
  });

  it("builds file URLs only from a plain slug", () => {
    assert.equal(EM.mapUrl("nidra"), "/assets/evidence_maps/nidra.json");
    for (const bad of ["", "../x", "A", "a/b", "a.json", "-x", "x".repeat(65)]) assert.equal(EM.mapUrl(bad), "", bad);
  });

  it("the topic list keeps only plain slugs", () => {
    assert.deepEqual(EM.normalizeIndex({ maps: [{ slug: "a", topic: "A" }, { slug: "../b" }, { slug: "c" }, null] }), [{ slug: "a", topic: "A" }, { slug: "c", topic: "c" }]);
    assert.deepEqual(EM.normalizeIndex(null), []);
  });
});

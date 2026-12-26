import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { FACTS_NOTE, factLink, forgetHarvest, harvestFacts, loadHarvest } from "../../api/harvest_lane.mjs";

// A small store shaped exactly as tools/harvest_sources.py --export writes it.
const STORE = {
  source_licences: {
    chembl: { name: "ChEMBL", licence: "CC BY-SA 3.0" },
    clinicaltrials_gov: { name: "ClinicalTrials.gov", licence: "Free to use with attribution to the NLM" },
    mondo: { name: "MONDO disease ontology", licence: "CC BY 4.0" },
  },
  terms: {
    curcumin: [0, 1],
    "withania somnifera": [2],
    psoriasis: [3],
    "a prospective trial of ayurveda for coronary artery disease": [4],
  },
  about: { "type 2 diabetes mellitus (t2dm)": [5], "coronary artery disease": [4] },
  facts: [
    { kind: "compound", id: "CHEMBL140", name: "CURCUMIN", formula: "C21H20O6", inchikey: "VFLD-1",
      sources: [{ source: "chembl", record: "CHEMBL140" }] },
    { kind: "compound", id: "CHEMBL999", name: "curcumin", formula: "C21H20O6",
      sources: [{ source: "chembl", record: "CHEMBL999" }] },
    { kind: "taxon", id: "txid159465", name: "Withania somnifera", rank: "species", sources: [{ source: "ncbi_taxonomy", record: "159465" }] },
    { kind: "disease", id: "MONDO:0005083", name: "psoriasis", sources: [{ source: "mondo", record: "MONDO:0005083" }] },
    { kind: "trial", id: "NCT01", name: "A Prospective Trial of Ayurveda for Coronary Artery Disease", status: "COMPLETED",
      sources: [{ source: "clinicaltrials_gov", record: "NCT01" }] },
    { kind: "trial", id: "NCT02", name: "Ayurveda Diet for Type 2 Diabetes", status: "COMPLETED",
      sources: [{ source: "clinicaltrials_gov", record: "NCT02" }] },
  ],
};

test("a question reaches the facts it actually names", () => {
  const facts = harvestFacts("What is known about Withania somnifera?", { store: STORE });
  assert.equal(facts.length, 1);
  assert.equal(facts[0].name, "Withania somnifera");
  assert.equal(facts[0].rank, "species");
});

test("a trial is reached by the condition it studies, not only by its title", () => {
  const facts = harvestFacts("Any ayurveda study on type 2 diabetes?", { store: STORE });
  assert.deepEqual(facts.map((f) => f.id), ["NCT02"]);
});

test("a question about one disease does not drag in a trial about another", () => {
  // The fault this test exists for: matching a phrase of the question inside a trial's TITLE made
  // "trial of ayurveda for psoriasis" return the coronary artery disease trial, because that title contains
  // "trial of ayurveda". Titles are identity, not subject, and are never matched that way.
  const facts = harvestFacts("Is there a trial of ayurveda for psoriasis?", { store: STORE });
  assert.ok(!facts.some((f) => f.kind === "trial"), `no trial should be offered, got ${JSON.stringify(facts.map((f) => f.id))}`);
  assert.deepEqual(facts.map((f) => f.name), ["psoriasis"]);
});

test("the same name and formula is shown once, keeping every source", () => {
  const facts = harvestFacts("curcumin", { store: STORE });
  assert.equal(facts.length, 1, "two ChEMBL records named curcumin are one line");
  // Each source keeps its own record link, so collapsing the line never sends a reader to the wrong record.
  assert.deepEqual(facts[0].sources.map((s) => s.url), [
    "https://www.ebi.ac.uk/chembl/compound_report_card/CHEMBL140/",
    "https://www.ebi.ac.uk/chembl/compound_report_card/CHEMBL999/",
  ]);
});

test("a question that names nothing in the store gets nothing", () => {
  assert.deepEqual(harvestFacts("What are the three doshas in Ayurveda?", { store: STORE }), []);
  assert.deepEqual(harvestFacts("", { store: STORE }), []);
});

test("each fact carries its source's licence and a link to the record", () => {
  const [fact] = harvestFacts("psoriasis", { store: STORE });
  assert.equal(fact.sources[0].licence, "CC BY 4.0");
  assert.equal(fact.sources[0].url, "https://monarchinitiative.org/disease/MONDO%3A0005083");
  assert.match(FACTS_NOTE, /not evidence/i);
});

test("a link is only made for a source whose record page is known", () => {
  assert.equal(factLink("clinicaltrials_gov", "NCT04345549"), "https://clinicaltrials.gov/study/NCT04345549");
  assert.equal(factLink("ncbi_taxonomy", "txid159465"), "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=159465");
  assert.equal(factLink("europe_pmc", "x"), null, "a source with no record page gets no link rather than a guessed one");
  assert.equal(factLink("chembl", ""), null);
});

test("a missing or broken export leaves the lane with nothing to offer, not an error", () => {
  forgetHarvest();
  const empty = loadHarvest(join(tmpdir(), "no-such-harvest-index.json"));
  assert.deepEqual(empty.facts, []);
  assert.deepEqual(harvestFacts("curcumin", { store: empty }), []);
  const dir = mkdtempSync(join(tmpdir(), "harvest-"));
  const broken = join(dir, "broken.json");
  writeFileSync(broken, "{ not json", "utf8");
  forgetHarvest();
  assert.deepEqual(loadHarvest(broken).facts, []);
  forgetHarvest();
});

test("the shipped export is readable and every fact names a source", () => {
  forgetHarvest();
  const body = loadHarvest();
  assert.ok(body.facts.length > 0, "the export must ship with the facts the harvest stored");
  for (const fact of body.facts) {
    assert.ok(fact.kind, "every fact says what kind of thing it is");
    assert.ok(Array.isArray(fact.sources) && fact.sources.length, `${fact.name}: a fact with no source cannot be cited`);
  }
  // No abstract or passage text may ride along in the export: the public page must not show it.
  const spilled = body.facts.filter((f) => String(f.detail || "").length > 300);
  assert.deepEqual(spilled, [], "a fact's detail is a short line, never abstract text");
  forgetHarvest();
});

test("the facts file the deployment serves is not excluded from the repository", () => {
  // This caught a real fault: .gitignore held a bare "data/", which matches api/data/ as well, so the export was
  // silently never committed and a deployed site would have carried no facts at all.
  const out = spawnSync("git", ["check-ignore", "api/data/harvest_index.json"], { encoding: "utf8" });
  if (out.error) return; // no git here: nothing to check, and that is not a failure
  assert.notEqual(out.status, 0, "api/data/harvest_index.json must be committed, or the deployment has no facts");
});

import test from "node:test";
import assert from "node:assert/strict";
import { chapterTopic, keepOnTopicVerses } from "../../api/lanes.mjs";
import { fixTypos, keepOnTopicStudies } from "../../api/topic.mjs";
import { createChatHandler } from "../../api/chat.mjs";

const AH21 = { work: "Aṣṭāṅgahṛdayasaṃhitā", reference: "AH Sū. 2.1", text: "brāhme muhūrta uttiṣṭhet svastho rakṣārtham āyuṣaḥ" };
const AH28 = { work: "Aṣṭāṅgahṛdayasaṃhitā", reference: "AH Sū. 2.8", text: "abhyaṅgam ācaren nityaṃ sa jarāśramavātahā" };
const OTHER = { work: "Carakasaṃhitā", reference: "Ca. Ci. 15.5", text: "snāna vyāyāma" };

test("Dinacharya is recognised in its usual spellings", () => {
  for (const q of ["What is Dinacharya?", "dinacaryā", "daily routine in Ayurveda", fixTypos("dincharya ke fayde"), "दिनचर्या क्या है"]) assert.ok(chapterTopic(q), q);
  assert.equal(chapterTopic("What is agni?"), null);
});

test("only verses of the Dinacharya chapters are kept", () => {
  const out = keepOnTopicVerses("What is Dinacharya?", { classical_refs: [AH21, OTHER, { ...AH28, reference: "AH Sū. 20.1", text: "x" }] });
  assert.deepEqual(out.classical_refs.map((r) => r.reference), ["AH Sū. 2.1"]);
});

test("the words clinical and trial do not make a study on topic", () => {
  const out = keepOnTopicStudies("Dinacharya clinical trial", { sources: [
    { number: 1, title: "Protocol for a Randomized Controlled Trial in Parikarthika" }, { number: 2, title: "Practice of selected Dinacarya practices" }], findings: [] });
  assert.deepEqual(out.sources.map((s) => s.number), [2]);
});

test("a Dinacharya question brings the chapter's verses and PubMed's studies", async () => {
  const asked = [];
  const json = (body) => ({ ok: true, status: 200, json: async () => body, text: async () => body });
  const fetchImpl = async (url, init) => {
    const u = String(url);
    if (u.includes("esearch")) { asked.push(decodeURIComponent(u)); return json({ esearchresult: { idlist: ["41819018", "29861591"] } }); }
    if (u.includes("esummary")) return json({ result: { 41819018: { uid: "41819018", title: "Practice of selected Dinacarya practices", pubdate: "2026" }, 29861591: { uid: "29861591", title: "Mukhakantivardhaka Lepa", pubdate: "2017" } } });
    if (u.includes("efetch")) return json("<PubmedArticle><PMID>41819018</PMID><AbstractText>Students know it.</AbstractText></PubmedArticle>");
    const q = JSON.parse(init.body).question;
    asked.push(q);
    const refs = q.startsWith("brāhme") ? [AH21] : q.startsWith("abhyaṅgam") ? [AH28, AH21] : [OTHER];
    return json({ answer: "x", mode: "retrieval_only", sources: [{ number: 1, title: "Lifestyle and heart disease" }], findings: [{ text: "old", source: 1 }], classical_refs: refs });
  };
  const handler = createChatHandler({ fetchImpl, env: { AYURPARAM_RAG_API_URL: "https://rag.example.org" }, logger: { warn() {}, error() {}, info() {} } });
  let sent;
  const res = { status() { return res; }, json(b) { sent = b; }, setHeader() {} };
  await handler({ method: "POST", body: { data: ["What is dincharya?", []] } }, res);
  assert.deepEqual(sent.classical_refs.map((r) => r.reference), ["AH Sū. 2.1", "AH Sū. 2.8"]);
  assert.deepEqual(sent.sources.map((s) => s.pmid), ["41819018"]);
  assert.deepEqual(sent.findings.map((f) => f.text), ["Students know it."]);
  assert.ok(asked.some((a) => a.includes("dinacarya[tiab]")));
});

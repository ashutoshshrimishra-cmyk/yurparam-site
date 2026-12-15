import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { createUploadHandler, isPdf, parseMultipart, MAX_PDF_BYTES } from "../../api/upload.mjs";
import { analyseSanskrit, dandaSuggestion, queriesFromTranscript } from "../../api/sanskrit_check.mjs";
import { TEMPLATES, mergeKeywords } from "../../api/upload_templates.mjs";

function pdf(extra = " synthetic test pdf") {
  return Buffer.concat([Buffer.from("%PDF-1.4\n"), Buffer.from(extra)]);
}

function form(fields, boundary = "----anvesha") {
  const chunks = [];
  for (const field of fields) {
    chunks.push(Buffer.from(`--${boundary}\r\n`));
    const name = `Content-Disposition: form-data; name="${field.name}"`;
    const file = field.filename ? `; filename="${field.filename}"` : "";
    chunks.push(Buffer.from(`${name}${file}\r\n\r\n`));
    chunks.push(Buffer.isBuffer(field.body) ? field.body : Buffer.from(String(field.body)));
    chunks.push(Buffer.from("\r\n"));
  }
  chunks.push(Buffer.from(`--${boundary}--\r\n`));
  return { body: Buffer.concat(chunks), type: `multipart/form-data; boundary=${boundary}` };
}

function fakeRes() {
  return {
    statusCode: 200,
    payload: null,
    headers: {},
    setHeader(name, value) { this.headers[name] = value; return this; },
    status(code) { this.statusCode = code; return this; },
    json(payload) { this.payload = payload; }
  };
}

const dictionary = [
  { word: "वायु", source_id: "cologne_mw", iast: "vāyu" },
  { word: "गुप्त", source_id: "ayurjnanam_iitk", iast: "should-not-load" }
];

describe("upload templates", () => {
  it("has five editable English templates and a keyword slot", () => {
    assert.equal(TEMPLATES.length, 5);
    for (const item of TEMPLATES) {
      assert.match(item.text, /\{\{keywords\}\}/);
      assert.match(item.text, /QUERIES:/);
      assert.ok(item.text.length > 400);
      assert.equal(item.text.includes("आयुर्ज्ञानम्"), false);
    }
    assert.match(mergeKeywords("Work: {{keywords}}", "Ashtanga Hridaya, sutrasthana, shloka"), /Ashtanga Hridaya, sutrasthana, shloka/);
  });
});

describe("sanskrit check", () => {
  it("flags an unmatched word and refuses Ayurjnanam", () => {
    const text = "वायु अज्ञातम्";
    const result = analyseSanskrit(text, dictionary);
    assert.equal(result.original, text);
    assert.equal(result.danda_applied_to_original, false);
    assert.equal(dandaSuggestion("a | b ||").includes("॥"), true);
    assert.equal(result.words.find((item) => item.word === "अज्ञातम्").status, "uncertain");
    assert.equal(result.words.find((item) => item.word === "वायु").status, "matched");
    assert.equal(result.words.some((item) => item.iast === "should-not-load"), false);
    assert.ok(result.refused_sources.length >= 1);
  });

  it("reads queries from the transcript and does not invent a sixth", () => {
    const transcript = "QUERIES:\n- brahme muhurta sleep\n- dinacarya daily routine\n";
    const queries = queriesFromTranscript(transcript, { words: [{ status: "matched", word: "extra" }] });
    assert.deepEqual(queries.slice(0, 2), ["brahme muhurta sleep", "dinacarya daily routine"]);
  });
});

describe("upload handler", () => {
  it("rejects a file that is not a PDF", async () => {
    const packed = form([{ name: "file", filename: "x.pdf", body: Buffer.from("hello") }, { name: "prompt", body: "x".repeat(50) }]);
    const res = fakeRes();
    await createUploadHandler({ env: { GEMINI_API_KEY: "TEST" } })({ method: "POST", headers: { "content-type": packed.type }, body: packed.body }, res);
    assert.equal(res.statusCode, 400);
    assert.match(res.payload.error, /not a PDF/);
  });

  it("rejects a PDF over 4 MB", async () => {
    const big = Buffer.concat([Buffer.from("%PDF-1.4\n"), Buffer.alloc(MAX_PDF_BYTES)]);
    assert.equal(isPdf(pdf()), true);
    const packed = form([{ name: "file", filename: "big.pdf", body: big }, { name: "prompt", body: "x".repeat(50) }]);
    const res = fakeRes();
    await createUploadHandler({ env: { GEMINI_API_KEY: "TEST" } })({ method: "POST", headers: { "content-type": packed.type }, body: packed.body }, res);
    assert.equal(res.statusCode, 413);
  });

  it("sends the transcript queries to the research engine and keeps uncertain words", async () => {
    const calls = [];
    const fetchImpl = async (url, options) => {
      calls.push({ url, options });
      if (String(url).includes("generateContent")) {
        return { ok: true, json: async () => ({ candidates: [{ content: { parts: [{ text: "वायुः page 1\nQUERIES:\n- vayu in Ashtanga Hridaya sutrasthana\n" }] } }] }) };
      }
      return { ok: true, json: async () => ({ answer: "Retrieved 0 modern studies.", gaps: ["No modern study was retrieved for this question."] }) };
    };
    const packed = form([
      { name: "file", filename: "page.pdf", body: pdf() },
      { name: "template_id", body: "t4" },
      { name: "keywords", body: "Ashtanga Hridaya, sutrasthana, shloka" },
      { name: "prompt", body: TEMPLATES[3].text }
    ]);
    const res = fakeRes();
    await createUploadHandler({
      fetchImpl,
      dictionary,
      env: { GEMINI_API_KEY: "TEST-KEY", AYURPARAM_RAG_API_URL: "https://example-rag.hf.space" }
    })({ method: "POST", headers: { "content-type": packed.type }, body: packed.body }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.sanskrit.words.find((item) => item.word === "वायुः").status, "uncertain");
    assert.deepEqual(res.payload.queries, ["vayu in Ashtanga Hridaya sutrasthana"]);
    assert.equal(res.payload.research.ran, true);
    assert.match(calls[1].options.body, /vayu in Ashtanga Hridaya/);
    assert.equal(calls[0].options.headers["x-goog-api-key"], "TEST-KEY");
    assert.ok(!JSON.stringify(res.payload).includes("TEST-KEY"));
  });
});

describe("multipart", () => {
  it("round-trips a small PDF part", () => {
    const packed = form([{ name: "file", filename: "a.pdf", body: pdf("ok") }]);
    const parts = parseMultipart(packed.body, packed.type);
    assert.equal(isPdf(parts[0].body), true);
  });
});

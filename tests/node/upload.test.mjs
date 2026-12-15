import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { createUploadHandler, isPdf, parseMultipart, parseOcrOutput, MAX_PDF_BYTES, DEFAULT_GEMINI_MODEL, readGeminiModel } from "../../api/upload.mjs";
import { analyseSanskrit, analyseSanskritWithVidyut, dandaSuggestion, queriesFromTranscript } from "../../api/sanskrit_check.mjs";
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
  { word: "वायु", source_id: "vidyut", iast: "vāyu", lemma: "वायु" },
  { word: "गुप्त", source_id: "ayurjnanam_iitk", iast: "should-not-load" }
];
const silentLogger = { info() {}, error() {} };

describe("upload templates", () => {
  it("has five editable English templates and a keyword slot", () => {
    assert.equal(TEMPLATES.length, 5);
    for (const item of TEMPLATES) {
      assert.match(item.text, /\{\{keywords\}\}/);
      assert.match(item.text, /QUERIES:/);
      assert.ok(item.text.length > 400);
      assert.equal(item.text.includes("आयुर्ज्ञानम्"), false);
    }
    assert.match(TEMPLATES[0].text, /Sanskrit orthography.*inflected forms/);
    assert.match(mergeKeywords("Work: {{keywords}}", "Ashtanga Hridaya, sutrasthana, shloka"), /Ashtanga Hridaya, sutrasthana, shloka/);
    assert.match(mergeKeywords("OCR transcript", ""), /SEARCH_TERMS:/);
    assert.match(mergeKeywords("OCR transcript", ""), /never guess/i);
  });
});

describe("OCR search terms", () => {
  it("separates bounded IAST terms from the transcript and rejects guessed or malformed lines", () => {
    const parsed = parseOcrOutput(
      "अथातो दीर्घञ्जीवितीयम्\nSEARCH_TERMS:\n- dīrghañjīvitīya\n- Caraka\n- सūtra\n- dīrghañjīvitīya\n- Bharadvāja"
    );
    assert.equal(parsed.transcript, "अथातो दीर्घञ्जीवितीयम्");
    assert.deepEqual(parsed.searchTerms, ["dīrghañjīvitīya", "Caraka", "Bharadvāja"]);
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
    assert.equal(result.recognised_count, 1);
    assert.equal(result.total_count, 2);
  });

  it("reports unavailable lexicons without marking every word uncertain", () => {
    const result = analyseSanskrit("वायु अज्ञातम्");
    assert.equal(result.recognised_count, 0);
    assert.equal(result.total_count, 2);
    assert.equal(result.uncertain_count, 0);
    assert.ok(result.missing_lexicons.includes("Vidyut"));
    assert.ok(result.words.every((item) => item.status === "unavailable"));
  });

  it("runs the Vidyut checker and preserves per-occurrence counts when data is missing", async () => {
    const result = await analyseSanskritWithVidyut("वायु वायु", {
      env: { VIDYUT_DATA: "/definitely/missing/vidyut-data" }
    });
    assert.equal(result.total_count, 2);
    assert.equal(result.recognised_count, 0);
    assert.equal(result.uncertain_count, 0);
    assert.ok(result.missing_lexicons.includes("Vidyut"));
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

  it("returns OCR and Sanskrit analysis for the user's later RAG question", async () => {
    const calls = [];
    const fetchImpl = async (url, options) => {
      calls.push({ url, options });
      if (String(url).includes("generateContent")) {
        return { ok: true, json: async () => ({ candidates: [{ content: { parts: [{ text: "वायुः page 1\nQUERIES:\n- vayu in Ashtanga Hridaya sutrasthana\nSEARCH_TERMS:\n- aṣṭāṅgahṛdaya\n- sūtrasthāna\n- vāyu\n- doṣa\n- cikitsā\n- nidrā" }] } }] }) };
      }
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
      logger: silentLogger,
      env: { GEMINI_API_KEY: "TEST-KEY" }
    })({ method: "POST", headers: { "content-type": packed.type }, body: packed.body }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.payload.sanskrit.words.find((item) => item.word === "वायुः").status, "uncertain");
    assert.match(res.payload.transcript, /वायुः page 1/);
    assert.doesNotMatch(res.payload.sanskrit.original, /SEARCH_TERMS/);
    assert.doesNotMatch(res.payload.transcript, /SEARCH_TERMS/);
    assert.deepEqual(res.payload.search_terms, ["aṣṭāṅgahṛdaya", "sūtrasthāna", "vāyu", "doṣa", "cikitsā", "nidrā"]);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].options.headers["x-goog-api-key"], "TEST-KEY");
    assert.ok(!JSON.stringify(res.payload).includes("TEST-KEY"));
  });

  it("reads the model from GEMINI_MODEL and names a missing model in the response", async () => {
    const logs = [];
    const calls = [];
    const fetchImpl = async (url) => {
      calls.push(String(url));
      return {
        ok: false,
        status: calls.length === 1 ? 404 : 400,
        text: async () => JSON.stringify({ error: { message: "models/test-ocr-model not found" } })
      };
    };
    const packed = form([
      { name: "file", filename: "page.pdf", body: pdf() },
      { name: "template_id", body: "t1" },
      { name: "prompt", body: TEMPLATES[0].text }
    ]);
    const res = fakeRes();
    const handler = createUploadHandler({
      fetchImpl,
      logger: { info: (message) => logs.push(message), error: (message) => logs.push(message) },
      env: { GEMINI_API_KEY: "TEST-KEY", GEMINI_MODEL: "test-ocr-model" }
    });
    for (let attempt = 0; attempt < 2; attempt++) {
      const response = fakeRes();
      await handler({ method: "POST", headers: { "content-type": packed.type }, body: packed.body }, response);
      assert.equal(response.statusCode, 502);
      assert.match(response.payload.error, /test-ocr-model/);
    }
    assert.ok(calls[0].includes("/models/test-ocr-model:generateContent"));
    assert.ok(calls[1].includes("/models/test-ocr-model:generateContent"));
    assert.ok(logs.some((message) => message.includes("test-ocr-model")));
  });

  it("uses the configured default model when GEMINI_MODEL is empty", () => {
    assert.equal(readGeminiModel({}), DEFAULT_GEMINI_MODEL);
    assert.equal(readGeminiModel({ GEMINI_MODEL: "  custom-model  " }), "custom-model");
  });
});

describe("multipart", () => {
  it("round-trips a small PDF part", () => {
    const packed = form([{ name: "file", filename: "a.pdf", body: pdf("ok") }]);
    const parts = parseMultipart(packed.body, packed.type);
    assert.equal(isPdf(parts[0].body), true);
  });
});

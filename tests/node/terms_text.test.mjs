// The topics of a page the browser has read itself.
import test from "node:test";
import assert from "node:assert/strict";
import { termsInText, toIast } from "../../api/terms.mjs";
import { createUploadHandler } from "../../api/upload.mjs";

test("Devanagari is written in IAST", () => {
  assert.equal(toIast("आमवातः"), "āmavātaḥ");
  assert.equal(toIast("मन्दाग्नेः"), "mandāgneḥ");
});

test("topics are found in Sanskrit with endings, and in English text", () => {
  const found = termsInText("विरुद्धाहारचेष्टस्य मन्दाग्नेर्निश्चलस्य च । गात्रमामवातः । आमवातस्य");
  assert.ok(found.includes("mandāgni"), found.join());
  assert.ok(found.includes("āmavāta"), found.join());
  assert.deepEqual(termsInText("GraphQL API and bulk downloads for a backend database"), []);
});

test("the upload endpoint answers text with its topics, and needs no key for it", async () => {
  const res = { status(c) { this.code = c; return this; }, json(x) { this.body = x; return this; }, setHeader() {} };
  await createUploadHandler({ env: {}, logger: {} })({ method: "POST", headers: { "content-type": "application/json" }, body: Buffer.from(JSON.stringify({ text: "Amavata and amavata" })) }, res);
  assert.equal(res.code, 200);
  assert.deepEqual(res.body.search_terms, ["āmavāta"]);
});

test("sattva in a verse is not taken for the therapy", async () => {
  const { termsInText: find } = await import("../../api/terms.mjs");
  assert.deepEqual(find("सत्त्वमात्मा शरीरं च त्रयमेतत्त्रिदण्डवत्"), []);
  assert.deepEqual(find("सत्त्वावजयः पुनरहितेभ्योऽर्थेभ्यो मनोनिग्रहः"), ["sattvāvajaya"]);
});

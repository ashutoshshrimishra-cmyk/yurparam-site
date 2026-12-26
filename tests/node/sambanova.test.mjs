import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { SAMBANOVA_BASE, SAMBANOVA_MODELS, SambanovaSpent, askSambanova } from "../../api/sambanova.mjs";

const quiet = { warn() {}, info() {} };
const reply = (content) => async () => ({ ok: true, status: 200, json: async () => ({ choices: [{ message: { content } }] }) });

describe("SambaNova writes the answer", () => {
  it("asks DeepSeek first, as the chat/completions body of an OpenAI-compatible API", async () => {
    const sent = [];
    const fetchImpl = async (url, init) => { sent.push({ url, init }); return (await reply("TEST answer [1].")())
      ; };
    const out = await askSambanova("TEST prompt", { fetchImpl, key: "TEST-KEY", logger: quiet });
    assert.deepEqual(out, { text: "TEST answer [1].", model: "DeepSeek-V3.1" });
    assert.equal(sent[0].url, `${SAMBANOVA_BASE}/chat/completions`);
    const body = JSON.parse(sent[0].init.body);
    assert.equal(body.model, "DeepSeek-V3.1");
    assert.equal(body.stream, false);
    assert.deepEqual(body.messages, [{ role: "user", content: "TEST prompt" }]);
  });

  it("falls back to the Llama model when the first has used up the day", async () => {
    let n = 0;
    const fetchImpl = async (...args) => { n += 1; return n === 1 ? { ok: false, status: 429 } : reply("TEST from the second model.")(...args); };
    const out = await askSambanova("TEST prompt", { fetchImpl, key: "TEST-KEY", logger: quiet });
    assert.deepEqual(out, { text: "TEST from the second model.", model: "Meta-Llama-3.3-70B-Instruct" });
  });

  it("says so when every model has used up the day, rather than looking like a fault", async () => {
    const fetchImpl = async () => ({ ok: false, status: 429 });
    await assert.rejects(() => askSambanova("TEST prompt", { fetchImpl, key: "TEST-KEY", logger: quiet }), SambanovaSpent);
  });

  it("is not asked without a key, and never carries one into a log line", async () => {
    const said = [];
    const logger = { warn: (line) => said.push(line), info: (line) => said.push(line) };
    assert.equal(await askSambanova("TEST prompt", { key: "", logger }), null);
    await askSambanova("TEST prompt", { fetchImpl: async () => ({ ok: false, status: 500 }), key: "TEST-SECRET-KEY", logger });
    assert.ok(said.length, "a failure is reported");
    assert.ok(!said.join(" ").includes("TEST-SECRET-KEY"), `the key must not reach a log line: ${said.join(" ")}`);
  });

  it("sends the key as a bearer token and nothing else of the user's", async () => {
    const sent = [];
    const fetchImpl = async (url, init) => { sent.push(init); return reply("TEST.")(); };
    await askSambanova("TEST prompt", { fetchImpl, key: "TEST-KEY", logger: quiet });
    assert.equal(sent[0].headers.Authorization, "Bearer TEST-KEY");
    assert.ok(!JSON.stringify(sent[0]).includes("@"), "no address of the user's travels with the request");
  });

  it("returns nothing, rather than throwing, when the reply carries no text or the call fails", async () => {
    for (const fetchImpl of [
      async () => ({ ok: true, status: 200, json: async () => ({ choices: [] }) }),
      async () => ({ ok: false, status: 500 }),
      async () => { throw new Error("network"); }
    ]) assert.equal(await askSambanova("TEST prompt", { fetchImpl, key: "TEST-KEY", logger: quiet }), null);
  });

  it("names both models, DeepSeek first", () => {
    assert.deepEqual(SAMBANOVA_MODELS, ["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct"]);
  });
});

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  DEFAULT_CHAT_API_URL,
  MAX_BODY_BYTES,
  createChatHandler,
  extractQuestion,
  parseGradioEvents,
  readChatConfig
} from "../../api/chat.mjs";

function fakeResponse() {
  const res = {
    statusCode: null,
    payload: null,
    headers: {},
    setHeader(name, value) {
      res.headers[name.toLowerCase()] = value;
    },
    status(code) {
      res.statusCode = code;
      return res;
    },
    json(payload) {
      res.payload = payload;
    }
  };
  return res;
}

const silentLogger = { error() {} };

function gradioFetch({ answer = "Dinacharya is a daily routine.", calls = [] } = {}) {
  return async (url, options = {}) => {
    calls.push({ url, options });
    if (options.method === "POST") {
      return new Response(JSON.stringify({ event_id: "evt 1" }), { status: 200 });
    }
    return new Response(`event: complete\ndata: ${JSON.stringify([answer])}\n\n`, { status: 200 });
  };
}

async function call(handler, req) {
  const res = fakeResponse();
  await handler(req, res);
  return res;
}

describe("extractQuestion", () => {
  it("accepts a parsed body and trims the question", () => {
    assert.equal(extractQuestion({ data: ["  Agni kya hai?  ", []] }), "Agni kya hai?");
  });

  it("accepts a JSON string or Buffer body, as Vercel may pass", () => {
    assert.equal(extractQuestion('{"data":["Dosha?",[]]}'), "Dosha?");
    assert.equal(extractQuestion(Buffer.from('{"data":["Dosha?",[]]}')), "Dosha?");
  });

  it("rejects missing, empty, non-string and over-long questions with 400", () => {
    for (const body of [undefined, null, {}, { data: [] }, { data: ["   "] }, { data: [42] }, { data: ["a".repeat(601)] }]) {
      assert.throws(() => extractQuestion(body), { statusCode: 400 }, JSON.stringify(body));
    }
  });

  it("allows exactly 600 characters", () => {
    assert.equal(extractQuestion({ data: ["a".repeat(600)] }).length, 600);
  });

  it("rejects invalid JSON strings with 400", () => {
    assert.throws(() => extractQuestion("{bad"), { statusCode: 400 });
  });

  it("rejects bodies over 64 KiB with 413, parsed or not", () => {
    const pad = "x".repeat(MAX_BODY_BYTES);
    assert.throws(() => extractQuestion({ data: ["hi"], pad }), { statusCode: 413 });
    assert.throws(() => extractQuestion(JSON.stringify({ data: ["hi"], pad })), { statusCode: 413 });
  });
});

describe("readChatConfig", () => {
  it("defaults to the current Space and a 55 s timeout", () => {
    assert.deepEqual(readChatConfig({}), { apiUrl: DEFAULT_CHAT_API_URL, timeoutMs: 55_000 });
  });

  it("reads URL and timeout from the environment", () => {
    const config = readChatConfig({
      AYURPARAM_CHAT_API_URL: "https://example.hf.space/gradio_api/call/chat/",
      AYURPARAM_CHAT_TIMEOUT_MS: "1200"
    });
    assert.deepEqual(config, { apiUrl: "https://example.hf.space/gradio_api/call/chat", timeoutMs: 1200 });
  });

  it("allows http only for localhost", () => {
    assert.equal(readChatConfig({ AYURPARAM_CHAT_API_URL: "http://127.0.0.1:9/chat" }).apiUrl, "http://127.0.0.1:9/chat");
    assert.throws(() => readChatConfig({ AYURPARAM_CHAT_API_URL: "http://example.com/chat" }));
  });

  it("rejects invalid timeouts", () => {
    for (const value of ["0", "-5", "1.5", "soon"]) {
      assert.throws(() => readChatConfig({ AYURPARAM_CHAT_TIMEOUT_MS: value }), undefined, value);
    }
  });
});

describe("parseGradioEvents", () => {
  it("returns the complete answer", () => {
    assert.equal(parseGradioEvents('event: generating\ndata: ["Dina"]\n\nevent: complete\ndata: ["Dinacharya"]\n\n'), "Dinacharya");
  });

  it("throws on an error event or malformed data", () => {
    assert.throws(() => parseGradioEvents("event: error\ndata: null\n\n"));
    assert.throws(() => parseGradioEvents("event: complete\ndata: {oops\n\n"));
    assert.throws(() => parseGradioEvents('event: complete\ndata: ["  "]\n\n'));
  });
});

describe("chat handler", () => {
  it("returns 405 with an Allow header for non-POST requests", async () => {
    const res = await call(createChatHandler({ fetchImpl: gradioFetch(), env: {}, logger: silentLogger }), { method: "GET" });
    assert.equal(res.statusCode, 405);
    assert.equal(res.headers.allow, "POST");
  });

  it("validates before contacting the Space", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: gradioFetch({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["a".repeat(601)] } });
    assert.equal(res.statusCode, 400);
    assert.equal(calls.length, 0);
  });

  it("forwards only the trimmed question and returns the answer", async () => {
    const calls = [];
    const handler = createChatHandler({ fetchImpl: gradioFetch({ calls }), env: {}, logger: silentLogger });
    const res = await call(handler, {
      method: "POST",
      body: { data: ["  Dinacharya?  ", ["injected history"]], session_hash: "x", fn_index: 99 }
    });
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.payload, { answer: "Dinacharya is a daily routine." });
    assert.equal(calls[0].url, DEFAULT_CHAT_API_URL);
    // The Space's /chat endpoint takes one input (message); client-sent history is dropped.
    assert.deepEqual(JSON.parse(calls[0].options.body), { data: ["Dinacharya?"] });
    assert.equal(calls[1].url, `${DEFAULT_CHAT_API_URL}/evt%201`);
    assert.ok(calls.every((entry) => entry.options.signal instanceof AbortSignal));
  });

  it("sends HF_TOKEN only upstream, never back to the browser", async () => {
    const calls = [];
    const env = { HF_TOKEN: "TEST-ONLY-NOT-A-TOKEN" };
    const handler = createChatHandler({ fetchImpl: gradioFetch({ calls }), env, logger: silentLogger });
    const res = await call(handler, { method: "POST", body: { data: ["Agni?"] } });
    assert.equal(res.statusCode, 200);
    assert.ok(calls.every((entry) => entry.options.headers.Authorization === "Bearer TEST-ONLY-NOT-A-TOKEN"));
    assert.ok(!JSON.stringify(res.payload).includes("TEST-ONLY") && !JSON.stringify(res.headers).includes("TEST-ONLY"));
  });

  it("returns 504 when the Space does not answer within the timeout", async () => {
    const hanging = (_url, { signal }) =>
      new Promise((_resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
    const handler = createChatHandler({ fetchImpl: hanging, env: { AYURPARAM_CHAT_TIMEOUT_MS: "30" }, logger: silentLogger });
    const started = Date.now();
    const res = await call(handler, { method: "POST", body: { data: ["hi"] } });
    assert.equal(res.statusCode, 504);
    assert.ok(Date.now() - started < 2000);
    assert.deepEqual(Object.keys(res.payload), ["error"]);
  });

  it("never returns upstream detail to the browser", async () => {
    const secret = "INTERNAL-TRACE ZeroGPU quota user=abc";
    const cases = [
      async () => new Response("nope", { status: 503 }),
      async (_url, options) =>
        options.method === "POST"
          ? new Response(JSON.stringify({ detail: secret }), { status: 200 })
          : new Response("", { status: 200 }),
      async (_url, options) =>
        options.method === "POST"
          ? new Response(JSON.stringify({ event_id: "e" }), { status: 200 })
          : new Response(`event: error\ndata: "${secret}"\n\n`, { status: 200 }),
      async () => {
        throw new Error(secret);
      }
    ];
    for (const fetchImpl of cases) {
      const logged = [];
      const handler = createChatHandler({ fetchImpl, env: {}, logger: { error: (...args) => logged.push(args.join(" ")) } });
      const res = await call(handler, { method: "POST", body: { data: ["hi"] } });
      assert.equal(res.statusCode, 502);
      assert.deepEqual(Object.keys(res.payload), ["error"]);
      assert.ok(!JSON.stringify(res.payload).includes(secret));
      assert.equal(logged.length, 1);
    }
  });

  it("returns 500 without detail when the configuration is invalid", async () => {
    const calls = [];
    const handler = createChatHandler({
      fetchImpl: gradioFetch({ calls }),
      env: { AYURPARAM_CHAT_API_URL: "http://evil.example/chat" },
      logger: silentLogger
    });
    const res = await call(handler, { method: "POST", body: { data: ["hi"] } });
    assert.equal(res.statusCode, 500);
    assert.equal(calls.length, 0);
    assert.ok(!JSON.stringify(res.payload).includes("evil"));
  });
});

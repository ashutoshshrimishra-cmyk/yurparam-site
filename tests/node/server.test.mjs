import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
import { createRequire } from "node:module";
import { after, before, describe, it } from "node:test";
import { SUGGESTED_QUESTIONS, suggestionsFor } from "../../api/topic.mjs";

const require = createRequire(import.meta.url);
const { createServer } = require("../../server.js");

function listen(server) {
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server.address().port)));
}

function close(server) {
  return new Promise((resolve) => server.close(resolve));
}

// Minimal stand-in for the research API (POST /search) so no test reaches Hugging Face.
const fakeGradio = http.createServer((request, response) => {
  let body = "";
  request.on("data", (chunk) => (body += chunk));
  request.on("end", () => {
    fakeGradio.lastBody = JSON.parse(body);
    fakeGradio.lastPath = request.url;
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify({ answer: `echo: ${fakeGradio.lastBody.question}`, sources: [], classical_refs: [], findings: [], gaps: [] }));
  });
});

let base;
let app;
let savedUrl;
// A shell that exported .env.local must not change what these tests see: the optional switches are cleared and restored.
const SWITCHES = ["AYURPARAM_MODEL_WRITES_ANSWER", "AYURPARAM_CLASSICAL_SECOND_PASS", "AYURPARAM_GROUNDED_ANSWER", "AYURPARAM_PUBMED_FALLBACK",
  "AYURPARAM_MODEL_TIMEOUT_MS", "AYURPARAM_TOTAL_BUDGET_MS", "AYURPARAM_GROUNDED_TIMEOUT_MS"];
const savedSwitches = {};

before(async () => {
  for (const name of SWITCHES) {
    savedSwitches[name] = process.env[name];
    delete process.env[name];
  }
  process.env.AYURPARAM_CLASSICAL_SECOND_PASS = "0";   // on by default; these tests check one search
  process.env.AYURPARAM_PUBMED_FALLBACK = "0";         // the upstream here is a fake; without this the test calls PubMed itself
  const gradioPort = await listen(fakeGradio);
  savedUrl = process.env.AYURPARAM_RAG_API_URL;
  process.env.AYURPARAM_RAG_API_URL = `http://127.0.0.1:${gradioPort}`;
  app = createServer();
  base = `http://127.0.0.1:${await listen(app)}`;
});

after(async () => {
  for (const name of SWITCHES) {
    if (savedSwitches[name] === undefined) delete process.env[name];
    else process.env[name] = savedSwitches[name];
  }
  if (savedUrl === undefined) delete process.env.AYURPARAM_RAG_API_URL;
  else process.env.AYURPARAM_RAG_API_URL = savedUrl;
  await close(app);
  await close(fakeGradio);
});

describe("static routes", () => {
  const pages = [
    ["/", "AyurParam Research Explorer"],
    ["/index.html", "AyurParam Research Explorer"],
    ["/explore", "AyurParam Research Explorer"],
    ["/explore.html", "AyurParam Research Explorer"],
    ["/explore?x=1", "AyurParam Research Explorer"],
    ["/chat", "AyurParam Chat"],
    ["/chat.html", "AyurParam Chat"]
  ];
  for (const [path, title] of pages) {
    it(`GET ${path} serves "${title}"`, async () => {
      const response = await fetch(base + path);
      assert.equal(response.status, 200);
      assert.match(response.headers.get("content-type"), /^text\/html/);
      assert.ok((await response.text()).includes(`<title>${title}</title>`));
    });
  }

  const assets = [
    ["/assets/explore.css", /^text\/css/],
    ["/assets/explore.js", /^text\/javascript/],
    ["/assets/cards-live.js", /^text\/javascript/],
    ["/assets/evidence-map.js", /^text\/javascript/],
    ["/assets/evidence-map.css", /^text\/css/],
    ["/assets/evidence_maps/nidra.json", /^application\/json/],
    ["/assets/evidence_maps/index.json", /^application\/json/],
    ["/assets/lanes-panel.js", /^text\/javascript/],
    ["/assets/lanes.css", /^text\/css/],
    ["/assets/suggestions.js", /^text\/javascript/],
    ["/assets/demo_questions.json", /^application\/json/],
    ["/assets/image.png", /^image\/png$/],
    ["/assets/9028195.jpg", /^image\/jpeg$/],
    ["/assets/9028195-clean.jpg", /^image\/jpeg$/]
  ];
  for (const [path, type] of assets) {
    it(`GET ${path} has the right content type`, async () => {
      const response = await fetch(base + path);
      assert.equal(response.status, 200);
      assert.match(response.headers.get("content-type"), type);
    });
  }

  it("serves only evidence map files with a plain name, and a missing map is a 404", async () => {
    for (const path of ["/assets/evidence_maps/no-such-map.json", "/assets/evidence_maps/Bad.json", "/assets/evidence_maps/a.b.json",
      "/assets/evidence_maps/%2e%2e%2f%2e%2e%2fserver.js", "/assets/evidence_maps/", "/assets/evidence_maps/nidra.txt",
      "/data/evidence_maps/nidra.json", "/data/owner/README.md"]) {
      assert.equal((await fetch(base + path)).status, 404, path);
    }
    const body = await (await fetch(`${base}/assets/evidence_maps/nidra.json`)).json();
    assert.equal(body.slug, "nidra");
  });

  it("returns 404 for unknown paths and traversal attempts", async () => {
    for (const path of ["/nope", "/explore/", "/server.js", "/assets/%2e%2e/server.js"]) {
      assert.equal((await fetch(base + path)).status, 404, path);
    }
  });

  it("returns 405 for non-GET page requests", async () => {
    assert.equal((await fetch(`${base}/explore`, { method: "POST" })).status, 405);
  });

  it("survives a malformed Host header", async () => {
    const port = Number(new URL(base).port);
    const reply = await new Promise((resolve, reject) => {
      const socket = net.connect(port, "127.0.0.1", () =>
        socket.write("GET / HTTP/1.1\r\nHost: [bad\r\nConnection: close\r\n\r\n")
      );
      let data = "";
      socket.on("data", (chunk) => (data += chunk));
      socket.on("close", () => resolve(data));
      socket.on("error", reject);
    });
    assert.match(reply, /^HTTP\/1\.1 (200|400)/);
    assert.equal((await fetch(`${base}/`)).status, 200);
  });
});

describe("POST /api/chat", () => {
  const post = (body, init = {}) =>
    fetch(`${base}/api/chat`, { method: "POST", headers: { "Content-Type": "application/json" }, body, ...init });

  it("returns the upstream answer for a valid question", async () => {
    const response = await post(JSON.stringify({ data: ["  Agni?  ", []], extra: "dropped" }));
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), {
      answer: "echo: Agni?", sources: [], classical_refs: [], findings: [], gaps: [], gap_candidates: [], concept_bridges: [], withheld_records: null, search_log: null, mode: "retrieval_only", emergency: null,
      suggestions: suggestionsFor("Agni?"),
      lanes: { modern: { count: 0, second_pass: false, searched_as: null }, classical: { count: 0, second_pass: false, searched_as: null } }
    });
    assert.deepEqual(fakeGradio.lastBody, { question: "Agni?" });
    assert.equal(fakeGradio.lastPath, "/search");
  });

  it("returns 405 with Allow for GET", async () => {
    const response = await fetch(`${base}/api/chat`);
    assert.equal(response.status, 405);
    assert.equal(response.headers.get("allow"), "POST");
  });

  it("rejects bad input", async () => {
    assert.equal((await post("{bad")).status, 400);
    assert.equal((await post(JSON.stringify({ data: ["   "] }))).status, 400);
    assert.equal((await post(JSON.stringify({ data: ["a".repeat(601)] }))).status, 400);
    assert.equal((await post("null")).status, 400);
    assert.equal((await post(JSON.stringify({ data: ["hi"], pad: "x".repeat(70_000) }))).status, 413);
  });
});

import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { readFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRenderVerseHandler } from "../../api/render_verse.mjs";
import { fill, verseKey } from "../../tools/fill_renderings.mjs";

const VERSES = [
  { work: "Suśrutasaṃhitā", reference: "Sū. 21.5", text: "yathā hanti pravṛddhatvān kuṣṭham āturam" },
  { work: "Carakasaṃhitā", reference: "Sū. 1.2", text: "vāyuḥ pittaṃ kaphaś ceti trayo doṣāḥ samāsataḥ" },
];

// The real route, served over real HTTP, with only the model itself faked. This is the whole chain the tool uses.
async function siteSaying(answers, { status = 200 } = {}) {
  let at = 0;
  const fetchImpl = async () => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => ({ choices: [{ message: { content: answers[Math.min(at++, answers.length - 1)] } }] }),
  });
  const handler = createRenderVerseHandler({
    env: { RENDER_VERSE_TOKEN: "test-token", SAMBANOVA_API_KEY: "never-leaves-here" },
    fetchImpl, logger: { error() {} },
  });
  const server = createServer((req, res) => {
    let body = "";
    req.on("data", (chunk) => { body += chunk; });
    req.on("end", () => {
      handler({ method: req.method, headers: req.headers, body }, {
        setHeader: (n, v) => res.setHeader(n, v),
        status(code) { res.statusCode = code; return this; },
        json(payload) { res.setHeader("Content-Type", "application/json"); res.end(JSON.stringify(payload)); return this; },
      });
    });
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  return { site: `http://127.0.0.1:${server.address().port}`, close: () => server.close() };
}

function inADirectory(run) {
  const dir = mkdtempSync(join(tmpdir(), "renderings-"));
  const was = process.cwd();
  process.chdir(dir);
  return Promise.resolve(run()).finally(() => { process.chdir(was); rmSync(dir, { recursive: true, force: true }); });
}

test("the tool fills the store through the route, and the key never reaches it", async () => {
  const { site, close } = await siteSaying(["Just as it destroys the afflicted person when it has grown strong.",
                                            "Wind, bile and phlegm are, in brief, the three doshas."]);
  try {
    await inADirectory(async () => {
      const out = await fill({ site, token: "test-token", verses: VERSES, log() {} });
      assert.equal(out.made, 2);
      const store = JSON.parse(readFileSync("rag/verse_renderings.json", "utf8"));
      const key = verseKey("Suśrutasaṃhitā", "Sū. 21.5");
      assert.match(store.renderings[key].english, /^Just as it destroys/);
      assert.match(store.renderings[key].note, /not a scholar's translation/i);
      // Nothing in the committed store may carry the model key.
      assert.ok(!readFileSync("rag/verse_renderings.json", "utf8").includes("never-leaves-here"));
    });
  } finally { close(); }
});

test("a verse already rendered is not asked for again", async () => {
  const { site, close } = await siteSaying(["A rendering of the verse."]);
  try {
    await inADirectory(async () => {
      const first = await fill({ site, token: "test-token", verses: [VERSES[0]], log() {} });
      const second = await fill({ site, token: "test-token", verses: [VERSES[0]], log() {} });
      assert.equal(first.made, 1);
      assert.deepEqual([second.made, second.held], [0, 1]);
    });
  } finally { close(); }
});

test("a rejected rendering is left out and the run carries on", async () => {
  const { site, close } = await siteSaying(["From Charaka 15.10-11 this verse says so.", "Wind, bile and phlegm."]);
  try {
    await inADirectory(async () => {
      const out = await fill({ site, token: "test-token", verses: VERSES, log() {} });
      assert.deepEqual([out.made, out.refused], [1, 1], "one stored, one thrown away, nothing stopped");
      const store = JSON.parse(readFileSync("rag/verse_renderings.json", "utf8"));
      assert.equal(Object.keys(store.renderings).length, 1);
      assert.ok(!JSON.stringify(store).includes("15.10-11"), "a fabricated citation never reaches the store");
    });
  } finally { close(); }
});

test("a spent allowance stops the run and keeps what was already made", async () => {
  const { site, close } = await siteSaying([""], { status: 429 });
  try {
    await inADirectory(async () => {
      const out = await fill({ site, token: "test-token", verses: VERSES, log() {} });
      assert.equal(out.made, 0);
      assert.match(out.stopped, /spent/i);
      assert.ok(readFileSync("rag/verse_renderings.json", "utf8").includes("renderings"), "the store is still written");
    });
  } finally { close(); }
});

test("a wrong token gets nothing, whatever the tool asks for", async () => {
  const { site, close } = await siteSaying(["A rendering."]);
  try {
    await inADirectory(async () => {
      const out = await fill({ site, token: "not-the-token", verses: VERSES, log() {} });
      assert.equal(out.made, 0);
      assert.equal(out.failed, 2);
    });
  } finally { close(); }
});

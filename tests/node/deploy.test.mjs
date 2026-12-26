// Vercel's free plan refuses a deploy with more than 12 functions, and the site then silently stays on the old version.
// Only files that answer a request are functions; helper modules are bundled into them.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const root = new URL("../../", import.meta.url);
const config = JSON.parse(fs.readFileSync(new URL("vercel.json", root), "utf8"));
const built = config.builds.find((b) => b.use === "@vercel/node").src.match(/\{(.+)\}/)[1].split(",");

test("exactly the files with a request handler are built as functions", () => {
  const handlers = fs.readdirSync(new URL("api/", root)).filter((f) => f.endsWith(".mjs"))
    .filter((f) => /^export default/m.test(fs.readFileSync(new URL(`api/${f}`, root), "utf8"))).map((f) => f.replace(".mjs", ""));
  assert.deepEqual([...built].sort(), handlers.sort());
  assert.ok(built.length <= 12);
});

const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const port = Number(process.env.PORT) || 5173;
const maxApiBodyBytes = 64 * 1024;
const maxUploadBytes = Math.floor(4.5 * 1024 * 1024);
const pagePath = path.join(__dirname, "index.html");
const explorePagePath = path.join(__dirname, "explore.html");
const assetsPath = path.join(__dirname, "assets");
const files = new Map([
  ["/", { path: explorePagePath, type: "text/html; charset=utf-8" }],
  ["/index.html", { path: explorePagePath, type: "text/html; charset=utf-8" }],
  ["/explore", { path: explorePagePath, type: "text/html; charset=utf-8" }],
  ["/explore.html", { path: explorePagePath, type: "text/html; charset=utf-8" }],
  ["/chat", { path: pagePath, type: "text/html; charset=utf-8" }],
  ["/chat.html", { path: pagePath, type: "text/html; charset=utf-8" }],
  ["/ocr", { path: path.join(__dirname, "ocr.html"), type: "text/html; charset=utf-8" }],
  ["/ocr.html", { path: path.join(__dirname, "ocr.html"), type: "text/html; charset=utf-8" }],
  ...[["core.js", "text/javascript"], ["engine.js", "text/javascript"], ["shelf.js", "text/javascript"], ["reader.js", "text/javascript"], ["camera.js", "text/javascript"], ["inchat.js", "text/javascript"], ["reader.css", "text/css"], ["words.txt", "text/plain"], ["NOTICE.md", "text/markdown"], ["verses.json", "application/json"]]
    .map(([name, type]) => [`/assets/ocr/${name}`, { path: path.join(assetsPath, "ocr", name), type: `${type}; charset=utf-8` }]),
  ["/assets/ocr/sample.jpg", { path: path.join(assetsPath, "ocr", "sample.jpg"), type: "image/jpeg" }],
  ["/assets/ocr/anv.traineddata.gz", { path: path.join(assetsPath, "ocr", "anv.traineddata.gz"), type: "application/gzip" }],
  ["/assets/personal.js", { path: path.join(assetsPath, "personal.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/personal.css", { path: path.join(assetsPath, "personal.css"), type: "text/css; charset=utf-8" }],
  ["/assets/9028195-clean.jpg", { path: path.join(assetsPath, "9028195-clean.jpg"), type: "image/jpeg" }],
  ["/assets/9028195.jpg", { path: path.join(assetsPath, "9028195.jpg"), type: "image/jpeg" }],
  ["/assets/image.png", { path: path.join(assetsPath, "image.png"), type: "image/png" }],
  ["/assets/explore.css", { path: path.join(assetsPath, "explore.css"), type: "text/css; charset=utf-8" }],
  ["/assets/explore.js", { path: path.join(assetsPath, "explore.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/cards-live.js", { path: path.join(assetsPath, "cards-live.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/live-panels.js", { path: path.join(assetsPath, "live-panels.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/literature-panels.js", { path: path.join(assetsPath, "literature-panels.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/literature.css", { path: path.join(assetsPath, "literature.css"), type: "text/css; charset=utf-8" }],
  ["/assets/filters.js", { path: path.join(assetsPath, "filters.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/pdf-chat.js", { path: path.join(assetsPath, "pdf-chat.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/evidence-map.js", { path: path.join(assetsPath, "evidence-map.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/evidence-map.css", { path: path.join(assetsPath, "evidence-map.css"), type: "text/css; charset=utf-8" }],
  ["/assets/lanes-panel.js", { path: path.join(assetsPath, "lanes-panel.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/lanes.css", { path: path.join(assetsPath, "lanes.css"), type: "text/css; charset=utf-8" }],
  ["/assets/suggestions.js", { path: path.join(assetsPath, "suggestions.js"), type: "text/javascript; charset=utf-8" }],
  ["/assets/demo_questions.json", { path: path.join(assetsPath, "demo_questions.json"), type: "application/json; charset=utf-8" }]
]);

function sendJson(response, statusCode, payload) {
  if (response.writableEnded) return;
  response.writeHead(statusCode, { "Content-Type": "application/json; charset=utf-8" });
  response.end(JSON.stringify(payload));
}

function readJsonBody(request) {
  return new Promise((resolve, reject) => {
    let body = "";
    let receivedBytes = 0;
    let bodyTooLarge = false;

    request.setEncoding("utf8");
    request.on("data", (chunk) => {
      receivedBytes += Buffer.byteLength(chunk);
      if (receivedBytes > maxApiBodyBytes) {
        bodyTooLarge = true;
        return;
      }
      body += chunk;
    });
    request.on("end", () => {
      if (bodyTooLarge) {
        const error = new Error("Request body is too large");
        error.statusCode = 413;
        reject(error);
        return;
      }

      try {
        resolve(JSON.parse(body));
      } catch {
        const error = new Error("Request body must be valid JSON");
        error.statusCode = 400;
        reject(error);
      }
    });
    request.on("error", reject);
  });
}

async function handleChatApi(request, response, modulePath = "./api/chat.mjs") {
  if (request.method !== "POST") {
    response.setHeader("Allow", "POST");
    sendJson(response, 405, { error: "Method not allowed" });
    return;
  }

  try {
    // The body cap is enforced here while streaming; question rules live in api/chat.mjs.
    const body = await readJsonBody(request);
    const { default: chatHandler } = await import(modulePath);
    const adaptedResponse = {
      setHeader(name, value) {
        response.setHeader(name, value);
        return adaptedResponse;
      },
      status(statusCode) {
        response.statusCode = statusCode;
        return adaptedResponse;
      },
      json(payload) {
        sendJson(response, response.statusCode || 200, payload);
      }
    };

    await chatHandler({ method: "POST", body }, adaptedResponse);
  } catch (error) {
    const statusCode = Number(error.statusCode) || 500;
    sendJson(response, statusCode, {
      error: statusCode < 500 ? error.message : "Could not complete the chat request"
    });
  }
}

async function handleUploadApi(request, response) {
  if (request.method === "GET") {
    const { default: uploadHandler } = await import("./api/upload.mjs");
    const adapted = adapt(response);
    await uploadHandler({ method: "GET", headers: {}, body: Buffer.alloc(0) }, adapted);
    return;
  }
  if (request.method !== "POST") {
    response.setHeader("Allow", "GET, POST");
    sendJson(response, 405, { error: "Method not allowed" });
    return;
  }
  const chunks = [];
  let received = 0;
  for await (const chunk of request) {
    received += chunk.length;
    if (received > maxUploadBytes) {
      sendJson(response, 413, { error: "The upload is larger than 4.5 MB." });
      return;
    }
    chunks.push(chunk);
  }
  const { default: uploadHandler } = await import("./api/upload.mjs");
  await uploadHandler({
    method: "POST",
    headers: { "content-type": request.headers["content-type"] || "" },
    body: Buffer.concat(chunks)
  }, adapt(response));
}

function adapt(response) {
  return {
    setHeader(name, value) {
      response.setHeader(name, value);
      return this;
    },
    status(statusCode) {
      response.statusCode = statusCode;
      return this;
    },
    json(payload) {
      sendJson(response, response.statusCode || 200, payload);
    }
  };
}

function handleRequest(request, response) {
  const pathname = new URL(request.url, "http://localhost").pathname;

  if (pathname === "/api/upload") {
    void handleUploadApi(request, response);
    return;
  }

  if (pathname === "/api/chat") {
    void handleChatApi(request, response);
    return;
  }

  if (pathname === "/api/health") {
    void (async () => {
      const { default: health } = await import("./api/health.mjs");
      const adapted = { setHeader: (n, v) => { response.setHeader(n, v); return adapted; }, status: (c) => { response.statusCode = c; return adapted; },
        json: (payload) => sendJson(response, response.statusCode || 200, payload) };
      await health({ method: request.method }, adapted);
    })();
    return;
  }

  if (pathname === "/api/summary") {
    void handleChatApi(request, response, "./api/summary.mjs");
    return;
  }

  if (pathname === "/api/mentor") {
    void handleChatApi(request, response, "./api/mentor.mjs");
    return;
  }

  if (pathname === "/api/literature") {
    void handleChatApi(request, response, "./api/literature.mjs");
    return;
  }

  if (request.method !== "GET") {
    response.setHeader("Allow", "GET");
    response.writeHead(405, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Method not allowed");
    return;
  }

  // Topic evidence maps: only /assets/evidence_maps/<slug>.json with a plain slug (the folder is a static asset folder on Vercel too).
  const mapMatch = /^\/assets\/evidence_maps\/([a-z0-9][a-z0-9_-]{0,63})\.json$/.exec(pathname);
  const file = mapMatch
    ? { path: path.join(assetsPath, "evidence_maps", `${mapMatch[1]}.json`), type: "application/json; charset=utf-8" }
    : files.get(pathname);
  if (!file) {
    response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Not found");
    return;
  }

  fs.readFile(file.path, (error, content) => {
    if (error) {
      if (mapMatch && error.code === "ENOENT") {
        response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        response.end("Not found");
        return;
      }
      response.writeHead(500, { "Content-Type": "text/plain; charset=utf-8" });
      response.end("Could not load the requested file");
      return;
    }

    response.writeHead(200, { "Content-Type": file.type });
    response.end(content);
  });
}

function createServer() {
  return http.createServer(handleRequest);
}

module.exports = { createServer };

if (require.main === module) {
  createServer().listen(port, "0.0.0.0", () => {
    console.log(`AyurParam is running at http://localhost:${port}`);
  });
}

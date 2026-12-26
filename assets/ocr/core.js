/* The parts of the Sanskrit OCR reader that need no page: cleaning a scanned page, checking words, matching verses against
   the three open texts, finding verse, chapter and page numbers, and writing a searchable PDF. Used by ocr/reader.js, by
   assets/pdf-chat.js and by the tests (node). Texts: SARIT and the Suśruta Project, CC BY-SA 3.0, see ocr/NOTICE.md. */
(function (root, make) {
  if (typeof module === "object" && module.exports) module.exports = make(); else root.anvOcrCore = make();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  /* ---------- page image ---------- */
  function toGray(rgba, w, h) {
    var g = new Uint8Array(w * h);
    for (var i = 0, p = 0; i < g.length; i++, p += 4) g[i] = (rgba[p] * 77 + rgba[p + 1] * 150 + rgba[p + 2] * 29) >> 8;
    return g;
  }
  // Paper brightness in blocks; a photo has shadows, so every pixel is divided by the paper around it.
  function evenLight(g, w, h) {
    var S = Math.max(16, Math.round(Math.min(w, h) / 40)), bw = Math.ceil(w / S), bh = Math.ceil(h / S), paper = new Float32Array(bw * bh), hist = new Uint32Array(256), x, y;
    for (var by = 0; by < bh; by++) for (var bx = 0; bx < bw; bx++) {
      hist.fill(0); var n = 0;
      for (y = by * S; y < Math.min(h, by * S + S); y += 2) for (x = bx * S; x < Math.min(w, bx * S + S); x += 2) { hist[g[y * w + x]]++; n++; }
      var left = n * 0.12, v = 255; while (v > 0 && (left -= hist[v]) > 0) v--;
      paper[by * bw + bx] = v;
    }
    // A block that is all ink or a picture takes the light of its neighbours.
    var sorted = Float32Array.from(paper).sort(), mid = sorted[sorted.length >> 1], low = sorted[Math.floor(sorted.length * 0.05)];
    if (low > 235) return g;
    var smooth = new Float32Array(paper.length);
    for (by = 0; by < bh; by++) for (bx = 0; bx < bw; bx++) {
      var best = [], dx, dy;
      for (dy = -2; dy <= 2; dy++) for (dx = -2; dx <= 2; dx++) if (by + dy >= 0 && by + dy < bh && bx + dx >= 0 && bx + dx < bw) best.push(paper[(by + dy) * bw + bx + dx]);
      best.sort(function (a, b) { return a - b; });
      smooth[by * bw + bx] = Math.max(best[Math.floor(best.length * 0.6)], mid * 0.35, 40);
    }
    var out = new Uint8Array(g.length);
    for (y = 0; y < h; y++) {
      var fy = Math.min(bh - 1, Math.max(0, y / S - 0.5)), y0 = Math.floor(fy), y1 = Math.min(bh - 1, y0 + 1), ty = fy - y0;
      for (x = 0; x < w; x++) {
        var fx = Math.min(bw - 1, Math.max(0, x / S - 0.5)), x0 = Math.floor(fx), x1 = Math.min(bw - 1, x0 + 1), tx = fx - x0;
        var p = (smooth[y0 * bw + x0] * (1 - tx) + smooth[y0 * bw + x1] * tx) * (1 - ty) + (smooth[y1 * bw + x0] * (1 - tx) + smooth[y1 * bw + x1] * tx) * ty;
        out[y * w + x] = Math.min(255, g[y * w + x] * 245 / p);
      }
    }
    return out;
  }
  // Usual height of a printed word: the headline joins letters, so pieces of ink are as tall as the letters.
  function textHeight(g, w, h) {
    var parent = [0], box = [null], above = new Int32Array(w), line = new Int32Array(w);
    function find(a) { while (parent[a] !== a) { parent[a] = parent[parent[a]]; a = parent[a]; } return a; }
    for (var y = 0; y < h; y++) {
      for (var x = 0; x < w; x++) {
        if (g[y * w + x] >= 128) { line[x] = 0; continue; }
        var l = x ? line[x - 1] : 0, u = above[x] || (x ? above[x - 1] : 0) || (x + 1 < w ? above[x + 1] : 0), id = l || u;
        if (!id) { id = parent.length; parent.push(id); box.push([y, y, 0]); }
        if (l && u) { var a = find(l), b = find(u); if (a !== b) { if (a > b) { var t = a; a = b; b = t; } parent[b] = a; box[a][0] = Math.min(box[a][0], box[b][0]); box[a][1] = Math.max(box[a][1], box[b][1]); box[a][2] += box[b][2]; } id = a; }
        var r = box[find(id)]; r[1] = y; r[2]++; line[x] = id;
      }
      var s = above; above = line; line = s;
    }
    var tall = [];
    for (var k = 1; k < parent.length; k++) if (parent[k] === k && box[k][2] > 20 && box[k][1] - box[k][0] > 4) tall.push(box[k][1] - box[k][0] + 1);
    tall.sort(function (p, q) { return p - q; });
    return tall.length > 5 ? tall[Math.floor(tall.length * 0.6)] : 0;
  }
  // Degrees the page has to be turned so that the lines are level (rows of ink are then the sharpest).
  function skewAngle(g, w, h) {
    var step = Math.max(1, Math.floor(w / 700)), xs = [], ys = [];
    for (var y = 0; y < h; y += step) for (var x = 0; x < w; x += step) if (g[y * w + x] < 128) { xs.push(x / step); ys.push(y / step); }
    if (xs.length < 200) return 0;
    var rows = new Float64Array(Math.ceil(h / step) + 200);
    function sharp(deg) {
      var t = Math.tan(deg * Math.PI / 180), i, s = 0; rows.fill(0);
      for (i = 0; i < xs.length; i++) { var r = Math.round(ys[i] - xs[i] * t) + 100; if (r >= 0 && r < rows.length) rows[r]++; }
      for (i = 1; i < rows.length; i++) { var d = rows[i] - rows[i - 1]; s += d * d; }
      return s;
    }
    var best = 0, top = sharp(0) * 1.02, d;
    for (d = -5; d <= 5; d += 0.5) { var v = sharp(d); if (v > top) { top = v; best = d; } }
    var around = best;
    for (d = around - 0.4; d <= around + 0.4; d += 0.1) { var q = sharp(d); if (q > top) { top = q; best = d; } }
    return Math.round(best * 10) / 10;
  }

  // True when the page has two or more columns: a white strip runs down the middle with print on both sides of it.
  function columns(g, w, h) {
    var X = 240, Y = 60, ink = new Uint16Array(X * Y), x, y, strip = 0, best = 0;
    for (y = 0; y < h; y += 2) for (x = 0; x < w; x += 2) if (g[y * w + x] < 128) ink[Math.min(Y - 1, Math.floor(y * Y / h)) * X + Math.min(X - 1, Math.floor(x * X / w))]++;
    var some = (w / X) * (h / Y) / 4 * 0.05;
    for (x = X * 0.25; x < X * 0.75; x++) {
      var both = 0, clear = 0;
      for (y = 0; y < Y; y++) {
        var left = 0, right = 0;
        for (var k = 1; k <= 28; k++) { if (ink[y * X + x - k] > some) left++; if (ink[y * X + x + k] > some) right++; }
        if (left > 10 && right > 10) { both++; if (ink[y * X + x] <= some) clear++; }
      }
      strip = both > Y * 0.25 && clear > both * 0.92 ? strip + 1 : 0; best = Math.max(best, strip);
    }
    return best >= 3;
  }

  /* ---------- text ---------- */
  var NAGARI = /[\u0900-\u097f]/, DIGITS = "०१२३४५६७८९";
  function tidy(text) {
    return String(text || "").normalize("NFC").replace(/[\u200b-\u200d\ufeff]/g, "").replace(/।\s?।/g, "॥").replace(/\|\s?\|/g, "॥").replace(/\|/g, "।")
      .replace(/([\u0900-\u0963\u0971-\u097f])[sS5](?=[\u0900-\u0963])/g, "$1ऽ").replace(/([\u0903\u0915-\u0939\u093e-\u094c])\s*:(?=\s|$|[।॥])/g, function (all, c) { return c === "ः" ? "ः" : c + "ः"; }).replace(/्:/g, "्ः");
  }
  function toNumber(s) { return Number(String(s).replace(/[०-९]/g, function (d) { return DIGITS.indexOf(d); })); }
  // One spelling for what books print in several ways: a final consonant and the vowel after it apart or joined (अध्यायम् इति,
  // अध्यायमिति), nasals before a consonant, final m, a doubled consonant after r. `at` gives the place of each sign in the text.
  var SIGN = { "अ": "", "आ": "ा", "इ": "ि", "ई": "ी", "उ": "ु", "ऊ": "ू", "ऋ": "ृ", "ए": "े", "ऐ": "ै", "ओ": "ो", "औ": "ौ" };
  function keyChars(text) {
    var chars = [], at = [], s = String(text).normalize("NFC");
    for (var i = 0; i < s.length; i++) {
      var c = s[i], n = s[i + 1], m = s[i + 2];
      if (!/[\u0900-\u0963\u0971-\u097f]/.test(c) || c === "ऽ" || c === "॑" || c === "॒") continue;
      if (n === "्") {
        var j = i + 2; while (s[j] === " " || s[j] === "\n") j++;
        if (SIGN[s[j]] !== undefined) { chars.push(c); at.push(i); if (SIGN[s[j]]) { chars.push(SIGN[s[j]]); at.push(j); } i = j; continue; }
        if ("ङञणनम".indexOf(c) !== -1 && (c === "म" && (!m || !/[क-ह]/.test(m)) || /[कखगघचछजझटठडढतथदधपफबभ]/.test(m || ""))) { chars.push("ं"); at.push(i); i++; continue; }
      }
      if (c === "ँ") c = "ं";
      if (c === "्" && i > 0 && s[i - 1] === "र" && n && m === "्" && s[i + 3] === n) { chars.push(c); at.push(i); i += 2; continue; }
      chars.push(c); at.push(i);
    }
    return { chars: chars, at: at };
  }
  function keyOf(text) { return keyChars(text).chars.join(""); }
  // Devanagari or any Roman spelling -> one plain spelling, so that "jvara", "Jvara" and "ज्वर" find each other.
  var ROMAN = { "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ं": "n", "ँ": "n", "ः": "h",
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "c", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v", "श": "s", "ष": "s", "स": "s", "ह": "h" };
  function fold(text) {
    var s = String(text).normalize("NFC"), out = "";
    for (var i = 0; i < s.length; i++) { var c = s[i], r = ROMAN[c]; if (r === undefined) { if (c !== "्") out += /[\u0900-\u097f]/.test(c) ? "" : c; continue; } out += r; if (/[क-हळ]/.test(c) && !/[\u093e-\u094d]/.test(s[i + 1] || "")) out += "a"; }
    return out.toLowerCase().replace(/ṛ|ṝ/g, "ri").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/w/g, "v").replace(/aa/g, "a").replace(/ee/g, "i").replace(/oo/g, "u").replace(/sh/g, "s").replace(/ch/g, "c").replace(/m(?=[^aeiouyrlvm\s]|$|\s)/g, "n").replace(/([a-z])\1/g, "$1").replace(/[^a-z\s]/g, "").replace(/\s+/g, " ").trim();
  }
  function distance(a, b, limit) {
    if (Math.abs(a.length - b.length) > limit) return limit + 1;
    var prev = [], cur, i, j;
    for (j = 0; j <= b.length; j++) prev[j] = j;
    for (i = 1; i <= a.length; i++) {
      cur = [i]; var low = i;
      for (j = 1; j <= b.length; j++) { cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); if (cur[j] < low) low = cur[j]; }
      if (low > limit) return limit + 1;
      prev = cur;
    }
    return prev[b.length];
  }
  // Letter orders Devanagari does not have: they are always reading mistakes.
  function broken(word) {
    return /^[\u0901-\u0903\u093c\u093e-\u094d]/.test(word) || /[\u093e-\u094c][\u093e-\u094c]/.test(word) || /[ः][\u093e-\u094d]/.test(word) || /[ंँ][\u093e-\u094d]/.test(word) || /[अ-औ][\u093e-\u094d]/.test(word) || /्[अ-औ\u093e-\u094c]/.test(word) || /[\u093e-\u094c]्/.test(word) || /[\u0900-\u0963][A-Za-z0-9]|[A-Za-z][\u0900-\u0963]/.test(word) || /[०-९][क-हा-ौ]/.test(word);
  }

  /* ---------- words and verses of the three open texts ---------- */
  var GRAM = 5, BUCKETS = 1 << 20;
  function hashAt(chars, i) { var h = 0; for (var k = 0; k < GRAM; k++) h = (h * 131 + chars[i + k].charCodeAt(0)) | 0; return (h ^ (h >>> 15)) & (BUCKETS - 1); }
  // data: verses.json; list: words.txt (words in the key spelling, often used ones first, an empty line, the rest)
  function Library(data, list) {
    var self = this, verses = data.verses, keys = new Array(verses.length), size = 0, i, k;
    this.works = data.works; this.verses = verses; this.keys = keys; this.words = new Map(); this.list = null;
    for (i = 0; i < verses.length; i++) {
      keys[i] = keyChars(verses[i][2]); size += Math.max(0, keys[i].chars.length - GRAM + 1);
      if (!list) verses[i][2].split(/[\s।॥,;.?!()'"-]+/).forEach(function (w) { var q = keyOf(w); if (q.length > 1) self.words.set(q, (self.words.get(q) || 0) + 1); });
    }
    String(list || "").split("\n\n").forEach(function (block, n) { block.split("\n").forEach(function (w) { if (w) self.words.set(w, n ? 1 : 4); }); });
    var start = this.start = new Uint32Array(BUCKETS + 1), post = this.post = new Uint32Array(size);
    for (i = 0; i < keys.length; i++) for (k = 0; k + GRAM <= keys[i].chars.length; k++) start[hashAt(keys[i].chars, k) + 1]++;
    for (i = 0; i < BUCKETS; i++) start[i + 1] += start[i];
    var fill = start.slice();
    for (i = 0; i < keys.length; i++) for (k = 0; k + GRAM <= keys[i].chars.length; k++) post[fill[hashAt(keys[i].chars, k)]++] = i;
  }
  // Known as it stands, with its end changed by the next word (ो, र्, श्, स् for ः and the like), or made of up to four known
  // words joined together, since books print many words without a space.
  Library.prototype.count = function (q) {
    var n = this.words.get(q); if (n) return n;
    var end = q.slice(-1), stem = q.slice(0, -1);
    if (end === "ो" || end === "ा") n = this.words.get(stem + "ः");
    else if (/[रशषस]्$/.test(q)) n = this.words.get(q.slice(0, -2) + "ः");
    else if (/[दगडबनलचज]्$/.test(q)) n = this.words.get(q.slice(0, -2) + { "द": "त", "न": "त", "ल": "त", "च": "त", "ज": "त", "ग": "क", "ड": "ट", "ब": "प" }[q.slice(-2, -1)] + "्");
    else if (end === "्") n = this.words.get(stem) || this.words.get(stem + "ि") || this.words.get(stem + "ु");
    return n || 0;
  };
  Library.prototype.knows = function (word) {
    var q = keyOf(word), n = q.length;
    if (n < 2 || this.count(q)) return true;
    var cost = new Float64Array(n + 1).fill(99); cost[0] = 0;
    for (var i = 3; i <= n; i++) {
      if (i < n && /[\u0901-\u0903\u093e-\u094d]/.test(q[i])) continue;      // no cut before a vowel sign
      for (var j = Math.max(0, i - 26); j <= i - 3; j++) {
        if (cost[j] > 3 || cost[j] + 1 >= cost[i]) continue;
        if (this.count(q.slice(j, i)) >= (i - j < 5 ? 4 : 1)) cost[i] = cost[j] + 1;
      }
    }
    return cost[n] <= 4;
  };
  // A word of the list in the way this page writes nasals: सम्पाद्य beside सम्प, संपाद्य beside संप.
  var NASAL = [["कखगघ", "ङ"], ["चछजझ", "ञ"], ["टठडढ", "ण"], ["तथदध", "न"], ["पफबभ", "म"]];
  function spell(key, like) {
    if (/म्$/.test(like)) key = key.replace(/ं$/, "म्");
    if (!/ङ्[क-घ]|ञ्[च-झ]|ण्[ट-ढ]|न्[त-ध]|म्[प-भ]/.test(like)) return key;
    return key.replace(/ं([क-भ])/g, function (all, n) { var row = NASAL.filter(function (r) { return r[0].indexOf(n) !== -1; })[0]; return row ? row[1] + "्" + n : all; });
  }
  Library.prototype.suggest = function (word, swaps, many) {
    var q = keyOf(word), found = new Map(), self = this;
    if (q.length < 2) return [];
    function add(k, score) { if (k !== q && (!found.has(k) || found.get(k) > score)) found.set(k, score); }
    (swaps || []).forEach(function (s) {
      for (var i = q.indexOf(s[0]); s[0] && i !== -1; i = q.indexOf(s[0], i + 1)) { var t = q.slice(0, i) + s[1] + q.slice(i + s[0].length); if (self.words.has(t)) add(t, 0.4); }
    });
    if (!this.list) { this.list = []; this.words.forEach(function (n, k) { (self.list[k.length] = self.list[k.length] || []).push(k); }); }
    var limit = q.length < 5 ? 1 : q.length < 10 ? 2 : 3;
    for (var L = Math.max(2, q.length - limit); L <= q.length + limit; L++) (this.list[L] || []).forEach(function (k) { var d = distance(q, k, limit); if (d <= limit) add(k, d - Math.min(0.5, Math.log(self.words.get(k) + 1) / 12)); });
    return Array.from(found).sort(function (a, b) { return a[1] - b[1]; }).slice(0, many || 5).map(function (f) { return spell(f[0], word); });
  };
  // Where the verse lies in the page, letter by letter: the page may have more text on both sides.
  function align(verse, page, from, to) {
    var n = verse.length, m = to - from, W = m + 1, D = new Uint16Array((n + 1) * W), i, j;
    for (i = 1; i <= n; i++) {
      D[i * W] = i;
      for (j = 1; j <= m; j++) { var s = D[(i - 1) * W + j - 1] + (verse[i - 1] === page[from + j - 1] ? 0 : 1), u = D[(i - 1) * W + j] + 1, l = D[i * W + j - 1] + 1; D[i * W + j] = s < u ? (s < l ? s : l) : (u < l ? u : l); }
    }
    var end = 0; for (j = 1; j <= m; j++) if (D[n * W + j] < D[n * W + end]) end = j;
    var pairs = new Int32Array(m).fill(-1), miss = D[n * W + end]; i = n; j = end;
    while (i > 0 && j > 0) {
      var here = D[i * W + j];
      if (here === D[(i - 1) * W + j - 1] + (verse[i - 1] === page[from + j - 1] ? 0 : 1)) { i--; j--; pairs[j] = i; }
      else if (here === D[(i - 1) * W + j] + 1) i--; else j--;
    }
    return { start: from + j, end: from + end, same: 1 - miss / n, pairs: pairs, from: from };
  }
  // page = words of the page in reading order. Returns the verses of the open texts printed on it, and for each word
  // whether the text agrees or what it has instead.
  Library.prototype.match = function (words) {
    var stream = [], owner = [], self = this, votes = new Map(), p, k;
    var whole = words.join(" ").normalize("NFC"), place = [], full = keyChars(whole), size = [];
    words.forEach(function (w, i) { var n = w.normalize("NFC").length; for (var z = 0; z <= n; z++) place.push(i); });
    stream = full.chars; full.at.forEach(function (x) { owner.push(place[x]); size[place[x]] = (size[place[x]] || 0) + 1; });
    for (p = 0; p + GRAM <= stream.length; p++) {
      var h = hashAt(stream, p);
      if (this.start[h + 1] - this.start[h] > 80) continue;
      for (k = this.start[h]; k < this.start[h + 1]; k++) { var v = this.post[k], o = votes.get(v); if (!o) votes.set(v, o = []); o.push(p); }
    }
    var tries = [];
    votes.forEach(function (at, v) {
      var n = self.keys[v].chars.length, need = Math.max(5, n * 0.16), a = 0, best = 0, where = 0;
      if (at.length < need) return;
      for (var b = 0; b < at.length; b++) { while (at[b] - at[a] > n * 1.15) a++; if (b - a + 1 > best) { best = b - a + 1; where = a; } }
      if (best >= need) tries.push([best / n, v, at[where]]);
    });
    tries.sort(function (a, b) { return b[0] - a[0]; });
    var taken = new Uint8Array(stream.length), out = [];
    tries.slice(0, 160).forEach(function (t) {
      var key = self.keys[t[1]], n = key.chars.length, a = align(key.chars, stream, Math.max(0, t[2] - Math.round(n * 0.8)), Math.min(stream.length, t[2] + Math.round(n * 1.4)));
      if (a.same < 0.7 || n < 16) return;
      var busy = 0; for (var i = a.start; i < a.end; i++) busy += taken[i];
      if (busy > (a.end - a.start) * 0.2) return;
      for (i = a.start; i < a.end; i++) taken[i] = 1;
      var verse = self.verses[t[1]], per = {};
      for (i = a.start; i < a.end; i++) { var w = owner[i], q = a.pairs[i - a.from], e = per[w] = per[w] || { bad: 0, lo: 1e9, hi: -1 }; if (q < 0 || key.chars[q] !== stream[i]) e.bad++; if (q >= 0) { e.lo = Math.min(e.lo, q); e.hi = Math.max(e.hi, q); } }
      var ids = Object.keys(per).map(Number).sort(function (x, y) { return x - y; }), notes = {};
      ids.forEach(function (w, i) {
        var e = per[w], next = per[ids[i + 1]], whole = size[w], mine = 0;
        for (var z = a.start; z < a.end; z++) if (owner[z] === w) mine++;
        if (mine < whole) return;                       // the verse ends inside this word
        var gap = next && next.lo < 1e9 && next.lo > e.hi + 1 && e.hi >= 0;   // letters of the text that the page does not show
        if (!e.bad && !gap && e.hi - e.lo + 1 === whole) { notes[w] = { agrees: true }; return; }
        if (e.hi < 0) return;
        var last = gap && next.lo - e.hi <= 4 ? next.lo - 1 : e.hi, stop = last + 1 < n ? key.at[last + 1] : verse[2].length;
        var other = verse[2].slice(key.at[e.lo], stop).replace(/[।॥]+/g, " ").replace(/\s+/g, " ").trim(), mark = /^[\u093e-\u094c]/.exec(other), own = words[w][0];
        if (mark) other = Object.keys(SIGN).filter(function (v) { return SIGN[v] === mark[0]; })[0] + other.slice(1);
        else if (own === "अ" && other[0] !== "अ" && !/[अ-औ]/.test(other[0])) other = "अ" + other;
        notes[w] = keyOf(other) === keyOf(words[w]) ? { agrees: true } : { agrees: false, text: other };
      });
      out.push({ ref: verse[1], work: self.works[verse[0]].name, same: Math.round(a.same * 100), first: ids[0], last: ids[ids.length - 1], text: verse[2], words: notes });
    });
    return out.sort(function (a, b) { return a.first - b.first; });
  };

  // A suggestion takes the place of the letters; the marks around them stay.
  function edges(old, now) { var m = /^([^\u0900-\u0963]*)[\s\S]*?([^\u0900-\u0963]*)$/.exec(old); return m[1] + now.replace(/^[^\u0900-\u0963]+|[^\u0900-\u0963ऽ]+$/g, "") + m[2]; }

  /* ---------- which words to look at ---------- */
  // Confidence below which a word is doubtful, set on scanned pages with known text (docs/SANSKRIT_OCR.md).
  var SURE = { unknown: 97, known: 85, number: 50 };
  // A word is doubtful when its letters cannot stand together, when the model was unsure, or when no text has it.
  // A word that agrees with the verse printed on the page is not doubtful.
  // Verse numbers follow each other: one that breaks the order of its neighbours is doubtful. A jump that the next numbers
  // keep to (a book that counts two verses as one) is left alone.
  function verseOrder(words) {
    var list = [];
    words.forEach(function (w, i) {
      var m = /^॥?([०-९]{1,4})॥?$/.exec(w.text), before = words[i - 1], after = words[i + 1];
      if (m && (/॥$/.test(w.text) || after && /^॥/.test(after.text)) && (/^॥/.test(w.text) || before && /॥$/.test(before.text))) list.push({ w: w, n: toNumber(m[1]), digits: m[1] });
    });
    list.forEach(function (x, k) {
      var a = list[k - 1], b = list[k + 1], c = list[k + 2], want = 0;
      if (x.w.fixed) return;
      if (a && b) { if (x.n !== a.n + 1 && x.n !== b.n - 1 && b.n === a.n + 2) want = a.n + 1; }
      else if (a) { if (x.n !== a.n + 1 && list[k - 2] && a.n === list[k - 2].n + 1) want = a.n + 1; }
      else if (b && c && b.n === c.n - 1 && x.n !== b.n - 1) want = b.n - 1;
      if (want > 0) { x.w.doubt = "number"; x.w.other = { text: x.w.text.replace(x.digits, String(want).replace(/\d/g, function (d) { return DIGITS[d]; })), ref: "by the order of the verses" }; }
    });
  }
  function check(page, lib) {
    var words = [];
    page.lines.forEach(function (l) { l.words.forEach(function (w) { words.push(w); }); });
    var found = lib ? lib.match(words.map(function (w) { return w.text; })) : [], agrees = {}, other = {};
    found.forEach(function (f) { Object.keys(f.words).forEach(function (i) { if (f.words[i].agrees) agrees[i] = true; else other[i] = { text: f.words[i].text, ref: f.ref }; }); });
    words.forEach(function (w, i) {
      var letters = w.text.replace(/[^\u0900-\u0963\u0971-\u097f]/g, ""), known = !lib || lib.knows(letters);
      delete w.doubt; delete w.other;
      if (w.fixed || agrees[i]) return;
      if (other[i]) w.other = other[i];
      if (!letters && !/[A-Za-z०-९0-9]/.test(w.text)) return;                     // only marks
      if (/[०-९0-9]/.test(w.text) && letters.length < 5) { if (w.conf < SURE.number) w.doubt = "unclear"; return; }   // a number, or a reference with one
      if (broken(w.text)) w.doubt = "letters";
      else if (other[i]) w.doubt = "verse";
      else if (!known && w.conf < SURE.unknown) w.doubt = "unknown";
      else if (w.conf < SURE.known) w.doubt = "unclear";
    });
    verseOrder(words);
    page.found = found.map(function (f) { return { ref: f.ref, work: f.work, same: f.same, first: f.first, last: f.last, text: f.text }; });
    return page;
  }

  /* ---------- verse, chapter and page numbers as printed ---------- */
  var STHANA = /(सूत्र|निदान|विमान|शारीर|इन्द्रिय|चिकित्सि?त?|कल्प|सिद्धि|उत्तर)(?:स्थान|तन्त्र)/;
  function structure(lines) {
    var out = { page: "", chapter: "", section: "", verses: [] };
    lines.forEach(function (line, i) {
      var m, re = /॥\s*([०-९0-9]{1,4})(?:\s*[-–]\s*([०-९0-9]{1,4}))?\s*(?:॥|।|$)/g;
      while ((m = re.exec(line))) out.verses.push({ line: i, number: toNumber(m[1]), to: m[2] ? toNumber(m[2]) : 0 });
      var s = STHANA.exec(line); if (s && !out.section) out.section = s[0] + "म्";
      if (!out.chapter && /ध्यायं\s*व्याख्यास्याम|(?:^|[^ा])ध्यायः/.test(line) && line.length < 160) out.chapter = line.replace(/((?:व्याख्यास्यामः|ऽ?ध्यायः)).*$/, "$1").replace(/[।॥०-९0-9]+/g, " ").replace(/\s+/g, " ").trim();
    });
    // The page number stands alone, or at an edge of the first or the last line.
    var edge = [lines[0], lines[1], lines[lines.length - 1]].filter(Boolean);
    for (var k = 0; k < edge.length && !out.page; k++) {
      if (/॥/.test(edge[k])) continue;
      var a = /^[\s([\]]*([०-९]{1,4}|[0-9]{1,4})(?=[\s)\]]|$)/.exec(edge[k]), b = /(?:^|[\s([])([०-९]{1,4}|[0-9]{1,4})[\s)\].]*$/.exec(edge[k]), hit = a || b;
      if (hit) out.page = String(toNumber(hit[1]));
    }
    return out;
  }

  /* ---------- searchable PDF: the scan with the text laid over it, invisible ---------- */
  var BLANK_FONT = "AAEAAAAKAIAAAwAgT1MvMlbeyJQAAAEoAAAAYGNtYXAACgA0AAABkAAAAB5nbHlmFSJBJAAAAbgAAAAYaGVhZAt48WUAAACsAAAANmhoZWEMAgQCAAAA5AAAACRobXR4BAAAAAAAAYgAAAAIbG9jYQAMAAAAAAGwAAAABm1heHAABAAFAAABCAAAACBuYW1l8usW2gAAAdAAAABLcG9zdAABAAEAAAIcAAAAIAABAAAAAQAAsJRxEF8PPPUEBwgAAAAAAM+a/G4AAAAA1MOn8gAAAAAEAAgAAAAAEAACAAAAAAAAAAEAAAgA//8AAAQAAAAAAAQAAAEAAAAAAAAAAAAAAAAAAAACAAEAAAACAAQAAQAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAwAAAZAABQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAUAAQABAAAAAAAAAAAAAAAAAAAAAAAAAAAAR09PRwBAAAAAAAAB//8AAAABAAGAAAAAAAAAAAAAAAAAAAABAAAAAAAABAAAAAAAAAIAAQAAAAAAFAADAAAAAAAUAAYACgAAAAAAAAAAAAAAAAAMAAAAAQAAAAAEAAgAAAMAADEhESEEAPwACAAAAAADACoAAAADAAAABQAWAAAAAQAAAAAABQALABYAAwABBAkABQAWAAAAVgBlAHIAcwBpAG8AbgAgADEALgAwVmVyc2lvbiAxLjAAAAEAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAA=";
  async function deflate(bytes) {
    if (typeof CompressionStream === "undefined") return null;
    return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
  }
  function hex(text) { var o = ""; for (var i = 0; i < text.length; i++) o += text.charCodeAt(i).toString(16).padStart(4, "0"); return o.toUpperCase(); }
  // pages: [{ jpeg: Uint8Array, w, h, words: [{ text, x0, y0, x1, y1 }] }], in pixels of the picture
  async function searchablePdf(pages, title) {
    var enc = new TextEncoder(), parts = [], at = [], size = 0, count = 0;
    function put(x) { var b = typeof x === "string" ? enc.encode(x) : x; parts.push(b); size += b.length; }
    function object(id, dict, stream) { at[id] = size; put(id + " 0 obj\n"); if (stream) { put(dict.replace(/>>$/, "/Length " + stream.length + ">>") + "\nstream\n"); put(stream); put("\nendstream"); } else put(dict); put("\nendobj\n"); count = Math.max(count, id); }
    async function packed(id, dict, bytes) { var z = await deflate(bytes); object(id, z ? dict.replace(/>>$/, "/Filter/FlateDecode>>") : dict, z || bytes); }
    put("%PDF-1.5\n"); put(new Uint8Array([37, 226, 227, 207, 211, 10]));
    object(1, "<</Type/Catalog/Pages 2 0 R>>");
    object(3, "<</Type/Font/Subtype/Type0/BaseFont/GlyphLessFont/Encoding/Identity-H/DescendantFonts[4 0 R]/ToUnicode 7 0 R>>");
    object(4, "<</Type/Font/Subtype/CIDFontType2/BaseFont/GlyphLessFont/CIDToGIDMap 5 0 R/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>/FontDescriptor 6 0 R/DW 500>>");
    var map = new Uint8Array(131072); for (var i = 1; i < map.length; i += 2) map[i] = 1;
    await packed(5, "<<>>", map);
    object(6, "<</Type/FontDescriptor/FontName/GlyphLessFont/Flags 5/FontBBox[0 0 500 1000]/ItalicAngle 0/Ascent 1000/Descent -1/CapHeight 1000/StemV 80/FontFile2 8 0 R>>");
    object(7, "<<>>", enc.encode("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo<</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n/CMapName/Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000><FFFF>\nendcodespacerange\n1 beginbfrange\n<0000><FFFF><0000>\nendbfrange\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend"));
    var font = Uint8Array.from(atob(BLANK_FONT), function (c) { return c.charCodeAt(0); });
    object(8, "<</Length1 " + font.length + ">>", font);
    object(9, "<</Title<FEFF" + hex(title || "") + ">/Producer(ANVESHA Sanskrit OCR)>>");
    var kids = [], id = 10;
    for (var n = 0; n < pages.length; n++) {
      var p = pages[n], k = 595 / p.w, H = p.h * k, f = function (v) { return v.toFixed(2); };
      var draw = "q " + f(595) + " 0 0 " + f(H) + " 0 0 cm /I Do Q\nBT 3 Tr\n";
      p.words.forEach(function (w) {
        var text = w.text + " ", wide = Math.max(1, (w.x1 - w.x0) * k), size = Math.max(4, (w.y1 - w.y0) * k * 0.8);
        draw += "/F " + f(size) + " Tf " + f(100 * wide / (w.text.length * 0.5 * size)) + " Tz 1 0 0 1 " + f(w.x0 * k) + " " + f(H - w.y1 * k + size * 0.15) + " Tm <" + hex(text) + "> Tj\n";
      });
      await packed(id + 1, "<<>>", enc.encode(draw + "ET"));
      object(id + 2, "<</Type/XObject/Subtype/Image/Width " + p.w + "/Height " + p.h + "/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode>>", p.jpeg);
      object(id, "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 " + f(H) + "]/Contents " + (id + 1) + " 0 R/Resources<</Font<</F 3 0 R>>/XObject<</I " + (id + 2) + " 0 R>>>>>>");
      kids.push(id + " 0 R"); id += 3;
    }
    object(2, "<</Type/Pages/Kids[" + kids.join(" ") + "]/Count " + kids.length + ">>");
    var xref = size, table = "xref\n0 " + (count + 1) + "\n0000000000 65535 f \n";
    for (i = 1; i <= count; i++) table += String(at[i]).padStart(10, "0") + " 00000 n \n";
    put(table + "trailer\n<</Size " + (count + 1) + "/Root 1 0 R/Info 9 0 R>>\nstartxref\n" + xref + "\n%%EOF");
    return new Blob(parts, { type: "application/pdf" });
  }

  return { keyChars: keyChars, toGray: toGray, evenLight: evenLight, textHeight: textHeight, skewAngle: skewAngle, columns: columns, tidy: tidy, toNumber: toNumber, keyOf: keyOf, fold: fold, distance: distance, broken: broken, Library: Library, structure: structure, edges: edges, check: check, SURE: SURE, searchablePdf: searchablePdf, isNagari: function (s) { return NAGARI.test(s); } };
});

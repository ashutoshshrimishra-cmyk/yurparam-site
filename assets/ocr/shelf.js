/* The books on this device (IndexedDB): the file as it was added, and each page as it was read and corrected. */
(function () {
  "use strict";
  var open = null;
  function db() {
    return open = open || new Promise(function (done, fail) {
      var ask = indexedDB.open("anvesha-ocr", 1);
      ask.onupgradeneeded = function () {
        ask.result.createObjectStore("books", { keyPath: "id" });
        ask.result.createObjectStore("files", { keyPath: "id" });
        ask.result.createObjectStore("pages", { keyPath: ["book", "n"] });
      };
      ask.onsuccess = function () { done(ask.result); };
      ask.onerror = function () { open = null; fail(ask.error); };
    });
  }
  async function run(store, mode, work) {
    var base = await db();
    return new Promise(function (done, fail) {
      var t = base.transaction(store, mode), out = work(t.objectStore(store));
      t.oncomplete = function () { done(out && out.result); };
      t.onerror = t.onabort = function () { fail(t.error); };
    });
  }
  function ofBook(id) { return IDBKeyRange.bound([id, 0], [id, 1e9]); }
  window.anvShelf = {
    books: function () { return run("books", "readonly", function (s) { return s.getAll(); }); },
    book: function (id) { return run("books", "readonly", function (s) { return s.get(id); }); },
    saveBook: function (book) { return run("books", "readwrite", function (s) { s.put(book); }); },
    file: function (id) { return run("files", "readonly", function (s) { return s.get(id); }); },
    saveFile: function (file) { return run("files", "readwrite", function (s) { s.put(file); }); },
    pages: function (id) { return run("pages", "readonly", function (s) { return s.getAll(ofBook(id)); }); },
    page: function (id, n) { return run("pages", "readonly", function (s) { return s.get([id, n]); }); },
    savePage: function (page) { return run("pages", "readwrite", function (s) { s.put(page); }); },
    remove: async function (id) {
      await run("pages", "readwrite", function (s) { s.delete(ofBook(id)); });
      await run("files", "readwrite", function (s) { s.delete(id); });
      await run("books", "readwrite", function (s) { s.delete(id); });
    }
  };
})();

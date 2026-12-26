/* Photos of pages without leaving the site. The phone's own camera app can push this page out of memory ("Unable to complete
   previous operation due to low memory"), so the camera opens inside the page. Also remembers that a file is being chosen,
   so that the page can say what happened when the phone closed it meanwhile. */
(function () {
  "use strict";
  var KEY = "anv-picking";
  function el(tag, props, kids) { var e = document.createElement(tag); Object.assign(e, props || {}); (kids || []).forEach(function (k) { e.append(k); }); return e; }
  var CSS = ".anv-cam{position:fixed;inset:0;z-index:2147483000;display:flex;flex-direction:column;background:#0b1f1d;color:#fff;font:16px/1.4 'Source Sans 3',system-ui,sans-serif}" +
    ".anv-cam video{flex:1 1 0;min-height:0;width:100%;object-fit:contain;background:#000}.anv-cam p{margin:0;padding:10px 16px;text-align:center}" +
    ".anv-cam div{display:flex;gap:10px;justify-content:center;padding:6px 16px 22px}.anv-cam button{min-height:48px;padding:8px 18px;border:1px solid #9cc9bf;border-radius:10px;background:none;color:#fff;font:inherit;cursor:pointer}" +
    ".anv-cam button.main{background:#08706a;font-weight:700}.anv-cam button:disabled{opacity:.5}";

  // Resolves to the photos taken (maybe none), or to null when this browser gives the page no camera.
  async function take() {
    var stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: "environment", width: { ideal: 2560 }, height: { ideal: 1920 } } }); }
    catch (error) { console.warn("No camera in the page", error); return null; }
    return new Promise(function (done) {
      var photos = [], video = el("video", { autoplay: true, muted: true, playsInline: true, srcObject: stream });
      var note = el("p", { role: "status", textContent: "Hold the phone straight above one page. The page should fill the picture." });
      var shot = el("button", { type: "button", className: "main", textContent: "Take photo" }), use = el("button", { type: "button", textContent: "Cancel" });
      var box = el("section", { className: "anv-cam" }, [el("style", { textContent: CSS }), note, video, el("div", {}, [use, shot])]);
      box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Take photos of pages");
      function close() { stream.getTracks().forEach(function (t) { t.stop(); }); box.remove(); document.removeEventListener("keydown", key, true); done(photos); }
      function key(e) { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); photos = []; close(); } }
      shot.onclick = function () {
        if (!video.videoWidth) return;
        shot.disabled = true;
        var c = el("canvas", { width: video.videoWidth, height: video.videoHeight });
        c.getContext("2d").drawImage(video, 0, 0);
        c.toBlob(function (blob) {
          c.width = 0; shot.disabled = false;
          if (blob) photos.push(new File([blob], "Photo " + (photos.length + 1) + ".jpg", { type: "image/jpeg" }));
          note.textContent = photos.length + (photos.length === 1 ? " page taken." : " pages taken.") + " Take the next page, or press Read.";
          use.textContent = "Read " + photos.length + (photos.length === 1 ? " page" : " pages");
        }, "image/jpeg", 0.9);
      };
      use.onclick = close; document.addEventListener("keydown", key, true); document.body.append(box); shot.focus();
    });
  }

  function store(value) { try { if (value) localStorage.setItem(KEY, value); else localStorage.removeItem(KEY); } catch (error) { /* private window */ } }
  // Opens the phone's file list, with as little of this page in memory as possible.
  function choose(input) {
    if (window.anvOcr) window.anvOcr.release();
    store(String(Date.now())); input.click();
  }
  window.addEventListener("focus", function () { setTimeout(store, 1200); });
  // True when the phone closed this page while a file was being chosen.
  function lost() {
    var at = 0; try { at = Number(localStorage.getItem(KEY)); } catch (error) { /* private window */ }
    store(""); return at > 0 && Date.now() - at < 600000;
  }
  window.anvCamera = { take: take, choose: choose, lost: lost(), help: "Your phone closed this page while you were choosing a file, because its memory was full. Close other apps, open this site in Chrome itself (not inside another app), and choose the file again. For paper pages, use the camera button here." };
})();

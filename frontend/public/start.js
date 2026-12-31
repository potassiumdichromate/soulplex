/* Runs before everything else, in the plainest JavaScript there is, for a browser too old to read the rest. Without it,
   that browser shows the logo for ever and nobody hears of it. It sends no text: see backend/app/errors.py. */
(function () {
  var done = false;
  function failed(e) {
    if (done || window.soulplexStarted) return;
    var from = e.target && e.target !== window ? e.target.src || e.target.href || "" : "";
    var at = /\/assets\/([\w-]+\.js)$/.exec(e.filename || "");
    if (from ? !/\/assets\/[\w-]+\.js$/.test(from) : !at) return; // a picture, a style or a browser add-on
    done = true;
    var old = !from && (!e.error || e.error.name === "SyntaxError");
    var root = document.getElementById("root");
    if (root && !root.firstChild) {
      var say = document.createElement("p");
      say.setAttribute("role", "alert");
      say.className = "no-start";
      say.appendChild(document.createTextNode(from ? "Soulplex couldn't load. Check your connection, then reload this page."
        : "This browser can't open Soulplex. Update it, or open this page in Safari or Chrome."));
      root.appendChild(say);
    }
    try {
      var send = new XMLHttpRequest();
      send.open("POST", "/api/page-error");
      send.setRequestHeader("Content-Type", "application/json");
      send.send(JSON.stringify({ kind: "start", what: from ? "download" : old ? "syntax" : "other", type: old ? "SyntaxError" : "Error", page: "front",
        width: window.innerWidth | 0, frames: at ? [{ file: at[1], line: Math.max(1, e.lineno | 0), col: Math.max(0, e.colno | 0) }] : [] }));
    } catch (x) { /* nothing more to try */ }
  }
  window.addEventListener("error", failed, true);
})();

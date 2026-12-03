(function () {
  // Archive: search + "show more"
  var list = document.getElementById("eps");
  if (list) {
    var cards = Array.prototype.slice.call(list.children);
    var search = document.getElementById("search");
    var more = document.getElementById("more");
    var none = document.getElementById("none");
    var shown = 24;
    function render() {
      var q = (search.value || "").trim().toLowerCase();
      var terms = q ? q.split(/\s+/) : [];
      var hits = 0;
      cards.forEach(function (c) {
        var s = c.getAttribute("data-search");
        var match = terms.every(function (t) { return s.indexOf(t) !== -1; });
        var visible = match && (q || hits < shown);
        if (match) hits++;
        c.hidden = !visible;
      });
      none.hidden = hits !== 0;
      more.hidden = !!q || hits <= shown;
    }
    search.addEventListener("input", render);
    more.addEventListener("click", function () { shown += 24; render(); });
    render();
  }

  // Contact page: copy email
  document.querySelectorAll(".copybtn").forEach(function (b) {
    b.addEventListener("click", function () {
      var v = b.getAttribute("data-copy");
      function ok() { b.textContent = "Copied!"; b.classList.add("done"); setTimeout(function () { b.textContent = b.getAttribute("data-label") || "Copy address"; b.classList.remove("done"); }, 2000); }
      try { navigator.clipboard.writeText(v).then(ok, function () { b.textContent = v; }); } catch (e) { b.textContent = v; }
    });
  });

  // Episode page: mark each question right/wrong, tally, share (remembered on this device)
  var pa = document.querySelector(".playalong");
  if (pa && pa.querySelector(".marked")) {
    var items = Array.prototype.slice.call(pa.querySelectorAll(".marked li"));
    var total = items.length;
    var key = "dtp-marks:" + location.pathname;
    var marks = {};
    try { marks = JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (e) { marks = {}; }
    var res = pa.querySelector(".result"), prog = pa.querySelector(".progress");
    var note = pa.querySelector(".sharenote");
    var url = pa.getAttribute("data-url") || location.href;

    function count() {
      var got = 0, done = 0;
      items.forEach(function (li, i) { if (marks[i] != null) { done++; if (marks[i] === "1") got++; } });
      return { got: got, done: done };
    }
    function verdict(got) {
      var r = got / total;
      if (r === 1) return "Perfect round!";
      if (r >= 0.8) return "Sharp. Very sharp.";
      if (r >= 0.5) return "Solid showing.";
      if (r > 0) return "Tough one today. Come back tomorrow!";
      return "Rough round. Tomorrow's a new quiz!";
    }
    function shareText() {
      var c = count(), grid = items.map(function (li, i) { return marks[i] === "1" ? "✅" : "❌"; }).join("");
      return "I got " + c.got + "/" + total + " on " + pa.getAttribute("data-show") + " (" + pa.getAttribute("data-label") + ")\n" + grid;
    }
    function render() {
      items.forEach(function (li, i) {
        li.querySelectorAll(".mark").forEach(function (b) {
          var on = marks[i] === b.getAttribute("data-v");
          b.classList.toggle("on", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
        li.classList.toggle("right", marks[i] === "1");
        li.classList.toggle("wrong", marks[i] === "0");
      });
      var c = count();
      var finished = c.done === total;
      prog.hidden = finished;
      prog.querySelector(".left").textContent = total - c.done;
      res.hidden = !finished;
      if (finished) {
        res.querySelector(".got").textContent = c.got;
        res.querySelector(".verdict").textContent = verdict(c.got);
      } else { note.hidden = true; }
    }
    function save() { try { localStorage.setItem(key, JSON.stringify(marks)); } catch (e) {} }
    pa.querySelector(".marked").addEventListener("click", function (ev) {
      var b = ev.target.closest(".mark"); if (!b) return;
      var i = Number(b.closest("li").getAttribute("data-q")), v = b.getAttribute("data-v");
      if (marks[i] === v) delete marks[i]; else marks[i] = v;
      save(); render();
    });
    pa.querySelector(".reset").addEventListener("click", function () { marks = {}; save(); render(); });

    function copy(text, then) {
      function fallback() {
        var t = document.createElement("textarea"); t.value = text; document.body.appendChild(t); t.select();
        try { document.execCommand("copy"); } catch (e) {} document.body.removeChild(t); then && then();
      }
      try { navigator.clipboard.writeText(text).then(function () { then && then(); }, fallback); } catch (e) { fallback(); }
    }
    function tell(msg) { note.textContent = msg; note.hidden = false; }
    var nativeBtn = pa.querySelector('[data-act="native"]');
    if (navigator.share) nativeBtn.hidden = false;
    pa.querySelector(".sharebar").addEventListener("click", function (ev) {
      var b = ev.target.closest(".sh"); if (!b) return;
      var link = pa.getAttribute("data-cards") && pa.getAttribute("data-url") ? url + "score/" + count().got + "/" : url;
      var act = b.getAttribute("data-act"), text = shareText(), full = text + "\n" + link;
      var enc = encodeURIComponent;
      if (act === "copy") {
        copy(full, function () { b.textContent = "Copied!"; setTimeout(function () { b.textContent = "Copy my score"; }, 2000); });
      } else if (act === "native") {
        navigator.share({ text: text, url: link }).catch(function () {});
      } else if (act === "facebook") {
        copy(full, function () { tell("Your score is copied. Facebook doesn't let sites fill in your post, so paste it in."); });
        window.open("https://www.facebook.com/sharer/sharer.php?u=" + enc(link), "_blank", "noopener");
      } else if (act === "bluesky") {
        window.open("https://bsky.app/intent/compose?text=" + enc(full), "_blank", "noopener");
      } else if (act === "x") {
        window.open("https://x.com/intent/post?text=" + enc(text) + "&url=" + enc(link), "_blank", "noopener");
      } else if (act === "threads") {
        window.open("https://www.threads.net/intent/post?text=" + enc(full), "_blank", "noopener");
      }
    });
    render();
  }
})();

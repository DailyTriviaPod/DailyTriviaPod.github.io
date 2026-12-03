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

  // Episode page: tap your score (remembered on this device)
  var score = document.querySelector(".score");
  if (score) {
    var key = "dtp-score:" + location.pathname;
    function mark(v) {
      score.querySelectorAll("button").forEach(function (b) {
        b.classList.toggle("on", b.getAttribute("data-score") === v);
      });
    }
    try { var saved = localStorage.getItem(key); if (saved) mark(saved); } catch (e) {}
    score.addEventListener("click", function (ev) {
      var b = ev.target.closest("button");
      if (!b) return;
      var v = b.getAttribute("data-score");
      mark(v);
      try { localStorage.setItem(key, v); } catch (e) {}
    });
  }
})();

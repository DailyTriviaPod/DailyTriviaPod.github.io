#!/usr/bin/env python3
"""Build The Daily Trivia Podcast website from the podcast's RSS feed.

Usage:
  python3 scripts/build.py              # fetch the feed from site.json's feed_url
  python3 scripts/build.py --feed FILE  # build from a saved feed file instead

Every episode ever seen is kept in data/episodes.json, so episodes stay on the
site even if the feed only lists the most recent ones, and a feed outage never
empties the site. Output goes to _site/.
"""
import argparse, email.utils, html, json, os, re, shutil, sys, urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "_site")
CACHE = os.path.join(ROOT, "data", "episodes.json")
NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "content": "http://purl.org/rss/1.0/modules/content/",
}

# ---------- feed ----------

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DailyTriviaSite/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

ALLOWED = {"p", "br", "a", "b", "strong", "i", "em", "ul", "ol", "li", "h3", "h4"}

class Clean(HTMLParser):
    """Keep a small set of safe tags from the show notes; drop everything else."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.text, self.skip = [], [], 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
            return
        if tag in ("p", "br", "li", "div", "h3", "h4"):
            self.text.append("\n")
        if tag not in ALLOWED:
            return
        if tag == "a":
            href = dict(attrs).get("href", "") or ""
            if re.match(r"^(https?:|mailto:)", href, re.I):
                self.out.append('<a href="%s" target="_blank" rel="noopener">' % html.escape(href, True))
            else:
                self.out.append("<a>")
        else:
            self.out.append("<%s>" % tag)
    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if tag in ("p", "li", "div"):
            self.text.append("\n")
        if tag in ALLOWED and tag != "br":
            self.out.append("</%s>" % tag)
    def handle_data(self, data):
        if self.skip:
            return
        self.out.append(html.escape(data, False))
        self.text.append(data)

def clean_html(raw):
    raw = raw or ""
    if "<" not in raw:  # plain-text notes: keep line breaks
        raw = "<p>" + html.escape(raw).replace("\n", "<br>") + "</p>"
    c = Clean()
    c.feed(raw)
    c.close()
    return "".join(c.out).strip(), "".join(c.text)

def parse_questions(text):
    """Pull the numbered list after QUESTIONS: out of the show notes."""
    lines = [l.strip() for l in text.splitlines()]
    start = 0
    for i, l in enumerate(lines):
        if re.match(r"^questions\s*:?\s*$", l, re.I):
            start = i + 1
            break
    qs = []
    for l in lines[start:]:
        m = re.match(r"^(\d{1,2})[.)]\s+(.+)$", l)
        if not m:
            if qs and l == "":
                continue
            if qs:
                break
            continue
        body = m.group(2).strip()
        cat, q = "", body
        if ": " in body:
            head, rest = body.split(": ", 1)
            if len(head) <= 60:
                cat, q = head.strip(), rest.strip()
        qs.append({"category": cat, "question": q})
    return qs

def categories_from_title(title):
    head = title.split("|")[0]
    if head == title and " - " in title:
        head = title.split(" - ")[0]
    parts = [p.strip(" ,&") for p in re.split(r",|&|\band\b", head) if p.strip(" ,&")]
    parts = [p for p in parts if not re.match(r"^(and\s+)?more\W*$", p, re.I)]
    return parts if 1 <= len(parts) <= 8 else []

def slugify(s, n=6):
    words = re.sub(r"[^a-z0-9]+", " ", s.lower()).split()[:n]
    return "-".join(words) or "episode"

def text_of(el, path):
    x = el.find(path, NS)
    return (x.text or "").strip() if x is not None and x.text else ""

def parse_feed(data):
    root = ET.fromstring(data)
    ch = root.find("channel")
    show = {"image": ""}
    img = ch.find("itunes:image", NS)
    if img is not None:
        show["image"] = img.get("href", "")
    if not show["image"]:
        show["image"] = text_of(ch, "image/url")
    eps = []
    for it in ch.findall("item"):
        title = text_of(it, "title")
        guid = text_of(it, "guid") or text_of(it, "link") or title
        try:
            dt = email.utils.parsedate_to_datetime(text_of(it, "pubDate"))
            date = dt.date().isoformat()
        except Exception:
            date = ""
        enc = it.find("enclosure")
        audio = enc.get("url", "") if enc is not None else ""
        raw = text_of(it, "content:encoded") or text_of(it, "description")
        notes, plain = clean_html(raw)
        ep_img = it.find("itunes:image", NS)
        eps.append({
            "guid": guid,
            "title": title,
            "date": date,
            "audio": audio,
            "duration": text_of(it, "itunes:duration"),
            "link": text_of(it, "link"),
            "image": ep_img.get("href", "") if ep_img is not None else "",
            "notes": notes,
            "questions": parse_questions(plain),
            "categories": categories_from_title(title),
            "episode": text_of(it, "itunes:episode"),
        })
    return show, eps

# ---------- cache ----------

def merge(old, new):
    by = {e["guid"]: e for e in old.get("episodes", [])}
    for e in new:
        prev = by.get(e["guid"])
        e["slug"] = prev["slug"] if prev and prev.get("slug") else ""
        by[e["guid"]] = e
    eps = sorted(by.values(), key=lambda e: (e.get("date", ""), e.get("title", "")), reverse=True)
    used = {e["slug"] for e in eps if e.get("slug")}
    for e in reversed(eps):  # oldest first, so slugs stay stable
        if e.get("slug"):
            continue
        base = ((e.get("date") or "") + "-" + slugify(e["title"].split("|")[0], 5)).strip("-")
        s, i = base, 2
        while s in used:
            s, i = "%s-%d" % (base, i), i + 1
        e["slug"] = s
        used.add(s)
    return eps

# ---------- render ----------

def esc(s):
    return html.escape(s or "", True)

def nice_date(iso):
    try:
        y, m, d = map(int, iso.split("-"))
        import datetime
        dt = datetime.date(y, m, d)
        return dt.strftime("%a, %b ") + str(dt.day) + dt.strftime(", %Y")
    except Exception:
        return iso

def nice_duration(s):
    if not s:
        return ""
    if s.isdigit():
        t = int(s)
    else:
        parts = [int(p) for p in s.split(":") if p.isdigit()]
        t = 0
        for p in parts:
            t = t * 60 + p
    return "%d min" % max(1, round(t / 60)) if t else ""

ICONS = {
    "listen": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 0 0-9 9v5a3 3 0 0 0 3 3h1v-7H5v-1a7 7 0 0 1 14 0v1h-2v7h1a3 3 0 0 0 3-3v-5a9 9 0 0 0-9-9z"/></svg>',
    "apple": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="10" r="3"/><path d="M12 2a8 8 0 0 0-3.2 15.3l.4-2A6 6 0 1 1 14.8 15.3l.4 2A8 8 0 0 0 12 2zm-1 13h2l.6 7h-3.2z"/></svg>',
    "spotify": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-2 6 6 4-6 4z"/></svg>',
    "facebook": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 8V6.5c0-.8.2-1.5 1.5-1.5H17V2h-2.6C11.6 2 11 4 11 6v2H9v3h2v11h3V11h2.6l.4-3z"/></svg>',
    "bluesky": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.3 4.2C8.6 6 11 9.5 12 11.4c1-1.9 3.4-5.4 5.7-7.2 1.6-1.2 4.3-2.2 4.3.9 0 .6-.4 5.2-.6 5.9-.7 2.6-3.3 3.2-5.6 2.8 4 .7 5 3 2.8 5.2-4.2 4.3-6-1.1-6.5-2.5l-.1-.3-.1.3c-.5 1.4-2.3 6.8-6.5 2.5-2.2-2.2-1.2-4.5 2.8-5.2-2.3.4-4.9-.2-5.6-2.8C2.4 10.3 2 5.7 2 5.1c0-3.1 2.7-2.1 4.3-.9z"/></svg>',
    "email": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5h18a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm9 7.2L4.4 7H4v.3l8 5.6 8-5.6V7h-.4z"/></svg>',
}
LABELS = {"listen": "Listen", "apple": "Apple Podcasts", "spotify": "Spotify",
          "facebook": "Facebook", "bluesky": "Bluesky", "email": "Email"}

def _pill(k, v):
    href = ("mailto:" + v) if k == "email" and "@" in v and not v.startswith("mailto:") else v
    label = v if k == "email" else LABELS[k]
    return '<a class="pill %s" href="%s" target="_blank" rel="noopener">%s<span>%s</span></a>' % (k, esc(href), ICONS[k], esc(label))

def link_buttons(links, cls="links", rel=""):
    """Listen button and email on the first row, social accounts on a row underneath."""
    links = links or {}
    first = []
    if links.get("listen_page"):
        first.append('<a class="pill listen" href="%s%s">%s<span>Listen</span></a>' % (rel, esc(links["listen_page"]), ICONS["listen"]))
    if links.get("email", "").strip():
        first.append(_pill("email", links["email"].strip()))
    social = [_pill(k, links[k].strip()) for k in ("facebook", "bluesky") if links.get(k, "").strip()]
    rows = []
    if first:
        rows.append('<div class="row">%s</div>' % "".join(first))
    if social:
        rows.append('<div class="row social">%s</div>' % "".join(social))
    return '<nav class="%s">%s</nav>' % (cls, "".join(rows)) if rows else ""

def page(cfg, title, body, rel, desc, canonical="", image="", large_image="", head_extra=""):
    og = ""
    if canonical:
        og += '<link rel="canonical" href="%s">' % esc(canonical)
        og += '<meta property="og:url" content="%s">' % esc(canonical)
    if cfg.get("base_url"):
        image = cfg["base_url"].rstrip("/") + "/logo.jpg"
    if large_image:
        image = large_image
    if image:
        og += '<meta property="og:image" content="%s">' % esc(image)
    if large_image:
        og += '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
        og += '<meta name="twitter:image" content="%s">' % esc(large_image)
    og += head_extra
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:type" content="website">
<meta name="twitter:card" content="{tcard}">
{og}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Nunito+Sans:wght@400;600;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{rel}style.css">
{icon}
</head>
<body>
<header class="top"><div class="topin"><a class="brand" href="{rel}">{logo}<span>{name}</span></a><nav class="nav"><a href="{rel}">Home</a><a href="{rel}episodes/">Episodes</a><a href="{rel}listen/">Listen</a><a href="{rel}contact/">Contact</a></nav></div></header>
{body}
<footer class="foot">
  {links}
  <p>&copy; {name}. New episodes appear here automatically.</p>
</footer>
<script src="{rel}app.js" defer></script>
</body>
</html>""".format(
        title=esc(title), desc=esc(desc), og=og, tcard="summary_large_image" if large_image else "summary", body=body, rel=rel, name=esc(cfg["title"]),
        logo='<img src="%slogo.jpg" alt="">' % rel,
        icon='<link rel="icon" type="image/png" href="%sfavicon.png"><link rel="apple-touch-icon" href="%sapple-touch-icon.png">' % (rel, rel),
        links=link_buttons(cfg.get("links"), "links small", rel))

def chips(cats):
    return "".join('<span class="chip">%s</span>' % esc(c) for c in cats)

def card(e, rel):
    cats = e["categories"] or [q["category"] for q in e["questions"] if q["category"]]
    search = " ".join([e["title"], e.get("date", "")] + [q["category"] + " " + q["question"] for q in e["questions"]])
    meta = " · ".join(x for x in [nice_date(e["date"]), nice_duration(e["duration"])] if x)
    return """<li class="card" data-search="{s}">
  <a href="{rel}episodes/{slug}/">
    <div class="meta">{meta}</div>
    <h3>{title}</h3>
    <div class="chips">{chips}</div>
  </a>
</li>""".format(s=esc(search.lower()), rel=rel, slug=e["slug"], meta=esc(meta),
               title=esc(split_title(e["title"])[0]), chips=chips(cats[:6]))

def player(e):
    if not e.get("audio"):
        return ""
    return '<audio class="player" controls preload="none" src="%s"></audio>' % esc(e["audio"])

def split_title(t):
    """'Cats, Dogs & More | General Knowledge Quiz for November 11' -> ('Cats, Dogs & More', 'General Knowledge Quiz for November 11')"""
    if " | " in t:
        a, b = t.split(" | ", 1)
        return a.strip(), b.strip()
    return t, ""

def qitems_marks(e):
    return "".join('<li data-q="%d"><span class="n"><span>%d</span></span><span class="cat">%s</span>%s'
                   '<span class="marks"><button type="button" class="mark ok" data-v="1" aria-pressed="false" aria-label="Question %d: I got it right"></button>'
                   '<button type="button" class="mark no" data-v="0" aria-pressed="false" aria-label="Question %d: I got it wrong"></button></span></li>'
                   % (i, i + 1, esc(q["category"]), esc(q["question"]), i + 1, i + 1) for i, q in enumerate(e["questions"]))

def qitems(e):
    return "".join('<li><span class="n"><span>%d</span></span><span class="cat">%s</span>%s</li>'
                   % (i + 1, esc(q["category"]), esc(q["question"])) for i, q in enumerate(e["questions"]))

HOW = [
    ("6 questions", "A fresh round every weekday, running from easiest to hardest."),
    ("Fact of the Day", "A quick story from history at the halfway point, before the answers."),
    ("Harder all week", "Monday starts gentle. By Friday you'll earn every point."),
]

def render_index(cfg, eps):
    hero = """<section class="home-hero">
  <img class="home-logo" src="logo.jpg" alt="">
  <div>
    <h1>{h1}</h1>
    <p class="tag">{tag}</p>
    {links}
  </div>
</section>""".format(h1=esc(cfg["title"]).replace("Trivia", "<em>Trivia</em>", 1),
                     tag=esc(cfg["tagline"]), links=link_buttons(cfg.get("links")))
    if not eps:
        body = '<main class="wrap">%s<p class="empty">Episodes are on their way.</p></main>' % hero
        return page(cfg, cfg["title"], body, "", cfg["tagline"], cfg.get("base_url", ""))
    e = eps[0]
    main_t, sub_t = split_title(e["title"])
    meta = " · ".join(x for x in [nice_date(e["date"]), nice_duration(e["duration"]),
                                  ("Episode " + e["episode"]) if e.get("episode") else ""] if x)
    qs = qitems(e)
    feature = """<section class="feature">
  <div class="feature-head">
    <div class="eyebrow">Latest episode</div>
    <div class="feature-meta">{meta}</div>
  </div>
  <h2 class="feature-title"><a href="episodes/{slug}/">{title}</a></h2>
  {sub}
  {player}
  {qs}
  <a class="cta" href="episodes/{slug}/">Play along and keep score →</a>
</section>""".format(meta=esc(meta), slug=e["slug"], title=esc(main_t),
                     sub=('<p class="feature-sub">%s</p>' % esc(sub_t)) if sub_t else "",
                     player=player(e), qs=('<ol class="qlist two">%s</ol>' % qs) if qs else "")
    how = '<section class="how">%s</section>' % "".join(
        '<div><h3>%s</h3><p>%s</p></div>' % (esc(a), esc(b)) for a, b in HOW)
    recent = ""
    if len(eps) > 1:
        recent = """<section class="recent">
  <div class="section-head"><h2>Recent episodes</h2><a class="seeall" href="episodes/">See all {n} episodes →</a></div>
  <ul class="grid">{cards}</ul>
</section>""".format(n=len(eps), cards="".join(card(x, "") for x in eps[1:7]))
    body = '<main class="wrap">%s%s%s%s</main>' % (hero, feature, recent, how)
    return page(cfg, cfg["title"], body, "", cfg["tagline"], cfg.get("base_url", ""))

def render_archive(cfg, eps):
    body = """<main class="wrap">
<section class="archive">
  <div class="archive-head">
    <h1 class="pagetitle">All episodes <span class="count">{n}</span></h1>
    <input id="search" type="search" placeholder="Search categories or questions" aria-label="Search episodes">
  </div>
  <ul id="eps" class="grid">{cards}</ul>
  <p id="none" class="empty" hidden>No episodes match that search.</p>
  <button id="more" class="morebtn" hidden>Show more episodes</button>
</section>
</main>""".format(n=len(eps), cards="".join(card(x, "../") for x in eps))
    canon = (cfg["base_url"].rstrip("/") + "/episodes/") if cfg.get("base_url") else ""
    return page(cfg, "All episodes — " + cfg["title"], body, "../", "Every episode of " + cfg["title"] + ", searchable by category and question.", canon)

def render_listen(cfg):
    cards = []
    for pl in cfg.get("platforms", []):
        cards.append("""<a class="ccard plat" href="{u}" target="_blank" rel="noopener">
  <div class="ccard-icon mono">{m}</div>
  <div class="ccard-body"><h2>{n}</h2><p>{note}</p></div>
  <span class="arrow">→</span>
</a>""".format(u=esc(pl["url"]), m=esc(pl["name"][:1]), n=esc(pl["name"]), note=esc(pl.get("note", ""))))
    rss = ""
    if cfg.get("show_rss") and cfg.get("feed_url"):
        rss = """<div class="ccard rss">
  <div class="ccard-icon">{icon}</div>
  <div class="ccard-body"><h2>Any other podcast app</h2><p>Search for "The Daily Trivia Podcast", or paste this feed address into your app.</p>
    <code class="feedurl">{f}</code>
    <button class="copybtn" data-copy="{f}" data-label="Copy feed address">Copy feed address</button>
  </div>
</div>""".format(icon=ICONS["listen"], f=esc(cfg["feed_url"]))
    body = """<main class="wrap contact">
  <h1 class="pagetitle"><em>Listen</em></h1>
  <p class="tag">New episodes every weekday. Follow the show wherever you get your podcasts.</p>
  <div class="cgrid two">{cards}</div>
  {rss}
</main>""".format(cards="".join(cards), rss=rss)
    canon = (cfg["base_url"].rstrip("/") + "/listen/") if cfg.get("base_url") else ""
    return page(cfg, "Listen — " + cfg["title"], body, "../", "Listen to " + cfg["title"] + " on Apple Podcasts, Spotify, YouTube, Amazon Music and more.", canon)

def render_contact(cfg):
    links = cfg.get("links") or {}
    email = links.get("email", "").strip()
    cards = []
    if email:
        cards.append("""<div class="ccard email-card">
  <div class="ccard-icon">{icon}</div>
  <div class="ccard-body"><h2>Email</h2><p>Questions, corrections, trivia ideas or sponsorships.</p>
    <a class="big-email" href="mailto:{e}">{e}</a>
    <button class="copybtn" data-copy="{e}">Copy address</button>
  </div>
</div>""".format(icon=ICONS["email"], e=esc(email)))
    blurbs = {"facebook": "Daily trivia, behind-the-scenes updates and new episode announcements.",
              "bluesky": "New episodes and questions to guess along with.",
              "apple": "Follow the show and leave a rating or review.",
              "spotify": "Follow the show on Spotify.",
              "listen": "Every episode, on the podcast's home on the web."}
    for k in ("facebook", "bluesky"):
        v = links.get(k, "").strip()
        if not v:
            continue
        cards.append("""<a class="ccard" href="{href}" target="_blank" rel="noopener">
  <div class="ccard-icon">{icon}</div>
  <div class="ccard-body"><h2>{label}</h2><p>{blurb}</p></div>
  <span class="arrow">→</span>
</a>""".format(href=esc(v), icon=ICONS[k], label=esc(LABELS[k]), blurb=esc(blurbs[k])))
    body = """<main class="wrap contact">
  <h1 class="pagetitle">Get in <em>touch</em></h1>
  <p class="tag">Got a question you think would stump everyone? Spot a mistake? Just want to say hi? Reach out any time.</p>
  <div class="cgrid">{cards}</div>
</main>""".format(cards="".join(cards))
    canon = (cfg["base_url"].rstrip("/") + "/contact/") if cfg.get("base_url") else ""
    return page(cfg, "Contact — " + cfg["title"], body, "../", "Contact " + cfg["title"] + " by email or on social media.", canon)

def render_episode(cfg, e, prev, nxt):
    qs = qitems(e)
    meta = " · ".join(x for x in [nice_date(e["date"]), nice_duration(e["duration"]),
                                  ("Episode " + e["episode"]) if e.get("episode") else ""] if x)
    nav = '<nav class="epnav">%s%s</nav>' % (
        ('<a href="../%s/">← Older</a>' % nxt["slug"]) if nxt else "<span></span>",
        ('<a href="../%s/">Newer →</a>' % prev["slug"]) if prev else "<span></span>")
    playalong = ""
    if qs:
        share_url = (cfg["base_url"].rstrip("/") + "/episodes/" + e["slug"] + "/") if cfg.get("base_url") else ""
        label = ("Episode " + e["episode"]) if e.get("episode") else nice_date(e["date"])
        playalong = """<section class="playalong" data-show="{show}" data-label="{label}" data-url="{url}" data-cards="{cards}">
  <h2>Play along</h2>
  <p class="hint">Jot your answers, hit play, then mark each one: <span class="key ok"></span> got it, <span class="key no"></span> missed it.</p>
  <ol class="qlist big marked">{qs}</ol>
  <div class="tally">
    <p class="progress"><span class="left">{n}</span> to go</p>
    <div class="result" hidden>
      <div class="bigscore"><span class="got">0</span><span class="of">/{n}</span></div>
      <p class="verdict"></p>
      <div class="sharebar">
        <button type="button" class="sh primary" data-act="copy">Copy my score</button>
        <button type="button" class="sh" data-act="native" hidden>Share…</button>
        <button type="button" class="sh" data-act="facebook">Facebook</button>
        <button type="button" class="sh" data-act="bluesky">Bluesky</button>
        <button type="button" class="sh" data-act="x">X</button>
        <button type="button" class="sh" data-act="threads">Threads</button>
      </div>
      <p class="sharenote" hidden></p>
      <button type="button" class="reset">Start over</button>
    </div>
  </div>
</section>""".format(qs=qitems_marks(e), n=len(e["questions"]), show=esc(cfg["title"]), label=esc(label), url=esc(share_url), cards="1" if len(e["questions"]) == CARD_TOTAL else "")
    body = """<main class="wrap ep">
  <a class="back" href="../">← All episodes</a>
  <div class="eyebrow">{meta}</div>
  <h1 class="eptitle">{title}</h1>
  {sub}
  {player}
  {playalong}
  <details class="notes"><summary>Show notes</summary><div class="notes-body">{notes}</div></details>
  {nav}
</main>""".format(meta=esc(meta), title=esc(split_title(e["title"])[0]), sub=('<p class="feature-sub">%s</p>' % esc(split_title(e["title"])[1])) if split_title(e["title"])[1] else "", player=player(e), playalong=playalong,
                  notes=e["notes"], nav=nav)
    desc = "Play along: " + "; ".join(q["question"] for q in e["questions"][:3]) if e["questions"] else cfg["tagline"]
    canon = (cfg["base_url"].rstrip("/") + "/episodes/" + e["slug"] + "/") if cfg.get("base_url") else ""
    return page(cfg, e["title"] + " — " + cfg["title"], body, "../../", desc, canon, e.get("image") or cfg.get("_image"))

CARD_TOTAL = 6   # static/score/0.png ... 6.png are made for 6-question episodes

def render_score_page(cfg, e, k):
    """Tiny page that exists so a shared link previews as 'I got k/6' with the
    matching logo card; people who click it go straight to the episode."""
    n = len(e["questions"])
    base = cfg.get("base_url", "").rstrip("/")
    ep_url = (base + "/episodes/" + e["slug"] + "/") if base else "../../"
    label = ("Episode " + e["episode"]) if e.get("episode") else nice_date(e["date"])
    title = "I got %d/%d on %s" % (k, n, cfg["title"])
    desc = "%s: %s — play along and see if you can beat it." % (label, split_title(e["title"])[0].rstrip("."))
    body = """<main class="wrap ep" style="text-align:center;padding:60px 20px">
  <h1 class="eptitle">{k}/{n}</h1>
  <p class="tag" style="margin:10px auto 24px">Think you can beat it?</p>
  <a class="cta" href="../../">Play {label} →</a>
</main>
<script>location.replace("../../");</script>""".format(k=k, n=n, label=esc(label))
    canon = (ep_url + "score/%d/" % k) if base else ""
    img = (base + "/score/%d.png" % k) if base else ""
    return page(cfg, title, body, "../../../../", desc, canon, "", img,
                '<meta name="robots" content="noindex">')

def write(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", help="build from a saved feed file")
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(ROOT, "site.json"), encoding="utf-8"))
    old = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    show, new = {"image": old.get("image", "")}, []
    try:
        data = open(a.feed, "rb").read() if a.feed else fetch(cfg["feed_url"])
        show, new = parse_feed(data)
        print("feed: %d episodes" % len(new))
    except Exception as ex:
        print("WARNING: could not read the feed (%s); building from saved episodes" % ex, file=sys.stderr)
    eps = merge(old, new)
    cfg["_image"] = show.get("image") or old.get("image", "")
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump({"image": cfg["_image"], "episodes": eps}, f, ensure_ascii=False, indent=1)

    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    shutil.copytree(os.path.join(ROOT, "static"), OUT)
    write(os.path.join(OUT, "index.html"), render_index(cfg, eps))
    write(os.path.join(OUT, "episodes", "index.html"), render_archive(cfg, eps))
    write(os.path.join(OUT, "contact", "index.html"), render_contact(cfg))
    write(os.path.join(OUT, "listen", "index.html"), render_listen(cfg))
    for i, e in enumerate(eps):
        prev = eps[i - 1] if i > 0 else None
        nxt = eps[i + 1] if i + 1 < len(eps) else None
        write(os.path.join(OUT, "episodes", e["slug"], "index.html"), render_episode(cfg, e, prev, nxt))
        if len(e["questions"]) == CARD_TOTAL:
            for k in range(CARD_TOTAL + 1):
                write(os.path.join(OUT, "episodes", e["slug"], "score", str(k), "index.html"), render_score_page(cfg, e, k))
    write(os.path.join(OUT, "404.html"), page(cfg, "Not found", '<main class="wrap"><p class="empty">That page isn\'t here. <a href="/">See every episode</a>.</p></main>', "/", cfg["tagline"]))
    if cfg.get("base_url"):
        b = cfg["base_url"].rstrip("/")
        urls = [b + "/", b + "/episodes/", b + "/contact/", b + "/listen/"] + [b + "/episodes/" + e["slug"] + "/" for e in eps]
        write(os.path.join(OUT, "sitemap.xml"),
              '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
              + "".join("<url><loc>%s</loc></url>" % esc(u) for u in urls) + "</urlset>")
        write(os.path.join(OUT, "robots.txt"), "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % b)
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    print("built %d episode pages into _site/" % len(eps))

if __name__ == "__main__":
    main()

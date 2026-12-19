"""Serve the digest from this computer and rebuild it on a schedule.

    python serve.py              # http://localhost:8790, only on this computer
    python serve.py --lan        # also reachable by your team on the same network (http://<this-pc>:8790)
    python serve.py --port 9000

Rebuilds at 6 AM and 6 PM Manila time, and at start if the page is older than that.
Add ?refresh to the address (http://localhost:8790/?refresh) to rebuild right away.
Past editions: /day/2026-12-19. Search: /search?q=flood&from=2026-12-01&to=2026-12-19
"""
import argparse, datetime as dt, functools, html, http.server, json, pathlib, re, socket, subprocess, sys, threading, time
import urllib.parse

ROOT = pathlib.Path(__file__).parent
SITE = ROOT / "site"
ARCHIVE = ROOT / "archive"
EDITIONS = ARCHIVE / "editions"
TAGS = {"Mobility & transit": "mobility", "National": "national", "Weather": "weather", "AI & tech": "tech", "Social science": "social"}
MANILA = dt.timezone(dt.timedelta(hours=8))
HOURS = (6, 18)
lock = threading.Lock()


def last_slot(now):
    """The most recent scheduled build time (6:00 or 18:00 Manila) at or before now."""
    now = now.astimezone(MANILA)
    for day in (0, 1):
        d = now - dt.timedelta(days=day)
        for h in sorted(HOURS, reverse=True):
            t = d.replace(hour=h, minute=0, second=0, microsecond=0)
            if t <= now:
                return t


def build():
    with lock:
        print(time.strftime("%H:%M"), "building…", flush=True)
        r = subprocess.run([sys.executable, str(ROOT / "build.py"), "--out", str(SITE)], capture_output=True, text=True)
        print((r.stdout or r.stderr).strip(), flush=True)


def stale():
    page = SITE / "index.html"
    if not page.exists():
        return True
    built = dt.datetime.fromtimestamp(page.stat().st_mtime, dt.timezone.utc)
    return built < last_slot(dt.datetime.now(dt.timezone.utc))


def scheduler():
    while True:
        if stale():
            build()
        time.sleep(60)


# ---------- past editions and search ----------
def editions():
    return sorted(p.stem for p in EDITIONS.glob("*.html")) if EDITIONS.exists() else []


def day_page(day):
    """An archived edition, with a bar to move between days."""
    days = editions()
    page = (EDITIONS / f"{day}.html").read_text(encoding="utf-8")
    i = days.index(day)
    prev = f'<a href="/day/{days[i - 1]}">← {nice(days[i - 1])}</a>' if i > 0 else '<span class="off">No earlier editions</span>'
    nxt = f'<a href="/day/{days[i + 1]}">{nice(days[i + 1])} →</a>' if i + 1 < len(days) else '<a href="/">Today →</a>'
    bar = f'<p class="daynav">{prev}<strong>Edition of {nice(day)}</strong>{nxt}</p>'
    return page.replace("<!--day-nav-->", bar, 1).replace('href="#', f'href="/day/{day}#')


def nice(day):
    d = dt.date.fromisoformat(day)
    return f"{d:%a} {d.day} {d:%b %Y}"


def stories():
    f = ARCHIVE / "stories.jsonl"
    if not f.exists():
        return []
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]


def search_page(q, start, end, section):
    words = [w for w in re.findall(r"\w+", q.lower()) if w]
    hits = []
    for st in stories():
        if start and st["date"] < start or end and st["date"] > end or section and st["section"] != section:
            continue
        text = (st["title"] + " " + st["summary"] + " " + st["source"]).lower()
        if all(re.search(r"(?<!\w)" + re.escape(w), text) for w in words):   # words that start with what you typed
            hits.append(st)
    hits.sort(key=lambda st: st["when"], reverse=True)
    shown = hits[:300]

    def mark(t):
        t = html.escape(t)
        for w in words:
            t = re.sub(f"(?i)(?<![\\w])({re.escape(html.escape(w))})", r"<mark>\1</mark>", t)
        return t

    body, last = [], None
    have = set(editions())
    for st in shown:
        if st["date"] != last:
            last = st["date"]
            link = f'<a href="/day/{last}">Open that day\'s edition</a>' if last in have else ""
            body.append(f'<h2 class="day-h">{nice(last)}{link}</h2>')
        dek = f'<p class="dek">{mark(st["summary"])}</p>' if st["summary"] else ""
        body.append(f'<article class="hit t-{TAGS.get(st["section"], "social")}"><span class="tag">{html.escape(st["section"])}</span>'
                    f'<div><h4><a href="{html.escape(st["link"])}">{mark(st["title"])}</a></h4>{dek}'
                    f'<p class="meta"><span class="src">{html.escape(st["source"])}</span> · {st["when"][11:16]}</p></div></article>')
    blank = not (words or start or end or section)                          # "Go" with nothing filled in
    if blank:
        body = []
    what = f"“{html.escape(q)}”" if q else "Everything"
    span = (f" from {nice(start)}" if start else "") + (f" to {nice(end)}" if end else "")
    if start and start == end:
        span = f" on {nice(start)}"
    count = f"{len(hits)} {'story' if len(hits) == 1 else 'stories'}" + (" (showing the latest 300)" if len(hits) > 300 else "")
    if blank:
        body.append('<p class="empty">Type a word or two, or pick a day, then press Search. Words match the start of words in '
                    'headlines, summaries and outlet names.</p>')
    elif not hits:
        first = min((st["date"] for st in stories()), default=None)
        body.append(f'<p class="empty">Nothing found. ' + (f"The archive starts on {nice(first)}." if first else "The archive fills up as the digest builds.") + "</p>")
    opts = "".join(f'<option{" selected" if section == n else ""}>{html.escape(n)}</option>' for n in TAGS)
    css = (ROOT / "style.css").read_text(encoding="utf-8")
    today = dt.datetime.now(MANILA).date().isoformat()
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Search · News Provider</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,650&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@500&display=swap" rel="stylesheet">
<style>{css}</style></head>
<body>
<header class="mast"><p class="mast-meta"><a href="/">← Today's edition</a><span>Search the archive</span></p></header>
<main class="results">
<form class="find" action="/search" role="search">
  <label class="find-l" for="find-q">Words to find</label>
  <input type="search" id="find-q" name="q" value="{html.escape(q)}" placeholder="Flood, MRT, budget…"{" autofocus" if blank else ""}>
  <label for="from">From</label><input type="date" id="from" name="from" value="{start}" max="{today}">
  <label for="to">to</label><input type="date" id="to" name="to" value="{end}" max="{today}">
  <select name="section" aria-label="Section"><option value="">All sections</option>{opts}</select>
  <button>Search</button>
</form>
{"" if blank else f'<p class="count">{what}{span}: {count}</p>'}
{"".join(body)}
</main></body></html>"""


class Handler(http.server.SimpleHTTPRequestHandler):
    def send_html(self, text, code=200):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def redirect(self, where):
        self.send_response(303); self.send_header("Location", where); self.end_headers()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        qs = {k: v[0].strip() for k, v in urllib.parse.parse_qs(url.query).items()}
        valid = lambda d: d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "") else ""
        if url.query == "refresh":
            build(); return self.redirect("/")
        m = re.fullmatch(r"/day/(\d{4}-\d{2}-\d{2})", url.path)
        if m:
            day = m.group(1)
            if day in editions():
                return self.send_html(day_page(day))
            return self.redirect(f"/search?from={day}&to={day}")      # no edition saved: that day's stories instead
        if url.path == "/search":
            q, d = qs.get("q", ""), valid(qs.get("d"))
            if d and not q:                                          # masthead: a date alone opens that day
                return self.redirect(f"/day/{d}")
            start, end = (d, d) if d else (valid(qs.get("from")), valid(qs.get("to")))
            if start and end and start > end:
                start, end = end, start
            section = qs.get("section", "") if qs.get("section") in TAGS else ""
            return self.send_html(search_page(q, start, end, section))
        super().do_GET()

    def log_message(self, *a):  # keep the terminal quiet
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lan", action="store_true", help="let others on your network open it")
    ap.add_argument("--port", type=int, default=8790)
    a = ap.parse_args()
    if stale():
        build()
    threading.Thread(target=scheduler, daemon=True).start()
    host = "0.0.0.0" if a.lan else "127.0.0.1"
    srv = http.server.ThreadingHTTPServer((host, a.port), functools.partial(Handler, directory=str(SITE)))
    print(f"News Provider: http://localhost:{a.port}", flush=True)
    if a.lan:
        print(f"Your team: http://{socket.gethostname()}:{a.port} (same network; allow port {a.port} in the firewall)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

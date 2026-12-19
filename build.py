"""News Provider: builds a one-page daily digest of Philippine mobility, national news and weather,
AI and tech news, and new social science research and debates. Standard library only.

    python build.py            # fetch feeds, write site/index.html
    python build.py --out dir  # write somewhere else
"""
import argparse, concurrent.futures as cf, datetime as dt, email.utils, html, json, pathlib, re, sys
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).parent
MANILA = dt.timezone(dt.timedelta(hours=8), "PHT")  # no daylight saving in the Philippines
NOW = dt.datetime.now(dt.timezone.utc)
UA = "Mozilla/5.0 (compatible; news-provider/1.0; personal digest)"
STOP = set("""the a an and or of to in on for with at by from as is are was were be been it its this that these those
into over after before about amid more most new says said say will would could should not no but than then they them
their his her he she you your our we who what when where why how all any can may also up out per via vs""".split())


# ---------- fetching and parsing ----------
def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def child_text(el, *names):
    for c in el:
        if local(c.tag) in names:
            if local(c.tag) == "link" and c.get("href"):
                if c.get("rel", "alternate") == "alternate":
                    return c.get("href")
                continue
            if (c.text or "").strip():
                return c.text.strip()
    return ""


def parse_date(s):
    if not s:
        return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = dt.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def clean(s, n=None):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    s = re.sub(r"\s*(The post .+ appeared first on .+|Read more.*|Continue reading.*)$", "", s)
    s = re.sub(r"^\((\d+(st|nd|rd|th) )?UPDATE\)\s*", "", s)
    if n and len(s) > n:
        s = s[: n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    return s


def parse_feed(raw, source):
    root = ET.fromstring(raw)
    items = []
    for el in root.iter():
        if local(el.tag) not in ("item", "entry"):
            continue
        title = clean(child_text(el, "title"))
        link = child_text(el, "link") or child_text(el, "guid", "id")
        if not title or not link.startswith("http"):
            continue
        summary = child_text(el, "description", "summary", "content", "encoded", "abstract")
        when = parse_date(child_text(el, "pubdate", "date", "published", "updated"))
        items.append({"title": title, "link": link, "summary": clean(summary, 240), "when": when, "source": source})
    return items


def load(feeds):
    """Fetch every feed in parallel; a failing feed is skipped and reported, never fatal."""
    out, failed = [], []
    with cf.ThreadPoolExecutor(8) as ex:
        jobs = {ex.submit(fetch, f["url"]): f for f in feeds}
        for job in cf.as_completed(jobs):
            f = jobs[job]
            try:
                for it in parse_feed(job.result(), f["name"]):
                    it["kind"] = f.get("kind", "")
                    it["all"] = f.get("all", False)
                    out.append(it)
            except Exception as e:  # network error, bad XML, ...
                failed.append(f"{f['name']} ({type(e).__name__})")
    return out, failed


def load_papers(cfg, days=21, per_journal=2, limit=6):
    """Newest articles from the listed journals, via the OpenAlex API (free, no key)."""
    J = cfg["papers"]["journals"]
    since = (NOW - dt.timedelta(days=days)).date().isoformat()
    url = ("https://api.openalex.org/works?filter=primary_location.source.issn:" + "|".join(J.values()) +
           f",from_publication_date:{since},to_publication_date:{NOW.date().isoformat()},type:article"
           "&sort=publication_date:desc&per_page=100&select=title,publication_date,doi,id,primary_location,abstract_inverted_index")
    try:
        works = json.loads(fetch(url))["results"]
    except Exception as e:
        return [], [f"OpenAlex ({type(e).__name__})"]
    out, seen = [], {}
    for w in works:
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "Journal"
        title = clean(w.get("title") or "")
        if not title or seen.get(src, 0) >= per_journal or re.match(r"(erratum|correction|retraction|editorial|corrigendum)\b", title, re.I):
            continue
        seen[src] = seen.get(src, 0) + 1
        inv = w.get("abstract_inverted_index") or {}
        abstract = " ".join(word for word, _ in sorted(((wd, p) for wd, ps in inv.items() for p in ps), key=lambda x: x[1]))
        when = dt.datetime.fromisoformat(w["publication_date"]).replace(hour=12, tzinfo=MANILA)
        out.append({"title": title, "link": w.get("doi") or w["id"], "summary": clean(abstract, 240), "when": min(when, NOW),
                    "source": src, "kind": "paper"})
        if len(out) >= limit:
            break
    return out, []


# ---------- sorting the news ----------
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
       51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
       66: "Freezing rain", 67: "Freezing rain", 80: "Rain showers", 81: "Rain showers", 82: "Heavy showers",
       95: "Thunderstorms", 96: "Thunderstorms, hail", 99: "Thunderstorms, hail"}


def load_forecast(cfg):
    """Five-day forecast from Open-Meteo (free, no key). Returns (forecast or None, failed)."""
    w = cfg.get("weather")
    if not w:
        return None, []
    url = ("https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
           "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           "&timezone=Asia%2FManila&forecast_days=5").format(**w)
    try:
        j = json.loads(fetch(url))
        c, dd = j["current"], j["daily"]
        days = [{"date": dt.date.fromisoformat(dd["time"][k]), "sky": WMO.get(dd["weather_code"][k], "Mixed"),
                 "hi": round(dd["temperature_2m_max"][k]), "lo": round(dd["temperature_2m_min"][k]),
                 "rain": dd["precipitation_probability_max"][k]} for k in range(len(dd["time"]))]
        return {"place": w["place"], "temp": round(c["temperature_2m"]), "feels": round(c["apparent_temperature"]),
                "humidity": c["relative_humidity_2m"], "sky": WMO.get(c["weather_code"], "Mixed"), "days": days}, []
    except Exception as e:
        return None, [f"Open-Meteo ({type(e).__name__})"]


def words(s):
    return {w for w in re.findall(r"[a-z0-9ñ]+", s.lower()) if len(w) > 2 and w not in STOP}


def kw_hits(text, kws):
    n = 0
    for k in kws:
        flags = 0 if k.isupper() or k[0].isupper() and len(k) <= 5 else re.I
        n += len(re.findall(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", text, flags))
    return n


def topic_score(it, kws):
    return 2 * kw_hits(it["title"], kws) + kw_hits(it["summary"], kws)


def fresh(items, hours):
    cut = NOW - dt.timedelta(hours=hours)
    return [i for i in items if i["when"] and cut <= i["when"] <= NOW + dt.timedelta(hours=1)]


def cluster(items):
    """Group headlines about the same story from different outlets."""
    groups = []
    for it in sorted(items, key=lambda i: i["when"], reverse=True):
        w = words(it["title"])
        for g in groups:
            shared = len(w & g["words"])
            jac = shared / max(1, len(w | g["words"]))
            if (shared >= 3 and jac >= 0.3) or (shared >= 2 and jac >= 0.5):
                g["items"].append(it); g["outlets"].add(it["source"]); g["words"] |= w
                break
        else:
            groups.append({"items": [it], "outlets": {it["source"]}, "words": set(w)})
    for g in groups:
        lead = max(g["items"], key=lambda i: (len(i["summary"]) > 40, i["when"]))
        g.update(lead=lead, when=max(i["when"] for i in g["items"]))
    return groups


def rank(groups, window_h):
    def score(g):
        age = (NOW - g["when"]).total_seconds() / 3600
        return 3 * (len(g["outlets"]) - 1) + 2 * max(0.0, 1 - age / window_h) + 0.15 * g.get("topic", 0)
    return sorted(groups, key=score, reverse=True)


def per_source_cap(items, cap):
    seen, out = {}, []
    for i in items:
        seen[i["source"]] = seen.get(i["source"], 0) + 1
        if seen[i["source"]] <= cap:
            out.append(i)
    return out


def build_data(cfg):
    K = cfg["keywords"]
    ph, f1 = load(cfg["ph_feeds"])
    research, f2 = load(cfg["research_feeds"])
    debates, f3 = load(cfg["debate_feeds"])
    papers, f4 = load_papers(cfg)
    tech, f5 = load(cfg.get("tech_feeds", []))
    forecast, f6 = load_forecast(cfg)

    # Philippine news only: drop the outlets' world/sports/showbiz pages and anything with no Philippine mention
    off = re.compile(r"/(world|international|foreign|sports?|entertainment|showbiz|lifestyle|technology|business/world)/", re.I)
    ph = [i for i in ph if not off.search(i["link"]) and kw_hits(i["title"] + " " + i["summary"], K["ph_markers"])]

    # Philippine news: one story per cluster, sorted into mobility / weather / politics / local
    groups = cluster(fresh(ph, 48))
    buckets = {"mobility": [], "weather": [], "politics": [], "local": []}
    for g in groups:
        text_scores = {k: max(topic_score(i, K[k]) for i in g["items"]) for k in buckets}
        for k in buckets:  # first topic that clearly matches wins, in this order
            if text_scores[k] >= 2:
                g["topic"] = text_scores[k]
                buckets[k].append(g)
                break
    for k in buckets:
        buckets[k] = rank(buckets[k], 48)
    national = rank(buckets["politics"] + buckets["local"], 48)

    def item(g):
        o = sorted(g["outlets"] - {g["lead"]["source"]})
        return {**g["lead"], "also": o}

    lead_nat = national[:1]
    taken = {id(g) for g in lead_nat}
    nat_groups = {k: [item(g) for g in buckets[k] if id(g) not in taken][:5] for k in ("politics", "local")}

    # AI and tech: same-story headlines grouped, then sorted into AI / tech / Philippines
    tgroups = rank(cluster(fresh(tech, 72)), 72)
    def tkind(g):
        if any(i["kind"] == "ph" and kw_hits(i["title"] + " " + i["summary"], K["ph_markers"]) for i in g["items"]):
            return "ph"
        if any(i["kind"] == "ai" for i in g["items"]) or max(topic_score(i, K["ai"]) for i in g["items"]) >= 2:
            return "ai"
        return "tech"
    tech_lead = [item(g) for g in tgroups if tkind(g) != "ph" and len(g["outlets"]) > 1][:1] or \
                [item(g) for g in tgroups if tkind(g) == "ai"][:1]
    tech_cols = {k: per_source_cap([item(g) for g in tgroups if tkind(g) == k and item(g)["link"] not in {t["link"] for t in tech_lead}], 2)[:5]
                 for k in ("ai", "tech", "ph")}

    # Social science: research news (max 3 per outlet), debates filtered to social topics
    res = per_source_cap(sorted(fresh(research, 24 * 10), key=lambda i: i["when"], reverse=True), 3)[:6]
    deb = [i for i in fresh(debates, 24 * 7) if i["all"] or topic_score(i, K["social"]) >= 2]
    deb = list({i["link"]: i for i in sorted(deb, key=lambda i: i["when"], reverse=True)}.values())
    deb = per_source_cap(deb, 2)[:6]

    return {
        "built": NOW,
        "mobility": [item(g) for g in buckets["mobility"][:9]],
        "national_lead": [item(g) for g in lead_nat],
        "national": nat_groups,
        "weather": [item(g) for g in buckets["weather"][:6]],
        "forecast": forecast,
        "tech_lead": tech_lead,
        "tech": tech_cols,
        "papers": papers,
        "research": res,
        "debates": deb,
        "failed": f1 + f2 + f3 + f4 + f5 + f6,
        "counts": {"ph": len(ph), "research": len(research), "debates": len(debates), "tech": len(tech)},
    }


# ---------- page ----------
def ago(d):
    m = int((NOW - d).total_seconds() // 60)
    if m < 60:
        return f"{max(m, 1)} min ago"
    loc = d.astimezone(MANILA)
    if loc.time() == dt.time(0) or m >= 60 * 24:   # a feed that gives only the date has no hour to count from
        return f"{loc.day} {loc:%b}"
    return f"{m // 60} h ago"


def meta(i):
    also = i.get("also") or []
    extra = f' <span class="also">also {html.escape(", ".join(also))}</span>' if also else ""
    return f'<p class="meta"><span class="src">{html.escape(i["source"])}</span>{extra} · <time datetime="{i["when"].isoformat()}">{ago(i["when"])}</time></p>'


def story(i, lead=False, summary=True):
    s = f'<p class="dek">{html.escape(i["summary"])}</p>' if summary and i["summary"] else ""
    tag = "h3" if lead else "h4"
    return (f'<article class="{"lead" if lead else "story"}"><{tag}><a href="{html.escape(i["link"])}">{html.escape(i["title"])}</a></{tag}>'
            f'{s}{meta(i)}</article>')


def column(label, items, empty, summary=False):
    body = "".join(f"<li>{story(i, summary=summary)}</li>" for i in items) or f'<li class="empty">{empty}</li>'
    return f'<div class="col"><h3 class="col-h">{label}</h3><ol class="list">{body}</ol></div>'


def section(sid, num, title, kicker, inner):
    return (f'<section class="sec sec-{sid}" id="{sid}" aria-labelledby="{sid}-h"><header class="rail"><span class="num">{num}</span>'
            f'<h2 id="{sid}-h">{title}</h2><p class="kicker">{kicker}</p></header><div class="body">{inner}</div></section>')


def render(d):
    local_now = d["built"].astimezone(MANILA)
    date = local_now.strftime("%A, %d %B %Y").replace(" 0", " ")
    time = local_now.strftime("%I:%M %p").lstrip("0")

    mob = d["mobility"]
    mob_html = (story(mob[0], lead=True) + f'<ol class="list two">{"".join(f"<li>{story(i)}</li>" for i in mob[1:])}</ol>') if mob \
        else '<p class="empty">No transport stories in the last 48 hours.</p>'

    n = d["national"]
    nat_html = "".join(story(i, lead=True) for i in d["national_lead"]) + '<div class="cols two-cols">' + \
        column("Politics", n["politics"], "Quiet day.") + column("Local", n["local"], "Quiet day.") + "</div>"

    f = d["forecast"]
    if f:
        days = "".join(f'<li><span class="wd">{"Today" if k == 0 else x["date"].strftime("%a")}</span><span class="ws">{x["sky"]}</span>'
                       f'<span class="wt">{x["hi"]}°<em>{x["lo"]}°</em></span><span class="wr">{x["rain"]}% rain</span></li>'
                       for k, x in enumerate(f["days"]))
        fc = (f'<div class="wx"><p class="wx-place">{html.escape(f["place"])} · now</p><p class="wx-now">{f["temp"]}°</p>'
              f'<p class="wx-sky">{f["sky"]}</p><p class="wx-meta">Feels like {f["feels"]}° · humidity {f["humidity"]}%</p>'
              f'<ol class="wx-days">{days}</ol></div>')
    else:
        fc = '<div class="wx"><p class="empty">The forecast could not be loaded.</p></div>'
    wx_html = '<div class="cols wx-cols">' + fc + column("Advisories &amp; reports", d["weather"], "No weather stories in the last 48 hours.") + "</div>"

    t = d["tech"]
    tech_html = "".join(story(i, lead=True) for i in d["tech_lead"]) + '<div class="cols three">' + \
        column("AI", t["ai"], "Nothing new.") + column("Tech", t["tech"], "Nothing new.") + \
        column("In the Philippines", t["ph"], "Nothing new.") + "</div>"

    soc_html = '<div class="cols three">' + \
        column("New papers", d["papers"], "No new papers in the last three weeks.", summary=True) + \
        column("Research news", d["research"], "Nothing new this week.", summary=True) + \
        column("Debates &amp; analysis", d["debates"], "Nothing new this week.", summary=True) + "</div>"

    failed = f'<p>Could not reach: {html.escape(", ".join(sorted(set(d["failed"]))))}.</p>' if d["failed"] else ""
    css = (ROOT / "style.css").read_text(encoding="utf-8")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>News Provider · {html.escape(date)}</title>
<meta name="description" content="Top Philippine mobility, national and weather news, AI and tech, and new social science research, for {html.escape(date)}.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,650&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@500&display=swap" rel="stylesheet">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%2316181d'/%3E%3Ccircle cx='9' cy='23' r='4' fill='%230d7f81'/%3E%3Ccircle cx='16' cy='16' r='4' fill='%23c4122f'/%3E%3Ccircle cx='23' cy='9' r='4' fill='%233b49b0'/%3E%3C/svg%3E">
<style>{css}</style>
</head>
<body>
<a class="skip" href="#mobility">Skip to the news</a>
<header class="mast" id="top">
  <h1>News Provider</h1>
  <p class="mast-meta"><span>{html.escape(date)}</span><span>Updated {time} PHT</span></p>
  <form class="find" action="/search" role="search">
    <label class="find-l" for="find-q">Search past news</label>
    <input type="search" id="find-q" name="q" placeholder="Flood, MRT, budget…">
    <input type="date" name="d" max="{local_now:%Y-%m-%d}" aria-label="Day (with no search words, opens that day's edition)">
    <button>Go</button>
  </form>
</header>
<nav class="secnav" aria-label="Sections"><div class="secnav-in"><a href="#mobility"><i class="dot m"></i>Mobility &amp; transit</a><a href="#national"><i class="dot n"></i>National</a><a href="#weather"><i class="dot w"></i>Weather</a><a href="#tech"><i class="dot t"></i>AI &amp; tech</a><a href="#social"><i class="dot s"></i>Social science</a><a class="totop" href="#top">Top <span aria-hidden="true">↑</span></a></div></nav>
<!--day-nav-->
<main>
{section("mobility", "01", "Mobility &amp; transit", "Rail, roads, buses, jeepneys, ports and airports in the Philippines", mob_html)}
{section("national", "02", "National", "Politics and local government", nat_html)}
{section("weather", "03", "Weather", "The forecast, and PAGASA advisories, storms and floods in the news", wx_html)}
{section("tech", "04", "AI &amp; tech", "Artificial intelligence and technology, worldwide and at home", tech_html)}
{section("social", "05", "Social science", "New papers and research news, and the debates around them", soc_html)}
</main>
<footer class="foot">
  <p>Stories are ranked by how many outlets carry them and how recent they are. Philippine news from the last 48 hours; AI and tech from the last 72; forecast by Open-Meteo; papers from the last three weeks, via OpenAlex; research news and debates from the last 7 to 10 days.</p>
  {failed}
</footer>
</body>
</html>
"""


SECTIONS = {"mobility": "Mobility & transit", "national": "National", "weather": "Weather", "tech": "AI & tech",
            "papers": "Social science", "research": "Social science", "debates": "Social science"}


def archive(d, page, where):
    """Keep this edition (the day's last build wins) and add its stories to the search index."""
    (where / "editions").mkdir(parents=True, exist_ok=True)
    day = d["built"].astimezone(MANILA).date().isoformat()
    (where / "editions" / f"{day}.html").write_text(page, encoding="utf-8")
    picks = [("mobility", d["mobility"]), ("national", d["national_lead"] + [i for v in d["national"].values() for i in v]),
             ("weather", d["weather"]), ("tech", d["tech_lead"] + [i for v in d["tech"].values() for i in v]),
             ("papers", d["papers"]), ("research", d["research"]), ("debates", d["debates"])]
    index = where / "stories.jsonl"
    seen = set()
    if index.exists():
        seen = {json.loads(line)["link"] for line in index.read_text(encoding="utf-8").splitlines() if line.strip()}
    with index.open("a", encoding="utf-8") as f:
        for sec, items in picks:
            for i in items:
                if i["link"] in seen:
                    continue
                seen.add(i["link"])
                when = (i.get("when") or d["built"]).astimezone(MANILA)
                f.write(json.dumps({"date": when.date().isoformat(), "when": when.isoformat(), "edition": day,
                                    "section": SECTIONS[sec], "title": i["title"], "link": i["link"],
                                    "source": i["source"], "summary": i.get("summary", "")}, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "site"))
    ap.add_argument("--archive", default=str(ROOT / "archive"), help="where past editions and the search index are kept")
    a = ap.parse_args()
    cfg = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    d = build_data(cfg)
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    page = render(d)
    (out / "index.html").write_text(page, encoding="utf-8")
    archive(d, page, pathlib.Path(a.archive))
    plain = {k: v for k, v in d.items() if k != "built"}
    (out / "data.json").write_text(json.dumps({"built": d["built"].isoformat(), **plain}, default=lambda o: o.isoformat(), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"mobility {len(d['mobility'])}, national {len(d['national_lead']) + sum(map(len, d['national'].values()))}, "
          f"weather {len(d['weather'])} + forecast {'yes' if d['forecast'] else 'NO'}, tech {len(d['tech_lead']) + sum(map(len, d['tech'].values()))}, "
          f"papers {len(d['papers'])}, research {len(d['research'])}, debates {len(d['debates'])}; items read {d['counts']}; failed: {d['failed'] or 'none'}")


if __name__ == "__main__":
    main()

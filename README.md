# News Provider

A one-page daily news digest for the Philippines, served from your own computer: mobility and transit,
national news, weather, AI and tech, and new social science research, rebuilt every morning and evening.

![The digest's front page: masthead, section links, search, and the lead mobility story](docs/screenshots/home-light.png)

## Why

Following Philippine transport news, national politics, the weather and new research means checking a
dozen sites, each with its own noise. News Provider reads their feeds twice a day, groups the same story
from different outlets, ranks what several outlets are covering, and lays it out as one calm page. It runs
on your own computer, so you and your team can read it without accounts, ads or tracking.

## Sections

1. **Mobility & transit**: rail, roads, buses, jeepneys, ports and airports in the Philippines
2. **National**: a lead story, then Politics and Local
3. **Weather**: a five-day forecast (from Open-Meteo, no account needed) beside PAGASA advisories and
   weather stories
4. **AI & tech**: a lead story, then AI, Tech, and In the Philippines
5. **Social science**: new papers from selected journals (via OpenAlex), research news, and debates and
   analysis

Philippine stories come from Philstar, GMA News, Rappler, Manila Bulletin, Manila Times and BusinessWorld.
Stories reported by several outlets rank higher, then newer ones. World, sports and showbiz pages are left
out, and so is anything that doesn't mention the Philippines.

| Weather | AI & tech |
|---|---|
| ![Five-day forecast beside weather stories](docs/screenshots/weather.png) | ![AI, tech and Philippine tech columns](docs/screenshots/tech.png) |

| Search past days | Dark mode | Phone |
|---|---|---|
| ![Search results grouped by day, with matches highlighted](docs/screenshots/search.png) | ![The front page in dark mode](docs/screenshots/home-dark.png) | ![The front page on a phone](docs/screenshots/phone.png) |

## Run it

Needs Python 3.10 or newer and nothing else: only the standard library.

```sh
python serve.py          # http://localhost:8790, only on this computer
python serve.py --lan    # others on the same network can open http://<this-pc>:8790 too
python serve.py --port 9000
```

While it runs, it rebuilds at 6 AM and 6 PM Manila time, and at start if the page is out of date. Open
`http://localhost:8790/?refresh` to rebuild right away.

**Run as an app** (its own window, icon and taskbar button, no browser tab):

```sh
bash install-app.sh         # Linux (KDE, GNOME): app menu entry + `news-provider` command; installs PySide6 and Qt WebEngine with pacman if missing
./news.sh                   # or start it directly
```

The window uses the digest server if one is already running (for example the service below) and leaves it
running; otherwise it starts one and stops it when you close the window. Stories open in your normal browser.
F5 reloads, Ctrl+Shift+R rebuilds the edition now, Ctrl+= / Ctrl+- / Ctrl+0 zoom. On Windows:
`powershell -ExecutionPolicy Bypass -File install-app.ps1` adds it to the Start menu (with a private `.venv`
for PySide6), or double-click `news.bat`.

**Widget (KDE Plasma 6):** `install-app.sh` also installs a News Provider widget. Right-click the desktop or a
panel, choose *Add Widgets…*, and drag in **News Provider**. On the desktop it shows today's headlines with
section tabs (Top, Mobility, National, AI & tech, Social science) and the weather. Shrink it to show just the
lead story. In a panel it's an icon that opens the same view. Click a headline to read it in your browser.
The widget reads the running digest server, or the last edition on disk, and checks again every 15 minutes.
Its settings set the starting section, the background (Plasma, paper card or transparent) and the weather line.

**Keep it running on Linux** (starts at login, as a systemd user service):

```sh
./install-linux.sh          # or ./install-linux.sh --lan
./install-linux.sh --remove
journalctl --user -u news-provider -f    # logs
```

To build the page once without a server: `python build.py` (writes `site/index.html` and `site/data.json`).

## Past days and search

Every build keeps that day's edition and adds its stories to a search index, both in `archive/` (local
only, not in git).

- In the masthead, type words to search past news, or pick a date and press **Go** with no words to open
  that day's edition. Each past edition links to the day before and after.
- The search page also takes a date range and a section: `/search?q=flood&from=2026-12-01&to=2026-12-19`.
- Past editions: `/day/2026-12-19`.

The archive starts on the day you first run the digest; news feeds only carry recent stories.

## Change what it picks

Everything is in [`sources.json`](sources.json): the feeds, the keywords that sort stories into sections,
the place for the forecast, and the journals for new papers (by ISSN). The next build uses it; open
`/?refresh` to see it now.

A feed that fails is skipped and named at the bottom of the page; the rest of the page still builds.

## How it works

- `build.py` fetches every feed in parallel, parses RSS and Atom with the standard library, and keeps
  Philippine stories from the last 48 hours. Headlines about the same story are grouped by word overlap,
  sorted into sections by keyword scores, and ranked by how many outlets carry them and how recent they
  are. Papers come from the OpenAlex API, the forecast from Open-Meteo. It writes one static HTML page with
  the styles inlined.
- `serve.py` serves that page, rebuilds it on schedule, and answers `/day/…` and `/search` from the archive.
- `style.css` is the page design: Newsreader and IBM Plex type, one colour per section, light and dark.

## Tests

```sh
python -m unittest discover -s tests
```

The tests cover feed parsing, keyword matching, grouping and ranking, and the archive. They don't use the
network.

## License

[MIT](LICENSE) © Gabriel Cascolan. Headlines and summaries belong to their publishers; the digest links to
each story at its source.

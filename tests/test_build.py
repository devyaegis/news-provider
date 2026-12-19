"""Tests for the parts of the digest that don't need the network.  Run: python -m unittest"""
import datetime as dt
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import build  # noqa: E402

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>(UPDATE) MRT-3 resumes &amp; extends hours</title><link>https://example.com/a</link>
<description>&lt;p&gt;Trains run until 11 PM.&lt;/p&gt; The post MRT appeared first on Example.</description>
<pubDate>Sat, 19 Dec 2026 08:00:00 +0800</pubDate></item>
<item><title>No link here</title></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Shade at jeepney stops cuts waiting stress</title><link rel="alternate" href="https://example.org/b"/>
<summary>A field study in Quezon City.</summary><updated>2026-12-18T10:00:00Z</updated></entry></feed>"""


def item(title, source, hours_ago=1):
    return {"title": title, "link": f"https://example.com/{source}/{title}", "summary": "", "source": source,
            "when": build.NOW - dt.timedelta(hours=hours_ago), "kind": "", "all": False}


class Parsing(unittest.TestCase):
    def test_rss(self):
        items = build.parse_feed(RSS, "Example")
        self.assertEqual(len(items), 1, "items without a link are skipped")
        i = items[0]
        self.assertEqual(i["title"], "MRT-3 resumes & extends hours")
        self.assertEqual(i["summary"], "Trains run until 11 PM.")
        self.assertEqual(i["when"], dt.datetime(2026, 12, 19, 0, 0, tzinfo=dt.timezone.utc))

    def test_atom(self):
        i = build.parse_feed(ATOM, "Example")[0]
        self.assertEqual(i["link"], "https://example.org/b")
        self.assertEqual(i["when"].isoformat(), "2026-12-18T10:00:00+00:00")

    def test_clean_shortens_on_a_word(self):
        self.assertEqual(build.clean("one two three four", 9), "one two…")


class Sorting(unittest.TestCase):
    def test_keywords_match_whole_words(self):
        self.assertEqual(build.kw_hits("Rains flood EDSA", ["rain", "flood"]), 1)
        self.assertEqual(build.kw_hits("LRT and MRT delays", ["LRT", "MRT"]), 2)
        self.assertEqual(build.kw_hits("an alrt word", ["LRT"]), 0)

    def test_same_story_from_two_outlets_groups_and_ranks_first(self):
        groups = build.cluster([
            item("LTFRB raises jeepney minimum fare to 15 pesos", "Philstar"),
            item("LTFRB approves jeepney minimum fare hike to 15 pesos", "GMA News", 2),
            item("Typhoon signal raised over Samar", "Rappler"),
        ])
        self.assertEqual(len(groups), 2)
        top = build.rank(groups, 48)[0]
        self.assertEqual(top["outlets"], {"Philstar", "GMA News"})

    def test_fresh_drops_old_and_undated(self):
        old, new = item("old", "A", 100), item("new", "A", 2)
        undated = dict(item("undated", "A"), when=None)
        self.assertEqual([i["title"] for i in build.fresh([old, new, undated], 48)], ["new"])


class Archive(unittest.TestCase):
    def test_archive_keeps_edition_and_indexes_each_story_once(self):
        story = dict(item("Bike lanes extended on EDSA", "Philstar"), also=[])
        data = {"built": build.NOW, "mobility": [story], "national_lead": [], "national": {"politics": [], "local": []},
                "weather": [], "tech_lead": [], "tech": {"ai": [], "tech": [], "ph": []},
                "papers": [], "research": [], "debates": []}
        with tempfile.TemporaryDirectory() as d:
            where = pathlib.Path(d)
            build.archive(data, "<html>edition</html>", where)
            build.archive(data, "<html>edition</html>", where)
            lines = (where / "stories.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["section"], "Mobility & transit")
            self.assertEqual(len(list((where / "editions").glob("*.html"))), 1)


if __name__ == "__main__":
    unittest.main()

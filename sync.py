"""Reads the public Pixieset folders and rewrites albums.json for rylostylo.com.

Plain Python, nothing to install. Run by .github/workflows/sync.yml.
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

SITE = "https://rylostylo.pixieset.com"
FOLDERS = {"sports": "r5W26qVVSDJw"}  # page name -> Pixieset folder id
HERE = Path(__file__).parent
AGENT = "rylostylo-gallery-sync/1.0 (+https://www.rylostylo.com)"
DELAY = 1.5  # seconds between requests; Pixieset's robots.txt asks for at least 1

ALBUM = re.compile(r"^(?:https://rylostylo\.pixieset\.com)?/([a-z0-9_-]+)/$", re.I)
LISTED = re.compile(r"^(.*\S)\s+([A-Z][a-z]+ \d{1,2})(?:st|nd|rd|th)?, (\d{4})$")
IN_TITLE = re.compile(r"(\d{1,2}/\d{1,2}/\d{2})$")


class Links(HTMLParser):
    """Collects (href, text) for each link, plus the og:image."""

    def __init__(self):
        super().__init__()
        self.links, self.cover, self._href, self._text = [], "", None, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self._href, self._text = attrs.get("href") or "", []
        elif tag == "meta" and attrs.get("property") == "og:image":
            self.cover = attrs.get("content") or ""

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(" ".join(self._text).split())))
            self._href = None


def fetch(url):
    time.sleep(DELAY)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = Links()
        page.feed(r.read().decode("utf-8", "replace"))
        return page


def parse_listing(page):
    """Albums on one folder page: {slug: (title, date)}. Undated albums get "" and sort last."""
    found = {}
    for href, text in page.links:
        slug, listed = ALBUM.match(href), LISTED.match(text)
        if not slug or not text:
            continue
        title, date = text, ""
        if listed:
            title = listed[1]
            date = datetime.strptime(f"{listed[2]} {listed[3]}", "%B %d %Y").strftime("%Y-%m-%d")
        elif IN_TITLE.search(text):
            date = datetime.strptime(IN_TITLE.search(text)[1], "%m/%d/%y").strftime("%Y-%m-%d")
        found[slug[1]] = (title.replace("Senior Night", "SN"), date)
    return found


def read_folder(folder):
    albums = {}
    for n in range(1, 51):
        page = parse_listing(fetch(f"{SITE}/folder/{folder}/?page={n}"))
        if not page.keys() - albums.keys():
            return albums
        albums.update(page)
    return albums


def cover_of(slug):
    url = fetch(f"{SITE}/{slug}/").cover
    url = "https:" + url if url.startswith("//") else url
    return url if url.startswith("https://images.pixieset.com/") else ""


def key(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())


def merge(found, old, get_cover):
    """New list, newest first. Raises if Pixieset looks broken, so a bad read never empties the site."""
    before = [a for a in old if a.get("url")]
    if not found or len(found) < len(before) / 2:
        raise SystemExit(f"Pixieset returned {len(found)} albums, the site has {len(before)}. Nothing was changed.")
    old_covers = {a["url"]: a.get("cover", "") for a in before}
    out = []
    for slug, (title, date) in found.items():
        url = f"{SITE}/{slug}/"
        out.append({"title": title, "date": date, "url": url, "cover": get_cover(slug) or old_covers.get(url, "")})
    return sorted(out, key=lambda a: a["date"], reverse=True)


def main():
    path = HERE / "albums.json"
    data = json.loads(path.read_text("utf-8"))
    extras = json.loads((HERE / "extras.json").read_text("utf-8"))
    for name, folder in FOLDERS.items():
        old = data.get(name, [])
        known = {a["url"] for a in old if a.get("url")}
        albums = merge(read_folder(folder), old, cover_of)
        for a in albums:
            pos = extras["crop"].get(a["url"].rstrip("/").rsplit("/", 1)[1])
            if pos:
                a["pos"] = pos
            if a["url"] not in known:
                print("NEW", a["title"])
            if not a["cover"]:
                print("NO COVER", a["title"])
        live = {key(a["title"]) for a in albums}
        soon = [p for p in extras["coming_soon"].get(name, []) if key(p["title"]) not in live]
        data[name] = sorted(albums + soon, key=lambda a: a["date"], reverse=True)
        print(f"{name}: {len(albums)} albums, {len(soon)} coming soon")
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    sys.exit(main())

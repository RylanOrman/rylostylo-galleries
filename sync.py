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
FOLDERS = {  # page name -> Pixieset folder id
    "sports": "r5W26qVVSDJw",
    "auto": "4aAe4wAqFC9r",
    "events": "HZJoGcgBujeD",
    "portraits": "McairnTuPJzX",
    "misc": "YjWUAvLN9dSi",
}
HERE = Path(__file__).parent
AGENT = "rylostylo-gallery-sync/1.0 (+https://www.rylostylo.com)"
DELAY = 1.5  # seconds between requests; Pixieset's robots.txt asks for at least 1

ALBUM = re.compile(r"^(?:https://rylostylo\.pixieset\.com)?/([a-z0-9_-]+)/$", re.I)
LISTED = re.compile(r"^(.*\S)\s+([A-Z][a-z]+ \d{1,2})(?:st|nd|rd|th)?, (\d{4})$")
COVER = re.compile(r"url\(['\"]?(?:https:)?(//images\.pixieset\.com/[^'\")\s]+)")
FOCUS = re.compile(r"background-position:\s*([\d.]+% [\d.]+%)")
IN_TITLE = re.compile(r"(\d{1,2}/\d{1,2}/\d{2})$")


class Links(HTMLParser):
    """Collects each link: href, text, cover photo, focal point, and whether it shows a lock."""

    def __init__(self):
        super().__init__()
        self.links, self._now, self._text = [], None, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        style = attrs.get("style") or ""
        if tag == "a":
            self._now, self._text = {"href": attrs.get("href") or "", "cover": "", "pos": "", "locked": False}, []
        elif self._now is not None:
            if "lock" in (attrs.get("class") or "").split():
                self._now["locked"] = True
            if COVER.search(style):
                # The list shows a 640px copy; "-cover" is the full-size one Pixieset uses on the album page.
                self._now["cover"] = "https:" + COVER.search(style)[1].replace("-large.", "-cover.")
            if FOCUS.search(style):
                self._now["pos"] = FOCUS.search(style)[1]

    def handle_data(self, data):
        if self._now is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._now is not None:
            self.links.append({**self._now, "text": " ".join(" ".join(self._text).split())})
            self._now = None


def fetch(url):
    time.sleep(DELAY)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = Links()
        page.feed(r.read().decode("utf-8", "replace"))
        return page


def tidy(title, date):
    """Match the wording used on the site, and add the date when the Pixieset title has none."""
    title = title.replace("Senior Night", "SN").replace("Senior Portraits", "Senior Photos")
    if date and not re.search(r"/\d{2}$", title):
        d = datetime.strptime(date, "%Y-%m-%d")
        title += f" - {d.month}/{d.day}/{d:%y}"
    return title


def parse_listing(page):
    """Albums on one folder page, by link. Undated albums get "" and sort last."""
    found = {}
    for link in page.links:
        slug, text = ALBUM.match(link["href"]), link["text"]
        if not slug or not text:
            continue
        listed, title, date = LISTED.match(text), text, ""
        if listed:
            title = listed[1]
            date = datetime.strptime(f"{listed[2]} {listed[3]}", "%B %d %Y").strftime("%Y-%m-%d")
        elif IN_TITLE.search(text):
            date = datetime.strptime(IN_TITLE.search(text)[1], "%m/%d/%y").strftime("%Y-%m-%d")
        url = f"{SITE}/{slug[1]}/"
        album = {"title": tidy(title, date), "date": date, "url": url, "cover": link["cover"]}
        if link["pos"]:
            album["pos"] = link["pos"]
        if link["locked"]:
            album["locked"] = True
        found[url] = album
    return found


def read_folder(folder):
    albums = {}
    for n in range(1, 51):
        page = fetch(f"{SITE}/folder/{folder}/?page={n}")
        albums.update(parse_listing(page))
        if not any(f"page={n + 1}" in link["href"] for link in page.links):
            break
    return albums


def key(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())


def merge(found, old):
    """New list, newest first. Refuses a read that looks broken, so it never empties a page."""
    before = {a["url"]: a for a in old if a.get("url")}
    if not found or (len(before) >= 10 and len(found) < len(before) / 2):
        raise ValueError(f"Pixieset returned {len(found)} albums, the site has {len(before)}")
    for url, a in found.items():
        a["cover"] = a["cover"] or before.get(url, {}).get("cover", "")
    return sorted(found.values(), key=lambda a: a["date"], reverse=True)


def main():
    path = HERE / "albums.json"
    data = json.loads(path.read_text("utf-8"))
    extras = json.loads((HERE / "extras.json").read_text("utf-8"))
    failed = False
    for name, folder in FOLDERS.items():
        old = data.get(name, [])
        try:
            albums = merge(read_folder(folder), old)
        except (ValueError, OSError) as e:  # keep this page as it was, still update the others
            print(f"FAILED {name}: {e}. Left unchanged.")
            failed = True
            continue
        known = {a.get("url") for a in old}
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
        locked = sum(a.get("locked", False) for a in albums)
        print(f"{name}: {len(albums)} albums, {locked} locked, {len(soon)} coming soon")
    data["style"] = extras.get("style", {})
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

import re, hashlib, collections, urllib.request, os, time, threading
from pathlib import Path
from urllib.parse import urlsplit

MATCH = re.compile(
    os.getenv(
        "CHANNEL_REGEX",
        r"(?i)\b(?:tsn\s*[1-5]?|sports\s*net\w*|sn(?:1|360|east|west|pacific|ontario|o|e|p|w)?|prime\s*(?:video|monday|hockey))\b",
    )
)


def parse(lines):
    items = []
    meta = None
    seen = set()
    counts = collections.Counter()
    for line in lines:
        line = line.strip()
        if line.startswith("#EXTINF:"):
            meta = line
        elif line and not line.startswith("#") and meta:
            info = meta
            meta = None
            if not line.startswith(("http://", "https://")) or line in seen:
                continue
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', info))
            name = re.sub(r'"[^"]*"', "", info).partition(",")[2].strip() or attrs.get(
                "tvg-name", ""
            )
            nhl = attrs.get("group-title", "").strip().upper() == "NHL"
            if not nhl and (
                re.match(r"(?i)^\s*\(?(?:US|USA)\b", name)
                or attrs.get("group-title", "") in ("US Sports", "United States")
            ):
                continue
            if not nhl and not MATCH.search(name + " " + attrs.get("tvg-name", "")):
                continue
            if re.search(r"/(movie|series)/", urlsplit(line).path):
                continue
            seen.add(line)
            name = " ".join(name.split())
            counts[name] += 1
            n = counts[name]
            label = name + (f" [Feed {n}]" if n > 1 else "")
            key = hashlib.sha256(f"{name}|{n}".encode()).hexdigest()[:24]
            epg = re.sub("[^a-zA-Z0-9_.:-]", "", attrs.get("tvg-id", ""))
            items.append((key, label, line, epg, "NHL" if nhl else "Habs Hockey"))
    return items


class Catalog:
    def __init__(self, source, url=None):
        self.url = url
        self.source = source
        self.lock = threading.Lock()
        self.entries = {}
        self.updated = 0
        self.stale = False

    def load(self, force=False):
        with self.lock:
            if self.entries and time.monotonic() - self.updated < (
                10 if force else 900
            ):
                return self.entries
            try:
                source = (
                    self.url.encode()
                    if self.url
                    else Path(self.source).read_bytes().strip()
                )
                if source.startswith((b"http://", b"https://")):
                    with urllib.request.urlopen(source.decode(), timeout=20) as r:
                        items = parse(x.decode("utf8", "replace") for x in r)
                else:
                    items = parse(source.decode("utf8", "replace").splitlines())
                if not items:
                    raise ValueError()
                self.entries = {i[0]: i for i in items}
                self.updated = time.monotonic()
                self.stale = False
            except Exception:
                self.stale = True
                if not self.entries:
                    raise RuntimeError(
                        "Source unavailable or no matching channels"
                    ) from None
            return self.entries

"""Private source storage and non-destructive M3U editing."""

import collections
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import urllib.request
from urllib.parse import urlsplit, urlencode

MATCH = re.compile(
    os.getenv(
        "CHANNEL_REGEX",
        r"(?i)\b(?:tsn\s*[1-5]?|sports\s*net\w*|sn(?:1|360|east|west|pacific|ontario|o|e|p|w)?|prime\s*(?:video|monday|hockey))\b",
    )
)
LIMIT = 24 * 1024 * 1024


def key_for(name, n):
    return hashlib.sha256(f"{name}|{n}".encode()).hexdigest()[:24]


def clean(value):
    return " ".join(value.replace('"', "'").split())[:240]


def parse_all(lines):
    seen = set()
    counts = collections.Counter()
    others = collections.Counter()
    meta = None
    for raw in lines:
        line = raw.strip()
        if line.startswith("#EXTINF:"):
            meta = line
        elif line and not line.startswith("#") and meta:
            info, meta = meta, None
            if not line.startswith(("http://", "https://")) or line in seen:
                continue
            try:
                if re.search(r"/(movie|series)/", urlsplit(line).path):
                    continue
            except ValueError:
                continue
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', info))
            name = re.sub(r'"[^"]*"', "", info).partition(",")[2].strip() or attrs.get(
                "tvg-name", ""
            )
            group = clean(attrs.get("group-title", "")) or "Ungrouped"
            nhl = group.upper() == "NHL"
            default = nhl or (
                not re.match(r"(?i)^\s*\(?(?:US|USA)\b", name)
                and group not in ("US Sports", "United States")
                and bool(MATCH.search(name + " " + attrs.get("tvg-name", "")))
            )
            name = " ".join(name.split())
            if not name:
                continue
            seen.add(line)
            bucket = counts if default else others
            bucket[name] += 1
            n = bucket[name]
            key = key_for(name if default else group + "\0" + name, n)
            epg = re.sub("[^a-zA-Z0-9_.:-]", "", attrs.get("tvg-id", ""))
            label = clean(name) + (f" [Feed {n}]" if n > 1 else "")
            yield (key, label, line, epg, group, default, nhl)


def project(rows, policy):
    overrides = policy.get("channels", {})
    groups = policy.get("groups", {})
    names = policy.get("names", {})
    mode = policy.get("mode", "hockey")
    for k, label, url, epg, g, default, nhl in rows:
        if overrides.get(
            k, groups.get(g, default if mode == "hockey" else mode == "all")
        ):
            group = (
                ("NHL" if nhl else "Habs Hockey") if default and mode == "hockey" else g
            )
            yield k, names.get(k, label), url, epg, group


def parse(lines):
    return list(project(parse_all(lines), {}))


def valid_url(url):
    p = urlsplit(url)
    if (
        p.scheme not in ("http", "https")
        or not p.hostname
        or any(c.isspace() for c in url)
    ):
        raise ValueError
    return url


def source_from(data):
    kind = data["kind"]
    if kind == "original":
        return None
    if kind == "file":
        raw = data["text"].strip()
        if not raw.lstrip("\ufeff").startswith(("#EXTM3U", "#EXTINF")):
            raise ValueError
        return raw
    if kind == "url":
        return valid_url(data["url"].strip())
    if kind == "xtream":
        base = valid_url(data["server"].strip().rstrip("/"))
        if (
            not data["user"]
            or not data["password"]
            or urlsplit(base).query
            or urlsplit(base).fragment
        ):
            raise ValueError
        return (
            base
            + "/get.php?"
            + urlencode(
                dict(
                    username=data["user"],
                    password=data["password"],
                    type="m3u_plus",
                    output="ts",
                )
            )
        )
    raise ValueError


class Catalog:
    def __init__(self, source, url=None):
        self.source = Path(source)
        self.url = url
        self.store = self.source.with_name("playlist-manager.json")
        self.lock = threading.RLock()
        self.entries = {}
        self.updated = 0
        self.stale = False
        self.state = json.loads(self.store.read_text()) if self.store.exists() else {}
        self.preview = None
        self.revision = secrets.token_hex(12)

    def read(self, source):
        raw = source or self.url or self.source.read_text(encoding="utf-8-sig").strip()
        if raw.startswith(("http://", "https://")):
            with urllib.request.urlopen(valid_url(raw), timeout=20) as resp:
                data = resp.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise ValueError
            raw = data.decode("utf-8-sig", "replace")
        if len(raw) > LIMIT:
            raise ValueError
        rows = list(parse_all(raw.splitlines()))
        if not rows:
            raise ValueError
        return rows

    def load(self, force=False):
        with self.lock:
            if self.entries and time.monotonic() - self.updated < (
                10 if force else 900
            ):
                return self.entries
            try:
                rows = self.read(self.state.get("source"))
                new = {x[0]: x for x in project(rows, self.state.get("policy", {}))}
                if not new:
                    raise ValueError
                self.entries = new
                self.updated = time.monotonic()
                self.stale = False
            except Exception:
                self.stale = True
                if not self.entries:
                    raise RuntimeError(
                        "Source unavailable or no matching channels"
                    ) from None
            return self.entries

    def inspect(self, data):
        with self.lock:
            current = data["kind"] == "current"
            revision = self.revision
            source = self.state.get("source") if current else source_from(data)
            kind = self.state.get("kind", "original") if current else data["kind"]
            policy = self.state.get("policy", {}) if current else {}
        rows = self.read(source)
        token = secrets.token_hex(16)
        with self.lock:
            if revision != self.revision:
                raise ValueError
            self.preview = (token, source, kind, rows, time.monotonic())
        return dict(
            token=token,
            kind=kind,
            policy=policy,
            rows=[[k, label, g, default] for k, label, _, _, g, default, _ in rows],
        )

    def apply(self, data):
        with self.lock:
            if (
                not self.preview
                or data["token"] != self.preview[0]
                or time.monotonic() - self.preview[4] > 3600
            ):
                raise ValueError
            _, source, kind, rows, _ = self.preview
            policy = data["policy"]
            mode = policy["mode"]
            if mode not in ("hockey", "all", "none"):
                raise ValueError
            ids = {r[0] for r in rows}
            groups = {r[4] for r in rows}
            for field, allowed in [("groups", groups), ("channels", ids)]:
                if any(
                    k not in allowed or type(v) != bool
                    for k, v in policy[field].items()
                ):
                    raise ValueError
            names = {
                k: clean(v) for k, v in policy["names"].items() if k in ids and clean(v)
            }
            policy = dict(
                mode=mode,
                groups=policy["groups"],
                channels=policy["channels"],
                names=names,
            )
            entries = {x[0]: x for x in project(rows, policy)}
            if not entries:
                raise ValueError
            state = dict(source=source, kind=kind, policy=policy)
            self.store.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", dir=self.store.parent, delete=False
            ) as f:
                tmp = Path(f.name)
                try:
                    json.dump(state, f)
                    f.flush()
                    os.fsync(f.fileno())
                    os.replace(tmp, self.store)
                finally:
                    tmp.unlink(missing_ok=True)
            self.state = state
            self.entries = entries
            self.updated = time.monotonic()
            self.stale = False
            self.revision = secrets.token_hex(12)
            self.preview = (self.revision, source, kind, rows, time.monotonic())
            return dict(count=len(entries), token=self.revision, policy=policy)

"""Exercise the manager with synthetic streams and no HA credentials."""

import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import io

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/habs_hockey")
)
from playlist import Catalog, source_from, parse

M3U = """#EXTM3U
#EXTINF:-1 group-title="Sports",TSN 2
http://provider.invalid/secret/1
#EXTINF:-1 group-title="Sports",TSN 2
http://provider.invalid/secret/2
#EXTINF:-1 group-title="NHL",Game
http://provider.invalid/secret/3
#EXTINF:-1 group-title="World",Local
http://provider.invalid/secret/4
#EXTINF:-1 group-title="Movies",Movie
http://provider.invalid/movie/5
"""


class TestManager(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source"
        self.source.write_text(M3U)
        self.c = Catalog(self.source)

    def test_preview_save_restart(self):
        initial = self.c.load()
        self.assertEqual(len(initial), 3)
        self.assertIn("TSN 2 [Feed 2]", [r[1] for r in initial.values()])
        d = self.c.inspect(dict(kind="current"))
        self.assertNotIn("secret", str(d))
        self.assertEqual(len(d["rows"]), 4)
        a, b, c, x = [r[0] for r in d["rows"]]
        policy = dict(
            mode="none",
            groups={"Sports": True},
            channels={b: False, x: True},
            names={x: "Favourite"},
        )
        self.assertEqual(self.c.load(), initial)
        save = self.c.apply(dict(token=d["token"], policy=policy))
        self.assertEqual(save["count"], 2)
        self.assertRaises(
            ValueError, self.c.apply, dict(token=d["token"], policy=policy)
        )
        saved = Catalog(self.source).load()
        self.assertEqual(list(saved), [a, x])
        self.assertEqual(saved[x][1], "Favourite")
        self.assertEqual(self.source.read_text(), M3U)
        self.assertEqual(self.c.store.stat().st_mode & 0o777, 0o600)

    def test_failure(self):
        old = self.c.load()
        self.assertRaises(ValueError, self.c.inspect, dict(kind="file", text="bad"))
        d = self.c.inspect(dict(kind="file", text=M3U))
        policy = dict(mode="none", groups={}, channels={}, names={})
        self.assertRaises(
            ValueError, self.c.apply, dict(token=d["token"], policy=policy)
        )
        self.assertEqual(self.c.load(), old)
        self.assertFalse(self.c.store.exists())

    def test_sources(self):
        self.assertRaises(
            ValueError, source_from, dict(kind="url", url="file:///etc/passwd")
        )
        url = source_from(
            dict(
                kind="xtream",
                server="https://example.invalid/",
                user="a+b",
                password="c&d",
            )
        )
        self.assertIn("username=a%2Bb&password=c%26d", url)
        with patch("urllib.request.urlopen", return_value=io.BytesIO(M3U.encode())):
            d = self.c.inspect(dict(kind="url", url=url))
            self.assertNotIn("password", str(d))
        self.assertEqual(len(parse(M3U.splitlines())), 3)

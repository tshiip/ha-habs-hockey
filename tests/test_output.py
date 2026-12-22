import sys
from pathlib import Path
import unittest

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/habs_hockey")
)
from output import make_alias, route


class TestLinks(unittest.TestCase):
    base = "http://localhost:18877/private"

    def test_path(self):
        a = make_alias("room/test", self.base)
        self.assertEqual(a[0], "/room/test.m3u")
        self.assertEqual(route(a[0], "/private", a), ("/hockey.m3u", a[1]))
        self.assertEqual(
            route("/private/hockey.m3u", "/private", a), ("/hockey.m3u", "/private")
        )
        self.assertEqual(route(a[1] + "/live/k.ts", "/private", None), (None, None))
        self.assertIsNone(make_alias("", self.base))

    def test_invalid(self):
        for value in (
            "https://example.com/foo",
            "../secret",
            "//host",
            "a?x=1",
            "a#frag",
            "a%20b",
            "x" * 161,
        ):
            self.assertRaises(ValueError, make_alias, value, self.base)

"""Optional same-server playlist alias and independent stream namespace."""

import re
import secrets
from urllib.parse import urlsplit


def origin(base):
    p = urlsplit(base)
    return f"{p.scheme}://{p.netloc}"


def make_alias(value, base):
    if not isinstance(value, str):
        raise ValueError
    value = value.strip()
    if not value:
        return None
    host = origin(base)
    if value.startswith(host + "/"):
        value = value[len(host) :]
    path = value.removeprefix("/")
    if not path.lower().endswith((".m3u", ".m3u8")):
        path += ".m3u"
    if len(path) > 160 or not re.fullmatch(
        r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.[mM]3[uU]8?", path
    ):
        raise ValueError
    if host + "/" + path == base + "/hockey.m3u":
        return None
    return ("/" + path, "/" + secrets.token_hex(20))


def route(path, prefix, alias):
    if alias:
        if path == alias[0].rsplit(".", 1)[0] + "-clock.m3u":
            return "/calibration.m3u", alias[1]
        if path == alias[0]:
            return "/hockey.m3u", alias[1]
        if path.startswith(alias[1] + "/") and path != alias[1] + "/hockey.m3u":
            return path[len(alias[1]) :], alias[1]
    if path == prefix + "/hockey-clock.m3u":
        return "/calibration.m3u", prefix
    if path.startswith(prefix + "/"):
        return path[len(prefix) :], prefix
    return None, None

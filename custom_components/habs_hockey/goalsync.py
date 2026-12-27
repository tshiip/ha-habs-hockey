"""Local GoalSync TV receiver. All state changes run on HA's event loop."""

from collections import deque
import json
import re
import secrets
import time

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.helpers.network import get_url

from . import DOMAIN


class GoalSync:
    def __init__(self, runtime):
        self.rt = runtime
        self.key = None
        self.seen = {}
        self.reports = deque(maxlen=1800)
        self.events = deque(maxlen=100)
        self.health = {}
        self.received = float("-inf")
        self.last = float("-inf")

    @property
    def selected(self):
        return self.rt.entry.data.get("tv_source", False)

    def select(self, enabled):
        entry = self.rt.entry
        self.rt.hass.config_entries.async_update_entry(
            entry, data={**entry.data, "tv_source": enabled}
        )
        self.rt.refresh()

    def register(self, key):
        if key:
            webhook.async_register(
                self.rt.hass, DOMAIN, "GoalSync TV", key, self.receive,
                local_only=True, allowed_methods=["POST"],
            )
            self.key = key

    def close(self):
        if self.key:
            webhook.async_unregister(self.rt.hass, self.key)
            self.key = None

    async def link(self, call):
        hass, entry = self.rt.hass, self.rt.entry
        origin = get_url(hass, allow_external=False, allow_cloud=False)
        if not self.key or call.data.get("rotate"):
            self.close()
            self.register("gs_tv_" + secrets.token_hex(24))
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, "tv_webhook": self.key}
            )
        return {"url": origin.rstrip("/") + "/api/webhook/" + self.key}

    @property
    def state(self):
        if time.monotonic() - self.received > 50:
            return "Offline"
        return self.health["state"]

    def heartbeat(self, body):
        extra = {"channel", "network", "video", "gap_ms", "target_ms", "sn_ms", "tsn_ms"}
        if "render10" in body:
            if "channel" not in body or type(body["render10"]) is not int or not 0 <= body["render10"] <= 2400:
                return "invalid"
            extra.add("render10")
        if "channel" in body:
            if not extra <= body.keys() or not isinstance(body["channel"], str) or not re.fullmatch(
                    r"[A-Za-z0-9 .()_-]{1,40}", body["channel"]):
                return "invalid"
            if not isinstance(body["video"], str) or not re.fullmatch(r"[A-Za-z0-9 .-]{0,48}", body["video"]):
                return "invalid"
            if body["network"] not in ("Sportsnet", "TSN", "Unknown"):
                return "invalid"
            for key in ("gap_ms", "target_ms", "sn_ms", "tsn_ms"):
                value = body[key]
                if type(value) is not int or abs(value) > 86400000:
                    return "invalid"
                if key in ("sn_ms", "tsn_ms") and value not in range(-1000, 1001, 250):
                    return "invalid"
        else:
            extra = set()
        if set(body) != extra | {"kind", "state", "armed", "fps10", "sn", "tsn",
                         "frames", "history", "time", "retries"}:
            return "invalid"
        if body["state"] not in ("Scanning", "Waiting", "Stopped", "Permission", "Stalled"):
            return "invalid"
        if type(body["armed"]) is not bool:
            return "invalid"
        for field in ("fps10", "sn", "tsn", "frames", "time", "retries"):
            if type(body[field]) is not int or not 0 <= body[field] < 10**11:
                return "invalid"
        if abs(int(time.time()) - body["time"]) > 45:
            return "expired"
        history = body["history"]
        if not isinstance(history, list) or len(history) > 5:
            return "invalid"
        if any(not isinstance(row, str) or not re.fullmatch(
            r"[0-9]{2}:[0-9]{2}:[0-9]{2} (SN|TSN) ([0-9]{1,2}|100)% (LIVE|TEST)", row
        ) for row in history):
            return "invalid"
        self.received = time.monotonic()
        self.health = {k: v for k, v in body.items() if k not in ("kind", "fps10")}
        self.health["fps"] = body["fps10"] / 10
        self.reports.append((time.time(), body["armed"] and body["state"] == "Scanning"
                             and self.selected and self.rt.engine.settings["enabled"],
                             body["sn"] + body["tsn"]))
        if not self.selected:
            return "tv_disabled"
        return "ready" if self.rt.engine.settings["enabled"] else "events_off"

    def accept(self, body):
        if not isinstance(body, dict):
            return "invalid"
        if body.get("kind") == "health":
            return self.heartbeat(body)
        if body == {"kind": "check"}:
            return "connected"
        if body == {"kind": "ready"}:
            if not self.selected:
                return "tv_disabled"
            return "ready" if self.rt.engine.settings["enabled"] else "events_off"
        if set(body) != {"kind", "layout", "id", "time"} or body["kind"] != "goal":
            return "invalid"
        layout, uid, stamp = body["layout"], body["id"], body["time"]
        if (layout not in ("sn", "stack") or not isinstance(uid, str)
                or not re.fullmatch("[a-f0-9]{32}", uid) or type(stamp) is not int):
            return "invalid"
        if abs(int(time.time()) - stamp) > 30:
            return "expired"
        now = time.monotonic()
        self.seen = {k: t for k, t in self.seen.items() if now - t < 65}
        if uid in self.seen:
            return "duplicate"
        if len(self.seen) >= 128:
            return "busy"
        self.seen[uid] = now
        if not self.selected:
            return "tv_disabled"
        if not self.rt.engine.settings["enabled"]:
            return "events_off"
        if now - self.last <= 8:
            return "duplicate"
        self.last = now
        channel = "Sportsnet" if layout == "sn" else "TSN"
        self.rt.goal(f"GoalSync TV · {channel}", layout, tv=True)
        self.events.append(time.time())
        return "accepted"

    async def receive(self, hass, key, request):
        if (request.content_type != "application/json"
                or not 0 < (request.content_length or 0) <= 512
                or request.headers.get("Content-Encoding")):
            return web.json_response({"goalsync": "invalid"}, status=400)
        try:
            body = json.loads(await request.read())
        except (ValueError, UnicodeError):
            return web.json_response({"goalsync": "invalid"}, status=400)
        if self.rt.closed or key != self.key:
            return web.json_response({"goalsync": "offline"}, status=503)
        result = self.accept(body)
        reply = {"goalsync": result}
        if result in ("ready", "connected"):
            reply["iptv"] = 1
            for name in ("sportsnet", "tsn"):
                state = hass.states.get("input_number.goalsync_" + name + "_offset")
                if state and state.state in {str(n) for n in range(-1000, 1001, 250)} | {
                        str(float(n)) for n in range(-1000, 1001, 250)}:
                    reply[name] = int(float(state.state))
                    reply[name + "_rev"] = int(state.last_changed.timestamp() * 1000)
        return web.json_response(reply, status=400 if result == "invalid" else 200)

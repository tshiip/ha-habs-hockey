"""Read-only score comparison. This module cannot dispatch goals."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import time

from aiohttp import ClientError
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

BASE = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/"


def describe(t, now, reports, events):
    end = min(now, t + 120)
    hits = [x for x in events if t - 10 <= x <= end]
    if hits:
        return f"TV event received ({round(hits[0]-t):+d} s vs feed)"
    if end < t + 120:
        return "Waiting for delayed broadcast"
    samples = [r for r in reports if t-30 <= r[0] <= end]
    points = [t] + [x for x, armed, _ in samples if armed and x > t] + [end]
    if max(b-a for a,b in zip(points, points[1:])) > 35:
        return "No TV event · incomplete armed coverage"
    if any(b[2] > a[2] and b[0] >= t-10 for a,b in zip(samples, samples[1:])):
        return "Dispatch increased · receipt unconfirmed"
    return "Possible miss · scanning without a dispatch"


class GameReview(SensorEntity, RestoreEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "GoalSync review"
    _attr_icon = "mdi:hockey-puck"

    def __init__(self, entry, device):
        self._attr_unique_id = entry.entry_id + "_gs_review"
        self._attr_device_info = device
        self.tv = entry.runtime_data.tv
        self._attr_native_value = "Standby"
        self._attr_extra_state_attributes = {}
        self.busy = False
        self.until = 0

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous:
            self._attr_extra_state_attributes = {
                k: previous.attributes[k] for k in ("game", "updated", "rows")
                if k in previous.attributes
            }
        self.async_on_remove(async_track_time_interval(
            self.hass, self.poll_game, timedelta(seconds=60)))

    async def fetch(self, path):
        session = async_get_clientsession(self.hass)
        async with session.get(BASE + path, timeout=10) as response:
            response.raise_for_status()
            return await response.json()

    async def poll_game(self, _):
        if self.busy:
            return
        now = time.time()
        if self.tv.state == "Scanning" and self.tv.health.get("armed"):
            self.until = now + 300
        if now > self.until or not self.hass.states.is_state("input_boolean.goalsync_score_review", "on"):
            if self._attr_native_value != "Standby":
                self._attr_native_value = "Standby"
                self.async_write_ha_state()
            return
        self.busy = True
        try:
            date = (dt_util.now().astimezone(ZoneInfo("America/Toronto")) - timedelta(hours=4)).strftime("%Y%m%d")
            data = await self.fetch("scoreboard?dates=" + date)
            game = next((str(e["id"]) for e in data["events"]
                         if "MTL" in e["shortName"].split()
                         and e["status"]["type"]["state"] in ("in", "post")), None)
            if not game or not game.isdigit():
                self._attr_native_value = "No active game"
            else:
                data = await self.fetch("summary?event=" + game)
                comp = data["header"]["competitions"][0]
                club = next(x["team"]["id"] for x in comp["competitors"]
                            if x["team"]["abbreviation"] == "MTL")
                rows = []
                for play in data["plays"]:
                    if not play.get("scoringPlay") or not play.get("wallclock"):
                        continue
                    ts = datetime.fromisoformat(play["wallclock"]).timestamp()
                    label = datetime.fromtimestamp(ts, dt_util.now().tzinfo).strftime("%H:%M:%S")
                    detail = ("MTL · " + describe(ts, now, self.tv.reports, self.tv.events)
                              if play["team"]["id"] == club else "Opponent · excluded")
                    rows.append(label + " · " + detail)
                self._attr_extra_state_attributes = dict(game=game, updated=int(now), rows=rows)
                self._attr_native_value = "Final" if comp["status"]["type"]["completed"] else "Tracking"
        except (ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError, StopIteration, IndexError):
            self._attr_native_value = "Feed unavailable"
        finally:
            self.busy = False
        if self.hass:
            self.async_write_ha_state()

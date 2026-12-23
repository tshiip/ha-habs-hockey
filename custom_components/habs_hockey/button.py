import time
from .timing import MAX_TRIGGER_MS, TAP_WINDOW
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from .entity import HockeyEntity


class Test(HockeyEntity, ButtonEntity):
    async def async_press(self):
        await self.rt.replay()


class Sync(HockeyEntity, ButtonEntity):
    async def async_press(self):
        now = time.monotonic()
        rt = self.rt
        s = rt.engine.active
        health = rt.engine.health(s, now)
        if not s or not s.sync or not health["scanning"] or health["playback"] != "Streaming":
            raise HomeAssistantError("Wait for a live scoreboard.")
        seen, target, crossed, _ = s.sync
        if (target is None or rt.target_key != (s.started, target)
                or crossed is None or not 0 <= now-crossed <= TAP_WINDOW):
            raise HomeAssistantError("Tap when your TV reaches the target during running play.")
        if getattr(self, "_used", None) == crossed:
            raise HomeAssistantError("Already synced. Wait for the next target.")
        gap = round((now-crossed)*1000)
        delay = max(0, gap-rt.engine.settings["allowance_ms"])
        if delay > MAX_TRIGGER_MS:
            raise HomeAssistantError("Delay exceeds 30 seconds. Reload the TV channel and retry.")
        self._used = crossed
        rt.last_sync = f"TV gap {gap} ms · trigger {delay} ms"
        rt.configure({"trigger_ms": delay})


async def async_setup_entry(hass, entry, add):
    add([Test(entry, "replay", "Test recorded goal"), Sync(entry, "sync", "Tap to sync")])

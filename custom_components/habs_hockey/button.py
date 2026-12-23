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
        if self.key == "compare":
            s.comparison = dict(delay_ms=delay, gap_ms=gap, target=rt.engine.game_clock.display(target),
                                session=str(s.live_frames.session), measured_ms=time.time_ns() // 1000000)
            rt.refresh()
            return
        rt.last_sync = f"TV gap {gap} ms · trigger {delay} ms"
        rt.configure({"trigger_ms": delay})


class Measure(HockeyEntity, ButtonEntity):
    async def async_press(self):
        s = self.rt.engine.active
        target = self.rt.calibration.get("target")
        if not s or not s.timing or not s.timing.tap(target):
            raise HomeAssistantError("Wait for the calibration target to appear on the TV.")
        self.rt.refresh()


async def async_setup_entry(hass, entry, add):
    add([Sync(entry, "compare", "Compare TV delay"), Measure(entry, "measure", "Measure playback"), Test(entry, "replay", "Test recorded goal"), Sync(entry, "sync", "Tap to sync")])

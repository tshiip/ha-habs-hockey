"""Home Assistant runtime for the Habs stream and detector."""

from datetime import timedelta
from pathlib import Path
import time
import voluptuous as vol
from homeassistant.core import callback, SupportsResponse
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.exceptions import HomeAssistantError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .timing import MAX_TRIGGER_MS, TAP_WINDOW

DOMAIN = "habs_hockey"
PLATFORMS = ["sensor", "binary_sensor", "switch", "number", "button", "event"]
DEFAULTS = dict(allowance_ms=2000, enabled=False, video_ms=1000, trigger_ms=0)
delay = vol.All(vol.Coerce(int), vol.Range(min=0, max=5000))
trigger_delay = vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_TRIGGER_MS))
FIELDS = {
    vol.Optional("enabled"): cv.boolean,
    vol.Optional("video_ms"): delay,
    vol.Optional("trigger_ms"): trigger_delay,
}
CONFIG_SCHEMA = vol.Schema(
    {
        vol.Optional(DOMAIN): vol.Schema(
            {
                vol.Required("public_url"): cv.url,
                vol.Optional("bind", default="127.0.0.1"): cv.string,
                vol.Optional("port", default=18877): cv.port,
                **FIELDS,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass, config):
    from .manager import register

    await register(hass)
    if DOMAIN in config and not hass.config_entries.async_entries(DOMAIN):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": "import"}, data=config[DOMAIN]
            )
        )
    return True


class Runtime:
    def __init__(self, hass, entry, engine):
        self.hass = hass
        self.entry = entry
        self.engine = engine
        self.closed = False
        self.result = "Not run"
        self.status = {}
        self.calibration = {}
        self.clock_data = {}
        self.last_sync = None
        self.target_key = None
        self.path = Path(hass.config.path(DOMAIN, "goal.mp4"))

    @callback
    def refresh(self, _=None):
        if self.closed:
            return
        s = self.engine.active
        data = self.engine.health(s, time.monotonic())
        data.pop("elapsed", None)
        data.pop("last_frame_ms", None)
        data.update(channel=s.name if s else None, **self.engine.settings)
        self.status = data
        if s and s.timing:
            self.calibration = s.timing.snapshot()
        else:
            self.calibration.pop("target", None)
        self.clock_data = {}
        self.target_key = None
        if s and s.sync and data["scanning"] and data["playback"] == "Streaming":
            seen, target, crossed, history = s.sync
            now = time.monotonic()
            display = self.engine.game_clock.display
            pending = crossed is not None and 0 <= now-crossed <= TAP_WINDOW
            read = self.engine.game_clock.reading_at
            current = read(history, now)
            delay = (data["trigger_ms"] + data["allowance_ms"]) / 1000
            adjusted = read(history, now-delay)
            self.clock_data.update(seconds=current, proxy=display(current),
                                   adjusted=display(adjusted))
            if target is not None and (pending or current is not None):
                self.target_key = (s.started, target)
                self.clock_data["target"] = display(target)
        if s and s.comparison:
            self.clock_data["comparison"] = s.comparison
        self.clock_data["last_sync"] = self.last_sync
        async_dispatcher_send(self.hass, DOMAIN)

    @callback
    def configure(self, values):
        self.engine.settings.update(values)
        self.hass.config_entries.async_update_entry(
            self.entry, options=dict(self.engine.settings)
        )
        self.refresh()

    @callback
    def goal(self, name, layout, test=False, *, tv=False):
        if self.closed:
            return
        payload = {"channel": name, "layout": layout}
        if test:
            self.result = "Goal detected"
            self.hass.bus.async_fire("habs_hockey_test_goal", payload)
            self.refresh()
        elif self.engine.settings["enabled"] and tv == self.tv.selected:
            self.hass.bus.async_fire("habs_hockey_goal", payload)
            async_dispatcher_send(self.hass, DOMAIN + "_live", payload)

    async def replay(self):
        if self.result == "Running":
            raise HomeAssistantError("Replay already running")
        self.result = "Running"
        self.refresh()
        try:
            layout = await self.hass.async_add_executor_job(
                self.engine.replay, self.path
            )
            if layout:
                self.goal("Recorded test", layout, True)
            else:
                self.result = "No goal detected"
        except Exception as exc:
            self.result = "Test failed"
            raise HomeAssistantError(
                "Check /config/habs_hockey/goal.mp4 and FFmpeg"
            ) from exc
        finally:
            self.refresh()

    async def close(self, _=None):
        if self.closed:
            return
        self.closed = True
        self.tv.close()
        self.cancel()
        self.engine.settings["enabled"] = False
        await self.hass.async_add_executor_job(self.engine.stop, self.server)


async def async_setup_entry(hass, entry):
    def load():
        from . import engine

        return engine

    engine = await hass.async_add_executor_job(load)
    rt = Runtime(hass, entry, engine)
    entry.runtime_data = rt
    cfg = {**DEFAULTS, **entry.data, **entry.options}
    try:
        rt.server = await hass.async_add_executor_job(
            engine.start,
            cfg,
            rt.path.parent / "source",
            lambda *a: hass.loop.call_soon_threadsafe(rt.goal, *a),
        )
    except OSError as exc:
        raise ConfigEntryNotReady("Check Habs Hockey listener port") from exc
    from .goalsync import GoalSync

    rt.tv = GoalSync(rt)
    rt.tv.register(entry.data.get("tv_webhook"))
    rt.cancel = async_track_time_interval(hass, rt.refresh, timedelta(seconds=1))
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, rt.close)
    )
    rt.refresh()

    @callback
    def configure(call):
        rt.configure(call.data)

    async def playlist(call):
        return {"url": engine.playlist_url()}

    async_register_admin_service(
        hass, DOMAIN, "configure", configure, schema=vol.Schema(FIELDS)
    )
    async_register_admin_service(
        hass, DOMAIN, "get_playlist", playlist, supports_response=SupportsResponse.ONLY
    )
    async_register_admin_service(
        hass, DOMAIN, "link_goalsync_tv", rt.tv.link,
        schema=vol.Schema({vol.Optional("rotate", default=False): cv.boolean}),
        supports_response=SupportsResponse.ONLY,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.close()
    for service in ("configure", "get_playlist", "link_goalsync_tv"):
        hass.services.async_remove(DOMAIN, service)
    return True

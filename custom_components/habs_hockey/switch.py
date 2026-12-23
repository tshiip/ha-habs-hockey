from homeassistant.components.switch import SwitchEntity
from .entity import HockeyEntity


class Enable(HockeyEntity, SwitchEntity):
    @property
    def is_on(self):
        return self.rt.engine.settings["enabled"]

    async def async_turn_on(self, **kwargs):
        self.rt.configure({"enabled": True})

    async def async_turn_off(self, **kwargs):
        self.rt.configure({"enabled": False})


class TvSource(HockeyEntity, SwitchEntity):
    @property
    def is_on(self):
        return self.rt.tv.selected

    async def async_turn_on(self, **kwargs):
        self.rt.tv.select(True)

    async def async_turn_off(self, **kwargs):
        self.rt.tv.select(False)


async def async_setup_entry(hass, entry, add):
    add([
        Enable(entry, "enabled", "Live goal events"),
        TvSource(entry, "tv_source", "Use GoalSync TV instead of IPTV"),
    ])

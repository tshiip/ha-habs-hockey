from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .entity import HockeyEntity
from . import DOMAIN


class Goal(HockeyEntity, EventEntity):
    _attr_event_types = ["goal"]

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, DOMAIN + "_live", self.receive)
        )

    @callback
    def receive(self, data):
        self._trigger_event("goal", data)
        self.async_write_ha_state()


async def async_setup_entry(hass, entry, add):
    add([Goal(entry, "goal", "Canadiens goal")])

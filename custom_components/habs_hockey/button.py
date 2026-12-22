from homeassistant.components.button import ButtonEntity
from .entity import HockeyEntity


class Test(HockeyEntity, ButtonEntity):
    async def async_press(self):
        await self.rt.replay()


async def async_setup_entry(hass, entry, add):
    add([Test(entry, "replay", "Test recorded goal")])

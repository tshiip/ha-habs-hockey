from homeassistant.components.number import NumberEntity
from .entity import HockeyEntity
from .timing import MAX_TRIGGER_MS


class Delay(HockeyEntity, NumberEntity):
    _attr_native_min_value = 0
    @property
    def native_max_value(self):
        return MAX_TRIGGER_MS if self.key == "trigger_ms" else 5000

    _attr_native_step = 1
    _attr_native_unit_of_measurement = "ms"

    @property
    def native_value(self):
        return self.rt.engine.settings[self.key]

    async def async_set_native_value(self, value):
        self.rt.configure({self.key: int(value)})


async def async_setup_entry(hass, entry, add):
    add(
        [
            Delay(entry, "video_ms", "Video delay"),
            Delay(entry, "trigger_ms", "Trigger delay"),
            Delay(entry, "allowance_ms", "Sync allowance"),
        ]
    )

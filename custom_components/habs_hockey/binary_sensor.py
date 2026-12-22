from homeassistant.components.binary_sensor import BinarySensorEntity
from .entity import HockeyEntity


class Status(HockeyEntity, BinarySensorEntity):
    @property
    def is_on(self):
        return self.rt.status.get(self.key, False)


async def async_setup_entry(hass, entry, add):
    add(
        [
            Status(entry, k, n)
            for k, n in [
                ("ready", "Ready"),
                ("scanning", "Scanning"),
                ("scoreboard_visible", "Scoreboard visible"),
            ]
        ]
    )

from homeassistant.components.sensor import SensorEntity
from .entity import HockeyEntity


class Sensor(HockeyEntity, SensorEntity):
    @property
    def native_value(self):
        if self.key == "test_result":
            return self.rt.result
        value = self.rt.status.get(self.key)
        return value[:255] if isinstance(value, str) else value

    @property
    def extra_state_attributes(self):
        return (
            {k: v for k, v in self.rt.status.items() if k != "state"}
            if self.key == "state"
            else None
        )


async def async_setup_entry(hass, entry, add):
    add(
        [
            Sensor(entry, k, n)
            for k, n in [
                ("state", None),
                ("channel", "Channel"),
                ("broadcaster", "Broadcaster"),
                ("fps", "Scan FPS"),
                ("test_result", "Replay result"),
            ]
        ]
    )

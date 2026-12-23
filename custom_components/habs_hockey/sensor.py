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


class LiveCounter(HockeyEntity, SensorEntity):
    # Keep per-second telemetry out of recorder history.
    _unrecorded_attributes = frozenset({"frames", "sent_ms", "session"})

    @property
    def extra_state_attributes(self):
        stream = self.rt.engine.active
        return stream.live_frames.latest if stream and stream.live_frames else {}

    @property
    def native_value(self):
        return "Tracking" if self.extra_state_attributes else "Idle"


class Calibration(HockeyEntity, SensorEntity):
    _attr_native_unit_of_measurement = "s"

    @property
    def native_value(self):
        return self.rt.calibration.get("elapsed")

    @property
    def extra_state_attributes(self):
        return self.rt.calibration


class Clock(HockeyEntity, SensorEntity):
    _attr_native_unit_of_measurement = "s"

    @property
    def native_value(self):
        return self.rt.clock_data.get("seconds")

    @property
    def extra_state_attributes(self):
        return self.rt.clock_data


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
        ] + [LiveCounter(entry, "live_frames", "Live frames"), Calibration(entry, "calibration", "Calibration"), Clock(entry, "game_clock", "Game clock")]
    )

"""Import the original YAML once, or provision a fresh listener."""

from pathlib import Path
import secrets
from urllib.parse import urlsplit
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.core import callback
from . import DOMAIN, DEFAULTS, delay


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_import(self, user_input):
        return self.create(user_input)

    def create(self, data):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        return self.async_create_entry(
            title="Habs Hockey",
            data={
                k: v
                for k, v in data.items()
                if k in ("public_url", "bind", "port", "playlist_url")
            },
            options={
                k: data[k] for k in ("enabled", "trigger_ms", "video_ms") if k in data
            },
        )

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input:
            try:
                host = user_input["host"].strip()
                if not host or any(
                    c
                    not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-"
                    for c in host
                ):
                    raise ValueError
                url = user_input.get("playlist_url", "").strip()
                if url and (
                    urlsplit(url).scheme not in ("http", "https")
                    or not urlsplit(url).hostname
                ):
                    raise ValueError
                if not url and not await self.hass.async_add_executor_job(
                    Path(self.hass.config.path(DOMAIN, "source")).is_file
                ):
                    errors["base"] = "missing_source"
                else:
                    port = user_input["port"]
                    return self.create(
                        dict(
                            public_url=f"http://{host}:{port}/{secrets.token_hex(20)}",
                            bind="0.0.0.0",
                            port=port,
                            playlist_url=url,
                        )
                    )
            except ValueError:
                errors["base"] = "invalid_address"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("host"): str,
                    vol.Required("port", default=18877): vol.All(
                        vol.Coerce(int), vol.Range(min=1024, max=65535)
                    ),
                    vol.Optional("playlist_url"): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            rt = getattr(self.config_entry, "runtime_data", None)
            if rt and not rt.closed:
                rt.engine.settings.update(user_input)
                rt.refresh()
            return self.async_create_entry(title="", data=user_input)
        cfg = {**DEFAULTS, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required("enabled", default=cfg["enabled"]): bool,
                    vol.Required("video_ms", default=cfg["video_ms"]): delay,
                    vol.Required("trigger_ms", default=cfg["trigger_ms"]): delay,
                }
            ),
        )

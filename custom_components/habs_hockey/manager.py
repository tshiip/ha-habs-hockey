"""Admin-only playlist manager. No source credentials in responses."""

from pathlib import Path
from .output import make_alias, origin
from aiohttp import web
from homeassistant.components.http import (
    HomeAssistantView,
    KEY_HASS_USER,
    StaticPathConfig,
)
from homeassistant.components import panel_custom


class PlaylistView(HomeAssistantView):
    url = "/api/habs_hockey/playlist"
    name = "api:habs_hockey:playlist"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    async def post(self, request):
        if not request[KEY_HASS_USER].is_admin:
            raise web.HTTPForbidden
        entry = next(iter(self.hass.config_entries.async_entries("habs_hockey")), None)
        rt = getattr(entry, "runtime_data", None)
        if not rt or rt.closed:
            raise web.HTTPServiceUnavailable
        try:
            data = await request.json()
            if data.get("action") in ("output", "set_output"):
                engine = rt.engine
                if data["action"] == "set_output":
                    try:
                        new = make_alias(data["path"], engine.base)
                    except (ValueError, KeyError):
                        return self.json(
                            {"message": "Invalid output path."}, status_code=400
                        )
                    if (new and new[0]) != (
                        engine.output_alias and engine.output_alias[0]
                    ):
                        self.hass.config_entries.async_update_entry(
                            entry, data={**entry.data, "output_alias": new}
                        )
                        engine.output_alias = new
                return self.json(
                    {
                        "origin": origin(engine.base),
                        "path": engine.output_alias[0] if engine.output_alias else "",
                    }
                )
            catalog = rt.engine.catalog
            fn = catalog.apply if data.get("action") == "save" else catalog.inspect
            return await self.hass.async_add_executor_job(lambda: self.json(fn(data)))
        except Exception:
            return self.json(
                {
                    "message": "Could not load or save this playlist. Check the source or reload the preview."
                },
                status_code=400,
            )


async def register(hass):
    hass.http.register_view(PlaylistView(hass))
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                "/habs_hockey/manager.js",
                str(Path(__file__).with_name("manager.js")),
                False,
            )
        ]
    )
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="habs-playlists",
        webcomponent_name="habs-playlists",
        sidebar_title="Habs Playlists",
        sidebar_icon="mdi:playlist-edit",
        module_url="/habs_hockey/manager.js?v=1.2.0",
        require_admin=True,
        embed_iframe=False,
    )

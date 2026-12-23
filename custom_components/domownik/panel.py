"""Panel „👻 Duch” w menu bocznym i karta custom:duch-card (pliki z integracji, bez ręcznych zasobów)."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
URL = "/domownik_frontend"
WERSJA = "0.10.0"


async def async_zarejestruj(hass: HomeAssistant) -> None:
    if hass.data.get("domownik_panel"):
        return
    hass.data["domownik_panel"] = True
    try:
        from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415
        from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415
        from homeassistant.components import panel_custom  # noqa: PLC0415

        await hass.http.async_register_static_paths(
            [StaticPathConfig(URL, str(Path(__file__).parent / "frontend"), cache_headers=False)]
        )
        add_extra_js_url(hass, f"{URL}/duch-card.js?v={WERSJA}")
        await panel_custom.async_register_panel(
            hass, frontend_url_path="duch", webcomponent_name="duch-panel", sidebar_title="Duch",
            sidebar_icon="mdi:ghost", module_url=f"{URL}/duch-panel.js?v={WERSJA}", require_admin=False,
        )
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Domowy Duch: panel/karta nie zarejestrowane", exc_info=True)

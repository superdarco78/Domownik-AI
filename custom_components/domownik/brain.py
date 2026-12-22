"""Most do „mózgu” (dowolny agent rozmowy albo zadanie AI w HA) i zapis automatyzacji."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import conversation
from homeassistant.config import AUTOMATION_CONFIG_PATH
from homeassistant.core import Context, HomeAssistant
from homeassistant.util.file import write_utf8_file_atomic
from homeassistant.util.yaml import dump, load_yaml

_LOGGER = logging.getLogger(__name__)


async def async_think(
    hass: HomeAssistant,
    *,
    agent_id: str,
    ai_task_entity: str | None,
    instructions: str,
    text: str,
) -> str | None:
    """Niech mózg coś napisze BEZ wykonywania akcji. Zwraca tekst albo None."""
    try:
        if ai_task_entity:
            from homeassistant.components import ai_task  # noqa: PLC0415

            res = await ai_task.async_generate_data(
                hass,
                task_name="domownik",
                entity_id=ai_task_entity,
                instructions=f"{instructions}\n\n{text}",
            )
            return str(res.data).strip() or None
        res = await conversation.async_converse(
            hass,
            text=text,
            conversation_id=None,
            context=Context(),
            language=hass.config.language,
            agent_id=agent_id,
            extra_system_prompt=instructions
            + "\nNIE używaj żadnych narzędzi i niczego nie przełączaj.",
        )
        speech = res.response.speech.get("plain", {}).get("speech", "")
        return speech.strip() or None
    except Exception:  # noqa: BLE001 – mózg może być chwilowo niedostępny
        _LOGGER.warning("Domownik: mózg AI nie odpowiedział", exc_info=True)
        return None


def _read(path: str) -> list:
    try:
        data = load_yaml(path)
    except FileNotFoundError:
        return []
    return data if isinstance(data, list) else []


def _write(path: str, data: list) -> None:
    write_utf8_file_atomic(path, dump(data))


async def async_save_automation(hass: HomeAssistant, cfg: dict[str, Any]) -> None:
    """Zapis tak samo jak edytor automatyzacji w Ustawieniach HA."""
    from homeassistant.components.automation.config import (  # noqa: PLC0415
        async_validate_config_item,
    )

    await async_validate_config_item(hass, cfg["id"], dict(cfg))
    path = hass.config.path(AUTOMATION_CONFIG_PATH)
    current = await hass.async_add_executor_job(_read, path)
    current = [a for a in current if a.get("id") != cfg["id"]] + [cfg]
    await hass.async_add_executor_job(_write, path, current)
    await hass.services.async_call("automation", "reload", {"id": cfg["id"]}, blocking=True)

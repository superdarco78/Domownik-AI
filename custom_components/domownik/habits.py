"""Nauka nawyków – lokalnie, statystyką, bez AI i bez kosztów.

Raz na noc Domownik przegląda historię HA z ostatnich 14 dni i szuka rzeczy,
które ktoś robi ręcznie prawie codziennie o tej samej porze
(np. „rolety w sypialni w dół ok. 22:30”). Z takich nawyków robi propozycje.
Liczy w osobnym wątku i tylko dla ograniczonej liczby urządzeń, żeby nie
obciążać serwera.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
import hashlib
import logging
from statistics import median
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    HABIT_DAYS,
    HABIT_DOMAINS,
    HABIT_MAX_ENTITIES,
    HABIT_MIN_DAYS,
    HABIT_WINDOW_MIN,
)

_LOGGER = logging.getLogger(__name__)

TARGETS = {
    "light": {"on": "light.turn_on", "off": "light.turn_off"},
    "switch": {"on": "switch.turn_on", "off": "switch.turn_off"},
    "fan": {"on": "fan.turn_on", "off": "fan.turn_off"},
    "cover": {"open": "cover.open_cover", "closed": "cover.close_cover"},
}
VERB = {"on": "włącz", "off": "wyłącz", "open": "podnieś", "closed": "opuść"}
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def find_habits(changes: dict[str, list[tuple[str, Any]]], days: int) -> list[dict]:
    """Czysta funkcja (łatwa do testów).

    changes: entity_id -> lista (nowy_stan, czas_lokalny) zmian stanu.
    """
    found: list[dict] = []
    for entity_id, events in changes.items():
        domain = entity_id.split(".")[0]
        for target in TARGETS.get(domain, {}):
            times = [t for s, t in events if s == target]
            if len(times) < HABIT_MIN_DAYS:
                continue
            mins = sorted(((t.hour * 60 + t.minute), t) for t in times)
            best: list = []
            j = 0
            for i in range(len(mins)):
                while mins[i][0] - mins[j][0] > HABIT_WINDOW_MIN:
                    j += 1
                window = mins[j : i + 1]
                if len({t.date() for _, t in window}) > len({t.date() for _, t in best}):
                    best = window
            dates = {t.date() for _, t in best}
            if len(dates) < HABIT_MIN_DAYS:
                continue
            weekdays = sorted({d.weekday() for d in dates})
            only_work = weekdays and max(weekdays) <= 4 and len(dates) >= HABIT_MIN_DAYS
            possible = days * (5 / 7) if only_work else days
            score = min(1.0, len(dates) / max(1.0, possible))
            if score < 0.5:
                continue
            m = int(median(x for x, _ in best))
            # zaokrąglenie do 5 minut – ładniej brzmi i wygląda
            m = int(round(m / 5) * 5) % (24 * 60)
            at = f"{m // 60:02d}:{m % 60:02d}"
            pid = hashlib.sha1(f"{entity_id}|{target}|{at}|{only_work}".encode()).hexdigest()[:10]
            found.append(
                {
                    "id": pid,
                    "entity_id": entity_id,
                    "target": target,
                    "service": TARGETS[domain][target],
                    "at": at,
                    "workdays": bool(only_work),
                    "days": len(dates),
                    "of": round(possible),
                    "score": round(score, 2),
                }
            )
    found.sort(key=lambda h: -h["score"])
    return found


def _collect(hass: HomeAssistant, entity_ids: list[str]) -> dict[str, list[tuple[str, Any]]]:
    """Działa w wątku recordera (executor)."""
    from homeassistant.components.recorder import history  # noqa: PLC0415

    end = dt_util.utcnow()
    start = end - timedelta(days=HABIT_DAYS)
    states = history.get_significant_states(
        hass,
        start,
        end,
        entity_ids,
        include_start_time_state=False,
        significant_changes_only=True,
        no_attributes=True,
    )
    out: dict[str, list[tuple[str, Any]]] = defaultdict(list)
    for entity_id, rows in states.items():
        prev = None
        for st in rows:
            if st.state != prev and st.state not in ("unavailable", "unknown"):
                out[entity_id].append((st.state, dt_util.as_local(st.last_changed)))
            prev = st.state
    return out


async def async_analyze(hass: HomeAssistant) -> list[dict]:
    if "recorder" not in hass.config.components:
        return []
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415

    entity_ids = [
        s.entity_id
        for d in HABIT_DOMAINS
        for s in hass.states.async_all(d)
        if s.state not in ("unavailable", "unknown")
    ][:HABIT_MAX_ENTITIES]
    if not entity_ids:
        return []
    changes = await get_instance(hass).async_add_executor_job(_collect, hass, entity_ids)
    habits = find_habits(changes, HABIT_DAYS)
    _LOGGER.debug("Domownik: znalezione nawyki: %s", habits)
    return habits


def habit_title(hass: HomeAssistant, h: dict) -> str:
    st = hass.states.get(h["entity_id"])
    name = st.attributes.get("friendly_name", h["entity_id"]) if st else h["entity_id"]
    when = " w dni robocze" if h["workdays"] else ""
    return f"{VERB[h['target']].capitalize()}: {name} o {h['at']}{when}"


def automation_config(hass: HomeAssistant, h: dict, assistant: str) -> dict:
    """Automatyzacja widoczna i edytowalna w Ustawienia → Automatyzacje."""
    cfg: dict[str, Any] = {
        "id": f"domownik_{h['id']}",
        "alias": f"🤖 {assistant}: {habit_title(hass, h)}",
        "description": (
            f"Utworzone przez {assistant} {dt_util.now():%d.%m.%Y} na podstawie nawyku "
            f"({h['days']} z ok. {h['of']} dni). Możesz ją dowolnie zmienić albo wyłączyć."
        ),
        "triggers": [{"trigger": "time", "at": f"{h['at']}:00"}],
        "conditions": [],
        "actions": [{"action": h["service"], "target": {"entity_id": h["entity_id"]}}],
        "mode": "single",
    }
    if h["workdays"]:
        cfg["conditions"].append({"condition": "time", "weekday": WEEKDAYS[:5]})
    return cfg

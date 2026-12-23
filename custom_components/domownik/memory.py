"""Pamięć Domownika – piętrowa, jak u robotów-towarzyszy.

1. Zdarzenia (epizody): każda rozmowa i każda ważna rzecz, z datą.
2. Podsumowania dni: co noc Domownik streszcza dzień jednym-dwoma zdaniami.
3. Fakty o ludziach i domu: trwałe wnioski („Darek lubi 22°C wieczorem”).
4. Obraz siebie: jak się czuje, co go ostatnio zajmuje – żeby był spójny.

Do rozmowy trafia tylko to, co świeże, ważne i pasujące do tematu.
Wszystko leży lokalnie w .storage/domownik.pamiec (nic nie wychodzi z domu).
"""

from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any
import uuid

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STORAGE_VERSION

HOUSE = "_dom"
MAX_EPISODES = 400
MAX_FACTS = 120
MAX_DAYS = 30

_WORD = re.compile(r"[\wąćęłńóśźż]{4,}", re.IGNORECASE)


def _words(text: str) -> set[str]:
    # Prosty „rdzeń”: pierwsze 5 liter wystarczy, by „lodówce” trafiło w „lodówka”.
    return {w.lower()[:5] for w in _WORD.findall(text or "")}


def ago(when: datetime, now: datetime) -> str:
    """Czas po ludzku: „przed chwilą”, „3 godziny temu”, „wczoraj”, „5 dni temu”."""
    delta = now - when
    if delta < timedelta(minutes=2):
        return "przed chwilą"
    if delta < timedelta(hours=1):
        return f"{int(delta.total_seconds() // 60)} min temu"
    if delta < timedelta(hours=20):
        return f"{int(delta.total_seconds() // 3600)} godz. temu"
    days = (now.date() - when.date()).days
    if days <= 1:
        return "wczoraj"
    return f"{days} dni temu"


class Memory:
    """Pamięć zapisywana w HA Store."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.pamiec.{entry_id}"
        )
        self.data: dict[str, Any] = {
            "facts": [],
            "episodes": [],
            "days": [],
            "self": {"mood": "", "note": ""},
            "last_seen": {},
            "proposals": {},
            "cooldowns": {},
        }

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self.data.update(stored)

    def save(self) -> None:
        self._store.async_delay_save(lambda: self.data, 5)

    # ---------- fakty ----------
    def add_fact(self, text: str, person: str | None = None, importance: int = 3) -> dict:
        text = text.strip().rstrip(".")
        for fact in self.data["facts"]:
            if fact["text"].lower() == text.lower() and fact["who"] == (person or HOUSE):
                return fact
        fact = {
            "id": uuid.uuid4().hex[:8],
            "who": person or HOUSE,
            "text": text,
            "imp": max(1, min(5, importance)),
            "at": dt_util.utcnow().isoformat(),
        }
        self.data["facts"].append(fact)
        if len(self.data["facts"]) > MAX_FACTS:
            self.data["facts"].sort(key=lambda f: (f["imp"], f["at"]))
            self.data["facts"] = self.data["facts"][-MAX_FACTS:]
        self.save()
        return fact

    def forget(self, phrase: str) -> int:
        """Nie kasuje na zawsze: wspomnienie idzie do „wyłączonych” (można przywrócić)."""
        words = _words(phrase)
        zostaja, wylaczone = [], self.data.setdefault("facts_off", [])
        for f in self.data["facts"]:
            (wylaczone if words and words <= _words(f["text"]) else zostaja).append(f)
        n = len(self.data["facts"]) - len(zostaja)
        self.data["facts"] = zostaja
        del wylaczone[:-100]
        self.save()
        return n

    def restore(self, phrase: str) -> int:
        words = _words(phrase)
        off = self.data.setdefault("facts_off", [])
        wroc = [f for f in off if words and words & _words(f["text"])]
        for f in wroc:
            off.remove(f)
            self.data["facts"].append(f)
        self.save()
        return len(wroc)

    # ---------- zdarzenia ----------
    def add_episode(self, person: str | None, said: str, answer: str, conv: str | None = None) -> None:
        self.data["episodes"].append(
            {
                "conv": conv,
                "who": person or "ktoś",
                "said": said[:300],
                "answer": answer[:300],
                "at": dt_util.utcnow().isoformat(),
            }
        )
        self.data["episodes"] = self.data["episodes"][-MAX_EPISODES:]
        if person:
            self.data["last_seen"][person] = dt_util.utcnow().isoformat()
        self.save()

    def episodes_of_day(self, day: datetime) -> list[dict]:
        local = day.date()
        return [
            e
            for e in self.data["episodes"]
            if dt_util.as_local(dt_util.parse_datetime(e["at"])).date() == local
        ]

    def add_day_summary(self, day: str, text: str) -> None:
        self.data["days"] = [d for d in self.data["days"] if d["day"] != day]
        self.data["days"].append({"day": day, "text": text.strip()})
        self.data["days"] = self.data["days"][-MAX_DAYS:]
        self.save()

    def set_self(self, mood: str, note: str) -> None:
        self.data["self"] = {"mood": mood.strip(), "note": note.strip()}
        self.save()

    # ---------- składanie pamięci do rozmowy ----------
    def recall(self, person: str | None, query: str, conv: str | None = None) -> tuple[str, str]:
        """Zwraca (fakty+dni+ja, historia rozmów) dopasowane do tej chwili."""
        now = dt_util.utcnow()
        lines: list[str] = []

        facts = [f for f in self.data["facts"] if f["who"] in (person, HOUSE)]
        facts.sort(key=lambda f: (-f["imp"], f["at"]))
        others = [f for f in self.data["facts"] if f["who"] not in (person, HOUSE)]
        for fact in facts[:25]:
            who = "dom" if fact["who"] == HOUSE else fact["who"]
            lines.append(f"- ({who}) {fact['text']}")
        q = _words(query)
        for fact in others:
            if q & _words(fact["text"]):
                lines.append(f"- ({fact['who']}) {fact['text']}")

        for day in self.data["days"][-3:]:
            lines.append(f"- dzień {day['day']}: {day['text']}")

        me = self.data.get("self") or {}
        if me.get("mood") or me.get("note"):
            lines.append(f"- ty sam: nastrój {me.get('mood','')}; {me.get('note','')}".strip())

        if person and (seen := self.data["last_seen"].get(person)):
            lines.append(f"- ostatnio rozmawialiście {ago(dt_util.parse_datetime(seen), now)}")

        hist: list[str] = []
        recent_cut = now - timedelta(days=3)
        # bieżącą rozmowę mózg ma w swojej historii – tu tylko INNE, wcześniejsze rozmowy
        mine = [e for e in self.data["episodes"] if e["who"] == (person or "ktoś") and (not conv or e.get("conv") != conv)]
        recent = [e for e in mine if dt_util.parse_datetime(e["at"]) > recent_cut][-6:]
        older_hits = [
            e
            for e in mine
            if dt_util.parse_datetime(e["at"]) <= recent_cut and q & _words(e["said"])
        ][-3:]
        for e in older_hits + recent:
            when = ago(dt_util.parse_datetime(e["at"]), now)
            hist.append(f"- {when}: „{e['said']}” → „{e['answer']}”")

        return "\n".join(lines), "\n".join(hist)

    # ---------- propozycje i przerwy ----------
    def cooldown_ok(self, key: str, hours: float) -> bool:
        last = self.data["cooldowns"].get(key)
        if last and dt_util.utcnow() - dt_util.parse_datetime(last) < timedelta(hours=hours):
            return False
        self.data["cooldowns"][key] = dt_util.utcnow().isoformat()
        self.save()
        return True

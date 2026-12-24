"""Domownik AI – własny silnik osobowości, pamięci i nauki nawyków dla Home Assistant.

Warstwy (jak u robotów-towarzyszy):
- Mózg: dowolny agent rozmowy w HA (Claude, Gemini, OpenAI, Ollama…) – podmienialny.
- Dusza (ten kod): charakter, piętrowa pamięć, obraz domu, czas, nastrój.
- Nauka: co noc podsumowanie dnia i wnioski o ludziach + nawyki ze statystyki.
- Sam z siebie: co kilka minut rozgląda się i zagaduje, gdy warto.
- Ręce: narzędzia Home Assistant (to, co mózg ma włączone w Assist).
"""

from __future__ import annotations

from functools import partial

from datetime import timedelta
import logging
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.util import dt as dt_util

from . import habits
from .brain import async_save_automation, async_think
from .const import (
    ACTION_PREFIX,
    AUTONOMY_LIGHTS,
    CONF_AGENT,
    DEFAULTS,
    DOMAIN,
    PROACTIVE_COOLDOWN_H,
    PROACTIVE_INTERVAL_MIN,
    SIGNAL_UPDATED,
)
from .memory import Memory
from .persona import build_task_prompt
from .dusza import Dusza
from .proactive import anyone_home, find_events, find_more_events, in_quiet_hours, someone_busy

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.CONVERSATION, Platform.SENSOR, Platform.STT, Platform.TTS, Platform.SWITCH,
             Platform.SELECT, Platform.NUMBER, Platform.BUTTON, Platform.TODO]
CONF_AI_TASK = "ai_task_entity"
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _hour(t: str) -> float:
    p = dt_util.parse_time(t)
    return p.hour + p.minute / 60 if p else 0.0


class Engine:
    """Jeden Domownik (jeden wpis integracji)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.memory = Memory(hass, entry.entry_id)
        o = self.options
        self.dusza = Dusza(persona=o.get("persona", "kumpel"))
        self._dzien = None
        self._poranek = None
        self.ostatnia_mowa: tuple[str, float] | None = None   # (rodzaj, kiedy) – do nauki z reakcji
        self._log_od = 0.0
        self._unsubs: list = []

    @property
    def options(self) -> dict[str, Any]:
        # ustawienia z przełączników urządzenia (bez przeładowania integracji)
        # Wspólne przełączniki są tylko przy głównym Duchu – ich ustawienia obowiązują wszystkie Duchy.
        glowne: dict[str, Any] = {}
        try:
            from .rece import _engine  # noqa: PLC0415

            g = _engine(self.hass)
            if g is not None and g is not self:
                from .switch import OPCJE  # noqa: PLC0415

                wsp = {o[0] for o in OPCJE} | {"nabu_odpowiedz", "nabu_glos_noc"}
                glowne = {k: v for k, v in g.memory.data.get("ustawienia", {}).items() if k in wsp}
        except Exception:  # noqa: BLE001
            pass
        return {**DEFAULTS, **self.entry.data, **self.entry.options, **self.memory.data.get("ustawienia", {}), **glowne}

    def ustaw(self, klucz: str, wartosc) -> None:
        self.memory.data.setdefault("ustawienia", {})[klucz] = wartosc
        self.memory.save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    async def _pokaz_nowosci(self) -> None:
        """Raz po każdej aktualizacji: „Nowości w tej wersji” w panelu powiadomień (tylko główny Duch)."""
        try:
            from .const import NOWOSCI  # noqa: PLC0415
            from .panel import WERSJA  # noqa: PLC0415
            from .rece import _engine  # noqa: PLC0415

            if _engine(self.hass) is not self or self.memory.data.get("wersja_widziana") == WERSJA:
                return
            self.memory.data["wersja_widziana"] = WERSJA
            self.memory.save()
            if lista := NOWOSCI.get(WERSJA):
                await self.hass.services.async_call("persistent_notification", "create", {
                    "title": f"👻 Domowy Duch {WERSJA} – nowości",
                    "message": "\n".join(f"- {x}" for x in lista), "notification_id": f"{DOMAIN}_nowosci"})
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Nowości pominięte", exc_info=True)

    # ---------- start / stop ----------
    async def async_start(self) -> None:
        await self.memory.async_load()
        from homeassistant.helpers.start import async_at_started  # noqa: PLC0415

        async def _po_starcie(_hass) -> None:  # gdy HA wstanie – wszystkie wpisy Ducha są już załadowane
            await self._pokaz_nowosci()

        async_at_started(self.hass, _po_starcie)
        self.dusza.wczytaj(self.memory.data.get("dusza"))
        self._unsubs.append(
            async_track_time_change(self.hass, self._nightly, hour=3, minute=10, second=0)
        )
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._look_around, timedelta(minutes=PROACTIVE_INTERVAL_MIN)
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen("mobile_app_notification_action", self._on_action)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._straznik, timedelta(minutes=30))
        )
        try:
            from . import dom_wie  # noqa: PLC0415

            if not self.hass.data.get(f"{DOMAIN}_dom_wie_start"):
                self.hass.data[f"{DOMAIN}_dom_wie_start"] = True
                self._unsubs.extend(dom_wie.async_start(self.hass))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: dom_wie", exc_info=True)
        try:
            from . import nauka_sluchu  # noqa: PLC0415

            if not self.hass.data.get(f"{DOMAIN}_cofniecia"):
                self.hass.data[f"{DOMAIN}_cofniecia"] = True
                nauka_sluchu.sledz_cofniecia(self.hass)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: śledzenie cofnięć", exc_info=True)
        from . import czujnosc  # noqa: PLC0415

        self._unsubs.append(
            async_track_time_interval(self.hass, partial(czujnosc.sprawdz_spokoj, self.hass), timedelta(hours=1))
        )
        import time  # noqa: PLC0415

        self._log_od = time.time() + 600  # 10 min po starcie: błędy rozruchu pomijamy

    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()

    # ---------- mówienie ----------
    async def say(self, facts: str, fallback: str) -> str:
        o = self.options
        text = await async_think(
            self.hass,
            agent_id=o[CONF_AGENT],
            ai_task_entity=o.get(CONF_AI_TASK) or None,
            instructions=build_task_prompt(
                name=o["name"], persona=o["persona"], persona_custom=o["persona_custom"], humor=o["humor"]
            ),
            text=facts,
        )
        return text or fallback

    def feedback(self, reakcja: str) -> bool:
        """Domownik dostał reakcję na ostatnią rzecz, którą sam powiedział (do 45 min)."""
        import time  # noqa: PLC0415

        if not self.ostatnia_mowa or time.time() - self.ostatnia_mowa[1] > 2700:
            return False
        self.dusza.reakcja(self.ostatnia_mowa[0], "mow", reakcja)
        self.memory.data["dusza"] = self.dusza.stan()
        self.memory.save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        return True

    async def deliver(self, message: str, tag: str, actions: list[dict] | None = None, speak: bool = True,
                      pilne: bool = False) -> None:
        o = self.options
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {"title": f"🤖 {o['name']}", "message": message, "notification_id": f"{DOMAIN}_{tag}"},
        )
        from . import noc  # noqa: PLC0415

        godziny = in_quiet_hours(o["quiet_start"], o["quiet_end"])
        quiet = (noc.cicho_teraz(self.hass, godziny) if o.get("noc_z_sytuacji", True) else godziny) and not pilne
        if (svc := o.get("notify_service")) and not (quiet and o.get("noc_tylko_panel", True)):
            data: dict[str, Any] = {"tag": f"{DOMAIN}_{tag}"}
            if actions:
                data["actions"] = actions
            await self.hass.services.async_call(
                "notify", svc.removeprefix("notify."), {"title": o["name"], "message": message, "data": data}
            )
        if o.get("nabu_pierscien", True):
            try:
                from . import nabu  # noqa: PLC0415

                # cichy znak: pierścień Nabu mignie na niebiesko – „Duch ma coś dla Ciebie” (szczegóły w telefonie/panelu)
                nabu.pokaz(self.hass, (0, 154, 199), 100, wszystkie=True)
            except Exception:  # noqa: BLE001
                pass
        if actions and not quiet and o.get("nabu_pytania", True):
            tak = next((a["action"] for a in actions if "_TAK_" in a.get("action", "")), None)
            nie = next((a["action"] for a in actions if "_NIE_" in a.get("action", "")), None)
            if tak:
                from . import nabu  # noqa: PLC0415

                self.hass.async_create_task(nabu.zapytaj(self.hass, message, tak, nie))
                if any((st := self.hass.states.get(g["satelita"])) and st.state == "idle" for g in nabu.znajdz(self.hass).values()):
                    speak = False  # Nabu samo zapyta – bez drugiego czytania tego samego
        if speak and not quiet and o.get("tts_entity") and o.get("media_player"):
            przyciszone = await self._przycisz(o["media_player"])
            await self.hass.services.async_call(
                "tts",
                "speak",
                {"entity_id": o["tts_entity"], "media_player_entity_id": o["media_player"], "message": message},
            )
            if przyciszone:
                import asyncio  # noqa: PLC0415

                async def _przywroc() -> None:
                    await asyncio.sleep(len(message) / 13 + 3)
                    for eid, vol_ in przyciszone.items():
                        await self.hass.services.async_call("media_player", "volume_set",
                                                            {"entity_id": eid, "volume_level": vol_})

                self.hass.async_create_task(_przywroc())

    async def _przycisz(self, glosnik: str) -> dict[str, float]:
        """Gdy Duch mówi, ścisza muzykę/TV grające w tym samym pokoju, potem przywraca (pomysł: The Concierge)."""
        from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: PLC0415

        if not self.options.get("przyciszanie", True):
            return {}
        ent, dev = er.async_get(self.hass), dr.async_get(self.hass)

        def pokoj(eid):
            e = ent.async_get(eid)
            if not e:
                return None
            return e.area_id or (dev.async_get(e.device_id).area_id if e.device_id and dev.async_get(e.device_id) else None)

        cel = pokoj(glosnik)
        if not cel:
            return {}
        out = {}
        for st in self.hass.states.async_all("media_player"):
            v = st.attributes.get("volume_level")
            if st.entity_id == glosnik or st.state != "playing" or v is None or pokoj(st.entity_id) != cel:
                continue
            out[st.entity_id] = v
            await self.hass.services.async_call("media_player", "volume_set",
                                                {"entity_id": st.entity_id, "volume_level": round(v * 0.35, 2)})
        return out

    # ---------- sam z siebie ----------
    async def _look_around(self, _now=None) -> None:
        """Silnik Dusza: każde zdarzenie ocenia i sam decyduje – milczy, robi, mówi czy pyta."""
        o = self.options
        if not o.get("proactive"):
            return
        a, b = o["quiet_start"], o["quiet_end"]
        self.dusza.cisza = (_hour(a), _hour(b))
        today = dt_util.now().date()
        if self._dzien != today:
            self._dzien = today
            self.dusza.nowy_dzien()
        home, busy = anyone_home(self.hass), someone_busy(self.hass)
        events = find_events(self.hass) + find_more_events(self.hass)
        now = dt_util.now()
        g = now.hour + now.minute / 60
        if home and o.get("powitanie_rano", True) and self._poranek != today and _hour(b) <= g < 11:
            self._poranek = today
            from .dusza import Zdarzenie  # noqa: PLC0415
            from .context import house_snapshot  # noqa: PLC0415
            from .noc import na_powitanie  # noqa: PLC0415

            noc_wzmianka = na_powitanie(self.hass)

            events.insert(0, ("poranek", Zdarzenie(g, "poranek", {"co": "pierwsze spotkanie dnia – przywitaj się, powiedz 1 ciekawą rzecz na dziś", "dom": house_snapshot(self.hass)[:400], "noc": noc_wzmianka}), []))
        from .rzeczy import spokoj_teraz  # noqa: PLC0415

        spokoj = spokoj_teraz(self.hass)
        for key, zdarzenie, encje in events:
            if spokoj and zdarzenie.rodzaj not in ("alarm_czujnik", "dym", "zalanie"):
                continue  # „daj mi spokój” – tylko pilne
            # alarm czujnika (dym, gaz, zalanie) powtarza się co 15 min, dopóki trwa
            if not self.memory.cooldown_ok(key, 0.25 if zdarzenie.rodzaj == "alarm_czujnik" else
                                         {1: 8, 2: 5, 3: PROACTIVE_COOLDOWN_H, 4: 2, 5: 1}.get(int(o.get("gadatliwosc", 3)), PROACTIVE_COOLDOWN_H)):
                continue
            zam = self.dusza.przezyj(zdarzenie, ktos_w_domu=home, ktos_zajety=busy)
            self._log(key, zam)
            if zam.tryb in ("zrob", "zrob_i_powiedz") and encje:
                await self.hass.services.async_call("light", "turn_off", {"entity_id": encje}, blocking=True)
            if zam.tryb in ("milcz", "zrob"):
                continue
            facts = (
                f"DECYZJA SILNIKA: {zam.tryb} ({zam.powod}). TON: {zam.ton}. "
                f"NASTRÓJ: {self.dusza.opis_nastroju()}.\n"
                "FAKTY: " + "; ".join(zam.tresc)
                + ("\nZROBIONE: " + ", ".join(zam.akcje) if zam.tryb == "zrob_i_powiedz" else "")
                + ("\nZaproponuj i zapytaj o zgodę, nic nie rób." if zam.tryb in ("zaproponuj", "zapytaj", "powiadom_telefon") else "")
            )
            msg = await self.say(facts, "; ".join(zam.tresc))
            import time  # noqa: PLC0415

            self.ostatnia_mowa = (zdarzenie.rodzaj, time.time())
            await self.deliver(
                msg,
                tag=key.replace(":", "_").replace(".", "_"),
                actions=[
                    {"action": f"{ACTION_PREFIX}DZIEKI_x", "title": "👍 Dzięki"},
                    {"action": f"{ACTION_PREFIX}CICHO_x", "title": "🔕 Nie zawracaj głowy"},
                ],
                speak=home,
                pilne=zdarzenie.rodzaj in ("alarm_czujnik", "dym", "zalanie"),
            )
            break  # najwyżej jedna wypowiedź na raz
        self.memory.data["dusza"] = self.dusza.stan()

    # ---------- strażnik: logi i zdrowie domu ----------
    async def _straznik(self, _now=None) -> None:
        """Co 30 min: nowe powtarzające się błędy i padnięte integracje → jedna wiadomość na telefon."""
        import time  # noqa: PLC0415

        from .rece import bledy_z_logow, zdrowie_domu  # noqa: PLC0415

        if not self.options.get("straznik", True) or time.time() < self._log_od:
            return
        znane = self.memory.data.setdefault("straznik", {})
        dzis = dt_util.now().strftime("%Y-%m-%d")
        nowe = []
        for b in bledy_z_logow(self.hass, od_ts=self._log_od):
            if b["poziom"] == "WARNING" or b["ile_razy"] < 3:
                continue
            klucz = f"log:{b['integracja']}"
            if znane.get(klucz) != dzis:
                znane[klucz] = dzis
                nowe.append(f"powtarzający się błąd w {b['integracja']} ({b['ile_razy']}×): {b['tresc'][:120]}")
        naprawione = []
        for z in zdrowie_domu(self.hass)["integracje_z_problemem"]:
            if z["stan"] == "loaded":
                continue
            klucz = f"int:{z['entry_id']}"
            if znane.get(klucz) != dzis:
                znane[klucz] = dzis
                # Obchód z autonaprawą: raz dziennie sam próbuje podnieść integrację (gdy serwer ma luz)
                if await self._sprobuj_podniesc(z["entry_id"]):
                    naprawione.append(z["integracja"])
                    continue
                nowe.append(f"integracja {z['integracja']} nie działa ({z['stan']}), ponowne uruchomienie nie pomogło")
        for sat in self.hass.states.async_all("assist_satellite"):
            if sat.state == "unavailable" and (dt_util.utcnow() - sat.last_changed).total_seconds() > 900:
                klucz = f"sat:{sat.entity_id}"
                if znane.get(klucz) != dzis:
                    znane[klucz] = dzis
                    nowe.append(f"głośnik {sat.name} nie odpowiada w sieci od {dt_util.as_local(sat.last_changed):%H:%M} "
                                "(pewnie prąd albo Wi-Fi – trzeba go odłączyć i podłączyć)")
        if naprawione:
            kron = self.memory.data.setdefault("obchod", [])
            kron.append({"kiedy": dt_util.now().strftime("%d.%m %H:%M"), "naprawione": naprawione})
            del kron[:-20]
            self.memory.save()
            from homeassistant.components import persistent_notification  # noqa: PLC0415

            persistent_notification.async_create(
                self.hass, "Sam uruchomiłem ponownie: " + ", ".join(naprawione) + ". Działa.",
                title="👻 Duch – obchód domu", notification_id="duch_obchod")
        if not nowe:
            return
        self.memory.save()
        msg = await self.say(
            "Pilnujesz Home Assistanta i znalazłeś problemy: " + "; ".join(nowe[:3])
            + ". Powiedz krótko po ludzku, co się dzieje, i zapytaj, czy masz to sprawdzić i naprawić "
            "(człowiek może powiedzieć Ci „napraw”). Bez kodów błędów.",
            "Znalazłem problem w Home Assistant: " + nowe[0] + ". Powiedz „napraw”, a zajrzę.",
        )
        await self.deliver(msg, tag="straznik", speak=False)

    async def _sprobuj_podniesc(self, entry_id: str) -> bool:
        """Przeładuj wpis integracji raz; True = wstał. Nie rusza Ducha, HA-MCP ani gdy serwer jest zajęty."""
        try:
            from .kronika import serwer_spokojny  # noqa: PLC0415

            e = self.hass.config_entries.async_get_entry(entry_id)
            if not e or e.domain in (DOMAIN, "ha_mcp_tools", "mcp_server") or not serwer_spokojny(self.hass):
                return False
            await self.hass.config_entries.async_reload(entry_id)
            return e.state.name == "LOADED"
        except Exception:  # noqa: BLE001
            return False

    def _log(self, key: str, zam) -> None:
        log = self.memory.data.setdefault("mysli", [])
        log.append({"kiedy": dt_util.now().strftime("%d.%m %H:%M"), "co": key, "decyzja": zam.tryb,
                    "pilnosc": round(zam.pilnosc, 2), "dlaczego": zam.powod, "ton": zam.ton})
        del log[:-20]
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    # ---------- noc: nauka ----------
    async def _nightly(self, _now=None) -> None:
        from .rece import _engine  # noqa: PLC0415
        from .kronika import poczekaj_na_spokoj  # noqa: PLC0415

        # nocna nauka tylko gdy serwer ma luz (NUC nie może wyć w nocy)
        if not await poczekaj_na_spokoj(self.hass, 40):
            _LOGGER.info("Duch: nocna nauka przełożona – serwer zajęty")
            return

        if _engine(self.hass) is self and self.options.get("samonaprawa", True):
            from . import noc  # noqa: PLC0415

            try:
                await noc.nocna_samonaprawa(self.hass)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("nocna samonaprawa", exc_info=True)
        await self.reflect()
        await self.analyze_habits(announce=True)

    async def reflect(self) -> None:
        day = dt_util.now() - timedelta(hours=4)
        eps = self.memory.episodes_of_day(day)
        from .rece import _engine, _store  # noqa: PLC0415

        glowny = _engine(self.hass) is self
        wpadki = list(_store(self.hass).get("wpadki", [])) if glowny else []
        if not eps and not wpadki:
            return
        log = "\n".join(f"- {e['who']}: „{e['said']}” → „{e['answer']}”" for e in eps[-60:])
        if wpadki:
            log += "\n\nWPADKI (tu powiedziałeś, że się nie da – wyciągnij lekcję):\n" + "\n".join(
                f"- „{w['prosba']}” → „{w['odpowiedz']}”" for w in wpadki[-15:]
            )
        o = self.options
        text = await async_think(
            self.hass,
            agent_id=o[CONF_AGENT],
            ai_task_entity=o.get(CONF_AI_TASK) or None,
            instructions=(
                f"Jesteś {o['name']}, domownik. Jest noc, przeglądasz dzisiejsze rozmowy i "
                "uczysz się. Odpowiedz DOKŁADNIE w tych liniach:\n"
                "DZIEŃ: <1–2 zdania, co się działo>\n"
                "NASTRÓJ: <jedno słowo, jak się czujesz po tym dniu>\n"
                "MYŚL: <krótka myśl na jutro>\n"
                "PAMIĘTNIK: <2–3 zdania wpisu do Twojego pamiętnika o tym dniu, z Twoim komentarzem i humorem, jak w "
                "prawdziwym pamiętniku>\n"
                "WĄTEK(<imię>): <niedokończona sprawa z rozmów, do której warto wrócić za kilka dni – jako krótkie "
                "pytanie, np. „czy auto już wróciło z warsztatu?”; 0–3 linie>\n"
                "ŻART: <z czego domownicy się dziś śmiali albo zabawny moment, jeśli był; 0–2 linie>\n"
                "FAKT(<imię albo dom>): <trwały wniosek o kimś, tylko pewny; 0–5 takich linii>\n"
                "LEKCJA: <kiedy> | <jak to zrobić następnym razem w Home Assistant: jakie narzędzie duch_*, "
                "jaka usługa, jaka encja> (0–5 linii, z rozmów i z wpadek; nigdy „nie da się”)"
            ),
            text="Dzisiejsze rozmowy:\n" + log,
        )
        if not text:
            return
        mood = note = ""
        from . import kronika  # noqa: PLC0415

        for line in text.splitlines():
            line = line.strip()
            if line.startswith("DZIEŃ:"):
                self.memory.add_day_summary(f"{day:%d.%m}", line[6:])
            elif line.startswith("NASTRÓJ:"):
                mood = line[8:]
            elif line.startswith("MYŚL:"):
                note = line[5:]
            elif line.startswith("PAMIĘTNIK:"):
                kronika.dopisz_pamietnik(self.hass, day.date(), line[10:])
            elif m := re.match(r"WĄTEK\((?P<who>[^)]*)\):\s*(?P<t>.+)", line):
                kronika.dopisz_watek(self.hass, m["who"], m["t"])
            elif line.startswith("ŻART:"):
                kronika.dopisz_zart(self.hass, line[5:])
            elif line.startswith("LEKCJA:") and "|" in line:
                kiedy, jak = (c.strip() for c in line[7:].split("|", 1))
                if kiedy and jak:
                    z = _store(self.hass).setdefault("umiejetnosci", [])
                    z.append({"kiedy": kiedy[:160], "jak": jak[:400], "typ": "sposob", "zrodlo": "refleksja",
                              "kiedy_zapisane": dt_util.now().isoformat(), "uzyte": 0})
                    del z[:-60]
            elif m := re.match(r"FAKT\((?P<who>[^)]+)\):\s*(?P<t>.+)", line):
                who = m["who"].strip()
                self.memory.add_fact(m["t"], None if who.lower() == "dom" else who, importance=3)
        if glowny and wpadki:
            _store(self.hass)["wpadki"] = []
        self.memory.save()
        if mood or note:
            self.memory.set_self(mood, note)
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    # ---------- nawyki ----------
    async def analyze_habits(self, announce: bool = False) -> int:
        found = await habits.async_analyze(self.hass)
        props = self.memory.data["proposals"]
        new = 0
        for h in found:
            if h["id"] not in props:
                props[h["id"]] = {**h, "status": "new", "title": habits.habit_title(self.hass, h)}
                new += 1
        self.memory.save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        if announce:
            await self._propose_one()
        return new

    async def _propose_one(self) -> None:
        o = self.options
        waiting = [p for p in self.memory.data["proposals"].values() if p["status"] in ("new", "later")]
        if not waiting:
            return
        p = max(waiting, key=lambda x: x["score"])
        if o["autonomy"] == AUTONOMY_LIGHTS and p["score"] >= 0.9 and p["entity_id"].split(".")[0] in ("light", "cover"):
            await self.accept(p["id"], announce=True)
            return
        facts = (
            f"Zauważyłeś nawyk: {p['title']} (było tak {p['days']} z ok. {p['of']} dni). "
            "Zapytaj, czy od teraz masz to robić sam. Odpowiedź: Tak / Nie."
        )
        msg = await self.say(facts, f"Zauważyłem nawyk: {p['title']}. Mam to robić sam?")
        p["status"] = "asked"
        self.memory.save()
        await self.deliver(
            msg,
            tag=f"p_{p['id']}",
            actions=[
                {"action": f"{ACTION_PREFIX}TAK_{p['id']}", "title": "Tak, rób to"},
                {"action": f"{ACTION_PREFIX}NIE_{p['id']}", "title": "Nie"},
            ],
            speak=False,
        )

    async def accept(self, pid: str, announce: bool = False) -> bool:
        p = self.memory.data["proposals"].get(pid)
        if not p:
            return False
        await async_save_automation(self.hass, habits.automation_config(self.hass, p, self.options["name"]))
        p["status"] = "yes"
        self.memory.save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        if announce:
            msg = await self.say(
                f"Właśnie dodałeś automatyzację: {p['title']}. Powiedz krótko, że od dziś robisz to sam "
                "i że można to wyłączyć w Ustawieniach.",
                f"Zrobione: {p['title']}.",
            )
            await self.deliver(msg, tag=f"p_{pid}", speak=False)
        return True

    def reject(self, pid: str) -> bool:
        p = self.memory.data["proposals"].get(pid)
        if not p:
            return False
        p["status"] = "no"
        self.memory.save()
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        return True

    async def _on_action(self, event: Event) -> None:
        action = str(event.data.get("action", ""))
        if not action.startswith(ACTION_PREFIX):
            return
        kind, _, pid = action[len(ACTION_PREFIX):].partition("_")
        if kind == "TAK":
            await self.accept(pid, announce=True)
        elif kind == "NIE":
            self.reject(pid)
        elif kind == "DZIEKI":
            self.feedback("dzieki")
        elif kind == "CICHO":
            self.feedback("nie_zawracaj")


def _engines(hass: HomeAssistant) -> list[Engine]:
    return list(hass.data.get(DOMAIN, {}).values())


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    engine = Engine(hass, entry)
    await engine.async_start()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = engine
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    _register_services(hass)
    from . import internet  # noqa: PLC0415

    await internet.async_setup(hass)
    from .rece import async_register  # noqa: PLC0415

    async_register(hass)
    from .panel import async_zarejestruj  # noqa: PLC0415

    await async_zarejestruj(hass)
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id).stop()
        if not hass.data[DOMAIN]:
            from .rece import async_unregister  # noqa: PLC0415

            async_unregister(hass)
    return ok


@callback
def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, "analizuj_nawyki"):
        return

    async def analyze(call: ServiceCall) -> dict:
        total = 0
        for e in _engines(hass):
            total += await e.analyze_habits(announce=call.data.get("zapytaj", False))
        return {"nowe_propozycje": total}

    async def accept(call: ServiceCall) -> None:
        for e in _engines(hass):
            await e.accept(call.data["id"], announce=False)

    async def reject(call: ServiceCall) -> None:
        for e in _engines(hass):
            e.reject(call.data["id"])

    async def remember(call: ServiceCall) -> None:
        for e in _engines(hass):
            e.memory.add_fact(call.data["fakt"], call.data.get("osoba"), call.data.get("waga", 3))
            async_dispatcher_send(hass, SIGNAL_UPDATED)

    async def forget(call: ServiceCall) -> None:
        for e in _engines(hass):
            e.memory.forget(call.data["fakt"])
            async_dispatcher_send(hass, SIGNAL_UPDATED)

    async def reflect(call: ServiceCall) -> None:
        for e in _engines(hass):
            await e.reflect()

    async def talk(call: ServiceCall) -> None:
        for e in _engines(hass):
            msg = await e.say(call.data["o_czym"], call.data["o_czym"])
            await e.deliver(msg, tag="powiedz")

    from homeassistant.core import SupportsResponse  # noqa: PLC0415

    hass.services.async_register(
        DOMAIN, "analizuj_nawyki", analyze, vol.Schema({vol.Optional("zapytaj", default=False): cv.boolean}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, "przyjmij_propozycje", accept, vol.Schema({vol.Required("id"): cv.string}))
    hass.services.async_register(DOMAIN, "odrzuc_propozycje", reject, vol.Schema({vol.Required("id"): cv.string}))
    hass.services.async_register(
        DOMAIN,
        "zapamietaj",
        remember,
        vol.Schema(
            {
                vol.Required("fakt"): cv.string,
                vol.Optional("osoba"): cv.string,
                vol.Optional("waga", default=3): vol.All(vol.Coerce(int), vol.Range(1, 5)),
            }
        ),
    )
    hass.services.async_register(DOMAIN, "zapomnij", forget, vol.Schema({vol.Required("fakt"): cv.string}))
    hass.services.async_register(DOMAIN, "podsumuj_dzien", reflect)
    hass.services.async_register(DOMAIN, "zagadaj", talk, vol.Schema({vol.Required("o_czym"): cv.string}))

    async def dziennik(call: ServiceCall) -> dict:
        """Ostatnie polecenia głosowe z oceną – do szukania, co się sypie."""
        from .rece import _store  # noqa: PLC0415

        st = _store(hass)
        d = st.get("dziennik_polecen", []) + [w for w in st.get("dziennik", []) if "powiedzial" in w]
        ile = call.data.get("ile", 30)
        oceny: dict[str, int] = {}
        drogi: dict[str, int] = {}
        for w in d:
            oceny[w.get("ocena", "?")] = oceny.get(w.get("ocena", "?"), 0) + 1
            drogi[w.get("droga", "?")] = drogi.get(w.get("droga", "?"), 0) + 1
        czasy = sorted(w.get("czas_s", 0) for w in d)
        return {
            "wszystkich": len(d),
            "oceny": oceny,
            "drogi": drogi,
            "mediana_czasu_s": czasy[len(czasy) // 2] if czasy else None,
            "ostatnie": d[-ile:],
        }

    hass.services.async_register(
        DOMAIN, "dziennik_polecen", dziennik,
        vol.Schema({vol.Optional("ile", default=30): vol.All(vol.Coerce(int), vol.Range(1, 200))}),
        supports_response=SupportsResponse.ONLY,
    )

    async def test_glosu(call: ServiceCall) -> dict:
        """Nagrywa zdanie Głosem Ducha do /media/domowy_duch/ (do odsłuchu i sprawdzenia)."""
        import os  # noqa: PLC0415
        import time as _t  # noqa: PLC0415

        from .tts import async_mow  # noqa: PLC0415

        glos = call.data.get("glos")
        start = _t.monotonic()
        ext, dane, zrodlo = await async_mow(hass, call.data["tekst"], "pl-PL", glos, call.data.get("styl"))
        czas_glosu = round(_t.monotonic() - start, 2)
        try:  # jak w prawdziwej rozmowie: wyrównanie głośności
            from .nastroj import ustawienia_glosu  # noqa: PLC0415
            from .tts import wyrownaj  # noqa: PLC0415

            u = ustawienia_glosu(hass)
            if nowe := await wyrownaj(hass, dane, u.get("glosnosc"), u.get("tempo")):
                ext, dane = "mp3", nowe
        except Exception:  # noqa: BLE001
            pass
        czas = round(_t.monotonic() - start, 2)
        katalog = os.path.join(hass.config.media_dirs.get("local", hass.config.path("media")), "domowy_duch")
        nazwa = f"test_{re.sub(r'[^a-z0-9]+', '_', (glos or 'domyslny').lower())}.{ext}"

        def _zapisz() -> None:
            os.makedirs(katalog, exist_ok=True)
            with open(os.path.join(katalog, nazwa), "wb") as f:
                f.write(dane)

        await hass.async_add_executor_job(_zapisz)
        return {
            "plik": f"media-source://media_source/local/domowy_duch/{nazwa}",
            "zrodlo": zrodlo,
            "czas_s": czas,
            "czas_glosu_s": czas_glosu,
            "rozmiar_kb": len(dane) // 1024,
        }

    _NABU_KLUCZE = ("pokretlo_swiatlo", "pokretlo_grzanie", "pokretlo_tv", "pokretlo_rolety", "pokretlo_sceny",
                    "mowa_swiatlo", "mowa_grzanie", "mowa_tv", "mowa_rolety")

    async def nabu_ustawienia(call: ServiceCall) -> dict:
        """Kreator „Pokrętło Nabu” w panelu Duch: odczyt i zapis (bez przeładowania integracji)."""
        from .rece import _engine  # noqa: PLC0415

        eng = _engine(hass)
        if eng is None:
            return {}
        if (k := call.data.get("klucz")) in _NABU_KLUCZE:
            w = call.data.get("wartosc")
            if k.startswith("pokretlo_"):
                w = [str(x) for x in (w or []) if isinstance(x, str) and "." in x]
            else:
                w = str(w or "")[:120]
            eng.ustaw(k, w)
        from .nabu import _MOWA_DOM  # noqa: PLC0415

        o = eng.options
        return {k: o.get(k, [] if k.startswith("pokretlo_") else _MOWA_DOM.get(k[5:], "")) for k in _NABU_KLUCZE}

    hass.services.async_register(
        DOMAIN, "nabu_ustawienia", nabu_ustawienia,
        vol.Schema({vol.Optional("klucz"): cv.string, vol.Optional("wartosc"): vol.Any(cv.string, [cv.string], None)}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        "test_glosu",
        test_glosu,
        vol.Schema(
            {
                vol.Required("tekst"): cv.string,
                vol.Optional("glos"): cv.string,
                vol.Optional("styl"): cv.string,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )

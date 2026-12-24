"""Domownik jako agent rozmowy w Assist (wybierasz go w Ustawienia → Asystenci głosowi)."""

from __future__ import annotations

from homeassistant.helpers.dispatcher import async_dispatcher_send

import random
import difflib
import logging
import dataclasses
import re
import time
from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_AGENT, DOMAIN, SIGNAL_UPDATED
from .context import house_snapshot, person_for_user, speakers_list
from .dusza.osobowosc import dla
from .persona import build_prompt
from .rece import zapamietaj_wypowiedz
from .zegar import PYTANIE as _CZAS, slownie, zdanie
from homeassistant.util import dt as dt_util

from .rozumienie import (  # noqa: F401  wydzielone w 0.15 (H)
    _AWARIA,
    _CZASOWNIK,
    _CZASOWNIKI_SKLEJ,
    _CZASOWNIKI_WZOR,
    _DOPYTUJE,
    _DWA_PYTANIA,
    _DZIESIATKI,
    _ERR,
    _FACT,
    _FORGET,
    _FORMULKA,
    _GRZECZNOSCI,
    _IMIE_DUCHA,
    _IMIE_NA_POCZATKU,
    _IMIE_SAMO,
    _IMIE_W_SRODKU,
    _INNE_O_TV,
    _J,
    _JEDN,
    _KONIEC,
    _LICZBA,
    _LOGGER,
    _MINUTNIK,
    _NAME,
    _NARRACJA,
    _NASCIE,
    _NIEZROZUMIAL,
    _NIE_SZYBKO,
    _OBCE,
    _OGOLNE,
    _PELNE_KROTKIE,
    _PODDAJE,
    _PODPOWIEDZI,
    _POLECENIE_Z_CZASOWNIKIEM,
    _POPRAWKA,
    _POWIEDZONKA,
    _PRZEDMIOT,
    _REMEMBER,
    _SAD,
    _SCISZANIE_TV,
    _SHUSH,
    _SKLEJ,
    _SLOWA_KLUCZ,
    _SLOWNY_UL,
    _SLUCH,
    _STOP_DUCHA,
    _SZYBKIE,
    _TAK_NIE,
    _TAK_NIE_SAMO,
    _THANKS,
    _TV_BEZ_CZASOWNIKA,
    _URWANE_KONIEC,
    _WATEK_S,
    _WYPELNIACZE,
    _ZA_JASNO,
    _ZESTAW_TV,
    _ZLE_WYLACZ,
    _awaria_mozgu,
    _bez_powtorzenia_pytania,
    _dokladka,
    _echo,
    _fragment_z_tla,
    _n,
    _na_mowe,
    _podpowiedz,
    _slowa_domu,
    _slowny_ulamek,
    _styl_tury,
    _tylko_koniec,
    _tylko_slowo_budzenia,
    _urwane,
    _watek,
    _wpadka,
    _wyglada_na_przekrecone,
    _zapamietaj_mowe,
    _zapisz_watek,
    bez_powtorek,
    co_zrobione,
    dziennik_polecen,
    niepewny_przedmiot,
    ocena_polecenia,
    popraw_pisownie,
    popraw_sluch,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DomownikAgent(hass, entry)])



class DomownikAgent(conversation.ConversationEntity):
    """Agent: charakter + pamięć + obraz domu, a myśli wybrany „mózg”."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_agent"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": entry.title,
            "manufacturer": "Domowy Duch",
            "model": "Silnik osobowości",
        }

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    @property
    def _engine(self):
        return self.hass.data[DOMAIN][self.entry.entry_id]

    async def async_process(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        """Osłona: cokolwiek się stanie, człowiek słyszy ludzkie zdanie, nigdy „Ups, wystąpił błąd”."""
        t0 = time.monotonic()
        try:
            from . import nauka_sluchu  # noqa: PLC0415

            await nauka_sluchu.wczytaj(self.hass)
            try:
                from .dopasuj import slownik as _slownik  # noqa: PLC0415

                _sl = _slownik(self.hass)
            except Exception:  # noqa: BLE001
                _sl = set()
            if (nowy := nauka_sluchu.popraw(popraw_sluch(popraw_pisownie(user_input.text, _sl)))) != user_input.text:
                import dataclasses  # noqa: PLC0415

                user_input = dataclasses.replace(user_input, text=nowy)
        except Exception:  # noqa: BLE001
            pass
        if _echo(self.hass, user_input.text):
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("")
            self._zapisz_w_dzienniku(user_input, "echo", "", t0)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=False
            )
        # 24.12: „Dzięki.” + doklejona mowa z TV („Dzięki. Nijakie jest wasze ulubione mleko.”) – liczy się 1. zdanie
        _pierwsze = re.split(r"(?<=[.!?])\s+", (user_input.text or "").strip())[0]
        if _STOP_DUCHA.search(user_input.text or "") or _STOP_DUCHA.search(_pierwsze):
            if user_input.satellite_id:
                self.hass.data.pop(f"{DOMAIN}_ciagla_{user_input.satellite_id}", None)
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("")
            self._zapisz_w_dzienniku(user_input, "stop", "", t0)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=False
            )
        if self._telewizor_mowi(user_input):
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("")
            self._zapisz_w_dzienniku(user_input, "telewizor", "", t0)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=False
            )
        if (not user_input.satellite_id and _tylko_slowo_budzenia(user_input.text)
                and re.search(r"na\s*b[oóu]|nab|duch|duszk|echo|domk", (user_input.text or "").lower())):
            # Telefon: w trakcie rozmowy ktoś powtórzył „Okej Nabu” – to nie polecenie, słuchaj dalej.
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("Słucham.")
            self._zapisz_w_dzienniku(user_input, "samo_slowo", "Słucham.", t0)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=True
            )
        if self._samo_slowo(user_input):
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("")
            self._zapisz_w_dzienniku(user_input, "samo_slowo", "", t0)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=False
            )
        if self._szum_w_dogrywce(user_input) or self._fragment_tla(user_input):
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("")
            self._zapisz_w_dzienniku(user_input, "szum", "", t0)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=False
            )
        try:
            from . import problemy  # noqa: PLC0415

            if czytaj := (await problemy.naprawa_na_tak(self.hass, user_input.text)
                          or problemy.odpowiedz_na_tak(self.hass, user_input.text)):
                response = intent.IntentResponse(language=user_input.language)
                response.async_set_speech(czytaj)
                self._zapisz_w_dzienniku(user_input, "problemy", czytaj, t0)
                return conversation.ConversationResult(
                    response=response, conversation_id=user_input.conversation_id, continue_conversation=True)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Problemy: czytanie", exc_info=True)
        self.hass.data[f"{DOMAIN}_droga"] = "ai"
        przed_uslug = len(self.hass.data.get(f"{DOMAIN}_tura_uslugi") or [])
        try:
            result = await self._process(user_input)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Domowy Duch: rozmowa się wywróciła", exc_info=True)
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech(_ERR)
            self._zapisz_w_dzienniku(user_input, "blad", _ERR, t0)
            return conversation.ConversationResult(response=response, conversation_id=user_input.conversation_id)
        mowa = ""
        try:
            mowa = result.response.speech.get("plain", {}).get("speech", "")
            _zapamietaj_mowe(self.hass, mowa)
        except Exception:  # noqa: BLE001
            pass
        droga = self.hass.data.get(f"{DOMAIN}_droga", "ai")
        if result.response.response_type == intent.IntentResponseType.ERROR or mowa == _ERR:
            droga = "blad"
        else:
            try:
                from . import problemy  # noqa: PLC0415

                if z_pytaniem := problemy.dopisz_pytanie(self.hass, mowa):
                    result.response.async_set_speech(z_pytaniem)
                    mowa = z_pytaniem
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Problemy: pytanie", exc_info=True)
        self._zapisz_w_dzienniku(user_input, droga, mowa, t0)
        if droga in ("ai", "wyuczone", "ai_zgadywal", "ai_zgadl"):
            try:
                from . import silnik  # noqa: PLC0415

                tura = self.hass.data.get(f"{DOMAIN}_tura_uslugi") or []
                silnik.zapamietaj_akcje(self.hass, tura[przed_uslug:] if len(tura) >= przed_uslug else tura)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: zapamiętaj do cofnięcia", exc_info=True)
        result = await self._pasek_w_telefonie(user_input, result, mowa, przed_uslug)
        # lista usług tury zeruje się na starcie drogi AI, więc niepusta = Duch coś zrobił w tej turze
        akcja = droga == "szybka" or (droga == "ai" and bool(self.hass.data.get(f"{DOMAIN}_tura_uslugi")))
        return self._ciagla_rozmowa(user_input, result, mowa, akcja)

    async def _pasek_w_telefonie(self, user_input, result, mowa: str, przed: int):
        """Telefon nie ma pierścienia Nabu: pod odpowiedzią pasek w tym samym kolorze i z poziomem
        („💡 ▰▰▰▰▱ 80%”). Głos Ducha tego nie czyta (tts.py wycina)."""
        try:
            if user_input.satellite_id:
                from . import nabu  # noqa: PLC0415

                await nabu.glosnosc_do_mowy(self.hass, user_input.satellite_id)
                self.hass.async_create_task(nabu.odpowiedz_na_glosniku(self.hass, user_input.satellite_id, mowa))
                return result
            if not mowa:
                return result
            from . import nabu  # noqa: PLC0415

            wszystkie = (self.hass.data.get(f"{DOMAIN}_tura_uslugi") or [])
            wszystkie = wszystkie[przed:] if len(wszystkie) >= przed else wszystkie
            if wszystkie and self._engine.options.get("lista_zrobionego", True):
                # telefon: widoczna linijka, co naprawdę zrobił (głos jej nie czyta)
                if linia := co_zrobione(self.hass, wszystkie):
                    mowa = mowa.rstrip() + "\n" + linia
                    result.response.async_set_speech(mowa)
            if not self._engine.options.get("nabu_pierscien", True):
                return result
            wpisy = [w for w in wszystkie if w["usluga"].split(".")[0] in nabu.KOLOR]
            if not wpisy:
                return result
            import asyncio  # noqa: PLC0415

            await asyncio.sleep(0.6)  # stan po akcji
            w = wpisy[-1]
            domena, usluga = w["usluga"].split(".", 1)
            p = nabu.poziom_po_akcji(self.hass, domena, usluga, {**w.get("dane", {}), "entity_id": w["encja"]})
            if p is None:
                return result
            r = result.response
            r.async_set_speech(mowa.rstrip() + "\n" + nabu.pasek(domena, p))
            return result
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Pasek w telefonie pominięty", exc_info=True)
            return result

    def _telewizor_mowi(self, user_input) -> bool:
        """Głośnik obudził się od telewizora: długi wywód (np. wiadomości), bez polecenia, bez imienia
        Ducha, bez pytania do niego, a w domu coś gra. Wtedy Duch nic nie mówi i nic nie robi."""
        try:
            if not user_input.satellite_id or not self._engine.options.get("filtr_telewizora", True):
                return False
            t = (user_input.text or "").strip()
            if len(t.split()) < 12 or _SZYBKIE.search(t) or _STOP_DUCHA.search(t):
                return False
            if re.search(r"\b(duch\w*|echo|domk\w*|duszk\w*|ty|tobie|ciebie|ci|powiedz|sprawd[zź]|w[lł][aą]cz|wy[lł][aą]cz|"
                         r"zapal|zga[sś]|ustaw|poka[zż]|przypomnij|dodaj|zagraj|pu[sś][cć])\b", t, re.I):
                return False
            return self._tv_gra()
        except Exception:  # noqa: BLE001
            return False

    def _tv_gra(self) -> bool:
        return any(s.state in ("playing", "on") for s in self.hass.states.async_all("media_player")
                   if s.attributes.get("device_class") == "tv" or "tv" in s.entity_id)

    def _samo_slowo(self, user_input) -> bool:
        """Głośnik usłyszał tylko słowo budzenia (czasem kilka razy) albo nic – np. z telewizora.
        Pomysł z forów HA: taki zapis odrzucić po cichu zamiast pytać „słucham?”."""
        if not user_input.satellite_id:
            return False
        return _tylko_slowo_budzenia(user_input.text)

    def _szum_w_dogrywce(self, user_input) -> bool:
        """Dogrywka bez słowa budzenia łapie też dom: telewizor, rozmowy, echo. Jedno-dwa słowa,
        które nie są jasnym poleceniem ani odpowiedzią („Duch”, „Odsącz.”), to szum, nie rozkaz.
        Wtedy Duch nic nie robi, nic nie mówi i przestaje słuchać."""
        try:
            if not user_input.satellite_id:
                return False
            n, kiedy = self.hass.data.get(f"{DOMAIN}_ciagla_{user_input.satellite_id}", (0, 0.0))
            if not n or time.monotonic() - kiedy > 25:
                return False
            t = (user_input.text or "").strip()
            if len(t.split()) > 2 or _SZYBKIE.search(t) or _TAK_NIE.search(t) or _KONIEC.search(t):
                return False
            # 24.12: „Wyjąć budzik” (= wyłącz budzik) wpadło w szum – polecenia z urządzeniem nie są szumem
            if re.search(r"budzik|minutnik|timer|alarm|stop|zatrzym|cisz|wy[lł]|w[lł][aą]c|wyj|zga[sś]|telew|tv|radi|[sś]wiat|lamp|g[lł]o[sś]",
                         t, re.I):
                return False
            return True
        except Exception:  # noqa: BLE001
            return False

    def _fragment_tla(self, user_input) -> bool:
        """Głośnik: strzępek z samych wypełniaczy przy grającym TV albo w dogrywce = tło, cisza."""
        try:
            if not user_input.satellite_id or not _fragment_z_tla(user_input.text):
                return False
            _n, kiedy = self.hass.data.get(f"{DOMAIN}_ciagla_{user_input.satellite_id}", (0, -999.0))
            return self._tv_gra() or time.monotonic() - kiedy < 25
        except Exception:  # noqa: BLE001
            return False

    def _ciagla_rozmowa(self, user_input, result, mowa: str, akcja: bool = False):
        """Głośnik (Nabu): po odpowiedzi słucha dalej, bez ponownego „Okej Duchu”.

        Koniec, gdy domownik się żegna („dzięki”, „to wszystko”), po kilku turach bez pytań albo
        gdy nic nie powie (głośnik i telefon same przestają słuchać po ciszy).
        """
        try:
            if not mowa or not self._engine.options.get("rozmowa_ciagla", True):
                return result
            # Telefon też słucha dalej (bez ponownego słowa budzenia); klucz = satelita albo rozmowa.
            kto = user_input.satellite_id or getattr(user_input, "device_id", None) or f"tel_{user_input.conversation_id}"
            klucz = f"{DOMAIN}_ciagla_{kto}"
            if _KONIEC.search(user_input.text or ""):
                self.hass.data.pop(klucz, None)
                return dataclasses.replace(result, continue_conversation=False)
            n, kiedy = self.hass.data.get(klucz, (0, 0.0))
            n = n + 1 if time.monotonic() - kiedy < 90 else 1
            self.hass.data[klucz] = (n, time.monotonic())
            # Dariusz 24.12: rozmowa trwa po KAŻDEJ odpowiedzi (godzina, pogoda, polecenia) – bez ponownego
            # „Okej Duchu”. Koniec: „dzięki / to wszystko / stop” albo cisza (Nabu sam przestaje słuchać).
            dalej = True
            return dataclasses.replace(result, continue_conversation=dalej)
        except Exception:  # noqa: BLE001
            return result

    def _zapisz_w_dzienniku(self, user_input, droga: str, mowa: str, t0: float) -> None:
        czas_s = round(time.monotonic() - t0, 2)
        try:
            from . import nauka_sluchu  # noqa: PLC0415

            nauka_sluchu.zapisz_wynik(self.hass, user_input.satellite_id or user_input.conversation_id or "?",
                                      user_input.text or "", droga,
                                      list(self.hass.data.get(f"{DOMAIN}_tura_uslugi") or []))
        except Exception:  # noqa: BLE001
            pass
        if user_input.satellite_id and droga in ("telewizor", "szum", "samo_slowo", "echo"):
            try:
                from . import czujnosc  # noqa: PLC0415

                self.hass.async_create_task(czujnosc.falszywe_budzenie(self.hass))
            except Exception:  # noqa: BLE001
                pass
        try:
            from . import sytuacja  # noqa: PLC0415

            glos = sytuacja.poziom_mowy(self.hass)
        except Exception:  # noqa: BLE001
            glos = None
        dziennik_polecen(self.hass, {
            "kiedy": dt_util.now().isoformat(timespec="seconds"),
            "duch": self.entity_id,
            "powiedzial": (user_input.text or "")[:200],
            "odpowiedz": (mowa or "")[:200],
            "droga": droga,
            "czas_s": czas_s,
            "glos": glos,
            "ocena": ocena_polecenia(droga, mowa, czas_s),
        })
        try:
            from . import uczenie  # noqa: PLC0415

            uczenie.zapisz_pare(self.hass, user_input.text or "", droga, ocena_polecenia(droga, mowa, czas_s),
                                self.hass.data.get(f"{DOMAIN}_tura"), self.hass.data.get(f"{DOMAIN}_tura_uslugi"), mowa)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: zeszyt uczenia", exc_info=True)
        if ocena_polecenia(droga, mowa, czas_s) in ("niezrozumiane", "blad"):
            try:
                from . import kronika  # noqa: PLC0415

                kronika.po_pomylce(self.hass, user_input.text or "", mowa or "")
            except Exception:  # noqa: BLE001
                pass

    async def _szybka_sciezka(self, user_input, text: str):
        """Proste polecenia (światło, rolety, głośność, temperatura w pokoju) robi od razu
        wbudowane rozpoznawanie HA – ułamek sekundy zamiast kilku sekund modelu AI."""
        if not _SZYBKIE.search(text) or _NIE_SZYBKO.search(text) or len(text.split()) > 8:
            return None
        if self._engine.options.get("najpierw_mowa", True):
            from . import zapowiedz  # noqa: PLC0415

            if await zapowiedz.rozpoznaj(self.hass, user_input) and (zd := zapowiedz.zdanie(self.hass, text)):
                zapowiedz.wykonaj_w_tle(self.hass, user_input, float(self._engine.options.get("opoznienie_akcji", zapowiedz.OPOZNIENIE_S)))
                r = intent.IntentResponse(language=user_input.language)
                r.async_set_speech(zd)
                return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)
        try:
            wynik = await conversation.async_converse(
                self.hass,
                text=text,
                conversation_id=None,
                context=user_input.context,
                language=user_input.language,
                agent_id="conversation.home_assistant",
                device_id=user_input.device_id,
                satellite_id=user_input.satellite_id,
            )
        except Exception:  # noqa: BLE001
            return None
        r = wynik.response
        mowa = r.speech.get("plain", {}).get("speech", "")
        if r.response_type not in (intent.IntentResponseType.ACTION_DONE, intent.IntentResponseType.QUERY_ANSWER):
            return None
        if not mowa or "home-assistant.io" in mowa or "assistant" in mowa.lower():
            return None
        r.async_set_speech(_na_mowe(mowa, text))
        return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)

    async def _process(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        engine = self._engine
        try:
            from .liczby import TRYB  # noqa: PLC0415

            TRYB["liczby"] = engine.options.get("liczby", "mieszane")
            from . import okazje as _ok, sytuacja as _sy  # noqa: PLC0415

            _ok.WLACZONE["tak"] = engine.options.get("okazje", True)
            _sy.WLACZONE["szept"] = engine.options.get("szept_z_sytuacji", True)
            _sy.WLACZONE["emocje"] = engine.options.get("emocje_w_glosie", True)
        except Exception:  # noqa: BLE001
            pass
        opts = engine.options
        mem = engine.memory.data
        person = person_for_user(self.hass, user_input.context.user_id)
        dev_key = user_input.satellite_id or user_input.device_id
        text = user_input.text
        po_glosie, glos_dziecka, zapytaj_kto = None, False, False
        if opts.get("odcisk_glosu", True):
            try:
                from . import glos  # noqa: PLC0415

                if not person and glos.czeka_na_imie(self.hass) and (m := _IMIE_SAMO.match(text.strip())) \
                        and glos.to_imie(m["n"]):
                    imie = m["n"].capitalize()
                    glos.nazwij(self.hass, imie)
                    person = imie
                    engine.memory.add_fact(f"Duch poznał głos: {imie}", imie, importance=3)
                tv = bool(user_input.satellite_id) and self._tv_gra()
                g = glos.przy_rozmowie(self.hass, person, tv)
                po_glosie, glos_dziecka, zapytaj_kto = g["kto"], g["dziecko"], g["zapytaj"]
                krotkie_z_tv = (tv and not person and not g.get("kto") and len(text.split()) <= 3
                                and time.monotonic() - self.hass.data.get(
                                    f"{DOMAIN}_ciagla_{user_input.satellite_id}", (0, -999.0))[1] > 30)
                if (g.get("obcy") or krotkie_z_tv) and opts.get("filtr_glosu_tv", True) and not _SZYBKIE.search(text) \
                        and not re.search(r"\b(duch\w*|echo|domk\w*|duszk\w*)\b", text, re.I):
                    # Też: TV gra, nieznany głos i 1–3 słowa, które nie są jasnym poleceniem („Babcia wyciszyła”,
                    # „Odłącz power”, „kultur”) – to telewizor, nie domownik. Nic nie rób.
                    # TV gra, a głos nie pasuje do nikogo z domu – to pewnie telewizor: cisza
                    response = intent.IntentResponse(language=user_input.language)
                    response.async_set_speech("")
                    self._zapisz_w_dzienniku(user_input, "telewizor", "", time.monotonic())
                    return conversation.ConversationResult(
                        response=response, conversation_id=user_input.conversation_id, continue_conversation=False
                    )
            except Exception:  # noqa: BLE001
                pass
        if not person and po_glosie:
            person, po_glosie = po_glosie, None
        if not person and dev_key and not zapytaj_kto:
            person = mem.setdefault("devices", {}).get(dev_key)
        zapamietaj_wypowiedz(self.hass, text)
        zgadniety = None
        try:
            from . import osoby  # noqa: PLC0415

            if person:
                osoby.ucz(self.hass, person, text)
            elif zg := osoby.zgadnij(self.hass, text):
                zgadniety = zg[0]
        except Exception:  # noqa: BLE001
            pass
        note = ""
        przekrecone = False
        teraz = dt_util.now()

        # Najpierw wysłuchać: prośby o styl („głośniej”, „krócej”) i ton działają od razu, także w szybkich odpowiedziach.
        nauczka = ""
        try:
            from . import nastroj  # noqa: PLC0415

            nastroj.ucz_z_zachowania(self.hass, person, text, self.hass.data.get(f"{DOMAIN}_ostatnia_odp", ""))
            nauczka = nastroj.ucz_preferencji(self.hass, person, text)
            ton_linia = nastroj.ton_tury(self.hass, text, teraz, engine.dusza.opis_nastroju(), person)
        except Exception:  # noqa: BLE001
            ton_linia = ""

        # Urwane w pół zdania (mikrofon uciął)? Nie zgadujemy – słuchamy dalej i sklejamy.
        klucz_frag = f"{self.entity_id}:{dev_key or person or 'dom'}"
        text = _dokladka(self.hass, klucz_frag, text)
        if _urwane(text):
            self.hass.data.setdefault(f"{DOMAIN}_urwane", {})[klucz_frag] = (text, time.monotonic())
            response = intent.IntentResponse(language=user_input.language)
            self.hass.data[f"{DOMAIN}_droga"] = "urwane"
            response.async_set_speech(random.choice(["Mhm, słucham?", "Tak? Mów dalej.", "Słucham, dokończ.", "Jestem, mów."]))
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id, continue_conversation=True
            )

        try:
            from . import silnik  # noqa: PLC0415

            if silnik.COFNIJ.match(text):
                response = intent.IntentResponse(language=user_input.language)
                self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                response.async_set_speech(await silnik.cofnij(self.hass, user_input.context))
                return conversation.ConversationResult(response=response, conversation_id=user_input.conversation_id)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: cofnij", exc_info=True)
        # Godzina liczona w kodzie – model językowy potrafi pomylić „wpół do” z minutami.
        try:
            from . import dom_wie  # noqa: PLC0415

            if dom_wie.PYTANIE.search(text) and len(text.split()) <= 10 and not nauczka:
                response = intent.IntentResponse(language=user_input.language)
                self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                response.async_set_speech(dom_wie.wazne_teraz(self.hass))
                return conversation.ConversationResult(
                    response=response, conversation_id=user_input.conversation_id
                )
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: co powinienem wiedzieć", exc_info=True)
        dwa = _DWA_PYTANIA.search(text)
        if dwa and _CZAS.search(text) and len(text) < 90 and not nauczka:
            # „Która godzina i jaka temperatura w salonie?” – obie odpowiedzi w kodzie, bez AI
            try:
                from . import temperatura  # noqa: PLC0415

                czesci = (text[:dwa.start()], text[dwa.start():])
                druga = next((c for c in czesci if not _CZAS.search(c)), "")
                if druga and (zd2 := temperatura.odpowiedz(self.hass, druga)):
                    response = intent.IntentResponse(language=user_input.language)
                    self.hass.data[f"{DOMAIN}_droga"] = "godzina"
                    response.async_set_speech(f"{zdanie(teraz)} {zd2}")
                    return conversation.ConversationResult(
                        response=response, conversation_id=user_input.conversation_id
                    )
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: dwa pytania", exc_info=True)
        if _CZAS.search(text) and len(text) < 60 and not nauczka and not dwa:
            response = intent.IntentResponse(language=user_input.language)
            self.hass.data[f"{DOMAIN}_droga"] = "godzina"
            response.async_set_speech(zdanie(teraz))
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        if not nauczka and len(text.split()) <= 8:
            try:
                from . import pogoda  # noqa: PLC0415

                if pogoda.POGODA.search(text) and (zd := await pogoda.odpowiedz(self.hass, text)):
                    response = intent.IntentResponse(language=user_input.language)
                    self.hass.data[f"{DOMAIN}_droga"] = "pogoda"
                    response.async_set_speech(zd)
                    return conversation.ConversationResult(
                        response=response, conversation_id=user_input.conversation_id
                    )
            except Exception:  # noqa: BLE001
                pass

        if not nauczka:
            try:
                from . import rzeczy  # noqa: PLC0415

                if opts.get("pamiec_rzeczy", True) and (zd := rzeczy.szybko(self.hass, text)):
                    self.hass.data[f"{DOMAIN}_droga"] = "rzeczy"
                    response = intent.IntentResponse(language=user_input.language)
                    response.async_set_speech(zd)
                    return conversation.ConversationResult(
                        response=response, conversation_id=user_input.conversation_id
                    )
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Szybkie rzeczy pominięte", exc_info=True)
            try:
                from . import temperatura  # noqa: PLC0415

                if not dwa and (zd := temperatura.odpowiedz(self.hass, text)):
                    self.hass.data[f"{DOMAIN}_droga"] = "temperatura"
                    response = intent.IntentResponse(language=user_input.language)
                    response.async_set_speech(zd)
                    return conversation.ConversationResult(
                        response=response, conversation_id=user_input.conversation_id
                    )
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Szybka temperatura pominięta", exc_info=True)

        self.hass.data.setdefault(f"{DOMAIN}_konteksty", set()).add(user_input.context.id)
        if satelita := getattr(user_input, "satellite_id", None):
            self.hass.data[f"{DOMAIN}_nabu_rozmowa"] = satelita
        if m := _SCISZANIE_TV.match(text):
            from .rece import _engine as _glowny  # noqa: PLC0415

            wl = not m["nie"]
            for e in {engine, _glowny(self.hass)} - {None}:
                e.ustaw("przyciszanie", wl)
            self.hass.data[f"{DOMAIN}_droga"] = "szybka"
            r = intent.IntentResponse(language=user_input.language)
            r.async_set_speech("Dobra, będę ściszał telewizor, gdy słucham." if wl
                               else "Dobra, nie ściszam już telewizora, gdy słucham.")
            return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)
        try:
            if niepewny_przedmiot(self.hass, text):
                # Dariusz: nie dopytuj, zgaduj. Słuch przekręcił nazwę („Zapal w kierunku” = kuchnia) –
                # AI dostaje wskazówkę, żeby dopasować najbliżej brzmiące urządzenie i od razu wykonać.
                przekrecone = True
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: dopytanie", exc_info=True)
        if (mj := _ZA_JASNO.search(text)) and len(text.split()) <= 8:
            k = (mj["k"] or mj["k2"] or "").lower()
            krok = -20 if k.startswith(("jasn", "mocno", "ciemniej", "przyciem")) else 20
            _nie = ("gt_ax", "router", "awtrix", "matrix", "zegar", "pierscien", "nabu", "aura", "rolety_", "sterowanie")
            ostatnie = sorted((x for x in self.hass.states.async_all("light") if x.state == "on"
                               and x.attributes.get("brightness") is not None
                               and not any(n in x.entity_id for n in _nie)),
                              key=lambda x: x.last_changed, reverse=True)
            if ostatnie and (dt_util.utcnow() - ostatnie[0].last_changed).total_seconds() < 600:
                cel_ = ostatnie[0]
                await self.hass.services.async_call("light", "turn_on", {"entity_id": cel_.entity_id,
                                                    "brightness_step_pct": krok}, blocking=True, context=user_input.context)
                r = intent.IntentResponse(language=user_input.language)
                r.async_set_speech("Przyciemniam." if krok < 0 else "Rozjaśniam.")
                self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id,
                                                       continue_conversation=True)
        from . import internet  # noqa: PLC0415

        if internet.pasuje(text):
            r = intent.IntentResponse(language=user_input.language)
            try:
                r.async_set_speech(await internet.obsluz(self.hass, text, person))
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Duch: internet dzieci", exc_info=True)
                r.async_set_speech("Router nie odpowiada, internetu teraz nie zmienię.")
            self.hass.data[f"{DOMAIN}_droga"] = "szybka"
            return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)
        from . import nauka_sluchu  # noqa: PLC0415

        if wyu := nauka_sluchu.wyuczone(text):
            try:
                r = intent.IntentResponse(language=user_input.language)
                r.async_set_speech(await nauka_sluchu.wykonaj(self.hass, wyu, user_input.context))
                self.hass.data[f"{DOMAIN}_droga"] = "wyuczone"
                self.hass.data[f"{DOMAIN}_tura_uslugi"] = [
                    {"usluga": w["usluga"], "encja": ", ".join(w["encje"]), "dane": {}} for w in wyu]
                self.hass.data[f"{DOMAIN}_dlaczego"] = (f"na słowa „{text}” już kilka razy to samo zrobiłem "
                                                       "i było dobrze, więc zapamiętałem")
                return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id,
                                                       continue_conversation=True)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: wyuczone polecenie", exc_info=True)
        if (m := _MINUTNIK.match(text)) and user_input.device_id:
            try:
                wynik = await conversation.async_converse(
                    self.hass, text=f"ustaw minutnik na {m['ile']}", conversation_id=None, context=user_input.context,
                    language=user_input.language, agent_id="conversation.home_assistant",
                    device_id=user_input.device_id, satellite_id=user_input.satellite_id)
                if wynik.response.response_type == intent.IntentResponseType.ACTION_DONE:
                    self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                    wynik.response.async_set_speech(f"Dobra, zadzwonię za {m['ile']}.")
                    return conversation.ConversationResult(response=wynik.response,
                                                           conversation_id=user_input.conversation_id)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: szybki minutnik", exc_info=True)
        # 24.12: słuch dokleja śmieci („Wyłącz telewizję. Wyłącznie wizje.”) – spróbuj też pierwszego zdania
        m = _ZESTAW_TV.match(text) or _ZESTAW_TV.match(re.split(r"(?<=[.!?])\s+", text.strip())[0])
        if not m and (m2 := _TV_BEZ_CZASOWNIKA.match(text)) and not _INNE_O_TV.search(text):
            # bez czasownika: TV wyłączony → domyśl się „włącz” (włączony – zostaw AI)
            from . import zestaw  # noqa: PLC0415

            cel = zestaw._cel_po_nazwie(self.hass, m2["nazwa"])
            st_ = self.hass.states.get(cel) if cel else None
            if st_ and st_.state in ("off", "unavailable", "unknown", "standby"):
                m = {"co": "włącz", "nazwa": m2["nazwa"]}
        if m:
            from . import zestaw  # noqa: PLC0415

            wyl = m["co"].lower().startswith(("wy", "zga", "zam"))
            if mowa_z := await zestaw.wykonaj(self.hass, m["nazwa"], wyl, user_input.context):
                self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                r = intent.IntentResponse(language=user_input.language)
                r.async_set_speech(mowa_z)
                return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)
        if not nauczka and (szybko := await self._szybka_sciezka(user_input, text)) is not None:
            self.hass.data[f"{DOMAIN}_droga"] = "szybka"
            return szybko
        if not nauczka and len(text.split()) <= 14:
            # C: dwa proste polecenia w jednym zdaniu („zgaś w kuchni i zapal w salonie”) – każde osobno, bez AI
            try:
                import dataclasses as _dc  # noqa: PLC0415

                from . import silnik  # noqa: PLC0415

                if czesci := silnik.rozbij(text):
                    mowy = []
                    for cz in czesci:
                        w = await self._szybka_sciezka(_dc.replace(user_input, text=cz), cz)
                        if w is None:
                            mowy = []
                            break
                        mowy.append(w.response.speech.get("plain", {}).get("speech", "").strip())
                    if mowy:
                        self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                        r = intent.IntentResponse(language=user_input.language)
                        r.async_set_speech(" ".join(m for m in mowy if m))
                        return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: rozbijacz zdań", exc_info=True)
        if not nauczka and opts.get("poprawka_sluchu", True) and _SZYBKIE.search(text):
            # druga próba: słowa przekręcone przez słuch dopasowane do nazw z domu („kóchni” → „kuchni”)
            try:
                import dataclasses  # noqa: PLC0415

                from . import dopasuj  # noqa: PLC0415

                popr = dopasuj.popraw(text, dopasuj.slownik(self.hass))
                if popr != text and (szybko := await self._szybka_sciezka(
                        dataclasses.replace(user_input, text=popr), popr)) is not None:
                    self.hass.data[f"{DOMAIN}_droga"] = "szybka"
                    return szybko
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: poprawka słuchu", exc_info=True)

        if m := _REMEMBER.match(text):
            engine.memory.add_fact(m["fact"], person, importance=4)
            note = (
                f"\nWŁAŚNIE ZAPISAŁEŚ W PAMIĘCI: „{m['fact']}”. Potwierdź krótko, "
                "po swojemu, że zapamiętałeś, i ewentualnie powiedz, co z tym zrobisz."
            )
        elif m := _FORGET.match(text):
            n = engine.memory.forget(m["fact"])
            note = f"\nWŁAŚNIE USUNĄŁEŚ Z PAMIĘCI {n} wpis(ów) o: „{m['fact']}”. Potwierdź krótko."
        else:
            if (m := _NAME.search(text)) and not person:
                person = m["n"].capitalize()
                if dev_key:
                    mem.setdefault("devices", {})[dev_key] = person
                engine.memory.add_fact(f"Przedstawił(a) się jako {person}", person, importance=3)
                note = f"\nTA OSOBA WŁAŚNIE SIĘ PRZEDSTAWIŁA: {person}. Zapamiętałeś to – miło ją przywitaj po imieniu."
            elif _FACT.search(text) and len(text) < 200:
                engine.memory.add_fact(text.strip(), person, importance=3)
                note = "\nTo, co powiedział o sobie, zapisałeś w pamięci (nie mów o tym, chyba że pasuje)."

        # nauka z reakcji i emocje
        if _SHUSH.search(text):
            engine.feedback("nie_zawracaj")
        elif _THANKS.search(text):
            engine.feedback("dzieki")
            engine.dusza.poczuj("wdziecznosc", 0.4)
        if _SAD.search(text):
            engine.dusza.poczuj("troska", 0.5)
            note += "\nRozmówca ma gorszy moment – bądź ciepły i krótki, zaproponuj coś miłego w domu."

        if note:
            async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        memory_text, history_text = engine.memory.recall(person, text, user_input.conversation_id)
        # stare „poddania się” nie mogą być wzorem – inaczej model je powtarza
        history_text = "\n".join(l for l in history_text.splitlines() if not _PODDAJE.search(l))
        char = dla(opts["persona"])
        # Stała część (charakter, zasady) idzie do instrukcji systemowej i NIE zmienia się
        # w trakcie rozmowy – modele z „myśleniem” (np. Claude) wymagają tego samego
        # promptu w każdej turze. Zmienne rzeczy (stan domu, pamięć, nastrój) dokładamy
        # do bieżącej wypowiedzi.
        prompt = build_prompt(
            name=opts["name"],
            persona=opts["persona"],
            persona_custom=opts["persona_custom"],
            humor=opts["humor"],
            person_name=person,
            memory_text="",
            context_text="",
            history_text="",
            examples=char.przyklady if opts["persona"] != "wlasny" else None,
            length=opts.get("length", "krotko"),
        )
        try:
            from .opcje import zdania  # noqa: PLC0415

            if dod := zdania(opts):
                prompt += "\n\nTWOJE USTAWIENIA (od domowników):\n" + dod
        except Exception:  # noqa: BLE001
            pass
        if user_input.extra_system_prompt:
            prompt += "\n\n" + user_input.extra_system_prompt
        dyn = [
            "[KONTEKST OD NAKŁADKI DOMOWNIK – nie czytaj go na głos]",
            f"GODZINA TERAZ: {teraz:%H:%M} – gdy mówisz godzinę, powiedz dokładnie „{slownie(teraz)}”, nie zaokrąglaj i nie używaj „wpół do”.",
            "TWÓJ NASTRÓJ TERAZ: " + engine.dusza.opis_nastroju(),
            "CO SIĘ TERAZ DZIEJE W DOMU: " + house_snapshot(self.hass),
            "GŁOŚNIKI I TELEWIZORY (z pokojami): " + speakers_list(self.hass),
        ]
        if memory_text:
            dyn.append("CO PAMIĘTASZ:\n" + memory_text)
        if history_text:
            dyn.append("WCZEŚNIEJSZE, INNE ROZMOWY (nie ta – o tej rozmowie mów tylko z jej własnej historii):\n" + history_text)
        try:
            from .rece import dziennik_tekst  # noqa: PLC0415

            if dz := dziennik_tekst(self.hass):
                dyn.append(
                    "TWOJE OSTATNIE DZIAŁANIA (usługi, które SAM wywołałeś – gdy pytają „jak/przez co”, podaj stąd "
                    "usługę i encję):\n" + dz
                )
        except Exception:  # noqa: BLE001
            pass
        try:
            from . import kronika  # noqa: PLC0415

            if kr := kronika.do_rozmowy(self.hass, person or po_glosie):
                dyn.append(kr)
        except Exception:  # noqa: BLE001
            pass
        if pod := _podpowiedz(text):
            dyn.append(pod)
        dyn.append(_SLUCH)
        if _POPRAWKA.search(text) and time.monotonic() - self.hass.data.get(f"{DOMAIN}_tura_czas", -1e9) < 180:
            try:
                from .rece import dziennik_tekst  # noqa: PLC0415

                if self.hass.data.get(f"{DOMAIN}_tura_uslugi") and (ost := dziennik_tekst(self.hass, 3)):
                    dyn.append(
                        "POPRAWKA: domownik mówi, że zrobiłeś nie to, co trzeba. Twoje ostatnie działania:\n" + ost +
                        "\nOdwróć ostatnie z nich (włączone → wyłącz, otwarte → zamknij), zrób właściwe i zapisz w "
                        "duch_naucz_sie, które urządzenie miał na myśli tymi słowami, żeby następnym razem trafić. "
                        "Powiedz krótko, bez przepraszania na pół minuty."
                    )
            except Exception:  # noqa: BLE001
                pass
        if po_glosie and person and po_glosie != person:
            dyn.append(
                f"KTO MÓWI: konto to {person}, ale głos brzmi jak {po_glosie}. Mów do tej osoby, której głos słychać, "
                "ale nie komentuj tego. Zamki, alarm i bramę dalej tylko po wyraźnym „tak”."
            )
        if zapytaj_kto:
            try:
                from . import glos  # noqa: PLC0415

                glos.oznacz_pytanie(self.hass)
            except Exception:  # noqa: BLE001
                pass
            dyn.append(
                "NIEZNANY GŁOS: pierwszy raz słyszysz ten głos. Zrób, o co prosi, a na końcu raz, krótko i lekko zapytaj, "
                "kto mówi (np. „A ty to kto? Jeszcze nie znam twojego głosu.”). Imię z odpowiedzi zapamiętasz sam."
            )
        if glos_dziecka and opts.get("dzieci_prosciej", True):
            dyn.append("GŁOS DZIECKA: odpowiedz prościej, ciepło i krótko.")
        if zgadniety and not person:
            dyn.append(
                f"KTO MÓWI: po stylu mówienia to chyba {zgadniety} (pewności nie ma). Nie mów tego na głos; "
                "jeśli coś ważnego zależy od osoby, zwróć się neutralnie."
            )
        try:
            from . import sluch  # noqa: PLC0415

            sluch.poprawka(self.hass, text)
            if pam := sluch.przypomnij(self.hass, text):
                dyn.append(pam)
        except Exception:  # noqa: BLE001
            pass
        if _wyglada_na_przekrecone(text):
            dyn.append(
                "UWAGA: ta wypowiedź wygląda na źle usłyszaną (obce słowa albo urwana). Zgadnij, jakie polskie "
                "zdanie brzmi podobnie i pasuje do domu i rozmowy, i od razu na nie odpowiedz albo je wykonaj."
            )
        try:
            dyn.append(_styl_tury(self.hass))
        except Exception:  # noqa: BLE001
            pass
        try:
            from . import nastroj  # noqa: PLC0415

            if nauczka:
                dyn.append(nauczka)
            if pref := nastroj.preferencje_tekst(self.hass, person):
                dyn.append(pref)
            if ton_linia:
                dyn.append(ton_linia)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Nastrój: pominięty", exc_info=True)
        if note:
            dyn.append(note.strip())
        try:
            from . import nauka_sluchu as _ns  # noqa: PLC0415

            if lk := _ns.lekcje(text):
                dyn.append(lk)
            from . import dom_wie as _dw  # noqa: PLC0415

            if re.search(r"co si[eę] zmieni[lł]o|co nowego|co si[eę] popsu", text, re.I):
                if zm := _dw._st(self.hass).get("puls_zmiany"):
                    dyn.append("PULS DOMU (ostatnie zmiany dostępności urządzeń): " + " | ".join(zm[-4:]))
            if re.search(r"\bu mnie\b|\btutaj\b|\btu\b|w tym pokoju", text, re.I) and not user_input.satellite_id:
                if gdzie := _dw.gdzie_jestem(self.hass):
                    dyn.append(f"GDZIE PEWNIE JEST ROZMÓWCA (ostatni ruch): {gdzie}. „u mnie/tutaj” = ten pokój.")
            if (nowe := _dw.nowe_do_nazwania(self.hass)) and random.random() < 0.3:
                dyn.append("NOWE URZĄDZENIA W HA bez dobrej nazwy: " + ", ".join(nowe[:3]) + ". Jeśli pasuje do rozmowy, "
                           "na końcu raz krótko zaproponuj polską nazwę i pokój (np. „Widzę nową lampkę w salonie – "
                           "nazwać ją lampka przy kanapie?”). Nazwę zmienisz dopiero po „tak” (duch_nazwij albo poproś).")
            if przekrecone or len(text.split()) <= 3:
                if zw := _ns.zwyczaje_teraz(self.hass, teraz.hour):
                    dyn.append(zw)
            if re.search(r"\b(czemu|dlaczego|po co|z jakiego powodu)\b", text, re.I):
                powod = self.hass.data.get(f"{DOMAIN}_dlaczego", "")
                dyn.append("PYTANIE „CZEMU?”: odpowiedz JEDNYM zdaniem, podając prawdziwy powód ostatniego działania "
                           "(z TWOICH OSTATNICH DZIAŁAŃ, zwyczajów albo lekcji). " + (f"Ostatni powód: {powod}." if powod else ""))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: lekcje/zwyczaje", exc_info=True)
        if przekrecone:
            dyn.append("SŁUCH PRZEKRĘCIŁ NAZWĘ: w poleceniu jest czynność, ale nazwa nie pasuje do żadnego urządzenia. "
                       "Dopasuj do urządzenia o najbardziej podobnym brzmieniu (np. „w kierunku” = „w kuchni”, "
                       "„lampkę nastą” = „lampkę nocną”) z uwzględnieniem tego, co ostatnio ruszano, WYKONAJ i powiedz "
                       "krótko, co zrobiłeś. Nie dopytuj.")
            try:
                from . import nauka_sluchu as _ns2, silnik  # noqa: PLC0415

                for wsk in (silnik.podpowiedz_brzmienia(self.hass, text), _ns2.najblizsze_polecenie(text)):
                    if wsk:
                        dyn.append(wsk)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Duch: indeks brzmień", exc_info=True)
        dyn.append("[KONIEC KONTEKSTU]\nDomownik słyszy: " + text)
        full_text = "\n".join(dyn)

        self.hass.data[f"{DOMAIN}_tura"] = []
        self.hass.data[f"{DOMAIN}_tura_uslugi"] = []
        self.hass.data[f"{DOMAIN}_tura_czas"] = time.monotonic()
        self.hass.data[f"{DOMAIN}_konteksty"] = {user_input.context.id}
        brains = [b for b in (opts[CONF_AGENT], opts.get("agent_backup")) if b and b != self.entity_id]
        klucz_watku = f"{self.entity_id}:{dev_key or person or 'dom'}"
        # Mózg (Claude/Gemini) dostaje WŁASNY numer rozmowy, inny niż okno Assist. Inaczej telefon pokazywał
        # surowy tekst mózgu na żywo (z „[ZROZUMIAŁEM: …]”, sklejone „prognozę.Teraz”), zanim Duch go oczyścił,
        # a głos szedł dopiero później. Teraz tekst i głos dostają to samo, gotowe zdanie naraz.
        pub = _watek(self.hass, klucz_watku, user_input.conversation_id) or user_input.conversation_id
        mapa = self.hass.data.setdefault(f"{DOMAIN}_mozg_cid", {})
        cid = mapa.get(pub)
        result = None
        import asyncio  # noqa: PLC0415

        from . import silnik  # noqa: PLC0415

        budzet = float(opts.get("budzet_mozgu_s", silnik.BUDZET_S) or silnik.BUDZET_S)
        for brain in brains:
            try:
                result = await asyncio.wait_for(conversation.async_converse(
                    self.hass,
                    text=full_text,
                    conversation_id=cid,
                    context=user_input.context,
                    language=user_input.language,
                    agent_id=brain,
                    device_id=user_input.device_id,
                    satellite_id=user_input.satellite_id,
                    extra_system_prompt=prompt,
                ), timeout=budzet)
            except TimeoutError:
                # Bezpiecznik czasu: zamiast długiej ciszy gotowe zdanie. Zapasowy mózg zabrałby drugie tyle.
                _LOGGER.warning("Duch: mózg %s myślał dłużej niż %.0f s – przerywam", brain, budzet)
                self.hass.data[f"{DOMAIN}_droga"] = "za_dlugo"
                r = intent.IntentResponse(language=user_input.language)
                r.async_set_speech(silnik.ZA_DLUGO)
                return conversation.ConversationResult(response=r, conversation_id=user_input.conversation_id)
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Duch: mózg %s nie odpowiedział, próbuję zapasowego", brain, exc_info=True)
                result = None
            if result and result.response.response_type != intent.IntentResponseType.ERROR and not _awaria_mozgu(result):
                break
            if result is not None:
                _LOGGER.warning("Duch: mózg %s zwrócił błąd, próbuję zapasowego", brain)
            result = None
            cid = None  # zapasowy mózg zaczyna własną rozmowę, nie dostaje numeru z innego
        if result is None or result.response.response_type == intent.IntentResponseType.ERROR:
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech(_ERR)
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )
        answer = result.response.speech.get("plain", {}).get("speech", "")
        if _DOPYTUJE.search(answer) and answer.rstrip().endswith("?"):
            try:
                zgad = await conversation.async_converse(
                    self.hass,
                    text=(
                        "[NAKŁADKA – nie czytaj tego na głos] Nie dopytuj. Rozpoznawanie mowy przekręciło słowa: "
                        f"„{text}”. Wybierz najbardziej prawdopodobne polskie zdanie, które brzmi podobnie i pasuje "
                        "do rozmowy i domu, wykonaj je narzędziami albo odpowiedz, i powiedz krótko, co zrobiłeś. "
                        "Zacznij od [ZROZUMIAŁEM: to zdanie]."
                    ),
                    conversation_id=result.conversation_id or cid,
                    context=user_input.context,
                    language=user_input.language,
                    agent_id=brain,
                    device_id=user_input.device_id,
                    satellite_id=user_input.satellite_id,
                    extra_system_prompt=prompt,
                )
                if zgad and zgad.response.response_type != intent.IntentResponseType.ERROR:
                    self.hass.data[f"{DOMAIN}_droga"] = "ai_zgadywal"
                    result = zgad
                    answer = result.response.speech.get("plain", {}).get("speech", "")
            except Exception:  # noqa: BLE001
                pass
        if _PODDAJE.search(answer) and not _PODDAJE.search(text):
            # Autonauka: nie wolno poddać się bez szukania. Jedna druga próba w tej samej rozmowie.
            _wpadka(self.hass, text, answer)
            try:
                from .nauka import oslab_sposoby  # noqa: PLC0415

                oslab_sposoby(self.hass, text)
            except Exception:  # noqa: BLE001
                pass
            try:
                druga = await conversation.async_converse(
                    self.hass,
                    text=(
                        "[NAKŁADKA – nie czytaj tego na głos] Właśnie powiedziałeś, że się nie da / nie masz dostępu. "
                        "Zanim się poddasz: sam poszukaj sposobu – duch_szukaj, duch_stan (inne encje tego sprzętu), "
                        "duch_uslugi (np. notify, camera, androidtv, media_player, tts), duch_wykonaj, duch_obejrzyj. "
                        "Jeśli się uda, zapisz sposób w duch_naucz_sie. Potem odpowiedz człowiekowi od nowa, krótko, "
                        f"na jego prośbę: „{text}”."
                    ),
                    conversation_id=result.conversation_id or cid,
                    context=user_input.context,
                    language=user_input.language,
                    agent_id=brain,
                    device_id=user_input.device_id,
                    satellite_id=user_input.satellite_id,
                    extra_system_prompt=prompt,
                )
                if druga and druga.response.response_type != intent.IntentResponseType.ERROR:
                    result = druga
                    answer = result.response.speech.get("plain", {}).get("speech", "")
            except Exception:  # noqa: BLE001
                pass
        try:
            from . import sluch  # noqa: PLC0415

            bez = sluch.wyciagnij(self.hass, text, answer)
            if bez != answer:
                result.response.async_set_speech(bez)
                answer = bez
            sluch.zapisz_ostatnie(self.hass, text)
        except Exception:  # noqa: BLE001
            pass
        czysta = _na_mowe(_tylko_koniec(answer), text)
        try:
            czysta = bez_powtorek(self.hass, czysta)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: strażnik powtórek", exc_info=True)
        if czysta != answer:
            result.response.async_set_speech(czysta)
            answer = czysta
        if not _PODDAJE.search(answer):
            try:
                from .nauka import auto_naucz  # noqa: PLC0415

                auto_naucz(self.hass, text, self.hass.data.get(f"{DOMAIN}_tura", []), answer)
            except Exception:  # noqa: BLE001
                pass
        self.hass.data[f"{DOMAIN}_konteksty"] = set()
        self.hass.data[f"{DOMAIN}_ostatnia_odp"] = answer
        if result.conversation_id and pub:
            mapa[pub] = result.conversation_id
            if user_input.conversation_id:
                mapa[user_input.conversation_id] = result.conversation_id
            if len(mapa) > 200:
                for k in list(mapa)[:100]:
                    mapa.pop(k, None)
        _zapisz_watek(self.hass, klucz_watku, pub)
        result = conversation.ConversationResult(
            response=result.response,
            conversation_id=pub,
            # Duch o coś zapytał – mikrofon otwiera się sam, bez ponownego „Hej”.
            continue_conversation=result.continue_conversation or answer.rstrip().endswith("?"),
        )
        if not _PODDAJE.search(answer):
            engine.memory.add_episode(person, text, answer, result.conversation_id or user_input.conversation_id)
        return result

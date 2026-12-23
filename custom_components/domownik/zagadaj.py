"""Rozmowa w obie strony: Duch sam zagaduje i da się z nim pogadać z telefonu poza domem.

- 💬 Odpisz z powiadomienia: każde powiadomienie-zagadanie ma pole „Odpisz”. Odpowiedź idzie do Ducha
  (ta sama rozmowa przez 30 min), a jego odpowiedź wraca powiadomieniem z kolejnym „Odpisz” – czat przez
  powiadomienia, działa poza domem.
- 🙋 Sam zagaduje: najwyżej kilka razy dziennie w dobrym momencie (ktoś wrócił do domu, spokojny wieczór,
  długo cisza), nigdy w nocy, gdy ktoś śpi albo ogląda film. Temat z życia domu: niedokończony wątek, coś z dnia,
  pogoda pod plany, pamiętnik, pomysł dnia, ciekawostka. W domu – głośnik Nabu pyta i czeka na odpowiedź;
  poza domem – telefon.
- 📈 Uczy się z reakcji: odpowiedź = częściej o tej porze, cisza = rzadziej, „nie teraz / cicho” = dużo rzadziej.
"""

from __future__ import annotations

import logging
import random
import time
from datetime import timedelta

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_K = f"{DOMAIN}_zagadaj"
ROZMOWA_S = 1800
_NIE_TERAZ = ("nie teraz", "cicho", "daj spok", "nie chce", "nie chcę", "później", "pozniej", "zajęty", "zajety")

TEMATY = (
    "wróć do niedokończonej sprawy z WĄTKÓW (zapytaj, jak się skończyło)",
    "skomentuj coś, co się dziś działo w domu, i zapytaj o to",
    "zapytaj, jak minął dzień, ale konkretnie – nawiąż do tego, co wiesz o tej osobie",
    "powiedz krótką ciekawostkę pasującą do pory roku albo dnia i zapytaj o zdanie",
    "zaproponuj coś miłego na wieczór (film, muzyka, ciepło w domu) i zapytaj, czy pasuje",
    "podziel się jedną własną myślą z pamiętnika i zapytaj, co on na to",
    "zapytaj o plany na jutro i powiedz, co pomoże w domu (pogoda, budzik, ciepło)",
)


def _st(hass) -> dict:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("zagadaj", {"chec": {}, "dzis": {}, "ostatnio": None})


def _osoba_telefonu(hass, svc: str) -> tuple[str | None, str | None]:
    """notify.mobile_app_darek → ('Darek', user_id)."""
    klucz = svc.removeprefix("notify.").removeprefix("mobile_app_")
    for p in hass.states.async_all("person"):
        trackers = p.attributes.get("device_trackers") or []
        if any(klucz in t for t in trackers) or klucz in p.entity_id:
            return p.name, p.attributes.get("user_id")
    return None, None


def chec(st: dict, godzina: int) -> float:
    """Wyuczona chęć rozmowy o tej porze (0.1–3.0, start 1.0)."""
    return float(st.setdefault("chec", {}).get(str(godzina), 1.0))


def ucz(st: dict, godzina: int, reakcja: str) -> None:
    c = chec(st, godzina)
    zmiana = {"odpowiedz": 1.25, "cisza": 0.85, "nie_teraz": 0.5}[reakcja]
    st["chec"][str(godzina)] = round(min(3.0, max(0.1, c * zmiana)), 3)


def limit_dzienny(st: dict, godzina: int) -> int:
    c = chec(st, godzina)
    return 0 if c < 0.3 else 1 if c < 1.1 else 2 if c < 2.0 else 3


def dobry_moment(hass, eng) -> bool:
    from . import noc  # noqa: PLC0415
    from .proactive import in_quiet_hours, someone_busy  # noqa: PLC0415

    o = eng.options
    if noc.cicho_teraz(hass, in_quiet_hours(o["quiet_start"], o["quiet_end"])):
        return False
    if someone_busy(hass):
        return False
    from .rece import _store  # noqa: PLC0415

    if _store(hass).get("spokoj_do"):  # „daj mi spokój” do końca dnia
        return False
    h = dt_util.now().hour
    return 8 <= h < 22


async def _wyslij_telefon(hass, eng, tekst: str) -> None:
    svc = eng.options.get("notify_service")
    if not svc:
        return
    await hass.services.async_call("notify", svc.removeprefix("notify."), {
        "title": eng.options.get("name", "Duch"), "message": tekst,
        "data": {"tag": f"{DOMAIN}_rozmowa", "actions": [{"action": "REPLY", "title": "💬 Odpisz", "behavior": "textInput"}]},
    })


async def zagadaj(hass: HomeAssistant, powod: str = "", wymus: bool = False) -> str | None:
    """Ułóż jedno zagadanie w charakterze Ducha i wyślij tam, gdzie jest rozmówca."""
    from . import kronika, nabu  # noqa: PLC0415
    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    if eng is None or eng.options.get("zagaduje", True) is False:
        return None
    st = _st(hass)
    teraz = dt_util.now()
    dzis = teraz.date().isoformat()
    if not wymus:
        if not dobry_moment(hass, eng):
            return None
        ile = st.setdefault("dzis", {}).get(dzis, 0)
        if ile >= limit_dzienny(st, teraz.hour):
            return None
        if (ost := st.get("ostatnio")) and time.time() - ost.get("t", 0) < 3 * 3600:
            return None
    kto, _uid = _osoba_telefonu(hass, eng.options.get("notify_service") or "")
    kontekst = ""
    try:
        kontekst = kronika.do_rozmowy(hass, kto, random.Random())
    except Exception:  # noqa: BLE001
        _LOGGER.debug("zagadaj: kontekst", exc_info=True)
    pogoda = ""
    if w := next(iter(hass.states.async_all("weather")), None):
        pogoda = f"Pogoda: {w.state}, {w.attributes.get('temperature')}°."
    temat = random.choice(TEMATY)
    fakty = (
        f"Sam z siebie ZAGADUJESZ {kto or 'domownika'} (on nic nie pytał). {powod} Teraz {teraz:%H:%M}. {pogoda}\n"
        f"{kontekst}\nPomysł na temat: {temat}.\nNapisz 1–2 krótkie zdania jak żywy kumpel, z jednym pytaniem na "
        "końcu, na które łatwo odpowiedzieć. Bez powitań typu „Cześć, tu Duch”, bez list, bez emotek."
    )
    tekst = (await eng.say(fakty, "") or "").strip()
    if not tekst:
        return None
    st["dzis"] = {dzis: st.get("dzis", {}).get(dzis, 0) + 1}
    st["ostatnio"] = {"t": time.time(), "godz": teraz.hour, "tekst": tekst, "odpowiedz": False}
    eng.memory.save()
    w_domu = False
    if kto and (p := next((x for x in hass.states.async_all("person") if x.name == kto), None)):
        w_domu = p.state == "home"
    zrobione = False
    if w_domu and eng.options.get("nabu_pytania", True):
        for g in nabu.znajdz(hass).values():
            s = hass.states.get(g["satelita"])
            if s and s.state == "idle":
                try:
                    await hass.services.async_call("assist_satellite", "start_conversation", {
                        "entity_id": g["satelita"], "start_message": tekst, "preannounce": False})
                    zrobione = True
                    break
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("zagadaj: Nabu", exc_info=True)
    if not zrobione:
        await _wyslij_telefon(hass, eng, tekst)
    _rozmowa(hass)["cid"] = None
    _rozmowa(hass)["t"] = time.time()
    _rozmowa(hass)["zaczal"] = tekst
    return tekst


def _rozmowa(hass) -> dict:
    return hass.data.setdefault(f"{_K}_rozmowa", {"cid": None, "t": 0, "zaczal": ""})


def _agent(hass, eng) -> str | None:
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    for e in er.async_get(hass).entities.values():
        if e.config_entry_id == eng.entry.entry_id and e.domain == "conversation":
            return e.entity_id
    return None


async def odpowiedz_z_telefonu(hass: HomeAssistant, tekst: str) -> None:
    from homeassistant.components import conversation  # noqa: PLC0415

    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    if eng is None or not tekst.strip():
        return
    st = _st(hass)
    if (ost := st.get("ostatnio")) and not ost.get("odpowiedz") and time.time() - ost.get("t", 0) < 3 * 3600:
        ost["odpowiedz"] = True
        ucz(st, ost.get("godz", dt_util.now().hour),
            "nie_teraz" if any(x in tekst.lower() for x in _NIE_TERAZ) else "odpowiedz")
        eng.memory.save()
    r = _rozmowa(hass)
    if time.time() - r.get("t", 0) > ROZMOWA_S:
        r["cid"] = None
    kto, uid = _osoba_telefonu(hass, eng.options.get("notify_service") or "")
    wstep = ""
    if r.get("zaczal") and not r.get("cid"):
        wstep = f"(Odpowiada na Twoje zagadanie z telefonu: „{r['zaczal']}”) "
    agent = _agent(hass, eng)
    if not agent:
        return
    try:
        wynik = await conversation.async_converse(
            hass, text=wstep + tekst, conversation_id=r.get("cid"), context=Context(user_id=uid),
            language="pl", agent_id=agent)
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Duch: odpowiedź z telefonu nie przeszła", exc_info=True)
        return
    r["cid"], r["t"] = wynik.conversation_id, time.time()
    mowa = (wynik.response.speech.get("plain") or {}).get("speech") or ""
    if mowa:
        from .polszczyzna import oczysc_dla  # noqa: PLC0415

        await _wyslij_telefon(hass, eng, oczysc_dla(hass, mowa))


@callback
def async_start(hass: HomeAssistant) -> None:
    if hass.data.get(f"{_K}_unsub"):
        return

    @callback
    def _akcja(event):
        d = event.data
        if d.get("action") != "REPLY" or not (t := d.get("reply_text")):
            return
        if (tag := d.get("tag")) and not str(tag).startswith(DOMAIN):
            return
        hass.async_create_task(odpowiedz_z_telefonu(hass, str(t)))

    async def _co_kwadrans(_now=None):
        st = _st(hass)
        # brak odpowiedzi przez 2 h = cisza (uczy się, że o tej porze nie warto)
        if (ost := st.get("ostatnio")) and not ost.get("odpowiedz") and not ost.get("ocenione") \
                and time.time() - ost.get("t", 0) > 7200:
            ost["ocenione"] = True
            ucz(st, ost.get("godz", 12), "cisza")
        h = dt_util.now().hour
        if h in (18, 19, 20) and random.random() < 0.12:  # spokojny wieczór
            try:
                await zagadaj(hass, "Jest spokojny wieczór.")
            except Exception:  # noqa: BLE001
                _LOGGER.debug("zagadaj: wieczór", exc_info=True)

    @callback
    def _powrot(event):
        nowy, stary = event.data.get("new_state"), event.data.get("old_state")
        if nowy and stary and nowy.state == "home" and stary.state not in ("home", "unknown", "unavailable"):
            async def _po(_now=None):
                try:
                    await zagadaj(hass, f"{nowy.name} właśnie wrócił do domu (10 minut temu) – możesz nawiązać do powrotu.")
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("zagadaj: powrót", exc_info=True)

            from homeassistant.helpers.event import async_call_later  # noqa: PLC0415

            async_call_later(hass, 600, _po)

    osoby = [p.entity_id for p in hass.states.async_all("person")]
    u = [hass.bus.async_listen("mobile_app_notification_action", _akcja),
         async_track_time_interval(hass, _co_kwadrans, timedelta(minutes=15))]
    if osoby:
        u.append(async_track_state_change_event(hass, osoby, _powrot))

    def _stop():
        for f in u:
            f()

    hass.data[f"{_K}_unsub"] = _stop


@callback
def async_stop(hass: HomeAssistant) -> None:
    if f := hass.data.pop(f"{_K}_unsub", None):
        f()


import voluptuous as vol  # noqa: E402
from homeassistant.helpers import llm  # noqa: E402


class Zagaduj(llm.Tool):
    name = "duch_zagaduj"
    description = (
        "Twoje zagadywanie z własnej inicjatywy. akcja=teraz: za `za_minut` minut (domyślnie 1) sam napiszesz do "
        "rozmówcy na telefon z polem „Odpisz” i dalej pogadacie przez powiadomienia (np. „napisz do mnie za minutę”, "
        "„zagadaj mnie, jak będę w drodze”). akcja=czesciej / rzadziej: domownik chce, żebyś zagadywał częściej "
        "albo rzadziej. akcja=stan: jak często teraz zagadujesz."
    )
    parameters = vol.Schema({vol.Required("akcja"): vol.In(["teraz", "czesciej", "rzadziej", "stan"]),
                             vol.Optional("za_minut"): vol.Coerce(int), vol.Optional("o_czym"): str})

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        st = _st(hass)
        h = dt_util.now().hour
        if a["akcja"] == "teraz":
            za = max(0, min(int(a.get("za_minut") or 1), 180))
            powod = f"Sam o to prosił („napisz do mnie”). {('Temat: ' + a['o_czym']) if a.get('o_czym') else ''}"

            async def _pozniej(_now=None):
                try:
                    tekst = await zagadaj(hass, powod, wymus=True)
                    if tekst is None:
                        _LOGGER.debug("zagadaj: nic nie wyszło")
                except Exception:  # noqa: BLE001
                    _LOGGER.warning("Duch: zagadanie nie wyszło", exc_info=True)

            from homeassistant.helpers.event import async_call_later  # noqa: PLC0415

            async_call_later(hass, za * 60 + 5, _pozniej)
            return {"ok": f"za {za} min napiszesz na telefon; odpowiedź z powiadomienia wróci do Ciebie"}
        if a["akcja"] in ("czesciej", "rzadziej"):
            for g in range(24):
                ucz(st, g, "odpowiedz" if a["akcja"] == "czesciej" else "nie_teraz")
        return {"chec_o_tej_porze": chec(st, h), "dzis_razy": limit_dzienny(st, h),
                "zasada": "nigdy w nocy, przy filmie ani gdy ktoś śpi"}


NARZEDZIA = [Zagaduj]

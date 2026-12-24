"""Internet dzieci głosem: zablokuj od razu, odblokuj tylko po PIN-ie wpisanym w telefonie Darka.

Zasady (Dariusz 23.12/24.12):
- „zablokuj / wyłącz internet Kubie” – od razu, dla każdego domownika;
- „odblokuj / włącz / daj internet Kubie (na godzinę)” – Duch wysyła na telefon Darka powiadomienie
  z polem „Wpisz PIN”; dopiero poprawny PIN odblokowuje, na podany czas (domyślnie 1 godzina),
  potem Duch sam przywraca poprzednie ustawienie (blokada albo harmonogram);
- PIN ustawia sam Darek w pomocniku „🔐 PIN internetu dzieci” – nigdy w kodzie ani na czacie;
- AI nie ma dostępu do tych ustawień (encje nie są wystawione dla Assist).
"""
from __future__ import annotations

import logging
import re
import secrets
from datetime import timedelta

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

PIN_ENCJA = "input_text.pin_internetu_dzieci"
POWIADOM = "notify.mobile_app_darek"
_AKCJA = "DUCH_PIN_"
_K = "domownik_internet"

_DZIECI = {"kub": ("kub",), "tom": ("tom",)}
_IMIE = re.compile(r"\b(kub\w*|tom\w*|tomk\w*)", re.I)
_WSZYSCY = re.compile(r"\b(wszyst\w*|ws\w{0,3}kie\w*|wszędzie|dzieci\w*|chłopak\w*|obu|obydw\w*)", re.I)
_DZIS = re.compile(r"\b(dzi[śs]\w*|do wieczora|do końca dnia|na dziś)", re.I)
_ODBLOKUJ = r"odblokuj|odblokować|włącz|włączyć|daj|dać|przywróć|dodaj|puść"
_ZABLOKUJ = r"zablokuj|zablokować|zablokuj|blokuj|wyłącz|wyłączyć|zabierz|odetnij|odciąć"
# „internet” z literówkami („intetnet”, „intrenet”, „internetu”) i „neta/wifi”
_NET = r"(?:i[nm]\w{1,4}n[ea]t\w*|neta?\b|necie\b|wi-?fi\w*)"
_WZOR = re.compile(rf"\b(?P<co>{_ODBLOKUJ}|{_ZABLOKUJ})\b.*\b{_NET}", re.I)
_WZOR2 = re.compile(rf"\b{_NET}.*\b(?P<co>{_ODBLOKUJ}|{_ZABLOKUJ})\b", re.I)
_CZAS = re.compile(r"\bna\s+(?:(?P<n>\d+)\s*(?P<j>min\w*|godz\w*|h\b)|(?P<pol>pół godziny)|(?P<g>godzinę|godzinkę)"
                   r"|(?P<dwie>dwie godziny|2 godziny))", re.I)


def _czasownik(t: str) -> str | None:
    """„odblokuj” / „zablokuj” także z literówkami („oblikuj”, „ocblikuj”, „zablokój”)."""
    import difflib  # noqa: PLC0415

    for w in re.findall(r"[a-ząćęłńóśźż]+", (t or "").lower()):
        if re.fullmatch(_ODBLOKUJ, w):
            return "odblokuj"
        if re.fullmatch(_ZABLOKUJ, w):
            return "zablokuj"
        if len(w) >= 5:
            o = difflib.SequenceMatcher(None, w, "odblokuj").ratio()
            z = difflib.SequenceMatcher(None, w, "zablokuj").ratio()
            if max(o, z) >= 0.62:
                return "odblokuj" if o >= z else "zablokuj"
    return None


_PIN = re.compile(r"\bpin\w*", re.I)


def pasuje(text: str) -> bool:
    t = text or ""
    if _PIN.search(t) and not re.search(r"\b(alarm\w*|zam\w*|drzwi|bram\w*)\b", t, re.I):
        return True
    cz = _czasownik(t)
    if cz and re.search(rf"\b{_NET}", t, re.I) and not re.search(r"\b(radi\w*|muzyk\w*|telewiz\w*|tv)\b", t, re.I):
        return True
    if cz in ("odblokuj", "zablokuj") and _IMIE.search(t) and not re.search(r"\b(drzwi|zam\w*|bram\w*|ekran)\b", t, re.I):
        return True
    # bez imienia = wszystkie urządzenia dzieci (internet to nigdy prąd w gniazdku)
    if re.search(r"\b(radi\w*|muzyk\w*|telewiz\w*|tv)\b", t, re.I):
        return False
    if _WZOR.search(t) or _WZOR2.search(t):
        return True
    # samo „odblokuj” / „zablokuj” (ew. „wszystko”, „to”) = internet dzieci
    if re.fullmatch(r"\W*(odblokuj|zablokuj|blokuj|odblokować|zablokować)(\s+(wszystko|wszystkich|to|go|ich))?\W*", t, re.I):
        return True
    # „odblokuj u Kuby” / „zablokuj Tomkowi” – bez słowa internet, ale z imieniem dziecka
    return bool(re.search(r"\b(odblokuj\w*|zablokuj\w*|blokuj\w*|odetnij)\b", t, re.I) and _IMIE.search(t)
                and not re.search(r"\b(drzwi|zam\w*|bram\w*|telefon zgubi|ekran)\b", t, re.I))


def _minuty(text: str) -> int:
    m = _CZAS.search(text or "")
    if not m:
        return 60
    if m["pol"]:
        return 30
    if m["g"]:
        return 60
    if m["dwie"]:
        return 120
    n = int(m["n"])
    return n * 60 if m["j"].lower().startswith(("godz", "h")) else n


def _cele(hass: HomeAssistant, text: str) -> list[str]:
    t = (text or "").lower()
    imie = _IMIE.search(t)
    dzieci = [s for s in hass.states.async_all("select") if s.entity_id.endswith("_parental_control")]
    if not imie:
        # „wszystkim / dzieciom” – wszystkie urządzenia z kontrolą rodzicielską (nigdy cały router)
        return [s.entity_id for s in dzieci]
    rdzen = "tom" if imie[1].startswith("tom") else "kub"
    wszystkie = [s for s in dzieci if rdzen in (s.entity_id + " " + (s.name or "")).lower()]
    if "komputer" in t or "laptop" in t or "pc" in t.split():
        wybrane = [s for s in wszystkie if "komputer" in s.entity_id]
        if "wifi" in t or "wi-fi" in t:
            wybrane = [s for s in wybrane if "wifi" in s.entity_id] or wybrane
        wszystkie = wybrane or wszystkie
    elif ("wifi" in t or "wi-fi" in t) and [s for s in wszystkie if "wifi" in s.entity_id]:
        wszystkie = [s for s in wszystkie if "wifi" in s.entity_id]
    elif "telefon" in t or "komórk" in t or "smartfon" in t:
        wszystkie = [s for s in wszystkie if "komputer" not in s.entity_id] or wszystkie
    return [s.entity_id for s in wszystkie]


def _kto(text: str) -> str:
    imie = _IMIE.search((text or "").lower())
    if not imie:
        return "Dzieci"
    return "Tomek" if imie[1].startswith("tom") else "Kuba"


def _stan(hass) -> dict:
    return hass.data.setdefault(_K, {"czeka": {}, "powroty": {}, "store": None})


async def _zapisz(hass) -> None:
    st = _stan(hass)
    if st["store"] is None:
        st["store"] = Store(hass, 1, _K)
    await st["store"].async_save({"powroty": st["powroty"]})


async def _ustaw(hass, cele: list[str], opcja: str) -> None:
    for eid in cele:
        await hass.services.async_call("select", "select_option", {"entity_id": eid, "option": opcja}, blocking=True)


async def obsluz(hass: HomeAssistant, text: str, kto_mowi: str | None = None) -> str:
    """Zwraca zdanie dla Ducha."""
    m_ = _WZOR.search(text) or _WZOR2.search(text)
    co = m_["co"].lower() if m_ else (_czasownik(text) or "odblokuj")
    if co == "odblokuj":
        co = "odblokuj"
    st0 = _stan(hass)
    if not m_ and _PIN.search(text) and not _czasownik(text):
        # „nie widzę pinu”, „wyślij PIN” – ponów ostatnią prośbę albo odblokuj dzieci
        co = "odblokuj"
    cele = _cele(hass, text)
    kto = _kto(text)
    if not cele:
        return "Nie widzę tu urządzenia z kontrolą internetu."
    if re.match(_ZABLOKUJ, co):
        st = _stan(hass)
        dzis = bool(_DZIS.search(text))
        koniec = dt_util.as_utc(dt_util.now().replace(hour=23, minute=59, second=0, microsecond=0))
        for eid in cele:
            st["powroty"].pop(eid, None)
            s_ = hass.states.get(eid)
            if dzis and s_ and s_.state in ("schedule", "off"):
                # „dzisiaj” = do końca dnia, potem wraca poprzednie ustawienie (np. harmonogram)
                st["powroty"][eid] = {"opcja": s_.state, "kiedy": koniec.isoformat()}
                _zaplanuj(hass, eid, koniec)
        await _zapisz(hass)
        await _ustaw(hass, cele, "block")
        kiedy = " do końca dnia" if dzis else ""
        return f"Zablokowane{kiedy}. {kto} nie {'mają' if kto == 'Dzieci' else 'ma'} internetu."
    pin = hass.states.get(PIN_ENCJA)
    if pin is None or not (pin.state or "").strip() or pin.state in ("unknown", "unavailable"):
        return "Najpierw ustaw PIN w pomocniku PIN internetu dzieci, wtedy odblokuję."
    minuty = _minuty(text)
    nr = secrets.token_hex(4)
    _stan(hass)["czeka"][nr] = {"cele": cele, "minuty": minuty, "kto": kto, "proby": 0,
                                "do": (dt_util.utcnow() + timedelta(minutes=5)).isoformat()}
    domena, _, usl = POWIADOM.partition(".")
    czas = f"{minuty} min" if minuty < 60 or minuty % 60 else f"{minuty // 60} godz."
    await hass.services.async_call(domena, usl, {
        "title": "🔐 Internet dzieci",
        "message": f"Odblokować internet: {kto}, na {czas}? Wpisz PIN.",
        "data": {"tag": f"duch_pin_{nr}", "actions": [
            {"action": f"{_AKCJA}{nr}", "title": "Wpisz PIN", "behavior": "textInput"}]},
    }, blocking=False)
    if (kto_mowi or "").lower().startswith("dar"):
        return "Wysłałem Ci prośbę o PIN na telefon. Wpisz go w powiadomieniu, a odblokuję."
    return "Wysłałem prośbę o PIN na telefon Darka. Odblokuję, jak go wpisze."


async def _powrot(hass, eid: str) -> None:
    st = _stan(hass)
    p = st["powroty"].pop(eid, None)
    await _zapisz(hass)
    if p:
        try:
            await _ustaw(hass, [eid], p["opcja"])
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Internet dzieci: nie udało się przywrócić %s", eid, exc_info=True)


def _zaplanuj(hass, eid: str, kiedy) -> None:
    @callback
    def _cb(_now):
        hass.async_create_task(_powrot(hass, eid))

    async_track_point_in_utc_time(hass, _cb, kiedy)


async def _na_akcje(hass: HomeAssistant, event: Event) -> None:
    akcja = str(event.data.get("action", ""))
    if not akcja.startswith(_AKCJA):
        return
    nr = akcja[len(_AKCJA):]
    st = _stan(hass)
    prosba = st["czeka"].get(nr)
    domena, _, usl = POWIADOM.partition(".")
    if not prosba or dt_util.parse_datetime(prosba["do"]) < dt_util.utcnow():
        st["czeka"].pop(nr, None)
        await hass.services.async_call(domena, usl, {"title": "🔐 Internet dzieci",
                                                     "message": "Prośba wygasła. Powiedz jeszcze raz."}, blocking=False)
        return
    pin = hass.states.get(PIN_ENCJA)
    wpisany = str(event.data.get("reply_text") or "").strip()
    if not pin or not wpisany or not secrets.compare_digest(wpisany, (pin.state or "").strip()):
        prosba["proby"] += 1
        if prosba["proby"] >= 3:
            st["czeka"].pop(nr, None)
            msg = "Zły PIN 3 razy. Internet zostaje zablokowany."
        else:
            msg = "Zły PIN. Internet zostaje zablokowany."
        await hass.services.async_call(domena, usl, {"title": "🔐 Internet dzieci", "message": msg}, blocking=False)
        return
    st["czeka"].pop(nr, None)
    kiedy = dt_util.utcnow() + timedelta(minutes=prosba["minuty"])
    for eid in prosba["cele"]:
        s = hass.states.get(eid)
        poprzednio = st["powroty"].get(eid, {}).get("opcja") or (s.state if s and s.state in ("block", "schedule") else "block")
        st["powroty"][eid] = {"opcja": poprzednio, "kiedy": kiedy.isoformat()}
        _zaplanuj(hass, eid, kiedy)
    await _zapisz(hass)
    await _ustaw(hass, prosba["cele"], "off")
    m = prosba["minuty"]
    await hass.services.async_call(domena, usl, {
        "title": "🔐 Internet dzieci",
        "message": f"Odblokowane: {prosba['kto']}, na {m} min. Potem sam zablokuję z powrotem."}, blocking=False)


async def async_setup(hass: HomeAssistant) -> None:
    """Raz na całe HA: nasłuch odpowiedzi z telefonu i przywracanie blokad po restarcie."""
    st = _stan(hass)
    if st.get("gotowe"):
        return
    st["gotowe"] = True
    st["store"] = Store(hass, 1, _K)
    dane = await st["store"].async_load() or {}
    st["powroty"] = dane.get("powroty", {})
    teraz = dt_util.utcnow()
    for eid, p in list(st["powroty"].items()):
        kiedy = dt_util.parse_datetime(p.get("kiedy", "")) or teraz
        if kiedy <= teraz:
            hass.async_create_task(_powrot(hass, eid))
        else:
            _zaplanuj(hass, eid, kiedy)

    async def _sluchaj(event: Event) -> None:
        try:
            await _na_akcje(hass, event)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Internet dzieci: błąd obsługi PIN-u", exc_info=True)

    hass.bus.async_listen("mobile_app_notification_action", _sluchaj)

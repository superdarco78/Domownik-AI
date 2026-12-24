"""🔵 Nabu (Home Assistant Voice PE) jako ciało Ducha.

Duch sam znajduje każdy głośnik Voice PE w HA (po encjach urządzenia) i daje mu:
- gesty przycisku: 2× światło w pokoju, 3× „dobranoc”, długo = cisza w całym domu,
- ściszanie muzyki i TV w pokoju, gdy Nabu słucha (potem przywraca),
- alarm: czerwony pierścień i dzwonek przy dymie, zalaniu, gazie, alarmie (zawsze, także nocą),
- budzik i przypomnienie dzwoniące na samym Nabu,
- pokrętło z trybami (głośność / światło / grzanie) – gdy firmware Ducha ma zdarzenie „Pokrętło”,
- głosem: wycisz mikrofon, blokada przed dziećmi, czułość słowa budzenia, tryb pokrętła, znajdź telefon.

Pomysły (bez kodu): Pivot (A. Merritt) – tryby pokrętła i blokada; VoicePort (ringind) i
HowlingCoder voice-pe-blueprints – ściszanie i „znajdź telefon”; pockleberry-alarms – budzik na
urządzeniu. Wykonanie własne.
"""

from __future__ import annotations

import asyncio
import logging
import time

import voluptuous as vol
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_KLUCZ = f"{DOMAIN}_nabu"
TRYBY = ("głośność", "światło", "grzanie", "tv", "rolety", "sceny")
KOLOR_TRYBU = {"światło": (255, 190, 70), "grzanie": (255, 70, 40), "głośność": (60, 140, 255),
               "tv": (150, 80, 255), "rolety": (50, 215, 100), "sceny": (255, 255, 255)}
# opcja selecta „🎛️ Pokrętło steruje teraz” (firmware 3.3) ↔ tryb Ducha
BANK = {"Głośność Nabu": "głośność", "Światło": "światło", "Grzanie": "grzanie", "Głośność TV": "tv", "Rolety": "rolety", "Sceny": "sceny"}
ALARMOWE_KLASY = {"smoke", "gas", "carbon_monoxide", "moisture"}
SCISZ_DO = 0.3

# nazwy encji z oficjalnego firmware Voice PE (original_name) → nasza rola
ROLE = {
    "button press": "przycisk", "led ring": "pierscien", "mute": "mute", "timer ringing": "dzwonek",
    "disable physical controls": "blokada", "wake word sensitivity": "czulosc",
    "pokrętło": "pokretlo", "pokretlo": "pokretlo", "pokrętło dla ducha": "tryb_pokretla", "poziom ducha": "poziom",
    # firmware Ducha 2 (budzik i noc w samym urządzeniu – działają też bez HA)
    "⏰ zadzwoń teraz (test budzika)": "dzwon_btn", "🌙 tryb nocny (ciszej i bez dźwięku budzenia)": "noc_fw",
    # firmware 3.3: gesty z wyborem, banki pokrętła, budzik od Ducha
    "👆 przycisk 2× robi": "gest_2x", "👆 przycisk 3× robi": "gest_3x", "👆 przycisk przytrzymany robi": "gest_dlugo",
    "🎛️ pokrętło steruje teraz": "bank", "⏰ budzik – zdarzenie": "budzik_ev", "⏰ budzik – czym budzi": "budzik_czym",
    "⏰ budzik – duch właśnie budzi": "duch_budzi", "⏰ drzemka teraz": "drzemka_btn", "⏰ wyłącz budzik teraz": "wylacz_btn",
    "👆 klik pokrętła zmienia tryb (rozmowa tylko głosem)": "klik_tryb",
    "🌙 głośność w nocy": "glos_noc",
    "🌫️ szum do spania": "szum_sw", "🕯️ lampka nocna (pierścień, ciepłe światło)": "lampka_sw", "⏰ budzik włączony": "budzik_sw",
}
_DOMENA_ROLI = {"przycisk": "event", "pokretlo": "event", "budzik_ev": "event", "pierscien": "light", "czulosc": "select",
                "gest_2x": "select", "gest_3x": "select", "gest_dlugo": "select", "bank": "select", "budzik_czym": "select",
                "poziom": "number", "glos_noc": "number", "dzwon_btn": "button", "drzemka_btn": "button", "wylacz_btn": "button"}


def _st(hass) -> dict:
    return hass.data.setdefault(_KLUCZ, {"glosniki": {}, "sciszone": {}, "unsub": [], "tryb": {}, "alarm": False, "budzik": {}, "dlugo": {}})


def znajdz(hass: HomeAssistant) -> dict[str, dict]:
    """satelita → {rola: encja, 'media': …, 'pokoj': area_id}."""
    ent, dev = er.async_get(hass), dr.async_get(hass)
    out: dict[str, dict] = {}
    for st in hass.states.async_all("assist_satellite"):
        e = ent.async_get(st.entity_id)
        if not e or not e.device_id:
            continue
        d = dev.async_get(e.device_id)
        g = {"satelita": st.entity_id, "pokoj": e.area_id or (d.area_id if d else None), "device_id": e.device_id}
        for x in er.async_entries_for_device(ent, e.device_id, include_disabled_entities=True):
            nazwa = (x.original_name or x.name or "").strip().lower()
            if x.domain == "media_player":
                g["media"] = x.entity_id
            if (rola := ROLE.get(nazwa)) and x.entity_id.split(".")[0] == _DOMENA_ROLI.get(rola, "switch"):
                g[rola] = x.entity_id
                if x.disabled_by:
                    g.setdefault("wylaczone", []).append(x.entity_id)
        if "przycisk" in g or "pierscien" in g:
            out[st.entity_id] = g
    return out


def _pokoj(hass, eid: str) -> str | None:
    ent, dev = er.async_get(hass), dr.async_get(hass)
    e = ent.async_get(eid)
    if not e:
        return None
    if e.area_id:
        return e.area_id
    d = dev.async_get(e.device_id) if e.device_id else None
    return d.area_id if d else None


def _w_pokoju(hass, domena: str, pokoj: str | None, bez: set[str] = frozenset()) -> list[str]:
    if not pokoj:
        return []
    return [s.entity_id for s in hass.states.async_all(domena)
            if s.entity_id not in bez and s.state not in ("unavailable", "unknown") and _pokoj(hass, s.entity_id) == pokoj]


_LOGIKA_GRZANIA = {"versatile_thermostat", "better_thermostat", "generic_thermostat", "group", "template"}


def _auto(hass, domena: str, pokoj: str | None, bez: set[str] = frozenset()) -> list[str]:
    """Urządzenia trybu dobrane same (gdy w Duchu nic nie wybrano): bez diagnostyki, pierścieni głośników i routera;
    grzanie = termostat „logiczny” pokoju (np. VTherm), a nie głowice pod nim; rolety = grupa pokoju, jeśli jest."""
    reg = er.async_get(hass)
    sat_dev = {e.device_id for e in reg.entities.values() if e.domain == "assist_satellite" and e.device_id}
    out = []
    for eid in _w_pokoju(hass, domena, pokoj, bez):
        e = reg.async_get(eid)
        if e and (e.entity_category or e.hidden_by or e.device_id in sat_dev or e.platform in ("asuswrt", "awtrix")):
            continue
        out.append(eid)
    if domena in ("climate", "cover"):
        lep = [x for x in out if (e := reg.async_get(x)) and e.platform in (_LOGIKA_GRZANIA if domena == "climate" else {"group", "template"})]
        if lep:
            return lep
    return out


async def _usluga(hass, domena, usluga, dane) -> None:
    try:
        await hass.services.async_call(domena, usluga, dane, blocking=False)
    except Exception:
        _LOGGER.debug("Nabu: %s.%s nie wyszło", domena, usluga, exc_info=True)


async def _blysk(hass, g: dict, kolor, poziom=100, na_s: float = 2.0) -> None:
    """Pokazuje kolor funkcji i poziom na pierścieniu, potem wraca do poprzedniego koloru (nim Nabu
    rysuje też animacje słuchania, więc trzeba go oddać). Z firmware Ducha: wskaźnik z N diod."""
    if not (p := g.get("pierscien")) or _st(hass)["alarm"]:
        return
    przed = hass.states.get(p)
    stare = {k: przed.attributes[k] for k in ("rgb_color", "brightness") if przed and przed.attributes.get(k) is not None}
    poziom = int(max(0, min(100, poziom)))
    jasnosc_nocna = 12 if _noc(hass) else None  # nocą pierścień tylko się tli
    if n := g.get("poziom"):
        await _usluga(hass, "number", "set_value", {"entity_id": n, "value": poziom})
        await _usluga(hass, "light", "turn_on", {"entity_id": p, "rgb_color": list(kolor), "brightness_pct": jasnosc_nocna or 100,
                                                 "effect": "Wskaźnik Ducha"})
    else:
        await _usluga(hass, "light", "turn_on", {"entity_id": p, "rgb_color": list(kolor),
                                                 "brightness_pct": min(jasnosc_nocna or 100, max(5, poziom))})
    await asyncio.sleep(na_s)
    if _st(hass)["alarm"]:
        return
    if stare:
        await _usluga(hass, "light", "turn_on", {"entity_id": p, **stare, "effect": "None"} if g.get("poziom") else {"entity_id": p, **stare})
    # Dariusz 24.12: w spoczynku pierścień ZGASZONY. Nakładające się błyski widziały „on” od poprzedniego
    # i zostawiały pierścień świecący (żółty po światłach) – gaś zawsze, chyba że świeciła lampka nocna.
    lampka = next((s for s in hass.states.async_all("switch") if "lampka_nocna_pierscien" in s.entity_id), None)
    if not (lampka and lampka.state == "on"):
        await _usluga(hass, "light", "turn_off", {"entity_id": p})


def pokaz(hass, kolor, poziom, satelita: str | None = None, wszystkie: bool = False) -> None:
    """Dla innych modułów: pokaż kolor+poziom na Nabu, który rozmawiał ostatnio (albo wszystkich)."""
    gl = znajdz(hass)
    sat = None if wszystkie else (satelita or hass.data.get(f"{DOMAIN}_nabu_rozmowa"))
    for g in ([gl[sat]] if sat in gl else list(gl.values())):
        if (st := hass.states.get(g["satelita"])) and st.state != "unavailable":
            hass.async_create_task(_blysk(hass, g, kolor, poziom))


KOLOR = {"light": (255, 190, 70), "climate": (255, 70, 40), "media_player": (60, 140, 255),
         "cover": (90, 200, 120), "fan": (120, 220, 255), "humidifier": (120, 220, 255)}


IKONA = {"light": "💡", "climate": "🔥", "media_player": "🔊", "cover": "🪟", "fan": "🌀", "humidifier": "💧"}
PASEK_ZNAKI = "▰▱✓"


def pasek(domena: str, poziom: int) -> str:
    """Odpowiednik pierścienia w telefonie: ikona funkcji + 10 kresek + procent (stopnie przy grzaniu)."""
    pelne = round(max(0, min(100, poziom)) / 10)
    opis = f"{15 + poziom / 10:.1f} °C".replace(".", ",") if domena == "climate" else f"{poziom}%"
    return f"{IKONA.get(domena, '•')} {'▰' * pelne}{'▱' * (10 - pelne)} {opis}"


def bez_paska(tekst: str) -> str:
    """Dla głosu: wycina linie z paskiem (żeby TTS nie czytał „80 procent” z kreskami)."""
    return "\n".join(l for l in tekst.split("\n") if not any(z in l for z in PASEK_ZNAKI)).strip()


def poziom_po_akcji(hass, domena: str, usluga: str, dane: dict) -> int | None:
    """Jaki poziom pokazać po akcji Ducha (czysta logika na danych z usługi i stanach)."""
    eids = dane.get("entity_id") or []
    if isinstance(eids, str):
        eids = [e.strip() for e in eids.split(",")]
    st = [hass.states.get(e) for e in eids if hass.states.get(e)]
    if domena == "light":
        if usluga == "turn_off":
            return 0
        if "brightness_pct" in dane:
            return round(float(dane["brightness_pct"]))
        if "brightness" in dane:
            return round(float(dane["brightness"]) / 2.55)
        jas = [s.attributes.get("brightness") for s in st if s.attributes.get("brightness") is not None]
        return round(max(jas) / 2.55) if jas else 100
    if domena == "climate" and "temperature" in dane:
        return round(min(1, max(0, (float(dane["temperature"]) - 15) / 10)) * 100)
    if domena == "media_player" and "volume_level" in dane:
        return round(float(dane["volume_level"]) * 100)
    if domena == "media_player" and usluga in ("volume_up", "volume_down"):
        v = [s.attributes.get("volume_level") for s in st if s.attributes.get("volume_level") is not None]
        return round(v[0] * 100) if v else None
    if domena == "cover":
        if "position" in dane:
            return round(float(dane["position"]))
        return {"open_cover": 100, "close_cover": 0}.get(usluga)
    if domena == "fan" and "percentage" in dane:
        return round(float(dane["percentage"]))
    return None


# ---------- gesty przycisku ----------
async def gest(hass: HomeAssistant, g: dict, rodzaj: str) -> str | None:
    from .rece import _engine

    o = (_engine(hass).options if _engine(hass) else {}) or {}
    if not o.get("nabu_gesty", True):
        return None
    st = _st(hass)
    if rodzaj == "long_press":
        st["dlugo"][g["satelita"]] = time.monotonic()
    if g["satelita"] in st["budzik"]:
        if rodzaj == "long_press":
            st["budzik"].pop(g["satelita"], None)
            if g.get("dzwonek"):
                await _usluga(hass, "switch", "turn_off", {"entity_id": g["dzwonek"]})
            return "budzik wyłączony"
        return None  # krótki klik przy budziku obsługuje _po_dzwonku (drzemka)
    if st["alarm"] or (g.get("dzwonek") and (s := hass.states.get(g["dzwonek"])) and s.state == "on"):
        await alarm_stop(hass)
        return "alarm wyciszony"
    if g.get("duch_budzi") and (s := hass.states.get(g["duch_budzi"])) and s.state == "on":
        return None  # budzik od Ducha: klik/przytrzymanie obsługuje sam głośnik
    if (tk := _tryb_klikowy(hass, g)) and rodzaj in ("double_press", "long_press"):
        if rodzaj == "double_press":
            return await nastepny_pokoj(hass, g, tk)
        return await przytrzymaj_w_trybie(hass, g, tk)
    rola = {"double_press": "gest_2x", "triple_press": "gest_3x", "long_press": "gest_dlugo"}.get(rodzaj)
    wybor = (hass.states.get(g[rola]).state if rola and g.get(rola) and hass.states.get(g[rola]) else "Duch (wg sytuacji)")
    if wybor != "Duch (wg sytuacji)":
        return await gest_wybrany(hass, g, wybor, rodzaj)
    if rodzaj == "double_press":
        swiatla = [e for e in _w_pokoju(hass, "light", g.get("pokoj"), {g.get("pierscien", "")})]
        if not swiatla:
            return None
        wlaczone = any(hass.states.get(e).state == "on" for e in swiatla)
        await _usluga(hass, "light", "turn_off" if wlaczone else "turn_on", {"entity_id": swiatla})
        return "światło " + ("zgaszone" if wlaczone else "zapalone")
    if rodzaj == "triple_press" and not _noc(hass):
        hass.async_create_task(skrot_dnia(hass, g))
        return "skrót dnia"
    if rodzaj == "triple_press":
        bez = {x.get("pierscien") for x in znajdz(hass).values()}
        swiatla = [s.entity_id for s in hass.states.async_all("light") if s.state == "on" and s.entity_id not in bez]
        if swiatla:
            await _usluga(hass, "light", "turn_off", {"entity_id": swiatla})
        if rolety := _w_pokoju(hass, "cover", g.get("pokoj")):
            await _usluga(hass, "cover", "close_cover", {"entity_id": rolety})
        await _cisza_w_domu(hass, g)
        return "dobranoc: zgaszone" + (", rolety w dół" if rolety else "")
    if rodzaj == "long_press":
        n = await _cisza_w_domu(hass, g)
        return f"cisza w domu ({n})" if n else None
    return None


_DOM_TRYBU = {"światło": ("pokretlo_swiatlo", "light"), "grzanie": ("pokretlo_grzanie", "climate"),
              "tv": ("pokretlo_tv", "media_player"), "rolety": ("pokretlo_rolety", "cover")}


def _tryb_klikowy(hass, g: dict) -> str | None:
    """Tryb pokrętła, gdy włączone „Klik pokrętła zmienia tryb” (wtedy 2× = pokój, przytrzymanie = wł./wył.)."""
    if g.get("klik_tryb") and (k := hass.states.get(g["klik_tryb"])) and k.state == "on" \
            and g.get("bank") and (b := hass.states.get(g["bank"])) and b.state in BANK:
        return BANK[b.state]
    return None


def _nazwa_pokoju(hass, area_id: str | None) -> str:
    from homeassistant.helpers import area_registry as ar  # noqa: PLC0415

    a = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return a.name if a else "Cały dom"


def _pokoje_trybu(hass, g: dict, tryb: str) -> list[str | None]:
    """Pokoje do wyboru 2× w danym trybie: z urządzeń wybranych w Duchu albo wszystkie pokoje z takimi urządzeniami.
    Pokój Nabu zawsze pierwszy."""
    from .rece import _engine  # noqa: PLC0415

    klucz, domena = _DOM_TRYBU[tryb]
    o = (_engine(hass).options if _engine(hass) else {}) or {}
    w = o.get(klucz) or []
    w = [w] if isinstance(w, str) else list(w)
    bez = {x.get("pierscien") for x in znajdz(hass).values()} | {x.get("media") for x in znajdz(hass).values()}
    ency = w or [s.entity_id for s in hass.states.async_all(domena)
                 if s.entity_id not in bez and s.state not in ("unavailable", "unknown")]
    pokoje: list[str | None] = []
    for e in ency:
        p = _pokoj(hass, e)
        if p and p not in pokoje:
            pokoje.append(p)
    pokoje.sort(key=lambda p: _nazwa_pokoju(hass, p))
    if g.get("pokoj") in pokoje:
        pokoje.remove(g["pokoj"])
        pokoje.insert(0, g["pokoj"])
    return pokoje


def _pokoj_trybu(hass, g: dict, tryb: str) -> str | None:
    pokoje = _pokoje_trybu(hass, g, tryb) if tryb in _DOM_TRYBU else []
    wyb = _st(hass).setdefault("pokoj_trybu", {}).get((g["satelita"], tryb))
    return wyb if wyb in pokoje else (pokoje[0] if pokoje else g.get("pokoj"))


async def _mow_krotko(hass, g: dict, tekst: str, klucz: str = "mowa_krotka", czekaj: float = 0.8) -> None:
    """Krótki komunikat na Nabu (bez dzwonka), tylko ostatni z szybkiej serii (obrót, klikanie). Nocą tylko światło."""
    st = _st(hass)
    st[klucz] = znak = time.monotonic()
    await asyncio.sleep(czekaj)
    if st.get(klucz) != znak or _noc(hass):
        return
    try:
        await hass.services.async_call("assist_satellite", "announce", {
            "entity_id": g["satelita"], "message": tekst, "preannounce": False}, blocking=False)
    except Exception:
        _LOGGER.debug("Komunikat na Nabu nie wyszedł", exc_info=True)


_MOWA_DOM = {"swiatlo": "{pokoj}, światło {wartosc}", "grzanie": "{pokoj} {wartosc}", "tv": "", "rolety": "{pokoj}, rolety {wartosc}"}


async def _mow_wynik(hass, g: dict, tryb: str, pokoj: str, wartosc: str) -> None:
    """Po obrocie: tekst z ustawień Ducha („Nabu mówi po obrocie”), puste = tylko pierścień."""
    from .rece import _engine  # noqa: PLC0415

    o = (_engine(hass).options if _engine(hass) else {}) or {}
    wzor = o.get(f"mowa_{tryb}", _MOWA_DOM[tryb])
    if not (wzor or "").strip():
        return
    tekst = wzor.replace("{pokoj}", pokoj or "").replace("{wartosc}", wartosc).strip(" ,")
    await _mow_krotko(hass, g, tekst, "mowa_obrot", 1.2)


def _sceny(hass) -> list[str]:
    from .rece import _engine  # noqa: PLC0415

    o = (_engine(hass).options if _engine(hass) else {}) or {}
    w = o.get("pokretlo_sceny") or []
    w = [w] if isinstance(w, str) else list(w)
    if not w:
        w = sorted((s.entity_id for s in hass.states.async_all("scene") if s.state != "unavailable"),
                   key=lambda e: (hass.states.get(e).name or e).lower())
    return [e for e in w if hass.states.get(e)]


def _nazwa(hass, e: str) -> str:
    s = hass.states.get(e)
    n = (s.name if s else e) or e
    return "".join(ch for ch in n if ch.isalnum() or ch in " -–,.").strip() or n


async def nastepny_pokoj(hass, g: dict, tryb: str) -> str | None:
    """2× w trybie: następny pokój (Nabu mówi nazwę, pierścień mignie kolorem trybu)."""
    if tryb not in _DOM_TRYBU:
        return None
    pokoje = _pokoje_trybu(hass, g, tryb)
    if not pokoje:
        return None
    teraz = _pokoj_trybu(hass, g, tryb)
    nast = pokoje[(pokoje.index(teraz) + 1) % len(pokoje)] if teraz in pokoje else pokoje[0]
    _st(hass).setdefault("pokoj_trybu", {})[(g["satelita"], tryb)] = nast
    nazwa = _nazwa_pokoju(hass, nast)
    hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], 100, 1.0))
    hass.async_create_task(_mow_krotko(hass, g, nazwa))
    return nazwa


async def przytrzymaj_w_trybie(hass, g: dict, tryb: str) -> str | None:
    """Przytrzymanie przycisku = włącz/wyłącz to, czym teraz steruje pokrętło (wybrany tryb)."""
    if tryb == "światło" and (sw := _wybrane(hass, "pokretlo_swiatlo", "light", g, {g.get("pierscien", "")})):
        wl = any(hass.states.get(e).state == "on" for e in sw)
        await _usluga(hass, "light", "turn_off" if wl else "turn_on", {"entity_id": sw})
        return "światło " + ("zgaszone" if wl else "zapalone")
    if tryb == "grzanie" and (cl := _wybrane(hass, "pokretlo_grzanie", "climate", g)):
        wl = any(hass.states.get(e).state not in ("off",) for e in cl)
        await _usluga(hass, "climate", "turn_off" if wl else "turn_on", {"entity_id": cl})
        return "ogrzewanie " + ("wyłączone" if wl else "włączone")
    if tryb in ("tv", "głośność"):
        cele = [g["media"]] if tryb == "głośność" and g.get("media") else [
            e for e in _wybrane(hass, "pokretlo_tv", "media_player", g, {g.get("media", "")})
            if (s := hass.states.get(e)) and s.attributes.get("is_volume_muted") is not None]
        if not cele:
            return None
        cicho = not any(hass.states.get(e).attributes.get("is_volume_muted") for e in cele)
        await _usluga(hass, "media_player", "volume_mute", {"entity_id": cele, "is_volume_muted": cicho})
        return ("wyciszone" if cicho else "dźwięk wrócił")
    if tryb == "rolety" and (cv := _wybrane(hass, "pokretlo_rolety", "cover", g)):
        await _usluga(hass, "cover", "toggle", {"entity_id": cv})
        return "rolety ruszają"
    if tryb == "sceny" and (lista := _sceny(hass)):
        i = _st(hass).setdefault("scena", {}).get(g["satelita"], 0) % len(lista)
        e = lista[i]
        await _usluga(hass, e.split(".")[0], "turn_on", {"entity_id": e})
        hass.async_create_task(_mow_krotko(hass, g, "Włączam " + _nazwa(hass, e)))
        return "uruchomione: " + _nazwa(hass, e)
    return None


async def gest_wybrany(hass, g: dict, wybor: str, rodzaj: str) -> str | None:
    """Gest ustawiony na konkretną rzecz (select „👆 Przycisk … robi”). Nigdy zamki, brama, alarm."""
    lokalne = {"Szum do spania": "szum_sw", "Lampka nocna": "lampka_sw", "Budzik wł./wył.": "budzik_sw"}
    if wybor == "Nic":
        return None
    if wybor in lokalne:
        if rodzaj != "long_press":
            return None  # 2× i 3× robi sam głośnik (działa bez HA)
        if e := g.get(lokalne[wybor]):
            await _usluga(hass, "switch", "toggle", {"entity_id": e})
            return wybor.lower()
        return None
    if wybor == "Światło w pokoju":
        return await gest(hass, {**g, "gest_2x": None}, "double_press")
    if wybor == "Skrót dnia / dobranoc":
        return await gest(hass, {**g, "gest_3x": None}, "triple_press")
    if wybor == "Cisza w domu":
        n = await _cisza_w_domu(hass, g)
        return f"cisza w domu ({n})"
    if wybor == "Telewizor wł./wył.":
        tv = [e for e in _w_pokoju(hass, "media_player", g.get("pokoj"))
              if (s := hass.states.get(e)) and (s.attributes.get("device_class") == "tv" or "tv" in e)]
        if not tv:
            return None
        wl = any(hass.states.get(e).state not in ("off", "standby") for e in tv)
        await _usluga(hass, "media_player", "turn_off" if wl else "turn_on", {"entity_id": tv[0]})
        return "telewizor " + ("wyłączony" if wl else "włączony")
    if wybor == "Znajdź telefon":
        await ZnajdzTelefon().async_call(hass, type("T", (), {"tool_args": {}})(), None)
        return "szukam telefonu"
    if wybor == "Radio":
        await _duch_mowi(hass, g, f"Włącz radio na głośniku {g.get('media') or g['satelita']}. Nic nie mów.", mow=False)
        return "radio"
    return None


async def _duch_mowi(hass, g: dict, polecenie: str, mow: bool = True) -> str | None:
    """Polecenie dla Ducha (AI z narzędziami); mow=True → odpowiedź mówi na tym Nabu."""
    agent = next((s.entity_id for s in hass.states.async_all("conversation") if s.entity_id.startswith("conversation.domownik")), None)
    if not agent:
        return None
    try:
        odp = await hass.services.async_call("conversation", "process", {"agent_id": agent, "text": polecenie},
                                             blocking=True, return_response=True)
        mowa = (((odp or {}).get("response") or {}).get("speech") or {}).get("plain", {}).get("speech")
        if mowa and mow:
            await hass.services.async_call("assist_satellite", "announce", {
                "entity_id": g["satelita"], "message": bez_paska(mowa), "preannounce": False}, blocking=True)
        return mowa
    except Exception:
        _LOGGER.debug("Polecenie dla Ducha na Nabu nie wyszło", exc_info=True)
        return None


def _noc(hass) -> bool:
    try:
        from . import noc

        return bool(noc.cicho_teraz(hass, False))
    except Exception:  # noqa: BLE001
        s = hass.states.get("sun.sun")
        return bool(s and s.state == "below_horizon")


async def skrot_dnia(hass, g: dict) -> None:
    """3× w dzień: Duch mówi na tym Nabu krótki skrót dnia (pogoda, kalendarz, co ważne)."""
    agent = next((s.entity_id for s in hass.states.async_all("conversation") if s.entity_id.startswith("conversation.domownik")), None)
    if not agent:
        return
    try:
        odp = await hass.services.async_call("conversation", "process", {
            "agent_id": agent, "text": "Daj mi krótki skrót dnia: pogoda, co dziś w kalendarzu, coś ważnego w domu. Dwa, trzy zdania."},
            blocking=True, return_response=True)
        mowa = (((odp or {}).get("response") or {}).get("speech") or {}).get("plain", {}).get("speech")
        if mowa:
            await _usluga(hass, "assist_satellite", "announce", {"entity_id": g["satelita"], "message": bez_paska(mowa)})
    except Exception:
        _LOGGER.debug("Skrót dnia na Nabu nie wyszedł", exc_info=True)


async def _po_dzwonku(hass, g: dict) -> None:
    """Dzwonek budzika ucichł (klik, „stop”): drzemka 5 min, chyba że przytrzymano przycisk."""
    await asyncio.sleep(2.5)
    st = _st(hass)
    b = st["budzik"].get(g["satelita"])
    if not b:
        return
    if time.monotonic() - st["dlugo"].get(g["satelita"], 0) < 5:
        st["budzik"].pop(g["satelita"], None)
        _zdarzenie(hass, g, "budzik_wylaczony")
        return
    if b["drzemki"] >= MAX_DRZEMEK:
        st["budzik"].pop(g["satelita"], None)
        _zdarzenie(hass, g, "budzik_koniec_drzemek")
        return
    _zdarzenie(hass, g, "drzemka", drzemka=b["drzemki"] + 1)
    hass.async_create_task(_blysk(hass, g, (255, 170, 40), 40, 1.5))

    async def _znow() -> None:
        await asyncio.sleep(DRZEMKA_MIN * 60)
        if st["budzik"].get(g["satelita"]) is b:
            await zadzwon(hass, g["satelita"], b["tekst"], b["drzemki"] + 1)

    hass.async_create_task(_znow())


def _zdarzenie(hass, g: dict, gest: str, **dane) -> None:
    """Każdy gest i stan budzika idzie do HA jako zdarzenie domownik_nabu – do własnych automatyzacji."""
    hass.bus.async_fire(f"{DOMAIN}_nabu", {"satelita": g["satelita"], "pokoj": g.get("pokoj"), "gest": gest, **dane})


async def _cisza_w_domu(hass, g: dict) -> int:
    grajace = [s.entity_id for s in hass.states.async_all("media_player")
               if s.state == "playing" and s.entity_id != g.get("media")]
    if grajace:
        await _usluga(hass, "media_player", "media_pause", {"entity_id": grajace})
    return len(grajace)


# ---------- ściszanie, gdy Nabu słucha ----------
async def _scisz(hass, g: dict) -> None:
    """Nabu słucha: TV i soundbar w pokoju wyciszone (mute), muzyka ściszona – żeby nie zagłuszały komendy.
    Po odpowiedzi (idle) wszystko wraca; na wszelki wypadek samo wraca po 45 s."""
    from .rece import _engine

    if _engine(hass) and not _engine(hass).options.get("przyciszanie", True):
        return
    o = (_engine(hass).options if _engine(hass) else {}) or {}
    co, jak = o.get("co_sciszac", "oba"), o.get("jak_sciszac", "wycisz")
    zap = _st(hass)["sciszone"].setdefault(g["satelita"], {})
    for eid in _w_pokoju(hass, "media_player", g.get("pokoj"), {g.get("media", "")}):
        s = hass.states.get(eid)
        if not s or eid in zap or s.state not in ("playing", "on", "paused", "buffering"):
            continue
        tv = s.attributes.get("device_class") == "tv" or "tv" in eid or "soundbar" in eid
        if (co == "tv" and not tv) or (co == "muzyka" and tv):
            continue
        if jak == "wycisz" and s.attributes.get("is_volume_muted") is False and s.state != "paused":
            zap[eid] = "mute"
            await _usluga(hass, "media_player", "volume_mute", {"entity_id": eid, "is_volume_muted": True})
        elif s.state == "playing" and (v := s.attributes.get("volume_level")) is not None and v > 0.05:
            zap[eid] = v
            await _usluga(hass, "media_player", "volume_set", {"entity_id": eid, "volume_level": round(v * SCISZ_DO, 2)})
    if zap:
        async def _zapas() -> None:
            await asyncio.sleep(45)
            await _przywroc(hass, g)

        hass.async_create_task(_zapas())


async def _przywroc(hass, g: dict) -> None:
    for eid, v in (_st(hass)["sciszone"].pop(g["satelita"], {}) or {}).items():
        if v == "mute":
            await _usluga(hass, "media_player", "volume_mute", {"entity_id": eid, "is_volume_muted": False})
        else:
            await _usluga(hass, "media_player", "volume_set", {"entity_id": eid, "volume_level": v})


# ---------- alarm ----------
async def alarm_start(hass, powod: str) -> None:
    s = _st(hass)
    from .rece import _engine

    if s["alarm"] or (_engine(hass) and not _engine(hass).options.get("nabu_alarm", True)):
        return
    s["alarm"] = True
    _LOGGER.info("Domowy Duch: alarm na Nabu – %s", powod)
    for g in znajdz(hass).values():
        if p := g.get("pierscien"):
            await _usluga(hass, "light", "turn_on", {"entity_id": p, "rgb_color": [255, 20, 20], "brightness_pct": 100})
        if d := g.get("dzwonek"):
            await _usluga(hass, "switch", "turn_on", {"entity_id": d})


async def alarm_stop(hass) -> None:
    s = _st(hass)
    s["alarm"] = False
    for g in znajdz(hass).values():
        if p := g.get("pierscien"):
            await _usluga(hass, "light", "turn_off", {"entity_id": p})
        if d := g.get("dzwonek"):
            await _usluga(hass, "switch", "turn_off", {"entity_id": d})


def czy_alarmowe(hass, eid: str, stan: str) -> bool:
    if eid.startswith("alarm_control_panel."):
        return stan == "triggered"
    if eid.startswith("binary_sensor.") and stan == "on":
        s = hass.states.get(eid)
        return bool(s and s.attributes.get("device_class") in ALARMOWE_KLASY)
    return False


# ---------- budzik na Nabu ----------
DRZEMKA_MIN = 5
MAX_DRZEMEK = 3


async def zadzwon(hass, satelita: str | None = None, budzik: str | None = None, drzemki: int = 0) -> bool:
    """Dzwoni na Nabu. budzik=tekst → krótki klik = drzemka 5 min, przytrzymanie = wyłącz."""
    gl = znajdz(hass)
    cele = [gl[satelita]] if satelita in gl else list(gl.values())
    ok = False
    for g in cele:
        if budzik is not None:
            _st(hass)["budzik"][g["satelita"]] = {"tekst": budzik, "drzemki": drzemki}
        if b := g.get("dzwon_btn"):
            # firmware 2: budzik w urządzeniu sam obsługuje drzemkę (klik) i wyłączenie (przytrzymanie)
            await _usluga(hass, "button", "press", {"entity_id": b})
            ok = True
        elif d := g.get("dzwonek"):
            await _usluga(hass, "switch", "turn_on", {"entity_id": d})
            ok = True
    return ok


# ---------- pokrętło z trybami ----------
_KROK = {"światło": 6, "grzanie": 0.5}


def _wybrane(hass, klucz: str, domena: str, g: dict, bez: set[str] = frozenset()) -> list[str]:
    """Urządzenia wybrane dla trybu pokrętła w ustawieniach Ducha; puste = wszystkie z pokoju Nabu."""
    from .rece import _engine

    o = (_engine(hass).options if _engine(hass) else {}) or {}
    w = o.get(klucz) or []
    w = [w] if isinstance(w, str) else list(w)
    w = [e for e in w if e not in bez and (s := hass.states.get(e)) and s.state not in ("unavailable", "unknown")]
    tryb = next((t for t, (k, _d) in _DOM_TRYBU.items() if k == klucz), None)
    pokoj = _pokoj_trybu(hass, g, tryb) if tryb else g.get("pokoj")
    if w:
        tu = [e for e in w if _pokoj(hass, e) == pokoj]
        return tu or w
    return _auto(hass, domena, pokoj, bez)


async def obrot(hass, g: dict, kierunek: int) -> None:
    tryb = _st(hass)["tryb"].get(g["satelita"], "głośność")
    if g.get("bank") and (b := hass.states.get(g["bank"])) and b.state in BANK:
        tryb = BANK[b.state]
    gdzie = _nazwa_pokoju(hass, _pokoj_trybu(hass, g, tryb)) if tryb in _DOM_TRYBU else ""
    if tryb == "sceny":
        if not (lista := _sceny(hass)):
            return
        sc = _st(hass).setdefault("scena", {})
        sc[g["satelita"]] = i = (sc.get(g["satelita"], -1 if kierunek > 0 else 0) + kierunek) % len(lista)
        hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], round((i + 1) / len(lista) * 100), 1.2))
        hass.async_create_task(_mow_krotko(hass, g, _nazwa(hass, lista[i]), "mowa_obrot", 0.7))
        return
    if tryb == "tv":
        for e in _wybrane(hass, "pokretlo_tv", "media_player", g, {g.get("media", "")}):
            s = hass.states.get(e)
            if s.state in ("on", "playing", "paused", "idle") and s.attributes.get("volume_level") is not None \
                    and (s.attributes.get("device_class") in ("tv", "speaker") or "tv" in e or "soundbar" in e):
                await _usluga(hass, "media_player", "volume_up" if kierunek > 0 else "volume_down", {"entity_id": e})
                v = hass.states.get(e).attributes.get("volume_level") or 0
                hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], round(v * 100), 1.2))
                hass.async_create_task(_mow_wynik(hass, g, "tv", gdzie, f"{round(v * 100)}"))
                return
        return
    if tryb == "rolety":
        for c in _wybrane(hass, "pokretlo_rolety", "cover", g):
            p = hass.states.get(c).attributes.get("current_position")
            if p is None:
                continue
            nowa = max(0, min(100, int(p) + kierunek * 10))
            await _usluga(hass, "cover", "set_cover_position", {"entity_id": c, "position": nowa})
            hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], nowa, 1.2))
            hass.async_create_task(_mow_wynik(hass, g, "rolety", gdzie, f"{nowa} procent"))
        return
    if tryb == "światło":
        if sw := _wybrane(hass, "pokretlo_swiatlo", "light", g, {g.get("pierscien", "")}):
            await _usluga(hass, "light", "turn_on", {"entity_id": sw, "brightness_step_pct": kierunek * _KROK["światło"]})
            jas = max((hass.states.get(e).attributes.get("brightness") or 0) for e in sw) / 255
            hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], round(jas * 100), 1.2))
            hass.async_create_task(_mow_wynik(hass, g, "swiatlo", gdzie, f"{round(jas * 100)} procent"))
    elif tryb == "grzanie":
        for c in _wybrane(hass, "pokretlo_grzanie", "climate", g):
            t = hass.states.get(c).attributes.get("temperature")
            if t is None:
                continue
            nowa = round(float(t) + kierunek * _KROK["grzanie"], 1)
            await _usluga(hass, "climate", "set_temperature", {"entity_id": c, "temperature": nowa})
            hass.async_create_task(_mow_wynik(hass, g, "grzanie", gdzie,
                                              f"{str(nowa).replace('.', ',').removesuffix(',0')} stopnia"))
            hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], round(min(1, max(0, (nowa - 15) / 10)) * 100), 1.2))
            break


NAZWA_TRYBU = {"Światło": "Światło", "Grzanie": "Ogrzewanie", "Głośność Nabu": "Głośność głośnika",
               "Głośność TV": "Głośność telewizora", "Rolety": "Rolety", "Sceny": "Sceny"}


async def powiedz_tryb(hass, g: dict, opcja: str) -> None:
    """Klik pokrętła zmienił tryb: Nabu mówi krótko jego nazwę (tylko ostatni z szybkich klików)."""
    st = _st(hass)
    st["tryb_mowa"] = znacznik = time.monotonic()
    await asyncio.sleep(0.9)
    if st.get("tryb_mowa") != znacznik or opcja not in NAZWA_TRYBU or opcja == "Głośność Nabu" or _noc(hass):
        return
    try:
        await hass.services.async_call("assist_satellite", "announce", {
            "entity_id": g["satelita"], "message": NAZWA_TRYBU[opcja], "preannounce": False}, blocking=False)
    except Exception:
        _LOGGER.debug("Nazwa trybu na Nabu nie wyszła", exc_info=True)


async def ustaw_tryb(hass, g: dict, tryb: str) -> str:
    tryb = {"telewizor": "tv", "głośność tv": "tv", "roleta": "rolety", "swiatlo": "światło"}.get(tryb, tryb)
    tryb = tryb if tryb in TRYBY else "głośność"
    _st(hass)["tryb"][g["satelita"]] = tryb
    if b := g.get("bank"):
        # firmware 3.3: tryb trzyma sam głośnik (przytrzymaj + obróć też go zmienia)
        opcja = next(k for k, v in BANK.items() if v == tryb)
        await _usluga(hass, "select", "select_option", {"entity_id": b, "option": opcja})
        if t := g.get("tryb_pokretla"):
            await _usluga(hass, "switch", "turn_on", {"entity_id": t})
        return tryb
    if t := g.get("tryb_pokretla"):
        await _usluga(hass, "switch", "turn_off" if tryb == "głośność" else "turn_on", {"entity_id": t})
    hass.async_create_task(_blysk(hass, g, KOLOR_TRYBU[tryb], 80, 1.5))
    return tryb


# ---------- start / stop ----------
@callback
def async_start(hass: HomeAssistant) -> None:
    s = _st(hass)
    if s["unsub"]:
        return

    def _po_encji(eid: str):
        for g in znajdz(hass).values():
            if eid in (g.get("przycisk"), g.get("pokretlo"), g["satelita"], g.get("dzwonek"), g.get("budzik_ev"), g.get("bank")):
                return g
        return None

    @callback
    def _zmiana(ev: Event) -> None:
        eid = ev.data["entity_id"]
        nowy, stary = ev.data.get("new_state"), ev.data.get("old_state")
        if nowy is None:
            return
        if czy_alarmowe(hass, eid, nowy.state) and not (stary and czy_alarmowe(hass, eid, stary.state)):
            hass.async_create_task(alarm_start(hass, eid))
            return
        if s["alarm"] and stary and czy_alarmowe(hass, eid, stary.state) and not czy_alarmowe(hass, eid, nowy.state):
            hass.async_create_task(alarm_stop(hass))
            return
        if eid.startswith("event.") and nowy.attributes.get("device_class") == "doorbell" and stary \
                and stary.state not in ("unavailable", "unknown") and nowy.state != stary.state:
            # dzwonek do drzwi: biały błysk na każdym Nabu (nocą tylko światło – dźwięk robi dzwonek)
            pokaz(hass, (255, 255, 255), 100, wszystkie=True)
            return
        g = _po_encji(eid)
        if not g:
            return
        if eid.startswith("assist_satellite."):
            if nowy.state == "listening":
                hass.data[f"{DOMAIN}_nabu_rozmowa"] = g["satelita"]
                hass.async_create_task(_scisz(hass, g))
            elif nowy.state == "idle" and (not stary or stary.state != "idle"):
                hass.async_create_task(_przywroc(hass, g))
            return
        if eid == g.get("bank"):
            if stary and stary.state not in ("unavailable", "unknown") and nowy.state != stary.state:
                hass.async_create_task(powiedz_tryb(hass, g, nowy.state))
            return
        if eid == g.get("dzwonek"):
            if stary and stary.state == "on" and nowy.state == "off" and g["satelita"] in s["budzik"]:
                hass.async_create_task(_po_dzwonku(hass, g))
            return
        if not stary or stary.state in ("unavailable", "unknown") or nowy.state == stary.state:
            return
        rodzaj = nowy.attributes.get("event_type")
        if eid == g.get("budzik_ev"):
            from . import nabu_budzik

            hass.async_create_task(nabu_budzik.zdarzenie(hass, g, rodzaj))
        elif eid == g.get("pokretlo"):
            hass.async_create_task(obrot(hass, g, 1 if rodzaj in ("w_prawo", "clockwise") else -1))
        elif eid == g.get("przycisk"):
            async def _g() -> None:
                wynik = await gest(hass, g, rodzaj)
                _zdarzenie(hass, g, rodzaj, wynik=wynik)
                if wynik:
                    hass.data.setdefault(f"{DOMAIN}_nabu_ostatni", []).append((time.time(), wynik))
            hass.async_create_task(_g())

    @callback
    def _wszystkie(ev: Event) -> None:
        eid = ev.data.get("entity_id", "")
        if eid.split(".")[0] in ("assist_satellite", "event", "binary_sensor", "alarm_control_panel", "switch", "select"):
            _zmiana(ev)

    from homeassistant.const import EVENT_STATE_CHANGED

    s["unsub"].append(hass.bus.async_listen(EVENT_STATE_CHANGED, _wszystkie))

    from homeassistant.const import EVENT_CALL_SERVICE

    @callback
    def _akcja(ev: Event) -> None:
        """Gdy Duch (rozmowa) zmieni światło, grzanie, głośność, rolety – pierścień pokazuje kolor i poziom."""
        d = ev.data
        if d.get("domain") not in KOLOR or ev.context.id not in (hass.data.get(f"{DOMAIN}_konteksty") or set()):
            return
        from .rece import _engine

        if _engine(hass) and not _engine(hass).options.get("nabu_pierscien", True):
            return
        dane = d.get("service_data") or {}
        pierscienie = {g.get("pierscien") for g in znajdz(hass).values()}
        eids = dane.get("entity_id")
        if isinstance(eids, str) and eids in pierscienie or isinstance(eids, list) and set(eids) <= pierscienie:
            return

        async def _po() -> None:
            await asyncio.sleep(1.2)  # stan po akcji
            if (p := poziom_po_akcji(hass, d["domain"], d.get("service", ""), dane)) is not None:
                pokaz(hass, KOLOR[d["domain"]], p)

        hass.async_create_task(_po())

    s["unsub"].append(hass.bus.async_listen(EVENT_CALL_SERVICE, _akcja))

    from datetime import timedelta

    from homeassistant.helpers.event import async_track_time_interval

    async def _co_5_min(_now=None) -> None:
        try:
            await pora_glosnosci(hass)
        except Exception:
            _LOGGER.debug("Pora głośności pominięta", exc_info=True)

    async def _co_30_min(_now=None) -> None:
        from .rece import _engine

        if _engine(hass) and not _engine(hass).options.get("nabu_pogoda", True):
            return
        try:
            await sprawdz_pogode(hass)
        except Exception:
            _LOGGER.debug("Ostrzeżenie pogodowe pominięte", exc_info=True)

    s["unsub"].append(async_track_time_interval(hass, _co_5_min, timedelta(minutes=5)))
    s["unsub"].append(async_track_time_interval(hass, _co_30_min, timedelta(minutes=30)))


@callback
def async_stop(hass: HomeAssistant) -> None:
    s = _st(hass)
    for u in s["unsub"]:
        u()
    s["unsub"].clear()


# ---------- narzędzia głosowe ----------
def _ktory(hass, llm_context) -> dict | None:
    gl = znajdz(hass)
    if not gl:
        return None
    dev = getattr(llm_context, "device_id", None)
    for g in gl.values():
        if dev and g.get("device_id") == dev:
            return g
    return next(iter(gl.values()))


class Glosnik(llm.Tool):
    name = "duch_nabu"
    description = (
        "Głośnik Nabu (Voice PE): akcja = wycisz_mikrofon | wlacz_mikrofon | zablokuj_przyciski | odblokuj_przyciski | "
        "czulosc (wartosc: mniej | domyślnie | bardziej) | tryb_pokretla (wartosc: głośność | światło | grzanie | tv | rolety) | "
        "odliczanie (wartosc: minut[,co powiedzieć] – np. do wyjścia do szkoły) | szum (wartosc: brązowy|różowy|biały[,minut] albo stop – szum do spania) | zadzwon (dzwonek teraz) | stop („wyłącz budzik”, wycisza dzwonek/alarm, kasuje drzemkę)."
    )
    parameters = vol.Schema({vol.Required("akcja"): str, vol.Optional("wartosc"): str})

    async def async_call(self, hass, tool_input, llm_context):
        a, w = tool_input.tool_args["akcja"], str(tool_input.tool_args.get("wartosc") or "")
        g = _ktory(hass, llm_context)
        if not g:
            return {"nie_wyszlo": "nie widzę żadnego głośnika Voice PE"}
        if g["satelita"] and (s := hass.states.get(g["satelita"])) and s.state == "unavailable":
            return {"nie_wyszlo": "Nabu jest offline – trzeba go odłączyć i podłączyć do prądu"}

        async def _sw(rola, on):
            if not (e := g.get(rola)):
                return {"nie_wyszlo": "tej funkcji nie ma w tym firmware"}
            if e in g.get("wylaczone", []):
                er.async_get(hass).async_update_entity(e, disabled_by=None)
                return {"chwila": "włączyłem tę opcję w HA, zadziała za pół minuty – powtórz wtedy"}
            await _usluga(hass, "switch", "turn_on" if on else "turn_off", {"entity_id": e})
            return {"zrobione": a}

        if a == "wycisz_mikrofon":
            return await _sw("mute", True)
        if a == "wlacz_mikrofon":
            return await _sw("mute", False)
        if a == "zablokuj_przyciski":
            return await _sw("blokada", True)
        if a == "odblokuj_przyciski":
            return await _sw("blokada", False)
        if a == "zadzwon":
            return {"zrobione": "dzwoni"} if await zadzwon(hass, g["satelita"]) else {"nie_wyszlo": "brak dzwonka"}
        if a == "odliczanie":
            m = int(float(w.split(",")[0] or "10"))
            hass.async_create_task(odliczanie(hass, g, max(1, min(60, m)), w.partition(",")[2].strip()))
            return {"zrobione": f"odliczam {m} min na pierścieniu"}
        if a == "szum":
            if w.lower() in ("stop", "wyłącz", "wylacz"):
                _st(hass).setdefault("szum", {}).pop(g["satelita"], None)
                await _usluga(hass, "media_player", "media_stop", {"entity_id": g.get("media")})
                return {"zrobione": "szum wyłączony"}
            kol, _, ile = w.partition(",")
            return {"zrobione": await szum(hass, g, kol.strip().lower() or "brązowy", int(float(ile or 60)))}
        if a == "stop":
            _st(hass)["budzik"].clear()
            await alarm_stop(hass)
            return {"zrobione": "cisza"}
        if a == "tryb_pokretla":
            if not g.get("pokretlo") and w and w != "głośność":
                return {"nie_wyszlo": "pokrętło z trybami zadziała po wgraniu firmware Ducha"}
            return {"tryb": await ustaw_tryb(hass, g, w.lower())}
        if a == "czulosc" and (e := g.get("czulosc")):
            s = hass.states.get(e)
            opcje = (s.attributes.get("options") if s else None) or []
            idx = {"mniej": 0, "domyślnie": 1, "domyslnie": 1, "bardziej": 2}.get(w.lower(), 1)
            if opcje:
                await _usluga(hass, "select", "select_option", {"entity_id": e, "option": opcje[min(idx, len(opcje) - 1)]})
                return {"czulosc": opcje[min(idx, len(opcje) - 1)]}
        return {"nie_wyszlo": f"nie znam akcji {a}"}


class ZnajdzTelefon(llm.Tool):
    name = "duch_znajdz_telefon"
    description = "„Gdzie mój telefon?”, „znajdź telefon Kuby” – telefon głośno mówi i dzwoni, nawet wyciszony. kto = imię (puste = mówiący)."
    parameters = vol.Schema({vol.Optional("kto"): str})

    async def async_call(self, hass, tool_input, llm_context):
        kto = str(tool_input.tool_args.get("kto") or "").lower()
        uslugi = sorted(s for s in hass.services.async_services().get("notify", {}) if s.startswith("mobile_app_"))
        if not uslugi:
            return {"nie_wyszlo": "brak telefonów z aplikacją HA"}
        from .rece import _engine

        dom = ((_engine(hass).options.get("notify_service") if _engine(hass) else "") or "").removeprefix("notify.")
        cel = next((u for u in uslugi if kto and kto[:4] in u), None) or (dom if dom in uslugi else uslugi[0])
        await _usluga(hass, "notify", cel, {"message": "TTS", "data": {
            "ttsText": "Tu jestem! Tu jestem!", "media_stream": "alarm_stream_max", "priority": "high", "ttl": 0}})
        await _usluga(hass, "notify", cel, {"title": "📱 Duch szuka telefonu", "message": "Znalazłeś? Kliknij.",
                                            "data": {"priority": "high", "ttl": 0, "tag": "duch_telefon",
                                                     "actions": [{"action": "DUCH_TELEFON_OK", "title": "Znalazłem"}]}})
        return {"dzwonie_do": cel.removeprefix("mobile_app_"), "jak_mowic": "krótko: dzwonię, słuchaj"}


async def szum(hass, g: dict, kolor: str = "brown", minut: int = 60) -> str:
    """Szum do spania na Nabu (biały/różowy/brązowy). Plik robi ffmpeg raz, ~2 s, potem tylko odtwarza.
    Pomysł: reSpeakerSleep (kevinlouie); wykonanie własne."""
    import os

    kolor = {"biały": "white", "bialy": "white", "różowy": "pink", "rozowy": "pink"}.get(kolor, "brown")
    kat = os.path.join(hass.config.media_dirs.get("local", hass.config.path("media")), "domowy_duch")
    plik = os.path.join(kat, f"szum_{kolor}.mp3")
    if not os.path.exists(plik):
        try:
            from homeassistant.components.ffmpeg import (
                get_ffmpeg_manager,
            )

            bin_ = get_ffmpeg_manager(hass).binary
        except Exception:  # noqa: BLE001
            bin_ = "ffmpeg"
        await hass.async_add_executor_job(lambda: os.makedirs(kat, exist_ok=True))
        proc = await asyncio.create_subprocess_exec(
            bin_, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"anoisesrc=color={kolor}:amplitude=0.35:d=600",
            "-af", "afade=t=in:d=3,lowpass=f=6000", "-ac", "1", "-ar", "22050", "-b:a", "48k", plik)
        await proc.wait()
    if not g.get("media"):
        return "brak głośnika"
    await _usluga(hass, "media_player", "play_media", {"entity_id": g["media"], "media_content_type": "music",
                                                       "media_content_id": f"media-source://media_source/local/domowy_duch/szum_{kolor}.mp3"})
    await _usluga(hass, "media_player", "repeat_set", {"entity_id": g["media"], "repeat": "one"})
    st = _st(hass)
    st.setdefault("szum", {})[g["satelita"]] = t = time.monotonic()

    async def _koniec() -> None:
        await asyncio.sleep(max(5, minut) * 60)
        if st["szum"].get(g["satelita"]) == t:
            await _usluga(hass, "media_player", "media_stop", {"entity_id": g["media"]})

    hass.async_create_task(_koniec())
    return f"szum {kolor} na {minut} min"


_WRAZLIWE = ("zam", "bram", "alarm", "drzwi", "domofon", "furtk")


async def zapytaj(hass, pytanie: str, tak: str, nie: str | None = None) -> None:
    """Propozycja Ducha jako pytanie na Nabu: „Zgasić światło w kuchni?” → „tak” = to samo co przycisk TAK
    w telefonie. Nigdy przy zamkach, bramie, alarmie, drzwiach (tylko telefon). Pomysł: assist_satellite.ask_question
    (HA 2025.7+), wyoming-enhancements (FutureProofHomes); wykonanie własne."""
    if any(w in pytanie.lower() for w in _WRAZLIWE):
        return
    if not any(s.state == "home" for s in hass.states.async_all("person")):
        return
    cele = [g for g in znajdz(hass).values() if (st := hass.states.get(g["satelita"])) and st.state == "idle"]
    if not cele:
        return
    g = next((x for x in cele if x["satelita"] == hass.data.get(f"{DOMAIN}_nabu_rozmowa")), cele[0])
    try:
        odp = await hass.services.async_call("assist_satellite", "ask_question", {
            "entity_id": g["satelita"], "question": bez_paska(pytanie), "preannounce": True,
            "answers": [{"id": "tak", "sentences": ["tak", "jasne", "dawaj", "zrób to", "ok", "pewnie", "poproszę"]},
                        {"id": "nie", "sentences": ["nie", "zostaw", "nie trzeba", "później", "nie teraz"]}]},
            blocking=True, return_response=True)
    except Exception:
        _LOGGER.debug("Pytanie na Nabu nie wyszło", exc_info=True)
        return
    wynik = ((odp or {}).get(g["satelita"]) or odp or {})
    ident = (wynik.get("id") if isinstance(wynik, dict) else None)
    akcja = tak if ident == "tak" else (nie if ident == "nie" else None)
    _zdarzenie(hass, g, "odpowiedz", odpowiedz=ident)
    if akcja:
        hass.bus.async_fire("mobile_app_notification_action", {"action": akcja, "zrodlo": "nabu"})


# ---------- głośność do hałasu i pory ----------
async def glosnosc_do_mowy(hass, satelita: str | None) -> None:
    """Krzyczysz przez hałas → Nabu odpowie głośniej; szepczesz → ciszej. Po odpowiedzi wraca.
    Pomysł: Plum-Satellite-Configs (dynamiczna głośność); tu z pomiaru Ucha Ducha, bez zmian w firmware."""
    from . import sytuacja

    gl = znajdz(hass)
    g = gl.get(satelita or "")
    if not g or not g.get("media"):
        return
    poziom = sytuacja.poziom_mowy(hass)
    s = hass.states.get(g["media"])
    v = s.attributes.get("volume_level") if s else None
    if v is None or poziom not in ("glosno", "szept"):
        return
    nowa = min(1.0, v + 0.25) if poziom == "glosno" else max(0.15, v - 0.2)
    await _usluga(hass, "media_player", "volume_set", {"entity_id": g["media"], "volume_level": round(nowa, 2)})

    async def _wroc() -> None:
        await asyncio.sleep(20)
        await _usluga(hass, "media_player", "volume_set", {"entity_id": g["media"], "volume_level": v})

    hass.async_create_task(_wroc())


GLOS_NOC = 0.3


def _glos_noc(hass) -> float:
    """Suwak „🌙 Głośność Nabu w nocy” (encja Ducha), domyślnie 30%."""
    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    for g in znajdz(hass).values():  # suwak w samym Nabu (działa też bez HA) ma pierwszeństwo
        if g.get("glos_noc") and (s := hass.states.get(g["glos_noc"])) and s.state not in ("unavailable", "unknown"):
            try:
                return max(0.05, min(1.0, float(s.state) / 100))
            except ValueError:
                pass
    try:
        return max(0.05, min(1.0, float((eng.options if eng else {}).get("nabu_glos_noc", 30)) / 100))
    except (TypeError, ValueError):
        return GLOS_NOC


def _glosnik_w_pokoju(hass, g: dict) -> str | None:
    """Inny głośnik w pokoju Nabu (np. Google Home w salonie); zapas: media_player.salon."""
    ent = er.async_get(hass)
    lepsze = []
    for st in hass.states.async_all("media_player"):
        if st.entity_id == g.get("media") or st.state == "unavailable":
            continue
        e = ent.async_get(st.entity_id)
        if not e or _pokoj(hass, st.entity_id) != g.get("pokoj"):
            continue
        if (e.platform or "") in ("esphome", "music_assistant", "dlna_dmr"):
            continue
        lepsze.append(st.entity_id)
    if lepsze:
        return sorted(lepsze, key=lambda x: (x != "media_player.salon", x))[0]
    return "media_player.salon" if hass.states.get("media_player.salon") else None


async def odpowiedz_na_glosniku(hass, satelita: str | None, mowa: str) -> None:
    """Opcja „🔊 Nabu odpowiada na”: Nabu / głośnik w pokoju / oba (dawny „Wybór głośnika” z firmware).
    Przy „głośnik” Nabu na czas odpowiedzi ma głośność 0, a odpowiedź gra głos Ducha na głośniku w pokoju."""
    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    tryb = (eng.options if eng else {}).get("nabu_odpowiedz", "nabu")
    if tryb == "nabu" or not mowa or not satelita:
        return
    g = znajdz(hass).get(satelita)
    if not g:
        return
    cel = _glosnik_w_pokoju(hass, g)
    if not cel:
        return
    tts = "tts.glos_ducha" if hass.states.get("tts.glos_ducha") else None
    if not tts:
        return
    stara = None
    if tryb == "glosnik" and g.get("media") and (s := hass.states.get(g["media"])):
        stara = s.attributes.get("volume_level")
        await _usluga(hass, "media_player", "volume_set", {"entity_id": g["media"], "volume_level": 0})
    if (v := (_st(hass)["sciszone"].get(satelita) or {}).pop(cel, None)) is not None:
        await _usluga(hass, "media_player", "volume_set", {"entity_id": cel, "volume_level": v})
    await _usluga(hass, "tts", "speak", {"entity_id": tts, "media_player_entity_id": cel,
                                          "message": bez_paska(mowa)})
    if stara is not None:
        async def _wroc() -> None:
            for _ in range(60):
                await asyncio.sleep(1)
                st = hass.states.get(satelita)
                if st and st.state == "idle":
                    break
            await asyncio.sleep(1)
            await _usluga(hass, "media_player", "volume_set", {"entity_id": g["media"], "volume_level": stara})

        hass.async_create_task(_wroc())


async def pora_glosnosci(hass) -> None:
    """Co kilka minut: nocą Nabu ciszej (zapamiętuje dzienną głośność i oddaje ją rano). Inna głośność w każdym
    pokoju = każdy Nabu pamięta swoją. Pomysł: ha-voice-room-profiles (wroadd); wykonanie własne."""
    st = _st(hass).setdefault("pora", {})
    noc = _noc(hass)
    for g in znajdz(hass).values():
        if g.get("noc_fw"):
            continue  # firmware 2 ścisza sam (🌙 Noc od/do, 🌙 Głośność w nocy) – bez dublowania
        if not g.get("media") or not (s := hass.states.get(g["media"])) or s.attributes.get("volume_level") is None:
            continue
        v = s.attributes["volume_level"]
        p = st.setdefault(g["satelita"], {"dzien": v, "noc": GLOS_NOC, "teraz": None})
        p["noc"] = _glos_noc(hass)
        if noc and p["teraz"] != "noc":
            p["dzien"] = v
            p["teraz"] = "noc"
            if v > p["noc"]:
                await _usluga(hass, "media_player", "volume_set", {"entity_id": g["media"], "volume_level": p["noc"]})
        elif not noc and p["teraz"] != "dzien":
            if p["teraz"] == "noc":
                p["noc"] = min(v, 0.6)
                await _usluga(hass, "media_player", "volume_set", {"entity_id": g["media"], "volume_level": p["dzien"]})
            p["teraz"] = "dzien"


# ---------- ogłoszenia, interkom ----------
async def ogloszenie(hass, tekst: str, pokoj: str | None = None, noca: bool = False) -> bool:
    """Mówi na Nabu (w danym pokoju albo wszystkich wolnych). False = żaden Nabu nie mógł (albo noc – Duch milczy)."""
    if _noc(hass) and not noca:
        return False
    ok = False
    for g in znajdz(hass).values():
        if pokoj and g.get("pokoj") != pokoj:
            continue
        if (st := hass.states.get(g["satelita"])) and st.state == "idle":
            await _usluga(hass, "assist_satellite", "announce", {"entity_id": g["satelita"], "message": bez_paska(tekst)})
            ok = True
    return ok


def _pokoj_z_nazwy(hass, nazwa: str) -> str | None:
    from homeassistant.helpers import area_registry as ar  # noqa: PLC0415

    n = nazwa.lower().strip()
    for a in ar.async_get(hass).async_list_areas():
        if a.name.lower() in n or n in a.name.lower() or any(al.lower() in n for al in (a.aliases or ())):
            return a.id
    return None


class Powiedz(llm.Tool):
    name = "duch_powiedz"
    description = ("Interkom: „powiedz Kubie, że obiad”, „ogłoś w salonie…”, „powiedz wszystkim…”. "
                   "kto = imię domownika (jego telefon + głośnik w jego pokoju) albo pokoj = nazwa pokoju, tekst = co powiedzieć.")
    parameters = vol.Schema({vol.Required("tekst"): str, vol.Optional("kto"): str, vol.Optional("pokoj"): str})

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        tekst = str(a["tekst"])[:300]
        kto, pokoj = str(a.get("kto") or ""), a.get("pokoj")
        area = _pokoj_z_nazwy(hass, pokoj) if pokoj else None
        if kto and not area:
            area = _pokoj_z_nazwy(hass, kto)  # „pokój Kuby”
        gdzie = []
        # 13/20: komunikat idzie za osobą – poza domem tylko telefon; gdy dom śpi, nie mówi głośno
        poza = False
        if kto:
            from .rzeczy import osoba_encja  # noqa: PLC0415

            if (oe := osoba_encja(hass, kto, None)) and (os_ := hass.states.get(oe)) and os_.state != "home":
                poza = True
        try:
            from .dom_wie import spi_dom  # noqa: PLC0415

            spi = spi_dom(hass)
        except Exception:  # noqa: BLE001
            spi = False
        if poza or (spi and kto):
            pass
        elif await ogloszenie(hass, tekst, area, noca=True):
            gdzie.append("głośnik")
        elif area:
            for m in _w_pokoju(hass, "media_player", area):
                from .rece import _engine

                if (e := _engine(hass)) and e.options.get("tts_entity"):
                    await _usluga(hass, "tts", "speak", {"entity_id": e.options["tts_entity"], "media_player_entity_id": m, "message": tekst})
                    gdzie.append("głośnik w pokoju")
                    break
        if kto:
            uslugi = [u for u in hass.services.async_services().get("notify", {}) if u.startswith("mobile_app_")]
            if cel := next((u for u in uslugi if kto.lower()[:4] in u), None):
                await _usluga(hass, "notify", cel, {"title": "📢 Wiadomość z domu", "message": tekst})
                gdzie.append("telefon")
        return {"przekazane": gdzie or ["nigdzie – brak głośnika i telefonu"], "jak_mowic": "krótko: przekazane"}


# ---------- odliczanie do wyjścia ----------
async def odliczanie(hass, g: dict, minut: int, tekst: str) -> None:
    """Pierścień znika po kawałku co minutę (pomarańczowy), na 2 min przed miga, na koniec dzwonek + ogłoszenie."""
    st = _st(hass).setdefault("odliczanie", {})
    st[g["satelita"]] = t = time.monotonic()
    for zostalo in range(minut, 0, -1):
        if st.get(g["satelita"]) != t:
            return
        hass.async_create_task(_blysk(hass, g, (255, 170, 40), round(zostalo / minut * 100), 4 if zostalo > 2 else 8))
        await asyncio.sleep(60)
    if st.get(g["satelita"]) == t:
        await ogloszenie(hass, tekst or "Czas wychodzić!")


# ---------- ostrzeżenia pogodowe ----------
_GROZNE = {"lightning": "burza", "lightning-rainy": "burza", "hail": "grad", "exceptional": "groźna pogoda"}


def ostrzezenie(prognoza: list[dict]) -> str | None:
    """Z prognozy godzinowej (12 h): burza, grad, wichura (≥60 km/h), gołoledź (≤0 °C i opad). Czysta logika."""
    for f in prognoza[:12]:
        godz = str(f.get("datetime", ""))[11:16]
        if (c := f.get("condition")) in _GROZNE:
            return f"{_GROZNE[c]} około {godz}"
        if (f.get("wind_gust_speed") or f.get("wind_speed") or 0) >= 60:
            return f"wichura około {godz}"
        t, op = f.get("temperature"), f.get("precipitation") or 0
        if t is not None and t <= 0 and op > 0:
            return f"gołoledź około {godz}"
    return None


async def sprawdz_pogode(hass) -> None:
    st = _st(hass)
    w = next(iter(hass.states.async_all("weather")), None)
    if not w:
        return
    try:
        r = await hass.services.async_call("weather", "get_forecasts", {"entity_id": w.entity_id, "type": "hourly"},
                                           blocking=True, return_response=True)
        prog = r[w.entity_id]["forecast"]
    except Exception:  # noqa: BLE001
        return
    co = ostrzezenie(prog)
    dzis = time.strftime("%Y-%m-%d")
    if not co or st.get("pogoda_dzien") == (dzis, co.split()[0]):
        return
    st["pogoda_dzien"] = (dzis, co.split()[0])
    pokaz(hass, (255, 140, 0), 100, wszystkie=True)
    from .rece import _engine

    if e := _engine(hass):
        await e.deliver(f"Uwaga na pogodę: {co}.", tag="pogoda_ostrzezenie", speak=False)


NARZEDZIA = (Glosnik, ZnajdzTelefon, Powiedz)

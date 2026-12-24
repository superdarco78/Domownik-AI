"""Nauka słuchu od razu (24.12): gdy Duch nie dosłyszał („Nie dosłyszałem…”), a domownik zaraz powtórzył
i tym razem się udało, Duch zapamiętuje: przekręcone zdanie → właściwe. Następnym razem rozumie od razu.
Pamięć w .storage (domownik_nauka_sluchu), bez czekania na nocny przegląd."""
from __future__ import annotations

import re
import time

from homeassistant.helpers.storage import Store

_KLUCZ = "domownik_nauka_sluchu"
_dane: dict = {"slownik": {}, "polecenia": {}}
_store: Store | None = None
_ostatnie: dict = {}


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


async def wczytaj(hass) -> None:
    global _store, _dane  # noqa: PLW0603
    if _store is None:
        _store = Store(hass, 1, _KLUCZ)
        _dane = await _store.async_load() or {"slownik": {}}
        _dane.setdefault("polecenia", {})


def popraw(t: str) -> str:
    return _dane["slownik"].get(_norm(t), t)


# Polecenia, które AI wykonało dobrze: po 2 takich samych razach Duch robi je sam, od razu, bez AI.
_USLUGI_OK = {
    "light.turn_on", "light.turn_off", "light.toggle", "switch.turn_on", "switch.turn_off", "switch.toggle",
    "fan.turn_on", "fan.turn_off", "cover.open_cover", "cover.close_cover", "cover.stop_cover",
    "media_player.media_pause", "media_player.media_play", "media_player.turn_on", "media_player.turn_off",
    "script.turn_on", "scene.turn_on", "input_boolean.turn_on", "input_boolean.turn_off",
}
_NIGDY = ("lock.", "alarm_control_panel.", "brama", "garaz", "gate", "garage", "domofon", "furtk",
          "parental", "block_internet", "plugin", "gniazd")
_ZLE = re.compile(r"^\W*(nie to|nie ta|nie ten|nie tę|nie tak|źle|zle|cofnij|odwróć)\b", re.I)
_CZAS = {"turn_on": "Włączam", "turn_off": "Wyłączam", "toggle": "Przełączam", "open_cover": "Otwieram",
         "close_cover": "Zamykam", "stop_cover": "Zatrzymuję", "media_pause": "Pauza na", "media_play": "Puszczam"}


def _do_nauki(uslugi: list[dict] | None) -> list[dict] | None:
    if not uslugi or len(uslugi) > 3:
        return None
    wynik = []
    for w in uslugi:
        u = str(w.get("usluga", ""))
        encje = re.findall(r"[a-z_]+\.[a-z0-9_]+", str(w.get("encja", "")))
        dane = {k for k in (w.get("dane") or {}) if not k.startswith("entity_id")}
        if u not in _USLUGI_OK or not encje or dane or any(n in e for e in encje for n in _NIGDY):
            return None
        wynik.append({"usluga": u, "encje": encje})
    return wynik


def wyuczone(t: str) -> list[dict] | None:
    p = _dane.get("polecenia", {}).get(_norm(t))
    return p["uslugi"] if p and p.get("razy", 0) >= 2 else None


def najblizsze_polecenie(t: str) -> str:
    """J: przewidywanie zdania z historii – najbardziej podobne polecenie, które już się udawało."""
    import difflib  # noqa: PLC0415

    k = _norm(t)
    if len(k) < 6:
        return ""
    znane = [x for x, v in (_dane.get("polecenia") or {}).items() if v.get("razy", 0) >= 1]
    znane += list(dict.fromkeys(str(v) for v in (_dane.get("slownik") or {}).values()))
    m = difflib.get_close_matches(k, [_norm(x) for x in znane], n=1, cutoff=0.62)
    if not m or m[0] == k:
        return ""
    return f"PODOBNE UDANE POLECENIE Z PRZESZŁOŚCI: „{m[0]}” – słuch mógł przekręcić właśnie to."


async def wykonaj(hass, uslugi: list[dict], context) -> str:
    nazwy, slowo = [], None
    for w in uslugi:
        dom, _, usl = w["usluga"].partition(".")
        await hass.services.async_call(dom, usl, {"entity_id": w["encje"]}, blocking=True, context=context)
        slowo = slowo or _CZAS.get(usl, "Robię:")
        for e in w["encje"]:
            st = hass.states.get(e)
            nazwy.append(st.name if st else e)
    from .tts import po_ludzku  # noqa: PLC0415

    return f"{slowo} {', '.join(po_ludzku(n).lower() for n in nazwy[:4])}."


_UDANE = ("ai", "szybka", "wyuczone", "ai_zgadl")
_NIEUDANE = ("ai", "ai_zgadl", "dopytaj")


def _podobne(a: str, b: str) -> bool:
    """Przekręcone i poprawne zdanie brzmią podobnie albo mają ten sam czasownik („zapal w kierunku” ~ „zapal w kuchni”)."""
    import difflib  # noqa: PLC0415

    if not a or not b or a == b:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.5 or a.split()[0] == b.split()[0]


def _zwyczaj(teraz_h: int, uslugi: list[dict]) -> None:
    """Co domownicy zwykle robią o tej godzinie (do domysłów przy niepełnym poleceniu)."""
    zw = _dane.setdefault("zwyczaje", {})
    for w in uslugi:
        for e in w["encje"]:
            k = f"{teraz_h}|{w['usluga']}|{e}"
            zw[k] = zw.get(k, 0) + 1
    if len(zw) > 600:
        for k in sorted(zw, key=zw.get)[:100]:
            zw.pop(k, None)


def zwyczaje_teraz(hass, godzina: int) -> str:
    """Linijka do mózgu: „o tej porze zwykle: wyłącz lampka nocna (5×) …” – godzina ±1."""
    zw = _dane.get("zwyczaje", {})
    licz: dict = {}
    for k, n in zw.items():
        h, u, e = k.split("|", 2)
        if abs(int(h) - godzina) <= 1 or abs(int(h) - godzina) == 23:
            licz[(u, e)] = licz.get((u, e), 0) + n
    top = [x for x in sorted(licz.items(), key=lambda x: -x[1]) if x[1] >= 2][:4]
    if not top:
        return ""
    czesci = []
    for (u, e), n in top:
        st = hass.states.get(e)
        czesci.append(f"{_CZAS.get(u.partition('.')[2], u)} {st.name if st else e} ({n}×)")
    return ("ZWYCZAJE O TEJ PORZE (gdy polecenie jest niepełne, np. samo „zgaś”/„włącz”, wybierz stąd): "
            + "; ".join(czesci) + ".")


def lekcje(t: str) -> str:
    """Linijka do mózgu: co domownik cofnął po takich słowach – tego nie powtarzać."""
    lk = _dane.get("cofniete", {}).get(_norm(t))
    if not lk:
        return ""
    return ("LEKCJA Z COFNIĘCIA: po tych słowach ostatnio zrobiłeś " + ", ".join(lk[:3])
            + " i domownik to zaraz cofnął – zrób coś innego (najbliższe pasujące), nie to samo.")


_wykonane: dict = {}  # encja → (tekst, usługa, kiedy)
_PRZECIWNE = {"turn_on": "off", "turn_off": "on", "open_cover": "closed", "close_cover": "open"}


def sledz_cofniecia(hass) -> None:
    """Nauka z „nie”: Duch coś włączył, a domownik w ciągu 2 min to wyłączył – zapamiętaj jako złe."""
    from homeassistant.const import EVENT_STATE_CHANGED  # noqa: PLC0415

    def _na_zmiane(ev) -> None:
        e = ev.data.get("entity_id")
        w = _wykonane.get(e)
        if not w:
            return
        tekst, usl, kiedy = w
        dt = time.monotonic() - kiedy
        if dt > 120:
            _wykonane.pop(e, None)
            return
        nowy = ev.data.get("new_state")
        if dt < 4 or not nowy or nowy.state != _PRZECIWNE.get(usl.partition(".")[2]):
            return
        _wykonane.pop(e, None)
        k = _norm(tekst)
        _dane.setdefault("polecenia", {}).pop(k, None)
        cf = _dane.setdefault("cofniete", {})
        cf[k] = ([f"{usl} {nowy.name}"] + [x for x in cf.get(k, []) if nowy.name not in x])[:3]
        if len(cf) > 200:
            cf.pop(next(iter(cf)))
        if _store:
            _store.async_delay_save(lambda: _dane, 5)

    hass.bus.async_listen(EVENT_STATE_CHANGED, _na_zmiane)


def zapisz_wynik(hass, kto: str, tekst: str, droga: str, uslugi: list[dict] | None = None) -> None:
    """Wołane po każdej odpowiedzi. Uczy się z pary: nie dosłyszał → powtórzone w ciągu 60 s i udane.
    Do tego: polecenie, które AI wykonało, zapamiętuje; po 2 takich samych razach robi je samo."""
    teraz = time.monotonic()
    prev = _ostatnie.get(kto)
    _ostatnie[kto] = (tekst, droga, teraz, bool(uslugi))
    try:
        if droga in ("ai", "wyuczone", "ai_zgadl") and (zrob := _do_nauki(uslugi)):
            from homeassistant.util import dt as dt_util  # noqa: PLC0415

            _zwyczaj(dt_util.now().hour, zrob)
            for w in zrob:
                for e in w["encje"]:
                    _wykonane[e] = (tekst, w["usluga"], teraz)
        # Przepisywanie pomyłek (jak w dużych asystentach): nic nie zrobił, a zaraz potem podobne zdanie
        # się udało – od teraz przekręcone = to udane, dla wszystkich domowników.
        if (prev and teraz - prev[2] < 90 and prev[1] in _NIEUDANE and not (prev[3] if len(prev) > 3 else False)
                and droga in _UDANE and (uslugi or droga == "szybka")
                and _podobne(_norm(prev[0]), _norm(tekst)) and 2 <= len(_norm(prev[0]).split()) <= 8):
            _dane["slownik"][_norm(prev[0])] = tekst
            if len(_dane["slownik"]) > 300:
                _dane["slownik"].pop(next(iter(_dane["slownik"])))
    except Exception:  # noqa: BLE001
        pass
    pol = _dane.setdefault("polecenia", {})
    zmiana = False
    if prev and teraz - prev[2] < 60 and prev[1] in ("ai", "wyuczone") and _ZLE.search(tekst or ""):
        # „nie, nie to” zaraz po wykonaniu – zapomnij to polecenie
        zmiana = pol.pop(_norm(prev[0]), None) is not None
    elif droga == "ai" and (nowe := _do_nauki(uslugi)) and len(_norm(tekst).split()) <= 8:
        k = _norm(tekst)
        stare = pol.get(k)
        pol[k] = {"uslugi": nowe, "razy": (stare["razy"] + 1) if stare and stare["uslugi"] == nowe else 1}
        if len(pol) > 300:
            pol.pop(next(iter(pol)))
        zmiana = True
    if _store:
        _store.async_delay_save(lambda: _dane, 5)
    if not prev or teraz - prev[2] > 60 or prev[1] not in ("dopytaj",):
        return
    if droga in ("dopytaj", "szum", "stop", "echo", "samo_slowo", "telewizor", "urwane") or not tekst:
        return
    zle = _norm(prev[0])
    if zle and zle != _norm(tekst):
        _dane["slownik"][zle] = tekst
        if len(_dane["slownik"]) > 300:
            _dane["slownik"].pop(next(iter(_dane["slownik"])))
        if _store:
            _store.async_delay_save(lambda: _dane, 5)

"""Kronika domu: pamiętnik Ducha, kapsuła czasu, książka serwisowa domu, bajka w odcinkach,
niedokończone wątki, żarty rodziny i to, jak długo Duch zna każdego domownika.

Wszystko lokalnie w pamięci Ducha (store „rece”), bez nowych automatyzacji.
- Pamiętnik: co noc refleksja dopisuje wpis dnia z komentarzem Ducha („co pisałeś w zeszłą środę?”,
  w sylwestra „rok w naszym domu”).
- Kapsuła czasu: „przypomnij mi to za rok” – wiadomość wraca danego dnia rano.
- Książka serwisowa: „filtr okapu wymieniłem dziś, co trzy miesiące” – Duch sam przypomni, gdy minie termin.
- Bajka w odcinkach: streszczenie każdego odcinka, żeby jutro był ciąg dalszy z tymi samymi bohaterami.
- Wątki: niedokończone sprawy z rozmów, raz wracają po kilku dniach („I jak w końcu z tym autem?”).
- Żarty rodziny: z czego się śmialiście – czasem do tego wraca, gdy znacie się dłużej.
"""

from __future__ import annotations

import logging
import random
import re
from datetime import date, datetime, timedelta

import voluptuous as vol
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def _st(hass) -> dict:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("kronika", {})


def _zapisz(hass) -> None:
    from .rece import _save  # noqa: PLC0415

    _save(hass)


def _dzis() -> date:
    return dt_util.now().date()


def _data(t: str | None) -> date | None:
    try:
        return date.fromisoformat(str(t)[:10]) if t else None
    except ValueError:
        return None


# ---------- pamiętnik ----------
def dopisz_pamietnik(hass, dzien: date, tekst: str) -> None:
    tekst = (tekst or "").strip()
    if not tekst:
        return
    p = _st(hass).setdefault("pamietnik", {})
    k = dzien.isoformat()
    p[k] = (p[k] + " " + tekst) if k in p and tekst not in p[k] else tekst
    p[k] = p[k][:900]
    for stary in sorted(p)[:-800]:  # ~2 lata
        p.pop(stary, None)


class Pamietnik(llm.Tool):
    name = "duch_pamietnik"
    description = (
        "Twój pamiętnik – kronika domu, dzień po dniu, z Twoimi komentarzami. Użyj, gdy ktoś pyta, co się działo "
        "danego dnia („co pisałeś w zeszłą środę”, „co robiliśmy w listopadzie”), o wspomnienia, albo prosi o "
        "podsumowanie roku/miesiąca („rok w naszym domu”). Podaj od i do (RRRR-MM-DD); jeden dzień = samo od. "
        "Opowiedz własnymi słowami, krótko, jak wspomnienie, z humorem, bez czytania dat jak listy."
    )
    parameters = vol.Schema({vol.Optional("od"): str, vol.Optional("do"): str, vol.Optional("szukaj"): str})

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        p = _st(hass).get("pamietnik") or {}
        if not p:
            return {"pamietnik": "jeszcze nic nie zapisałem – pierwszy wpis powstanie dzisiejszej nocy"}
        od = _data(a.get("od")) or (_dzis() - timedelta(days=7))
        do = _data(a.get("do")) or (od if a.get("od") else _dzis())
        szukaj = str(a.get("szukaj") or "").lower().strip()
        wpisy = {k: v for k, v in sorted(p.items()) if od.isoformat() <= k <= do.isoformat()
                 and (not szukaj or szukaj in v.lower())}
        if not wpisy:
            return {"pamietnik": "z tych dni nie mam wpisów", "najstarszy_wpis": min(p)}
        if len(wpisy) > 60:  # długi okres: co któryś dzień, żeby zmieścić
            klucze = list(wpisy)
            krok = len(klucze) // 60 + 1
            wpisy = {k: wpisy[k] for k in klucze[::krok]}
        ud = _st(hass).get("udane_dni") or {}
        oceny = {k: ud[k]["wynik"] for k in wpisy if k in ud and ud[k].get("wynik") is not None}
        return {"wpisy": wpisy, **({"udany_dzien_0_100": oceny} if oceny else {})}


# ---------- kapsuła czasu ----------
class Kapsula(llm.Tool):
    name = "duch_kapsula"
    description = (
        "Kapsuła czasu: wiadomość do siebie (albo kogoś z domu) w przyszłości – „przypomnij mi to za rok”, "
        "„za miesiąc zapytaj Kubę, czy…”. Podaj tekst i albo za_dni, albo data (RRRR-MM-DD). dla = imię albo 'ja'. "
        "Tego dnia rano wiadomość wróci na telefon i do panelu. Potwierdź krótko, bez zdradzania treści na nowo."
    )
    parameters = vol.Schema({
        vol.Required("tekst"): str,
        vol.Optional("za_dni"): vol.All(vol.Coerce(int), vol.Range(1, 3650)),
        vol.Optional("data"): str,
        vol.Optional("dla", default="ja"): str,
    })

    async def async_call(self, hass, tool_input, llm_context):
        from .rzeczy import osoba_encja  # noqa: PLC0415

        a = tool_input.tool_args
        kiedy = _data(a.get("data")) or (_dzis() + timedelta(days=int(a.get("za_dni") or 365)))
        if kiedy <= _dzis():
            kiedy = _dzis() + timedelta(days=1)
        osoba = osoba_encja(hass, str(a.get("dla") or "ja"), getattr(llm_context.context, "user_id", None))
        k = _st(hass).setdefault("kapsuly", [])
        k.append({"tekst": str(a["tekst"])[:500], "kiedy": kiedy.isoformat(), "dla": osoba,
                  "zapisane": dt_util.now().isoformat(timespec="minutes"), "wyslane": False})
        del k[:-100]
        _zapisz(hass)
        return {"zapisane_na": kiedy.isoformat()}


# ---------- książka serwisowa domu ----------
class Serwis(llm.Tool):
    name = "duch_serwis"
    description = (
        "Książka serwisowa domu: rzeczy do okresowej wymiany albo sprawdzenia (filtr okapu, filtr wody, odkamienianie "
        "pralki, przegląd pieca, baterie w czujnikach, olej w aucie). akcja: 'dodaj' (co, co_ile_dni, ostatnio = "
        "RRRR-MM-DD albo 'dzis'), 'zrobione' (co – dziś wymienione/zrobione), 'lista', 'usun' (co). Gdy minie termin, "
        "sam przypomnisz rano. Gdy ktoś mówi „wymieniłem filtr”, użyj 'zrobione'."
    )
    parameters = vol.Schema({
        vol.Required("akcja"): vol.In(["dodaj", "zrobione", "lista", "usun"]),
        vol.Optional("co"): str,
        vol.Optional("co_ile_dni"): vol.All(vol.Coerce(int), vol.Range(1, 3650)),
        vol.Optional("ostatnio"): str,
    })

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        s = _st(hass).setdefault("serwis", [])
        co = str(a.get("co") or "").strip()[:80]
        trafione = [x for x in s if co and (co.lower() in x["co"].lower() or x["co"].lower() in co.lower())]
        akcja = a["akcja"]
        if akcja == "lista":
            return {"serwis": [{**x, "nastepny": termin(x).isoformat()} for x in s] or "książka serwisowa jest pusta"}
        if not co:
            return {"blad": "podaj, czego dotyczy"}
        if akcja == "usun":
            for x in trafione:
                s.remove(x)
            _zapisz(hass)
            return {"usuniete": len(trafione)}
        ostatnio = _dzis() if (a.get("ostatnio") in (None, "", "dzis", "dziś")) else (_data(a.get("ostatnio")) or _dzis())
        if akcja == "zrobione" and trafione:
            for x in trafione:
                x["ostatnio"] = _dzis().isoformat()
                x.pop("przypomniane", None)
            _zapisz(hass)
            return {"zapisane": [{"co": x["co"], "nastepny": termin(x).isoformat()} for x in trafione]}
        if akcja == "zrobione" and not a.get("co_ile_dni"):
            return {"pytanie": "nie znam jeszcze tej rzeczy – zapytaj krótko, co ile ją wymieniać, i dodaj ('dodaj')"}
        for x in trafione:
            s.remove(x)
        nowy = {"co": co, "co_ile_dni": int(a.get("co_ile_dni") or 90), "ostatnio": ostatnio.isoformat()}
        s.append(nowy)
        del s[:-60]
        _zapisz(hass)
        return {"dodane": co, "nastepny": termin(nowy).isoformat()}


def termin(x: dict) -> date:
    return (_data(x.get("ostatnio")) or _dzis()) + timedelta(days=int(x.get("co_ile_dni") or 90))


# ---------- bajka w odcinkach ----------
class Bajka(llm.Tool):
    name = "duch_bajka"
    description = (
        "Bajka w odcinkach (np. dla Kuby na dobranoc). Przed opowiadaniem: akcja 'poprzednie' (dla = imię) – dostaniesz "
        "bohaterów i streszczenia ostatnich odcinków; opowiedz ciąg dalszy z tymi samymi bohaterami. Po opowiedzeniu: "
        "'zapisz' (dla, streszczenie 1–2 zdania, bohaterowie). 'nowa' zaczyna nową historię."
    )
    parameters = vol.Schema({
        vol.Required("akcja"): vol.In(["poprzednie", "zapisz", "nowa"]),
        vol.Optional("dla", default="dzieci"): str,
        vol.Optional("streszczenie"): str,
        vol.Optional("bohaterowie"): str,
    })

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        b = _st(hass).setdefault("bajki", {})
        dla = str(a.get("dla") or "dzieci").strip().lower()[:30]
        h = b.setdefault(dla, {"bohaterowie": "", "odcinki": []})
        if a["akcja"] == "nowa":
            b[dla] = {"bohaterowie": str(a.get("bohaterowie") or "")[:200], "odcinki": []}
            _zapisz(hass)
            return {"nowa_historia": "wymyśl nowych bohaterów i opowiedz pierwszy odcinek, potem 'zapisz'"}
        if a["akcja"] == "zapisz":
            if a.get("bohaterowie"):
                h["bohaterowie"] = str(a["bohaterowie"])[:200]
            h["odcinki"].append({"kiedy": _dzis().isoformat(), "co": str(a.get("streszczenie") or "")[:300]})
            del h["odcinki"][:-30]
            _zapisz(hass)
            return {"zapisane": f"odcinek {len(h['odcinki'])}"}
        if not h["odcinki"]:
            return {"brak": "to będzie pierwszy odcinek – wymyśl bohaterów (najlepiej z imieniem dziecka), opowiedz, potem 'zapisz'"}
        return {"bohaterowie": h["bohaterowie"], "ostatnie_odcinki": h["odcinki"][-5:], "numer_nastepnego": len(h["odcinki"]) + 1}


# ---------- wątki, żarty, znajomość ----------
def dopisz_watek(hass, kto: str | None, tekst: str) -> None:
    w = _st(hass).setdefault("watki", [])
    tekst = (tekst or "").strip()[:200]
    if tekst and not any(x["tekst"] == tekst for x in w):
        w.append({"kto": (kto or "").strip()[:30], "tekst": tekst, "kiedy": _dzis().isoformat(), "pokazany": 0})
        del w[:-40]


def dopisz_zart(hass, tekst: str) -> None:
    z = _st(hass).setdefault("zarty", [])
    tekst = (tekst or "").strip()[:200]
    if tekst and tekst not in z:
        z.append(tekst)
        del z[:-40]


def znajomosc(hass, kto: str | None) -> dict:
    """Licznik rozmów i data poznania – relacja dojrzewa z czasem."""
    zn = _st(hass).setdefault("znajomosc", {})
    k = (kto or "?").strip()[:30] or "?"
    z = zn.setdefault(k, {"od": _dzis().isoformat(), "rozmow": 0})
    z["rozmow"] += 1
    z["ostatnio"] = _dzis().isoformat()
    return z


def do_rozmowy(hass, kto: str | None, los: random.Random | None = None) -> str:
    """Kawałek kontekstu do bieżącej rozmowy: etap znajomości, jeden stary wątek, czasem żart rodziny,
    zaległe sprawy z książki serwisowej."""
    r = los or random
    try:
        z = znajomosc(hass, kto)
        dni = (_dzis() - (_data(z["od"]) or _dzis())).days
        n = z["rozmow"]
        if dni < 7 and n < 40:
            etap = ("ZNAJOMOŚĆ: dopiero się poznajecie (od kilku dni). Bądź swobodny, ale nie udawaj wspólnych historii, "
                    "których nie było; chętnie dowiedz się czegoś o rozmówcy.")
        elif dni < 45:
            etap = (f"ZNAJOMOŚĆ: znacie się już {dni} dni i {n} rozmów – luźniej, możesz nawiązać do tego, co razem "
                    "przeszliście (z pamięci i pamiętnika).")
        else:
            etap = (f"ZNAJOMOŚĆ: jesteście jak starzy kumple ({dni} dni, {n} rozmów) – luźny język, wspólne historie, "
                    "czasem docinek jak między swoimi.")
        czesci = [etap]
        st = _st(hass)
        if kto:
            stare = [w for w in st.get("watki", []) if w.get("kto", "").lower() in (kto.lower(), "", "dom")
                     and (_dzis() - (_data(w["kiedy"]) or _dzis())).days >= 2 and w.get("pokazany", 0) < 2]
            if stare and r.random() < 0.5:
                w = r.choice(stare)
                w["pokazany"] = w.get("pokazany", 0) + 1
                czesci.append(
                    f"NIEDOKOŃCZONY WĄTEK sprzed paru dni: {w['tekst']} – jeśli to luźna rozmowa (nie polecenie), możesz "
                    "na końcu raz o to zagadnąć jednym krótkim pytaniem. Przy poleceniu pomiń.")
        if dni >= 7 and st.get("zarty") and r.random() < 0.15:
            czesci.append("ŻART RODZINY (możesz nawiązać raz, tylko gdy naprawdę pasuje): " + r.choice(st["zarty"]))
        zalegle = [x["co"] for x in st.get("serwis", []) if termin(x) <= _dzis()]
        if (pd := pomysl_dnia(hass)):
            czesci.append(f"POMYSŁ DNIA (wysłany domownikom): {pd['tytul']} – {pd['co']} Jak: {pd['jak']}. Gdy ktoś każe "
                          "go zrobić, przygotuj automatyzację przez duch_zapisz (zapyta o „tak”).")
        if zalegle:
            czesci.append("ZALEGŁE W KSIĄŻCE SERWISOWEJ (wspomnij tylko przy okazji rozmowy o domu): " + ", ".join(zalegle[:3]))
        return "\n".join(czesci)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("kronika do rozmowy", exc_info=True)
        return ""


# ---------- spokój serwera: autonauka nigdy nie może rozkręcić wiatraka ----------
CPU_MAX = 35.0   # % – powyżej czekamy
TEMP_MAX = 64.0  # °C – NUC wyje od ~67 °C
_CZUJNIKI_CPU = ("sensor.system_monitor_obciazenie_procesora", "sensor.serwer_cpu_usage")
_CZUJNIKI_TEMP = ("sensor.serwer_cpu_temperature",)


def serwer_spokojny(hass) -> bool:
    """True, gdy serwer ma luz. Brak czujników = spokojny (u innych użytkowników)."""
    def _v(eid):
        s = hass.states.get(eid)
        try:
            return float(s.state) if s else None
        except (TypeError, ValueError):
            return None

    cpu = [v for v in map(_v, _CZUJNIKI_CPU) if v is not None]
    temp = [v for v in map(_v, _CZUJNIKI_TEMP) if v is not None]
    return (not cpu or max(cpu) < CPU_MAX) and (not temp or max(temp) < TEMP_MAX)


async def poczekaj_na_spokoj(hass, maks_min: int = 30) -> bool:
    """Delikatnie: czeka (co 2 min), aż serwer się uspokoi; po maks_min rezygnuje."""
    import asyncio  # noqa: PLC0415

    for _ in range(max(1, maks_min // 2)):
        if serwer_spokojny(hass):
            return True
        await asyncio.sleep(120)
    return serwer_spokojny(hass)


# ---------- odkrywca: sam szuka w internecie pomysłów pod ten dom ----------
async def odkryj(hass: HomeAssistant) -> str | None:
    """Raz na dobę (w nocy, 2:30): jeden nietypowy pomysł z internetu (fora, GitHub, blogi) dopasowany do sprzętu w domu.
    Tylko propozycja – wdrożenie dopiero po „tak” domownika (duch_zapisz pyta o zgodę)."""
    import asyncio  # noqa: PLC0415

    from .nauka import mapa_mozliwosci  # noqa: PLC0415
    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    if eng is None or eng.options.get("odkrywca", True) is False or hass.states.get("conversation.jezyk_ai") is None:
        return None
    if not await poczekaj_na_spokoj(hass, 60):
        return None
    st = _st(hass)
    byly = [o["tytul"] for o in st.get("odkrycia", [])][-30:]
    sprzet = (mapa_mozliwosci(hass) or "")[:1800]
    cel = ""
    try:
        o = ocen_wczoraj(hass)
        if o.get("najslabsze"):
            cel = ("Wczoraj najsłabiej wyszło: " + _OPIS_SLABEGO[o["najslabsze"]] + ". Jeśli znajdziesz sprawdzony sposób "
                   "na TO (prompt, szybkie zdania, słownik, krótsze odpowiedzi), wybierz go zamiast automatyzacji.\n")
    except Exception:  # noqa: BLE001
        _LOGGER.debug("kronika: udany dzień", exc_info=True)
    pytanie = cel + (
        "Przeszukaj internet (forum Home Assistant, GitHub, Reddit r/homeassistant, blogi) i znajdź JEDEN nietypowy, "
        "sprawdzony u innych pomysł na automatyzację albo sprytne użycie sprzętu, który pasuje do domu z takim "
        "sprzętem:\n" + sprzet + "\nNie proponuj: " + "; ".join(byly) + ". Bez zamków, bramy i alarmu. "
        "Odpowiedz DOKŁADNIE w 3 liniach po polsku:\nTYTUŁ: <do 6 słów>\nCO: <1–2 zdania jak scenka z życia, co by "
        "się działo w tym domu>\nJAK: <krótko, jakie urządzenia i wyzwalacz w Home Assistant>"
    )
    try:
        wynik = await asyncio.wait_for(hass.services.async_call(
            "conversation", "process", {"agent_id": "conversation.jezyk_ai", "language": "pl", "text": pytanie},
            blocking=True, return_response=True), timeout=60)
    except Exception:  # noqa: BLE001
        return None
    mowa = ((((wynik or {}).get("response") or {}).get("speech") or {}).get("plain") or {}).get("speech") or ""
    pola = {}
    for linia in mowa.splitlines():
        if ":" in linia:
            k, v = linia.split(":", 1)
            pola[k.strip().upper().strip("*# ")] = v.strip().strip("*")
    if not pola.get("TYTUŁ") or not pola.get("CO"):
        return None
    o = {"tytul": pola["TYTUŁ"][:80], "co": pola["CO"][:400], "jak": pola.get("JAK", "")[:400],
         "kiedy": _dzis().isoformat(), "status": "nowy"}
    st.setdefault("odkrycia", []).append(o)
    del st["odkrycia"][:-60]
    _zapisz(hass)
    return o["tytul"]


def _tekst_pomyslu(o: dict) -> str:
    return f"💡 Pomysł dnia: {o['tytul']}. {o['co']} Powiedz „zrób pomysł dnia”, a przygotuję to (zrobię po Twoim „tak”)."


# ---------- na bieżąco: po pomyłce sam szuka rozwiązania w internecie ----------
_OSTATNIE_SZUKANIE: list[float] = []


def po_pomylce(hass: HomeAssistant, powiedzial: str, odpowiedz: str) -> None:
    """Gdy Duch nie zrozumiał albo coś nie wyszło – w tle (chmura AI, nie NUC) szuka, jak to zrobić w HA,
    i zapisuje sposób w zeszycie umiejętności. Najwyżej raz na 10 min i 6 razy na dobę."""
    import time  # noqa: PLC0415

    teraz = time.monotonic()
    _OSTATNIE_SZUKANIE[:] = [t for t in _OSTATNIE_SZUKANIE if teraz - t < 86400]
    if not powiedzial or len(powiedzial.split()) < 3 or len(_OSTATNIE_SZUKANIE) >= 6 or (
            _OSTATNIE_SZUKANIE and teraz - _OSTATNIE_SZUKANIE[-1] < 600):
        return
    _OSTATNIE_SZUKANIE.append(teraz)
    hass.async_create_background_task(_szukaj_sposobu(hass, powiedzial, odpowiedz), "domownik_po_pomylce")


async def _szukaj_sposobu(hass: HomeAssistant, powiedzial: str, odpowiedz: str) -> None:
    import asyncio  # noqa: PLC0415

    from .nauka import mapa_mozliwosci  # noqa: PLC0415
    from .rece import _engine, _store  # noqa: PLC0415

    eng = _engine(hass)
    if eng is None or eng.options.get("odkrywca", True) is False or hass.states.get("conversation.jezyk_ai") is None:
        return
    await asyncio.sleep(90)  # nie od razu – nie w trakcie dalszej rozmowy
    if not await poczekaj_na_spokoj(hass, 30):
        return
    pytanie = (
        f"Domowy asystent w Home Assistant dostał polecenie: „{powiedzial[:200]}” i nie dał rady (odpowiedział: "
        f"„{odpowiedz[:150]}”). Sprzęt w domu:\n{(mapa_mozliwosci(hass) or '')[:1500]}\nSprawdź w internecie "
        "(dokumentacja HA, forum), jak to zrobić w Home Assistant. Odpowiedz JEDNĄ linią: KIEDY: <jakie polecenie> | "
        "JAK: <jaka usługa HA, jakie dane, jakie narzędzie duch_*>. Gdy się nie da albo to zamek/brama/alarm – napisz NIC."
    )
    try:
        wynik = await asyncio.wait_for(hass.services.async_call(
            "conversation", "process", {"agent_id": "conversation.jezyk_ai", "language": "pl", "text": pytanie},
            blocking=True, return_response=True), timeout=60)
    except Exception:  # noqa: BLE001
        return
    mowa = ((((wynik or {}).get("response") or {}).get("speech") or {}).get("plain") or {}).get("speech") or ""
    if "KIEDY:" not in mowa or "|" not in mowa:
        return
    linia = mowa[mowa.index("KIEDY:"):].splitlines()[0]
    kiedy, jak = (c.split(":", 1)[-1].strip() for c in linia.split("|", 1))
    if kiedy and jak and "nic" not in jak.lower()[:4]:
        z = _store(hass).setdefault("umiejetnosci", [])
        z.append({"kiedy": kiedy[:160], "jak": jak[:400], "typ": "sposob", "zrodlo": "internet po pomyłce",
                  "kiedy_zapisane": dt_util.now().isoformat(), "uzyte": 0})
        del z[:-60]
        _zapisz(hass)


def pomysl_dnia(hass) -> dict | None:
    o = [x for x in _st(hass).get("odkrycia", []) if x.get("status") == "nowy"]
    return o[-1] if o and (_dzis() - (_data(o[-1]["kiedy"]) or _dzis())).days <= 7 else None


# ---------- poranne doręczanie ----------
async def _rano(hass: HomeAssistant, _now=None) -> None:
    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    if eng is None:
        return
    st = _st(hass)
    dzis = _dzis()
    zmiana = False
    for k in st.get("kapsuly", []):
        if k.get("wyslane") or (_data(k.get("kiedy")) or dzis) > dzis:
            continue
        zap = _data(k.get("zapisane")) or dzis
        ile = (dzis - zap).days
        temu = f"{ile // 365} rok temu" if ile >= 365 and ile < 730 else (
            f"{ile // 365} lata temu" if ile >= 730 else f"{ile} dni temu")
        kto = hass.states.get(k["dla"]).name if k.get("dla") and hass.states.get(k["dla"]) else None
        tekst = f"📦 Kapsuła czasu sprzed {temu.replace(' temu', '')}{' dla ' + kto if kto else ''}: „{k['tekst']}”"
        try:
            await eng.deliver(tekst, f"kapsula_{k['kiedy']}_{abs(hash(k['tekst'])) % 9999}")
            await _do_osoby(hass, k.get("dla"), tekst)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("kapsuła", exc_info=True)
        k["wyslane"] = True
        zmiana = True
    for x in st.get("serwis", []):
        t = termin(x)
        ost = _data(x.get("przypomniane"))
        if t <= dzis and (ost is None or (dzis - ost).days >= 7):
            dni = (dzis - t).days
            tekst = (f"🔧 Czas na: {x['co']}" + (f" (termin minął {dni} dni temu)" if dni > 0 else "") +
                     ". Powiedz mi, jak zrobione, to zapiszę.")
            try:
                await eng.deliver(tekst, f"serwis_{abs(hash(x['co'])) % 9999}")
            except Exception:  # noqa: BLE001
                _LOGGER.debug("serwis", exc_info=True)
            x["przypomniane"] = dzis.isoformat()
            zmiana = True
    for o in st.get("odkrycia", []):
        if o.get("status") == "nowy" and not o.get("wyslany"):
            try:
                await eng.deliver(_tekst_pomyslu(o), "pomysl_dnia")
            except Exception:  # noqa: BLE001
                _LOGGER.debug("pomysł dnia", exc_info=True)
            o["wyslany"] = True
            zmiana = True
    if zmiana:
        _zapisz(hass)


async def _do_osoby(hass, osoba: str | None, tekst: str) -> None:
    """Gdy kapsuła jest dla kogoś innego niż właściciel – też na jego telefon (jeśli ma aplikację HA)."""
    if not osoba or not (s := hass.states.get(osoba)):
        return
    from .rzeczy import _n  # noqa: PLC0415

    usluga = f"mobile_app_{_n(s.name).replace(' ', '_')}"
    from .rece import _engine  # noqa: PLC0415

    eng = _engine(hass)
    if eng and (eng.options.get("notify_service") or "").removeprefix("notify.") == usluga:
        return
    if hass.services.has_service("notify", usluga):
        await hass.services.async_call("notify", usluga, {"title": "📦 Kapsuła czasu", "message": tekst})


@callback
def async_start(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_kronika_unsub"):
        return

    async def _bezp(now=None):
        try:
            await _rano(hass, now)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("kronika rano", exc_info=True)

    async def _odkryj(now=None):
        try:
            await odkryj(hass)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("odkrywca", exc_info=True)

    u1 = async_track_time_change(hass, _bezp, hour=9, minute=5, second=0)
    # szukanie w internecie nocą (2:30 – HA najmniej zajęty, przed kopią o 4:00); praca w chmurze AI, nie na NUC
    u2 = async_track_time_change(hass, _odkryj, hour=2, minute=30, second=0)

    def _stop():
        u1()
        u2()

    hass.data[f"{DOMAIN}_kronika_unsub"] = _stop


@callback
def async_stop(hass: HomeAssistant) -> None:
    if unsub := hass.data.pop(f"{DOMAIN}_kronika_unsub", None):
        unsub()


NARZEDZIA = [Pamietnik, Kapsula, Serwis, Bajka]


# ---------- 🏆 udany dzień – cel całej samonauki (pomysł z robotyki: nagroda, którą Duch sam liczy) ----------
_POPRAWKA = re.compile(r"\b(nie ta|nie to|nie tak|źle|zle|pomyliłeś|pomyliles|nie o to|miałem na myśli)\b", re.I)
_UCISZ = re.compile(r"\b(cicho|zamknij si|daj mi spok|przestań|przestan|nie gadaj|wystarczy)\b", re.I)


def udany_dzien(wpisy: list[dict]) -> dict:
    """Ocena dnia 0–100 z dziennika poleceń: ile wyszło od razu, ile poprawek, uciszeń i czekania.
    Zwraca też najsłabszy punkt – to on jest celem nocnego szukania."""
    ludzkie = [w for w in wpisy if w.get("powiedzial") and w.get("droga") not in ("telewizor", "szum", "samo_slowo", "echo")]
    if not ludzkie:
        return {"wynik": None, "rozmow": 0}
    n = len(ludzkie)
    kary = {
        "niezrozumiane": sum(w.get("ocena") in ("niezrozumiane", "blad") for w in ludzkie) / n,
        "za_wolno": sum(w.get("ocena") == "za_wolno" for w in ludzkie) / n,
        "poprawki": sum(bool(_POPRAWKA.search(w.get("powiedzial", ""))) for w in ludzkie) / n,
        "uciszanie": sum(bool(_UCISZ.search(w.get("powiedzial", ""))) for w in ludzkie) / n,
    }
    wagi = {"niezrozumiane": 45, "poprawki": 30, "za_wolno": 15, "uciszanie": 25}
    wynik = max(0, round(100 - sum(min(1.0, kary[k] * 2) * wagi[k] for k in wagi)))
    najslabsze = max(kary, key=lambda k: kary[k] * wagi[k])
    return {"wynik": wynik, "rozmow": n, "najslabsze": najslabsze if kary[najslabsze] > 0 else None,
            **{k: round(v, 2) for k, v in kary.items()}}


_OPIS_SLABEGO = {
    "niezrozumiane": "domownicy mówili rzeczy, których asystent nie zrozumiał",
    "poprawki": "domownicy poprawiali asystenta („nie ta lampa”)",
    "za_wolno": "odpowiedzi trwały za długo",
    "uciszanie": "domownicy uciszali asystenta (za dużo gadał albo w złym momencie)",
}


def ocen_wczoraj(hass) -> dict:
    from .rece import _store  # noqa: PLC0415

    wczoraj = (_dzis() - timedelta(days=1)).isoformat()
    d = [w for w in (_store(hass).get("dziennik_polecen") or []) if str(w.get("kiedy", "")).startswith(wczoraj)]
    o = udany_dzien(d)
    if o.get("wynik") is not None:
        st = _st(hass)
        dni = st.setdefault("udane_dni", {})
        dni[wczoraj] = o
        for k in sorted(dni)[:-120]:
            dni.pop(k, None)
        _zapisz(hass)
    return o


def trend_udanych(hass, dni: int = 7) -> str:
    d = _st(hass).get("udane_dni") or {}
    ost = [d[k]["wynik"] for k in sorted(d)[-dni:] if d[k].get("wynik") is not None]
    if not ost:
        return ""
    return f"Udane dni (0–100) ostatnio: {', '.join(map(str, ost))}."

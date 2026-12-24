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

_REMEMBER = re.compile(r"^\s*(?:hej\W+)?zapami[eę]taj(?:\s+sobie)?[\s,:]+(?P<fact>.+)$", re.I)
_FORGET = re.compile(r"^\s*zapomnij(?:\s+o)?[\s,:]+(?P<fact>.+)$", re.I)
_NAME = re.compile(r"\b(?:jestem|mam na imi[eę]|tu (?:m[oó]wi)?|z tej strony)\s+(?P<n>[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})", re.I)
_FACT = re.compile(r"\b(lubi[eę]|nie lubi[eę]|wol[eę]|uwielbiam|nie znosz[eę]|zawsze|nigdy|pracuj[eę]|mam (?:psa|kota|alergi)|jestem (?:wegetarian|uczulon))\b", re.I)
_THANKS = re.compile(r"\b(dzi[eę]ki|dzi[eę]kuj[eę]|super|sztos|fajnie|dobra robota)\b", re.I)
_SHUSH = re.compile(r"\b(nie zawracaj|daj spok[oó]j|nie m[oó]w mi o tym|przesta[nń] gada[cć]|cicho b[aą]d[zź])\b", re.I)
_SAD = re.compile(r"\b(smutn|zm[eę]czon|padni[eę]t|chor[ya]|boli mnie|kiepsk|wkurzon)\w*", re.I)
_AWARIA = re.compile(
    r"(brakuje środków|środków na koncie|insufficient|quota|billing|credit balance|rate.?limit|overloaded"
    r"|unexpected error|an error occurred|error talking|Sorry, I had a problem)", re.I)


def _awaria_mozgu(result) -> bool:
    """Mózg czasem zamiast błędu zwraca zwykłe zdanie z komunikatem dostawcy (np. brak środków)."""
    try:
        mowa = result.response.speech.get("plain", {}).get("speech", "") or ""
    except Exception:  # noqa: BLE001
        return False
    return bool(_AWARIA.search(mowa)) and len(mowa) < 400


_ERR = "Przepraszam, coś mi się zacięło w głowie. Spróbuj za chwilę jeszcze raz."


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DomownikAgent(hass, entry)])



_IMIE_SAMO = re.compile(r"^(?:no\s+|to\s+)?(?:ja,?\s+|tu\s+|jestem\s+)?(?P<n>[A-Za-ząćęłńóśźżĄĆĘŁŃÓŚŹŻ]{3,15})(?:\s+tu|\s+jestem|\s+z tej strony)?[.!]?$", re.I)
_KONIEC = re.compile(r"\b(dzi[eę]k\w*|to wszystko|koniec|wystarczy|dobranoc|na razie|nic wi[eę]cej|dobra,? dzi|spadaj|cicho)\b", re.I)
# „Stop” do Ducha = koniec rozmowy i nasłuchu. Nic innego w domu się nie zmienia.
_IMIE_DUCHA = r"(?:duch\w*|echo|domk\w*|duszk\w*)"
_STOP_DUCHA = re.compile(
    r"^\W*(?:(?:okej|hej|halo|s[lł]uchaj)\W+)?(?:"
    # samo „stop”/„stój” dotyczy Ducha tylko z jego imieniem; „pauza”/„stop” bez imienia idą do TV i filmów
    rf"{_IMIE_DUCHA}\W+(?:stop|st[oó]j|cisza|cicho|wy[lł][aą]cz si[eę]|pauza)|(?:stop|st[oó]j|cisza|cicho)\W+{_IMIE_DUCHA}|"
    r"dzi[eę]kuj[eę](?: ci)?|dzi[eę]ki|wystarczy|przesta[nń](?: m[oó]wi[cć]| gada[cć])?|koniec(?: rozmowy)?|zako[nń]cz\w*|"
    r"wycisz si[eę]|wycisza|ucisz si[eę]|zamilcz|milcz|cicho b[aą]d[zź]|zamknij si[eę]|nie s[lł]uchaj|id[zź] spa[cć]|"
    r"daj spok[oó]j|do widzenia|na razie|to wszystko|nic wi[eę]cej"
    rf")(?:\W+{_IMIE_DUCHA})?\W*$",
    re.I,
)
_TAK_NIE = re.compile(r"^\W*(tak|nie|jasne|pewnie|dobra|okej|ok|zgoda|no|mhm|ani)\b", re.I)
_POPRAWKA = re.compile(r"\bnie (?:t[aąeęo]|ten|tę|tamt\w*|tu|tutaj|tam)\b|\bpomyli\w*|\bnie o (?:to|tę|ten|tą)\b|\bźle\b|\bnie ta lamp\w*", re.I)
_LOGGER = logging.getLogger(__name__)


def _n(t: str) -> str:
    return re.sub(r"[^\w ]", "", t.lower()).strip()


def _zapamietaj_mowe(hass, tekst: str) -> None:
    if not tekst:
        return
    m = hass.data.setdefault(f"{DOMAIN}_mowione", [])
    m.append((time.monotonic(), _n(tekst)))
    del m[:-5]
    p = hass.data.setdefault(f"{DOMAIN}_poczatki", [])
    p.append(" ".join(tekst.split()[:2]).rstrip(",.!"))
    del p[:-4]


def _echo(hass, tekst: str) -> bool:
    """Mikrofon złapał własny głos Ducha (np. z soundbara)? Wtedy ignorujemy, zamiast odpowiadać sobie."""
    t = _n(tekst)
    if len(t) < 12:
        return False
    teraz = time.monotonic()
    for kiedy, mowa in hass.data.get(f"{DOMAIN}_mowione", []):
        # echo słychać tylko wtedy, gdy Duch mówi albo chwilę po tym (ok. 12 znaków na sekundę mowy + zapas)
        if teraz - kiedy > len(mowa) / 12 + 12:
            continue
        if t in mowa or difflib.SequenceMatcher(None, t, mowa[: len(t) + 40]).ratio() > 0.6:
            return True
        # echo bywa sklejone podwójnie („Załatwione, Załatwione, światło… światło…”)
        slowa = t.split()
        if len(mowa) >= 12 and (mowa in t or (slowa and sum(w in mowa.split() for w in slowa) / len(slowa) >= 0.85)):
            return True
    return False


_SKLEJ = re.compile(r"(?<=[.!?…])(?=[A-ZĄĆĘŁŃÓŚŹŻ„])")
_NARRACJA = re.compile(r"\b(sprawdz[eę]|spr[oó]buj[eę]|zajrz[eę]|narz[eę]dzie|zapisz[eę] (ten|to)|poszukam|zobacz[eę])\b", re.I)


def _tylko_koniec(tekst: str) -> str:
    """Model z narzędziami potrafi wypowiedzieć „myślenie na głos” sklejone bez spacji. Zostawiamy sam koniec."""
    czesci = [c.strip() for c in _SKLEJ.split(tekst or "") if c.strip()]
    if len(czesci) <= 1:
        return tekst
    ostatnia = czesci[-1]
    # gdy ostatni kawałek jest zbyt krótki („Gotowe.”), dołóż poprzedni, o ile to nie relacja z szukania
    if len(ostatnia) < 40 and len(czesci) > 1 and not _NARRACJA.search(czesci[-2]):
        ostatnia = czesci[-2] + " " + ostatnia
    return ostatnia

_PODDAJE = re.compile(
    r"(nie mam (jak|dost[eę]pu|uprawnie|narz[eę]dzi)|nie (da|dało) si[eę]|nie umiem|nie potrafi[eę]|"
    r"nie mog[eę] (tego )?(zrobi|wys[lł]a|pokaza|sprawdzi)|poza moim zasi[eę]giem|nie jestem w stanie|"
    r"sprawd[zź] (to |j[aą] |go )?r[eę]cznie|zerknij sam|nie (mog[eę] tego )?potwierdzi[cć]|stąd nie odczytam|"
    r"nie (widz[eę]|wiem), czy|mog[eę] (je |j[aą] |to |go |tego )?(sprawdzi|zerkn|poszuka)\w*,? je[sś]li chcesz|"
    r"nie mam [\w ]{0,25}pod r[eę]k[aą]|nie mam zapisu|nie odczytam|mog[eę] (tam |to )?(zajrze|zerkn)\w*|mo[zż]esz (sam )?(zajrze|sprawdzi|zerkn)|jest offline|nie prowadz[eę] (takiego )?dziennika)",
    re.I,
)


_SLUCH = (
    "SŁUCH: tekst pochodzi z rozpoznawania mowy z telefonu – bywa przekręcony, z literówkami, bez końcówek, "
    "urwany w pół zdania, a polskie słowa potrafią wyjść jako angielskie („How ascent?” ≈ „Jaka temperatura?” / "
    "„Jak jest?”). Rozumiej go jak dobry kumpel: weź najbardziej prawdopodobny sens z rozmowy, pory dnia i domu "
    "i DZIAŁAJ. Nie dopytuj, nie wymieniaj opcji, nie mów, że się urwało albo że nie rozumiesz. Gdy pasują dwa "
    "sensy, wybierz częstszy i bezpieczny, zrób go i krótko powiedz, co zrobiłeś. Gdy musiałeś zgadywać, zacznij "
    "odpowiedź od [ZROZUMIAŁEM: pełne polskie zdanie, które miał na myśli] – nakładka to wytnie i zapamięta."
)

_DOPYTUJE = re.compile(
    r"(urwa[lł]o ci si[eę]|nie (kumam|[lł]api[eę]|zrozumia[lł]em|dos[lł]ysza[lł]em|rozumiem)|co masz na my[sś]li|"
    r"mo[zż]esz (to )?powt[oó]rzy|powt[oó]rz|doprecyzuj|nie wynika jednoznacznie|o co (ci )?chodzi|co (dok[lł]adnie )?mam zrobi[cć]|"
    r"po polsku albo|nie s[lł]ysza[lł]em)",
    re.I,
)

_OBCE = re.compile(r"\b(the|how|what|is|are|you|ascent|and|of|to|it|on|off|my|please|can)\b", re.I)


def _wyglada_na_przekrecone(tekst: str) -> bool:
    t = (tekst or "").strip()
    if not t:
        return False
    if len(_OBCE.findall(t)) >= 1 and not re.search(r"[ąćęłńóśźż]", t, re.I):
        return True
    return bool(re.search(r"\b(na|w|do|o|z|ze|i|a|to|że)\s*[?.!]?$", t, re.I))


_LICZBA = re.compile(r"(?<![\d.,:])(-?\d+)[,.](\d+)(?!\d|[.,]\d)")
_IMIE_W_SRODKU = re.compile(r",\s*(Darek|Darku|Dariusz|Dariuszu)(?=\s*[.!?,…])")
_IMIE_NA_POCZATKU = re.compile(r"^(Darek|Darku|Dariusz|Dariuszu)[,!.]\s*")
_GRZECZNOSCI = re.compile(r"^(Prosz[eę] bardzo|Oczywi[sś]cie|Jasne)[,.!]\s*", re.I)


_JEDN = {"jeden": 1, "jedna": 1, "dwa": 2, "dwie": 2, "trzy": 3, "cztery": 4, "pięć": 5, "sześć": 6,
         "siedem": 7, "osiem": 8, "dziewięć": 9}
_NASCIE = {"dziesięć": 10, "jedenaście": 11, "dwanaście": 12, "trzynaście": 13, "czternaście": 14,
           "piętnaście": 15, "szesnaście": 16, "siedemnaście": 17, "osiemnaście": 18, "dziewiętnaście": 19}
_DZIESIATKI = {"dwadzieścia": 20, "trzydzieści": 30, "czterdzieści": 40}
_J = "|".join(_JEDN)
_SLOWNY_UL = re.compile(
    rf"\b(?:(?P<d>{'|'.join(_DZIESIATKI)})(?:\s+(?P<dj>{_J}))?|(?P<n>{'|'.join(_NASCIE)})|(?P<j>{_J}))"
    rf"\s+i\s+(?P<f>{_J})\s+dziesi[aą]t(?:ych|e|a)(?P<st>\s+stopnia)?",
    re.I,
)


def _slowny_ulamek(m: re.Match) -> str:
    """„dwadzieścia i siedem dziesiątych stopnia” → „20,7 stopnia” albo „prawie 21 stopnia” – różnie, jak człowiek."""
    g = {k: (v or "").lower() for k, v in m.groupdict().items()}
    cale = _DZIESIATKI.get(g["d"], 0) + _JEDN.get(g["dj"], 0) + _NASCIE.get(g["n"], 0) + _JEDN.get(g["j"], 0)
    f = _JEDN.get(g["f"], 0)
    from .liczby import po_ludzku, stopnie  # noqa: PLC0415

    ile = po_ludzku(cale + f / 10)
    return ile + (" " + stopnie(ile) if g["st"] else "")


def _bez_powtorzenia_pytania(tekst: str, pytanie: str) -> str:
    """Model czasem zaczyna od powtórzenia pytania („Słucham, co słychać w domu?”) – wycinamy to."""
    if not pytanie or not tekst:
        return tekst
    m = re.match(r"\s*([^.!?]{3,120}[.!?])\s*(.+)", tekst, re.S)
    if not m:
        return tekst
    pierwsze, reszta = _n(m.group(1)), m.group(2)
    p = _n(pytanie)
    if len(p) >= 6 and (p in pierwsze and len(pierwsze) <= len(p) + 18
                        or difflib.SequenceMatcher(None, pierwsze, p).ratio() > 0.75):
        return reszta
    return tekst


def _na_mowe(tekst: str, wstep: str = "") -> str:
    """Pod głos: liczby raz dokładnie, raz po ludzku, imię rzadko, bez grzecznościowych wstępów."""
    import random  # noqa: PLC0415

    def _zaokr(m: re.Match) -> str:
        try:
            v = float(f"{m.group(1)}.{m.group(2)}")
        except ValueError:
            return m.group(0)
        from .liczby import po_ludzku, stopnie  # noqa: PLC0415

        return po_ludzku(v)

    t = _bez_powtorzenia_pytania(tekst or "", wstep)
    t = _SLOWNY_UL.sub(_slowny_ulamek, t)
    t = _LICZBA.sub(_zaokr, t)
    if not re.search(r"dzi[eę]k|prosz[eę]", wstep or "", re.I):
        t = _GRZECZNOSCI.sub("", t)
    if random.random() > 0.15:
        t = _IMIE_W_SRODKU.sub("", t)
        t = _IMIE_NA_POCZATKU.sub("", t)
    t = re.sub(r"^\s*\[\s*ZROZUMIA[ŁL]EM\s*:[^\]]*\]\s*", "", t, flags=re.I)  # znacznik nigdy do człowieka
    t = re.sub(r"([.!?…])(?=[A-ZĄĆĘŁŃÓŚŹŻ])", r"\1 ", t)  # „prognozę.Teraz” → „prognozę. Teraz”
    t = t.strip()
    return t[:1].upper() + t[1:] if t else tekst


_SZYBKIE = re.compile(
    r"^\s*(zapal|zga[sś]|w[lł][aą]cz|wy[lł][aą]cz|podnie[sś]|opu[sś][cć]|otw[oó]rz rolet|zamknij rolet|"
    r"[sś]cisz|pog[lł]o[sś]nij|ustaw (temperatur|jasno)|jaka (jest )?temperatura w|ile stopni (jest )?w)",
    re.I,
)
# „nie ściszaj telewizora” / „ściszaj telewizor” / „wyłącz ściszanie telewizora” = przełącznik ściszania przy słuchaniu Nabu
_SCISZANIE_TV = re.compile(
    r"^\s*(?:(?P<nie>nie|przesta[nń]|wy[lł][aą]cz)\s+)?(?:w[lł][aą]cz\s+)?(?:wy)?[sś]cisza(?:j|nie)\s+"
    r"(?:tv|telewizor\w*|telewizj\w*|telewizji)\b", re.I)
# „włącz/wyłącz telewizję” (i każdy odtwarzacz z automatyzacją-zestawem) = przycisk tej automatyzacji (zestaw.py)
_ZESTAW_TV = re.compile(
    r"^\s*(?:a\s+|to\s+|prosz[eę]\s+)?(?P<co>w[lł][aą]cz|odpal|zapal|uruchom|pu[sś][cć]|wy[lł][aą]cz|zga[sś]|zamknij)\s+"
    r"(?:mi\s+|nam\s+)?(?:z\s+powrotem\s+)?(?:ten\s+|t[eę]\s+)?(?P<nazwa>[\wąćęłńóśźżĄĆĘŁŃÓŚŹŻ ]{2,40}?)\s*(?:,?\s*prosz[eę])?\s*[.!]?\s*$",
    re.I)
# 24.12: słuch zjada czasownik („Głos telewizja.”, „Bądź z powrotem telewizor.”) – samo TV bez innego czasownika
_TV_BEZ_CZASOWNIKA = re.compile(r"^\W*(?:\w+\s+){0,3}?(?P<nazwa>telewizj[aęi]|telewizor[a]?|tv)\W*$", re.I)
_INNE_O_TV = re.compile(r"wy[lł]|zga|ci[sc]z|g[lł]o[sś]n|kana[lł]|prze[lł][aą]cz|co\b|jaki|czy\b|gdzie|ile|stop|pauz|wycisz", re.I)

# 24.12: polecenie z czasownikiem, ale przedmiot nie pasuje do niczego w domu („Zapalam w kierunku.”) –
# zamiast zgadywać na ślepo (zapalił kuchnię zamiast ledów) Duch dopytuje.
_POLECENIE_Z_CZASOWNIKIEM = re.compile(r"^\W*(?P<co>w[lł][aą]cz\w*|zapal\w*|zga[sś]\w*|wy[lł][aą]cz\w*|odpal\w*|otw[oó]rz|zamknij|podnie[sś]|opu[sś][cć])\s+(?P<reszta>.+)$", re.I)
_OGOLNE = {"światło", "światła", "swiatlo", "swiatla", "wszystko", "wszystkie", "lampa", "lampy", "lampę", "lampke", "lampkę",
           "ledy", "led", "rolety", "roletę", "telewizor", "telewizję", "tv", "radio", "muzykę", "grzanie", "ogrzewanie",
           "tu", "tutaj", "wszędzie", "dom", "domu", "mi", "nam", "proszę", "w", "na", "z", "ten", "to", "tę", "te"}


def _slowa_domu(hass) -> set[str]:
    from homeassistant.helpers import area_registry as ar, entity_registry as er  # noqa: PLC0415

    k = hass.data.get(f"{DOMAIN}_slowa_domu")
    if k and time.monotonic() - k[0] < 300:
        return k[1]
    reg, slowa = er.async_get(hass), set()
    for st in hass.states.async_all(("light", "switch", "media_player", "cover", "climate", "fan", "script", "scene",
                                        "button", "input_boolean", "timer", "lock", "alarm_control_panel",
                                        "vacuum", "humidifier", "water_heater")):
        nazwy = [st.name or ""]
        if (w := reg.async_get(st.entity_id)) is not None:
            nazwy += [str(a) for a in (w.aliases or set()) if a]
        for n in nazwy:
            slowa |= {x for x in re.findall(r"\w{3,}", n.lower())}
    for a in ar.async_get(hass).async_list_areas():
        slowa |= {x for x in re.findall(r"\w{3,}", a.name.lower())}
    hass.data[f"{DOMAIN}_slowa_domu"] = (time.monotonic(), slowa)
    return slowa


def niepewny_przedmiot(hass, text: str) -> str | None:
    """Zwraca czasownik, gdy polecenie nie wskazuje niczego znanego w domu (wtedy trzeba dopytać)."""
    import difflib  # noqa: PLC0415

    m = _POLECENIE_Z_CZASOWNIKIEM.match(text or "")
    if not m:
        return None
    if re.search(r"muz|radi|kol[eę]d|piosen|film|serial|bajk|kana[lł]|youtube|netflix|playlist|podcast|minutnik|budzik|stoper|timer",
                 m["reszta"], re.I):
        return None
    slowa = [w for w in re.findall(r"\w+", m["reszta"].lower()) if w not in _OGOLNE]
    if not slowa:
        return None
    znane = _slowa_domu(hass)
    for w in slowa:
        if len(w) < 3:
            continue
        if w in znane or difflib.get_close_matches(w, znane, n=1, cutoff=0.75) \
                or any(z.startswith(w[:5]) for z in znane if len(w) >= 5):
            return None
    return m["co"]


# Słuch Nabu Casa często przekręca „wyłącz” (24.12: „Wyjąć budzik”, „Wyjął światło led”) – popraw na początku zdania.
_ZLE_WYLACZ = re.compile(r"^\s*(?:wyj[aą][lłć]c?|wyj[eę]ł[aą]?|wy[lł][aą]cz?y?|wy[lł]ancz|wyłonc[zh]?|wyłąć)\s+", re.I)


_CZASOWNIKI_WZOR = ("zapal", "zgaś", "włącz", "wyłącz", "ustaw", "podgłośnij", "ścisz", "otwórz", "zamknij")
_PRZEDMIOT = re.compile(r"[sś]wiat|lamp|led|telewiz|radio|rolet|grzan|ogrzew|kuchn|salon|[lł]azien|przedpok|g[oó]rne", re.I)


# Ogólna autokorekta pisowni (Dariusz 24.12: „ma sam poprawiać pisownię”), zanim Duch rozpozna polecenie.
_SLOWA_KLUCZ = (
    "zapal", "zgaś", "włącz", "wyłącz", "ustaw", "podgłośnij", "ścisz", "otwórz", "zamknij", "odblokuj", "zablokuj",
    "blokuj", "przyciemnij", "rozjaśnij", "internet", "internetu", "kuby", "kubie", "tomka", "tomkowi",
    "komputer", "komputerze", "komputera", "telefon", "telefonie", "telewizję", "telewizor", "światło", "światła",
    "wszystkim", "wszystkie", "dzieciom", "dzisiaj", "godzinę", "minut", "salonie", "kuchni", "łazience", "rolety",
)
_CZASOWNIKI_SKLEJ = tuple(sorted((w for w in _SLOWA_KLUCZ[:13]), key=len, reverse=True))


def popraw_pisownie(t: str, dodatkowe: set[str] | None = None) -> str:
    """Rozkleja „zablokujkubie” i poprawia literówki („oblokuj”, „intetnet”) do znanych słów domu."""
    import difflib  # noqa: PLC0415

    if not t:
        return t or ""
    znane = set(_SLOWA_KLUCZ) | {w for w in (dodatkowe or ()) if len(w) >= 4}
    lista = list(znane)

    def _slowo(m: re.Match) -> str:
        w = m.group(0)
        lw = w.lower()
        if lw in znane or len(lw) < 5:
            return w
        for c in _CZASOWNIKI_SKLEJ:  # sklejone: czasownik + reszta
            if lw.startswith(c) and len(lw) - len(c) >= 3:
                reszta = lw[len(c):]
                bl = difflib.get_close_matches(reszta, lista, n=1, cutoff=0.75)
                return (c.capitalize() if w[0].isupper() else c) + " " + (bl[0] if bl else reszta)
        if (bl := difflib.get_close_matches(lw, lista, n=1, cutoff=0.8)) and abs(len(bl[0]) - len(lw)) <= 2:
            z = bl[0]
            # odmiana tego samego słowa („lampkę” ~ „lampka”, „internetowe” ~ „internet”) – zostaw
            if lw.startswith(z) or z.startswith(lw) or any(lw[:-k] == z[:-j] for k in (1, 2) for j in (1, 2)):
                return w
            return z.capitalize() if w[0].isupper() else z
        return w

    return re.sub(r"[A-Za-ząćęłńóśźżĄĆĘŁŃÓŚŹŻ]+", _slowo, t)


def popraw_sluch(t: str | None) -> str:
    """Przekręcony czasownik na początku („Zapach świat o salonie” = „Zapal światło w salonie”)."""
    import difflib  # noqa: PLC0415

    if not t:
        return t or ""
    t = _ZLE_WYLACZ.sub("Wyłącz ", t, count=1)
    if (m := re.match(r"^\W*(\w+)(\s+.*)$", t)) and _PRZEDMIOT.search(m[2]):
        w = m[1].lower()
        if w not in _CZASOWNIKI_WZOR and (bl := difflib.get_close_matches(w, _CZASOWNIKI_WZOR, n=1, cutoff=0.6)):
            t = bl[0].capitalize() + m[2]
    # „Ospal telewizję” → „Zapal telewizję” → dla TV/radia to „włącz”, „zgaś” → „wyłącz”
    if (m := re.match(r"^\W*(zapal|zgaś)(\s+.*)$", t, re.I)) and re.search(r"telewiz|tv\b|radi|muzyk", m[2], re.I):
        t = ("Włącz" if m[1].lower() == "zapal" else "Wyłącz") + m[2]
    return t


# „za jasno / za ciemno” – Duch sam przyciemnia/rozjaśnia ostatnio ruszane światło (bez dopytywania „ile procent?”)
_ZA_JASNO = re.compile(r"\bza\s+(?P<k>jasn\w*|ciemn\w*|mocno|s[lł]abo)\b|\b(?P<k2>ja[sś]niej|ciemniej|przyciemnij|rozja[sś]nij)\b", re.I)


# „ustaw budzik/minutnik za minutę” = minutnik w Nabu od razu (wbudowane HA), bez AI
_MINUTNIK = re.compile(
    r"^\W*(?:ustaw|nastaw|w[lł][aą]cz|zr[oó]b|daj|odpal)\s+(?:mi\s+)?(?:budzik|minutnik|timer|alarm|stoper)\s+"
    r"(?:za|na)\s+(?P<ile>[\wąćęłńóśźż ]{2,30}?)\s*[.!]?\s*$", re.I)
_NIE_SZYBKO = re.compile(r"zamek|zamk[aiu]\b|zamkiem|drzwi|bram|alarm|gara[zż]|i powiedz|a potem|oraz|wszystk|\b(je|go|to)\b", re.I)


_POWIEDZONKA = (
    "Się robi!", "Już się robi.", "Załatwione.", "Pyk i gotowe.", "No to lecimy.", "Jak w banku.",
    "Melduję wykonanie.", "Zrobione, szefie.", "Bułka z masłem.", "Moment… i jest.", "Dobra, ogarnięte.",
    "Raz-dwa i po sprawie.", "Spokojna głowa.", "Już, już.",
)


_PODPOWIEDZI = (
    (r"dzia[lł]o|wydarzy|co by[lł]o|kto (przyszed|wszed|wyszed)|kiedy (ostatnio|by[lł])",
     "duch_co_sie_dzialo (dziennik domu) albo duch_historia dla konkretnej encji"),
    (r"pralk|zmywark|suszark|odkurzacz|piekarnik|lod[oó]wk|sko[nń]czy",
     "duch_szukaj po nazwie sprzętu i przeczytaj WSZYSTKIE jego działające encje (np. „Zakończono cykl”, program, czas)"),
    (r"pogod|prognoz|parasol|pada|deszcz|[sś]nieg|mr[oó]z",
     "duch_wykonaj weather.get_forecasts (type daily) na encji weather.*"),
    (r"lekcj|plan dnia|kalendarz|termin|wizyt|spotkani|urodzin",
     "duch_kalendarz (dzien=dzis/jutro/data, szukaj=imię albo nazwa kalendarza)"),
    (r"jak (to )?(zrobi|pu[sś]ci|w[lł][aą]czy)|przez co|jak[aą] us[lł]ug|co (przed chwil[aą] )?zrobi[lł]",
     "TWOJE OSTATNIE DZIAŁANIA albo duch_co_zrobilem"),
    (r"leci|ogl[aą]da|na (tv|telewizor|ekran)|co (jest )?na ekranie",
     "duch_ekran_tv (zrzut i opis ekranu)"),
    (r"pali si[eę]|po[zż]ar|dym|czuj[eę] gaz|gaz si[eę]|czad|zala[lł]o|leje si[eę]|zemdla|nie oddycha|krew|wypadek|ratunku|pomocy",
     "NAGŁY PRZYPADEK: najpierw 1–3 konkretne kroki bezpieczeństwa i numer (112; straż 998, pogotowie 999, gaz 992), "
     "potem sprawdź czujniki domu (duch_szukaj dym/gaz/zalanie) i zaproponuj, co zrobić w domu; bez pytań wstępnych"),
    (r"b[lł][eę]d|nie dzia[lł]a|awari|zepsu|pad[lł]",
     "duch_diagnoza i duch_logi"),
)


def _podpowiedz(tekst: str) -> str:
    """Mały „planer”: po słowach w prośbie podpowiada modelowi, od którego narzędzia zacząć."""
    trafione = [rada for wzor, rada in _PODPOWIEDZI if re.search(wzor, tekst, re.I)]
    return ("PODPOWIEDŹ NAKŁADKI – zacznij od: " + "; ".join(trafione[:2]) + ". Zrób to od razu, bez pytania.") if trafione else ""


def _styl_tury(hass) -> str:
    """Żeby nie gadał jak automat: bez powtarzania tych samych początków, czasem swojskie powiedzonko."""
    import random  # noqa: PLC0415

    poczatki = [p for p in hass.data.get(f"{DOMAIN}_poczatki", []) if p]
    linia = "STYL TEJ ODPOWIEDZI: 1–2 krótkie zdania, potocznie, jak kumpel."
    if poczatki:
        linia += " Nie zaczynaj tak jak ostatnio (" + "; ".join(f"„{p}…”" for p in poczatki) + ")."
    # Dariusz 24.12: doklejki typu „załatwione” brzmią sztucznie – po poleceniu mów naturalnie, co zrobione.
    linia += " Po wykonanym poleceniu powiedz naturalnie, co zrobiłeś, bez doklejek typu „załatwione”, „się robi”."
    return linia


_URWANE_KONIEC = re.compile(
    r"\b(i|a|w|we|na|do|od|z|ze|o|po|przy|za|pod|nad|że|żeby|bo|oraz|albo|lub|czy|jak|gdzie|kiedy|ten|ta|to|mi|się|mój|moja)\s*[.…,]*$",
    re.I,
)
_PELNE_KROTKIE = re.compile(
    r"^(tak|nie|ok|okej|dobra|dzięki|dziękuję|stop|cisza|anuluj|cofnij|dobranoc|hej|cześć|siema|no|mhm|jasne|super|wystarczy)\b",
    re.I,
)


# Dziennik 23–24.12: wieczorem Duch odpowiadał na strzępki z TV i rozmów („No, fajnie, że”, „Czekaj, chwilę.”,
# „No, nic.”, „Ma, wiecie do tego?”). Takie zdanie z samych wypełniaczy, bez czynności i urządzenia, to tło.
_WYPELNIACZE = frozenset(
    "no tak to a ale czekaj chwilę chwila chwileczkę moment fajnie że nic jest ja ty wy my on ona wiesz wiecie dobra "
    "okej ok właśnie nie sobie tam tu tego ten ta też już jeszcze coś aha hmm mhm właściwie przecież znaczy "
    "ma mam do i się bo trochę może super spoko ej o oj ojej kurczę dokładnie prawda serio no wiem było będzie "
    "teraz potem zaraz taki takie tak jak no i pewnie chyba raczej tylko czy co".split())
_TAK_NIE_SAMO = frozenset("tak nie no jasne pewnie dobra okej ok mhm zgoda".split())


def _fragment_z_tla(tekst: str) -> bool:
    """2–6 słów, same wypełniacze (nie czyste „tak/nie”) = strzępek rozmowy albo TV, nie polecenie."""
    slowa = re.findall(r"[a-ząćęłńóśźż]+", (tekst or "").lower())
    if not 2 <= len(slowa) <= 6:
        return False
    if all(w in _TAK_NIE_SAMO for w in slowa):
        return False
    return all(w in _WYPELNIACZE for w in slowa)


# „Która godzina i jaka temperatura?” – dwa pytania naraz: szybka ścieżka odpowiadała tylko na pierwsze.
_DWA_PYTANIA = re.compile(r"\b(i|oraz|a)\s+(jak[aiey]?|ile|kt[oó]r[aey]|co|czy|gdzie|kiedy)\b", re.I)


def _urwane(tekst: str) -> bool:
    """Wypowiedź ucięta przez mikrofon: kończy się na „i/w/na/że…” albo to jedno niepełne słowo."""
    t = (tekst or "").strip()
    if not t or _PELNE_KROTKIE.match(t) or t.endswith(("?", "!")):
        return False
    if _URWANE_KONIEC.search(t):
        return True
    return t.endswith(("…", "...")) and len(t.split()) <= 3


def _dokladka(hass, klucz: str, tekst: str) -> str:
    """Dokończenie po „Mhm, słucham?” – sklejamy z urwanym początkiem (do 25 s)."""
    import time  # noqa: PLC0415

    u = hass.data.get(f"{DOMAIN}_urwane", {}).pop(klucz, None)
    if u and time.monotonic() - u[1] < 25:
        return u[0].rstrip(" .…") + " " + tekst
    return tekst


_WATEK_S = 240  # tyle HA trzyma historię rozmowy modelu; dłużej = nowy temat


def _watek(hass, klucz: str, cid: str | None) -> str | None:
    """Kontynuacja rozmowy: nowe okno Assist w ciągu 4 min = ta sama rozmowa (Duch pamięta wątek)."""
    import time  # noqa: PLC0415

    w = hass.data.setdefault(f"{DOMAIN}_watki", {}).get(klucz)
    if w and time.monotonic() - w[1] < _WATEK_S and (not cid or cid != w[0]):
        return w[0]
    return cid


def _zapisz_watek(hass, klucz: str, cid: str | None) -> None:
    import time  # noqa: PLC0415

    if cid:
        hass.data.setdefault(f"{DOMAIN}_watki", {})[klucz] = (cid, time.monotonic())


_NIEZROZUMIAL = re.compile(
    r"nie (zrozumia|dosłysza|us[łl]ysza|wiem, o co)|możesz powt|powt[oó]rz|nie mam dost[eę]pu|nie da si[eę]|nie mog[eę]",
    re.I,
)


_FORMULKA = re.compile(
    r"^\s*(jasne|oczywiście|oczywiscie|pewnie|pewna sprawa|dobra|okej|ok|super|świetnie|swietnie|spoko|"
    r"no jasne|się robi|sie robi|już się robi|gotowe|zrobione|rozumiem|hmm|no)\s*[!,.…]+\s*", re.I)


def bez_powtorek(hass, tekst: str) -> str:
    """Strażnik powtórek: to samo otwarcie („Jasne!”) co w jednej z 6 ostatnich odpowiedzi – wycina je.
    Ludzie nie zaczynają każdego zdania tak samo."""
    ost = hass.data.setdefault(f"{DOMAIN}_otwarcia", [])
    m = _FORMULKA.match(tekst or "")
    if not m:
        ost.append("")
        del ost[:-6]
        return tekst
    otw = m.group(1).lower()
    reszta = tekst[m.end():]
    if otw in ost and len(reszta.split()) >= 2:
        ost.append("")
        del ost[:-6]
        return reszta[:1].upper() + reszta[1:]
    ost.append(otw)
    del ost[:-6]
    return tekst


_CZASOWNIK = {
    "turn_on": "włączone", "turn_off": "wyłączone", "toggle": "przełączone", "open_cover": "otwarte",
    "close_cover": "zamknięte", "set_cover_position": "ustawione", "set_temperature": "temperatura ustawiona",
    "volume_set": "głośność", "volume_up": "głośniej", "volume_down": "ciszej", "media_pause": "pauza",
    "media_play": "gra", "play_media": "gra", "select_option": "wybrane", "set_value": "ustawione",
    "press": "naciśnięte", "trigger": "uruchomione", "announce": "ogłoszone", "speak": "powiedziane",
    "add_item": "dopisane", "create": "zapisane",
}


def co_zrobione(hass, wpisy: list[dict]) -> str:
    """„✓ włączone: Lampa w kuchni · ✓ zamknięte: Rolety salon” – z prawdziwych wywołań usług tej tury."""
    grupy: dict[str, list[str]] = {}
    for w in wpisy[-8:]:
        domena, _, usl = str(w.get("usluga", "")).partition(".")
        if domena in ("persistent_notification", "notify", "logbook", "system_log", "tts", "conversation"):
            continue
        nazwy = []
        niedostepne = []
        for eid in re.findall(r"[a-z_]+\.[a-z0-9_]+", str(w.get("encja", ""))):
            st = hass.states.get(eid)
            if st is None or getattr(st, "state", None) in ("unavailable", "unknown"):
                # urządzenie nie odpowiada – nie udajemy, że coś zrobiliśmy
                niedostepne.append(st.name if st else eid)
                continue
            nazwy.append(st.name)
        if niedostepne:
            grupy.setdefault("✗ nie odpowiada", [])
            grupy["✗ nie odpowiada"].extend(n for n in niedostepne if n not in grupy["✗ nie odpowiada"])
        if not nazwy and niedostepne:
            continue
        kl = _CZASOWNIK.get(usl, usl.replace("_", " "))
        grupy.setdefault(kl, [])
        for n in nazwy or [domena]:
            if n not in grupy[kl]:
                grupy[kl].append(n)
    return " · ".join((f"{k}: " if k.startswith("✗") else f"✓ {k}: ") + ", ".join(v[:4])
                      for k, v in grupy.items() if v)[:300]


def dziennik_polecen(hass, wpis: dict) -> None:
    """Dziennik każdego polecenia: co powiedział, którą drogą poszło, ile trwało i czy się udało."""
    try:
        from .rece import _save, _store  # noqa: PLC0415

        st = _store(hass)
        # (0.7.0 pisał omyłkowo do dziennika działań – przenieś stamtąd)
        dz = st.get("dziennik") or []
        if any("powiedzial" in w for w in dz):
            st.setdefault("dziennik_polecen", []).extend(w for w in dz if "powiedzial" in w)
            st["dziennik"] = [w for w in dz if "powiedzial" not in w]
        d = st.setdefault("dziennik_polecen", [])
        d.append(wpis)
        del d[:-200]
        _save(hass)
        from homeassistant.helpers.dispatcher import async_dispatcher_send  # noqa: PLC0415

        from .const import SIGNAL_UPDATED  # noqa: PLC0415

        async_dispatcher_send(hass, SIGNAL_UPDATED)
    except Exception:  # noqa: BLE001
        pass


def ocena_polecenia(droga: str, odp: str, czas_s: float) -> str:
    if droga in ("blad", "echo"):
        return droga
    if _NIEZROZUMIAL.search(odp or ""):
        return "niezrozumiane"
    if droga == "urwane":
        return "czeka_na_reszte"
    if czas_s > 6:
        return "za_wolno"
    return "ok"


def _wpadka(hass, prosba: str, odpowiedz: str) -> None:
    """Każde „nie da się” trafia do dziennika wpadek – strażnik i Duch wracają do nich."""
    try:
        from .rece import _save, _store  # noqa: PLC0415

        w = _store(hass).setdefault("wpadki", [])
        w.append({"prosba": prosba[:200], "odpowiedz": odpowiedz[:200], "kiedy": dt_util.now().isoformat()})
        del w[:-30]
        _save(hass)
    except Exception:  # noqa: BLE001
        pass


def _tylko_slowo_budzenia(tekst: str | None) -> bool:
    """Samo „Okej Nabu/Duchu” (także przekręcone przez słuch: „okej na bo”, „ok nabo”)."""
    t = re.sub(r"[^\w\s]", " ", (tekst or "").lower())
    t = re.sub(r"\b(ok(ej|ay|e)?|hej|hey|halo|s[lł]uchaj|no|eee*|yyy*)\b", " ", t)
    t = re.sub(r"\bna\s*b[ouóu]\w?\b", " ", t)
    t = re.sub(r"\b(duch\w*|echo|domk\w*|duszk\w*|nabu|nabo|nab[oó]j)\b", " ", t)
    return not t.strip()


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
        for brain in brains:
            try:
                result = await conversation.async_converse(
                    self.hass,
                    text=full_text,
                    conversation_id=cid,
                    context=user_input.context,
                    language=user_input.language,
                    agent_id=brain,
                    device_id=user_input.device_id,
                    satellite_id=user_input.satellite_id,
                    extra_system_prompt=prompt,
                )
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

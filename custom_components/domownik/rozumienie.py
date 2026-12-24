"""Rozumienie mowy Ducha: czyszczenie tekstu z słuchu, echo, szum, dziennik (wydzielone z conversation.py)."""

from __future__ import annotations


import random
import difflib
import logging
import re
import time


from .const import DOMAIN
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

    def _zaokr(m: re.Match) -> str:
        try:
            v = float(f"{m.group(1)}.{m.group(2)}")
        except ValueError:
            return m.group(0)
        from .liczby import po_ludzku  # noqa: PLC0415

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

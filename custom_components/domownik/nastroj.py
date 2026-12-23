"""🎭 Nastrój Ducha – ton zależny od pory dnia, od tego, co czuje domownik, i od akcji.

Kod decyduje szybko i lokalnie (bez kosztu AI): pora dnia + emocja rozmówcy
+ rodzaj polecenia → jedna linijka dla modelu (jakim tonem, jakie słowa)
oraz styl głosu dla Gemini TTS. Do tego autonauka preferencji: gdy domownik
powie „krócej”, „bez żartów”, „mów wolniej”, Duch zapamiętuje to na stałe.
"""

from __future__ import annotations

import random
import re
import time
from datetime import datetime

KLUCZ_STYL = "domownik_styl_glosu"
KLUCZ_GLOS = "domownik_ustawienia_glosu"
WAZNY_STYL_S = 90

_PORY = (
    (5, 9, "rano", "rześko i ciepło, krótko, jak ktoś, kto już wypił kawę", "Mów rześko i ciepło, poranna energia, ale bez krzyku."),
    (9, 13, "przedpołudnie", "konkretnie i z energią", "Mów żwawo i konkretnie, z uśmiechem w głosie."),
    (13, 18, "popołudnie", "swobodnie, na luzie", "Mów swobodnie i na luzie, jak kumpel w domu."),
    (18, 22, "wieczór", "spokojniej i cieplej", "Mów spokojnie i ciepło, normalną głośnością, wyraźnie."),
    (22, 24, "noc", "cicho, łagodnie, bardzo krótko", "Mów cicho i łagodnie, nocny spokój, ale wyraźnie."),
    (0, 5, "noc", "cicho, łagodnie, bardzo krótko", "Mów cicho i łagodnie, nocny spokój, ale wyraźnie."),
)

# emocja domownika: (wzorzec, nazwa, jak odpowiedzieć, styl głosu)
_EMOCJE = (
    (r"pali si|po[żz]ar|ratunku|pomocy|czuj[eę] gaz|zemdla|krew|wypadek", "strach",
     "spokojnie i stanowczo, zero żartów, od razu konkret", "Mów spokojnie, stanowczo i wyraźnie, bez emocji w głosie."),
    (r"kurw|cholera|szlag|wkurza|denerwuj|znowu nie|ile razy|nie dzia[łl]a|do dupy|beznadziej|idiot|głupi",
     "zdenerwowanie", "bez żartów, przyznaj krótko, napraw, nie tłumacz się", "Mów spokojnie i rzeczowo, łagodząco, bez wesołości."),
    (r"smutn|przykro|źle si[eę] czuj|chory|choruj|boli|płacz|samotn|tęskni", "smutek",
     "ciepło i z troską, jedno zdanie wsparcia", "Mów ciepło i z troską, wyraźnie."),
    (r"zm[eę]czon|padam|nie mam si[łl]|ci[eę][żz]ki dzie[nń]|wyko[nń]czon|śpiąc", "zmęczenie",
     "łagodnie, bardzo krótko, zaproponuj odpoczynek tylko jeśli pasuje", "Mów łagodnie, spokojnie i krótko."),
    (r"szybko|natychmiast|spiesz|już!|pr[eę]dko|na już", "pośpiech",
     "ekstremalnie krótko, samo potwierdzenie", "Mów szybko i zwięźle."),
    (r"super|hura|ekstra|udało|wygra|zdał|brawo|mega|świetnie|kocham|haha|hehe|xd", "radość",
     "z radością, możesz się cieszyć razem z nim, lekki żart", "Mów radośnie i z entuzjazmem, z uśmiechem."),
    (r"dzi[eę]k|dzięki|thx|fajnie", "wdzięczność", "ciepło, krótko, bez formułek", "Mów ciepło i serdecznie."),
    (r"nudz|nuda|nie wiem co robi", "nuda", "z humorem, zaproponuj coś konkretnego", "Mów żywo i zabawnie."),
)

# rodzaj akcji: (wzorzec, emocja Ducha przy tej akcji)
_AKCJE = (
    (r"zgaś|wyłącz.*(świat|lamp)|idę spać|dobranoc|śpij", "spokój i ciepło, jak przy usypianiu domu"),
    (r"zapal|włącz.*(świat|lamp)", "lekka satysfakcja, „już jasno”"),
    (r"rolet|żaluz|zasłon", "zwyczajny luz, krótko"),
    (r"temperatur|stopni|zimno|ciepło|grzan|ogrzew", "troska o komfort, czy domownikowi dobrze"),
    (r"muzyk|radio|zagraj|puść|piosenk", "radość, lekka ekscytacja muzyką"),
    (r"tv|telewiz|film|serial|netflix", "luz, jak przed seansem"),
    (r"pogod|deszcz|śnieg|burz", "jak sąsiad, który komentuje pogodę"),
    (r"zakup|lista|kup ", "konkretnie, rzeczowo"),
    (r"pralk|zmywar|suszar", "praktycznie, zadaniowo"),
    (r"dzieci|kuba|szkoł|lekcj", "ciepło, rodzinnie"),
)

_SLOWNIK_PORY = {
    "rano": ["dzień dobry", "z samego rana", "na start dnia", "rozbudzony"],
    "przedpołudnie": ["konkretnie", "lecimy", "załatwione", "jedziemy dalej"],
    "popołudnie": ["luzik", "spoko", "się robi", "gotowe"],
    "wieczór": ["spokojnie", "na wieczór", "pomalutku", "niech będzie przytulnie"],
    "noc": ["spokojnie", "dobranoc", "śpij spokojnie", "już cisza"],
}

# autonauka preferencji: (wzorzec, klucz, wartość, potwierdzenie)
_PREFERENCJE = (
    (r"(m[oó]w|gadaj|odpowiadaj|bądź).{0,12}kr[oó]cej|za d[łl]ugo gadasz|gadasz za du[żz]o|za du[żz]o gadasz|streszczaj", "dlugosc", "bardzo krótko"),
    (r"(m[oó]w|odpowiadaj).{0,12}(d[łl]u[żz]ej|wi[eę]cej|dok[łl]adniej)|rozwijaj|wi[eę]cej szczeg", "dlugosc", "dłużej, z detalami"),
    (r"bez [żz]art[oó]w|nie [żz]artuj|przesta[nń] [żz]artowa|nie wyg[łl]upiaj", "humor", "bez żartów"),
    (r"(wi[eę]cej|cz[eę][śs]ciej) [żz]art|[żz]artuj wi[eę]cej|bądź zabawniejsz", "humor", "dużo humoru"),
    (r"m[oó]w\b.{0,25}\bwolniej|za szybko m[oó]wisz|wolniej m[oó]w", "tempo", "wolniej"),
    (r"m[oó]w\b.{0,25}\bszybciej|za wolno m[oó]wisz|szybciej m[oó]w", "tempo", "szybciej"),
    (r"m[oó]w\b.{0,25}\bg[łl]o[śs]niej|za cicho|nie (m[oó]w )?cicho|g[łl]o[śs]niej m[oó]w|s[łl]abo ci[eę] s[łl]ycha", "glosnosc", "głośniej"),
    (r"m[oó]w\b.{0,25}\bciszej|za g[łl]o[śs]no m[oó]wisz|ciszej m[oó]w", "glosnosc", "ciszej"),
    (r"m[oó]w\b.{0,25}\bwyra[źz]niej|niewyra[źz]nie m[oó]wisz", "wyraznosc", "wyraźniej"),
    (r"nie m[oó]w (do mnie )?po imieniu|przesta[nń] m[oó]wi[ćc] (moje )?imi", "imie", "nigdy"),
    (r"m[oó]w (do mnie )?po imieniu", "imie", "czasem"),
    (r"bądź (bardziej )?powa[żz]n|na powa[żz]nie", "humor", "bez żartów"),
    (r"bądź (mi[lł]szy|cieplejszy)|nie bądź taki ozi[eę]b", "cieplo", "bardzo ciepło"),
)

_OPIS_PREF = {
    "dlugosc": "długość odpowiedzi: {}",
    "humor": "humor: {}",
    "tempo": "tempo mowy: {}",
    "imie": "zwracanie się po imieniu: {}",
    "cieplo": "ton: {}",
    "glosnosc": "głośność głosu: {} (do rana; ustawia się sama w głosie)",
    "wyraznosc": "wymowa: {}",
}


def pora(teraz: datetime) -> tuple[str, str, str]:
    h = teraz.hour
    for od, do, nazwa, ton, styl in _PORY:
        if od <= h < do:
            return nazwa, ton, styl
    return "popołudnie", "swobodnie", _PORY[2][4]


def emocja_rozmowcy(tekst: str) -> tuple[str, str, str] | None:
    t = (tekst or "").lower()
    if t.count("!") >= 2 or (len(t) > 6 and tekst.isupper()):
        return "zdenerwowanie", "bez żartów, krótko i rzeczowo", "Mów spokojnie i rzeczowo, łagodząco."
    for wz, nazwa, jak, styl in _EMOCJE:
        if re.search(wz, t):
            return nazwa, jak, styl
    return None


def emocja_akcji(tekst: str) -> str:
    t = (tekst or "").lower()
    for wz, emo in _AKCJE:
        if re.search(wz, t):
            return emo
    return ""


def _prefy(hass, osoba: str | None) -> dict:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("preferencje", {}).setdefault(osoba or "wszyscy", {})


def ucz_preferencji(hass, osoba: str | None, tekst: str) -> str:
    """Autonauka: wyłapuje prośby o zmianę stylu i zapamiętuje je na stałe. Zwraca notkę dla modelu."""
    t = (tekst or "").lower()
    zmiany = []
    for wz, klucz, wartosc in _PREFERENCJE:
        if re.search(wz, t):
            p = _prefy(hass, osoba)
            if klucz == "glosnosc":
                from datetime import timedelta  # noqa: PLC0415

                from homeassistant.util import dt as dt_util  # noqa: PLC0415

                teraz = dt_util.now()
                rano = teraz.replace(hour=9, minute=0, second=0, microsecond=0)
                if rano <= teraz:
                    rano += timedelta(days=1)
                p["glosnosc_do"] = rano.isoformat()
                hass.data.pop(KLUCZ_GLOS, None)
            if p.get(klucz) != wartosc:
                p[klucz] = wartosc
                zmiany.append(_OPIS_PREF[klucz].format(wartosc))
    if not zmiany:
        return ""
    try:
        from .rece import _save  # noqa: PLC0415

        _save(hass)
    except Exception:  # noqa: BLE001
        pass
    return (
        "WŁAŚNIE SIĘ NAUCZYŁEŚ i zapamiętałeś na stałe (" + "; ".join(zmiany) + "). "
        "Potwierdź jednym krótkim zdaniem po swojemu i od razu tak mów."
    )


def ucz_z_zachowania(hass, osoba: str | None, tekst: str, ostatnia_odp: str) -> None:
    """Autonauka bez proszenia: „dobra, dobra”, „wiem”, „ok ok” po długiej odpowiedzi = mów krócej."""
    t = (tekst or "").lower().strip()
    if len((ostatnia_odp or "").split()) > 25 and re.match(r"^(dobra,? dobra|wiem,? wiem|ok,? ok|tak,? tak|starczy|wystarczy)\b", t):
        p = _prefy(hass, osoba)
        p["krotsze_sygnaly"] = p.get("krotsze_sygnaly", 0) + 1
        if p["krotsze_sygnaly"] >= 2:
            p["dlugosc"] = "bardzo krótko"


def preferencje_tekst(hass, osoba: str | None) -> str:
    try:
        p = {**_prefy(hass, None), **(_prefy(hass, osoba) if osoba else {})}
    except Exception:  # noqa: BLE001
        return ""
    linie = [_OPIS_PREF[k].format(v) for k, v in p.items() if k in _OPIS_PREF]
    return ("CZEGO SIĘ NAUCZYŁEŚ O STYLU (trzymaj się tego zawsze): " + "; ".join(linie) + ".") if linie else ""


_ZNACZNIKI = {  # emocja domownika → jak ma zabrzmieć głos Fish (znaczniki S2 w nawiasach kwadratowych)
    "radość": "[happy]",
    "wdzięczność": "[warm]",
    "smutek": "[soft tone]",
    "zmęczenie": "[soft tone]",
    "strach": "[calm]",
    "zdenerwowanie": "[calm]",
}


def ton_tury(hass, tekst: str, teraz: datetime, nastroj_ducha: str = "", osoba: str | None = None) -> str:
    """Linijka dla modelu + zapis stylu głosu dla TTS (na najbliższe 90 s)."""
    nazwa, ton, styl = pora(teraz)
    emo = emocja_rozmowcy(tekst)
    akcja = emocja_akcji(tekst)
    czesci = [f"TON TERAZ ({nazwa}, {teraz:%H:%M}): {ton}."]
    if emo:
        czesci.append(f"Domownik brzmi na: {emo[0]} – odpowiedz {emo[1]}.")
        styl = emo[2]
    if akcja and not (emo and emo[0] in ("strach", "zdenerwowanie")):
        czesci.append(f"Twoje uczucie przy tej akcji: {akcja}.")
    if nastroj_ducha:
        czesci.append(f"Twój własny nastrój ({nastroj_ducha}) może lekko zabarwić słowa, ale domownik jest ważniejszy.")
    try:
        from .okazje import linia  # noqa: PLC0415

        okaz, okaz_glos = linia(teraz.date())
        if okaz:
            czesci.append(okaz)
    except Exception:  # noqa: BLE001
        okaz_glos = None
    slowa = random.sample(_SLOWNIK_PORY[nazwa], 2)
    czesci.append(
        "Pokaż uczucie słowami jak człowiek (np. „uff”, „o, fajnie”, „no trudno”, „ojej”), ale za każdym razem inaczej; "
        f"pasujące do pory słówka: „{slowa[0]}”, „{slowa[1]}” – albo własne. Nigdy dwa razy tej samej formułki."
    )
    try:
        p = {**_prefy(hass, None), **(_prefy(hass, osoba) if osoba else {})}
        if p.get("tempo") == "wolniej":
            styl += " Mów wyraźnie wolniej niż zwykle."
        elif p.get("tempo") == "szybciej":
            styl += " Mów trochę szybciej niż zwykle."
    except Exception:  # noqa: BLE001
        pass
    try:
        if p.get("wyraznosc"):
            styl += " Wymawiaj bardzo wyraźnie."
        g = p.get("glosnosc")
        do = p.get("glosnosc_do")
        if g and do and teraz.isoformat() > do:
            g = None  # polecenie „głośniej/ciszej” trzyma się do rana, potem znowu wg pory
        znacznik = None
        if not g:  # bez sztywnych godzin: głośność z sytuacji (szept domownika, ktoś śpi, hałas)
            from . import sytuacja  # noqa: PLC0415

            g, znacznik = sytuacja.glos_z_sytuacji(hass)
            if znacznik == "[whispering]":
                czesci.append("Domownik mówi szeptem – odpowiedz bardzo krótko i cicho, jak szeptem.")
            elif znacznik == "[soft tone]":
                czesci.append("Ktoś w domu chyba śpi – krótko i spokojnie.")
        if g != "ciszej" and "Mów cicho" in styl:
            styl = styl.replace(
                "Mów cicho i łagodnie, nocny spokój, ale wyraźnie.",
                "Mów spokojnie i ciepło, normalną głośnością, wyraźnie." if g != "głośniej"
                else "Mów normalnie, wyraźnie i dość głośno, ale łagodnie.",
            )
        emo_znak = _ZNACZNIKI.get(emo[0]) if emo else None
        if not emo_znak and re.search(r"kawa[łl]|żart|śmieszn", tekst, re.I):
            emo_znak = "[playful]"
        if not emo_znak and not znacznik and okaz_glos:
            emo_znak = okaz_glos  # święto: cieplejszy głos
        from . import sytuacja as _sy  # noqa: PLC0415

        if not _sy.WLACZONE["emocje"]:
            emo_znak = None
        hass.data[KLUCZ_GLOS] = {
            "glosnosc": g,
            "tempo": p.get("tempo"),
            "znacznik": "".join(z for z in (znacznik, emo_znak) if z) or None,
            "kiedy": time.monotonic(),
        }
    except Exception:  # noqa: BLE001
        pass
    hass.data[KLUCZ_STYL] = (styl, time.monotonic())
    return " ".join(czesci)


def styl_glosu_teraz(hass) -> str | None:
    """Styl dla Gemini TTS ustawiony przez ostatnią rozmowę (albo z pory dnia)."""
    w = hass.data.get(KLUCZ_STYL)
    if w and time.monotonic() - w[1] < WAZNY_STYL_S:
        return w[0]
    return None


def ustawienia_glosu(hass) -> dict:
    """Głośność, tempo i znacznik głosu: z ostatniej rozmowy (90 s), a poza rozmową z sytuacji + wyuczonych próśb."""
    u = hass.data.get(KLUCZ_GLOS)
    if u is not None and time.monotonic() - u.get("kiedy", 0) < WAZNY_STYL_S:
        return u
    try:
        from .rece import _store  # noqa: PLC0415
        from . import sytuacja  # noqa: PLC0415

        p = _store(hass).get("preferencje", {}).get("wszyscy", {})
        g = p.get("glosnosc")
        do = p.get("glosnosc_do")
        if g and do:
            from homeassistant.util import dt as dt_util  # noqa: PLC0415

            if dt_util.now().isoformat() > do:
                g = None
        znacznik = None
        if not g:
            g, znacznik = sytuacja.glos_z_sytuacji(hass)
        return {"glosnosc": g, "tempo": p.get("tempo"), "znacznik": znacznik}
    except Exception:  # noqa: BLE001
        return u or {}

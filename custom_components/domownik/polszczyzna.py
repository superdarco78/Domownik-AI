"""Czysta polszczyzna przed głosem.

Zanim zdanie pójdzie do głosu, wycinamy rzeczy, których człowiek nie mówi na głos (gwiazdki, krzyżyki,
emotki, linki), rozwijamy skróty i jednostki („ok.” → „około”, „°C” → „stopni”), a nazwy z własnego
słownika wymowy (np. „Formuler” → „Formuler”, „InPost” → „In Post”) czytamy zawsze tak samo.
Znaczniki emocji głosu w nawiasach kwadratowych ([whispering], [laughing]) zostają nietknięte.
"""

from __future__ import annotations

import re

import voluptuous as vol
from homeassistant.helpers import llm

_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F900-\U0001F9FF\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF\U0000FE0F\U0000200D\U000020E3]+"
)
_LINK = re.compile(r"https?://\S+|www\.\S+")
_MARKDOWN = re.compile(r"(\*\*|__|\*|`+|^#+\s*|^\s*[-•]\s+|^\s*\d+\.\s+(?=\D))", re.M)

# (wzorzec, zamiana) – kolejność ma znaczenie (dłuższe najpierw)
_SKROTY: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(\d[,.]\d+)\s*°\s*C?\b"), r"\1 stopnia"),
    (re.compile(r"(\d)\s*°\s*C\b"), r"\1 stopni"),
    (re.compile(r"(\d)\s*°"), r"\1 stopni"),
    (re.compile(r"(\d)\s*%"), r"\1 procent"),
    (re.compile(r"(\d)\s*km/h\b"), r"\1 kilometrów na godzinę"),
    (re.compile(r"(\d)\s*kWh\b"), r"\1 kilowatogodzin"),
    (re.compile(r"(\d)\s*kW\b"), r"\1 kilowatów"),
    (re.compile(r"(\d)\s*W\b"), r"\1 watów"),
    (re.compile(r"(\d)\s*zł\b"), r"\1 złotych"),
    (re.compile(r"(\d)\s*hPa\b"), r"\1 hektopaskali"),
    (re.compile(r"(\d)\s*mm\b"), r"\1 milimetrów"),
    (re.compile(r"(\d)\s*km\b"), r"\1 kilometrów"),
    (re.compile(r"(\d)\s*min\b\.?"), r"\1 minut"),
    (re.compile(r"\bok\.\s*(?=\d)", re.I), "około "),
    (re.compile(r"\bnp\.", re.I), "na przykład"),
    (re.compile(r"\bitd\.", re.I), "i tak dalej"),
    (re.compile(r"\bitp\.", re.I), "i tym podobne"),
    (re.compile(r"\btzn\.", re.I), "to znaczy"),
    (re.compile(r"\btj\.", re.I), "to jest"),
    (re.compile(r"\bm\.in\.", re.I), "między innymi"),
    (re.compile(r"\bgodz\.", re.I), "godzina"),
    (re.compile(r"\bul\.", re.I), "ulica"),
    (re.compile(r"\bpt\.", re.I), "pod tytułem"),
    (re.compile(r"\bwg\b\.?", re.I), "według"),
    (re.compile(r"\bds\.", re.I), "do spraw"),
    (re.compile(r"\s*&\s*"), " i "),
    (re.compile(r"\s+->\s+|\s+→\s+"), ", potem "),
    (re.compile(r"\s*/\s*(?=[a-ząćęłńóśźż])"), " albo "),
]

# Angielskie wtrącenia, które model lubi wstawić – po polsku brzmi naturalniej.
_ANGIELSKIE = {
    "ok": "okej", "okay": "okej", "sorry": "sorki", "cool": "super", "nice": "fajnie",
    "btw": "przy okazji", "update": "aktualizacja", "smart home": "inteligentny dom",
    "status": "stan", "timer": "minutnik", "playlist": "playlista", "weekend": "weekend",
}
_ANG = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(_ANGIELSKIE, key=len, reverse=True)) + r")\b", re.I)

# Stały słownik wymowy (domownicy mogą dopisać własne przez duch_wymowa).
WYMOWA_DOMYSLNA = {
    "InPost": "In Post", "Librus": "Librus", "Formuler": "Formuler", "Nabu": "Nabu",
    "AWTRIX": "Awtriks", "VTherm": "Wi Term", "Wi-Fi": "Wi Fi", "WiFi": "Wi Fi", "TV": "telewizor",
    "LED": "led", "HA": "Home Asystent", "Home Assistant": "Home Asystent",
}


def _wymowa(hass) -> dict[str, str]:
    try:
        from .rece import _store  # noqa: PLC0415

        return {**WYMOWA_DOMYSLNA, **(_store(hass).get("wymowa") or {})}
    except Exception:  # noqa: BLE001
        return dict(WYMOWA_DOMYSLNA)


def oczysc(tekst: str, wymowa: dict[str, str] | None = None) -> str:
    """Tekst gotowy do przeczytania na głos. Znaczniki [..] zostają."""
    if not tekst:
        return tekst
    # chroń znaczniki emocji [..]
    znaczniki: list[str] = []

    def _schowaj(m: re.Match) -> str:
        znaczniki.append(m.group(0))
        return f"\x00{len(znaczniki) - 1}\x00"

    t = re.sub(r"\[[^\[\]\n]{1,40}\]", _schowaj, tekst)
    t = _LINK.sub("", t)
    t = re.sub(r"\s+[-–]\s*$", "", t, flags=re.M)
    t = _EMOJI.sub("", t)
    t = _MARKDOWN.sub("", t)
    for wz, na in _SKROTY:
        t = wz.sub(na, t)
    t = _ANG.sub(lambda m: _ANGIELSKIE[m.group(1).lower()], t)
    for slowo, jak in sorted((wymowa or {}).items(), key=lambda kv: -len(kv[0])):
        if slowo and jak and slowo != jak:
            t = re.sub(rf"(?<![\w-]){re.escape(slowo)}(?![\w-])", jak, t)
    t = re.sub(r"[#*_~^|<>{}]", " ", t)
    t = re.sub(r"\s+([,.!?…])", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    t = re.sub(r"\x00(\d+)\x00", lambda m: znaczniki[int(m.group(1))], t)
    return t or tekst


def oczysc_dla(hass, tekst: str) -> str:
    try:
        return oczysc(tekst, _wymowa(hass))
    except Exception:  # noqa: BLE001
        return tekst


class Wymowa(llm.Tool):
    name = "duch_wymowa"
    description = (
        "Słownik wymowy: gdy ktoś mówi, że źle wymawiasz jakąś nazwę albo słowo („mówi się In Post”), zapisz "
        "(slowo = jak jest pisane, wymowa = jak czytać na głos). Bez 'wymowa' = usuń z własnego słownika."
    )
    parameters = vol.Schema({vol.Required("slowo"): str, vol.Optional("wymowa"): str})

    async def async_call(self, hass, tool_input, llm_context):
        from .rece import _save, _store  # noqa: PLC0415

        a = tool_input.tool_args
        slowo = str(a.get("slowo", "")).strip()[:40]
        w = _store(hass).setdefault("wymowa", {})
        if not slowo:
            return {"blad": "brak słowa"}
        if jak := str(a.get("wymowa") or "").strip()[:60]:
            w[slowo] = jak
            _save(hass)
            return {"zapisane": f"{slowo} → {jak}. Potwierdź krótko i od razu powiedz to słowo poprawnie."}
        w.pop(slowo, None)
        _save(hass)
        return {"usuniete": slowo}


NARZEDZIA = [Wymowa]

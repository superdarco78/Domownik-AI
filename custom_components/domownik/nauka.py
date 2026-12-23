"""Autonauka Domowego Ducha.

Duch nie dostaje osobnej „sztuczki” na każdą rzecz. Gdy czegoś nie umie, sam:
1) szuka urządzeń i ich „rodzeństwa” na tym samym sprzęcie (duch_stan),
2) przegląda, jakie usługi ma Home Assistant (duch_uslugi),
3) próbuje (duch_wykonaj – odczyty i zwykłe sterowanie od razu, ryzykowne rzeczy po „tak”),
4) patrzy na obraz z kamery/ekranu, gdy trzeba (duch_obejrzyj),
5) a sposób, który zadziałał, zapisuje w zeszycie umiejętności (duch_naucz_sie).
Zeszyt trafia do jego instrukcji przy każdej rozmowie, więc następnym razem robi to od razu.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import device_registry as dr, entity_registry as er, llm
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
DOMAIN_NAUKA = "domownik_nauka"

NAUKA_PROMPT = (
    "AUTONAUKA – najważniejsza zasada: nigdy nie mów „nie da się” ani „nie mam dostępu”, zanim sam nie "
    "poszukasz sposobu. Gdy nie wiesz, jak coś zrobić albo sprawdzić: "
    "1) duch_szukaj i duch_stan – znajdź urządzenie, jego atrybuty i inne encje na tym samym sprzęcie; "
    "2) duch_uslugi – zobacz, jakie usługi HA mogą to zrobić; "
    "3) duch_wykonaj – spróbuj (odczyty i zwykłe sterowanie od razu; gdy narzędzie poprosi o zgodę, zapytaj człowieka); "
    "4) duch_obejrzyj – gdy odpowiedź jest na obrazie (kamera, ekran TV, zdjęcie); "
    "5) gdy się udało, OD RAZU zapisz sposób przez duch_naucz_sie (krótko: kiedy i jak, z prawdziwymi nazwami usług "
    "i encji), a gdy coś okazało się ślepą uliczką – też zapisz, żeby nie próbować drugi raz. "
    "Gdy człowiek wprost prosi o zwykłą rzecz (wyślij, pokaż, włącz, ogłoś, puść), zrób to od razu – nie pytaj „wysłać?”, "
    "„puszczam?”, „zrobić?”. Gdy pyta, JAK coś zrobiłeś albo przez co – podaj usługę i encję z dziennika "
    "(TWOJE OSTATNIE DZIAŁANIA albo duch_co_zrobilem), nigdy „nie odczytam”. "
    "Pytaj o zgodę tylko, gdy narzędzie o nią poprosi. "
    "Gdy jedna encja jest niedostępna albo nic nie mówi, NIE kończ na niej: duch_szukaj po słowie (np. „pralka”) "
    "daje wszystkie encje tego sprzętu (np. „Zakończono cykl”, stan programu) – sprawdź je. Nigdy nie każ człowiekowi "
    "sprawdzać ręcznie. Po akcji, gdy nie masz pewności, zerknij na stan (duch_stan); jeśli się nie zmienił – "
    "spróbuj innej drogi, zanim powiesz „gotowe”. Nie mów „mogę sprawdzić, jeśli chcesz” – sprawdź od razu (np. prognoza: weather.get_forecasts, "
    "kalendarz: calendar.get_events, przez duch_wykonaj). Słowa „je”, „to”, „tam”, „z powrotem” odnoszą się do tego, co ostatnio zrobiłeś – nie dopytuj. "
    "Gdy zdanie człowieka jest niejasne albo urwane (np. samo imię), dopytaj jednym krótkim pytaniem – nie zgaduj. "
    "Gdy nie wiesz, kto mówi, a to ważne (np. „wyślij MI”), zapytaj o imię. "
    "Dopiero gdy wszystko zawiedzie, powiedz po ludzku, czego spróbowałeś i czego brakuje. "
    "MÓWISZ TYLKO KOŃCOWĄ ODPOWIEDŹ: zanim wywołasz narzędzie, nie pisz nic (żadnego „sprawdzę”, „spróbuję”, "
    "„narzędzie chce…”). Po narzędziach – 1–2 krótkie zdania z wynikiem. Nie opowiadaj, jak do tego doszedłeś."
)

# Zawsze tylko po „tak” (bez względu na to, jak bardzo jest pewny).
_ZAWSZE_PYTAJ_DOMENY = {
    "lock", "alarm_control_panel", "homeassistant", "hassio", "backup", "recorder", "update",
    "system_log", "logger", "shell_command", "command_line", "pyscript", "python_script",
    "automation", "script", "scene", "input_text", "zone", "person", "config", "frontend",
}
_ZAWSZE_PYTAJ_USLUGI = {"cover.open_cover", "cover.toggle", "valve.open_valve"}
_SLOWA_WRAZLIWE = ("brama", "gate", "furtk", "zamek", "lock", "alarm", "garaz", "garage", "domofon")
# Zwykłe, odwracalne sterowanie – człowiek wydał polecenie, więc robi od razu.
_ODWRACALNE = {
    "light", "switch", "fan", "media_player", "remote", "androidtv", "input_boolean", "input_number",
    "input_select", "input_button", "button", "climate", "humidifier", "water_heater", "vacuum", "notify",
    "tts", "todo", "number", "select", "siren", "camera", "image", "music_assistant", "spotifyplus",
    "kodi", "webostv", "samsungtv", "persistent_notification", "calendar", "weather", "conversation",
    "cover", "timer", "counter",
}


def _zeszyt(hass: HomeAssistant) -> list[dict[str, Any]]:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("umiejetnosci", [])


def zeszyt_do_promptu(hass: HomeAssistant, ile: int = 25) -> str:
    """Wyuczone sposoby – dopisywane do instrukcji przy każdej rozmowie."""
    try:
        z = _zeszyt(hass)
    except Exception:  # noqa: BLE001
        return ""
    if not z:
        return ""
    from .rece import _last_user_text, _norm  # noqa: PLC0415

    slowa = {w for w in re.findall(r"\w{4,}", _norm(_last_user_text(hass)))}

    def _trafnosc(u: dict) -> tuple:
        wspolne = len(slowa & set(re.findall(r"\w{4,}", _norm(u["kiedy"] + " " + u["jak"]))))
        return (-wspolne, -u.get("uzyte", 0), u.get("kiedy_zapisane", ""))

    # niezawodność (jak SPEM / ReMe): sposób, który częściej zawodził niż działał, nie trafia do instrukcji
    z = [u for u in z if u.get("nieudane", 0) <= u.get("uzyte", 0) + 1]
    z = sorted(z, key=_trafnosc)[:ile]
    linie = []
    for u in z:
        znak = "✗ UNIKAJ" if u.get("typ") == "unikaj" else "✓"
        ile_razy = f" (zadziałało {u['uzyte'] + 1}×)" if u.get("uzyte") else ""
        linie.append(f"- {znak} {u['kiedy']}: {u['jak']}{ile_razy}")
    return "TWOJE WYUCZONE SPOSOBY (sam się ich nauczyłeś – używaj od razu):\n" + "\n".join(linie)


def _krotko(v: Any, n: int = 300) -> Any:
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    s = str(v)
    return s if len(s) <= n else s[:n] + "…"


def _wrazliwe(domena: str, usluga: str, dane: dict) -> str | None:
    pelna = f"{domena}.{usluga}"
    tekst = str(dane).lower()
    if domena in _ZAWSZE_PYTAJ_DOMENY:
        return "ta usługa zmienia system albo bezpieczeństwo"
    if pelna in _ZAWSZE_PYTAJ_USLUGI and any(w in tekst for w in _SLOWA_WRAZLIWE):
        return "to otwiera bramę/garaż/zawór"
    if any(w in tekst for w in ("lock.", "alarm_control_panel.")):
        return "dotyczy zamka albo alarmu"
    return None


class Uslugi(llm.Tool):
    name = "duch_uslugi"
    description = (
        "Przegląda usługi (akcje) Home Assistant: co da się zrobić i z jakimi polami. Szukaj po słowie, "
        "np. 'adb', 'screenshot', 'snapshot', 'librus', 'paczk', 'energy', albo po domenie. "
        "Używaj, gdy nie wiesz, jak coś zrobić."
    )
    parameters = vol.Schema(
        {
            vol.Optional("szukaj", description="słowo w nazwie/opisie usługi"): str,
            vol.Optional("domena", description="np. androidtv, camera, media_player"): str,
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        from homeassistant.helpers.service import async_get_all_descriptions  # noqa: PLC0415

        q = str(tool_input.tool_args.get("szukaj", "")).lower().strip()
        dom = str(tool_input.tool_args.get("domena", "")).lower().strip()
        opisy = await async_get_all_descriptions(hass)
        out = []
        for d, uslugi in opisy.items():
            if dom and d != dom:
                continue
            for u, opis in uslugi.items():
                opis = opis or {}
                tekst = f"{d}.{u} {opis.get('name', '')} {opis.get('description', '')}".lower()
                if q and q not in tekst:
                    continue
                pola = {k: _krotko((v or {}).get("description", ""), 90) for k, v in (opis.get("fields") or {}).items()}
                resp = hass.services.supports_response(d, u)
                out.append({
                    "usluga": f"{d}.{u}",
                    "co_robi": _krotko(opis.get("description") or opis.get("name") or "", 160),
                    "pola": dict(list(pola.items())[:10]),
                    "zwraca_dane": resp != SupportsResponse.NONE,
                })
                if len(out) >= 25:
                    return {"uslugi": out, "uwaga": "jest więcej – zawęź słowo"}
        return {"uslugi": out or ["nic nie pasuje – spróbuj innego słowa albo domeny"]}


class Stan(llm.Tool):
    name = "duch_stan"
    description = (
        "Pełny stan jednej encji: wszystkie atrybuty, sprzęt, integracja i INNE encje na tym samym urządzeniu "
        "(np. obok media_player często jest drugi z ADB, czujnik aplikacji, przycisk). Używaj, gdy zwykły stan "
        "nie wystarcza."
    )
    parameters = vol.Schema({vol.Required("entity_id"): str})

    async def async_call(self, hass, tool_input, llm_context):
        eid = str(tool_input.tool_args["entity_id"]).strip()
        st = hass.states.get(eid)
        if st is None:
            return {"blad": "nie ma takiej encji – użyj duch_szukaj"}
        reg = er.async_get(hass)
        ent = reg.async_get(eid)
        out: dict[str, Any] = {
            "entity_id": eid, "stan": st.state,
            "atrybuty": {k: _krotko(v) for k, v in list(st.attributes.items())[:40]},
            "zmiana": dt_util.as_local(st.last_changed).strftime("%d.%m %H:%M"),
        }
        if ent:
            out["integracja"] = ent.platform
            if ent.device_id:
                dev = dr.async_get(hass).async_get(ent.device_id)
                if dev:
                    out["sprzet"] = {"nazwa": dev.name_by_user or dev.name, "producent": dev.manufacturer,
                                     "model": dev.model}
                rodzenstwo = []
                for e in er.async_entries_for_device(reg, ent.device_id):
                    if e.entity_id == eid or e.disabled_by:
                        continue
                    s2 = hass.states.get(e.entity_id)
                    rodzenstwo.append({"entity_id": e.entity_id, "stan": s2.state if s2 else "?"})
                out["inne_encje_tego_sprzetu"] = rodzenstwo[:30]
        if st.attributes.get("entity_picture"):
            out["ma_obraz"] = "tak – duch_obejrzyj pokaże, co na nim jest"
        return out


async def _obraz(hass: HomeAssistant, eid: str) -> tuple[bytes | None, str | None]:
    dom = eid.split(".")[0]
    if dom == "camera":
        from homeassistant.components.camera import async_get_image  # noqa: PLC0415

        img = await async_get_image(hass, eid, timeout=15)
        return img.content, img.content_type
    komp = hass.data.get("entity_components", {}).get(dom)
    ent = komp.get_entity(eid) if komp else None
    if ent is None:
        return None, None
    if dom == "media_player":
        return await ent.async_get_media_image()
    if dom == "image":
        dane = await ent.async_image()
        return dane, getattr(ent, "content_type", "image/jpeg")
    return None, None


async def opisz_obraz(hass: HomeAssistant, eid: str, pytanie: str) -> dict[str, Any]:
    """Wspólne „oko”: zdjęcie z encji → plik w /media → ai_task opisuje."""
    obraz, typ = await _obraz(hass, eid)
    if not obraz:
        return {"wynik": f"{eid} nie dał teraz obrazu (wyłączony albo bez podglądu)"}
    media = hass.config.media_dirs or {}
    klucz = "local" if "local" in media else next(iter(media), None)
    if not klucz:
        return {"wynik": "brak folderu media w HA, nie mam gdzie odłożyć zdjęcia"}
    rozsz = "jpg" if "jpeg" in str(typ) or "jpg" in str(typ) else "png"
    nazwa = f"{eid.replace('.', '_')}_{dt_util.now():%H%M%S}.{rozsz}"
    katalog = os.path.join(media[klucz], "domowy_duch")

    def _zapis() -> None:
        os.makedirs(katalog, exist_ok=True)
        stare = sorted(f for f in os.listdir(katalog) if f.startswith(eid.replace(".", "_")))
        for f in stare[:-5]:  # trzymamy 5 ostatnich zdjęć z każdego źródła
            os.remove(os.path.join(katalog, f))
        with open(os.path.join(katalog, nazwa), "wb") as f:
            f.write(obraz)

    await hass.async_add_executor_job(_zapis)
    kolejnosc = ("google", "claude", "anthropic", "gemini", "openai")
    zadania = [s.entity_id for s in hass.states.async_all("ai_task") if s.state != "unavailable"]
    zadania.sort(key=lambda e: next((i for i, n in enumerate(kolejnosc) if n in e), 99))
    for task in zadania:
        try:
            odp = await hass.services.async_call(
                "ai_task", "generate_data",
                {
                    "task_name": "Domowy Duch – obejrzyj",
                    "entity_id": task,
                    "instructions": (
                        f"Pytanie: {pytanie}\nOdpowiedz po polsku w 1–3 zdaniach na podstawie zdjęcia. "
                        "Napisy z ekranu przepisz dokładnie. Nie zgaduj – czego nie widać, tego nie mów."
                    ),
                    "attachments": [{
                        "media_content_id": f"media-source://media_source/{klucz}/domowy_duch/{nazwa}",
                        "media_content_type": str(typ or f"image/{rozsz}"),
                    }],
                },
                blocking=True, return_response=True,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Domowy Duch: %s nie opisał obrazu", task, exc_info=True)
            continue
        if tekst := (odp or {}).get("data"):
            return {"zrodlo": eid, "co_widac": str(tekst), **_gdzie_zdjecie(hass, klucz, nazwa)}
    return {"wynik": "zdjęcie mam, ale żaden mózg nie umiał go teraz opisać", **_gdzie_zdjecie(hass, klucz, nazwa)}


def _gdzie_zdjecie(hass: HomeAssistant, klucz: str, nazwa: str) -> dict[str, Any]:
    """Gdzie leży zdjęcie – żeby Duch mógł je sam np. wysłać na telefon."""
    telefony = sorted(f"notify.{u}" for u in (hass.services.async_services().get("notify") or {})
                      if u.startswith("mobile_app_"))
    return {
        "zdjecie": f"/media/{klucz}/domowy_duch/{nazwa}",
        "zdjecie_media_source": f"media-source://media_source/{klucz}/domowy_duch/{nazwa}",
        "telefony": telefony[:6],
    }


class Obejrzyj(llm.Tool):
    name = "duch_obejrzyj"
    description = (
        "Patrzy na obraz z dowolnej kamery, ekranu TV (media_player z podglądem) albo encji image i odpowiada "
        "na pytanie o to, co widać (np. 'czy jest paczka', 'kto stoi', 'jaki film leci')."
    )
    parameters = vol.Schema({vol.Required("entity_id"): str, vol.Optional("pytanie", default="Co widać?"): str})

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        return await opisz_obraz(hass, str(a["entity_id"]).strip(), a.get("pytanie") or "Co widać?")


class Wykonaj(llm.Tool):
    name = "duch_wykonaj"
    description = (
        "Wywołuje DOWOLNĄ usługę Home Assistant (np. z duch_uslugi) i zwraca jej wynik. Odczyty i zwykłe sterowanie "
        "robi od razu. Gdy usługa jest ryzykowna (zamek, alarm, brama, system), najpierw zwróci prośbę o zgodę – "
        "wtedy zapytaj człowieka i po jego „tak” wywołaj jeszcze raz z potwierdzone=true."
    )
    parameters = vol.Schema(
        {
            vol.Required("usluga", description="np. androidtv.adb_command"): str,
            vol.Optional("dane", default={}): dict,
            vol.Optional("potwierdzone", default=False): bool,
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        from .rece import _nr_wypowiedzi, _save, _store, zgoda  # noqa: PLC0415

        a = tool_input.tool_args
        pelna = str(a["usluga"]).strip()
        if "." not in pelna:
            return {"blad": "podaj usługę jako domena.nazwa"}
        domena, usluga = pelna.split(".", 1)
        dane = dict(a.get("dane") or {})
        if not hass.services.has_service(domena, usluga):
            return {"blad": f"nie ma usługi {pelna} – sprawdź duch_uslugi"}
        resp = hass.services.supports_response(domena, usluga)
        powod = _wrazliwe(domena, usluga, dane)
        if resp == SupportsResponse.ONLY and domena not in ("lock", "alarm_control_panel"):
            powod = None  # sam odczyt – nigdy nie pytamy o zgodę
        elif powod is None and domena not in _ODWRACALNE:
            powod = "tego jeszcze nie robiłem na tym domu"
        store = _store(hass)
        klucz = f"{pelna}:{sorted(dane.items())!s}"[:300]
        if powod:
            plany = store.setdefault("plany_uslug", {})
            if not a.get("potwierdzone"):
                plany[klucz] = {"nr": _nr_wypowiedzi(hass)}
                _save(hass)
                return {"potrzebna_zgoda": powod, "co_teraz": "Powiedz prosto, co zrobisz, i zapytaj „zrobić?”."}
            plan = plany.get(klucz)
            if not plan or not zgoda(hass, plan["nr"]):
                return {"blad": "Człowiek jeszcze nie powiedział „tak”. Zapytaj i poczekaj."}
            plany.pop(klucz, None)
        try:
            wynik = await hass.services.async_call(
                domena, usluga, dane, blocking=True,
                return_response=resp != SupportsResponse.NONE,
            )
        except Exception as err:  # noqa: BLE001
            return {"nie_wyszlo": f"{type(err).__name__}: {_krotko(err, 200)}",
                    "co_teraz": "spróbuj innej usługi albo innych danych; jeśli to ślepa uliczka – zapisz to w duch_naucz_sie"}
        # zapamiętaj próbę – przyda się do zapisu umiejętności
        proby = store.setdefault("ostatnie_proby", [])
        proby.append({"usluga": pelna, "dane": dane, "kiedy": dt_util.now().isoformat()})
        del proby[:-10]
        _save(hass)
        po = {}
        for eid in (dane.get("entity_id") if isinstance(dane.get("entity_id"), list) else [dane.get("entity_id")]):
            if eid and (s := hass.states.get(str(eid))):
                po[str(eid)] = {"stan": s.state, **{k: _krotko(v, 200) for k, v in s.attributes.items()
                                                   if k in ("adb_response", "app_name", "app_id", "media_title",
                                                            "source", "brightness", "temperature")}}
        return {"sukces": True, "wynik": _krotko(wynik, 1500) if wynik else "wykonane", "stan_po": po,
                "pamietaj": "jeśli to był nowy sposób, zapisz go przez duch_naucz_sie"}


class Historia(llm.Tool):
    name = "duch_historia"
    description = (
        "Historia zmian jednej lub kilku encji z ostatnich godzin (kiedy co się działo: kto przyszedł, co grało, "
        "kiedy otwarto drzwi, jaka była temperatura). Sam odczyt."
    )
    parameters = vol.Schema(
        {
            vol.Required("entity_id", description="jedna albo kilka po przecinku"): str,
            vol.Optional("godzin", default=6): vol.All(vol.Coerce(int), vol.Range(1, 72)),
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        from homeassistant.components.recorder import get_instance, history  # noqa: PLC0415

        ids = [e.strip() for e in str(tool_input.tool_args["entity_id"]).split(",") if e.strip()][:5]
        od = dt_util.utcnow() - timedelta(hours=tool_input.tool_args.get("godzin", 6))
        dane = await get_instance(hass).async_add_executor_job(
            lambda: history.get_significant_states(
                hass, od, None, ids, include_start_time_state=True, significant_changes_only=False,
                no_attributes=True,
            )
        )
        out = {}
        for eid, stany in (dane or {}).items():
            out[eid] = [
                {"kiedy": dt_util.as_local(st.last_changed).strftime("%d.%m %H:%M"), "stan": st.state}
                for st in stany[-25:]
            ]
        return {"historia": out or "brak zmian w tym czasie"}


class Kalendarz(llm.Tool):
    name = "duch_kalendarz"
    description = (
        "Wydarzenia z kalendarzy (plan lekcji, terminy, wizyty, urodziny) na CAŁY dzień: dziś, jutro, wczoraj "
        "albo data RRRR-MM-DD, także kilka dni. Bez entity_id – przeszuka wszystkie kalendarze."
    )
    parameters = vol.Schema(
        {
            vol.Optional("entity_id", description="kalendarz albo kilka po przecinku; puste = wszystkie"): str,
            vol.Optional("dzien", default="dzis"): str,
            vol.Optional("dni", default=1): vol.All(vol.Coerce(int), vol.Range(1, 14)),
            vol.Optional("szukaj", description="fragment nazwy kalendarza, np. 'kuba' albo 'lekcji'"): str,
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        from .rece import _ZDROBNIENIA, _norm  # noqa: PLC0415

        a = tool_input.tool_args
        d = str(a.get("dzien", "dzis")).strip().lower()
        dzis = dt_util.start_of_local_day()
        if d.startswith("jut"):
            start = dzis + timedelta(days=1)
        elif d.startswith("wcz"):
            start = dzis - timedelta(days=1)
        elif d.startswith(("dzi", "teraz")) or not d:
            start = dzis
        else:
            data = dt_util.parse_date(d)
            start = dt_util.start_of_local_day(data) if data else dzis
        koniec = start + timedelta(days=a.get("dni", 1))
        ids = [e.strip() for e in str(a.get("entity_id") or "").split(",") if e.strip()]
        if not ids:
            ids = hass.states.async_entity_ids("calendar")
            if q := _norm(a.get("szukaj") or ""):
                slowa = {q, *(_ZDROBNIENIA.get(w, w) for w in q.split())}
                pasuje = [e for e in ids if any(_norm(w)[:4] in _norm(f"{e} {hass.states.get(e).name}") for w in slowa)]
                ids = pasuje or ids
        wynik = await hass.services.async_call(
            "calendar", "get_events", {"entity_id": ids[:15], "start_date_time": start, "end_date_time": koniec},
            blocking=True, return_response=True,
        )
        out = {}
        for eid, v in (wynik or {}).items():
            ev = [
                {"od": str(e.get("start"))[11:16] or str(e.get("start")), "do": str(e.get("end"))[11:16],
                 "co": e.get("summary"), **({"opis": str(e["description"])[:80]} if e.get("description") else {})}
                for e in (v.get("events") or [])
            ]
            if ev:
                out[eid] = ev[:30]
        return {"od": start.strftime("%d.%m"), "dni": a.get("dni", 1),
                "wydarzenia": out or "w tym czasie nic nie ma (np. wolne / ferie)"}


class NauczSie(llm.Tool):
    name = "duch_naucz_sie"
    description = (
        "Zapisuje w Twoim zeszycie umiejętność, którą właśnie sam odkryłeś (albo ślepą uliczkę). Zapisane sposoby "
        "dostajesz w instrukcji przy każdej rozmowie. Pisz krótko i konkretnie, z prawdziwymi nazwami usług i encji."
    )
    parameters = vol.Schema(
        {
            vol.Required("kiedy", description="kiedy tego użyć, np. 'pytanie co dokładnie leci na TV'"): str,
            vol.Required("jak", description="kroki, np. 'duch_obejrzyj media_player.salon_adb'"): str,
            vol.Optional("typ", default="sposob"): vol.In(["sposob", "unikaj"]),
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        from .rece import _norm, _save  # noqa: PLC0415

        a = tool_input.tool_args
        z = _zeszyt(hass)
        kiedy, jak = str(a["kiedy"]).strip()[:160], str(a["jak"]).strip()[:400]
        klucz = _norm(kiedy)
        for u in z:
            if _norm(u["kiedy"]) == klucz:
                u.update({"jak": jak, "typ": a.get("typ", "sposob"), "kiedy_zapisane": dt_util.now().isoformat()})
                u["uzyte"] = u.get("uzyte", 0) + 1
                _save(hass)
                return {"sukces": True, "zapisane": "zaktualizowałem umiejętność"}
        z.append({"kiedy": kiedy, "jak": jak, "typ": a.get("typ", "sposob"),
                  "kiedy_zapisane": dt_util.now().isoformat(), "uzyte": 0})
        del z[:-60]
        _save(hass)
        return {"sukces": True, "zapisane": f"nowa umiejętność ({len(z)} w zeszycie)"}


class Zeszyt(llm.Tool):
    name = "duch_zeszyt"
    description = "Pokazuje Twój zeszyt wyuczonych umiejętności (np. gdy ktoś pyta, czego się nauczyłeś). Może też usunąć wpis."
    parameters = vol.Schema({vol.Optional("usun", description="fragment 'kiedy' wpisu do usunięcia"): str})

    async def async_call(self, hass, tool_input, llm_context):
        from .rece import _norm, _save  # noqa: PLC0415

        z = _zeszyt(hass)
        if usun := tool_input.tool_args.get("usun"):
            przed = len(z)
            z[:] = [u for u in z if _norm(usun) not in _norm(u["kiedy"])]
            _save(hass)
            return {"usuniete": przed - len(z)}
        return {"umiejetnosci": [{"kiedy": u["kiedy"], "jak": u["jak"], "typ": u.get("typ")} for u in z]
                or ["zeszyt pusty"]}


NARZEDZIA = (Uslugi, Stan, Historia, Kalendarz, Obejrzyj, Wykonaj, NauczSie, Zeszyt)


def mapa_mozliwosci(hass: HomeAssistant) -> str:
    """Krótka mapa tego, co ten dom umie – odświeżana przy każdej rozmowie."""
    uslugi = hass.services.async_services()
    tel = sorted(u for u in uslugi.get("notify", {}) if u.startswith("mobile_app_"))
    ekrany = [s.entity_id for s in hass.states.async_all("media_player")
              if "media_player_proxy" in str(s.attributes.get("entity_picture") or "")]
    kamery = [s.entity_id for s in hass.states.async_all("camera")]
    glosniki = [s.entity_id for s in hass.states.async_all("media_player") if s.state != "unavailable"]
    tts = [s.entity_id for s in hass.states.async_all("tts")]
    ai = [s.entity_id for s in hass.states.async_all("ai_task")]
    domeny = sorted(d for d in uslugi if d not in ("homeassistant", "system_log", "logger", "frontend"))
    linie = [
        "MAPA MOŻLIWOŚCI TEGO DOMU (to masz do dyspozycji – kombinuj z tego):",
        f"- telefony (wysyłanie wiadomości/zdjęć: notify.<nazwa> z data.image = ścieżka /media/...): {', '.join('notify.' + t for t in tel) or 'brak'}",
        f"- ekrany z podglądem obrazu (duch_obejrzyj): {', '.join(ekrany[:8]) or 'brak'}",
        f"- kamery (duch_obejrzyj): {len(kamery)} – {', '.join(kamery[:8])}",
        f"- głośniki/odtwarzacze: {len(glosniki)}; mowa (tts.speak): {', '.join(tts[:4]) or 'brak'}",
        f"- mózgi do zdjęć i tekstu (ai_task): {', '.join(ai[:4]) or 'brak'}",
        f"- domeny usług ({len(domeny)}): {', '.join(domeny[:120])}",
        "Szczegóły każdej usługi: duch_uslugi.",
    ]
    return "\n".join(linie)


_AKCJE = {"duch_wykonaj", "duch_obejrzyj", "duch_ekran_tv", "duch_zapisz", "duch_napraw"}


def _skrot(args: dict) -> str:
    czesci = []
    for k, v in args.items():
        if k == "potwierdzone":
            continue
        czesci.append(f"{k}={_krotko(v, 120)}")
    return ", ".join(czesci)


def oslab_sposoby(hass: HomeAssistant, prosba: str) -> None:
    """Wpadka przy prośbie podobnej do zapisanego sposobu – sposób traci zaufanie (nie znika od razu)."""
    from .rece import _norm, _save  # noqa: PLC0415

    slowa = set(re.findall(r"\w{4,}", _norm(prosba)))
    zmiana = False
    for u in _zeszyt(hass):
        if u.get("typ") != "unikaj" and len(slowa & set(re.findall(r"\w{4,}", _norm(u["kiedy"])))) >= 2:
            u["nieudane"] = u.get("nieudane", 0) + 1
            zmiana = True
    if zmiana:
        _save(hass)


def auto_naucz(hass: HomeAssistant, prosba: str, tura: list[dict], odpowiedz: str) -> None:
    """Nauka pilnowana przez kod: udana nowa droga z tej tury trafia do zeszytu sama, bez proszenia modelu."""
    from .rece import _norm, _save  # noqa: PLC0415

    kroki = [t for t in tura if t["narzedzie"] in _AKCJE and t["udane"]]
    if not kroki:
        # akcja zrobiona zwykłym Assist (np. HassTurnOn, ogłoszenie) – też jest drogą wartą zapamiętania
        kroki = [
            {"narzedzie": w["usluga"], "args": {"entity_id": w["encja"], **(w.get("dane") or {})}, "udane": True}
            for w in (hass.data.get("domownik_tura_uslugi") or [])
        ]
    if not kroki or any(t["narzedzie"] == "duch_naucz_sie" for t in tura):
        return
    from .rece import ZGODA  # noqa: PLC0415

    jak = " → ".join(f"{t['narzedzie']}({_skrot(t['args'])})" for t in kroki[-4:])[:400]
    kiedy = prosba.strip()[:120]
    z = _zeszyt(hass)
    # „tak” to nie jest prośba – to dokończenie poprzedniej. Doklejamy kroki do ostatniej umiejętności.
    def _sama_zgoda(u: dict) -> bool:
        if u.get("zrodlo") != "auto":
            return False
        p = u.get("prosba") or (re.search(r"„(.*)”", u["kiedy"]) or [None, ""])[1]
        return bool(ZGODA.search(p)) and len(p) <= 20

    z[:] = [u for u in z if not _sama_zgoda(u)]
    if ZGODA.search(kiedy) and len(kiedy) <= 60:
        ostatnia = hass.data.get(f"{DOMAIN_NAUKA}_ostatnia")
        if ostatnia is not None and ostatnia < len(z):
            z[ostatnia]["jak"] = (z[ostatnia]["jak"] + " → (po „tak”) " + jak)[:500]
            _save(hass)
        return
    for u in z:
        if u.get("jak") == jak or _norm(u["kiedy"]) == _norm(kiedy):
            u["uzyte"] = u.get("uzyte", 0) + 1
            _save(hass)
            return
    z.append({"kiedy": f"gdy ktoś prosi np. „{kiedy}”", "jak": jak, "typ": "sposob", "zrodlo": "auto",
              "prosba": kiedy, "kiedy_zapisane": dt_util.now().isoformat(), "uzyte": 0})
    if len(z) > 60:  # wyrzucamy najmniej pewne, nie najstarsze
        z.sort(key=lambda u: (u.get("zrodlo") != "auto", u.get("uzyte", 0) - u.get("nieudane", 0)), reverse=True)
        del z[60:]
    hass.data[f"{DOMAIN_NAUKA}_ostatnia"] = len(z) - 1
    _save(hass)

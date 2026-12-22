"""„Ręce” Domowego Ducha: narzędzia dla mózgu (LLM API w Home Assistant).

Mózg (Claude, Gemini, ChatGPT…) dostaje te narzędzia obok zwykłych narzędzi Assist,
gdy w jego ustawieniach zaznaczysz „👻 Domowy Duch – ręce”.

Zasady wpisane w kod, nie tylko w prompt:
- każda zmiana (automatyzacja, skrypt, scena, przeładowanie integracji) ma dwa kroki:
  najpierw PLAN, a zapis dopiero wtedy, gdy ostatnie zdanie człowieka to zgoda („tak”, „zrób”…);
- przed nadpisaniem zapisujemy poprzednią wersję, więc „cofnij” przywraca stan sprzed zmiany;
- wszystko ląduje tam, gdzie zapisuje edytor w Ustawieniach HA, więc da się to potem
  normalnie oglądać i poprawiać ręcznie.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config import AUTOMATION_CONFIG_PATH, SCENE_CONFIG_PATH, SCRIPT_CONFIG_PATH
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
    llm,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.file import write_utf8_file_atomic
from homeassistant.util.yaml import dump, load_yaml

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

API_ID = "domowy_duch"
API_NAME = "👻 Domowy Duch – ręce"

ZGODA = re.compile(
    r"^\s*(tak|tak+\W|no tak|jasne|dawaj|r[oó]b|zr[oó]b|zapisz|ok|okej|dobra|potwierdzam|mo[zż]esz|"
    r"pewnie|leci|go)\b",
    re.I,
)
WRAZLIWE = ("lock.", "alarm_control_panel.", "cover.brama", "cover.garaz", "cover.gate", "cover.garage")
RODZAJE = ("automatyzacja", "skrypt", "scena")

API_PROMPT = (
    "Masz też RĘCE Domowego Ducha (narzędzia duch_*). Używaj ich, gdy ktoś prosi o nową albo "
    "poprawioną automatyzację, skrypt lub scenę, o naprawę czegoś w domu, o to, co się działo, "
    "albo pyta „co powinienem wiedzieć”, albo każe znaleźć błędy (duch_logi + duch_diagnoza).\n"
    "Jak zmieniasz dom: 1) duch_szukaj, żeby znać prawdziwe entity_id (nigdy nie zgaduj), "
    "2) duch_zapisz z potwierdzone=false – dostaniesz plan, 3) powiedz człowiekowi po polsku, "
    "prosto, co zrobisz, i zapytaj „zrobić?”, 4) dopiero gdy odpowie „tak”, wywołaj duch_zapisz "
    "jeszcze raz z potwierdzone=true i tym samym planem. Nigdy nie mów „zrobione”, zanim narzędzie "
    "nie zwróci sukcesu. Gdy coś się nie uda, powiedz po ludzku, co nie wyszło, bez kodów błędów.\n"
    "Gdy ktoś pyta, co DOKŁADNIE leci albo co jest na ekranie telewizora (tytuł filmiku, kanał), "
    "wywołaj duch_ekran_tv – zrobi zdjęcie ekranu i powie, co na nim widać. Nie mów, że się nie da, "
    "zanim go nie spróbujesz."
)


# ---------- pomocnicze ----------
def _engine(hass: HomeAssistant):
    engines = list(hass.data.get(DOMAIN, {}).values())
    return engines[0] if engines else None


def _store(hass: HomeAssistant) -> dict[str, Any]:
    eng = _engine(hass)
    if eng is None:
        return {}
    return eng.memory.data.setdefault("rece", {"plany": {}, "historia": []})


def _save(hass: HomeAssistant) -> None:
    if eng := _engine(hass):
        eng.memory.save()


def _last_user_text(hass: HomeAssistant) -> str:
    """Ostatnie zdanie człowieka – wspólne dla wszystkich wariantów (Claude, Gemini, ChatGPT)."""
    return hass.data.get(f"{DOMAIN}_ostatni", ("", 0))[0]


def _nr_wypowiedzi(hass: HomeAssistant) -> int:
    return hass.data.get(f"{DOMAIN}_ostatni", ("", 0))[1]


def zapamietaj_wypowiedz(hass: HomeAssistant, text: str) -> None:
    hass.data[f"{DOMAIN}_ostatni"] = (text, _nr_wypowiedzi(hass) + 1)


def zgoda(hass: HomeAssistant, od_nr: int) -> bool:
    """Zgoda = NOWA wypowiedź po pokazaniu planu, krótka i zaczynająca się od „tak/zrób/dawaj…”."""
    t = _last_user_text(hass).strip()
    return _nr_wypowiedzi(hass) > od_nr and len(t) <= 60 and bool(ZGODA.search(t))


def _read_yaml(path: str, default):
    try:
        data = load_yaml(path)
    except FileNotFoundError:
        return default
    return data if isinstance(data, type(default)) else default


def _write_yaml(path: str, data) -> None:
    write_utf8_file_atomic(path, dump(data))


def _area_name(hass: HomeAssistant, entity_id: str) -> str:
    ent = er.async_get(hass).async_get(entity_id)
    area_id = ent.area_id if ent else None
    if ent and not area_id and ent.device_id:
        dev = dr.async_get(hass).async_get(ent.device_id)
        area_id = dev.area_id if dev else None
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else ""


def _norm(s: str) -> str:
    tr = str.maketrans("ąćęłńóśźż", "acelnoszz")
    return s.lower().translate(tr)


# ---------- zapis jak edytor w Ustawieniach ----------
async def _validate(hass: HomeAssistant, rodzaj: str, key: str, cfg: dict) -> None:
    if rodzaj == "automatyzacja":
        from homeassistant.components.automation.config import async_validate_config_item  # noqa: PLC0415

        res = await async_validate_config_item(hass, key, dict(cfg))
        if res is not None and getattr(res, "validation_error", None):
            raise vol.Invalid(str(res.validation_error))
    elif rodzaj == "skrypt":
        from homeassistant.components.script.config import async_validate_config_item  # noqa: PLC0415

        res = await async_validate_config_item(hass, key, dict(cfg))
        if res is not None and getattr(res, "validation_error", None):
            raise vol.Invalid(str(res.validation_error))
    else:
        if not isinstance(cfg.get("entities"), dict) or not cfg["entities"]:
            raise vol.Invalid("scena musi mieć listę urządzeń i ich stanów (entities)")


async def _current(hass: HomeAssistant, rodzaj: str, key: str) -> dict | None:
    if rodzaj == "automatyzacja":
        data = await hass.async_add_executor_job(_read_yaml, hass.config.path(AUTOMATION_CONFIG_PATH), [])
        return next((a for a in data if str(a.get("id")) == key), None)
    if rodzaj == "scena":
        data = await hass.async_add_executor_job(_read_yaml, hass.config.path(SCENE_CONFIG_PATH), [])
        return next((a for a in data if str(a.get("id")) == key), None)
    data = await hass.async_add_executor_job(_read_yaml, hass.config.path(SCRIPT_CONFIG_PATH), {})
    return data.get(key)


async def _write(hass: HomeAssistant, rodzaj: str, key: str, cfg: dict | None) -> None:
    """cfg=None usuwa wpis (używane tylko przez „cofnij” nowo dodanej rzeczy)."""
    if rodzaj in ("automatyzacja", "scena"):
        path = hass.config.path(AUTOMATION_CONFIG_PATH if rodzaj == "automatyzacja" else SCENE_CONFIG_PATH)
        data = await hass.async_add_executor_job(_read_yaml, path, [])
        data = [a for a in data if str(a.get("id")) != key]
        if cfg is not None:
            data.append({"id": key, **{k: v for k, v in cfg.items() if k != "id"}})
        await hass.async_add_executor_job(_write_yaml, path, data)
        domain = "automation" if rodzaj == "automatyzacja" else "scene"
    else:
        path = hass.config.path(SCRIPT_CONFIG_PATH)
        data = await hass.async_add_executor_job(_read_yaml, path, {})
        if cfg is None:
            data.pop(key, None)
        else:
            data[key] = cfg
        await hass.async_add_executor_job(_write_yaml, path, data)
        domain = "script"
    await hass.services.async_call(domain, "reload", blocking=True)
    if cfg is None:  # jak edytor w UI: usunięta rzecz znika też z rejestru encji
        reg = er.async_get(hass)
        if ent_id := reg.async_get_entity_id(domain, domain, key):
            reg.async_remove(ent_id)


def _describe(rodzaj: str, cfg: dict) -> str:
    name = cfg.get("alias") or cfg.get("name") or "bez nazwy"
    txt = json.dumps(cfg, ensure_ascii=False)
    uwaga = " UWAGA: dotyczy zamka, alarmu albo bramy." if any(w in txt for w in WRAZLIWE) else ""
    return f"{rodzaj} „{name}”.{uwaga}"


# ---------- narzędzia ----------
class Szukaj(llm.Tool):
    name = "duch_szukaj"
    description = (
        "Szuka w całym domu urządzeń, automatyzacji, skryptów i scen po nazwie, pokoju albo rodzaju. "
        "Zwraca prawdziwe entity_id, nazwę, stan i pokój. Używaj przed każdą zmianą."
    )
    parameters = vol.Schema(
        {
            vol.Optional("tekst", description="fragment nazwy albo pokoju, np. 'salon', 'pralka'"): str,
            vol.Optional("rodzaj", description="domena, np. light, cover, automation, script, scene"): str,
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        q = _norm(tool_input.tool_args.get("tekst", ""))
        dom = tool_input.tool_args.get("rodzaj", "").strip().lower()
        out = []
        for st in hass.states.async_all(dom or None):
            name = st.name or st.entity_id
            area = _area_name(hass, st.entity_id)
            if q and q not in _norm(f"{name} {st.entity_id} {area}"):
                continue
            item = {"entity_id": st.entity_id, "nazwa": name, "stan": st.state}
            if area:
                item["pokoj"] = area
            if st.domain in ("automation", "script", "scene") and st.attributes.get("id"):
                item["id"] = st.attributes["id"]
            out.append(item)
            if len(out) >= 40:
                break
        return {"wyniki": out, "ile": len(out)}


class Czytaj(llm.Tool):
    name = "duch_czytaj"
    description = "Czyta obecne ustawienia automatyzacji, skryptu albo sceny (żeby ją poprawić)."
    parameters = vol.Schema(
        {
            vol.Required("rodzaj"): vol.In(RODZAJE),
            vol.Required("id", description="id automatyzacji/sceny albo nazwa skryptu (bez 'script.')"): str,
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        cfg = await _current(hass, a["rodzaj"], str(a["id"]).removeprefix("script."))
        if cfg is None:
            return {"blad": "Nie znalazłem tego w ustawieniach edytowalnych z UI."}
        return {"konfiguracja": cfg}


class Zapisz(llm.Tool):
    name = "duch_zapisz"
    description = (
        "Tworzy albo poprawia automatyzację, skrypt lub scenę. Najpierw zawsze z potwierdzone=false "
        "(dostajesz plan do przeczytania człowiekowi), a z potwierdzone=true dopiero po jego „tak”. "
        "Konfiguracja w formacie Home Assistant (jak w edytorze YAML), np. automatyzacja: "
        "{alias, description, triggers, conditions, actions, mode}; scena: {name, entities: {entity_id: stan}}; "
        "skrypt: {alias, sequence}."
    )
    parameters = vol.Schema(
        {
            vol.Required("rodzaj"): vol.In(RODZAJE),
            vol.Required("konfiguracja"): dict,
            vol.Optional("id", description="podaj przy poprawianiu istniejącej rzeczy"): str,
            vol.Optional("potwierdzone", default=False): bool,
        }
    )

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        rodzaj: str = a["rodzaj"]
        cfg: dict = dict(a["konfiguracja"])
        key = str(a.get("id") or cfg.get("id") or "").removeprefix("script.")
        if not key:
            key = (
                re.sub(r"[^a-z0-9_]", "_", _norm(cfg.get("alias", "duch")))[:40].strip("_") or "duch"
            ) if rodzaj == "skrypt" else str(int(dt_util.now().timestamp() * 1000))
        cfg.pop("id", None)
        stamp = f"👻 Domowy Duch, {dt_util.now():%d.%m %H:%M}"
        if rodzaj != "scena":
            desc = cfg.get("description", "")
            if "Domowy Duch" not in desc:
                cfg["description"] = (desc + " · " if desc else "") + stamp
        try:
            await _validate(hass, rodzaj, key, cfg)
        except Exception as err:  # noqa: BLE001
            return {"blad": f"Ta konfiguracja nie przejdzie w Home Assistant: {err}. Popraw i spróbuj jeszcze raz."}

        store = _store(hass)
        old = await _current(hass, rodzaj, key)
        plan_id = f"{rodzaj}:{key}"
        if not a.get("potwierdzone"):
            store.setdefault("plany", {})[plan_id] = {"cfg": cfg, "kiedy": dt_util.now().isoformat(),
                                                     "nr": _nr_wypowiedzi(hass)}
            _save(hass)
            return {
                "plan": ("Poprawię " if old else "Dodam ") + _describe(rodzaj, cfg),
                "id": key,
                "co_teraz": "Powiedz to człowiekowi prosto po polsku i zapytaj, czy zrobić. Nic jeszcze nie zapisano.",
            }
        plan = store.get("plany", {}).get(plan_id)
        if not plan:
            return {"blad": "Najpierw pokaż plan (potwierdzone=false) i zapytaj o zgodę."}
        if not zgoda(hass, plan.get("nr", 0)):
            return {"blad": "Człowiek jeszcze nie powiedział „tak”. Zapytaj go i poczekaj na odpowiedź."}
        cfg = plan["cfg"]
        await _write(hass, rodzaj, key, cfg)
        store["plany"].pop(plan_id, None)
        hist = store.setdefault("historia", [])
        hist.append({"rodzaj": rodzaj, "id": key, "przed": old, "kiedy": dt_util.now().isoformat(),
                     "nazwa": cfg.get("alias") or cfg.get("name") or key})
        del hist[:-20]
        _save(hass)
        return {"sukces": True, "zrobione": ("Poprawiłem " if old else "Dodałem ") + _describe(rodzaj, cfg),
                "id": key, "uwaga": "Widać to w Ustawieniach HA. Można powiedzieć „cofnij”."}


class Cofnij(llm.Tool):
    name = "duch_cofnij"
    description = "Cofa ostatnią zmianę zrobioną przez Ducha (przywraca poprzednią wersję albo usuwa nową rzecz)."
    parameters = vol.Schema({})

    async def async_call(self, hass, tool_input, llm_context):
        store = _store(hass)
        hist = store.get("historia") or []
        if not hist:
            return {"blad": "Nie mam nic do cofnięcia."}
        last = hist.pop()
        await _write(hass, last["rodzaj"], last["id"], last["przed"])
        _save(hass)
        co = "przywróciłem poprzednią wersję" if last["przed"] else "usunąłem to, co dodałem"
        return {"sukces": True, "zrobione": f"{last['rodzaj']} „{last['nazwa']}”: {co}."}


def zdrowie_domu(hass: HomeAssistant) -> dict[str, Any]:
    """Sytuacje zamiast pojedynczych błędów: padnięta integracja tłumaczy wszystkie jej encje."""
    reg = er.async_get(hass)
    per_entry: dict[str, int] = {}
    for st in hass.states.async_all():
        if st.state != "unavailable":
            continue
        ent = reg.async_get(st.entity_id)
        if ent and ent.config_entry_id:
            per_entry[ent.config_entry_id] = per_entry.get(ent.config_entry_id, 0) + 1
    zle = []
    for entry in hass.config_entries.async_entries():
        if entry.disabled_by:
            continue
        n = per_entry.get(entry.entry_id, 0)
        bad_state = entry.state in (ConfigEntryState.SETUP_ERROR, ConfigEntryState.SETUP_RETRY,
                                    ConfigEntryState.FAILED_UNLOAD)
        if bad_state or n >= 3:
            zle.append({"integracja": entry.title, "rodzaj": entry.domain, "entry_id": entry.entry_id,
                        "stan": entry.state.value, "niedostepne_encje": n})
    zle.sort(key=lambda x: (-int(x["stan"] != "loaded"), -x["niedostepne_encje"]))
    problemy = [
        {"tytul": i.translation_key or i.issue_id, "integracja": i.domain, "waga": str(i.severity)}
        for i in ir.async_get(hass).issues.values() if i.active and not i.dismissed_version
    ][:15]
    return {"integracje_z_problemem": zle[:15], "zgloszenia_naprawy": problemy,
            "wszystkich_niedostepnych": sum(per_entry.values())}


class Diagnoza(llm.Tool):
    name = "duch_diagnoza"
    description = (
        "Sprawdza zdrowie domu: które integracje padły albo mają dużo niedostępnych urządzeń i jakie są "
        "zgłoszenia w Naprawach. Używaj, gdy ktoś mówi, że coś nie działa, albo pyta, czy wszystko OK."
    )
    parameters = vol.Schema({})

    async def async_call(self, hass, tool_input, llm_context):
        return zdrowie_domu(hass)


class Napraw(llm.Tool):
    name = "duch_napraw"
    description = (
        "Próbuje naprawić integrację przez jej przeładowanie (entry_id z duch_diagnoza). Najpierw "
        "potwierdzone=false i pytanie o zgodę, potem potwierdzone=true po „tak”."
    )
    parameters = vol.Schema({vol.Required("entry_id"): str, vol.Optional("potwierdzone", default=False): bool})

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        entry = hass.config_entries.async_get_entry(a["entry_id"])
        if entry is None:
            return {"blad": "Nie ma takiej integracji."}
        if entry.domain == DOMAIN:
            return {"blad": "Nie przeładowuję samego siebie w trakcie rozmowy."}
        store = _store(hass)
        if not a.get("potwierdzone"):
            store.setdefault("plany", {})[f"napraw:{entry.entry_id}"] = {"nr": _nr_wypowiedzi(hass)}
            _save(hass)
            return {"plan": f"Przeładuję integrację „{entry.title}”. To zwykle trwa kilka sekund.",
                    "co_teraz": "Zapytaj, czy zrobić."}
        plan = store.get("plany", {}).pop(f"napraw:{entry.entry_id}", None)
        if plan is None or not zgoda(hass, plan["nr"]):
            return {"blad": "Człowiek jeszcze nie powiedział „tak”."}
        ok = await hass.config_entries.async_reload(entry.entry_id)
        entry = hass.config_entries.async_get_entry(a["entry_id"])
        return {"sukces": bool(ok), "stan_po": entry.state.value if entry else "?",
                "uwaga": "Jeśli dalej nie działa, często pomaga wyłączenie i włączenie zasilania urządzenia albo restart HA."}


def bledy_z_logow(hass: HomeAssistant, od_ts: float = 0.0, ile: int = 15) -> list[dict[str, Any]]:
    """Błędy i ostrzeżenia z dziennika HA (ten sam, co Ustawienia → System → Logi), bez śmieci."""
    handler = hass.data.get("system_log")
    if handler is None:
        return []
    out = []
    for e in handler.records.to_list():
        if e.get("level") not in ("ERROR", "CRITICAL", "WARNING") or e.get("timestamp", 0) < od_ts:
            continue
        name = str(e.get("name", ""))
        if DOMAIN in name:
            continue
        czesci = name.split(".")
        if name.startswith("homeassistant.components.") and len(czesci) > 2:
            integ = czesci[2]
        elif name.startswith("custom_components.") and len(czesci) > 1:
            integ = czesci[1]
        else:
            integ = name
        msg = " ".join(e.get("message") or [])[:300]
        out.append({"integracja": integ, "poziom": e["level"], "ile_razy": e.get("count", 1),
                    "ostatnio": dt_util.as_local(dt_util.utc_from_timestamp(e["timestamp"])).strftime("%d.%m %H:%M"),
                    "tresc": msg})
    out.sort(key=lambda x: (x["poziom"] != "ERROR", -x["ile_razy"]))
    return out[:ile]


class Logi(llm.Tool):
    name = "duch_logi"
    description = (
        "Czyta błędy i ostrzeżenia z dziennika Home Assistant (pogrupowane, z liczbą powtórzeń). "
        "Używaj, gdy ktoś każe znaleźć błędy. Potem wytłumacz po ludzku, co to znaczy, i zaproponuj naprawę."
    )
    parameters = vol.Schema({vol.Optional("tylko_bledy", default=False): bool})

    async def async_call(self, hass, tool_input, llm_context):
        rows = bledy_z_logow(hass, ile=20)
        if tool_input.tool_args.get("tylko_bledy"):
            rows = [r for r in rows if r["poziom"] != "WARNING"]
        return {"wpisy": rows or ["brak błędów w dzienniku"], "zdrowie": zdrowie_domu(hass)}


_WAZNE = ("person", "lock", "alarm_control_panel", "cover", "binary_sensor", "climate", "media_player")


class CoSieDzialo(llm.Tool):
    name = "duch_co_sie_dzialo"
    description = "Mówi, co się zmieniło w domu w ostatnich godzinach (kto przyszedł, drzwi, alarm, rolety, TV)."
    parameters = vol.Schema({vol.Optional("godzin", default=3): vol.All(vol.Coerce(int), vol.Range(1, 24))})

    async def async_call(self, hass, tool_input, llm_context):
        od = dt_util.utcnow() - timedelta(hours=tool_input.tool_args.get("godzin", 3))
        out = []
        for st in hass.states.async_all(_WAZNE):
            if st.last_changed < od or st.state in ("unavailable", "unknown"):
                continue
            if st.domain == "binary_sensor" and st.attributes.get("device_class") not in (
                "door", "window", "garage_door", "opening", "motion", "smoke", "moisture", "gas", "lock"
            ):
                continue
            out.append({"co": st.name, "stan": st.state, "kiedy": dt_util.as_local(st.last_changed).strftime("%H:%M"),
                        "pokoj": _area_name(hass, st.entity_id)})
        out.sort(key=lambda x: x["kiedy"], reverse=True)
        return {"zmiany": out[:30]}


class CoWiedziec(llm.Tool):
    name = "duch_co_wiedziec"
    description = (
        "Odpowiada na „co powinienem wiedzieć?”: zbiera tylko ważne rzeczy – otwarte drzwi i okna, "
        "alarmy czujników, słabe baterie, popsute integracje. Mów tylko o tym, co ważne."
    )
    parameters = vol.Schema({})

    async def async_call(self, hass, tool_input, llm_context):
        wazne = []
        for st in hass.states.async_all("binary_sensor"):
            dc = st.attributes.get("device_class")
            if st.state == "on" and dc in ("smoke", "gas", "moisture", "carbon_monoxide", "safety", "problem"):
                wazne.append(f"ALARM: {st.name}")
            elif st.state == "on" and dc in ("door", "window", "garage_door", "opening"):
                wazne.append(f"otwarte: {st.name}")
        for st in hass.states.async_all("sensor"):
            if st.attributes.get("device_class") == "battery":
                try:
                    if float(st.state) <= 10:
                        wazne.append(f"słaba bateria {int(float(st.state))}%: {st.name}")
                except ValueError:
                    pass
        for st in hass.states.async_all("lock"):
            if st.state == "unlocked":
                wazne.append(f"otwarty zamek: {st.name}")
        zdrowie = zdrowie_domu(hass)
        for z in zdrowie["integracje_z_problemem"][:3]:
            wazne.append(f"problem z integracją {z['integracja']} ({z['niedostepne_encje']} niedostępnych)")
        return {"wazne": wazne[:20] or ["nic ważnego, w domu spokój"]}



_PRZEGLADARKI = ("google", "claude", "anthropic", "gemini", "openai")


class EkranTv(llm.Tool):
    name = "duch_ekran_tv"
    description = (
        "Robi zrzut ekranu telewizora/przystawki Android (np. Formuler) i mówi, co dokładnie na nim widać: "
        "aplikacja, tytuł filmu lub programu, kanał. Używaj, gdy ktoś pyta, co dokładnie leci albo co oglądają."
    )
    parameters = vol.Schema({vol.Optional("entity_id"): str})

    async def async_call(self, hass, tool_input, llm_context):
        import os

        reg = er.async_get(hass)
        chciany = tool_input.tool_args.get("entity_id")
        kandydaci = []
        for st in hass.states.async_all("media_player"):
            pic = str(st.attributes.get("entity_picture") or "")
            ent = reg.async_get(st.entity_id)
            if st.state in ("off", "unavailable", "unknown"):
                continue
            if "media_player_proxy" in pic and (ent is None or ent.platform == "androidtv"):
                kandydaci.append(st.entity_id)
        if chciany and chciany not in kandydaci:
            kandydaci.insert(0, chciany)
        if not kandydaci:
            return {"wynik": "żaden telewizor nie daje teraz obrazu ekranu (wyłączony albo bez ADB)"}
        komp = hass.data.get("entity_components", {}).get("media_player")
        obraz, typ, skad = None, None, None
        for eid in kandydaci:
            ent = komp.get_entity(eid) if komp else None
            if ent is None:
                continue
            try:
                obraz, typ = await ent.async_get_media_image()
            except Exception:  # noqa: BLE001
                obraz = None
            if obraz:
                skad = eid
                break
        if not obraz:
            return {"wynik": "nie udało się pobrać obrazu ekranu"}
        katalog = (hass.config.media_dirs or {}).get("local") or next(iter((hass.config.media_dirs or {}).values()), None)
        if not katalog:
            return {"wynik": "brak folderu media w HA, nie mam gdzie odłożyć zdjęcia"}
        rozsz = "jpg" if "jpeg" in str(typ) else "png"
        sciezka = os.path.join(katalog, "domowy_duch")
        plik = os.path.join(sciezka, f"ekran_tv.{rozsz}")

        def _zapis():
            os.makedirs(sciezka, exist_ok=True)
            with open(plik, "wb") as f:
                f.write(obraz)

        await hass.async_add_executor_job(_zapis)
        media_key = next((k for k, v in hass.config.media_dirs.items() if v == katalog), "local")
        zadania = [s.entity_id for s in hass.states.async_all("ai_task") if s.state != "unavailable"]
        zadania.sort(key=lambda e: next((i for i, n in enumerate(_PRZEGLADARKI) if n in e), 99))
        for task in zadania:
            try:
                odp = await hass.services.async_call(
                    "ai_task", "generate_data",
                    {
                        "task_name": "Domowy Duch – co na ekranie",
                        "entity_id": task,
                        "instructions": (
                            "To zrzut ekranu telewizora. Po polsku, w 1–2 zdaniach: jaka aplikacja, "
                            "dokładny tytuł filmu/programu/odcinka (przepisz z ekranu), kanał lub autor, "
                            "czy coś jest zatrzymane. Nie zgaduj – jeśli czegoś nie widać, powiedz to."
                        ),
                        "attachments": [{
                            "media_content_id": f"media-source://media_source/{media_key}/domowy_duch/ekran_tv.{rozsz}",
                            "media_content_type": str(typ or f"image/{rozsz}"),
                        }],
                    },
                    blocking=True, return_response=True,
                )
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Domowy Duch: %s nie odczytał ekranu", task, exc_info=True)
                continue
            tekst = (odp or {}).get("data")
            if tekst:
                return {"urzadzenie": skad, "co_widac": str(tekst)}
        return {"wynik": "zdjęcie ekranu mam, ale żaden mózg nie umiał go teraz opisać"}


_TOOLS = (Szukaj, Czytaj, Zapisz, Cofnij, Diagnoza, Logi, Napraw, CoSieDzialo, CoWiedziec, EkranTv)


def _oslon(cls: type[llm.Tool]) -> None:
    """Każde narzędzie: błąd nigdy nie wychodzi surowy, wynik jako ToolResult (HA 2027.11+)."""
    surowe = cls.async_call

    async def async_call(self, hass, tool_input, llm_context):
        try:
            wynik = await surowe(self, hass, tool_input, llm_context)
            blad = False
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Domowy Duch: narzędzie %s nie zadziałało", cls.name, exc_info=True)
            wynik = {"blad": f"{type(err).__name__}: {err}",
                     "wskazowka": "powiedz po ludzku, że tej jednej rzeczy teraz nie sprawdzisz; nie podawaj treści błędu"}
            blad = True
        tool_result = getattr(llm, "ToolResult", None)
        if tool_result is not None and isinstance(wynik, dict):
            try:
                return tool_result(data=wynik, error=blad)
            except TypeError:
                return tool_result(data=wynik)
        return wynik

    cls.async_call = async_call


for _cls in _TOOLS:
    _oslon(_cls)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Rejestruje „ręce” raz na cały HA."""
    if hass.data.get(f"{DOMAIN}_rece"):
        return

    class Rece(llm.API):
        async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
            return llm.APIInstance(
                api=self,
                api_prompt=API_PROMPT,
                llm_context=llm_context,
                tools=[Szukaj(), Czytaj(), Zapisz(), Cofnij(), Diagnoza(), Logi(), Napraw(), CoSieDzialo(), CoWiedziec(), EkranTv()],
            )

    try:
        hass.data[f"{DOMAIN}_rece"] = llm.async_register_api(hass, Rece(hass=hass, id=API_ID, name=API_NAME))
    except Exception:  # noqa: BLE001 – np. już zarejestrowane
        _LOGGER.debug("Ręce Domowego Ducha już zarejestrowane", exc_info=True)


@callback
def async_unregister(hass: HomeAssistant) -> None:
    if unreg := hass.data.pop(f"{DOMAIN}_rece", None):
        unreg()


def nowe_id() -> str:
    return uuid.uuid4().hex[:12]

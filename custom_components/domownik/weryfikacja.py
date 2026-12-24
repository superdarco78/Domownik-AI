"""✔️ Czy naprawdę zadziałało – Duch sprawdza po sobie, zamiast wierzyć na słowo.

Gdy Duch w rozmowie coś włączy, wyłączy, otworzy albo zamknie, po kilku
sekundach patrzy na stan urządzenia. Nie zmieniło się → ponawia raz.
Dalej nic → mówi uczciwie (powiadomienie), że ten sprzęt nie reaguje.
Tylko rzeczy odwracalne; zamków, alarmu i bramy nigdy nie ponawia.
Pomysł „did it work?”: projekt Sentient (MIT); wykonanie własne.
"""

from __future__ import annotations

import asyncio
import logging

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, HomeAssistant, callback

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
CZEKAJ_S = 4
# domena → usługa → oczekiwane stany
OCZEKIWANE = {
    "light": {"turn_on": {"on"}, "turn_off": {"off"}},
    "switch": {"turn_on": {"on"}, "turn_off": {"off"}},
    "fan": {"turn_on": {"on"}, "turn_off": {"off"}},
    "input_boolean": {"turn_on": {"on"}, "turn_off": {"off"}},
    "media_player": {"turn_on": {"on", "playing", "idle", "paused", "standby"}, "turn_off": {"off", "standby"}},
    "cover": {"open_cover": {"open", "opening"}, "close_cover": {"closed", "closing"}},
    "humidifier": {"turn_on": {"on"}, "turn_off": {"off"}},
}
NIEDOSTEPNE = {"unavailable", "unknown"}


def do_sprawdzenia(domena: str, usluga: str, encje) -> list[tuple[str, set[str]]]:
    oczek = OCZEKIWANE.get(domena, {}).get(usluga)
    if not oczek or not encje:
        return []
    if isinstance(encje, str):
        encje = [e.strip() for e in encje.split(",")]
    return [(e, oczek) for e in encje if isinstance(e, str) and e.startswith(f"{domena}.")]


def zle(hass: HomeAssistant, lista: list[tuple[str, set[str]]]) -> list[tuple[str, str]]:
    out = []
    for eid, oczek in lista:
        s = hass.states.get(eid)
        if s is None:
            continue
        if s.state in NIEDOSTEPNE or s.state not in oczek:
            out.append((eid, s.state))
    return out


def _nazwa(hass, eid: str) -> str:
    s = hass.states.get(eid)
    return (s.attributes.get("friendly_name") if s else None) or eid


@callback
def async_start(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_weryf_unsub"):
        return

    async def _sprawdz(domena: str, usluga: str, lista) -> None:
        await asyncio.sleep(CZEKAJ_S)
        nie = zle(hass, lista)
        if not nie:
            return
        ponow = [e for e, st in nie if st not in NIEDOSTEPNE]
        if ponow:
            try:
                await hass.services.async_call(domena, usluga, {"entity_id": ponow}, blocking=True, context=Context())
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(CZEKAJ_S)
            nie = zle(hass, lista)
        if not nie:
            _LOGGER.debug("Weryfikacja: zadziałało dopiero za drugim razem: %s", ponow)
            return
        from .rece import _engine, _store  # noqa: PLC0415

        nazwy = ", ".join(_nazwa(hass, e) for e, _ in nie)
        niedost = all(st in NIEDOSTEPNE for _, st in nie)
        tekst = (f"{nazwy} jest niedostępne, więc polecenie do niego nie doszło."
                 if niedost else f"Sprawdziłem po sobie: {nazwy} nie reaguje, choć próbowałem dwa razy.")
        dz = _store(hass).setdefault("nie_zadzialalo", [])
        dz.append({"encje": [e for e, _ in nie], "usluga": f"{domena}.{usluga}"})
        del dz[:-20]
        if eng := _engine(hass):
            if eng.options.get("weryfikacja", True):
                await eng.deliver(tekst, tag="weryfikacja", speak=False)

    @callback
    def _zdarzenie(event) -> None:
        ids = hass.data.get(f"{DOMAIN}_konteksty") or set()
        if not ids or event.context.id not in ids:
            return
        d = event.data
        sd = d.get("service_data") or {}
        # 24.12: AI włącza telewizor bez prądu (niedostępny) – to nic nie da; Duch sam „naciska” zestaw
        if d.get("domain") == "media_player" and d.get("service") == "turn_on":
            from . import zestaw  # noqa: PLC0415

            for e in ([sd.get("entity_id")] if isinstance(sd.get("entity_id"), str) else sd.get("entity_id") or []):
                st_ = hass.states.get(e)
                if st_ and st_.state == "unavailable" and (znal := zestaw.znajdz_przycisk(hass, e)):
                    hass.async_create_task(zestaw.nacisnij(hass, znal[0], event.context))
        lista = do_sprawdzenia(d.get("domain", ""), d.get("service", ""), sd.get("entity_id"))
        if lista:
            hass.async_create_task(_sprawdz(d["domain"], d["service"], lista))

    hass.data[f"{DOMAIN}_weryf_unsub"] = hass.bus.async_listen(EVENT_CALL_SERVICE, _zdarzenie)


@callback
def async_stop(hass: HomeAssistant) -> None:
    if u := hass.data.pop(f"{DOMAIN}_weryf_unsub", None):
        u()

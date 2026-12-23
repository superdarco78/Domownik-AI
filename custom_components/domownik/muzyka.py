"""Muzyka przez Music Assistant: „dawaj kolędy w kuchni”, „puść coś na luzie”, „ścisz/stop”."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.helpers import entity_registry as er, llm
from homeassistant.helpers import device_registry as dr

_TYP = ["track", "artist", "album", "playlist", "radio"]


def gracze(hass) -> list[tuple[str, str, str | None]]:
    """(entity_id, nazwa, area_id) odtwarzaczy Music Assistant."""
    ent, dev = er.async_get(hass), dr.async_get(hass)
    out = []
    for e in ent.entities.values():
        if e.platform != "music_assistant" or e.domain != "media_player" or e.disabled_by:
            continue
        area = e.area_id or (dev.async_get(e.device_id).area_id if e.device_id and dev.async_get(e.device_id) else None)
        st = hass.states.get(e.entity_id)
        out.append((e.entity_id, st.name if st else e.entity_id, area))
    return out


def wybierz(hass, gdzie: str | None) -> str | None:
    g = gracze(hass)
    if not g:
        return None
    if gdzie:
        from .temperatura import _bez_ogonkow, znajdz_pokoj  # noqa: PLC0415

        if area := znajdz_pokoj(hass, gdzie):
            for eid, _, a in g:
                if a == area.id:
                    return eid
        k = _bez_ogonkow(gdzie)[:5]
        for eid, n, _ in g:
            if k and k in _bez_ogonkow(n):
                return eid
    grajace = [eid for eid, _, _ in g if (s := hass.states.get(eid)) and s.state == "playing"]
    return grajace[0] if grajace else g[0][0]


class Muzyka(llm.Tool):
    name = "duch_muzyka"
    description = (
        "Muzyka przez Music Assistant. Puść: co (wykonawca, utwór, gatunek, nastrój np. 'kolędy', 'spokojny jazz'), "
        "gdzie (pokój albo głośnik, opcjonalnie), typ (track/artist/album/playlist/radio). "
        "Albo akcja: stop / pauza / dalej / ciszej / glosniej."
    )
    parameters = vol.Schema({
        vol.Optional("co"): str, vol.Optional("gdzie"): str, vol.Optional("typ"): vol.In(_TYP),
        vol.Optional("akcja"): vol.In(["graj", "stop", "pauza", "dalej", "ciszej", "glosniej"]),
    })

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        if "music_assistant" not in hass.services.async_services():
            return {"nie_wyszlo": "brak Music Assistant w HA"}
        eid = wybierz(hass, a.get("gdzie"))
        if not eid:
            return {"nie_wyszlo": "nie widzę żadnego głośnika Music Assistant"}
        akcja = a.get("akcja") or "graj"
        mp = {"stop": "media_stop", "pauza": "media_pause", "dalej": "media_next_track",
              "ciszej": "volume_down", "glosniej": "volume_up"}
        if akcja in mp:
            await hass.services.async_call("media_player", mp[akcja], {"entity_id": eid}, blocking=True)
            return {"zrobione": akcja, "glosnik": hass.states.get(eid).name}
        co = (a.get("co") or "").strip()
        if not co:
            return {"potrzebne": "co puścić"}
        dane = {"entity_id": eid, "media_id": co, "enqueue": "replace"}
        if a.get("typ"):
            dane["media_type"] = a["typ"]
        elif not any(w in co.lower() for w in (" - ", " – ")):
            dane["media_type"] = "playlist" if any(w in co.lower() for w in ("kolęd", "jazz", "relaks", "spokojn", "na luzie", "do sprzątania", "impreza")) else "track"
        try:
            await hass.services.async_call("music_assistant", "play_media", dane, blocking=True)
        except Exception as err:  # noqa: BLE001
            if dane.get("media_type") == "playlist":  # nie ma playlisty – spróbuj jako utwór/wyszukiwanie
                dane["media_type"] = "track"
                await hass.services.async_call("music_assistant", "play_media", dane, blocking=True)
            else:
                return {"nie_wyszlo": str(err)[:150]}
        return {"gra": co, "glosnik": hass.states.get(eid).name, "jak_mowic": "potwierdź krótko, bez nazwy głośnika, chyba że pytał"}


NARZEDZIA = (Muzyka,)

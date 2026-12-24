"""0.14: co dom wie."""
import custom_components.domownik.dom_wie as dw


def test_pytanie():
    assert dw.PYTANIE.search("Co powinienem wiedzieć?")
    assert dw.PYTANIE.search("Jest coś, co powinienem wiedzieć")
    assert not dw.PYTANIE.search("Zapal lampkę")


async def test_wazne_teraz_puste(hass):
    assert dw.wazne_teraz(hass) == "Nic ważnego. W domu spokój."


async def test_paczki_i_smieci(hass):
    hass.states.async_set("sensor.inpost_paczki_do_odbioru", "2", {"friendly_name": "Paczki do odbioru"})
    hass.states.async_set("sensor.inpost_air_pm_10", "30")
    hass.states.async_set("sensor.odpady_plastik", "1", {"friendly_name": "Plastik"})
    assert dw.paczki(hass) and "air" not in dw.paczki(hass)[0].lower()
    assert dw.smieci_jutro(hass)
    assert "paczk" in dw.wazne_teraz(hass).lower()

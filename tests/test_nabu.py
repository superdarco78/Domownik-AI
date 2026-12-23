"""Nabu jako ciało Ducha: poziom na pierścieniu po akcji, alarmy."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.domownik import nabu


def _h(stany):
    h = MagicMock()
    h.states.get.side_effect = lambda e: stany.get(e)
    return h


def test_poziom_swiatlo_i_glosnosc():
    h = _h({"light.a": SimpleNamespace(state="on", attributes={"brightness": 128})})
    assert nabu.poziom_po_akcji(h, "light", "turn_on", {"entity_id": "light.a", "brightness_pct": 40}) == 40
    assert nabu.poziom_po_akcji(h, "light", "turn_on", {"entity_id": "light.a"}) == 50
    assert nabu.poziom_po_akcji(h, "light", "turn_off", {"entity_id": "light.a"}) == 0
    assert nabu.poziom_po_akcji(h, "media_player", "volume_set", {"entity_id": "m", "volume_level": 0.3}) == 30
    assert nabu.poziom_po_akcji(h, "climate", "set_temperature", {"entity_id": "c", "temperature": 20}) == 50
    assert nabu.poziom_po_akcji(h, "cover", "close_cover", {"entity_id": "cover.x"}) == 0
    assert nabu.poziom_po_akcji(h, "switch", "turn_on", {"entity_id": "switch.x"}) is None


def test_kolory_jak_na_stronie():
    assert nabu.KOLOR["light"] == (255, 190, 70)
    assert nabu.KOLOR["climate"] == (255, 70, 40)
    assert nabu.KOLOR["media_player"] == (60, 140, 255)


def test_alarmowe():
    h = _h({"binary_sensor.dym": SimpleNamespace(state="on", attributes={"device_class": "smoke"}),
            "binary_sensor.drzwi": SimpleNamespace(state="on", attributes={"device_class": "door"})})
    assert nabu.czy_alarmowe(h, "binary_sensor.dym", "on")
    assert not nabu.czy_alarmowe(h, "binary_sensor.drzwi", "on")
    assert not nabu.czy_alarmowe(h, "binary_sensor.dym", "off")
    assert nabu.czy_alarmowe(h, "alarm_control_panel.dom", "triggered")


def test_pasek_w_telefonie_i_glos_go_nie_czyta():
    assert nabu.pasek("light", 80) == "💡 ▰▰▰▰▰▰▰▰▱▱ 80%"
    assert nabu.pasek("climate", 70) == "🔥 ▰▰▰▰▰▰▰▱▱▱ 22,0 °C"
    assert nabu.bez_paska("Jaśniej.\n💡 ▰▰▰▰▰▰▰▰▱▱ 80%") == "Jaśniej."
    assert nabu.poziom_po_akcji(_h({}), "light", "turn_on", {"entity_id": "light.a", "brightness_pct": "40.0"}) == 40


def test_ostrzezenie_pogodowe():
    f = lambda **k: {"datetime": "2026-12-23T22:00:00+01:00", **k}  # noqa: E731
    assert nabu.ostrzezenie([f(condition="cloudy", temperature=3)]) is None
    assert nabu.ostrzezenie([f(condition="lightning")]) == "burza około 22:00"
    assert nabu.ostrzezenie([f(condition="rainy", wind_speed=65)]) == "wichura około 22:00"
    assert nabu.ostrzezenie([f(condition="rainy", temperature=-1, precipitation=0.4)]) == "gołoledź około 22:00"

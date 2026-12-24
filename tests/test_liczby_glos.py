"""Liczby słownie dla głosu."""

import importlib.util
import pathlib

_p = pathlib.Path(__file__).parents[1] / "custom_components" / "domownik" / "liczby.py"
_s = importlib.util.spec_from_file_location("liczby_glos", _p)
liczby = importlib.util.module_from_spec(_s)
_s.loader.exec_module(liczby)


def test_stopnie_odmiana():
    assert liczby.dla_glosu("3 stopni") == "trzy stopnie"
    assert liczby.dla_glosu("21 stopni") == "dwadzieścia jeden stopni"
    assert liczby.dla_glosu("1 stopień") == "jeden stopień"
    assert liczby.dla_glosu("-2°C") == "minus dwa stopnie"
    assert liczby.dla_glosu("4,5 stopnia") == "cztery i pół stopnia"
    assert liczby.dla_glosu("3,4 stopnia") == "trzy przecinek cztery stopnia"


def test_procent_i_ulamek():
    assert liczby.dla_glosu("45%") == "czterdzieści pięć procent"
    assert liczby.dla_glosu("jutro 5,5.") == "jutro pięć i pół."
    assert liczby.dla_glosu("bez liczb") == "bez liczb"

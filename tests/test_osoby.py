from types import SimpleNamespace
from unittest.mock import patch

from custom_components.domownik import osoby


def test_zgadnij_po_stylu():
    h = SimpleNamespace(data={})
    store = {}
    with patch("custom_components.domownik.rece._store", lambda x: store):
        for _ in range(20):
            osoby.ucz(h, "Darek", "słuchaj zapal no światło w salonie stary")
            osoby.ucz(h, "Kuba", "ej włącz mi bajkę na telewizorze w pokoju")
        assert osoby.zgadnij(h, "słuchaj zapal no światło stary")[0] == "Darek"
        assert osoby.zgadnij(h, "ej włącz bajkę na telewizorze")[0] == "Kuba"

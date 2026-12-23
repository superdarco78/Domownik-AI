from custom_components.domownik import zagadaj
from custom_components.domownik.conversation import bez_powtorek, co_zrobione


class _S:
    def __init__(self, d):
        self.d = d

    def get(self, e):
        return self.d.get(e)


class _St:
    def __init__(self, name):
        self.name = name


class _H:
    def __init__(self):
        self.data = {}
        self.states = _S({"light.kuchnia": _St("Lampa w kuchni"), "cover.salon": _St("Rolety salon")})


def test_uczy_sie_z_reakcji():
    st = {}
    assert zagadaj.limit_dzienny(st, 19) == 1
    for _ in range(4):
        zagadaj.ucz(st, 19, "odpowiedz")
    assert zagadaj.limit_dzienny(st, 19) >= 2
    for _ in range(4):
        zagadaj.ucz(st, 19, "nie_teraz")
    assert zagadaj.limit_dzienny(st, 19) == 0


def test_bez_powtorek():
    h = _H()
    assert bez_powtorek(h, "Jasne! Zgasiłem.") == "Jasne! Zgasiłem."
    assert bez_powtorek(h, "Jasne! Już leci muzyka.") == "Już leci muzyka."
    assert bez_powtorek(h, "Dwadzieścia jeden stopni.") == "Dwadzieścia jeden stopni."


def test_co_zrobione():
    h = _H()
    t = co_zrobione(h, [{"usluga": "light.turn_off", "encja": "['light.kuchnia']"},
                        {"usluga": "cover.close_cover", "encja": "cover.salon"},
                        {"usluga": "notify.mobile_app_darek", "encja": ""}])
    assert t == "✓ wyłączone: Lampa w kuchni · ✓ zamknięte: Rolety salon"

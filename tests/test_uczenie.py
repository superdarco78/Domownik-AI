from custom_components.domownik import uczenie


class _H:
    def __init__(self):
        self.data = {}


def test_pary_i_statystyka():
    h = _H()
    uczenie.zapisz_pare(h, "zapal światło w kuchni", "szybka", "ok")
    uczenie.zapisz_pare(h, "zrób klimat do filmu", "ai", "ok", [{"narzedzie": "duch_wykonaj", "args": {"x": 1}}],
                        [{"usluga": "light.turn_on", "encja": "light.salon", "dane": {}}], "Już")
    uczenie.zapisz_pare(h, "nie ta lampa", "ai", "ok")
    uczenie.zapisz_pare(h, "zrób klimat do filmu", "ai", "niezrozumiane")
    uczenie.zapisz_pare(h, "bla bla", "telewizor", "ok")
    p = uczenie._dane(h)["pary"]
    assert len(p) == 4 and p[1]["ocena"] == "zle" and p[1]["uslugi"][0]["u"] == "light.turn_on"
    s = uczenie.statystyka(h)
    assert s["bez_ai"] == 1 and s["przez_ai"] == 3 and s["najczestsze_z_ai"][0] == ("zrób klimat do filmu", 2)

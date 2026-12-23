"""Mowa przed akcją: zdania w czasie teraźniejszym, bez powtórek."""

from custom_components.domownik import zapowiedz


class _H:
    def __init__(self):
        self.data = {}


def test_zdanie_rozne_i_po_polsku():
    h = _H()
    zd = [zapowiedz.zdanie(h, "zgaś światło w salonie") for _ in range(8)]
    assert all(zd)
    assert len(set(zd)) == 8
    assert zapowiedz.zdanie(h, "Włącz światło w kuchni.")
    assert zapowiedz.zdanie(h, "jaka jest pogoda") is None


def test_start_glosu_bez_glosnika_od_razu():
    import asyncio

    class S:
        def get(self, _):
            return None

    class H2(_H):
        states = S()

    asyncio.run(zapowiedz._na_start_glosu(H2(), "assist_satellite.x", 1.8))
    asyncio.run(zapowiedz._na_start_glosu(H2(), None, 1.8))

"""Odcisk głosu: lekki, sam się uczy z konta, rozróżnia osoby i głos dziecka."""
import numpy as np

from custom_components.domownik import glos


def _mowa(f0, formanty, ziarno, sek=3.0):
    rng = np.random.default_rng(ziarno)
    t = np.arange(int(16000 * sek)) / 16000
    f = f0 * (1 + 0.03 * np.sin(2 * np.pi * 3 * t))
    faza = 2 * np.pi * np.cumsum(f) / 16000
    x = sum(np.sin(k * faza) / k * sum(np.exp(-((k * f0 - F) / 180) ** 2) for F in formanty) for k in range(1, 40))
    obw = (np.sin(2 * np.pi * 4 * t) > -0.3).astype(float)
    x = x * obw + rng.normal(0, 0.01, len(t))
    x = x / np.abs(x).max() * 0.5
    return (x * 32767).astype("<i2").tobytes()


def test_odcisk_i_rozpoznanie():
    prof = {}
    for i in range(6):
        glos.ucz(prof, "Darek", glos.odcisk(_mowa(115 + i, (600, 1100, 2500), i)))
        glos.ucz(prof, "Kuba", glos.odcisk(_mowa(290 + i, (900, 1900, 3200), 50 + i)))
    w = glos.odcisk(_mowa(118, (600, 1100, 2500), 99))
    assert glos.kto(prof, w)[0] == "Darek"
    assert not glos.dziecko(w)
    k = glos.odcisk(_mowa(295, (900, 1900, 3200), 98))
    assert glos.kto(prof, k)[0] == "Kuba"
    assert glos.dziecko(k)
    # Kuba z telefonu taty nie psuje profilu taty
    assert not glos.pasuje(prof, "Darek", k)


def test_za_krotko_i_brak_profili():
    assert glos.odcisk(b"\x00\x00" * 8000) is None
    assert glos.kto({}, [0.0] * 25) is None


class _H:
    def __init__(self):
        self.data = {}


def test_sam_uczy_sie_bez_konta(monkeypatch):
    h = _H()
    prof = {}
    monkeypatch.setattr(glos, "_profile", lambda hass: prof)
    for i in range(6):
        glos.ucz(prof, "Darek", glos.odcisk(_mowa(115 + i, (600, 1100, 2500), i)))
    # nieznany głos z Nabu: 3 razy → Duch chce zapytać
    wynik = None
    for i in range(3):
        glos.zapamietaj_ostatni(h, glos.odcisk(_mowa(290 + i, (900, 1900, 3200), 70 + i)))
        wynik = glos.przy_rozmowie(h, None)
    assert wynik["zapytaj"] and wynik["kto"] is None
    glos.oznacz_pytanie(h)
    assert glos.czeka_na_imie(h)
    glos.zapamietaj_ostatni(h, glos.odcisk(_mowa(292, (900, 1900, 3200), 80)))
    glos.przy_rozmowie(h, None)
    assert glos.nazwij(h, "Kuba")
    assert "Kuba" in prof and not any(k.startswith("?") for k in prof)
    for i in range(3):
        glos.ucz(prof, "Kuba", glos.odcisk(_mowa(288 + i, (900, 1900, 3200), 90 + i)))
    glos.zapamietaj_ostatni(h, glos.odcisk(_mowa(291, (900, 1900, 3200), 99)))
    assert glos.przy_rozmowie(h, None)["kto"] == "Kuba"
    assert not glos.to_imie("dobra") and glos.to_imie("Kuba")

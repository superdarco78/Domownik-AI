"""🎙️ Odcisk głosu – Duch poznaje domowników po barwie głosu, lekko i lokalnie.

Bez modelu AI i bez ciągłego słuchania: liczy tylko z tej krótkiej wypowiedzi,
która i tak przechodzi przez Ucho Ducha (kilka sekund, kilka milisekund pracy
procesora). Odcisk = średnia barwa (MFCC) + wysokość głosu.

Uczy się sam: gdy wiadomo, kto mówi (konto w aplikacji HA), dopisuje próbkę
do profilu tej osoby. Potem rozpozna ją też wtedy, gdy mówi z cudzego telefonu
albo przez wspólny głośnik. To tylko przypuszczenie – nigdy nie otwiera zamków.
Pomysł rozpoznawania mówcy: projekty typu Speaker ID (Wyoming); wykonanie własne.
"""

from __future__ import annotations

import math
import time

SR = 16000
_RAMKA = 400  # 25 ms
_KROK = 160  # 10 ms
_NFFT = 512
_PASMA = 26
_MFCC = 13
MAX_BAJTOW = SR * 2 * 6  # do 6 s mowy
_KLUCZ = "domownik_glos_ostatni"
_MIN_PROBEK = 5
_np = None
_FILTRY = None


def _numpy():
    global _np  # noqa: PLW0603
    if _np is None:
        import numpy  # noqa: PLC0415

        _np = numpy
    return _np


def _filtry():
    global _FILTRY  # noqa: PLW0603
    if _FILTRY is None:
        np = _numpy()
        mel = lambda f: 2595 * np.log10(1 + f / 700)  # noqa: E731
        imel = lambda m: 700 * (10 ** (m / 2595) - 1)  # noqa: E731
        pkt = imel(np.linspace(mel(60), mel(7600), _PASMA + 2))
        bin_ = np.floor((_NFFT + 1) * pkt / SR).astype(int)
        f = np.zeros((_PASMA, _NFFT // 2 + 1))
        for i in range(1, _PASMA + 1):
            a, b, c = bin_[i - 1], bin_[i], bin_[i + 1]
            for k in range(a, b):
                f[i - 1, k] = (k - a) / max(b - a, 1)
            for k in range(b, c):
                f[i - 1, k] = (c - k) / max(c - b, 1)
        n = np.arange(_PASMA)
        dct = np.cos(np.pi / _PASMA * (n + 0.5)[None, :] * np.arange(_MFCC)[:, None])
        _FILTRY = (f, dct)
    return _FILTRY


def odcisk(pcm: bytes) -> list[float] | None:
    """Wektor cech z surowego PCM 16 kHz/16 bit mono albo None (za mało mowy)."""
    np = _numpy()
    x = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    if len(x) < SR:
        return None
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])
    n = 1 + (len(x) - _RAMKA) // _KROK
    idx = np.arange(_RAMKA)[None, :] + _KROK * np.arange(n)[:, None]
    ramki = x[idx] * np.hamming(_RAMKA)
    energia = (ramki**2).mean(axis=1)
    prog = max(np.percentile(energia, 60), 1e-7)
    mowa = ramki[energia >= prog]
    if len(mowa) < 40:
        return None
    widmo = np.abs(np.fft.rfft(mowa, _NFFT)) ** 2
    f, dct = _filtry()
    logmel = np.log(widmo @ f.T + 1e-10)
    mfcc = logmel @ dct.T
    # wysokość głosu: autokorelacja na głośnych ramkach (60–400 Hz)
    tony = []
    for r in mowa[:: max(1, len(mowa) // 60)]:
        ac = np.correlate(r, r, "full")[_RAMKA - 1 :]
        lo, hi = SR // 400, SR // 60
        if ac[0] <= 0:
            continue
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] / ac[0] > 0.35:
            tony.append(SR / k)
    ton = float(np.median(tony)) if tony else 0.0
    wek = list(map(float, mfcc[:, 1:].mean(axis=0))) + list(map(float, mfcc[:, 1:].std(axis=0)))
    return wek + [math.log(ton) * 4 if ton else 0.0]


def _odl(a: list[float], b: list[float], s: list[float]) -> float:
    return math.sqrt(sum(((x - y) / max(z, 0.5)) ** 2 for x, y, z in zip(a, b, s)) / len(a))


def _profile(hass) -> dict:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("glos_osob", {})


def zapamietaj_ostatni(hass, wek: list[float] | None) -> None:
    hass.data[_KLUCZ] = (time.monotonic(), wek) if wek else None


def ostatni(hass, swiezy_s: float = 30) -> list[float] | None:
    o = hass.data.get(_KLUCZ)
    if not o or time.monotonic() - o[0] > swiezy_s:
        return None
    return o[1]


def ucz(prof: dict, osoba: str, wek: list[float]) -> None:
    """Średnia i rozrzut na bieżąco; po 200 próbkach starsze ważą coraz mniej."""
    p = prof.get(osoba)
    if not p or len(p.get("sr", [])) != len(wek):
        p = prof[osoba] = {"n": 0, "sr": list(wek), "war": [1.0] * len(wek)}
    n = min(p["n"], 199) + 1
    a = 1 / n
    for i, v in enumerate(wek):
        d = v - p["sr"][i]
        p["sr"][i] += a * d
        p["war"][i] = (1 - a) * (p["war"][i] + a * d * d) if n > 1 else 1.0
    p["n"] = p["n"] + 1


def _rozrzut(p: dict) -> list[float]:
    return [math.sqrt(max(w, 1e-6)) for w in p["war"]]


def kto(prof: dict, wek: list[float]) -> tuple[str, float] | None:
    """(osoba, pewność 0–1) gdy ≥2 osoby mają po ≥5 próbek, inaczej None."""
    gotowe = {k: v for k, v in prof.items() if v.get("n", 0) >= _MIN_PROBEK}
    if len(gotowe) < 2:
        return None
    wyn = sorted((_odl(wek, p["sr"], _rozrzut(p)), o) for o, p in gotowe.items())
    (d1, o1), (d2, _) = wyn[0], wyn[1]
    if d1 > 2.5:
        return None
    pewnosc = max(0.0, min(1.0, (d2 - d1) / max(d2, 1e-6) * 2))
    return (o1, pewnosc) if pewnosc >= 0.4 else None


def pasuje(prof: dict, osoba: str, wek: list[float]) -> bool:
    """Czy próbka pasuje do profilu osoby (chroni profil, gdy ktoś mówi z cudzego telefonu)."""
    p = prof.get(osoba)
    if not p or p.get("n", 0) < _MIN_PROBEK:
        return True
    r = kto(prof, wek)
    return r is None or r[0] == osoba or r[1] < 0.6


def dziecko(wek: list[float]) -> bool:
    """Wysoki głos (≥ ~250 Hz) – prawdopodobnie dziecko."""
    t = wek[-1] / 4 if wek and wek[-1] else 0
    return bool(t) and math.exp(t) >= 250


def przy_rozmowie(hass, osoba_z_konta: str | None) -> tuple[str | None, bool]:
    """Uczy się z konta i zwraca (kto po głosie, czy dziecko) dla bieżącej wypowiedzi."""
    wek = ostatni(hass)
    if not wek:
        return None, False
    hass.data[_KLUCZ] = None  # jedna próbka = jedna wypowiedź
    prof = _profile(hass)
    zgad = kto(prof, wek)
    if osoba_z_konta:
        if pasuje(prof, osoba_z_konta, wek):
            ucz(prof, osoba_z_konta, wek)
        if zgad and zgad[0] != osoba_z_konta and zgad[1] >= 0.6:
            return zgad[0], dziecko(wek)
        return None, dziecko(wek)
    return (zgad[0] if zgad else None), dziecko(wek)

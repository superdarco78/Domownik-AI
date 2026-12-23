"""Opcje z „Konfiguruj” i z encji urządzenia → stałe zdania do instrukcji Ducha.
Każda opcja coś naprawdę zmienia (tu albo w miejscu, które ją czyta)."""

from __future__ import annotations

_IMIE = {
    "rzadko": "Imię rozmówcy mów rzadko, najwyżej raz na kilka rozmów.",
    "nigdy": "Nie zwracaj się po imieniu.",
    "czesto": "Zwracaj się po imieniu, ciepło, ale nie w każdym zdaniu.",
}
_DOPYTYWANIE = {
    "nigdy": "Nie dopytuj – zgaduj najbardziej prawdopodobne znaczenie i rób.",
    "przy_watpliwosci": "Dopytaj jednym krótkim pytaniem tylko, gdy dwie rzeczy są równie możliwe.",
}
_TEMPO = {"wolniej": "Mów spokojnie, wolniej.", "szybciej": "Mów żwawo, krótko.", "normalnie": ""}


def zdania(o: dict) -> str:
    z = [_IMIE.get(o.get("imie", "rzadko"), ""), _DOPYTYWANIE.get(o.get("dopytywanie", "nigdy"), "")]
    if not o.get("wtracenia", True):
        z.append("Bez wtrąceń typu „no”, „hmm”, „słuchaj” – od razu do rzeczy.")
    if not o.get("luzna_rozmowa", True):
        z.append("Rozmawiaj głównie o domu; na inne tematy odpowiadaj bardzo krótko.")
    if o.get("powitanie_rano", True) is False:
        z.append("Nie witaj się rano sam z siebie.")
    if p := _TEMPO.get(o.get("tempo", "normalnie")):
        z.append(p)
    if o.get("zart_dnia"):
        z.append("Raz dziennie, gdy ktoś ma luz, możesz wtrącić krótki żart dnia.")
    if o.get("ciekawostki"):
        z.append("Czasem, gdy pasuje, dorzuć jedną krótką ciekawostkę.")
    if o.get("dzieci_prosciej", True):
        z.append("Do dzieci mów prościej i weselej.")
    if o.get("goscie_prywatnosc", True):
        z.append("Przy gościach (ktoś obcy, nieznany głos) nie mów o prywatnych sprawach domowników.")
    return "\n".join(f"- {x}" for x in z if x)

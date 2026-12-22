# 🏠 Domownik AI

Asystent domu do Home Assistant, który zachowuje się jak domownik: ma charakter, pamięta, sam uczy się nawyków i sam decyduje, kiedy się odezwać, a kiedy siedzieć cicho.

## Własny silnik „Dusza”
- **Budżet uwagi**: drobiazgi nie zawracają głowy, zbiera je i mówi przy okazji.
- **Cele domu** (bezpieczeństwo, komfort, oszczędność, spokój) zamiast sztywnych reguł.
- **Zaufanie, które rośnie**: sam robi tylko to, co odwracalne i zaufane; resztę proponuje. Po „tak” zaufanie rośnie.
- **Drzwi, zamki, brama, alarm**: zawsze pyta.
- **Nastrój i pora dnia** zmieniają ton (wieczorem ciszej).
- **Nawyki z testem wstecznym**: proponuje dopiero, gdy sprawdzi, że by trafiał.
- Model AI (Claude, Gemini, OpenAI, lokalny) tylko ubiera decyzję w słowa – jest wymienny.

## Instalacja
1. HACS → ⋮ → Własne repozytoria → dodaj to repo (typ: Integracja) → pobierz „Domownik AI”.
2. Uruchom ponownie Home Assistant.
3. Ustawienia → Urządzenia i usługi → Dodaj integrację → **Domownik AI** → wybierz „mózg” (agenta rozmowy, np. Claude).
4. Ustawienia → Asystenci głosowi → wybierz rozmówcę **Domownik**.

## Co widać w HA
- `sensor.domownik_pamiec` – co pamięta, **myśli silnika** (ostatnie decyzje i dlaczego), zaufanie.
- `sensor.domownik_propozycje` – nawyki do zatwierdzenia.
- Usługi: `domownik.zapamietaj`, `domownik.zapomnij`, `domownik.analizuj_nawyki`, `domownik.zagadaj`, `domownik.podsumuj_dzien`.

Licencja: CC BY-NC-SA 4.0 © superdarco78

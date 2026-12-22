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


## Nowości w 0.3.1
- Godzina liczona w kodzie i mówiona dokładnie po polsku („dziewiętnasta czterdzieści trzy”), bez pomyłek typu „wpół do”.
- Stała instrukcja dla mózgu przez całą rozmowę (koniec błędu „thinking” w Claude).

## Nowości w 0.3.0

- **Pełna wiedza o domu:** każde urządzenie z pokojem, co gra i gdzie (wykonawca, tytuł, aplikacja), kto jest w domu, alarmy czujników.
- **8 charakterów:** Kumpel, Luzak (slang), Zadziorny (ironia), Ciepły, Gawędziarz, Lokaj, Konkretny, Własny. Każdy ma osobowość Big Five i przykłady stylu (pomysł: style Alexa+ Brief/Chill/Sweet/Sassy, robot Haru).
- **Emocje PAD** (pomysł: model ALMA, robot Nadine): zdarzenia budzą emocje, nastrój wpływa na ton i wraca do bazowego.
- **Osobna pamięć każdego domownika:** rozpoznaje osobę po koncie w aplikacji HA, a na głośnikach pyta o imię („jestem Ola”) i zapamiętuje urządzenie. Sam zapisuje to, co mówisz o sobie („lubię…”, „nigdy…”).
- **Uczy się z reakcji:** przyciski 👍 Dzięki / 🔕 Nie zawracaj głowy i słowa „dzięki”, „daj spokój” zmieniają to, kiedy się odzywa (uczenie przez wzmocnienie). Bezpieczeństwo zawsze mówi.
- **Nowe zmysły:** powrót domownika, poranne przywitanie, zalanie/dym/gaz, długo otwarty garaż, koniec prania/zmywania, wilgoć, smog PM2.5, słaba bateria.
- **Zapasowy mózg:** gdy główny nie działa (np. brak środków), sam przełącza się na zapasowy; błędy mówi po polsku.
- Opcja **długości odpowiedzi** (bardzo krótko / normalnie).

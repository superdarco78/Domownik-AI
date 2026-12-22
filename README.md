# 👻 Domowy Duch

_Dawniej „Domownik AI”. Kumpel, który mieszka w Twoim Home Assistant: ma charakter, pamięta każdego domownika, sam zagaduje i uczy się Waszych zwyczajów._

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
1. HACS → ⋮ → Własne repozytoria → dodaj to repo (typ: Integracja) → pobierz „Domowy Duch”.
2. Uruchom ponownie Home Assistant.
3. Ustawienia → Urządzenia i usługi → Dodaj integrację → **Domowy Duch** → wybierz „mózg” (agenta rozmowy, np. Claude).
4. Ustawienia → Asystenci głosowi → wybierz rozmówcę **Domownik**.

## Co widać w HA
- `sensor.domownik_pamiec` – co pamięta, **myśli silnika** (ostatnie decyzje i dlaczego), zaufanie.
- `sensor.domownik_propozycje` – nawyki do zatwierdzenia.
- Usługi: `domownik.zapamietaj`, `domownik.zapomnij`, `domownik.analizuj_nawyki`, `domownik.zagadaj`, `domownik.podsumuj_dzien`.

Licencja: CC BY-NC-SA 4.0 © superdarco78


## 🎙️ Głos (u autora, 22.12)
- Mowa: ElevenLabs, model Flash v2.5 (trzyma polski przez całą wypowiedź), polski głos „Hubert” (zapasowy „Tomasz”) z Voice Library dodany do konta. Uwaga: model Multilingual v2 z głosami „światowymi” potrafi w trakcie zdania zmienić język.
- Słuch: Home Assistant Cloud (Nabu Casa) pl-PL.

## Nowości w 0.6.6
- 📅 duch_kalendarz: plan lekcji, terminy, urodziny na cały dzień (dziś, jutro, wczoraj, data, kilka dni), sam znajduje kalendarz po imieniu („Kuba” = Jakub).

## Nowości w 0.6.5
- 🧭 Mały planer: po słowach w prośbie (pralka, pogoda, lekcje, „co się działo”, „jak to zrobiłeś”, błędy, TV) Duch od razu sięga po właściwe narzędzie.
- 🦜 Nie powtarza starych „poddań się” z pamięci – nieudane odpowiedzi nie trafiają do historii.

## Nowości w 0.6.4
- 🧪 Niezawodność sposobów (pomysł z badań SPEM i ReMe): każdy zapisany sposób liczy, ile razy zadziałał i ile zawiódł; zawodne same wypadają z instrukcji, a przy przepełnieniu zeszytu odpadają najmniej pewne.
- ✅ Sprawdza po akcji: gdy nie ma pewności, zerka na stan i próbuje innej drogi, zanim powie „gotowe”.
- 🔎 Szukanie: działające encje urządzenia na górze, niedostępne na końcu (koniec z „pralka offline”, gdy jej czujniki działają).
- 😄 Mniej jak automat: nie zaczyna dwa razy tak samo, czasem swojskie powiedzonko („Pyk i gotowe”, „Jak w banku”).
- 📓 Dziennik tylko własnych działań (bez automatyzacji, które ruszyły w odpowiedzi).

## Nowości w 0.6.3
- 📓 Dziennik własnych działań: Duch wie, jaką usługą, na którą encję i z jaką treścią coś zrobił („jak to puściłeś?”).
- 🏃 Robi zamiast proponować: „mogę sprawdzić, jeśli chcesz”, „sprawdź ręcznie”, „nie odczytam” wymuszają samodzielną drugą próbę.
- 🔁 „Zapal je z powrotem” – rozumie, o co chodzi, bez dopytywania.
- 🧠 Zapamiętuje też drogi zrobione zwykłym Assist (np. ogłoszenie przez skrypt).

## Nowości w 0.6.2
- 🗣️ Mówi tylko końcową odpowiedź – bez „myślenia na głos” i relacji z narzędzi.
- 🔇 Filtr echa: gdy mikrofon złapie głos Ducha z głośnika, Duch to ignoruje zamiast odpowiadać sam sobie.
- 🧯 Żadnego „Ups, wystąpił błąd” – zawsze ludzkie zdanie.
- 📒 Nauka pilnowana kodem: udana droga sama trafia do zeszytu (z „tak” doklejonym do prośby), w nocy refleksja nad wpadkami.
- 🔎 Szukanie po słowach i zdrobnieniach (Kuba = Jakub), historia encji, odczyty bez pytania o zgodę.

## Nowości w 0.6.0 – autonauka
- 🧠 Duch sam szuka sposobu, zamiast mówić „nie da się”: przegląda usługi HA (`duch_uslugi`), pełny stan i „rodzeństwo” urządzeń (`duch_stan`), próbuje (`duch_wykonaj`), patrzy na obraz z kamery/ekranu (`duch_obejrzyj`).
- 📒 Zeszyt umiejętności: sposób, który zadziałał, zapisuje sam (`duch_naucz_sie`) i dostaje go w instrukcji przy każdej rozmowie. Ślepe uliczki też zapisuje.
- 🗺️ Mapa możliwości domu w każdej rozmowie: telefony, ekrany, kamery, głośniki, mózgi do zdjęć.
- 🔁 Gdy mimo to odpowie „nie da się”, nakładka sama każe mu spróbować jeszcze raz i zapisuje wpadkę.
- 🔒 Zamki, alarm, brama, system – nadal tylko po „tak”.

## Nowości w 0.5.0
- 👁️ Oko na telewizor: „co dokładnie leci?” – Duch robi zrzut ekranu z przystawki Android (ADB) i czyta z niego tytuł, kanał, aplikację.
- 👻 Własna ikona (duszek w domku) w folderze brand/.
- 🛠️ Naprawione czytanie logów (nazwy typu custom_components.x).

## Nowości w 0.4.4
- 🛠️ „Znajdź błędy” i diagnoza znów działają (wyniki narzędzi w nowym formacie HA, ToolResult).
- 🧯 Błąd narzędzia nigdy nie wychodzi surowy – Duch mówi po ludzku, a szczegół idzie do logu.

## Nowości w 0.4.0 – „ręce” i strażnik
- **Ręce**: na Twoje słowo tworzy i poprawia automatyzacje, skrypty i sceny (zapis tam, gdzie edytor w Ustawieniach HA). Zawsze najpierw mówi plan, a zapisuje dopiero po Twoim „tak” – pilnuje tego kod, nie tylko polecenie dla AI. „Cofnij” przywraca poprzednią wersję.
- **Naprawy**: „znajdź błędy” – czyta dziennik HA, łączy objawy w sytuacje (np. padnięta integracja = wszystkie jej urządzenia niedostępne) i proponuje przeładowanie integracji (po „tak”).
- **Strażnik**: co 30 min sam patrzy w logi i stan integracji; gdy coś się powtarza albo padło, raz dziennie daje znać na telefon.
- **„Co powinienem wiedzieć?”** i **„co się działo, jak mnie nie było?”**.
- **Alarmy czujników** (dym, gaz, zalanie) przebijają ciszę nocną i powtarzają się co 15 min, dopóki trwają.
- Jak włączyć ręce: w ustawieniach mózgu (Claude/Gemini/ChatGPT) zaznacz „👻 Domowy Duch – ręce” obok „Assist”.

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

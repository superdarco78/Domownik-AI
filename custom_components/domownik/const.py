"""Stałe integracji Domownik AI."""

from __future__ import annotations

DOMAIN = "domownik"
VERSION = "0.6.6"

CONF_AGENT = "agent"
CONF_NAME = "name"
CONF_PERSONA = "persona"
CONF_PERSONA_CUSTOM = "persona_custom"
CONF_HUMOR = "humor"
CONF_NOTIFY = "notify_service"
CONF_TTS = "tts_entity"
CONF_SPEAKER = "media_player"
CONF_PROACTIVE = "proactive"
CONF_AUTONOMY = "autonomy"
CONF_QUIET_START = "quiet_start"
CONF_QUIET_END = "quiet_end"

PERSONA_KUMPEL = "kumpel"
PERSONA_LOKAJ = "lokaj"
PERSONA_KONKRET = "konkretny"
PERSONA_WLASNY = "wlasny"
PERSONA_CIEPLY = "cieply"
PERSONA_ZADZIORNY = "zadziorny"
PERSONA_LUZAK = "luzak"
PERSONA_GAWEDZIARZ = "gawedziarz"
PERSONAS = [
    PERSONA_KUMPEL, PERSONA_LUZAK, PERSONA_ZADZIORNY, PERSONA_CIEPLY,
    PERSONA_GAWEDZIARZ, PERSONA_LOKAJ, PERSONA_KONKRET, PERSONA_WLASNY,
]
LENGTHS = ["krotko", "normalnie"]

HUMOR_LEVELS = ["brak", "troche", "duzo"]

AUTONOMY_ASK = "tylko_proponuje"
AUTONOMY_LIGHTS = "swiatla_rolety"
AUTONOMY_LEVELS = [AUTONOMY_ASK, AUTONOMY_LIGHTS]

DEFAULTS = {
    CONF_NAME: "Duch",
    CONF_PERSONA: PERSONA_KUMPEL,
    CONF_PERSONA_CUSTOM: "",
    CONF_HUMOR: "troche",
    "length": "krotko",
    CONF_NOTIFY: "",
    CONF_TTS: "",
    CONF_SPEAKER: "",
    CONF_PROACTIVE: True,
    CONF_AUTONOMY: AUTONOMY_ASK,
    CONF_QUIET_START: "22:30:00",
    CONF_QUIET_END: "07:00:00",
    "straznik": True,
}

# Domeny, w których szukamy nawyków. Celowo mało: analiza ma być lekka.
HABIT_DOMAINS = ("light", "cover", "switch", "fan")
HABIT_DAYS = 14
HABIT_MIN_DAYS = 5
HABIT_WINDOW_MIN = 40
HABIT_MAX_ENTITIES = 150

PROACTIVE_INTERVAL_MIN = 5
PROACTIVE_COOLDOWN_H = 3

STORAGE_VERSION = 1
SIGNAL_UPDATED = f"{DOMAIN}_updated"
ACTION_PREFIX = "DOMOWNIK_"

# „Nowości w tej wersji” – po aktualizacji Duch sam pokazuje je raz w panelu powiadomień HA.
NOWOSCI = {
    "0.15.0": [
        "🧩 Silnik uporządkowany: rozumienie mowy w osobnym pliku (łatwiej poprawiać)",
        "👂 Indeks domu po brzmieniu – przekręcona nazwa („lampkę nastą”) trafia do najbliżej brzmiącego urządzenia",
        "🔁 Podpowiedź z historii: podobne polecenie, które już się udawało",
        "✂️ Dwa polecenia w jednym zdaniu („zgaś w kuchni i zapal w salonie”) bez czekania na AI",
        "↩️ „Cofnij” – odwraca ostatnią zmianę Ducha (do 10 min; nigdy zamki, brama, internet, gniazdka)",
        "⏱️ Bezpiecznik czasu: gdy mózg myśli ponad 25 s, Duch mówi to wprost zamiast milczeć",
        "🛑 Bezpiecznik pętli narzędzi i błędy, które podpowiadają właściwe urządzenie",
        "🧭 Zachowanie: czasem „może jeszcze…”, doradca jedną radą, ostrożna pamięć („chyba”), dyskrecja przy gościach, przepis krok po kroku, braki od razu na listę zakupów",
    ],
    "0.14.0": [
        "📰 „Co powinienem wiedzieć?” – w jednym zdaniu: paczki, śmieci jutro, otwarte okna, problemy, słabe baterie",
        "📦🗑️ Paczka czeka – powie raz, gdy ktoś wróci; wieczorem przypomni o jutrzejszym wywozie śmieci",
        "😴 Lepiej wie, że dom śpi (telefon na ładowarce, brak ruchu, zgaszone lampy) – wtedy szepcze i nie ogłasza",
        "📢 „Powiedz Kubie…” – gdy Kuby nie ma w domu albo dom śpi, tylko na telefon",
        "🔁 Rutyny na słowo („rób tak codziennie o 22”) trzymane w Duchu, „przestań” odwołuje",
        "🏷️ Nowe urządzenie w HA – zaproponuje polską nazwę i pokój, nada po „tak”",
        "🧑‍🏫 Korepetytor dla dzieci, ton zależny od pory, rachunki po ludzku, „u mnie” = pokój z ostatnim ruchem",
    ],
    "0.13.0": [
        "📝 Sam przepisuje pomyłki: gdy coś nie wyszło, a zaraz potem podobne zdanie zadziałało, zapamiętuje to na stałe",
        "↩️ Uczy się z cofnięć: gdy po jego akcji ktoś od razu to odwróci, następnym razem zrobi coś innego",
        "🕘 Zna zwyczaje o tej porze: samo „zgaś” wieczorem = to, co zwykle gasicie; na „czemu?” odpowiada jednym zdaniem",
        "🚶 Obchód domu: padnięte integracje sam uruchamia ponownie, a o głośniku bez sieci daje znać",
    ],
    "0.12.1": [
        "🎯 Przekręcona nazwa („Zapal w kierunku”) – zgaduje najbliższe urządzenie i robi, zamiast dopytywać",
        "🤫 Strzępki z telewizora i rozmów („No, fajnie, że”, „Czekaj, chwilę”) – nie odpowiada na nie",
        "⏰ „Która godzina i jaka temperatura?” – odpowiada na oba pytania naraz; „Ospal telewizję” = włącz",
    ],
    "0.12.0": [
        "🧠 Uczy się poleceń: co AI dobrze zrobiło 2 razy na te same słowa, potem robi sam, od razu; „nie to” = zapomina",
        "🔧 Autonaprawa: zepsute integracje zgłasza w „mam N powiadomień” i po „tak” sam próbuje je uruchomić",
        "🗣️ Zgłoszenia po ludzku („czujnik okna w kuchni”, nie nazwa z systemu); sam poprawia literówki i zlepione słowa",
    ],
    "0.11.1": [
        "🔐 Internet dzieci głosem: „zablokuj internet Kubie” od razu, „odblokuj internet Kubie na godzinę” dopiero po PIN-ie wpisanym w telefonie Darka; potem sam blokuje z powrotem",
    ],
    "0.11.0": [
        "🧠 Gdy mózg nie odpowiada (np. brak środków u dostawcy), Duch sam przechodzi na zapasowy, bez dziwnych komunikatów",
        "👂 Słuch przez chmurę Nabu Casa, a Duch dalej rozpoznaje głosy domowników",
        "🌙 Nocna nauka rusza tylko, gdy serwer ma luz",
    ],
    "0.10.9": [
        "👂 Domyśla się przekręconych słów (\u201eZapach świat\u201d = \u201ezapal światło\u201d), a gdy nie wie – dopytuje zamiast zgadywać",
        "🧠 Uczy się od razu: gdy nie dosłyszał, a Ty powtórzysz, zapamiętuje to na następny raz",
        "💡 „Za jasno / za ciemno” – sam przyciemnia albo rozjaśnia",
        "👋 „Dzięki” kończy rozmowę, nawet gdy w tle gada telewizor",
    ],
    "0.10.8": [
        "⏱️ „Ustaw budzik za minutę” od razu, bez myślenia: „Dobra, zadzwonię za minutę.”",
        "🗣️ Bez doklejek typu „załatwione” po poleceniach",
        "🔕 „Wyłącz budzik” w dalszej rozmowie nie jest już brany za szum",
        "💡 Pierścień zawsze gaśnie po pokazaniu koloru",
    ],
    "0.10.7": [
        "🗣️ Nazwy urządzeń mówi po ludzku – bez kodów modeli, [LG], „v2”, emotek i literówek z nazw encji",
    ],
    "0.10.6": [
        "🧠 Sam się uczy: gdy urządzenie nie wstaje, szuka dłużej (automatyzacja-zestaw, gniazdko zasilania) i zapamiętuje, co zadziałało",
        "🔔 Przy rozmowie mówi „mam nowe powiadomienia, przeczytać?” – słabe baterie, naprawy HA, alarmy dymu/wody; na „tak” czyta",
        "🗣️ Głos „Marek – szybki” w Głosie Ducha: mówi od razu, ale z czystą polszczyzną Ducha (liczby słowami, bez emotek i krzaczków)",
    ],
    "0.10.5": [
        "⚡ Głos rusza szybciej: pierwszy krótki kawałek (do przecinka) mówi od razu, reszta liczy się równolegle w tle",
    ],
    "0.10.4": [
        "📺 „Włącz/wyłącz telewizję” sam znajduje Twoją automatyzację zestawu i „naciska” jej przycisk jak pilot – od razu, bez AI",
        "🧩 Duch najpierw szuka automatyzacji lub skryptu, który robi całość, zamiast włączać pojedyncze urządzenie",
    ],
    "0.10.3": [
        "👂 Duch nie obniża już sam czułości Nabu – przez „Mało czuły” Nabu przestawał reagować na słowo budzenia",
    ],
    "0.10.2": [
        "💬 Rozmowa trwa po każdej odpowiedzi (też godzina, pogoda, polecenia) – bez ponownego słowa budzenia; koniec na „dzięki” albo ciszę",
        "🔢 Głos czyta liczby słowami z dobrą odmianą: „trzy stopnie”, „cztery i pół stopnia”, „dwadzieścia jeden stopni”",
    ],
    "0.10.1": [
        "📱 Telefon: tekst i głos dostają to samo gotowe zdanie naraz (bez surowego tekstu na żywo i znaczników)",
        "🗣️ Telefon słucha dalej po odpowiedzi; powtórzone „Okej Nabu” w trakcie rozmowy = „Słucham.”",
        "🐟 Domyślny głos nie wymusza wolnego Gemini – najpierw szybki Fish",
        "💡 Telefon: „Włącz światło” – światło zapala się razem z głosem „Włączam…”, nie przed nim",
    ],
    "0.10.0": [
        "🙋 Duch sam zagaduje – z wyczuciem: po powrocie do domu, w spokojny wieczór; nigdy w nocy ani przy filmie",
        "💬 Odpisz z powiadomienia: rozmowa z Duchem przez telefon poza domem, bez otwierania aplikacji",
        "📈 Uczy się, kiedy zagadywać: odpowiadasz = częściej o tej porze, cisza albo „nie teraz” = rzadziej",
        "🗣️ Rozmowa w obie strony: nawiązuje do wcześniejszych spraw, dorzuca coś od siebie, pyta – nie po każdym zdaniu",
        "✓ W telefonie pod odpowiedzią linijka, co naprawdę zrobił (głos jej nie czyta)",
        "🔁 Strażnik powtórek: nie zaczyna każdej odpowiedzi tym samym „Jasne!”",
    ],
    "0.9.9": [
        "🌧️ Zaraz deszcz, a okno otwarte – Duch ostrzega z wyprzedzeniem (prognoza co 15 minut, tylko przy otwartym oknie)",
        "🧺 Pranie czeka w bębnie – przypomina, aż ktoś otworzy pralkę (nie w nocy)",
        "⚡ Padł prąd – od razu mówi, na ile starczy UPS; i gdy prąd wraca",
        "🔋 W niedzielę jedno zdanie o słabych bateriach i czujnikach, które ucichły",
        "💨 „Wietrzyć?” – liczy wilgoć w g/m³ w pokojach i na dworze, mówi, gdzie pomoże, a gdzie osuszacz",
        "🎯 Przekręcone przez słuch słowa („w kóchni”) dopasowuje do nazw z domu – więcej poleceń bez AI",
        "🧠 Nie podmienia urządzeń: gdy czegoś nie ma, mówi wprost; złożone polecenia robi krok po kroku",
        "📊 Zeszyt do własnego silnika: każde polecenie przez AI zapisuje z oceną; w poniedziałek raport, ile zrobił sam",
        "🏆 Udany dzień 0–100: sam ocenia swój dzień, a nocą szuka sposobu na najsłabszy punkt",
        "🏷️ Narzędzia z etykietami nowego HA (tylko odczyt / zmiana / internet), egzamin 100+ poleceń na GitHubie",
    ],
    "0.9.8": [
        "📔 Pamiętnik Ducha: co noc wpis o dniu z jego komentarzem („co pisałeś w zeszłą środę?”, „rok w naszym domu”)",
        "📦 Kapsuła czasu: „przypomnij mi to za rok” – wiadomość wraca danego dnia rano",
        "🔧 Książka serwisowa domu: filtry, przeglądy, baterie – Duch sam przypomina o terminie",
        "📖 Bajka w odcinkach dla dzieci – co wieczór ciąg dalszy z tymi samymi bohaterami",
        "🧵 Wraca do niedokończonych spraw, pamięta żarty rodziny, relacja dojrzewa z czasem",
        "🗣️ Czysta polszczyzna w głosie: bez gwiazdek i emotek, skróty i jednostki czytane po polsku, słownik wymowy",
        "💡 Pomysł dnia: nocą sam szuka w internecie pomysłów pod Twój dom, rano proponuje (robi po „tak”)",
        "🛠️ Po pomyłce sam szuka w internecie, jak to zrobić, i zapisuje sposób – delikatnie, gdy serwer ma luz",
    ],
    "0.9.7": [
        "🎛️ Panel Duch → zakładka „Pokrętło Nabu”: kreator trybów – dodawaj i usuwaj urządzenia, ustaw, co mówi Nabu",
        "🗣️ Głosem: „nie ściszaj telewizora” / „ściszaj telewizor”",
        "⚙️ Konfiguruj → nowy dział „🎛️ Pokrętło i przycisk Nabu”",
    ],
    "0.9.6": [
        "🎛️ Pokrętło w każdym trybie: 2× = następny pokój (Nabu mówi nazwę), obrót = wartość z komunikatem, przytrzymanie = wł./wył.",
        "🎬 Nowy tryb „Sceny”: obrót przewija sceny i skrypty, przytrzymanie uruchamia",
        "🏠 W ustawieniach wybierasz urządzenia dla każdego trybu (wiele naraz) i listę scen",
        "🧹 Bez dubli: jedna głośność nocna (z Nabu), jedno ściszanie, ukryte zbędne listy gestów",
    ],
    "0.9.5": [
        "🔇 Gdy Nabu słucha, TV i soundbar w pokoju są wyciszone, muzyka ściszona – po odpowiedzi wraca",
        "🧑 Nowy głos: Duch od razu pyta „kto to?” i zapamiętuje; przy włączonym TV słucha tylko znanych głosów",
        "👆 Gesty przycisku z wyborem (2×, 3×, przytrzymanie): światło, skrót dnia, cisza, radio, TV, szum, lampka, znajdź telefon",
        "🎛️ Pokrętło: przytrzymaj i obróć = światło / grzanie / głośność / TV / rolety (kolor na pierścieniu)",
        "⏰ Budzik od Ducha: za każdym razem coś innego, „drzemka” / „wyłącz” bez słowa budzenia, potem plan dnia",
        "🤫 Samo słowo budzenia (np. z TV) = cisza; 3 fałszywe budzenia w godzinę → głośnik sam mniej czuły",
    ],
    "0.9.4": [
        "📺 Nie reaguje na mowę z telewizora: długi wywód bez polecenia i bez imienia Ducha, gdy gra TV, jest ignorowany",
        "✋ Komendy tylko dla Ducha (bez AI): „dziękuję”, „wystarczy”, „koniec rozmowy”, „idź spać”, „Duchu, stop” – samo „stop” i „pauza” dalej dla TV",
    ],
    "0.9.3": [
        "⚡ Mówi i robi naraz: „Gaszę światło w salonie” i światło gaśnie w trakcie zdania",
        "🎲 Za każdym razem inne słowa przy prostych poleceniach (bez powtórek ostatnich ośmiu)",
        "👂 Szybki słuch prostych poleceń: dwa słuchy naraz, proste polecenie bierze z szybszego",
        "🔗 Wspólne przełączniki (np. ciągła rozmowa) działają teraz na wszystkie Duchy, nie tylko na Claude",
        "✋ Komendy tylko dla Ducha (bez AI): „dziękuję”, „wystarczy”, „koniec rozmowy”, „idź spać”, „Duchu, stop”, „cisza, Duchu” – milknie i przestaje słuchać, nic innego nie rusza. Samo „stop” i „pauza” dalej dla TV i filmów",
        "🔇 Koniec akcji z tła: po poleceniu Duch przestaje słuchać, a 1–2 słowa z tła („Duch”, „Odsącz”) ignoruje",
    ],
    "0.9.2": [
        "⏰ Budzik z Ducha dzwoni przez budzik w samym Nabu (drzemka i wyłączenie działają też bez HA)",
        "🌙 Gdy Nabu ma własny tryb nocny, Duch nie ścisza go drugi raz",
    ],
    "0.9.1": [
        "🔊 „Nabu odpowiada na”: Nabu, głośnik w pokoju albo oba (dawny wybór głośnika z firmware)",
        "🌙 Suwak „Głośność Nabu w nocy” – Duch sam ścisza nocą i oddaje rano",
        "💬 Czujnik „Ostatnia odpowiedź” obok „Ostatnie polecenie”",
        "🧩 Firmware Ducha jako pakiet do ESPHome Device Builder (nazwa i klucz Nabu zostają)",
    ],
    "0.9.0": [
        "🔵 Nabu jako ciało Ducha: gesty przycisku zależne od sytuacji (budzik: klik = drzemka 5 min, przytrzymanie = wyłącz)",
        "🎨 Pierścień pokazuje kolor i poziom każdej zmiany, także głosem (światło żółty, grzanie czerwony, głośność niebieski, rolety zielony)",
        "📱 W telefonie pasek koloru i poziomu pod odpowiedzią",
        "❓ Propozycje jako pytania tak/nie na Nabu (nigdy zamki, brama, alarm)",
        "📢 Interkom „powiedz Kubie…”, ⏱️ odliczanie do wyjścia, ⛈️ ostrzeżenia pogodowe, 🌊 szum do spania",
        "🔉 Głośniej, gdy mówisz przez hałas; nocą każdy Nabu ciszej",
        "🔔 Dzwonek do drzwi = biały błysk, 💙 cichy znak zamiast gadania, 🚨 alarm na czerwono",
        "⚙️ Nowe przełączniki na stronie urządzenia Ducha i w Konfiguruj → Rozmowa",
    ],
}

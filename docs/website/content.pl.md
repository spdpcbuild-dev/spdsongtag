# SPDsongtag website copy — Polski

## title

Twoja muzyka.
Wreszcie uporządkowana.

## intro

Samodzielnie hostowane narzędzie do tagowania i porządkowania posiadanej biblioteki muzycznej. Rozpoznawaj albumy, poprawiaj metadane i zachowaj kontrolę nad każdą zmianą.

## nav

- Funkcje
- Galeria
- Instalacja
- Wydanie

## badge

PRYWATNY PODGLĄD DEWELOPERSKI

## scope

Bezpieczne ustawienia domyślne

## featuresTitle

Od nieuporządkowanych plików do biblioteki.

## featuresIntro

Jedno miejsce w przeglądarce do weryfikacji i poprawy lokalnej kolekcji muzycznej.

## features

### Rozpoznawanie albumów

Dopasowanie MusicBrainz z dowodami i poziomem pewności. Niepewne wydania sprawdzisz przed zmianą.

### Okładki i tagi

Najpierw odczyt osadzonych i lokalnych okładek. Porównaj propozycje, domyślnie zachowuj istniejące tagi.

### Kontrolowana automatyzacja

Harmonogram skanów i dopasowania; zapis wymaga jawnego włączenia dla wybranego zakresu i progu.

### Porządkowanie folderów i plików

Wybierz foldery i szablony, sprawdź podgląd i potwierdź zmianę nazw albo włącz harmonogram dla rozpoznanych albumów; cofaj bezpiecznie.

### Historia i raporty

Przejrzyj zapytania do dostawców, operacje i błędy. Eksport CSV lub JSON z faktycznymi wynikami.

### Powiadomienia

Lokalne alerty i opcjonalne Discord, Telegram oraz ntfy z ustawieniami każdego kanału.

## gallery

Zobacz rzeczywisty interfejs.

## galleryIntro

Rzeczywiste zrzuty wersji deweloperskiej z jednorazową, fikcyjną biblioteką i testowym źródłem metadanych. Motyw jasny i ciemny w obu językach.

## images

### Dashboard

Przegląd biblioteki, skan i sterowanie automatyzacją.

### Podgląd albumu

Wybrane wydanie, okładka i propozycje metadanych.

### Automatyzacja

Zakres, progi dopasowania i harmonogram.

### Historia i raporty

Zdarzenia dostawców i zadań z filtrami.

### Organizacja biblioteki

Ręczny podgląd reguł nazewnictwa i możliwych zmian.

### Powiadomienia

Lokalne zdarzenia zadań i automatyzacji bez włączonych kanałów zewnętrznych.

### Dashboard mobilny

Responsywny dostęp na wąskim ekranie.

## installTitle

Uruchom we własnym homelabie.

## installIntro

Projekt pozostaje prywatny i jest rozwijany. Poniższy przykład dotyczy autoryzowanych testów; wydanie publiczne ogłosimy osobno. Zacznij od kopii biblioteki w trybie odczytu.

## steps

- Utwórz administratora w kreatorze przy pierwszym uruchomieniu. Nie udostępniaj niezainicjalizowanej instancji niezaufanej sieci.
- Sprawdź metadane i okładki. Aby zapisywać, jawnie włącz mapowanie RW i politykę zapisu, potem wykonaj test na kopiach.
- Zabezpiecz /data i kopie zapasowe. Do zdalnego dostępu użyj zaufanego reverse proxy HTTPS.

## releaseTitle

Stan rozwoju

## releaseText

Wersja deweloperska nie jest wydaniem publicznym. Publikacja repo i kontenerów wymaga audytu prywatności, zależności i obrazów, świeżej instalacji oraz odbioru funkcjonalnego. Bez hostowanej usługi muzycznej i pobierania nagrań.

## guide

Instrukcja instalacji

## source

Repozytorium kodu

## releaseLink

Wydania (po publikacji)

## language

English

## theme

Motyw

## dark

Ciemny

## light

Jasny

## support

Buy me a coffee

## footer

Designed by

## docs

Dokumentacja

## license

GPL-3.0-or-later · wersja dev

## private

Prywatny podgląd · Brak publicznego wydania

## consent

### title

Statystyki

### text

Czy mogę używać Google Analytics, żeby sprawdzać, które części strony są przydatne? Bez Twojej zgody nic się nie wczyta. Dotyczy to tylko strony projektu; aplikacja SPDsongtag nie ma telemetrii.

### yes

Akceptuję

### no

Tylko niezbędne

### again

Ustawienia prywatności

## public

### badge

PUBLICZNA BETA

### galleryIntro

Rzeczywiste zrzuty wersji beta z jednorazową, fikcyjną biblioteką i testowym źródłem metadanych. Motyw jasny i ciemny w obu językach.

### installIntro

Pobierz obraz beta z GHCR lub zbuduj ze źródeł. Zacznij od kopii biblioteki i dostępu tylko do odczytu.

### releaseTitle

Wydanie beta

### releaseText

Wydanie testowe zbierające opinie, nie wersja produkcyjna. Zabezpiecz dane i muzykę. Zapis i zmianę nazw testuj na kopiach przed zmianą biblioteki. Bez hostowanej usługi muzycznej i pobierania nagrań.

### releaseLink

Wydania

### license

GPL-3.0-or-later

### private

Publiczna beta · Najpierw testuj kopie

## composeGenerator

### title

Generator Docker Compose

### intro

Skonfiguruj wdrożenie i podaj jedną lub więcej ścieżek do bibliotek muzycznych na hoście. YAML powstaje lokalnie w przeglądarce.

### dataPath

Katalog danych na hoście

### bindIp

Adres IP nasłuchiwania

### port

Port hosta

### allowedHosts

Dozwolone hosty (oddzielone przecinkami)

### uid

Identyfikator użytkownika (PUID)

### gid

Identyfikator grupy (PGID)

### timezone

Strefa czasowa

### libraries

Biblioteki audio

### libraryPath

Ścieżka biblioteki na hoście

### alias

Nazwa katalogu biblioteki

### add

Dodaj bibliotekę

### remove

Usuń

### write

Włącz zapis do bibliotek audio (tagi i zmiana nazw)

### https

Włącz bezpieczne ciasteczka (tylko HTTPS)

### copy

Kopiuj YAML

### download

Pobierz YAML

### copied

Skopiowano do schowka.

### selected

Zaznaczono YAML, skopiuj go ręcznie.

### invalid

Popraw zaznaczone wartości, aby wygenerować prawidłowy YAML.

### output

Wygenerowany YAML Docker Compose

### hint

Zacznij od kopii i montowania tylko do odczytu. Ścieżki i ustawienia pozostają w tej przeglądarce; nie są wysyłane na serwer.

### multipleHint

Jedna biblioteka jest montowana w /music; wiele bibliotek w /music/<nazwa katalogu>. Zachowaj te nazwy podczas aktualizacji istniejącej instancji.

### writeWarning

Zapis włączony: wszystkie wybrane biblioteki zostaną zamontowane w trybie odczyt/zapis. Najpierw testuj na kopiach i wykonaj kopię zapasową.

### required

Podaj co najmniej jedną ścieżkę biblioteki audio.

### duplicate

Katalog danych i ścieżki bibliotek muszą być różne i nie mogą na siebie nachodzić.

### pathError

Podaj bezwzględną ścieżkę Linux lub względną zaczynającą się od ./ albo ../, nie katalog główny systemu.

### aliasError

Nazwy katalogów bibliotek muszą być różne; dozwolone litery, cyfry, kropki, podkreślenia i myślniki (początek od litery/cyfry).

### hostError

Podaj konkretne nazwy hostów lub adresy IP, bez URL-i, spacji, wildcardów i błędnych portów.

### portError

Podaj port od 1 do 65535.

### idError

Podaj numeryczny identyfikator nie-root od 1 do 65535.

### tzError

Podaj prawidłową strefę czasową IANA, np. Europe/Warsaw.

### bindError

Podaj prawidłowy adres IPv4 (127.0.0.1 to bezpieczna lokalna wartość domyślna).


[English](README.md) | **Polski**

# SPDsongtag

![Ikona SPDsongtag](frontend/public/favicon.svg)

Samodzielnie hostowane narzędzie do tagowania i organizacji biblioteki muzycznej.

**0.7.8-beta.1 — publiczna beta, nie wydanie stabilne.** Skan i dopasowanie MusicBrainz, okładki, podgląd, zapis i cofnięcie, ręczna organizacja i kontrolowana automatyzacja. Najpierw testuj na kopiach i weryfikuj każdą zmianę.

[Strona projektu](https://spdpcbuild-dev.github.io/spdsongtag/pl/) · [Wydania](https://github.com/spdpcbuild-dev/spdsongtag/releases) · [Pakiet kontenerowy](https://github.com/users/spdpcbuild-dev/packages/container/package/spdsongtag-beta) · [Plan](docs/PLAN.md) · [Status](docs/STATUS.md) · [Gotowość wydania](docs/PUBLICATION_CHECKLIST.md) · [Bezpieczeństwo](SECURITY.md)

![Dashboard SPDsongtag (angielski, biblioteka syntetyczna; rzeczywisty zrzut 0.7.8-beta.1)](docs/website/assets/dashboard-en-dark.webp)

[Licencja GPL-3.0-or-later](LICENSE) · [Noty zależności](NOTICE.md) · [☕ Buy me a coffee](https://buymeacoffee.com/spdpc) · [Designed by SPD PC](https://spdpc.pl/) · [SPD web](https://www.spdweb.pl/)

## Instalacja Docker Compose

Obraz bety: `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`. Pakiet publiczny, anonimowy pull zweryfikowany dla AMD64 i ARM64. [Wydanie i audyt SBOM](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Domyślna konfiguracja: dostęp lokalny, muzyka tylko do odczytu, zapis wyłączony.

```bash
git clone -b beta https://github.com/spdpcbuild-dev/spdsongtag.git
cd spdsongtag
mkdir -p data test-music
docker compose pull
docker compose up -d --wait
```

Katalog danych musi być zapisywalny, a biblioteka czytelna dla UID/GID kontenera (domyślnie 1000). Wstaw do test-music wyłącznie kopie lub pliki testowe. Otwórz http://localhost:18787 po uruchomieniu kontenera. Przy nowej instalacji kreator GUI poprosi o nazwę użytkownika i hasło (12–256 znaków); bez tokenu i pliku hasła. Po utworzeniu konta kreator zostaje zablokowany. Istniejące instalacje z samym hasłem zachowują hasło i dane, uzyskując nazwę użytkownika `admin`. Hasło zapisane jako hash Argon2id. Nie wystawiaj nieskonfigurowanej instancji do niezaufanej sieci — pierwszy użytkownik z dostępem może utworzyć konto administratora. Logowanie do rejestru nie jest wymagane. Używaj zaufanego LAN/VPN; nie wystawiaj bezpośrednio do Internetu. Domyślnie /music tylko do odczytu. Do testów zapisu na kopiach ustaw w lokalnym .env `SPDTAG_MOUNT_MODE=rw` i `SPDTAG_WRITE_ENABLED=true`, odtwórz kontener. Samo włączenie RW nie zmienia nazw ani nie uruchamia zapisów automatycznych. Organizacja nazw działa tylko po konfiguracji zakresu i podglądzie oraz osobnej zgodzie. Undo przechowuje pełne oryginały w /data/undo.

Domyślny port Compose jest dostępny tylko lokalnie; dla zaufanej sieci LAN ustaw SPDTAG_PORT i SPDTAG_ALLOWED_HOSTS jawnie w lokalnym `.env`. Prywatne bind mounty, ścieżki i dane infrastruktury pozostają wyłącznie w lokalnej konfiguracji; nie w Git ani w obrazie.  HTTPS przez proxy: SPDTAG_SECURE_COOKIE=true. Przykład [compose.yaml](compose.yaml). Nie wdrażaj jeszcze na bibliotece produkcyjnej.

[Instrukcja angielska](README.md) · [Plan](docs/PLAN.md) · [Aktualny stan](docs/STATUS.md) · [Strona projektu](docs/website/README.md)

## Okładki

W Ustawieniach włączaj i ustawiaj kolejność źródeł: osadzone obrazy, lokalne pliki `cover.jpg` / `folder.jpg` / `front.png`, dokładne wydanie CAA i opcjonalna grupa wydania (bez klucza), Fanart.tv (opcjonalne klucze projektowy/osobisty, [dostęp API](https://fanart.tv/get-an-api-key/)) oraz Wikimedia Commons (tylko powiązane encje Wikidata z odpowiednią licencją obrazu). Alternatywne okładki wymagają ręcznej weryfikacji. Klucze są przechowywane lokalnie i maskowane. Obrazy są walidowane i cache'owane w /data. Respektuj prawa do indywidualnych okładek i atrybucję. Raport braków opiera się na odczytanych tagach; wyszukaj okładkę w widoku albumu, wybierz ją i osobno zatwierdź osadzanie. Istniejące okładki są chronione. Sam skan nie zmienia plików, Apply nie pobiera nowych obrazów. Wykonuj masowe operacje wyłącznie w jawnie ustawionym zakresie automatyzacji i sprawdzaj raport; przed odbiorem przetestuj na kopiach.

## Weryfikacja ręczna (wersja deweloperska)

**Do weryfikacji:** najlepsze punktowo wydanie jest domyślnie zaznaczone w podglądzie tagów (bez zapisu). Zaznacz albumy („Zaznacz wszystkie na stronie” dotyczy tylko bieżącej strony), wybierz **Akceptuj najlepsze**, sprawdź proponowane wydania i potwierdź. Do kolejki trafiają tylko zaznaczone albumy z propozycją, a zapisywane są tagi; okładki wybiera się osobno. Cały kafel lub wiersz otwiera album, niezależnie od checkboxa. Na telefonie większa okładka i tytuł, zwięzłe informacje o plikach i formacie oraz jeden rząd tagów, okładki i statusu.

**Zapisz i następny** przekazuje dokładnie zaznaczone propozycje do trwałej kolejki zadań na serwerze i otwiera następny album, nie czekając na zapis tagów ani okładek. Odrzucone zlecenie pozostawia bieżący album. Jeden worker zapisuje w tle; sesja weryfikacji potwierdza przyjęcie do kolejki i pokazuje liczbę oczekujących zapisów. Wyniki udanych i nieudanych zapisów są w Zadaniach wraz z nazwą albumu i odnośnikiem do dokładnego zadania w Historii; stos powiadomień o błędach w tle nie przerywa weryfikacji. Zadania i Historia są dostępne również po odświeżeniu lub ponownym logowaniu. Zwykły zapis albumu nadal czeka na weryfikację, a potwierdzanie masowe, uprawnienia, odczyt kontrolny i cofanie pozostają bez zmian.

## Automatyzacja, historia i powiadomienia

- W Automatyzacji opcjonalnie ustaw **Godzinę rozpoczęcia** w strefie `TZ` kontenera (domyślnie UTC). Pierwszy cykl czeka na wybraną godzinę; interwały całodobowe zachowują ją przy zmianie czasu. Pozostałe interwały liczą upływ godzin. Puste pole zachowuje dotychczasowe działanie. Uruchom teraz nie przesuwa przyszłego cyklu; zaległy cykl startuje raz po zwolnieniu kolejki.
- Cykliczne dopasowanie respektuje zakres oraz poziom pewności. Jeden wadliwy plik nie blokuje dopasowania pozostałych kompletnych albumów. Niekompletny album, niepotwierdzone wydanie, niedostępny mount lub zmieniona inwentaryzacja nie upoważniają do automatycznego zapisu. Limity API odraczają zadanie do możliwego wznowienia, także po restarcie. **Uruchom teraz** wyzwala ręcznie cykl, bez dublowania aktywnej pracy. Po migracji zabezpieczeń automatyzacja jest wstrzymana do jawnego wznowienia.
- **Organizator działa ręcznie**, a od 0.7.8-beta.1 Automatyzacja może też cyklicznie porządkować już rozpoznane albumy: we własnym jawnym zakresie, domyślnie wyłączona, tylko z raportem do czasu potwierdzenia automatycznego zapisu. Ustaw dozwolone foldery i wykluczenia, szablon nazewnictwa, przygotuj podgląd, zaznacz dostępne operacje i potwierdź. Poza zakresem, składanki i niejednoznaczne wydania są chronione. GUI rozróżnia konfiguracyjną zgodę na zapis i faktyczne uprawnienia zamontowanego systemu plików; nie przemontowuje ani nie zapisuje pliku testowego.
- **Historia i raporty** obejmuje zapytania do dostawców/okładek, zdarzenia zadań i automatyzacji, zweryfikowane zapisy/cofnięcia tagów, plany/wyniki zmiany nazw. Filtruj kategorię, stan, datę, cykl i zadanie; eksport CSV/JSON, kliknij kafel podsumowania po szczegóły tego cyklu. Stare wpisy cache nie są odtwarzane jako fikcyjne zdarzenia. Retencja techniczna nie usuwa danych potrzebnych do cofania.
- **Powiadomienia → Ustawienia powiadomień**: domyślnie lokalne. Opcjonalne kanały Discord, Telegram i ntfy, każdy z językiem EN/PL, kategoriami, ważnością i progiem grupowanych błędów. Włącz kanał dopiero po podaniu danych i świadomym wyborze odbiorcy. Bez wywoływania starych powiadomień po włączeniu kanału; grupowanie zapobiega lawinie wiadomości o każdym pliku. Każdy kanał ma osobny test.
  - **Discord:** w integracjach odpowiedniego serwera/kanału utwórz webhook, skopiuj adres HTTPS i wklej go w ustawieniach kanału. [Instrukcja Discord](https://support.discord.com/hc/pl/articles/228383668-Wprowadzenie-do-Webhook%C3%B3w).
  - **Telegram:** utwórz bota przez @BotFather, rozpocznij rozmowę lub dodaj go do wybranego czatu, skonfiguruj token i identyfikator docelowego czatu lub obsługiwaną nazwę kanału. [Dokumentacja Bot API](https://core.telegram.org/bots/features).
  - **ntfy:** podaj pełny adres tematu na swoim serwerze lub u dostawcy, opcjonalnie token; dla tokena wymagany jest HTTPS. [Dokumentacja publikacji ntfy](https://docs.ntfy.sh/publish/).
  - Dane dostępowe przechowywane są w prywatnym katalogu danych, API ani powiadomienia nie zwracają ich jawnie. Zabezpiecz dane i kopie. Sprawdź każdy kanał przyciskiem testu; CI korzysta z transportu testowego, nie z prawdziwych odbiorców.

## Reverse proxy i aktualizacja istniejącej instalacji

Lokalne ustawienia dla zaufanego reverse proxy HTTPS, bez wpisywania prywatnego adresu do repozytorium (przykładowa domena):

```dotenv
SPDTAG_PORT=127.0.0.1:18787
SPDTAG_ALLOWED_HOSTS=localhost,127.0.0.1,music.example.test
SPDTAG_SECURE_COOKIE=true
```

Proxy zachowuje publiczny nagłówek Host, także przy niestandardowym porcie (Caddy domyślnie, Nginx: `proxy_set_header Host $http_host;`). Aplikacja nie ufa przekazanemu Host ani wildcardom: sprawdza rzeczywisty Host, Origin i token CSRF. Przy Secure Cookie origin HTTP jest odrzucany. Kreator pierwszego administratora nie powinien być udostępniony poza zaufaną siecią LAN/VPN. Kontrola zdrowia używa dozwolonego nagłówka Host i nie rozluźnia ochrony.

Przed aktualizacją wstrzymaj automatyzację i pozwól aktywnym zapisom dojść do bezpiecznego checkpointu. Wykonaj pełną kopię /data i zachowaj digest poprzedniego obrazu. Zmień obraz na zweryfikowaną wersję beta, wykonaj `docker compose pull` oraz `docker compose up -d --wait` z tym samym projektem, kontenerem, ustawieniami i mapowaniami. Nie uruchamiaj dwóch instancji na tej samej bazie lub bibliotece. Do zakończenia testów na kopii zachowaj pauzę automatu. CI nie instaluje kontenera na serwerze użytkownika.

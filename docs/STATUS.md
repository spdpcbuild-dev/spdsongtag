# SPDsongtag — status / Stan

## English

Historical 0.7.6-beta.1 release, prior to 0.7.7-beta.1 (see current status below); not production-ready. Initial clean-source verification passed deterministic unit/integration tests, real browser smoke, AMD64/ARM64 container smoke and product website checks. The separate live MusicBrainz catalog request encountered TLS connection timeout (earlier HTTP 503), so live service integration is not certified.

Runtime base selected: pinned Python 3.12 Alpine 3.25 with current OS updates and minimum patched Kerberos, SQLite and BusyBox packages. Both architectures passed private candidate build, fpcalc 1.6.2, synthetic Compose smoke including RO/RW and guarded recreation, image privacy checks, SBOM, and the critical vulnerability gate (zero critical matches). Grype reported 53 High, 108 Medium, 21 Low and 2 Negligible matches per architecture on that candidate; these are package/advisory matches, not unique vulnerabilities. Three High Starlette advisories have upstream fixes; one affects file serving and the others form parsing / Windows. An API dependency upgrade needs full regression testing. Use only a trusted LAN or VPN, not direct public Internet exposure, and test on copies. No claim of vulnerability-free software. Final public-source build and registry re-pull verified, actual anonymous pulls passed for both architectures. Source tag `v0.7.6-beta.1` points to `fc22b75fec1697fbc927f9b7c92bda828d32917d`; image index `sha256:201ef670528c5eaa38c97e31979e3e6edfc818cd29438774193d7911dbf6a895`. [Prerelease with audit/SBOM](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.6-beta.1). GitHub Pages deployed and verified: [English](https://spdpcbuild-dev.github.io/spdsongtag/) and [Polish](https://spdpcbuild-dev.github.io/spdsongtag/pl/), both themes, all 28 localized screenshots HTTP 200 and SHA-256 equal to capture manifest. Real owner's deployment not yet verified.

Project website (30 December 2026): Google Analytics 4 (`G-QG1DRV06T4`) loads only after consent; a live test visit appeared in real time. Search Console ownership verified by HTML tag; `sitemap.xml` (2 URLs) submitted, first read by Google pending. The application has no telemetry.

Website improvement (30 December 2026): bilingual Markdown copy and current version release notes from CHANGELOG.md; automatic beta Pages rebuild on approved content changes. Local Compose generator accepts one or multiple audio paths with stable aliases, configurable host data path, ports, users, TZ, allowed hosts and explicit RW/HTTPS. Defaults RO/write-disabled; no entered paths are transmitted. Seven tests passed, including actual Compose configuration and created-but-not-started container bind inspection; real Chrome verified EN/PL × dark/light, mobile, valid/invalid input, copy/download and existing consent. DEV Pages check [52812364829](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52812364829), beta Pages [52812537174](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52812537174) passed; live HTML, generator, CSS, theme and consent scripts byte-identical to test build. App version, release and image unchanged.

## Polski

Historyczne wydanie 0.7.6-beta.1, poprzedzające 0.7.7-beta.1 (aktualny stan poniżej); nie wersja produkcyjna. Pierwsze CI czystego kodu zaliczyło testy jednostkowe/integracyjne, przeglądarkowe, smoke kontenerów AMD64/ARM64 i test strony. Osobny test rzeczywistego katalogu MusicBrainz zakończył się timeoutem TLS (wcześniej HTTP 503); nie potwierdzono działania usługi live.

Wybrana baza: przypięty Python 3.12 Alpine 3.25 z aktualizacjami OS i minimalnymi poprawionymi wersjami Kerberos, SQLite i BusyBox. Obie architektury zaliczyły prywatny build, fpcalc 1.6.2, syntetyczny smoke Compose z RO/RW i kontrolowanym odtworzeniem, audyt prywatności, SBOM oraz bramkę bezpieczeństwa (zero krytycznych dopasowań). Grype wskazał po 53 High, 108 Medium, 21 Low i 2 Negligible; są to dopasowania pakiet/advisory, nie unikalne podatności. Trzy High Starlette mają poprawki upstream; jedna dotyczy serwowania plików, pozostałe parsera formularzy / Windows. Aktualizacja zależności API wymaga pełnych testów regresji. Używać wyłącznie w zaufanej sieci LAN/VPN, bez bezpośredniego wystawiania do Internetu, i testować na kopiach. Brak deklaracji całkowitego braku podatności. Finalny build i ponowne pobranie z rejestru zweryfikowane; pełny anonimowy pull obu architektur zaliczony. Tag `v0.7.6-beta.1` wskazuje `fc22b75fec1697fbc927f9b7c92bda828d32917d`; digest indeksu `sha256:201ef670528c5eaa38c97e31979e3e6edfc818cd29438774193d7911dbf6a895`. [Wydanie z audytem/SBOM](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.6-beta.1). Strona GitHub Pages wdrożona i zweryfikowana: [EN](https://spdpcbuild-dev.github.io/spdsongtag/) i [PL](https://spdpcbuild-dev.github.io/spdsongtag/pl/), oba motywy, wszystkie 28 zrzutów HTTP 200 i SHA-256 zgodny z manifestem. Wdrożenie u właściciela niepotwierdzone.

Strona projektu (30.12.2026): Google Analytics 4 (`G-QG1DRV06T4`) wczytuje się dopiero po zgodzie; próbna wizyta widoczna w czasie rzeczywistym. Własność w Search Console zweryfikowana tagiem HTML; `sitemap.xml` (2 adresy) zgłoszona, pierwszy odczyt przez Google jeszcze nie nastąpił. Aplikacja nie ma telemetrii.

Ulepszenie strony (30.12.2026): treść EN/PL z Markdown, opis bieżącego wydania z CHANGELOG.md; automatyczna przebudowa Pages na beta po zmianie treści i istniejącym zatwierdzonym prerelease. Lokalny generator Compose obsługuje jedną lub wiele ścieżek audio ze stałymi aliasami, katalog danych, porty, UID/GID, TZ, dozwolone hosty oraz jawny zapis/HTTPS. Domyślnie RO i wyłączony zapis; dane formularza nie są przesyłane. Siedem testów PASS, w tym rzeczywisty Compose config i bind mounty kontenera utworzonego bez uruchamiania; Chromium EN/PL × jasny/ciemny, mobile, prawidłowe/błędne wartości, schowek, pobieranie i zgoda GA4. CI dev 52812364829 oraz publikacja beta 52812537174 PASS; live HTML, JS, CSS i skrypty motywu/zgody zgodne bajtowo z buildem. Bez zmian wersji, wydania lub obrazu aplikacji.

## Automation schedule update / Aktualizacja harmonogramu

### English

30 December 2026: refreshed the published beta image without a version increment. Optional HH:MM uses the container TZ; whole-day intervals retain local wall-clock time across DST, shorter intervals retain elapsed-hour cadence. Manual Run now leaves the next scheduled slot unchanged; disabling the time preserves legacy scheduling. Existing settings remain compatible.

- Source revision: `e50b0e0af6e6d5570d843a724fef3aa63dda1b0b`.
- Published image: `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.6-beta.1`, current index `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb`.
- Initial release tag `v0.7.6-beta.1` remains immutable at `fc22b75fec1697fbc927f9b7c92bda828d32917d`; initial index `sha256:201ef670528c5eaa38c97e31979e3e6edfc818cd29438774193d7911dbf6a895` is the rollback reference.
- [Exact source CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857224795): deterministic tests and AMD64/ARM64 container smoke passed; separate live-catalog failed. Local tests: 155 passed, one skipped (Docker unavailable), real Chromium and Vite passed.
- [Refresh audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857710609): both images built, Compose smoke, SBOM, privacy and zero Critical gate passed; anonymous registry re-pulls and refreshed version tag verified. Existing prerelease notes and audit asset updated. No stable/main/latest promotion.
- 28 real synthetic screenshots recaptured and validated in EN/PL × dark/light; local site check passed. [Beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52862960616) and [dev check](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52862963644) passed (including real browser checks in four variants). Live EN/PL verified 31 December 2026: updated release notes visible; all 28 image URLs returned HTTP 200 and SHA-256 matched the exact repository capture manifest.
- Existing installation: use the [guarded refresh instructions](DEPLOYMENT-REFRESH-0.7.6-beta.1.md). Owner reported the new setting visible after updating on 31 December 2026; no independent running digest inspection.

### Polski

30.12.2026: odświeżono publiczny obraz beta bez podnoszenia wersji. Opcjonalne HH:MM działa w TZ kontenera, przy interwałach całodobowych zachowuje lokalną godzinę także przy zmianie czasu, a krótsze interwały zachowują odstępy godzinowe. Ręczne „Uruchom teraz” nie przesuwa następnego terminu. Pusta godzina zachowuje dotychczasowe działanie; istniejące ustawienia pozostają zgodne.

- Rewizja kodu: `e50b0e0af6e6d5570d843a724fef3aa63dda1b0b`.
- Obraz: `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.6-beta.1`, aktualny indeks `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb`.
- Pierwotny tag `v0.7.6-beta.1` pozostaje niezmienny przy `fc22b75fec1697fbc927f9b7c92bda828d32917d`; poprzedni indeks `sha256:201ef670528c5eaa38c97e31979e3e6edfc818cd29438774193d7911dbf6a895` pozostaje punktem wycofania.
- [CI dokładnej rewizji](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857224795): testy deterministyczne oraz kontenery AMD64/ARM64 PASS; osobny test live-catalog FAIL. Lokalnie 155 PASS, jeden pominięty (brak Dockera), rzeczywisty Chromium i Vite PASS.
- [Audyt odświeżenia](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857710609): oba obrazy, smoke Compose, SBOM, prywatność, bramka zero Critical, anonimowe pobrania i tag odświeżony PASS. Uzupełniono opis istniejącego prerelease i załącznik audytu. Bez awansu stable/main/latest.
- Wykonano i sprawdzono 28 rzeczywistych syntetycznych zrzutów EN/PL × jasny/ciemny; test lokalny strony PASS. [Publikacja beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52862960616) i [test dev](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52862963644) PASS (w tym rzeczywista przeglądarka, cztery warianty). Strona live EN/PL sprawdzona 31.12.2026: nowy opis wydania widoczny, wszystkie 28 zrzutów HTTP 200 i SHA-256 zgodny z manifestem dokładnej rewizji.
- Istniejąca instalacja: [zabezpieczona instrukcja aktualizacji](DEPLOYMENT-REFRESH-0.7.6-beta.1.md). Właściciel potwierdził 31.12.2026 widoczność nowego ustawienia po aktualizacji; niezależnie nie zweryfikowano digestu działającego kontenera.

## 0.7.7-beta.1 — previous public prerelease / poprzednie wydanie beta

### English

Published 31 December 2026 after explicit owner approval, on the default beta branch. Exact release source/tag: `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`. [New prerelease](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.7-beta.1); image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, multiarchitecture digest `sha256:eaf85d3c0999215302617dcd15c63eb02cad9fe856a34248ade62934da9f58e7`. Previous release and refreshed 0.7.6-beta.1 digest `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb` unchanged. No promotion of main, stable or latest.

- Implemented independent persisted table sorting, recent matched/verified albums and safe cancellable global organizer sorting; confirmed write-and-next in ordered review queue, reversible Deferred filter, album-wide and per-track manual tags, own artwork with explicit replacement, verified readback and Undo. Deferred albums are protected from outstanding rename plans.
- [Exact DEV verification](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912715642): 164/164 deterministic tests, real Chromium including sequential review across 23-album page boundary, sorting persistence across login, mobile at five widths, scan/write/rename/Undo and cancellation, AMD64/ARM64 builds and Compose smokes PASS. External live MusicBrainz returned HTTP 503; live availability is not certified.
- [Image audit and publication](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912752538): both architectures rebuilt, privacy, registry configuration/rootfs, anonymous pull and immutable digest verified; SBOM and audit attached to release. Zero Critical; Grype package/advisory matches per arch: 53 High, 108 Medium, 21 Low, 2 Negligible. Not vulnerability-free; review remaining findings and upgrade dependencies before stable. Test on copies and use only trusted LAN/VPN.
- [DEV site](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912715652) and [beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52914123052) passed, real localized UI screenshots in both themes; EN/PL live sites returned HTTP 200 on 31 December, all 28 deployed captures SHA-256 equal to manifest (source application revision `db6a31e658bbde837b69ac58b6c09b4995bde470`). The released source includes the same app plus captures, docs and test update.
- [Safe existing-installation update](DEPLOYMENT-0.7.7-beta.1.md). No deployment to owner host performed or certified. Retain the prior data backup and image digest.

### Polski

Opublikowano 31.12.2026 po jawnej zgodzie właściciela, na domyślnej gałęzi beta. Dokładna rewizja/tag: `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`. [Nowe wydanie](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.7-beta.1); obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, digest wieloarchitekturowy `sha256:eaf85d3c0999215302617dcd15c63eb02cad9fe856a34248ade62934da9f58e7`. Poprzedni release i odświeżony digest 0.7.6-beta.1 `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb` niezmienione. Bez awansu main, stable lub latest.

- Wdrożono niezależne trwałe sortowanie tabel, ostatnio dopasowane/zapisane albumy i bezpieczne anulowalne globalne sortowanie organizatora, potwierdzony zapis i następny album, odwracalny filtr Odłożone, ręczne tagi albumu i utworów, własną okładkę z jawnym zastąpieniem, odczyt kontrolny i Undo. Odłożone albumy zabezpieczone także przed wcześniejszymi planami rename.
- [CI dokładnej rewizji DEV](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912715642): 164/164 testy, rzeczywisty Chromium (weryfikacja kolejki 23 albumów między stronami, sortowanie po relogu, pięć szerokości mobile, skan/zapis/rename/Undo/anulowanie), build AMD64/ARM64 i smoke Compose PASS. Rzeczywisty MusicBrainz oddał HTTP 503; dostępność live niepotwierdzona.
- [Audyt i publikacja obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912752538): oba obrazy przebudowane, prywatność, konfiguracja/warstwy rejestru, anonimowe pobrania i niezmienny digest zweryfikowane; SBOM i audyt przy release. Zero Critical; dopasowania pakiet/advisory Grype na architekturę: 53 High, 108 Medium, 21 Low, 2 Negligible. Nie deklarujemy braku podatności, pozostałe wymagają przeglądu i aktualizacji zależności przed stable. Testować na kopiach, wyłącznie zaufany LAN/VPN.
- [Strona DEV](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912715652) i [publikacja beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52914123052) PASS, rzeczywiste zrzuty EN/PL × jasny/ciemny. Obie strony live HTTP 200, wszystkie 28 zrzutów SHA-256 zgodne z manifestem (kod aplikacji `db6a31e658bbde837b69ac58b6c09b4995bde470`); rewizja wydania zawiera ten sam kod oraz zrzuty, dokumentację i korektę testu mobile.
- [Bezpieczna aktualizacja istniejącej instalacji](DEPLOYMENT-0.7.7-beta.1.md). Nie wykonywano ani nie potwierdzano wdrożenia na hoście właściciela. Zachować poprzednią kopię danych i digest.

## Organizer preview alignment / Wyrównanie podglądu organizatora

### English

31 December 2026: refreshed the published version 0.7.7-beta.1 without incrementing it. Cancel preview is right-aligned on desktop/mobile, with a gap from progress; the cancellation and write logic is unchanged.

- Exact updated source: `1bb70e0d2cc4e0293d0e799efcec12cd1b610960`; current image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, index `sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880`.
- Original source release tag remains `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`; before-refresh rollback image `sha256:eaf85d3c0999215302617dcd15c63eb02cad9fe856a34248ade62934da9f58e7` remains available by digest.
- [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52947737518): real browser geometry (PL/EN × light/dark × 320/390/600/1440), deterministic tests and AMD64/ARM64 passed. The first ARM64 Compose health check failed, then the exact revision passed on retry. Live MusicBrainz separate failure.
- [Image audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52947796509): both architectures, privacy/SBOM, zero Critical gate, registry config/rootfs and anonymous pulls passed; existing prerelease notes and additional audit asset updated. No stable promotion.
- [Product website](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52949299828): real Chrome EN/PL × dark/light checks, all 28 themed/localized assets and Pages publication passed. Independent live fetch unavailable in this check. [Guarded deployment](DEPLOYMENT-0.7.7-beta.1.md); owner runtime not verified.

### Polski

31.12.2026: odświeżono obraz 0.7.7-beta.1 bez zmiany wersji. Przycisk Przerwij podgląd po prawej z odstępem od paska postępu na komputerze i telefonie; logika anulowania i zapisu bez zmian.

- Dokładny odświeżony kod: `1bb70e0d2cc4e0293d0e799efcec12cd1b610960`; obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, indeks `sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880`.
- Pierwotny tag wydania kodu pozostaje przy `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`; poprzedni obraz do wycofania `sha256:eaf85d3c0999215302617dcd15c63eb02cad9fe856a34248ade62934da9f58e7` pozostaje dostępny po digescie.
- [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52947737518): geometria w rzeczywistej przeglądarce (PL/EN × jasny/ciemny × 320/390/600/1440), testy deterministyczne oraz AMD64/ARM64 PASS. Pierwszy test health Compose ARM64 nie przeszedł, ponowienie dokładnej rewizji PASS. Rzeczywisty MusicBrainz osobny FAIL.
- [Audyt obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52947796509): obie architektury, prywatność/SBOM, bramka zero Critical, konfiguracja/warstwy i anonimowe pobrania PASS; uzupełniono opis istniejącego prerelease i dodatkowy załącznik audytu. Bez awansu stable.
- [Strona produktu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52949299828): rzeczywisty Chrome EN/PL × jasny/ciemny, 28 zrzutów lokalizowanych i publikacja Pages PASS. Niezależny odczyt strony live w tej kontroli niedostępny. [Chronione wdrożenie](DEPLOYMENT-0.7.7-beta.1.md); środowisko właściciela niepotwierdzone.

## Direct single-album save / Bezpośredni zapis albumu

### English

31 December 2026: Save and Save and next now submit only selected proposals/fields, with tag overwrite and artwork enabled, without a second modal. Existing artwork remains protected unless explicitly selected for replacement with the supported manual-upload flow. Bulk confirmation remains unchanged. Write failure or skips keep the album open; Save and next advances only after verified completion.

- Exact updated source: `dd1f3df9a2400878b7f626a6d54dccb2feaee77b`; current image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, index `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.
- Original source release tag remains `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`; before-refresh rollback image `sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880` remains available by digest.
- [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52951620480): deterministic tests, real desktop/mobile browser direct save and review; AMD64/ARM64 PASS. Live MusicBrainz separate failure.
- [Image audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52951656740): both architectures, privacy/SBOM, zero Critical gate, registry config/rootfs and anonymous pulls passed on retry after the first ARM64 Compose health test failed. Existing prerelease notes and additional audit asset updated. No stable promotion.
- [Product website](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52953720783): real Chrome EN/PL × dark/light checks, all 28 themed/localized assets and Pages publication passed. [Guarded deployment](DEPLOYMENT-0.7.7-beta.1.md); owner runtime not verified.

### Polski

31.12.2026: Zapis i Zapisz i następny zlecają tylko zaznaczone propozycje/pola z zapisem tagów oraz okładki, bez dodatkowego okna. Istniejące okładki pozostają chronione, chyba że jawnie wybrano ich zastąpienie własnym plikiem. Potwierdzanie operacji masowych bez zmian. Błąd lub pominięcia pozostawiają bieżący album; Zapisz i następny przechodzi dalej tylko po zweryfikowanym zapisie.

- Dokładny odświeżony kod: `dd1f3df9a2400878b7f626a6d54dccb2feaee77b`; obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, indeks `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.
- Pierwotny tag wydania kodu pozostaje przy `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`; poprzedni obraz do wycofania `sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880` pozostaje dostępny po digescie.
- [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52951620480): testy deterministyczne, rzeczywisty zapis bez okna i weryfikacja desktop/mobile; AMD64/ARM64 PASS. MusicBrainz live osobny FAIL.
- [Audyt obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52951656740): obie architektury, prywatność/SBOM, bramka zero Critical, konfiguracja/warstwy i anonimowe pobrania PASS po ponowieniu testu health Compose ARM64. Uzupełniono opis istniejącego prerelease i załącznik audytu. Bez awansu stable.
- [Strona produktu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52953720783): rzeczywisty Chrome EN/PL × jasny/ciemny, 28 zrzutów lokalizowanych i publikacja Pages PASS. [Chronione wdrożenie](DEPLOYMENT-0.7.7-beta.1.md); środowisko właściciela niepotwierdzone.

## 0.7.8-beta.1 — current public prerelease / bieżące wydanie beta

### English

Published 1 January 2027 after explicit owner approval, on the default beta branch. Exact source and tag `141cfd1a24c5ce71684a12113a0833d46e4b7596`. [Prerelease](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1); image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, multiarchitecture index `sha256:97aa0372b73a22c72cb1868cc67172c6783bf253c8303bce6a20ce9667f1a533`. The 0.7.7-beta.1 release and index `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d` are unchanged for rollback. No promotion of main, stable or latest.

- [Exact source verification](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53114207100): 174 deterministic tests, real-browser scripts and AMD64/ARM64 container smokes passed. The separate live-catalog job failed with MusicBrainz HTTP 503; live availability is not certified.
- [Image audit and publication](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53114265913): both architectures, privacy, SBOM, registry configuration/rootfs and anonymous pulls verified. Zero Critical; Grype matches per architecture: 51 High, 108 Medium, 21 Low, 2 Negligible. Not vulnerability-free.
- [Beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53115476891) check and publish jobs passed on the release commit. The live pages and their capture hashes were not fetched independently (the working environment cannot reach the site).
- [Upgrade guide](DEPLOYMENT-0.7.8-beta.1.md). The guarded command was not run on a real installation; owner runtime not verified.

- Scheduled organizing of recognized albums in the second Automation tab; see [PLAN](PLAN.md). The upgrade guard now requires both automations to be paused. `docs/drain-existing-beta.py` now pauses both automations and cancels a pending cycle before an upgrade.
- Local evidence, synthetic audio only: 174 deterministic tests and all eight real-browser scripts passed, including the new `tests/ui_organizer_automation.py` (report-only cycle, confirmed rename of actual files, settings after reload, 390 px, Undo not redone).
- Not tested: a real library, Docker images locally, live MusicBrainz. Owner acceptance on copies pending.

### Polski

Opublikowano 1.01.2027 po jawnej zgodzie właściciela, na domyślnej gałęzi beta. Dokładny kod i tag `141cfd1a24c5ce71684a12113a0833d46e4b7596`. [Wydanie](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1); obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, indeks wieloarchitekturowy `sha256:97aa0372b73a22c72cb1868cc67172c6783bf253c8303bce6a20ce9667f1a533`. Wydanie 0.7.7-beta.1 i indeks `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d` bez zmian, do wycofania. Bez awansu main, stable i latest.

- [Weryfikacja dokładnej rewizji](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53114207100): 174 testy deterministyczne, skrypty rzeczywistej przeglądarki i smoke kontenerów AMD64/ARM64 PASS. Osobny live-catalog FAIL z powodu HTTP 503 z MusicBrainz; dostępność live niepotwierdzona.
- [Audyt i publikacja obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53114265913): obie architektury, prywatność, SBOM, konfiguracja/warstwy rejestru i anonimowe pobrania zweryfikowane. Zero Critical; dopasowania Grype na architekturę: 51 High, 108 Medium, 21 Low, 2 Negligible. Nie deklarujemy braku podatności.
- [Strona beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53115476891): testy i publikacja PASS na rewizji wydania. Stron live i hashy ich zrzutów nie sprawdzono niezależnie (środowisko pracy nie ma dostępu do strony).
- [Instrukcja aktualizacji](DEPLOYMENT-0.7.8-beta.1.md). Bloku chronionego nie uruchomiono na rzeczywistej instalacji; środowisko właściciela niepotwierdzone.

- Cykliczne porządkowanie rozpoznanych albumów w drugiej zakładce Automatyzacji; zob. [PLAN](PLAN.md). Zabezpieczenie aktualizacji wymaga teraz wstrzymania obu automatyzacji. `docs/drain-existing-beta.py` wstrzymuje teraz obie automatyzacje i przed aktualizacją anuluje oczekujący cykl.
- Dowody lokalne, wyłącznie syntetyczne audio: 174 testy deterministyczne i wszystkie osiem skryptów rzeczywistej przeglądarki PASS, w tym nowy `tests/ui_organizer_automation.py` (cykl tylko z raportem, potwierdzona zmiana nazw rzeczywistych plików, ustawienia po odświeżeniu, 390 px, brak ponowienia po cofnięciu).
- Nie sprawdzono: prawdziwej biblioteki, obrazów Docker lokalnie, MusicBrainz na żywo. Odbiór właściciela na kopiach jeszcze przed nami.

## 0.7.8-beta.1 interface refresh / Odświeżenie interfejsu

### English

1 January 2027: at the owner's request the published image was rebuilt without a version change.

- Spacing in both Automation tabs and between the Tags and Artwork tiles, neutral example names, a note that a paused automation runs its next cycle only after resuming, and Library organizer in the Library menu section.
- Exact source `3aba038907083d8aa19e122c7ed90ae70b01fc26`; image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, index `sha256:cf021232d9687812ca66c1bd3252747de5611dd8badf7445226d2b16114488a4`. Previous 0.7.8-beta.1 index `sha256:97aa0372b73a22c72cb1868cc67172c6783bf253c8303bce6a20ce9667f1a533` and the original tag are unchanged.
- [Verification](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53117275944): 174 deterministic tests, real-browser scripts and AMD64/ARM64 container smokes passed. The first ARM64 container did not become healthy in time; the same revision passed on retry. Live MusicBrainz failed separately.
- [Image audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53117281115), second attempt after that CI failure: both architectures, privacy, SBOM, registry content and anonymous pulls passed; zero Critical, 51 High, 108 Medium, 21 Low, 2 Negligible matches per architecture.
- [Beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53119707328) check and publication passed. Live pages not fetched independently; owner runtime not verified. [Upgrade guide](DEPLOYMENT-0.7.8-beta.1.md).

### Polski

1.01.2027: na prośbę właściciela opublikowany obraz przebudowano bez zmiany wersji.

- Odstępy w obu zakładkach Automatyzacji i między kafelkami Tagi i Okładka, neutralne przykładowe nazwy, informacja, że wstrzymany automat ruszy dopiero po wznowieniu, oraz Organizacja biblioteki w sekcji Biblioteka w menu.
- Dokładny kod `3aba038907083d8aa19e122c7ed90ae70b01fc26`; obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, indeks `sha256:cf021232d9687812ca66c1bd3252747de5611dd8badf7445226d2b16114488a4`. Poprzedni indeks 0.7.8-beta.1 `sha256:97aa0372b73a22c72cb1868cc67172c6783bf253c8303bce6a20ce9667f1a533` i pierwotny tag bez zmian.
- [Weryfikacja](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53117275944): 174 testy deterministyczne, skrypty rzeczywistej przeglądarki i smoke kontenerów AMD64/ARM64 PASS. Pierwszy kontener ARM64 nie uzyskał na czas stanu healthy; ta sama rewizja przeszła po ponowieniu. Rzeczywisty MusicBrainz osobny FAIL.
- [Audyt obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53117281115), druga próba po tym błędzie CI: obie architektury, prywatność, SBOM, zawartość rejestru i anonimowe pobrania PASS; zero Critical, 51 High, 108 Medium, 21 Low, 2 Negligible na architekturę.
- [Strona beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53119707328): testy i publikacja PASS. Stron live nie sprawdzono niezależnie; środowisko właściciela niepotwierdzone. [Instrukcja aktualizacji](DEPLOYMENT-0.7.8-beta.1.md).

## 0.7.8-beta.1 selection and compilation refresh / Odświeżenie zaznaczenia i składanek

EN: Published 1 January 2027 by owner decision without a version change. Exact source `046f4f2d25af47c54fb25fcb941f38222352da3f`, current image index `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757`; previous index `sha256:cf021232d9687812ca66c1bd3252747de5611dd8badf7445226d2b16114488a4` unchanged. [Verification](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53120070553) passed for tests and both containers, live MusicBrainz failed separately. [Image audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53120312538) passed: zero Critical, 51 High, 108 Medium, 21 Low, 2 Negligible matches per architecture. [Beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53121261633) passed. Live pages and owner runtime not verified.

Two fixes from browser QA: an unchecked file stays unchecked after an album save, and compilations in folders with a year keep Various Artists (hint version 5, corrected by the next scan; confirmed albums are preserved). Local evidence on synthetic audio: 175 deterministic tests and all eight real-browser scripts passed; the new browser test fails on the previous code.

PL: Opublikowano 1.01.2027 decyzją właściciela, bez zmiany wersji. Dokładny kod `046f4f2d25af47c54fb25fcb941f38222352da3f`, bieżący indeks obrazu `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757`; poprzedni indeks `sha256:cf021232d9687812ca66c1bd3252747de5611dd8badf7445226d2b16114488a4` bez zmian. [Weryfikacja](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53120070553): testy i oba kontenery PASS, rzeczywisty MusicBrainz osobny FAIL. [Audyt obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53120312538) PASS: zero Critical, 51 High, 108 Medium, 21 Low, 2 Negligible na architekturę. [Strona beta Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53121261633) PASS. Stron live i środowiska właściciela nie sprawdzono.

Dwie poprawki z testów w przeglądarce: odznaczony plik pozostaje odznaczony po zapisie albumu, a składanki w folderach z rokiem zachowują Various Artists (wersja wskazówek 5, poprawia następny skan; potwierdzone albumy bez zmian). Dowody lokalne na syntetycznym audio: 175 testów deterministycznych i wszystkie osiem skryptów rzeczywistej przeglądarki PASS; nowy test przeglądarkowy nie przechodzi na poprzednim kodzie.

## Asynchronous review saves (DEV) / Asynchroniczny zapis weryfikacji (DEV)

EN: 2 January 2027, DEV only, not a released image. Save and next now opens the next review album after exact single-album job acceptance, rather than waiting for completion. The durable worker queue, write confirmations, readback and Undo are unchanged. Rejected/duplicate/stale submissions do not advance. Background page prefetch preserves review order; session-local pending count and failure links identify unfinished or unverified writes, while Jobs and History remain durable across reloads. Ordinary Save still waits for write verification.

Local evidence: Vite build PASS; 175 deterministic tests passed and one Docker Compose-dependent test skipped (176 total, including the two modules rerun after materializing their deployment helper). Real Chromium `ui_review_flow.py` PASS (mobile defer/review, ordered page boundary, unchecked file persistence, three queued album writes while the first is held, rejected enqueue stays on the album, later failure links back to the affected album). All library/audio fixtures were disposable synthetic silence. CI, container/image audit, live catalog and owner runtime acceptance not yet verified; beta/stable/latest remain unchanged.

PL: 2.01.2027, wyłącznie DEV, bez publikacji obrazu. Zapisz i następny otwiera kolejny album po przyjęciu dokładnego zlecenia dla jednego albumu, nie po zakończeniu zapisu. Trwała kolejka workera, zgoda na zapis, odczyt kontrolny i cofanie bez zmian. Odrzucone, zdublowane lub nieaktualne zlecenie nie przechodzi dalej. Wczytywanie stron w tle zachowuje kolejność weryfikacji; licznik w sesji i odnośniki błędów wskazują niezakończone lub niepotwierdzone zapisy, a Zadania i Historia pozostają trwałe po odświeżeniu. Zwykły zapis nadal czeka na weryfikację.

Dowody lokalne: build Vite PASS; 175 testów deterministycznych zaliczonych, jeden zależny od Docker Compose pominięty (176 łącznie, w tym ponownie uruchomione dwa moduły po pobraniu ich skryptu wdrożeniowego). Rzeczywisty Chromium `ui_review_flow.py` PASS (mobile, odłożenie i weryfikacja, granica stron, zachowanie odznaczonego pliku, trzy zlecone zapisy przy zatrzymanym pierwszym, odrzucone zlecenie pozostawia album, późniejszy błąd wskazuje album). Wyłącznie jednorazowe dane syntetyczne — cisza. CI, audyt kontenera/obrazu, rzeczywisty katalog i odbiór właściciela niepotwierdzone; beta/stable/latest bez zmian.

CI follow-up (2 January): run the exact same synthetic Compose checks on native AMD64 and ARM64 runners; collect health and container logs before cleanup if a failure occurs. The external MusicBrainz live catalog is reported separately; no test or privacy gates have been removed.

Kontrola CI (2.01): te same syntetyczne testy Compose uruchamiane na natywnych runnerach AMD64 i ARM64; w razie błędu zapis zdrowia i logów przed sprzątaniem. Test zewnętrznego katalogu MusicBrainz jest raportowany osobno; żadna bramka testowa ani prywatności nie została usunięta.

2 January: reproduced a page-boundary race by delaying the successor-page request. The prefetch snapshot now completes before defer or queued apply changes list membership; it never waits for a file write. The controlled Chromium regression failed on the previous code and passed after the fix, along with mobile defer, file selection and three durable queued writes. Native AMD64/ARM64 direct-export archive audits and Compose passed in CI 53293369548 before this source fix; the corrected revision requires its own CI and audit.

2.01: odtworzono wyścig na granicy stron przez opóźnienie żądania następnej strony. Snapshot poprzedza teraz odłożenie lub kolejny zapis, bez oczekiwania na zapis plików. Kontrolowany test Chromium nie powiódł się na poprzednim kodzie i przeszedł po poprawce, wraz z odłożeniem mobile, zaznaczeniem plików i trzema trwałymi zapisami w kolejce. Natywne AMD64/ARM64: audyt bezpośrednio eksportowanego archiwum i Compose PASS w CI 53293369548 przed poprawką kodu; skorygowana rewizja wymaga własnego CI i audytu.

## Verified beta refresh — 2 January 2027 / Zweryfikowane odświeżenie bety — 2.01.2027

EN: Published the faster Save and next queue with the page-boundary race regression fixed, without a version increment. Exact source `4e1c1896345ab61e6d056068697ebf95db558ad0`, index `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd`; previous index `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757` remains available for rollback. [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53294163902): deterministic/runtime browser test and both native Compose architectures PASS; separate live MusicBrainz catalog request failed (provider unavailable). [Release audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53294621259): both audited images, smoke, private-data inspection, SBOM, zero Critical gate and anonymous pulls PASS. Version 0.7.8-beta.1, original source tag retained; no stable promotion. See [guarded deployment](DEPLOYMENT-0.7.8-beta.1.md). Owner deployment remains unverified.

PL: Opublikowano szybszy Zapisz i następny z naprawą wyścigu na granicy stron, bez podniesienia wersji. Dokładna rewizja `4e1c1896345ab61e6d056068697ebf95db558ad0`, indeks `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd`; poprzedni `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757` pozostaje do wycofania. [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53294163902): testy deterministyczne, przeglądarkowe i natywne Compose obu architektur PASS; osobny test katalogu MusicBrainz nie przeszedł (niedostępność dostawcy). [Audyt wydania](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53294621259): oba obrazy, smoke, prywatność, SBOM, bramka zero Critical i anonimowe pobrania PASS. Wersja 0.7.8-beta.1 i pierwotny tag kodu bez zmian, bez awansu stable. Zobacz [chronione wdrożenie](DEPLOYMENT-0.7.8-beta.1.md). Wdrożenie u właściciela niepotwierdzone.

Deployment follow-up / Korekta wdrożenia (2 January / 2.01): the guarded update command now uses the verified GHCR version tag instead of the local synthetic tag, so Dozzle can discover subsequent image updates. The immutable digest, graceful drain, complete private data backup, runtime identity validation and rollback logic are retained. The wrapper and exact blob/argument checks were tested with mocked Docker calls; actual host recreation is still to be verified. No image rebuild or version change. / Blok zachowuje oficjalny tag GHCR zamiast lokalnego, aby Dozzle widział aktualizacje. Niezmienny digest, bezpieczne opróżnienie kolejki, pełna prywatna kopia danych, kontrola tożsamości i wycofanie bez zmian. Wrapper i kontrole blob/argumentów przetestowano na atrapach Dockera; rzeczywiste odtworzenie na hoście do potwierdzenia. Bez nowej budowy i wersji.


Owner runtime acceptance / Odbiór właściciela (2 January / 2.01, 13:33 CET): NASTY healthy, official GHCR version tag, running image and local tag ID identical; OCI revision `4e1c1896345ab61e6d056068697ebf95db558ad0`. Portainer configuration is in a root-owned volume, so the guarded helper did not recreate it; the already-current runtime was confirmed directly via Docker inspect. No additional permission changes or deployment required. / NASTY healthy, oficjalny tag GHCR, zgodne ID działającego obrazu i tagu; rewizja potwierdzona. Helper nie odtworzył kontenera z powodu uprawnień wolumenu Portainera; bieżący obraz potwierdzono bezpośrednio. Bez dodatkowych zmian uprawnień ani wdrożenia.


## Quiet queued-write feedback — DEV / Czytelne komunikaty kolejki — DEV

EN: Owner request, 2 January 2027. Queue acceptance is confirmed immediately; the pending count is shown during review. Completed and failed jobs remain in durable Jobs and exact-job History, identified by album name, without accumulated global error cards. Ordinary Save retains synchronous verification and actual submission errors remain visible. Vite build PASS; real Chromium mobile PL and desktop EN review regression PASS (three queued writes, first fails, two succeed, no stacked error cards, exact-job history and durable status); all three focused backend review tests PASS. Public beta image unchanged pending CI and release audit.

PL: Zlecenie właściciela, 2.01.2027. Przyjęcie do kolejki jest potwierdzane od razu; podczas weryfikacji widoczny jest licznik. Wyniki zapisów udanych i nieudanych pozostają w trwałych Zadaniach oraz Historii konkretnego zadania wraz z nazwą albumu, bez kumulowania globalnych kart błędów. Zwykły zapis nadal czeka na weryfikację, a rzeczywiste błędy przyjmowania zleceń pozostają widoczne. Build Vite PASS; rzeczywisty Chromium mobile PL i desktop EN PASS (trzy zapisy, jeden błąd, dwa sukcesy, brak stosu kart, dokładna Historia zadania i trwały status); trzy testy backendu weryfikacji PASS. Obraz publicznej bety bez zmian do zakończenia CI i audytu wydania.

## Published quiet queued-write refresh / Publikacja czytelnych komunikatów kolejki — 2 January 2027 / 2.01.2027

EN: Public beta `0.7.8-beta.1` refreshed without a version increment; no stable promotion. Revision `8bb2c64440f68761c3fd3640b699d900e4ec626b`, immutable AMD64/ARM64 index `sha256:b4edd34a8ad853ed1d359e1d3ca6ba25ea6806eba722ea611c3764c663fe8e71`, previous verified index `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd` retained for rollback. [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53298951136): all four jobs including live catalog PASS. [Release audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53300537506): build, privacy, Compose, SBOM, zero Critical, anonymous re-pulls and publication PASS; independently verified public registry index and OCIs on both architectures. Review confirms queue admission and pending count, terminal results in durable Jobs/History. Owner reported successful deployment at 14:19 CET; independent runtime revision/health and functional acceptance remain pending. See [guarded deployment](DEPLOYMENT-0.7.8-beta.1.md).

PL: Odświeżono publiczną betę `0.7.8-beta.1` bez podnoszenia wersji i awansu stable. Rewizja `8bb2c64440f68761c3fd3640b699d900e4ec626b`, niezmienny indeks AMD64/ARM64 `sha256:b4edd34a8ad853ed1d359e1d3ca6ba25ea6806eba722ea611c3764c663fe8e71`, poprzedni `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd` do wycofania. [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53298951136): wszystkie cztery zadania, także katalog, PASS. [Audyt wydania](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53300537506): build, prywatność, Compose, SBOM, zero Critical, anonimowe pobrania i publikacja PASS; niezależnie zweryfikowano indeks publiczny oraz OCI obu architektur. Weryfikacja potwierdza kolejkę i licznik, wyniki końcowe w trwałych Zadaniach/Historii. Właściciel potwierdził udaną aktualizację o 14:19 CET; niezależna weryfikacja rewizji/health i odbiór funkcjonalny oczekują. Zobacz [chronione wdrożenie](DEPLOYMENT-0.7.8-beta.1.md).


**Owner deployment / Wdrożenie właściciela (2 January / 2.01.2027, 14:19 CET):** The owner reported executing the safe drain block first, then upgrading SPDsongtag through Dozzle successfully. Functional acceptance will be performed later; the two new checks for queue notification/count and exact-job success/failure in Jobs/History were appended to the owner's Google Tasks checklist. This is owner-reported deployment, not a new independent Docker inspect; no backup completion, health or runtime digest is asserted without evidence. / Właściciel potwierdził wykonanie najpierw bloku bezpiecznego zatrzymania zadań, następnie poprawną aktualizację przez Dozzle. Odbiór funkcjonalny później; dopisano dwa testy potwierdzenia kolejki/licznika oraz wyniku sukces/błąd w Zadaniach i Historii konkretnego albumu. To relacja właściciela, nie nowy niezależny Docker inspect; nie potwierdzamy kopii, health ani digestu działającego kontenera bez dowodu.


## Owner acceptance — 2 January 2027 / Odbiór właściciela — 2 stycznia 2027

**English:** On 2 January 2027 at 16:34 CET, the owner’s checklist for **0.7.8-beta.1** contains one completed and nine open items.

- [x] Current deployed image: GHCR tag, container health and retained settings checked by the owner.

This records the owner’s acceptance of that specific check. It does not establish a fresh independent runtime digest or acceptance of the queued-write, History, tagging or automation functions yet. No promotion or image rebuild is required for this documentation record.

**Polski:** 2 stycznia 2027 r. o 16:34 CET lista odbiorowa **0.7.8-beta.1** zawiera jedną ukończoną i dziewięć otwartych pozycji.

- [x] Bieżący wdrożony obraz: tag GHCR, health kontenera i zachowanie ustawień sprawdzone przez właściciela.

Wpis dokumentuje odbiór tego konkretnego testu przez właściciela. Nie jest nowym niezależnym odczytem digestu działającego obrazu ani odbiorem kolejki zapisów, Historii, tagowania i automatyzacji. Bez awansu wydania ani ponownego budowania obrazu.

### DEV — compact album cards and batch review (2 January 2027)
EN: Owner-approved card layout implemented for dashboard/library/review. Clicking the card or desktop row opens its album; selection is independent. Review displays the highest-scoring candidate in a read-only preview. Explicit confirmation queues each checked album with an available candidate, limited to selected rows on the current page; no write, permanent selection or artwork embedding occurs before confirmation. Bulk acceptance writes tags only, and the original artwork workflow remains separate. Current-candidate revision, mapped file IDs, duplicate requests and exact job scopes are validated in an atomic transaction. Existing durable job/history/Undo workflow remains intact. Not a published container.
QA: Vite build passed; 177 backend tests (176 passed, one skipped); targeted batch API test passed after the final exact-file-scope assertion. Real Chromium: compact cards at 320/390 px, page-local selection and batch confirmation with worker gated, desktop row click, queued next/defer, pagination, unchecked-file retention and exact-job outcomes passed (the queue test was rerun in a fresh browser after a local browser startup timeout). Mobile report regression passed at 320/360/390/430/1440 px, PL/EN and six report categories.

PL: Zatwierdzony układ kafli dashboardu/biblioteki/weryfikacji wdrożony. Kliknięcie kafla lub wiersza desktopowego otwiera album, niezależnie od zaznaczenia. Weryfikacja pokazuje najwyżej ocenioną propozycję w podglądzie bez zapisu. Jawne potwierdzenie kolejkuje każdy zaznaczony album z dopasowaniem, wyłącznie w zakresie bieżącej strony; przed potwierdzeniem nie ma zapisu ani trwałego wyboru wydania. Akceptacja zbiorcza dotyczy tagów, okładki wybiera się osobno. Rewizja propozycji, identyfikatory dopasowanych plików, duplikaty i dokładne zakresy zadań są walidowane w atomowej transakcji. Trwała kolejka, historia i cofanie pozostają bez zmian. Obraz nieopublikowany.
QA: build Vite poprawny; 177 testów backendu (176 zaliczonych, jeden pominięty); test API partii zaliczony po końcowym sprawdzeniu dokładnego zakresu plików. Rzeczywisty Chromium: kafle 320/390 px, zaznaczenie bieżącej strony i potwierdzanie zbiorcze podczas wstrzymanego workera, kliknięcie wiersza desktopowego, zapis-następny/odłożenie, paginacja, zachowanie odznaczonych plików i wynik konkretnego zadania zaliczone (test kolejki ponowiony w świeżej przeglądarce po lokalnym timeout startu). Regresja mobilna zaliczona dla 320/360/390/430/1440 px, PL/EN i sześciu kategorii raportów.

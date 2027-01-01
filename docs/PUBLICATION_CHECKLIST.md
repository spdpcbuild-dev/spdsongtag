# Release checklist / Lista przed publikacją

## English — 0.7.6-beta.1, published 2026-12-30
- [x] Fresh private and public beta CI: deterministic/integration/browser tests; AMD64 + ARM64 builds and Compose smokes.
- [ ] Independent owner acceptance on copies: scan/assignment, tag/artwork, rename/undo, cancel/pause/recovery and mobile; required before stable.
- [ ] Live catalog works: external MusicBrainz check returned TLS timeout/HTTP 503; documented, not certified.
- [x] Reviewed clean source/history; no legacy package or private infrastructure exposure in public snapshot.
- [x] Actual local/registry image layers, configuration, privacy audit, both-architecture SBOM, dependency inventory and vulnerability scan; zero critical matches. Remaining High and other findings documented; corresponding-source/license obligations require ongoing review, not a legal assertion.
- [x] Both audited platform manifests and index re-pulled anonymously; approved prerelease and new clean GHCR package published, never latest.
- [x] Actual EN/PL × light/dark screenshots inspected; browser responsive/theme/language checks passed and all 28 deployed assets match SHA-256. GitHub Pages live.

## Polski — 0.7.6-beta.1, publikacja 30.12.2026
- [x] Świeże CI prywatne i publiczne: testy deterministyczne/integracyjne/przeglądarkowe, obrazy AMD64 + ARM64 i smoke Compose.
- [ ] Niezależny odbiór właściciela na kopiach: skan/przypisanie, tagi/okładki, rename/undo, anulowanie/pauza/odzyskiwanie i mobile; wymagany przed stable.
- [ ] Rzeczywisty katalog działa: test MusicBrainz zwrócił timeout TLS/HTTP 503; opisano ograniczenie, działanie usługi niepotwierdzone.
- [x] Sprawdzone czyste źródło i historia, bez ujawnienia prywatnej infrastruktury i historycznego pakietu.
- [x] Audyt lokalnych i rejestrowych warstw/konfiguracji/prywatności, SBOM, inwentarz zależności oraz skan obu architektur; zero krytycznych dopasowań. Pozostałe High i inne opisane; dalsza weryfikacja obowiązków źródłowych/licencyjnych, bez deklaracji prawnej.
- [x] Anonimowo pobrano oba zaudytowane obrazy i indeks; opublikowano zatwierdzony prerelease i nowy pakiet GHCR, bez latest.
- [x] Rzeczywiste zrzuty EN/PL jasny/ciemny, przeglądarkowy test responsywności, motywu i języka; wszystkie 28 wdrożonych zasobów zgodne z SHA-256. GitHub Pages działa.

[Release / Wydanie](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.6-beta.1) · [Verification / Weryfikacja](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52801866889) · [Anonymous pull / Anonimowy pull](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52803543528) · [Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52806476098)

## English — 0.7.7-beta.1, published 2026-12-31
- [x] 164 tests and real browser regression; exact source AMD64/ARM64 build + Compose smoke.
- [x] Audit/SBOM, privacy and anonymous registry pulls; zero Critical, remaining advisory matches documented in STATUS.
- [x] New approved prerelease, source tag and image index; previous release/index unchanged, no latest.
- [x] Both site versions, four theme/language variants, all 28 live screenshot hashes verified.
- [ ] Independent owner acceptance on copies and live MusicBrainz availability (HTTP 503 during CI); required before stable.

## Polski — 0.7.7-beta.1, publikacja 31.12.2026
- [x] 164 testy i rzeczywista przeglądarka, build AMD64/ARM64 i smoke Compose dokładnej rewizji.
- [x] Audyt/SBOM, prywatność, anonimowe pobrania rejestru; zero Critical, pozostałe dopasowania w STATUS.
- [x] Nowy zatwierdzony prerelease, tag kodu i indeks obrazu; poprzednie zachowane, bez latest.
- [x] Obie wersje strony, cztery warianty motyw/język, wszystkie 28 hashy zrzutów live zweryfikowane.
- [ ] Niezależny odbiór właściciela na kopiach i dostępność MusicBrainz (HTTP 503 w CI); przed stable.

[Release / Wydanie](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.7-beta.1) · [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912715642) · [Audit / Audyt](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52912752538) · [Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52914123052)

## English — 0.7.8-beta.1, published 2027-01-01
- [x] 174 tests and real browser regression; exact source AMD64/ARM64 build + Compose smoke.
- [x] Audit/SBOM, privacy and anonymous registry pulls; zero Critical, remaining matches in STATUS.
- [x] New approved prerelease, source tag and image index; previous release/index unchanged, no latest.
- [x] Pages check and publish jobs passed on the release commit.
- [ ] Independent fetch of the live site and its 28 capture hashes.
- [ ] Owner acceptance on copies and live MusicBrainz availability (HTTP 503 during CI); required before stable.

## Polski — 0.7.8-beta.1, publikacja 1.01.2027
- [x] 174 testy i rzeczywista przeglądarka, build AMD64/ARM64 i smoke Compose dokładnej rewizji.
- [x] Audyt/SBOM, prywatność, anonimowe pobrania rejestru; zero Critical, pozostałe dopasowania w STATUS.
- [x] Nowy zatwierdzony prerelease, tag kodu i indeks obrazu; poprzednie zachowane, bez latest.
- [x] Testy i publikacja Pages PASS na rewizji wydania.
- [ ] Niezależny odczyt strony live i hashy jej 28 zrzutów.
- [ ] Odbiór właściciela na kopiach i dostępność MusicBrainz (HTTP 503 w CI); przed stable.

[Release / Wydanie](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1) · [CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53114207100) · [Audit / Audyt](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53114265913) · [Pages](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/53115476891)

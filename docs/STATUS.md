# SPDsongtag — status / Stan

## English

0.7.6-beta.1 is a public-source beta candidate, not production-ready. Initial clean-source verification passed deterministic unit/integration tests, real browser smoke, AMD64/ARM64 container smoke and product website checks. The separate live MusicBrainz catalog request encountered TLS connection timeout (earlier HTTP 503), so live service integration is not certified.

Runtime base selected: pinned Python 3.12 Alpine 3.25 with current OS updates and minimum patched Kerberos, SQLite and BusyBox packages. Both architectures passed private candidate build, fpcalc 1.6.2, synthetic Compose smoke including RO/RW and guarded recreation, image privacy checks, SBOM, and the critical vulnerability gate (zero critical matches). Grype reported 53 High, 108 Medium, 21 Low and 2 Negligible matches per architecture on that candidate; these are package/advisory matches, not unique vulnerabilities. Three High Starlette advisories have upstream fixes; one affects file serving and the others form parsing / Windows. An API dependency upgrade needs full regression testing. Use only a trusted LAN or VPN, not direct public Internet exposure, and test on copies. No claim of vulnerability-free software. Final public-source build, registry pull verification, release and Pages remain pending until verified.

## Polski

0.7.6-beta.1 to kandydat beta z publicznym kodem, nie wersja produkcyjna. Pierwsze CI czystego kodu zaliczyło testy jednostkowe/integracyjne, przeglądarkowe, smoke kontenerów AMD64/ARM64 i test strony. Osobny test rzeczywistego katalogu MusicBrainz zakończył się timeoutem TLS (wcześniej HTTP 503); nie potwierdzono działania usługi live.

Wybrana baza: przypięty Python 3.12 Alpine 3.25 z aktualizacjami OS i minimalnymi poprawionymi wersjami Kerberos, SQLite i BusyBox. Obie architektury zaliczyły prywatny build, fpcalc 1.6.2, syntetyczny smoke Compose z RO/RW i kontrolowanym odtworzeniem, audyt prywatności, SBOM oraz bramkę bezpieczeństwa (zero krytycznych dopasowań). Grype wskazał po 53 High, 108 Medium, 21 Low i 2 Negligible; są to dopasowania pakiet/advisory, nie unikalne podatności. Trzy High Starlette mają poprawki upstream; jedna dotyczy serwowania plików, pozostałe parsera formularzy / Windows. Aktualizacja zależności API wymaga pełnych testów regresji. Używać wyłącznie w zaufanej sieci LAN/VPN, bez bezpośredniego wystawiania do Internetu, i testować na kopiach. Brak deklaracji całkowitego braku podatności. Finalny build publicznego źródła, weryfikacja pobrania obrazu, wydanie i Pages oczekują na potwierdzenie.

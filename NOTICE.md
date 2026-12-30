# SPDsongtag — licensing and third-party notices / Licencje i informacje o zależnościach

## English (primary)

The development source is provisionally licensed under GPL-3.0-or-later; see LICENSE. This does not constitute a completed public distribution audit. The following direct dependency license identifiers were inspected from the installed development-package metadata or license files. They are not a complete SBOM or a legal conclusion.

| Component | Version | Declared license |
|---|---:|---|
| FastAPI | 0.115.14 | MIT (license file) |
| Uvicorn | 0.34.3 | BSD-3-Clause |
| HTTPX | 0.28.1 | BSD-3-Clause |
| Mutagen | 1.47.0 | GPL-2.0-or-later |
| argon2-cffi | 25.1.0 | MIT |
| Pillow | 13.0.0 | MIT-CMU |
| React / React DOM | 19.1.1 | MIT |
| Lucide React | 0.468.0 | ISC |
| Manrope (@fontsource/manrope) | 5.2.6 | OFL-1.1 |
| Vite (build tool) | 7.2.2 | MIT |
| TypeScript (build tool) | 5.9.3 | Apache-2.0 |

Python, Node (build stage only), the Alpine runtime base and system packages (including Chromaprint) have separate notices. Alpine uses the package license metadata and source recipes at https://pkgs.alpinelinux.org/ and https://gitlab.alpinelinux.org/alpine/aports; upstream Python and its bundled components retain their own notices. The per-architecture SBOM and resolved package inventory accompany the audited release. Before public image distribution, enumerate all resolved transitive dependencies and OS packages for both target architectures, preserve required copyright/license notices, verify corresponding source obligations and provider usage conditions. Record the exact base image and final artifact digests.

No music recordings or downloaded album artwork are bundled in the container. User files and artwork do not become licensed under the application license. MusicBrainz, AcoustID, CAA, Fanart.tv and Wikimedia Commons are separate services with their own terms and individual artwork rights; use them in accordance with their conditions. No recording is downloaded by the tagger. The website preview uses real application screenshots of a fictitious library, fixture-only metadata and a simple original geometric test cover.

## Polski

Kod deweloperski jest roboczo udostępniany na GPL-3.0-or-later; zobacz LICENSE. Nie oznacza to ukończonego audytu dystrybucji publicznej. Powyższa tabela zawiera identyfikatory licencji bezpośrednich zależności odczytane z zainstalowanych metadanych lub plików licencji; nie jest kompletnym SBOM ani rozstrzygnięciem prawnym.

Python, Node (tylko etap budowy), bazowy obraz Alpine i pakiety systemowe (w tym Chromaprint) mają odrębne informacje licencyjne. Metadane licencji i receptury źródłowe Alpine: https://pkgs.alpinelinux.org/ oraz https://gitlab.alpinelinux.org/alpine/aports; Python i dołączone komponenty zachowują własne noty. SBOM i inwentarz pakietów obu architektur towarzyszą audytowanemu wydaniu. Przed dystrybucją publiczną należy zinwentaryzować wszystkie rozwiązane zależności pośrednie i pakiety systemowe dla obu architektur, dołączyć wymagane informacje o prawach autorskich i licencjach, zweryfikować obowiązki dotyczące kodu źródłowego oraz warunki korzystania z usług. Zapisać dokładne digesty obrazów bazowych i finalnych.

Kontener nie zawiera nagrań muzycznych ani pobranych okładek albumów. Pliki i okładki użytkownika nie przechodzą na licencję aplikacji. MusicBrainz, AcoustID, CAA, Fanart.tv oraz Wikimedia Commons mają własne zasady korzystania i odrębne prawa do poszczególnych grafik; respektuj te warunki. Program nie pobiera nagrań. Podgląd strony używa rzeczywistych zrzutów aplikacji na fikcyjnej bibliotece, testowych metadanych oraz prostej autorskiej grafice geometrycznej.

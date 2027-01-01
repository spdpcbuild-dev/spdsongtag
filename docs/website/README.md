# Product website / Strona produktu

## English

Website copy is maintained in [content.en.md](content.en.md) and [content.pl.md](content.pl.md). Edit the Markdown headings, paragraphs and lists in both languages; the field names and counts are validated by content.mjs. The matching version entry in the root [CHANGELOG.md](../../CHANGELOG.md) supplies the release notes. The generator escapes all text; arbitrary HTML is not accepted. A beta push affecting these inputs rebuilds and publishes only after checks and an existing approved prerelease. The dev branch checks but does not publish.

The install section includes a local Docker Compose generator. Enter the data directory, one or more audio-library paths (and stable aliases for multiple mounts), IP/port, allowed hosts, UID/GID and timezone. Default RO, write-disabled and loopback; explicitly select RW and HTTPS cookies if appropriate. It uses long bind syntax and refuses missing host paths instead of creating them. Copy or download compose.yaml. This runs in the browser without sending or storing the entered paths. Create directories on the host first.
EN is default; PL at /pl/. Seven actual UI views in two languages and two themes (28 screenshots). Generate only from a disposable synthetic library; never use real personal data or recordings. The included 28 captures are from the actual 0.7.8-beta.1 build; the manifest records their source and exact hashes. Regenerate on the exact beta candidate, inspect and verify all assets, and keep the hash manifest with the version. Default build is private/noindex; public Pages require a verified beta release and current audited captures.

The public build (`SPDTAG_PUBLIC_PAGES=1`) adds Google Analytics 4 and the Search Console tag; both values are in `build.mjs` (`analytics`, `verification`). Nothing is loaded from Google before the visitor agrees (`consent.js`), and the footer has "Privacy settings" to withdraw. Keep the verification tag. The application itself has no telemetry.

```bash
npm ci --prefix frontend && npm run build --prefix frontend
pip install -r requirements.txt -c requirements.lock.txt playwright Pillow
PYTHONPATH=backend:tests python docs/website/capture-demo.py
node docs/website/build.mjs /tmp/spdsongtag-site
node docs/website/check.mjs /tmp/spdsongtag-site
python docs/website/browser-check.py /tmp/spdsongtag-site
```

## Polski

Treść witryny znajduje się w [content.en.md](content.en.md) i [content.pl.md](content.pl.md). Edytuj nagłówki, akapity i listy Markdown w obu językach; nazwy i liczby pól weryfikuje content.mjs. Notatki wydania pobierane są z wpisu bieżącej wersji w [CHANGELOG.md](../../CHANGELOG.md). Treść jest bezpiecznie kodowana, dowolny HTML nie jest interpretowany. Push na beta dotyczący źródeł treści przebudowuje i publikuje stronę dopiero po testach i istnieniu zatwierdzonego prerelease. Dev wyłącznie testuje.

Sekcja instalacji zawiera lokalny generator Docker Compose. Podaj katalog danych, jedną lub więcej bibliotek audio (stałe aliasy przy kilku mapowaniach), IP/port, dozwolone hosty, UID/GID i strefę czasową. Domyślnie RO, wyłączony zapis i loopback; RW i bezpieczne ciasteczka HTTPS wymagają jawnego wyboru. Długa składnia bind nie tworzy brakujących ścieżek. Kopiuj lub pobierz compose.yaml. Dane nie są wysyłane ani zapisywane, generator działa w przeglądarce. Utwórz katalogi na hoście przed wdrożeniem.
EN domyślnie, PL pod /pl/. Siedem rzeczywistych widoków w dwóch językach i motywach (28 zrzutów). Generuj tylko z jednorazowej syntetycznej biblioteki, bez prawdziwych danych czy nagrań. Dołączonych 28 zrzutów pochodzi z rzeczywistej wersji 0.7.8-beta.1; manifest zawiera źródło i dokładne hashe. Odśwież na dokładnym kandydacie, obejrzyj i zweryfikuj wszystkie zasoby i zachowaj manifest hashy z wersją. Domyślny build prywatny/noindex; publiczne Pages wymagają potwierdzonego wydania beta i aktualnych zaudytowanych grafik.

Publiczny build (`SPDTAG_PUBLIC_PAGES=1`) dodaje Google Analytics 4 i tag Search Console; obie wartości są w `build.mjs` (`analytics`, `verification`). Przed zgodą odwiedzającego nic nie wczytuje się z Google (`consent.js`), a „Ustawienia prywatności” w stopce pozwalają ją wycofać. Tagu weryfikacyjnego nie usuwać. Sama aplikacja nie ma telemetrii.

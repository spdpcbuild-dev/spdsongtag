# SPDsongtag — roadmap / Plan

## English

Version 0.7.8-beta.1 is the current published beta prerelease. Separate stable and beta releases; use exact tested source and immutable image digests. The goal is self-hosted library organization: scan, identify albums, inspect evidence, preview tag/artwork and filename/folder changes, explicitly apply, read back and undo. Default read-only music and write-disabled. Automation is opt-in and limited to chosen scopes; filename/folder organization is manual or, by separate opt-in (0.7.8), scheduled for recognized albums only. No audio download or hosted streaming.

Acceptance: synthetic tests and full browser scenarios; copied-library scan, recognition, manual assignment, artwork, rename and undo; pause/cancel and abrupt restart; both languages/themes/mobile; real provider connectivity; both architecture image audits, SBOM, dependency/OS notices and vulnerability review. No stable/main/latest promotion without separately verified acceptance. Keep source, package and product-site publication separate. Before stable: resolve live MusicBrainz connectivity, perform owner acceptance on copies, upgrade the Starlette/FastAPI dependency with full regression testing, review remaining High findings and corresponding source obligations.

Website maintenance: canonical product copy is in `docs/website/content.en.md` and `content.pl.md`; current release notes are compiled from the matching `CHANGELOG.md` entry. Update both languages together. Test the local Compose generator including multiple libraries and safely escaped paths; beta Pages automatically deploy only after checks and an approved prerelease.

## Polski

Wersja 0.7.8-beta.1 jest bieżącym opublikowanym wydaniem testowym beta. Oddziel wydanie stabilne od beta; używaj dokładnego kodu i niezmiennych digestów. Cel: własny organizer biblioteki, skan, identyfikacja albumów, weryfikacja dowodów, podgląd tagów/okładek oraz zmian nazw plików/katalogów, jawny zapis, odczyt kontrolny i cofnięcie. Domyślnie tylko odczyt, zapis wyłączony. Automat wymaga aktywacji i zakresów, organizator działa ręcznie albo, po osobnym włączeniu (0.7.8), cyklicznie wyłącznie dla rozpoznanych albumów. Bez pobierania nagrań lub streamingu.

Odbiór: testy syntetyczne i rzeczywista przeglądarka, skan i rozpoznawanie na kopii, ręczne przypisanie, okładki, zmiany nazw i cofanie; pauza/anulowanie i restart awaryjny; oba języki/motywy/mobile; połączenie z rzeczywistym dostawcą; audyt obrazów obu architektur, SBOM, licencje i podatności. Awans stable/main/latest wyłącznie po osobnym odbiorze. Publikacja kodu, pakietu i strony to oddzielne czynności. Przed stable: potwierdzić połączenie z MusicBrainz, odbiór właściciela na kopiach, aktualizować Starlette/FastAPI z pełną regresją, przejrzeć pozostałe High i obowiązki udostępnienia źródeł.

Utrzymanie strony: źródło opisów produktu to `docs/website/content.en.md` i `content.pl.md`, a notatki bieżącego wydania pochodzą z pasującego wpisu `CHANGELOG.md`. Aktualizuj oba języki równolegle. Testuj generator Compose, wiele bibliotek i bezpiecznie kodowane ścieżki; beta Pages wdraża się automatycznie po testach i istnieniu zatwierdzonego prerelease.

## Automation clock / Godzina automatyzacji

EN: Implemented and verified optional persisted local start time, DST, manual Run now, pause, restart and disabled legacy mode in 0.7.6-beta.1 refresh. [Source CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857224795) and [image audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857710609) passed deterministic and image gates; live catalog remains uncertified. Next: owner acceptance on copies, including scheduled starts and pause/resume, before stable promotion.

PL: W odświeżeniu 0.7.6-beta.1 wdrożono i zweryfikowano trwałą opcjonalną godzinę lokalną, zmianę czasu, „Uruchom teraz”, pauzę, restart i dotychczasowy tryb bez godziny. [CI kodu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857224795) oraz [audyt obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857710609) zaliczyły testy deterministyczne i bramki obrazu; rzeczywisty katalog nadal niepotwierdzony. Następnie odbiór właściciela na kopiach, w tym start harmonogramu i pauza/wznowienie, przed awansem stable.

## 0.7.7-beta — library workflow / Obsługa biblioteki

### English

Develop and verify on DEV; owner approved publication as a new beta prerelease on 31 December 2026. Preserve previous version, release and rollback digest. No stable promotion.

1. Every meaningful results-table column supports ascending and descending sorting across the full filtered dataset before pagination; active column highlighted with direction, independently persisted per table across sessions. Desktop and mobile parity. Cover controls / actions are not data columns.
2. Organizer: correct all sortable columns and recent-matches filtering/order. A successful recognized/selected/applied album and artwork/tag changes must be reflected in the organizer; use verified local or selected metadata and configured templates. Preserve identity, collision preflight, explicit preview/apply, cancellation and reversible rename.
3. Review queue: top actions Save and next (advance only after confirmed successful save; on error stay on same album), Defer for now (no tag/file mutation; persist reversible deferred state and advance). Preserve current filtering, sort and search; avoid missed rows as the queue shrinks. Desktop and mobile.
4. Extend existing Library → Albums status dropdown with Deferred, not a new page. Verify all real states (all, pending, confident matches, matched, review, selected, applied, partial, unmatched, error, deferred). Filter whole library, combination with search/sorting and pagination; keep label readable on narrow screens. Deferred albums remain reviewable and reinstatable.
5. Controlled album-wide + per-track editable ID3-equivalent fields and own cover upload. Reuse existing preview, apply, write-capability, history and Undo with real field-level provenance, no automatic overwrites. Validate upload type/size, protect path and file identity, test partial failure and Undo after rename.

Acceptance: synthetic fixtures only (silent audio and generated test covers), deterministic and actual browser tests desktop/mobile EN/PL × light/dark, large paginated lists, persistence across reload/login, 20-album sequential review and organizer visibility, defer/reinstate, edits, failed save, undo and cancellation/regression; both architecture image smoke and privacy/SBOM/vulnerability audit. Update release docs and real localized product screenshots before publication. Promote beta only after the deterministic/architecture and image safety gates, per owner approval; preserve separate live-provider result.

### Polski

Prace i testy na DEV; właściciel 31.12.2026 zatwierdził publikację jako nowe wydanie beta. Zachować poprzednią wersję, release oraz digest wycofania. Bez awansu stable.

1. Każda kolumna danych tabel wyników: sortowanie rosnąco/malejąco całego wyfiltrowanego zbioru przed stronicowaniem; wyróżnienie kolorem i strzałką kierunku. Trwałe niezależne ustawienie każdej tabeli między sesjami, desktop/mobile. Przyciski operacji nie są kolumną danych.
2. Organizator: działające sortowanie, filtr i kolejność ostatnio dopasowanych albumów. Udane rozpoznanie/wybór/zapis tagów i okładek widoczne w organizatorze; wykorzystanie zweryfikowanych metadanych i szablonów użytkownika. Zachować identyfikację plików, kontrolę kolizji, jawny podgląd/zapis, anulowanie i cofanie rename.
3. Weryfikacja: u góry „Zapisz i następny” (dalej dopiero po potwierdzonym zapisie; błąd pozostawia bieżący album) oraz „Odłóż teraz” (bez zmiany tagów/plików, trwałe odwracalne odłożenie i następny album). Zachować filtr, sortowanie i wyszukiwanie, nie pomijać wierszy przy kurczącej się kolejce. Desktop/mobile.
4. W istniejącej Biblioteka → Albumy lista rozwijana statusów z „Odłożone”, bez osobnej strony. Sprawdzić wszystkie rzeczywiste kategorie: wszystkie, oczekujące, pewne dopasowania, dopasowane, do weryfikacji, wybrane wydanie, zapisane, częściowo zapisane, nierozpoznane, błąd, odłożone. Filtrowanie całej biblioteki wraz z wyszukiwaniem/sortowaniem i stronami; pełna nazwa filtra na telefonie. Odłożone nadal dostępne do ręcznej weryfikacji/przywrócenia.
5. Kontrolowana edycja metadanych całego albumu i utworów oraz własna okładka. Ten sam podgląd, zapis, uprawnienie do zapisu, historia i cofanie; jawne pochodzenie pól, bez samoczynnego nadpisywania. Walidacja pliku okładki, bezpieczeństwo ścieżki i identyfikacji, test częściowego błędu i cofania po rename.

Odbiór: wyłącznie dane syntetyczne (cisza i testowe okładki), testy deterministyczne oraz rzeczywista przeglądarka desktop/mobile EN/PL × jasny/ciemny; duże stronicowane listy, odtworzenie ustawień po relogu/reload, sekwencja 20 albumów i widoczność w organizatorze, odłożenie/przywrócenie, edycja, błąd zapisu, cofnięcie, anulowanie i regresja; smoke obu architektur oraz audyt prywatności/SBOM/podatności. Aktualizacja dokumentacji i rzeczywistych zrzutów lokalizowanych przed publikacją. Awans beta po zaliczeniu testów deterministycznych/obu architektur i bramek bezpieczeństwa obrazu, zgodnie ze zgodą właściciela; wynik dostawcy live osobno.

### Acceptance result / Wynik odbioru

EN: 0.7.7-beta.1 published 31 December 2026. All deterministic (164), browser, image and website gates passed. Separate MusicBrainz live HTTP 503; owner acceptance on copies, live-provider check and dependency vulnerability review remain before stable. See [STATUS](STATUS.md) and [deployment](DEPLOYMENT-0.7.7-beta.1.md).

PL: 0.7.7-beta.1 opublikowano 31.12.2026. Testy deterministyczne (164), przeglądarkowe, obrazu oraz strony PASS. Osobny MusicBrainz live HTTP 503; odbiór właściciela na kopiach, kontrola dostawcy i przegląd podatności przed stable. Zobacz [STATUS](STATUS.md) i [wdrożenie](DEPLOYMENT-0.7.7-beta.1.md).

## 0.7.8-beta.1 — scheduled organizing / Automatyczne porządkowanie

EN: Requested by the owner on 1 January 2027: automate folder and filename organization of already recognized artists and albums, with settings identical to the existing automation. Implemented on DEV as the second Automation tab. Own policy (`organizer_automation` setting), one `auto_organize` job per cycle on the single worker, album planned from the live index immediately before its rename through the unchanged Organizer preflight, journal and Undo. Explicit folders only, never the whole library root. Published as a new beta prerelease on 1 January 2027 after owner approval and passing release gates; see [STATUS](STATUS.md) and [deployment](DEPLOYMENT-0.7.8-beta.1.md). Preserve the 0.7.7-beta.1 release and rollback digest; no main, stable or latest promotion. Next: owner acceptance on copies.

PL: Zlecenie właściciela z 1.01.2027: automatyczne porządkowanie folderów i nazw plików już rozpoznanych artystów i albumów, z ustawieniami identycznymi jak w istniejącej automatyzacji. Wdrożone na DEV jako druga zakładka Automatyzacji. Osobna polityka (ustawienie `organizer_automation`), jedno zadanie `auto_organize` na cykl w jedynym workerze, album planowany z bieżącego indeksu tuż przed zmianą nazw przez niezmienione zabezpieczenia, dziennik i Undo organizatora. Tylko jawnie wybrane foldery, nigdy cały katalog główny. Opublikowano 1.01.2027 jako nowe wydanie beta po zgodzie właściciela i zaliczeniu bramek wydania; zob. [STATUS](STATUS.md) i [wdrożenie](DEPLOYMENT-0.7.8-beta.1.md). Zachować wydanie 0.7.7-beta.1 i digest wycofania; bez awansu main, stable i latest. Następnie odbiór właściciela na kopiach.

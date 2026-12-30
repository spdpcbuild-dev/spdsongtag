# SPDsongtag — roadmap / Plan

## English

Version 0.7.6-beta.1 is a published beta prerelease. Separate stable and beta releases; use exact tested source and immutable image digests. The goal is self-hosted library organization: scan, identify albums, inspect evidence, preview tag/artwork and filename/folder changes, explicitly apply, read back and undo. Default read-only music and write-disabled. Automation is opt-in and limited to chosen scopes; filename/folder organization is manual only. No audio download or hosted streaming.

Acceptance: synthetic tests and full browser scenarios; copied-library scan, recognition, manual assignment, artwork, rename and undo; pause/cancel and abrupt restart; both languages/themes/mobile; real provider connectivity; both architecture image audits, SBOM, dependency/OS notices and vulnerability review. No stable/main/latest promotion without separately verified acceptance. Keep source, package and product-site publication separate. Before stable: resolve live MusicBrainz connectivity, perform owner acceptance on copies, upgrade the Starlette/FastAPI dependency with full regression testing, review remaining High findings and corresponding source obligations.

Website maintenance: canonical product copy is in `docs/website/content.en.md` and `content.pl.md`; current release notes are compiled from the matching `CHANGELOG.md` entry. Update both languages together. Test the local Compose generator including multiple libraries and safely escaped paths; beta Pages automatically deploy only after checks and an approved prerelease.

## Polski

Wersja 0.7.6-beta.1 jest opublikowanym wydaniem testowym beta. Oddziel wydanie stabilne od beta; używaj dokładnego kodu i niezmiennych digestów. Cel: własny organizer biblioteki, skan, identyfikacja albumów, weryfikacja dowodów, podgląd tagów/okładek oraz zmian nazw plików/katalogów, jawny zapis, odczyt kontrolny i cofnięcie. Domyślnie tylko odczyt, zapis wyłączony. Automat wymaga aktywacji i zakresów, organizator jest wyłącznie ręczny. Bez pobierania nagrań lub streamingu.

Odbiór: testy syntetyczne i rzeczywista przeglądarka, skan i rozpoznawanie na kopii, ręczne przypisanie, okładki, zmiany nazw i cofanie; pauza/anulowanie i restart awaryjny; oba języki/motywy/mobile; połączenie z rzeczywistym dostawcą; audyt obrazów obu architektur, SBOM, licencje i podatności. Awans stable/main/latest wyłącznie po osobnym odbiorze. Publikacja kodu, pakietu i strony to oddzielne czynności. Przed stable: potwierdzić połączenie z MusicBrainz, odbiór właściciela na kopiach, aktualizować Starlette/FastAPI z pełną regresją, przejrzeć pozostałe High i obowiązki udostępnienia źródeł.

Utrzymanie strony: źródło opisów produktu to `docs/website/content.en.md` i `content.pl.md`, a notatki bieżącego wydania pochodzą z pasującego wpisu `CHANGELOG.md`. Aktualizuj oba języki równolegle. Testuj generator Compose, wiele bibliotek i bezpiecznie kodowane ścieżki; beta Pages wdraża się automatycznie po testach i istnieniu zatwierdzonego prerelease.

## Automation clock / Godzina automatyzacji

EN: Implemented and verified optional persisted local start time, DST, manual Run now, pause, restart and disabled legacy mode in 0.7.6-beta.1 refresh. [Source CI](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857224795) and [image audit](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857710609) passed deterministic and image gates; live catalog remains uncertified. Next: owner acceptance on copies, including scheduled starts and pause/resume, before stable promotion.

PL: W odświeżeniu 0.7.6-beta.1 wdrożono i zweryfikowano trwałą opcjonalną godzinę lokalną, zmianę czasu, „Uruchom teraz”, pauzę, restart i dotychczasowy tryb bez godziny. [CI kodu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857224795) oraz [audyt obrazu](https://github.com/spdpcbuild-dev/spdsongtag/actions/runs/52857710609) zaliczyły testy deterministyczne i bramki obrazu; rzeczywisty katalog nadal niepotwierdzony. Następnie odbiór właściciela na kopiach, w tym start harmonogramu i pauza/wznowienie, przed awansem stable.

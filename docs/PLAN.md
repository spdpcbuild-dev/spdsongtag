# SPDsongtag — roadmap / Plan

## English

Version 0.7.6-beta.1 is a published beta prerelease. Separate stable and beta releases; use exact tested source and immutable image digests. The goal is self-hosted library organization: scan, identify albums, inspect evidence, preview tag/artwork and filename/folder changes, explicitly apply, read back and undo. Default read-only music and write-disabled. Automation is opt-in and limited to chosen scopes; filename/folder organization is manual only. No audio download or hosted streaming.

Acceptance: synthetic tests and full browser scenarios; copied-library scan, recognition, manual assignment, artwork, rename and undo; pause/cancel and abrupt restart; both languages/themes/mobile; real provider connectivity; both architecture image audits, SBOM, dependency/OS notices and vulnerability review. No stable/main/latest promotion without separately verified acceptance. Keep source, package and product-site publication separate. Before stable: resolve live MusicBrainz connectivity, perform owner acceptance on copies, upgrade the Starlette/FastAPI dependency with full regression testing, review remaining High findings and corresponding source obligations.

## Polski

Wersja 0.7.6-beta.1 jest opublikowanym wydaniem testowym beta. Oddziel wydanie stabilne od beta; używaj dokładnego kodu i niezmiennych digestów. Cel: własny organizer biblioteki, skan, identyfikacja albumów, weryfikacja dowodów, podgląd tagów/okładek oraz zmian nazw plików/katalogów, jawny zapis, odczyt kontrolny i cofnięcie. Domyślnie tylko odczyt, zapis wyłączony. Automat wymaga aktywacji i zakresów, organizator jest wyłącznie ręczny. Bez pobierania nagrań lub streamingu.

Odbiór: testy syntetyczne i rzeczywista przeglądarka, skan i rozpoznawanie na kopii, ręczne przypisanie, okładki, zmiany nazw i cofanie; pauza/anulowanie i restart awaryjny; oba języki/motywy/mobile; połączenie z rzeczywistym dostawcą; audyt obrazów obu architektur, SBOM, licencje i podatności. Awans stable/main/latest wyłącznie po osobnym odbiorze. Publikacja kodu, pakietu i strony to oddzielne czynności. Przed stable: potwierdzić połączenie z MusicBrainz, odbiór właściciela na kopiach, aktualizować Starlette/FastAPI z pełną regresją, przejrzeć pozostałe High i obowiązki udostępnienia źródeł.

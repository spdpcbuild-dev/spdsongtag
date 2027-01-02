# SPDsongtag — Changelog / Historia zmian

## Unreleased / Niewydane (DEV)

### English
- Compact mobile album cards with larger artwork and title, file count and format together, and tag/artwork/status metrics horizontally aligned. Click the entire card or desktop row; checkboxes remain independent.
- Review defaults to the highest-scoring candidate without writing or selecting it permanently. Accept best matches confirms the proposed releases for checked albums on the current page, then creates separate durable tag jobs atomically. Artwork remains separate; stale or duplicate requests are rejected.

### Polski
- Kompaktowe kafle albumów na telefonie, większa okładka i tytuł, pliki i format obok siebie oraz tagi/okładka/status w jednym rzędzie. Klikalny cały kafel lub wiersz desktopowy; checkbox niezależny.
- Weryfikacja domyślnie wskazuje najwyżej ocenione wydanie bez zapisu. Akceptacja najlepszych dopasowań potwierdza propozycje dla zaznaczonych albumów bieżącej strony i atomowo kolejkuje osobne zadania tagów. Okładki osobno; odrzucone żądania nieaktualne lub powtórzone.

## 0.7.8-beta.1 — public beta / publiczna beta

### English
- Review: confirm acceptance of each queued write and show the pending count; completed or failed writes remain in Jobs and exact-job History, with the album name, instead of accumulating background error cards.
- Save and next queues the exact selected single-album proposals and opens the next review album without waiting for file writes; queued writes and unverified outcomes remain visible.
- Review order remains stable across page boundaries even when the next-page request is slow and albums are removed from the review list.
- Automation has a second tab, Folder and file names: scheduled organizing of already recognized albums, with the same controls as recognition (schedule, start time, pause, Run now, threshold, scope, exclusions and a cycle report).
- Off by default. A cycle first only reports what it would rename; automatic writes need a separate switch and confirmation.
- Uses the organizer's shared name templates, safety checks, history and Undo. An undone album is not renamed automatically again.
- Library organizer moved to the Library section of the side menu.
- Clearer spacing of schedule fields and name templates in both Automation tabs; neutral example names; a paused automation states that its next cycle starts only after resuming.
- Tags and Artwork tiles in the change preview no longer touch on desktop.
- A file unchecked in the album change preview stays unchecked after saving the other files.
- Compilations in folders with a year in the name keep Various Artists instead of the parent folder name; the next scan corrects unconfirmed albums.
- Renaming waits for running scans, recognition and writes; changing its settings or templates cancels a queued cycle.

### Polski
- Weryfikacja: potwierdzenie przyjęcia każdego zapisu do kolejki i licznik oczekujących; wyniki zapisów udanych lub nieudanych pozostają w Zadaniach i Historii konkretnego zadania, z nazwą albumu, bez stosu komunikatów o błędach w tle.
- Zapisz i następny kolejkuje dokładnie zaznaczone propozycje jednego albumu i otwiera następny bez oczekiwania na zapis plików; kolejka oraz niepotwierdzone wyniki pozostają widoczne.
- Kolejność weryfikacji pozostaje prawidłowa na granicy stron, nawet przy opóźnionym pobieraniu następnej strony i usuwaniu albumów z listy.
- Automatyzacja ma drugą zakładkę, Porządkowanie folderów i nazw: cykliczne porządkowanie już rozpoznanych albumów, z tymi samymi ustawieniami co rozpoznawanie (harmonogram, godzina, pauza, Uruchom teraz, próg, zakres, wykluczenia i raport cyklu).
- Domyślnie wyłączone. Cykl najpierw tylko pokazuje, co by zmienił; automatyczny zapis wymaga osobnego przełącznika i potwierdzenia.
- Korzysta ze wspólnych szablonów nazw, zabezpieczeń, historii i cofania organizatora. Cofniętego albumu automat nie zmienia ponownie.
- Organizacja biblioteki przeniesiona w menu bocznym do sekcji Biblioteka.
- Czytelniejsze odstępy pól harmonogramu i szablonów nazw w obu zakładkach Automatyzacji; neutralne przykładowe nazwy; wstrzymany automat informuje, że następny cykl ruszy dopiero po wznowieniu.
- Kafelki Tagi i Okładka w podglądzie zmian nie stykają się już na komputerze.
- Plik odznaczony w podglądzie zmian albumu pozostaje odznaczony po zapisie pozostałych plików.
- Składanki w folderach z rokiem w nazwie zachowują wykonawcę Various Artists zamiast nazwy katalogu nadrzędnego; niepotwierdzone albumy poprawi następny skan.
- Zmiana nazw czeka na trwające skany, rozpoznawanie i zapisy; zmiana ustawień lub szablonów anuluje oczekujący cykl.

## 0.7.7-beta.1 — public beta / publiczna beta

### English
- Single-album Save and Save and next directly submit the selected tag changes and artwork, without a second confirmation; bulk confirmation remains unchanged.
- Align the organizer's Cancel preview button to the right, with a clear gap from progress at mobile and desktop widths.
- Sortable result tables with independent persistent column and direction preferences.
- Organizer prioritizes recently matched albums and integrates verified metadata/file naming.
- Sequential review, deferred album filtering, and controlled manual album/track metadata and artwork editing.
- Separate beta prerelease, retaining prior version and rollback image; no stable promotion.

### Polski
- Zapis pojedynczego albumu i Zapisz i następny od razu zlecają zapis wybranych tagów i okładki, bez dodatkowego potwierdzenia; potwierdzanie operacji masowych bez zmian.
- Przycisk Przerwij podgląd wyrównany do prawej krawędzi z odstępem od paska postępu na telefonach i komputerach.
- Sortowalne tabele wyników z osobno zapamiętywaną kolumną i kierunkiem.
- Organizator priorytetyzuje ostatnio dopasowane albumy i wykorzystuje zweryfikowane metadane do nazw.
- Sekwencyjna weryfikacja, filtr odłożonych i kontrolowana ręczna edycja metadanych albumu/utworów i okładki.
- Osobne wydanie beta, poprzednia wersja i obraz wycofania zachowane; bez awansu stable.

## 0.7.6-beta.1 — public beta / publiczna beta

### English
- Added optional local automation start time, persistent clock-aligned scheduling and unchanged manual Run now behavior.
- First public beta based on the verified 0.7.6-dev application, with the mobile album score card separation.
- Durable cancellation, explicit tag writes and Undo, journaled rename/rollback, Unicode search and localized status; read-only by default.
- Published audited Alpine 3.25 container for AMD64/ARM64, anonymous pull verified, public prerelease and bilingual project site. Zero critical matches at scan time; remaining findings documented. Live MusicBrainz availability not verified.

### Polski
- Dodano opcjonalną godzinę rozpoczęcia automatyzacji, trwały harmonogram i zachowanie przyszłego cyklu przy Uruchom teraz.
- Pierwsza publiczna beta oparta na zweryfikowanej 0.7.6-dev z odstępem mobilnych kafli albumu.
- Trwałe anulowanie, jawny zapis tagów i Undo, rejestrowane zmiany nazw/cofanie, Unicode i lokalizacja statusów; domyślnie odczyt.
- Opublikowano zaudytowany obraz Alpine 3.25 AMD64/ARM64, potwierdzono anonimowy pull, wydanie prerelease i dwujęzyczną stronę. Zero krytycznych dopasowań w momencie skanu; pozostałe opisane. Dostępność MusicBrainz niepotwierdzona.

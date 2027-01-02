# Upgrade 0.7.8-beta.1 / Aktualizacja 0.7.8-beta.1

## English

Public beta, not production-ready. [Release and audit](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Refreshed 2 January 2027 with queued review saves and stable page-boundary ordering under the same version: exact source `4e1c1896345ab61e6d056068697ebf95db558ad0`, image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, immutable AMD64/ARM64 index `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd`. Original release tag `e20d8d08906a99320a7ecc71f66a164ecd5195c5` is unchanged; the previous 0.7.8-beta.1 index is `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757`. Rollback to the previous version: 0.7.7-beta.1 index `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.

After the upgrade both automations stay paused, and folder and filename organizing is off until you choose folders and enable it. Its first cycles only report; automatic renaming needs a separate confirmation.

**Portainer / existing Compose:** pause recognition automation (and organizing automation, if present), drain/cancel tasks safely and confirm the worker is idle; do not start a new job. Back up the entire persistent `/data` with the container stopped, keep previous image/digest and backup. Change only the image line to the published version (or its immutable digest); retain every existing mount, ports, environment, user and security settings. Redeploy with image pull enabled. Confirm health and version; test on copies before explicitly resuming automation. For rollback, stop only this app and restore its previous image digest and the corresponding private /data backup. Never delete the library or run two workers on the same data/library.

The optional guarded command below is for existing supported 0.7.8-beta.1 / 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev installations with container `spdsongtag`, Docker, GitHub CLI and Git. It pulls and verifies the immutable image first, pauses/cancels pending work through the application with a safe checkpoint (no hard kill), then uses the existing updater to preserve Compose, make a private data backup, verify runtime health and preserve rollback. Registry or revision mismatch stops without a local build. Automation remains paused. The wrapper keeps the official GHCR version tag on the running container for Dozzle update discovery, while still pulling and validating the immutable digest, retaining the exact rollback and refusing a concurrent tag change. Do not execute against new installations or while another operator is starting jobs.

Authorship of earlier commits was corrected on 1 January 2027 without changing files. Historical image and audit identifiers remain as recorded. The command below uses the new exact verified source and digest; the existing release tag is unchanged.

## Polski

Publiczna beta, nie produkcja. [Wydanie i audyt](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Odświeżono 2.01.2027 o kolejkę zapisów i stabilną kolejność albumów na granicach stron, bez zmiany wersji: dokładny kod `4e1c1896345ab61e6d056068697ebf95db558ad0`, obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, niezmienny indeks AMD64/ARM64 `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd`. Pierwotny tag wydania `e20d8d08906a99320a7ecc71f66a164ecd5195c5` bez zmian; poprzedni indeks 0.7.8-beta.1 to `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757`. Wycofanie do poprzedniej wersji: indeks 0.7.7-beta.1 `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.

Po aktualizacji obie automatyzacje pozostają wstrzymane, a porządkowanie folderów i nazw jest wyłączone, dopóki nie wybierzesz folderów i go nie włączysz. Pierwsze cykle tylko raportują; automatyczna zmiana nazw wymaga osobnego potwierdzenia.

**Portainer / istniejący Compose:** wstrzymaj automat rozpoznawania (i porządkowania, jeśli jest), bezpiecznie anuluj/opróżnij zadania i potwierdź bezczynność workera; nie uruchamiaj nowych. Po zatrzymaniu kontenera wykonaj pełną kopię prywatnego `/data`, zachowaj poprzedni obraz/digest oraz kopię. Zmień wyłącznie linię obrazu (wersja lub niezmienny digest); zachowaj wszystkie mapowania, porty, środowisko, użytkownika i ustawienia bezpieczeństwa. Redeploy z ponownym pobraniem obrazu. Sprawdź zdrowie i wersję, testuj na kopiach przed jawnym wznowieniem automatyzacji. Wycofanie: zatrzymaj tylko aplikację i przywróć poprzedni digest obrazu oraz odpowiadający mu prywatny backup /data. Nigdy nie usuwaj biblioteki ani nie uruchamiaj dwóch workerów na wspólnych danych.

Opcjonalny blok chroniony poniżej dla istniejącej obsługiwanej wersji 0.7.8-beta.1 / 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev, kontener `spdsongtag`, Docker, GitHub CLI i Git. Najpierw pobiera i sprawdza niezmienny obraz, wstrzymuje automat i bezpiecznie anuluje pracę przez aplikację, czeka na checkpoint (bez zabijania procesu), a następnie updater zachowuje Compose, tworzy prywatny backup /data i weryfikuje zdrowie oraz zachowuje wycofanie. Przy błędzie rejestru/rewizji przerywa, nie buduje lokalnie. Automat pozostaje wstrzymany. Wrapper pozostawia oficjalny tag GHCR w konfiguracji działającego kontenera dla wykrywania aktualizacji przez Dozzle; nadal pobiera i sprawdza niezmienny digest, zachowuje wycofanie i odrzuca równoczesną zmianę tagu. Nie dla nowej instalacji; podczas aktualizacji nie uruchamiaj zadań.

1.01.2027 poprawiono autorstwo wcześniejszych commitów, bez zmian w plikach. Historyczne obrazy i audyty zachowują zapisane identyfikatory. Polecenie poniżej używa nowego dokładnie zweryfikowanego kodu i digestu; istniejący tag wydania nie zmienił się.

## Image / Obraz

```yaml
image: ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1
```

## Guarded command / Blok chroniony

```bash
( set -euo pipefail; umask 077; R=spdpcbuild-dev/spdsongtag; S=4e1c1896345ab61e6d056068697ebf95db558ad0; D=sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd; B=7e7db4a87277d3ae2cf956abc0b502274a9805b3; W=c367ad88894e33058689e4046fdb45132adba7f1; I=ghcr.io/${R}-beta@$D; t=$(mktemp -d); trap 'rm -rf -- "$t"' EXIT; docker pull "$I"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$S"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = 0.7.8-beta.1; ( umask 022; gh repo clone "$R" "$t/src" -- --no-checkout; git -C "$t/src" fetch -q origin "$S"; git -C "$t/src" checkout --detach "$S" ); gh api "repos/$R/git/blobs/$B" --jq .content | base64 -d > "$t/drain.py"; test "$(git hash-object --no-filters "$t/drain.py")" = "$B"; gh api "repos/$R/git/blobs/$W" --jq .content | base64 -d > "$t/tag.py"; test "$(git hash-object --no-filters "$t/tag.py")" = "$W"; docker exec -i spdsongtag python - < "$t/drain.py"; python3 "$t/tag.py" "$S" "$t/src" "$D"; test "$(docker inspect spdsongtag --format '{{.Config.Image}}')" = "ghcr.io/${R}-beta:0.7.8-beta.1"; docker inspect spdsongtag --format '{{.Config.Image}}' )
```

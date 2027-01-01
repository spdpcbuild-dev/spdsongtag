# Upgrade 0.7.8-beta.1 / Aktualizacja 0.7.8-beta.1

## English

Public beta, not production-ready. [Release and audit](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Refreshed 1 January 2027 with interface, file selection and compilation fixes under the same version: exact source `046f4f2d25af47c54fb25fcb941f38222352da3f`, image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, immutable AMD64/ARM64 index `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757`. Original release tag `141cfd1a24c5ce71684a12113a0833d46e4b7596` is unchanged; the previous 0.7.8-beta.1 index is `sha256:cf021232d9687812ca66c1bd3252747de5611dd8badf7445226d2b16114488a4`. Rollback to the previous version: 0.7.7-beta.1 index `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.

After the upgrade both automations stay paused, and folder and filename organizing is off until you choose folders and enable it. Its first cycles only report; automatic renaming needs a separate confirmation.

**Portainer / existing Compose:** pause recognition automation (and organizing automation, if present), drain/cancel tasks safely and confirm the worker is idle; do not start a new job. Back up the entire persistent `/data` with the container stopped, keep previous image/digest and backup. Change only the image line to the published version (or its immutable digest); retain every existing mount, ports, environment, user and security settings. Redeploy with image pull enabled. Confirm health and version; test on copies before explicitly resuming automation. For rollback, stop only this app and restore its previous image digest and the corresponding private /data backup. Never delete the library or run two workers on the same data/library.

The optional guarded command below is for existing supported 0.7.8-beta.1 / 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev installations with container `spdsongtag`, Docker, GitHub CLI and Git. It pulls and verifies the immutable image first, pauses/cancels pending work through the application with a safe checkpoint (no hard kill), then uses the existing updater to preserve Compose, make a private data backup, verify runtime health and preserve rollback. Registry or revision mismatch stops without a local build. Automation remains paused. Do not execute against new installations or while another operator is starting jobs.

Authorship of commits was corrected on 1 January 2027, without any change in files. Images and audits published earlier keep the former commit identifiers; the same source `046f4f2` is now commit `5eaab10` on `beta`, and the command below fetches the former one by its identifier.

## Polski

Publiczna beta, nie produkcja. [Wydanie i audyt](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Odświeżono 1.01.2027 o poprawki interfejsu, zaznaczenia plików i składanek, bez zmiany wersji: dokładny kod `046f4f2d25af47c54fb25fcb941f38222352da3f`, obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, niezmienny indeks AMD64/ARM64 `sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757`. Pierwotny tag wydania `141cfd1a24c5ce71684a12113a0833d46e4b7596` bez zmian; poprzedni indeks 0.7.8-beta.1 to `sha256:cf021232d9687812ca66c1bd3252747de5611dd8badf7445226d2b16114488a4`. Wycofanie do poprzedniej wersji: indeks 0.7.7-beta.1 `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.

Po aktualizacji obie automatyzacje pozostają wstrzymane, a porządkowanie folderów i nazw jest wyłączone, dopóki nie wybierzesz folderów i go nie włączysz. Pierwsze cykle tylko raportują; automatyczna zmiana nazw wymaga osobnego potwierdzenia.

**Portainer / istniejący Compose:** wstrzymaj automat rozpoznawania (i porządkowania, jeśli jest), bezpiecznie anuluj/opróżnij zadania i potwierdź bezczynność workera; nie uruchamiaj nowych. Po zatrzymaniu kontenera wykonaj pełną kopię prywatnego `/data`, zachowaj poprzedni obraz/digest oraz kopię. Zmień wyłącznie linię obrazu (wersja lub niezmienny digest); zachowaj wszystkie mapowania, porty, środowisko, użytkownika i ustawienia bezpieczeństwa. Redeploy z ponownym pobraniem obrazu. Sprawdź zdrowie i wersję, testuj na kopiach przed jawnym wznowieniem automatyzacji. Wycofanie: zatrzymaj tylko aplikację i przywróć poprzedni digest obrazu oraz odpowiadający mu prywatny backup /data. Nigdy nie usuwaj biblioteki ani nie uruchamiaj dwóch workerów na wspólnych danych.

Opcjonalny blok chroniony poniżej dla istniejącej obsługiwanej wersji 0.7.8-beta.1 / 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev, kontener `spdsongtag`, Docker, GitHub CLI i Git. Najpierw pobiera i sprawdza niezmienny obraz, wstrzymuje automat i bezpiecznie anuluje pracę przez aplikację, czeka na checkpoint (bez zabijania procesu), a następnie updater zachowuje Compose, tworzy prywatny backup /data i weryfikuje zdrowie oraz zachowuje wycofanie. Przy błędzie rejestru/rewizji przerywa, nie buduje lokalnie. Automat pozostaje wstrzymany. Nie dla nowej instalacji; podczas aktualizacji nie uruchamiaj zadań.

1.01.2027 poprawiono autorstwo commitów, bez zmian w plikach. Wcześniejsze obrazy i audyty zachowują dawne identyfikatory; ten sam kod `046f4f2` to teraz commit `5eaab10` w gałęzi `beta`, a polecenie poniżej pobiera dawny po identyfikatorze.

## Image / Obraz

```yaml
image: ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1
```

## Guarded command / Blok chroniony

```bash
( set -euo pipefail; umask 077; R=spdpcbuild-dev/spdsongtag; S=046f4f2d25af47c54fb25fcb941f38222352da3f; D=sha256:d21c81044e662b186735bf03acb3c2c016072fd4900b0fdc93780ab50721b757; B=7e7db4a87277d3ae2cf956abc0b502274a9805b3; I=ghcr.io/${R}-beta@$D; t=$(mktemp -d); trap 'rm -rf -- "$t"' EXIT; docker pull "$I"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$S"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = 0.7.8-beta.1; ( umask 022; gh repo clone "$R" "$t/src" -- --no-checkout; git -C "$t/src" fetch -q origin "$S"; git -C "$t/src" checkout --detach "$S" ); gh api "repos/$R/git/blobs/$B" --jq .content | base64 -d > "$t/drain.py"; test "$(git hash-object --no-filters "$t/drain.py")" = "$B"; docker exec -i spdsongtag python - < "$t/drain.py"; bash "$t/src/scripts/deploy-local-dev.sh" "$S" "$D" )
```

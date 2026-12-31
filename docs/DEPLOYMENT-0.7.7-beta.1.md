# Upgrade 0.7.7-beta.1 / Aktualizacja 0.7.7-beta.1

## English

Refreshed public beta, not production-ready. [Release and audit](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.7-beta.1). Exact source `1bb70e0d2cc4e0293d0e799efcec12cd1b610960`, published image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, immutable AMD64/ARM64 index `sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880`. Original immutable source release tag `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`; immediate rollback digest before this refresh `sha256:eaf85d3c0999215302617dcd15c63eb02cad9fe856a34248ade62934da9f58e7`. Previous 0.7.6-beta.1 image index `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb`.

**Portainer / existing Compose:** pause the scheduler, drain/cancel tasks safely and confirm the worker is idle; do not start a new job. Back up the entire persistent `/data` with the container stopped, keep previous image/digest and backup. Change only the image line to the published version (or its immutable digest); retain every existing mount, ports, environment, user and security settings. Redeploy with image pull enabled. Confirm health and version; test on copies before explicitly resuming automation. For rollback, stop only this app and restore its previous image digest and the corresponding private /data backup. Never delete the library or run two workers on the same data/library.

The optional guarded command below is for existing supported 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev installations with container `spdsongtag`, Docker, GitHub CLI and Git. It pulls and verifies the immutable image first, pauses/cancels pending work through the application with a safe checkpoint (no hard kill), then uses the existing updater to preserve Compose, make a private data backup, verify runtime health and preserve rollback. Registry or revision mismatch stops without a local build. Automation remains paused. Do not execute against new installations or while another operator is starting jobs.

## Polski

Odświeżona publiczna beta, nie produkcja. [Wydanie i audyt](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.7-beta.1). Kod `1bb70e0d2cc4e0293d0e799efcec12cd1b610960`, opublikowany obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1`, niezmienny indeks AMD64/ARM64 `sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880`. Oryginalny niezmienny tag kodu `74bc157cc5498bdae35fc00792fd3a7fb721f2f0`; digest wycofania do poprzedniego obrazu 0.7.7-beta.1 `sha256:eaf85d3c0999215302617dcd15c63eb02cad9fe856a34248ade62934da9f58e7`. Poprzedni obraz 0.7.6-beta.1 `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb`.

**Portainer / istniejący Compose:** wstrzymaj automat, bezpiecznie anuluj/opróżnij zadania i potwierdź bezczynność workera; nie uruchamiaj nowych. Po zatrzymaniu kontenera wykonaj pełną kopię prywatnego `/data`, zachowaj poprzedni obraz/digest oraz kopię. Zmień wyłącznie linię obrazu (wersja lub niezmienny digest); zachowaj wszystkie mapowania, porty, środowisko, użytkownika i ustawienia bezpieczeństwa. Redeploy z ponownym pobraniem obrazu. Sprawdź zdrowie i wersję, testuj na kopiach przed jawnym wznowieniem automatyzacji. Wycofanie: zatrzymaj tylko aplikację i przywróć poprzedni digest obrazu oraz odpowiadający mu prywatny backup /data. Nigdy nie usuwaj biblioteki ani nie uruchamiaj dwóch workerów na wspólnych danych.

Opcjonalny blok chroniony poniżej dla istniejącej obsługiwanej wersji 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev, kontener `spdsongtag`, Docker, GitHub CLI i Git. Najpierw pobiera i sprawdza niezmienny obraz, wstrzymuje automat i bezpiecznie anuluje pracę przez aplikację, czeka na checkpoint (bez zabijania procesu), a następnie updater zachowuje Compose, tworzy prywatny backup /data i weryfikuje zdrowie oraz zachowuje wycofanie. Przy błędzie rejestru/rewizji przerywa, nie buduje lokalnie. Automat pozostaje wstrzymany. Nie dla nowej instalacji; podczas aktualizacji nie uruchamiaj zadań.

## Image / Obraz

```yaml
image: ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.7-beta.1
```

## Guarded command / Blok chroniony

```bash
( set -euo pipefail; umask 077; R=spdpcbuild-dev/spdsongtag; S=1bb70e0d2cc4e0293d0e799efcec12cd1b610960; D=sha256:346fd93728bf8f63e0c5f472a1303c4f93418868f9e78338e8e90ac44b23a880; B=75154c59bbb998e3ddae296277d1ee91cd7dd73f; I=ghcr.io/${R}-beta@$D; t=$(mktemp -d); trap 'rm -rf -- "$t"' EXIT; docker pull "$I"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$S"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = 0.7.7-beta.1; ( umask 022; gh repo clone "$R" "$t/src" -- --no-checkout; git -C "$t/src" checkout --detach "$S" ); gh api "repos/$R/git/blobs/$B" --jq .content | base64 -d > "$t/drain.py"; test "$(git hash-object --no-filters "$t/drain.py")" = "$B"; docker exec -i spdsongtag python - < "$t/drain.py"; bash "$t/src/scripts/deploy-local-dev.sh" "$S" "$D" )
```

# Upgrade 0.7.8-beta.1 / Aktualizacja 0.7.8-beta.1

## English

Public beta, not production-ready. [Release and audit](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Refreshed 2 January 2027 with clear queued-write feedback, queued review saves and stable page-boundary ordering under the same version: exact source `8bb2c64440f68761c3fd3640b699d900e4ec626b`, image `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, immutable AMD64/ARM64 index `sha256:b4edd34a8ad853ed1d359e1d3ca6ba25ea6806eba722ea611c3764c663fe8e71`. Original release tag `e20d8d08906a99320a7ecc71f66a164ecd5195c5` is unchanged; the previous 0.7.8-beta.1 index is `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd`. Rollback to the previous version: 0.7.7-beta.1 index `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.

After the upgrade both automations stay paused, and folder and filename organizing is off until you choose folders and enable it. Its first cycles only report; automatic renaming needs a separate confirmation.

**Portainer / existing Compose:** pause recognition automation (and organizing automation, if present), drain/cancel tasks safely and confirm the worker is idle; do not start a new job. Back up the entire persistent `/data` with the container stopped, keep previous image/digest and backup. Change only the image line to the published version (or its immutable digest); retain every existing mount, ports, environment, user and security settings. Redeploy with image pull enabled. Confirm health and version; test on copies before explicitly resuming automation. For rollback, stop only this app and restore its previous image digest and the corresponding private /data backup. Never delete the library or run two workers on the same data/library.

The optional guarded command below requires Compose source files readable by the operator. If Portainer keeps its stack files in a root-owned Docker volume, do not change permissions or run the helper as root; use the existing Portainer/Dozzle stack and the documented manual drain/backup flow instead. It is for existing supported 0.7.8-beta.1 / 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev installations with container `spdsongtag`, Docker, GitHub CLI and Git. It pulls and verifies the immutable image first, pauses/cancels pending work through the application with a safe checkpoint (no hard kill), then uses the existing updater to preserve Compose, make a private data backup, verify runtime health and preserve rollback. Registry or revision mismatch stops without a local build. Automation remains paused. The wrapper keeps the official GHCR version tag on the running container for Dozzle update discovery, while still pulling and validating the immutable digest, retaining the exact rollback and refusing a concurrent tag change. Do not execute against new installations or while another operator is starting jobs.

Authorship of earlier commits was corrected on 1 January 2027 without changing files. Historical image and audit identifiers remain as recorded. The command below uses the new exact verified source and digest; the existing release tag is unchanged.

## Polski

Publiczna beta, nie produkcja. [Wydanie i audyt](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). Odświeżono 2.01.2027 o czytelne komunikaty kolejki, zapis w tle i stabilną kolejność albumów na granicach stron, bez zmiany wersji: dokładny kod `8bb2c64440f68761c3fd3640b699d900e4ec626b`, obraz `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1`, niezmienny indeks AMD64/ARM64 `sha256:b4edd34a8ad853ed1d359e1d3ca6ba25ea6806eba722ea611c3764c663fe8e71`. Pierwotny tag wydania `e20d8d08906a99320a7ecc71f66a164ecd5195c5` bez zmian; poprzedni indeks 0.7.8-beta.1 to `sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd`. Wycofanie do poprzedniej wersji: indeks 0.7.7-beta.1 `sha256:811d41b52c3e6b9227c1009426449aa3af8dc5ab6e3e68b657b0772f85f31b6d`.

Po aktualizacji obie automatyzacje pozostają wstrzymane, a porządkowanie folderów i nazw jest wyłączone, dopóki nie wybierzesz folderów i go nie włączysz. Pierwsze cykle tylko raportują; automatyczna zmiana nazw wymaga osobnego potwierdzenia.

**Portainer / istniejący Compose:** wstrzymaj automat rozpoznawania (i porządkowania, jeśli jest), bezpiecznie anuluj/opróżnij zadania i potwierdź bezczynność workera; nie uruchamiaj nowych. Po zatrzymaniu kontenera wykonaj pełną kopię prywatnego `/data`, zachowaj poprzedni obraz/digest oraz kopię. Zmień wyłącznie linię obrazu (wersja lub niezmienny digest); zachowaj wszystkie mapowania, porty, środowisko, użytkownika i ustawienia bezpieczeństwa. Redeploy z ponownym pobraniem obrazu. Sprawdź zdrowie i wersję, testuj na kopiach przed jawnym wznowieniem automatyzacji. Wycofanie: zatrzymaj tylko aplikację i przywróć poprzedni digest obrazu oraz odpowiadający mu prywatny backup /data. Nigdy nie usuwaj biblioteki ani nie uruchamiaj dwóch workerów na wspólnych danych.

Opcjonalny blok chroniony wymaga plików źródłowych Compose czytelnych dla operatora. Jeżeli Portainer przechowuje stack w wolumenie Dockera należącym do roota, nie zmieniaj uprawnień i nie uruchamiaj helpera jako root; użyj istniejącego stacka Portainer/Dozzle z opisanym ręcznym opróżnieniem kolejki i backupem. Blok dla istniejącej obsługiwanej wersji 0.7.8-beta.1 / 0.7.7-beta.1 / 0.7.6-beta.1 / 0.7.6-dev, kontener `spdsongtag`, Docker, GitHub CLI i Git. Najpierw pobiera i sprawdza niezmienny obraz, wstrzymuje automat i bezpiecznie anuluje pracę przez aplikację, czeka na checkpoint (bez zabijania procesu), a następnie updater zachowuje Compose, tworzy prywatny backup /data i weryfikuje zdrowie oraz zachowuje wycofanie. Przy błędzie rejestru/rewizji przerywa, nie buduje lokalnie. Automat pozostaje wstrzymany. Wrapper pozostawia oficjalny tag GHCR w konfiguracji działającego kontenera dla wykrywania aktualizacji przez Dozzle; nadal pobiera i sprawdza niezmienny digest, zachowuje wycofanie i odrzuca równoczesną zmianę tagu. Nie dla nowej instalacji; podczas aktualizacji nie uruchamiaj zadań.

1.01.2027 poprawiono autorstwo wcześniejszych commitów, bez zmian w plikach. Historyczne obrazy i audyty zachowują zapisane identyfikatory. Polecenie poniżej używa nowego dokładnie zweryfikowanego kodu i digestu; istniejący tag wydania nie zmienił się.

## Image / Obraz

```yaml
image: ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1
```

## Guarded command / Blok chroniony

```bash
( set -euo pipefail; umask 077; R=spdpcbuild-dev/spdsongtag; S=8bb2c64440f68761c3fd3640b699d900e4ec626b; D=sha256:b4edd34a8ad853ed1d359e1d3ca6ba25ea6806eba722ea611c3764c663fe8e71; B=7e7db4a87277d3ae2cf956abc0b502274a9805b3; W=86a69a777f7fca3aa3ee7e3064705754482a0d3d; I=ghcr.io/${R}-beta@$D; t=$(mktemp -d); trap 'rm -rf -- "$t"' EXIT; docker pull "$I"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$S"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = 0.7.8-beta.1; ( umask 022; gh repo clone "$R" "$t/src" -- --no-checkout; git -C "$t/src" fetch -q origin "$S"; git -C "$t/src" checkout --detach "$S" ); gh api "repos/$R/git/blobs/$B" --jq .content | base64 -d > "$t/drain.py"; test "$(git hash-object --no-filters "$t/drain.py")" = "$B"; gh api "repos/$R/git/blobs/$W" --jq .content | base64 -d > "$t/tag.py"; test "$(git hash-object --no-filters "$t/tag.py")" = "$W"; docker exec -i spdsongtag python - < "$t/drain.py"; python3 "$t/tag.py" "$S" "$t/src" "$D"; test "$(docker inspect spdsongtag --format '{{.Config.Image}}')" = "ghcr.io/${R}-beta:0.7.8-beta.1"; docker inspect spdsongtag --format '{{.Config.Image}}' )
```

## Portainer: safe drain only / Portainer: samo bezpieczne opróżnienie kolejki

For the existing Portainer-managed stack, use this drain command first. It pauses both automations, requests cancellation, and confirms a safe idle checkpoint. It does not recreate or stop the container. Continue only on explicit safe idle confirmation; then stop the app, privately back up the entire /data, pull/redeploy the official tag using Portainer, verify health and exact revision, and resume only deliberately. / Dla istniejącego stacka Portainer najpierw użyj poniższego bloku. Wstrzymuje obie automatyzacje, zleca anulowanie i potwierdza bezpieczną bezczynność. Nie odtwarza ani nie zatrzymuje kontenera. Dopiero po potwierdzeniu bezczynności zatrzymaj aplikację, wykonaj prywatną pełną kopię /data, odśwież oficjalny tag przez Portainer, potwierdź zdrowie i dokładną rewizję; wznowienie tylko świadomie.

```bash
( set -euo pipefail; umask 077; R=spdpcbuild-dev/spdsongtag; B=7e7db4a87277d3ae2cf956abc0b502274a9805b3; T=$(mktemp); trap 'rm -f -- "$T"' EXIT; gh api "repos/$R/git/blobs/$B" --jq .content | base64 -d > "$T"; test "$(git hash-object --no-filters "$T")" = "$B"; docker exec -i spdsongtag python - < "$T" )
```

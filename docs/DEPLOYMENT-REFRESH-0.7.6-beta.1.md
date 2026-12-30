# Guarded refresh / Bezpieczne odświeżenie — 0.7.6-beta.1

## English

For an existing supported SPDsongtag Compose installation with a container named `spdsongtag`, Docker, GitHub CLI and Git available on the host. This refresh keeps the version unchanged. The command pulls the immutable public image and validates source/version before requesting durable cancellation of queued/active jobs and pausing automation. It waits for the worker checkpoint; on timeout, a new job or unsafe state it stops, leaving automation paused. The existing guarded updater checks installation compatibility, backs up private /data, retains rollback image and existing Compose configuration and verifies health. No direct process kill or deletion of music. Do not start new jobs during the update. Review backup/rollback output, check the new time setting, then resume automation explicitly when ready. Do not run this command for a new installation.

Image index: `sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb`. Original index: `sha256:201ef670528c5eaa38c97e31979e3e6edfc818cd29438774193d7911dbf6a895`. Code revision: `e50b0e0af6e6d5570d843a724fef3aa63dda1b0b`.

## Polski

Dla istniejącej obsługiwanej instalacji Compose z kontenerem `spdsongtag`, Dockerem, GitHub CLI i Git na hoście. Wersja pozostaje bez zmian. Polecenie najpierw pobiera niezmienny publiczny obraz i weryfikuje rewizję/wersję, następnie wstrzymuje automat i bezpiecznie anuluje zadania w kolejce lub w toku. Czeka na checkpoint workera; przy timeout, nowym zadaniu lub stanie niebezpiecznym przerywa, pozostawiając automat wstrzymany. Istniejący updater weryfikuje zgodność instalacji, tworzy prywatny backup /data, zachowuje obraz wycofania i konfigurację Compose oraz weryfikuje zdrowie. Bez wymuszonego zabijania procesu i bez usuwania muzyki. Podczas aktualizacji nie uruchamiaj nowych zadań. Sprawdź wynik backupu/rollback, nowe ustawienie godziny i jawnie wznów automat, gdy będzie gotowy. Nie jest to polecenie nowej instalacji.

## Command / Polecenie

```bash
( set -euo pipefail; umask 077; R=spdpcbuild-dev/spdsongtag; S=e50b0e0af6e6d5570d843a724fef3aa63dda1b0b; D=sha256:6b833338f25b74cab66ef8d30c51170e52386381866b733062c337963d6831cb; B=f4dc3a76ea0b63dcf16e576f0746b00960ed031c; I=ghcr.io/${R}-beta@$D; t=$(mktemp -d); trap 'rm -rf -- "$t"' EXIT; docker pull "$I"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$S"; test "$(docker image inspect "$I" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = 0.7.6-beta.1; ( umask 022; gh repo clone "$R" "$t/src" -- --no-checkout; git -C "$t/src" checkout --detach "$S" ); gh api "repos/$R/git/blobs/$B" --jq .content | base64 -d > "$t/drain.py"; test "$(git hash-object --no-filters "$t/drain.py")" = "$B"; docker exec -i spdsongtag python - < "$t/drain.py"; bash "$t/src/scripts/deploy-local-dev.sh" "$S" "$D" )
```

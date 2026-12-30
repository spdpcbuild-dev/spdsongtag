#!/usr/bin/env bash
# Run only from a new checkout of the exact approved dev commit.
set -euo pipefail
umask 077
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
sha=${1:-}
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo 'Supply the full verified dev commit SHA.' >&2; exit 2; }
test "$(git -C "$root" rev-parse HEAD)" = "$sha" || { echo 'Checkout SHA differs; no deployment.' >&2; exit 2; }
test -z "$(git -C "$root" status --porcelain --untracked-files=all)" || { echo 'Checkout is not clean; no deployment.' >&2; exit 2; }
digest=${2:-}
[[ -z "$digest" || "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "Invalid verified manifest digest." >&2; exit 2; }
exec python3 "$root/scripts/deploy_local_dev.py" "$sha" "$root" "$digest"

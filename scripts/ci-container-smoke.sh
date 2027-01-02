#!/usr/bin/env bash
# Synthetic audio only. Runs against an ephemeral CI runner, never an existing installation.
set -euo pipefail
umask 077
export SPDTAG_IMAGE=spdsongtag:ci
export SPDTAG_PORT=127.0.0.1:18087
export PUID PGID
PUID=$(id -u)
PGID=$(id -g)
export SPDTAG_ALLOWED_HOSTS=fixture.example.test
export SPDTAG_SECURE_COOKIE=false
export SPDTAG_WRITE_ENABLED=false
export SPDTAG_MOUNT_MODE=ro
tmp=$(mktemp -d)
export SPDTAG_DATA_DIR="$tmp/persistent-data"
export SPDTAG_MUSIC_DIR="$tmp/synthetic-music"
mkdir -p "$SPDTAG_DATA_DIR" "$SPDTAG_MUSIC_DIR/Fixture Artist/Fixture Album"
cleanup() {
  local rc=$?
  if (( rc != 0 )); then
    # Capture the synthetic CI container's health and logs before cleanup.
    timeout 10s docker inspect spdsongtag --format '{{json .State.Health}}' >&2 || true
    timeout 15s docker logs --tail 100 spdsongtag >&2 || true
  fi
  timeout 30s docker rm -f spdsongtag >/dev/null 2>&1 || true
  rm -rf "$tmp"
  return "$rc"
}
trap cleanup EXIT
# Bound all HTTP calls; do not retry mutations or hide failed assertions.
curl() { command curl --connect-timeout 10 --max-time 60 "$@"; }
if ! command -v ffmpeg >/dev/null; then
  echo 'Fixture media tools missing; bounded apt setup'
  apt_opts=(-o Acquire::Retries=1 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15)
  timeout --kill-after=10s 120s sudo apt-get "${apt_opts[@]}" update
  timeout --kill-after=10s 120s sudo apt-get "${apt_opts[@]}" install -y --no-install-recommends ffmpeg
fi
# A silent generated file, not a recording or protected musical work.
ffmpeg -v error -f lavfi -i anullsrc=r=44100:cl=stereo -t 2 -c:a flac "$SPDTAG_MUSIC_DIR/Fixture Artist/Fixture Album/01 - Fixture.flac"
test "$(docker image inspect spdsongtag:ci --format '{{.Architecture}}')" = "$EXPECTED_ARCH"
echo 'Phase 1/4: fresh Compose, real scan, RO'
docker compose --project-name spdsongtag config -q
docker compose --project-name spdsongtag up -d --wait --wait-timeout 180
test "$(docker inspect spdsongtag --format '{{index .Config.Labels "com.docker.compose.project"}}')" = spdsongtag
case "$EXPECTED_ARCH" in
  amd64) test "$(docker exec spdsongtag uname -m)" = x86_64 ;;
  arm64) test "$(docker exec spdsongtag uname -m)" = aarch64 ;;
  *) exit 2 ;;
esac
base=http://127.0.0.1:18087
http() { curl --fail --silent --show-error -H 'Host: fixture.example.test' "$@"; }
state() { docker inspect spdsongtag --format '{{range .Mounts}}{{if eq .Destination "/music"}}{{.RW}}{{end}}{{end}}'; }
http "$base/health" | jq -e '.ok == true and .version == "0.7.8-beta.1"' >/dev/null
http "$base/" >/dev/null
test "$(curl -s -o /dev/null -w '%{http_code}' "$base/health")" = 400
test "$(state)" = false
http "$base/api/session" | jq -e '.setup_required == true' >/dev/null
payload='{"username":"fixture-admin","password":"fixture-ci-password-25"}'
test "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: fixture.example.test' -H 'Origin: https://untrusted.example.test' -H 'Content-Type: application/json' -d "$payload" "$base/api/setup")" = 403
http -H 'Origin: http://fixture.example.test' -H 'Content-Type: application/json' -c "$tmp/cookies" -d "$payload" "$base/api/setup" > "$tmp/session"
csrf=$(jq -er .csrf "$tmp/session")
test "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: fixture.example.test' -H 'Content-Type: application/json' -d "$payload" "$base/api/setup")" = 409
http -b "$tmp/cookies" "$base/api/dashboard" | jq -e '.write_enabled == false' >/dev/null
sum=$(sha256sum "$SPDTAG_MUSIC_DIR/Fixture Artist/Fixture Album/01 - Fixture.flac" | cut -d' ' -f1)
http -b "$tmp/cookies" -H "X-CSRF-Token: $csrf" -H 'Origin: http://fixture.example.test' -H 'Content-Type: application/json' -d '{"scope":"","match_after":false}' "$base/api/jobs/scan" >/dev/null
for i in $(seq 1 50); do
  if http -b "$tmp/cookies" "$base/api/dashboard" | jq -e '.files == 1 and ([.jobs[] | select(.state == "queued" or .state == "running")] | length == 0)' >/dev/null; then break; fi
  sleep 2
done
http -b "$tmp/cookies" "$base/api/dashboard" | jq -e '.files == 1 and .write_enabled == false and ([.jobs[] | select(.state == "queued" or .state == "running")] | length == 0)' >/dev/null
test "$sum" = "$(sha256sum "$SPDTAG_MUSIC_DIR/Fixture Artist/Fixture Album/01 - Fixture.flac" | cut -d' ' -f1)"
# Replace only the named container with the same /data and synthetic library.
echo 'Phase 2/4: recreate RW, persistent account and data'
export SPDTAG_WRITE_ENABLED=true SPDTAG_MOUNT_MODE=rw
docker compose --project-name spdsongtag up -d --no-deps --force-recreate --no-build --pull never --wait --wait-timeout 180 spdsongtag
test "$(state)" = true
http "$base/api/session" | jq -e '.setup_required == false' >/dev/null
http -H 'Origin: http://fixture.example.test' -H 'Content-Type: application/json' -c "$tmp/cookies" -d "$payload" "$base/api/login" > "$tmp/session"
http -b "$tmp/cookies" "$base/api/dashboard" | jq -e '.files == 1 and .write_enabled == true' >/dev/null
# Write permission alone must not authorize an operation.
test "$(curl -s -o /dev/null -w '%{http_code}' -b "$tmp/cookies" -H 'Host: fixture.example.test' -H 'Content-Type: application/json' -d '{"confirmed":true,"all_certain":true}' "$base/api/jobs/apply")" = 403
test "$sum" = "$(sha256sum "$SPDTAG_MUSIC_DIR/Fixture Artist/Fixture Album/01 - Fixture.flac" | cut -d' ' -f1)"
http "$base/health" | jq -e '.ok and .version == "0.7.8-beta.1"' >/dev/null
echo "Synthetic Compose smoke: architecture, allowlist, one admin, scan, RO/RW, persistent data/account, CSRF and no audio changes passed"

# Real upgrade-helper integration on the disposable runner. Deliberately create
# a legacy src project with literal-dollar environment and custom argv, then
# migrate it to the canonical project using the same tested image (no pull).
# This verifies actual Docker inspection, not just Compose's escaped JSON.
echo 'Phase 3/4: legacy Compose project and literal argv fixture'
mkdir -p "$tmp/helper-home"
export SPDTAG_HELPER_FIXTURE="$tmp"
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import importlib.util,os
from pathlib import Path
spec=importlib.util.spec_from_file_location("deploy_guard","scripts/deploy_local_dev.py")
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
tmp=Path(os.environ["SPDTAG_HELPER_FIXTURE"])
container=guard.inspect("spdsongtag")
env=guard.env_dict(container["Config"]["Env"])
env["SPDTAG_LITERAL_FIXTURE"]="a$TOKEN $$literal\nline"
argv=guard.actual_process(container)
argv["command"]+=["--fixture=$TOKEN","--double=$$literal"]
guard.write_override(tmp/"legacy-fixture.yaml","spdsongtag","spdsongtag:ci",env,
                     security=guard.security_snapshot(container),process=argv)
PY
docker stop --time 60 spdsongtag >/dev/null
docker rm spdsongtag >/dev/null
docker compose --project-name src -f compose.yaml -f "$tmp/legacy-fixture.yaml" up -d --wait --wait-timeout 180 spdsongtag
test "$(docker inspect spdsongtag --format '{{index .Config.Labels "com.docker.compose.project"}}')" = src
echo 'Phase 4/4: guarded helper recreation, integrity and resources'
HOME="$tmp/helper-home" PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import importlib.util,os
from pathlib import Path
spec=importlib.util.spec_from_file_location("deploy_guard","scripts/deploy_local_dev.py")
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
before=guard.inspect("spdsongtag")
assert guard.env_dict(before["Config"]["Env"])["SPDTAG_LITERAL_FIXTURE"]=="a$TOKEN $$literal\nline"
assert guard.actual_process(before)["command"][-2:]==["--fixture=$TOKEN","--double=$$literal"]
# CI has already built this exact commit for the matrix architecture.
# The same image still requires recreation because its Compose project is src.
guard.prepare_image=lambda sha,repo,log,digest=None:("spdsongtag:ci",before["Image"])
guard.diagnose()
guard.deploy(os.environ["GITHUB_SHA"],Path.cwd())
after=guard.inspect("spdsongtag")
assert after["Config"]["Labels"][guard.LABEL_PREFIX+"project"]=="spdsongtag"
assert guard.env_dict(after["Config"]["Env"])==guard.env_dict(before["Config"]["Env"])
assert guard.actual_process(after)==guard.actual_process(before)
assert guard.mounts_actual(after)==guard.mounts_actual(before)
assert guard.ports_actual(after)==guard.ports_actual(before)
assert set(after["NetworkSettings"]["Networks"])==set(before["NetworkSettings"]["Networks"])
assert guard.security_equivalent(guard.security_snapshot(before),after["HostConfig"])
print("Actual helper migration: literal environment/argv, security policy, resources and canonical project preserved")
PY
test "$(state)" = true
http -H 'Origin: http://fixture.example.test' -H 'Content-Type: application/json' -c "$tmp/cookies" -d "$payload" "$base/api/login" > "$tmp/session"
http -b "$tmp/cookies" "$base/api/dashboard" | jq -e '.files == 1 and .write_enabled == true' >/dev/null
test "$sum" = "$(sha256sum "$SPDTAG_MUSIC_DIR/Fixture Artist/Fixture Album/01 - Fixture.flac" | cut -d' ' -f1)"

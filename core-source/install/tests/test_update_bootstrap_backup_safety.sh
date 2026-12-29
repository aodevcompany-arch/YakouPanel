#!/usr/bin/env bash
# Static regression checks for the in-place updater's backup guarantees.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UPDATER="$ROOT/scripts/install-update.sh"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

pass() {
  printf 'PASS: %s\n' "$*"
}

[ -s "$UPDATER" ] || fail "updater script is missing"
bash -n "$UPDATER" || fail "updater has invalid Bash syntax"
pass "updater Bash syntax"

# Live service data that must be preserved across an in-place application update.
for required_path in \
  var/lib/yakoupanel-panel \
  var/lib/yakoupanel-agent \
  var/lib/yakoupanel \
  var/lib/stalwart \
  var/lib/yakoupanel-stalwart-migrate \
  opt/yakou-apps/traccar
do
  grep -Fq "$required_path" "$UPDATER" || fail "backup path missing: $required_path"
done
pass "panel, app, mail, migration and GPS runtime paths are included"

# A RocksDB store must be copied only after a clean Stalwart shutdown.
grep -Fq 'systemctl stop "$STALWART_UNIT"' "$UPDATER" || fail "Stalwart is not stopped before snapshot"
grep -Fq 'systemctl is-active --quiet "$STALWART_UNIT"' "$UPDATER" || fail "Stalwart stop/start state is not checked"
grep -Fq 'systemctl start "$STALWART_UNIT"' "$UPDATER" || fail "Stalwart restart/cleanup path is missing"
grep -Fq 'STALWART_STOPPED_FOR_BACKUP=0' "$UPDATER" || fail "Stalwart restart state is not cleared"
pass "Stalwart mail store is snapshotted offline and service recovery is guarded"

# A failed command must not strand mail stopped.
grep -Fq 'trap cleanup EXIT' "$UPDATER" || fail "EXIT cleanup trap is missing"
grep -Fq 'if [ "$STALWART_STOPPED_FOR_BACKUP" -eq 1 ]; then' "$UPDATER" || fail "EXIT trap does not restore Stalwart"
pass "failed backup/build paths restore Stalwart"

# Runtime archive validation and private backup permissions are required.
grep -Fq 'tar -tzf "$BACKUP/runtime-data.tar.gz" >/dev/null' "$UPDATER" || fail "runtime archive is not validated"
grep -Fq 'chmod -R go-rwx "$BACKUP"' "$UPDATER" || fail "backup permissions are not private"
grep -Fq 'sha256sum > SHA256SUMS' "$UPDATER" || fail "backup checksums are not generated"
pass "backup archive verification, checksum manifest and permissions"

# Guard against the double-escaped printf bug that produced literal backslash-n
# entries in data-paths.txt and the service verification output.
if grep -Fq "printf '%s\\\\n'" "$UPDATER"; then
  fail "double-escaped printf format remains"
fi
pass "printf path output is not double-escaped"

# The RC bootstrap must not bypass stable release signing or follow a moving
# branch after its commit has been verified.
grep -Fq 'SELECT release_channel FROM server_settings WHERE id=1' "$UPDATER" || fail "release channel preflight is missing"
grep -Fq 'YAKOUPANEL_UPDATE_TARGET_SHA="$SOURCE_SHA"' "$UPDATER" || fail "bootstrap does not pin the verified commit"
grep -Fq 'قناة development فقط' "$UPDATER" || fail "stable-channel unsigned RC guard is missing"
grep -Fq 'تعذر قراءة قناة تحديث YakouPanel' "$UPDATER" || fail "unreadable release channel does not fail closed"
pass "unsigned RC is restricted to development and pinned to its exact commit"

# A green systemd state alone is not enough: the API must answer on its UDS.
grep -Fq 'curl -fsS -m 15 --unix-socket /run/yakoupanel-panel/api.sock http://panel/health' "$UPDATER" || fail "post-update API health probe is missing"
grep -Fq 'data.get("status") != "ok"' "$UPDATER" || fail "post-update API health payload is not validated"
pass "post-update API liveness is checked through the panel Unix socket"

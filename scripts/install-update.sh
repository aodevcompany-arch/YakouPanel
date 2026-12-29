#!/usr/bin/env bash
# YakouPanel one-time in-place upgrade bootstrap.
# Usage:
# curl -fsSL https://cdn.jsdelivr.net/gh/aodevcompany-arch/YakouPanel@v2.1.0-rc1/scripts/install-update.sh | sudo bash -s -- v2.1.0-rc1
set -Eeuo pipefail
umask 077

REPOSITORY="https://github.com/aodevcompany-arch/YakouPanel.git"
EXPECTED_TAG="v2.1.0-rc1"
SOURCE_DIR="/opt/yakoupanel-panel"
GO_ROOT="/usr/local/go"
PANEL_BIN="/usr/local/bin/yakoupanel-panel"
BACKUP_ROOT="/opt/yakou-release/backups"
LOCK_FILE="/run/lock/yakoupanel-upgrade.lock"

log() { printf '\n[YakouPanel] %s\n' "$*"; }
die() { printf '\n[YakouPanel] STOP: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "الأداة المطلوبة غير موجودة: $1"; }

[ "$(id -u)" -eq 0 ] || die "شغّل الأمر باستخدام sudo."
TAG="${1:-}"
[ "$TAG" = "$EXPECTED_TAG" ] || die "وسم المصدر غير صحيح. المطلوب: $EXPECTED_TAG"

for cmd in git tar gzip sha256sum python3 npm node mariadb mariadb-dump systemctl flock df awk curl; do need "$cmd"; done
[ -x "$PANEL_BIN" ] || die "لم أجد YakouPanel في $PANEL_BIN."
[ -d "$SOURCE_DIR/.git" ] || die "مجلد مصدر YakouPanel غير موجود: $SOURCE_DIR."
[ ! -L "$SOURCE_DIR" ] || die "مجلد المصدر رابط رمزي؛ تم إيقاف العملية."

# This bootstrap builds source code on the server, so it is ONLY for an
# explicitly selected development channel. Stable hosts must install a
# published release whose tarball has been signed by the offline release key.
# Never convert a stable production host into an unsigned source-build target.
RELEASE_CHANNEL="$(mariadb --no-defaults --protocol=socket --batch --skip-column-names \
  yakoupanel_panel -e "SELECT release_channel FROM server_settings WHERE id=1;" 2>/dev/null | tr -d '\r')" \
  || die "تعذر قراءة قناة تحديث YakouPanel من قاعدة البيانات؛ تم إيقاف التحديث بأمان."
[ "$RELEASE_CHANNEL" = "development" ] || die "هذا إصدار RC غير موقّع ومخصص لقناة development فقط. القناة الحالية: ${RELEASE_CHANNEL:-غير معروفة}. القناة stable تتطلب إصدارًا موقعًا بمفتاح YakouPanel الرسمي؛ لم يتم تغيير أي شيء."

. /etc/os-release
[ "$ID" = "ubuntu" ] && [ "$VERSION_ID" = "24.04" ] || die "الحزمة مهيأة حاليًا لـ Ubuntu 24.04 فقط."
[ "$(uname -m)" = "x86_64" ] || die "الحزمة مهيأة لمعمارية x86_64 فقط."
[ -x "$GO_ROOT/bin/go" ] || die "Go غير موجود في $GO_ROOT/bin/go."
[ "$("$GO_ROOT/bin/go" version)" = "go version go1.27.3 linux/amd64" ] || die "يلزم Go 1.27.3."
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" = "22" ] || die "يلزم Node.js 22."

install -d -m 0755 /run/lock
exec 9>"$LOCK_FILE"
flock -n 9 || die "توجد عملية تحديث أخرى تعمل الآن."

FREE_MB="$(df -Pm /opt | awk 'NR==2 {print $4}')"
FREE_INODES="$(df -Pi /opt | awk 'NR==2 {print $4}')"
[ "$FREE_MB" -ge 15000 ] || die "المساحة الحرة في /opt أقل من 15GB."
[ "$FREE_INODES" -ge 100000 ] || die "عدد inodes الحرة غير كافٍ."
MEM_MB="$(awk '/^MemTotal:/ {print int($2/1024)}' /proc/meminfo)"
[ "$MEM_MB" -ge 3500 ] || die "يلزم 3.5GB RAM على الأقل."

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP="$BACKUP_ROOT/yakoupanel-pre-2.1-$STAMP"
STAGE="/opt/yakou-release/upgrade-stage-$STAMP"
install -d -m 0700 "$BACKUP" "$STAGE"
STALWART_UNIT="yakoupanel-stalwart.service"
STALWART_STOPPED_FOR_BACKUP=0

cleanup() {
  # If any backup/build step fails while Stalwart is stopped, never leave mail
  # offline as a side effect of an aborted upgrade.
  if [ "$STALWART_STOPPED_FOR_BACKUP" -eq 1 ]; then
    systemctl start "$STALWART_UNIT" >/dev/null 2>&1 || true
  fi
  rm -rf -- "$STAGE"
}
trap cleanup EXIT

log "التحقق من وسم GitHub"
REMOTE_SHA="$(git ls-remote --exit-code "$REPOSITORY" "refs/tags/$TAG^{}" | awk 'NR==1 {print $1}')"
if [ -z "$REMOTE_SHA" ]; then
  REMOTE_SHA="$(git ls-remote --exit-code "$REPOSITORY" "refs/tags/$TAG" | awk 'NR==1 {print $1}')"
fi
[[ "$REMOTE_SHA" =~ ^[0-9a-f]{40}$ ]] || die "تعذر التحقق من Commit الوسم $TAG."
git clone --quiet --depth 1 --branch "$TAG" "$REPOSITORY" "$STAGE/source"
SOURCE_SHA="$(git -C "$STAGE/source" rev-parse HEAD)"
[ "$SOURCE_SHA" = "$REMOTE_SHA" ] || die "Commit المصدر لا يطابق الوسم."
[ -s "$STAGE/source/install.sh" ] || die "install.sh غير موجود."
[ -s "$STAGE/source/panel-api/cmd/server/update.go" ] || die "محرك تحديث YakouPanel غير موجود."
[ -s "$STAGE/source/panel-ui/package.json" ] || die "واجهة React غير موجودة."
ORIGIN="$(git -C "$STAGE/source" remote get-url origin)"
[ "${ORIGIN%.git}" = "${REPOSITORY%.git}" ] || die "المصدر ليس من مستودع YakouPanel الرسمي."

log "حفظ معلومات النسخة الحالية"
{
  echo "backup_utc=$STAMP"
  echo "source_tag=$TAG"
  echo "source_commit=$SOURCE_SHA"
  echo "hostname=$(hostname -f 2>/dev/null || hostname)"
  "$PANEL_BIN" version 2>&1 || true
  echo
} > "$BACKUP/upgrade-info.txt"
chmod 0600 "$BACKUP/upgrade-info.txt"

log "حفظ إعدادات اللوحة وNginx وDNS والبريد"
CONFIG_LIST="$BACKUP/config-paths.txt"
: > "$CONFIG_LIST"
for p in \
  etc/yakoupanel \
  etc/yakoupanel-panel \
  etc/yakou-local-release \
  etc/nginx \
  etc/powerdns \
  etc/stalwart \
  etc/letsencrypt \
  etc/systemd/system/yakoupanel-panel.service \
  etc/systemd/system/yakoupanel-agent.service \
  etc/systemd/system/yakoupanel-kratos.service \
  etc/systemd/system/yakoupanel-stalwart.service \
  etc/systemd/system/yakoupanel-webmail.service
do
  if [ -e "/$p" ] || [ -L "/$p" ]; then printf '%s\n' "$p" >> "$CONFIG_LIST"; fi
done
tar -czpf "$BACKUP/configs.tar.gz" -C / -T "$CONFIG_LIST"
# Preserve application and mail stores as well as panel runtime state.
# Stalwart's RocksDB store is the actual mailbox data, not just configuration.
# Stalwart stores mailboxes in RocksDB. A live filesystem copy is not a
# reliable backup, so stop it cleanly while its store and SQL registry are
# snapshotted. The EXIT trap restores the service if any following step fails.
if [ -d /var/lib/stalwart ] && systemctl is-active --quiet "$STALWART_UNIT"; then
  log "إيقاف Stalwart بشكل آمن لنسخ مخزن البريد"
  # Set the recovery flag BEFORE asking systemd to stop the service. If stop
  # times out or returns an error after partially stopping the process, EXIT
  # cleanup still attempts to bring mail back online.
  STALWART_STOPPED_FOR_BACKUP=1
  systemctl stop "$STALWART_UNIT"
  if systemctl is-active --quiet "$STALWART_UNIT"; then
    die "تعذر إيقاف Stalwart بأمان؛ لم يتم نسخ مخزن البريد."
  fi
fi

for p in \
  var/lib/yakoupanel-panel \
  var/lib/yakoupanel-agent \
  var/lib/yakoupanel \
  var/lib/stalwart \
  var/lib/yakoupanel-stalwart-migrate \
  opt/yakou-apps/traccar
do
  if [ -e "/$p" ] || [ -L "/$p" ]; then printf '%s\n' "$p"; fi
done > "$BACKUP/data-paths.txt"
if [ -s "$BACKUP/data-paths.txt" ]; then
  tar -czpf "$BACKUP/runtime-data.tar.gz" -C / -T "$BACKUP/data-paths.txt"
  tar -tzf "$BACKUP/runtime-data.tar.gz" >/dev/null
fi

log "حفظ المصدر والثنائيات الحالية"
tar -czpf "$BACKUP/source-before-update.tar.gz" -C /opt yakoupanel-panel
BIN_LIST="$BACKUP/binary-paths.txt"
: > "$BIN_LIST"
for p in \
  usr/local/bin/yakoupanel \
  usr/local/bin/yakoupanel-panel \
  usr/local/bin/yakoupanel-agent \
  usr/local/bin/yakoupanel-ssh-shell \
  usr/local/bin/yakoupanel-mailhook \
  usr/local/bin/yakoupanel-webdav \
  usr/local/libexec/yakoupanel/yakoupanel-sendmail
do
  if [ -e "/$p" ] || [ -L "/$p" ]; then printf '%s\n' "$p" >> "$BIN_LIST"; fi
done
tar -czpf "$BACKUP/binaries-before-update.tar.gz" -C / -T "$BIN_LIST"

log "نسخ قواعد MariaDB وPostgreSQL وGPS"
mariadb-dump --no-defaults --protocol=socket -uroot \
  --all-databases --single-transaction --routines --events --triggers --hex-blob \
  > "$BACKUP/mariadb-all.sql"
[ -s "$BACKUP/mariadb-all.sql" ] || die "فشل النسخ الاحتياطي لـMariaDB."
if command -v pg_dumpall >/dev/null 2>&1 && command -v runuser >/dev/null 2>&1; then
  if systemctl is-active --quiet postgresql 2>/dev/null || pgrep -x postgres >/dev/null 2>&1; then
    runuser -u postgres -- pg_dumpall > "$BACKUP/postgresql-all.sql"
    [ -s "$BACKUP/postgresql-all.sql" ] || die "فشل النسخ الاحتياطي لـPostgreSQL."
  fi
fi
TRACCAR_COMPOSE="/opt/yakou-apps/traccar/compose.json"
if [ -s "$TRACCAR_COMPOSE" ] && command -v docker >/dev/null 2>&1; then
  if docker compose -f "$TRACCAR_COMPOSE" ps --status running --services 2>/dev/null | grep -qx db; then
    docker compose -f "$TRACCAR_COMPOSE" exec -T db sh -lc \
      'test -n "$MARIADB_DATABASE" && test -n "$MARIADB_USER" && test -n "$MARIADB_PASSWORD" && MYSQL_PWD="$MARIADB_PASSWORD" mariadb-dump --single-transaction --routines --events --triggers -u"$MARIADB_USER" "$MARIADB_DATABASE"' \
      > "$BACKUP/traccar.sql"
    [ -s "$BACKUP/traccar.sql" ] || die "فشل النسخ الاحتياطي لقاعدة GPS/Traccar."
  fi
fi

# Resume mail immediately after its data and registry snapshots are complete.
if [ "$STALWART_STOPPED_FOR_BACKUP" -eq 1 ]; then
  log "إعادة تشغيل Stalwart بعد اكتمال النسخة الاحتياطية للبريد"
  systemctl start "$STALWART_UNIT"
  systemctl is-active --quiet "$STALWART_UNIT" || die "لم تعد خدمة Stalwart نشطة بعد النسخ الاحتياطي."
  STALWART_STOPPED_FOR_BACKUP=0
fi

(
  cd "$BACKUP"
  find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
)
chmod -R go-rwx "$BACKUP"
log "اكتملت النسخ الاحتياطية: $BACKUP"

log "بناء واجهة YakouPanel والمحدّث المؤقت"
mkdir -p "$STAGE/build-home" "$STAGE/go-cache" "$STAGE/go-mod" "$STAGE/npm-cache"
export HOME="$STAGE/build-home"
export GOCACHE="$STAGE/go-cache"
export GOMODCACHE="$STAGE/go-mod"
export GOPROXY="https://proxy.golang.org,direct"
export GOSUMDB="sum.golang.org"
export GOTOOLCHAIN="local"
export GOFLAGS="-p=2 -mod=readonly"
export GOWORK="off"
export npm_config_cache="$STAGE/npm-cache"
(
  cd "$STAGE/source/panel-ui"
  npm ci --ignore-scripts --no-audit --no-fund
  NODE_OPTIONS="--max-old-space-size=2048" npm run build
)
BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
LDFLAGS="-s -w -X yakoupanel.local/core/panel-api/internal/api.Version=2.1.0-rc1 -X yakoupanel.local/core/panel-api/internal/api.Commit=$SOURCE_SHA -X yakoupanel.local/core/panel-api/internal/api.BuildTime=$BUILD_TIME"
mkdir -p "$STAGE/bin"
(
  cd "$STAGE/source"
  "$GO_ROOT/bin/go" build -trimpath -ldflags "$LDFLAGS" -o "$STAGE/bin/yakoupanel-bootstrap" ./panel-api/cmd/server
)
chmod 0755 "$STAGE/bin/yakoupanel-bootstrap"
"$STAGE/bin/yakoupanel-bootstrap" version | tee "$BACKUP/bootstrap-version.txt"

log "تبديل مجلد المصدر مع الاحتفاظ بالنسخة السابقة في النسخ الاحتياطي"
mv -- "$SOURCE_DIR" "$BACKUP/source-current"
mv -- "$STAGE/source" "$SOURCE_DIR"
chown -R root:root "$SOURCE_DIR"
chmod -R a+rX "$SOURCE_DIR"
git -C "$SOURCE_DIR" remote set-url origin "$REPOSITORY"
[ "$(git -C "$SOURCE_DIR" rev-parse HEAD)" = "$SOURCE_SHA" ] || die "تغير Commit المصدر بعد تجهيزه."

log "تشغيل محرك التحديث الجديد: بناء كامل وترحيلات قاعدة البيانات"
cd "$SOURCE_DIR"
YAKOUPANEL_REPO_DIR="$SOURCE_DIR" \
YAKOUPANEL_GO_ROOT="$GO_ROOT" \
YAKOUPANEL_UPDATE_TARGET_SHA="$SOURCE_SHA" \
"$STAGE/bin/yakoupanel-bootstrap" --config /etc/yakoupanel/config.toml update --force --from-source

log "فحص الإصدار والخدمات"
VERSION_OUTPUT="$("$PANEL_BIN" version)"
printf '%s\n' "$VERSION_OUTPUT"
printf '%s\n' "$VERSION_OUTPUT" | grep -Fq "$SOURCE_SHA" || die "الباينري الجديد لا يعلن Commit المصدر المتوقع."
for unit in \
  yakoupanel-panel.service \
  yakoupanel-agent.service \
  yakoupanel-kratos.service \
  yakoupanel-stalwart.service \
  yakoupanel-webmail.service \
  nginx.service \
  mariadb.service \
  redis-server.service \
  pdns.service
do
  if systemctl list-unit-files "$unit" --no-legend 2>/dev/null | grep -q "$unit"; then
    systemctl is-active --quiet "$unit" || die "الخدمة $unit ليست نشطة بعد التحديث."
  fi
done
nginx -t

log "فحص استجابة API عبر Unix socket"
HEALTH_JSON="$(curl -fsS -m 15 --unix-socket /run/yakoupanel-panel/api.sock http://panel/health)" \
  || die "YakouPanel API لم يستجب على /run/yakoupanel-panel/api.sock."
printf '%s\n' "$HEALTH_JSON" | python3 -c '
import json, sys
data = json.load(sys.stdin)
if data.get("status") != "ok" or not data.get("version"):
    raise SystemExit("API health payload is invalid: " + repr(data))
print("API healthy; version=" + str(data["version"]))
' || die "فشل فحص صحة YakouPanel API."

if [ -s /opt/yakou-apps/traccar/compose.json ] && command -v docker >/dev/null 2>&1; then
  GPS_SERVICES="$(docker compose -f /opt/yakou-apps/traccar/compose.json ps --status running --services 2>/dev/null || true)"
  printf '%s\n' "$GPS_SERVICES"
  printf '%s\n' "$GPS_SERVICES" | grep -qx app || die "تطبيق YakouGPS/Traccar ليس نشطًا."
  printf '%s\n' "$GPS_SERVICES" | grep -qx db || die "قاعدة بيانات YakouGPS/Traccar ليست نشطة."
fi
echo
echo "=============================================================="
echo "تم تحديث YakouPanel 2.1 RC1 بنجاح."
echo "Commit: $SOURCE_SHA"
echo "النسخ الاحتياطية: $BACKUP"
echo "لم يتم حذف مجلدات مواقع العملاء أو قواعد بياناتهم."
echo "احتفظ بنسخة خارجية من مجلد النسخ الاحتياطية."
echo "=============================================================="

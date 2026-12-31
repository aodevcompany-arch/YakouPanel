#!/usr/bin/env bash
# YakouPanel V2.0 RC1 — guided fresh deployment and GPS/SSL recovery.
# This launcher reuses the verified bundled installer; it is not a replacement core.
set -Eeuo pipefail
umask 077

readonly REV=5606ab858f273f9f363fc1cc665edfedfdb9b38e
readonly ZIP=YakouPanel-V2.0-Unified-Native-RC1.zip
readonly BLOB_SHA=0d53f0c9c18f89b7eaed0dfb1bb7e1e2eea011e1
readonly ZIP_SIZE=14329082
readonly URL="https://raw.githubusercontent.com/aodevcompany-arch/YakouPanel/${REV}/${ZIP}"
readonly RELEASE=/opt/yakou-release
readonly CORE_MARK=/etc/yakou-local-release

die(){ printf 'STOP: %s\n' "$*" >&2; exit 1; }
say(){ printf '\n== %s ==\n' "$*"; }
usage(){
  cat <<'HELP'
YakouPanel V2.0 RC1 | Traccar + SSL deployment launcher
Run as a normal interactive SSH user with sudo.
  bash YakouPanel-GPS-SSL-Deploy.sh plan      Show DNS and installation inputs
  bash YakouPanel-GPS-SSL-Deploy.sh install   Fresh VPS only
  bash YakouPanel-GPS-SSL-Deploy.sh status    Inspect installed services
  bash YakouPanel-GPS-SSL-Deploy.sh ssl       Enable panel/mail production TLS (explicit confirmation)
  bash YakouPanel-GPS-SSL-Deploy.sh resume    Resume installed GPS/webmail, no core reinstall
  bash YakouPanel-GPS-SSL-Deploy.sh renew-test Test Certbot renewal without installing new certs
HELP
}
ask(){
  local name=$1 prompt=$2 default=${3-} value
  if [[ -n $default ]]; then
    read -r -p "$prompt [$default]: " value || die 'Input cancelled'
    value=${value:-$default}
  else
    read -r -p "$prompt: " value || die 'Input cancelled'
  fi
  printf -v "$name" '%s' "$value"
}
confirm(){
  local answer
  read -r -p "$1 " answer || die 'Input cancelled'
  [[ $answer == "$2" ]] || die 'Cancelled without proceeding'
}
need_tty(){
  [[ -t 0 && -t 1 ]] || die 'Use an interactive SSH session.'
  [[ $EUID != 0 ]] || die 'Run as normal SSH user (not sudo bash). The installer calls sudo itself.'
}
host_ok(){
  local h=$1
  [[ ${#h} -le 253 && $h =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$ ]]
}
ip_ok(){
  local p=$1 a b c d oct
  [[ $p =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]] || return 1
  IFS=. read -r a b c d <<< "$p"
  for oct in "$a" "$b" "$c" "$d"; do [[ $oct == 0 || $oct != 0* ]] && ((10#$oct<=255)) || return 1; done
}
read_common(){
  ask PUBLIC 'VPS public IPv4 (Elastic IP recommended)'
  ip_ok "$PUBLIC" || die 'Invalid IPv4.'
  ask EMAIL 'ACME contact / initial GPS administrator email'
  [[ $EMAIL =~ ^[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || die 'Invalid email.'
  ask GPS 'Dedicated GPS hostname (gps.example.com)'
  ask WEB 'Dedicated webmail hostname (webmail.example.com)'
  GPS=${GPS,,}; WEB=${WEB,,}
  host_ok "$GPS" && host_ok "$WEB" && [[ $GPS != "$WEB" ]] || die 'GPS/webmail must be distinct DNS hostnames.'
  say 'GPS tracker protocol ports'
  echo 'Enter only ports for devices you actually own/manage.'
  echo 'Example: 5055/tcp for Traccar Client. Other devices require their own protocol.'
  echo 'Leave blank for web-only GPS administration (no device ingestion exposed).'
  ask PORT_INPUT 'Ports, comma separated (example 5055/tcp,5023/tcp; blank = none)'
  PORT_ARGS=(); PORT_LIST=()
  if [[ -n $PORT_INPUT ]]; then
    IFS=, read -ra PORTS <<< "$PORT_INPUT"
    for p in "${PORTS[@]}"; do
      p=${p//[[:space:]]/}
      [[ $p =~ ^(5[0-2][0-9]{2}|5300)/(tcp|udp)$ ]] || die "Invalid GPS port: $p"
      [[ " ${PORT_LIST[*]} " == *" $p "* ]] && continue
      PORT_ARGS+=(--device-port "$p"); PORT_LIST+=("$p")
    done
  fi
}
read_fresh(){
  ask PANEL 'Panel hostname (panel.example.com)'
  PANEL=${PANEL,,}; host_ok "$PANEL" || die 'Invalid panel hostname.'
  MAIL="mail.$PANEL"
  ask NS1 'Nameserver 1 hostname (ns1.example.com)'
  ask NS2 'Nameserver 2 hostname (ns2.example.com)'
  NS1=${NS1,,}; NS2=${NS2,,}
  host_ok "$MAIL" && host_ok "$NS1" && host_ok "$NS2" || die 'Invalid mail/NS hostname.'
  read_common
  local seen=' '
  for h in "$PANEL" "$MAIL" "$GPS" "$WEB" "$NS1" "$NS2"; do
    [[ "$seen" != *" $h "* ]] || die 'All six hostnames must be distinct.'
    seen+="$h "
  done
  INSTALL_ARGS=(--profile full --hostname "$PANEL" --public-ip "$PUBLIC" --ns1 "$NS1" --ns2 "$NS2" --webmail-host "$WEB" --gps-host "$GPS" --email "$EMAIL" --gps-self-service-limit 0 "${PORT_ARGS[@]}")
  say 'DNS plan — create DNS-only A records'
  for h in "$PANEL" "$MAIL" "$GPS" "$WEB" "$NS1" "$NS2"; do
    printf 'A    %-50s %s\n' "$h" "$PUBLIC"
  done
  echo 'This release requires IPv4-only app records; remove conflicting AAAA records.'
  echo 'For Cloudflare, use DNS only during this release installation.'
  echo 'Allow inbound TCP 80,443,8443, and SSH from trusted admin addresses in your VPS firewall/security group.'
  echo 'For a mail service configured by the full profile, review mail/DNS ports separately; never expose databases.'
  if (("${#PORT_LIST[@]}")); then printf 'Allow only necessary GPS devices/sources on: %s\n' "${PORT_LIST[*]}"; fi
  printf 'Panel: https://%s:8443/yakou-admin/\nGPS: https://%s/\nWebmail: https://%s/\n' "$PANEL" "$GPS" "$WEB"
}
preflight_os(){
  [[ -r /etc/os-release ]] || die 'OS not identified.'
  . /etc/os-release
  case "$ID:$VERSION_ID" in ubuntu:24.04|debian:13) ;; *) die 'Ubuntu 24.04 LTS or Debian 13 required.';; esac
  [[ $(uname -m) == x86_64 ]] || die 'The source release requires an amd64 VPS.'
  [[ -d /run/systemd/system ]] || die 'A systemd VPS is required.'
  command -v sudo >/dev/null || die 'sudo required.'
}
fresh_guard(){
  local path
  for path in /opt/yakou-release /opt/yakou-gps-native /opt/yakou-apps /etc/yakou-local-release /etc/yakoupanel /etc/yakoupanel-panel /opt/jabali-panel /etc/jabali /etc/jabali-panel /etc/stalwart /var/lib/stalwart /usr/local/cpanel /usr/local/psa /usr/local/CyberCP /usr/local/directadmin /etc/ispconfig; do
    [[ ! -e $path && ! -L $path ]] || die "Existing installation/partial run at $path. Use status or resume, never reinstall."
  done
}
verify_zip(){
  python3 - "$1" "$ZIP_SIZE" "$BLOB_SHA" <<'PY'
import hashlib, os, sys, zipfile
from pathlib import PurePosixPath
path, expected_size, expected_sha = sys.argv[1:]
size = os.path.getsize(path)
if size != int(expected_size): raise SystemExit(f'unexpected archive size: {size}')
h = hashlib.sha1()
h.update(f'blob {size}\0'.encode())
with open(path, 'rb') as f:
    for chunk in iter(lambda: f.read(1024 * 1024), b''):
        h.update(chunk)
if h.hexdigest() != expected_sha: raise SystemExit('GitHub blob identity mismatch; do not execute')
with zipfile.ZipFile(path) as z:
    for member in z.infolist():
        name = PurePosixPath(member.filename)
        if not name.parts or name.is_absolute() or '..' in name.parts or name.parts[0] != 'YakouPanel-V2.0-Unified-Native-RC1': raise SystemExit('unsafe archive member')
    if z.testzip() is not None: raise SystemExit('archive CRC failed')
print('Pinned Git blob identity and ZIP integrity verified.')
PY
}
require_core(){
  need_tty
  command -v sudo >/dev/null || die 'sudo required.'
  sudo test -f "$CORE_MARK" || die 'No installed YakouPanel core detected. Use install on a clean VPS.'
  sudo test -x /usr/local/bin/yakoupanel-panel || die 'Core binary missing. Inspect the failed core install before resuming.'
}
run_install(){
  need_tty; preflight_os; fresh_guard
  read_fresh
  confirm 'Create all DNS records, configure firewall/security group and take a snapshot. Type PREPARE to continue:' PREPARE
  sudo -v
  sudo apt-get update
  sudo apt-get install -y --no-install-recommends ca-certificates curl unzip python3 dnsutils iproute2
  local work dir
  work=$(mktemp -d "$HOME/yakou-v2-deploy.XXXXXXXX") || die 'Cannot create download directory'
  dir="$work/YakouPanel-V2.0-Unified-Native-RC1"
  say "Download pinned release: $REV"
  curl -fL --retry 3 --connect-timeout 15 --max-time 300 "$URL" -o "$work/$ZIP"
  verify_zip "$work/$ZIP"
  unzip -q "$work/$ZIP" -d "$work"
  ( cd "$dir"; bash verify-release.sh )
  say 'Read-only full DNS/system preflight'
  ( cd "$dir"; python3 preflight.py "${INSTALL_ARGS[@]}" )
  say 'Full source and native GPS build, then interactive installer'
  echo 'The original installer will independently require INSTALL after the builds.'
  if (cd "$dir"; bash employee-install.sh "${INSTALL_ARGS[@]}"); then
    say 'Installer returned successfully. Verify live services.'
    echo 'Run: bash YakouPanel-GPS-SSL-Deploy.sh status'
    printf 'GPS: https://%s/ | panel: https://%s:8443/yakou-admin/\n' "$GPS" "$PANEL"
  else
    local rc=$?
    echo "Original installer returned exit $rc. Download/build files retained: $work" >&2
    if sudo test -f "$CORE_MARK"; then
      echo 'Core marker exists: do NOT rerun install. Use status, fix DNS/TLS or build errors, then resume.' >&2
    else
      echo 'No core marker: inspect errors and any partial installation before attempting again.' >&2
    fi
    return "$rc"
  fi
}
run_status(){
  require_core
  if sudo test -x /usr/local/bin/yakou-suite; then sudo /usr/local/bin/yakou-suite status; else
    sudo /usr/local/bin/yakoupanel-panel panel-cert status
    die 'Suite entrypoint missing; inspect the release installation.'
  fi
  sudo systemctl list-timers certbot.timer --all --no-pager || true
}
run_ssl(){
  require_core
  say 'Current panel certificate state'
  sudo /usr/local/bin/yakoupanel-panel panel-cert status
  echo 'Only enable production Let’s Encrypt after DNS points here and inbound 80/443 works.'
  echo 'This uses the core agent; no --force-renewal, no Nginx overwrite.'
  confirm 'Type ENABLE-TLS to enable panel and mail TLS:' ENABLE-TLS
  local failed=0 kind
  for kind in hostname mail; do
    if ! sudo /usr/local/bin/yakoupanel-panel panel-cert toggle "$kind" --le=true --staging=false; then
      echo "Certificate toggle failed for $kind; inspect status and observe rate-limit retry window." >&2
      failed=1
    fi
  done
  sudo systemctl enable --now certbot.timer || failed=1
  sudo /usr/local/bin/yakoupanel-panel panel-cert status || failed=1
  echo 'GPS HTTPS publication is handled by resume; independently check actual listener and firewall state.'
  return "$failed"
}
run_resume(){
  require_core
  sudo test -x /usr/local/bin/yakou-suite || die 'Suite entrypoint missing.'
  sudo test -f "$RELEASE/native-assets.py" || die 'Native asset verifier missing. Do not create an independent Traccar instance.'
  sudo python3 "$RELEASE/native-assets.py" check /opt/yakou-gps-native/web || die 'Native GPS assets are missing or invalid. Repair original build first.'
  if sudo test -f "$RELEASE/suite-settings.json"; then
    echo 'Using original saved suite settings; hosts, account data, Docker volumes and device ports are preserved.'
    confirm 'After reviewing status and resolving DNS/TLS errors, type RESUME:' RESUME
    sudo /usr/local/bin/yakou-suite resume
  else
    say 'Core exists but original AutoSuite settings were never saved'
    ask MAIL 'Existing core mail hostname (mail.panel.example.com)'
    MAIL=${MAIL,,}; host_ok "$MAIL" || die 'Invalid mail hostname.'
    read_common
    [[ $MAIL != "$GPS" && $MAIL != "$WEB" ]] || die 'Distinct app hostnames required.'
    echo 'No core reinstall, no Docker volume deletion, no forced ACME requests.'
    confirm 'Confirm the exact original DNS/port configuration and type RESUME:' RESUME
    sudo /usr/local/bin/yakou-suite resume --mail-host "$MAIL" --webmail-host "$WEB" --gps-host "$GPS" --public-ip "$PUBLIC" --email "$EMAIL" --gps-self-service-limit 0 "${PORT_ARGS[@]}"
  fi
  sudo /usr/local/bin/yakou-suite status
}
case "${1:-help}" in
  help|-h|--help) usage ;;
  plan) [[ $# == 1 ]] || die 'Unexpected arguments'; need_tty; read_fresh ;;
  install) [[ $# == 1 ]] || die 'Unexpected arguments'; run_install ;;
  status) [[ $# == 1 ]] || die 'Unexpected arguments'; run_status ;;
  ssl) [[ $# == 1 ]] || die 'Unexpected arguments'; run_ssl ;;
  resume) [[ $# == 1 ]] || die 'Unexpected arguments'; run_resume ;;
  renew-test) [[ $# == 1 ]] || die 'Unexpected arguments'; require_core; sudo certbot renew --dry-run ;;
  *) usage; die 'Unknown command';;
esac

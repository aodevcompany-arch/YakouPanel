#!/usr/bin/env bash
# Dedicated unattended deployment of the existing YakouPanel V2.0 RC1.
# Run ONLY on a new Ubuntu 24.04/Debian 13 amd64 VPS as a normal SSH account.
# Safety: DNS, platform, fresh-install, build and source checks stay mandatory.
set -Eeuo pipefail
umask 077

readonly BASE_DOMAIN=boxed.website
readonly PANEL=panel.boxed.website
readonly MAIL=mail.panel.boxed.website
readonly GPS=gps.boxed.website
readonly WEBMAIL=webmail.boxed.website
readonly NS1=ns1.boxed.website
readonly NS2=ns2.boxed.website
readonly EMAIL=admin@boxed.website
readonly REV=5606ab858f273f9f363fc1cc665edfedfdb9b38e
readonly ZIP=YakouPanel-V2.0-Unified-Native-RC1.zip
readonly ZIP_SIZE=14329082
readonly ZIP_BLOB=0d53f0c9c18f89b7eaed0dfb1bb7e1e2eea011e1
readonly URL="https://raw.githubusercontent.com/aodevcompany-arch/YakouPanel/${REV}/${ZIP}"
readonly SOURCE_SHA=d9ab5c51773a0d7ca0fb775d353102e960fcfc1651b126806dd2c74d362d90be
readonly OUTER_SHA=082a5426cdbb0a4dbb5aa6c731b0dff8915eb97de376b3abca791e356304dd24
readonly INNER_SHA=647cea874eacdb1bf90ea1d31ee999b040d9fe67b67459c39b1ab4d072afa728

say(){ printf '\n== %s ==\n' "$*"; }
die(){ printf '\nSTOP: %s\n' "$*" >&2; exit 1; }

usage(){
 cat <<'HELP'
Boxed.website | unattended full YakouPanel, Traccar, SSL, Mail
Usage:
  bash Boxed-Website-AutoInstall.sh --plan
  bash Boxed-Website-AutoInstall.sh
No interactive questions. Installation is explicit authorization to configure a clean VPS.
Requires passwordless sudo, correct public DNS and inbound ports.
HELP
}

if [[ ${1:-} == --help || ${1:-} == -h ]];then usage;exit 0;fi
if [[ ${1:-} == --plan && $# == 1 ]];then
  say 'Boxed.website configuration (no changes)'
  printf '%s\n' "Main domain: $BASE_DOMAIN" "Panel: https://$PANEL:8443/yakou-admin/" "GPS: https://$GPS/" "Webmail: https://$WEBMAIL/" "Mail host: $MAIL" "Nameservers: $NS1, $NS2" "Admin/ACME email: $EMAIL" "GPS protocol: 5055/tcp (Traccar Client)" 'Profile: full' 'Automatic GPS self-service: off until administrator approves'
  echo 'Public IPv4 is detected on the VPS. DNS-only A records must already point directly there.'
  exit 0
fi
(($#==0)) || die 'Unknown argument. Use --help.'

[[ $EUID != 0 ]] || die 'Run as a normal SSH account (e.g. ubuntu), not root. The script invokes sudo -n.'
[[ -r /etc/os-release ]] || die 'OS not identified.'
. /etc/os-release
case "$ID:$VERSION_ID" in ubuntu:24.04|debian:13) ;; *) die 'Ubuntu 24.04 LTS or Debian 13 required.';; esac
[[ $(uname -m) == x86_64 && -d /run/systemd/system ]] || die 'A systemd amd64 VPS is required.'
command -v sudo >/dev/null || die 'sudo not available.'
sudo -n true || die 'Passwordless sudo is required for a no-input installation.'

# Do not reuse an existing or partially installed production server.
for path in /opt/yakou-release /opt/yakou-gps-native /opt/yakou-apps /etc/yakou-local-release /etc/yakoupanel /etc/yakoupanel-panel /opt/jabali-panel /etc/jabali /etc/jabali-panel /etc/stalwart /var/lib/stalwart /usr/local/cpanel /usr/local/psa /usr/local/CyberCP /usr/local/directadmin /etc/ispconfig; do
 [[ ! -e $path && ! -L $path ]] || die "Existing/partial installation at $path. Do NOT rerun on top of it; inspect status/resume."
done

if command -v ss >/dev/null && ss -H -lnt | awk '$4 ~ /:(25|80|443|465|587|993|3306|8443)$/ {found=1} END {exit !found}'; then
 die 'Conflicting web/mail/database listener. Use a fresh VPS.'
fi
mem=$(awk '/^MemTotal:/{print int($2/1024)}' /proc/meminfo)
((mem>=1800)) || die 'At least 2 GB RAM required; 8 GB recommended.'
for path in / /var /opt "$HOME"; do
  free=$(df -Pm "$path" | awk 'NR==2{print $4}')
  inode=$(df -Pi "$path" | awk 'NR==2{print $4}')
  [[ $free =~ ^[0-9]+$ && $inode =~ ^[0-9]+$ ]] && ((free>=15000 && inode>=100000)) || die "Insufficient disk space or inodes: $path"
done

WORK=$(mktemp -d "$HOME/boxed-yakou-install.XXXXXXXX") || die 'Cannot create private build workspace'
readonly WORK
LOG="$WORK/deployment.log"
# Logs are private. The upstream installer may print initial credentials: do not share them.
exec > >(tee -a "$LOG") 2>&1
trap 'rc=$?; printf "\nDEPLOYMENT STOPPED (exit %d). Private log: %s\n" "$rc" "$LOG" >&2; if sudo -n test -f /etc/yakou-local-release; then echo "Core marker exists. Do not install again; run sudo yakou-suite status."; fi; exit "$rc"' ERR

say 'Installing build prerequisites without prompts'
sudo -n env DEBIAN_FRONTEND=noninteractive apt-get update
sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates curl unzip python3 dnsutils iproute2 util-linux
export DEBIAN_FRONTEND=noninteractive

# No reliance on a public-to-private EC2 NAT mapping from DNS.
# IMDSv2 checks only public IPv4, not any identity/role credentials.
PUBLIC=''
TOKEN=$(curl --noproxy '*' -fsS --connect-timeout 1 --max-time 2 -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token 2>/dev/null || true)
if [[ -n $TOKEN ]];then
 PUBLIC=$(curl --noproxy '*' -fsS --connect-timeout 1 --max-time 2 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || true)
fi
unset TOKEN
[[ -n $PUBLIC ]] || PUBLIC=$(curl --noproxy '*' -4fsS --connect-timeout 5 --max-time 15 https://checkip.amazonaws.com)
PUBLIC=$(printf '%s' "$PUBLIC" | tr -d '[:space:]')
python3 - "$PUBLIC" <<'PY'
import ipaddress, sys
try:
    ip = ipaddress.IPv4Address(sys.argv[1])
    if not ip.is_global or ip.is_multicast: raise ValueError()
except ValueError:
    raise SystemExit('Public IPv4 auto-detection failed; check VPS networking.')
print('Detected public IPv4:',ip)
PY

say 'Checking public DNS before any panel installation'
# The source preflight uses exactly these six DNS records and requires direct IPv4.
for host in "$PANEL" "$MAIL" "$GPS" "$WEBMAIL" "$NS1" "$NS2"; do
 a=$(dig @1.1.1.1 "$host" A +short +time=4 +tries=1 | sort -u)
 v6=$(dig @1.1.1.1 "$host" AAAA +short +time=4 +tries=1)
 if [[ $a != "$PUBLIC" || -n $v6 ]];then
   printf 'DNS BLOCKED: %s must have only A -> %s (DNS only; remove conflicting AAAA).\n' "$host" "$PUBLIC" >&2
   exit 2
 fi
 echo "[OK] $host -> $PUBLIC"
done
echo "Base domain remains available for hosting: $BASE_DOMAIN"
echo 'Confirm external security group allows TCP 80/443/8443 and SSH, and 5055/tcp only for required tracker sources.'
echo 'The script does not modify cloud security groups or your external DNS provider.'

say 'Downloading exact pinned release'
curl -fL --retry 3 --connect-timeout 15 --max-time 300 "$URL" -o "$WORK/$ZIP"
# Validate downloaded archive identity, size, CRC, and expected paths.
python3 - "$WORK/$ZIP" "$ZIP_SIZE" "$ZIP_BLOB" <<'PY'
import hashlib, os, sys, zipfile
from pathlib import PurePosixPath
p, expected_size, expected_blob = sys.argv[1:]
size = os.path.getsize(p)
if size != int(expected_size): raise SystemExit('ZIP size mismatch')
h = hashlib.sha1(f'blob {size}\0'.encode())
with open(p, 'rb') as f:
    for chunk in iter(lambda:f.read(1048576), b''): h.update(chunk)
if h.hexdigest()!=expected_blob: raise SystemExit('Pinned Git blob identity mismatch. Do not execute.')
with zipfile.ZipFile(p) as z:
    for m in z.infolist():
        name=PurePosixPath(m.filename)
        if not name.parts or name.is_absolute() or '..' in name.parts or name.parts[0]!='YakouPanel-V2.0-Unified-Native-RC1':
            raise SystemExit('Unsafe ZIP member')
    if z.testzip() is not None: raise SystemExit('ZIP CRC failed')
print('Pinned ZIP integrity verified.')
PY
unzip -q "$WORK/$ZIP" -d "$WORK"
REL="$WORK/YakouPanel-V2.0-Unified-Native-RC1"
cd "$REL"
bash verify-release.sh
printf '%s  %s\n%s  %s\n' "$SOURCE_SHA" source.tar.gz "$OUTER_SHA" install.sh | sha256sum -c -
tar -xOzf source.tar.gz ./install.sh | sha256sum | grep -Fqx "$INNER_SHA  -" || die 'Unexpected nested core installer.'

say 'Applying tightly scoped unattended launcher patch'
# Keep the original source archive untouched. Patch only this temporary copy of
# the verified outer orchestration script, replacing exact known lines.
# Do not bypass the platform, existing-install, DNS, source, native asset or
# full build checks. Recalculate just the modified outer install.sh manifest row.
python3 - "$EMAIL" "$OUTER_SHA" <<'PY'
import hashlib, pathlib, sys
email, old_sha = sys.argv[1:]
p = pathlib.Path('install.sh')
s = p.read_text()
def once(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit('Unexpected release installer; refused to patch: ' + old[:100])
    s = s.replace(old,new,1)
once("[[ -t 0 && -t 1 ]] || fail 'Use an interactive SSH terminal.'",
     "# Dedicated Boxed.website launcher: explicit invocation authorizes unattended install.")
once("read -r -p 'After successful core and GPS builds and snapshot, type INSTALL to proceed: ' CONFIRM\n[[ $CONFIRM == INSTALL ]] || fail 'Cancelled.'",
     "echo 'Unattended install authorized by Boxed.website launcher; verified builds required.'")
once('YAKOUPANEL_NS2_NAME="$NS2" \\',
     'YAKOUPANEL_NS2_NAME="$NS2" YAKOUPANEL_NONINTERACTIVE=1 YAKOUPANEL_ADMIN_EMAIL="'+email+'" DEBIAN_FRONTEND=noninteractive \\')
once('bash "$REPO/install.sh" --hostname "$HOST"',
     'bash "$REPO/install.sh" --hostname "$HOST" --yes')
once('/usr/local/bin/yakoupanel-panel panel-cert toggle "$kind" --le=true --staging=false',
     '/usr/local/bin/yakoupanel-panel panel-cert toggle "$kind" --le=true --staging=false || echo "WARNING: $kind TLS toggle did not finish; GPS stage will still run." >&2')
once('systemctl enable --now certbot.timer',
     'systemctl enable --now certbot.timer || echo "WARNING: certbot timer requires review." >&2')
p.write_text(s)
m=pathlib.Path('SHA256SUMS')
original=m.read_text()
row=old_sha+'  install.sh'
if original.count(row)!=1: raise SystemExit('Original outer manifest row missing')
m.write_text(original.replace(row,hashlib.sha256(p.read_bytes()).hexdigest()+'  install.sh',1))
print('Only verified outer install.sh changed; nested source archive remains original.')
PY
bash -n install.sh
sha256sum -c SHA256SUMS

ARGS=(--hostname "$PANEL" --profile full --public-ip "$PUBLIC" --ns1 "$NS1" --ns2 "$NS2" --webmail-host "$WEBMAIL" --gps-host "$GPS" --email "$EMAIL" --gps-self-service-limit 0 --device-port 5055/tcp)
# Every phase is detached from the controlling TTY and consumes /dev/null.
# Thus unexpected prompts cannot block waiting for typed input.
run_headless(){ setsid --wait "$@" </dev/null; }

say 'Upstream preflight, full build and GPS UI build'
run_headless python3 preflight.py "${ARGS[@]}"
run_headless bash prepare-build.sh
run_headless bash build-check.sh --full
NATIVE="$WORK/native"
mkdir -m 0700 "$NATIVE"
run_headless bash gps-native/build.sh "$NATIVE"
say 'Installing core and GPS suite — no human input'
run_headless sudo -n bash "$REL/install.sh" "${ARGS[@]}" --native-build "$NATIVE/source/build"

say 'Final local status and strict certificate validation'
# Core stage and AutoSuite may return 0 while asynchronous certificate
# recovery is still pending. Inspect progress before declaring success.
sudo -n /usr/local/bin/yakou-suite status || true
sudo -n systemctl is-active --quiet certbot.timer || echo 'WARNING: Certbot timer not active; inspect service.'
if ! sudo -n python3 - <<'PY'
import json
from pathlib import Path
p=Path('/opt/yakou-release/suite-progress.json')
if not p.is_file(): raise SystemExit('Missing suite progress')
d=json.loads(p.read_text())
print('GPS:',d.get('gps'),'Webmail:',d.get('mail'))
raise SystemExit(0 if d.get('gps')=='ready' and d.get('mail')=='ready' else 1)
PY
then
 echo 'Core installed, but AutoSuite is not fully ready. Do not reinstall. Inspect: sudo yakou-suite status; sudo yakou-suite resume' >&2
 exit 3
fi
local_ip=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++)if($i=="src"){print $(i+1);exit}}')
if ! curl --noproxy '*' -fsS --max-time 15 --resolve "$PANEL:8443:127.0.0.1" "https://$PANEL:8443/health" >/dev/null \
 && ! curl --noproxy '*' -fsS --max-time 15 --resolve "$PANEL:8443:$local_ip" "https://$PANEL:8443/health" >/dev/null;then
 echo 'Panel HTTPS health verification failed or certificate is pending. Inspect panel-cert status; do not force retries.' >&2
 exit 4
fi
sudo -n systemctl is-active --quiet certbot.timer || die 'Core and GPS HTTPS ready, but certificate renewal timer inactive.'
printf '\nLOCAL CHECKS PASSED\nPanel: https://%s:8443/yakou-admin/\nGPS: https://%s/\nWebmail: https://%s/\nPrivate log: %s\n' "$PANEL" "$GPS" "$WEBMAIL" "$LOG"
echo 'Still test access externally, account login and actual tracker data. Do not share initial credentials.'

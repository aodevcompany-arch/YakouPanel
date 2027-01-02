#!/usr/bin/env bash
# YakouSuite Access RC1 deployment resume. No database deletion, no reinstall.
# Run as a regular SSH user with passwordless sudo. Reuses the completed, verified build; no npm or Go rebuild.
set -Eeuo pipefail
umask 077
RELEASE=/opt/yakou-release
SRC="$RELEASE/source.tar.gz"
LIVE=/opt/yakoupanel-panel
WORKER="$RELEASE/gps-tenant-worker.py"
PANEL_BIN=/usr/local/bin/yakoupanel-panel
ORIG_ARCHIVE=d9ab5c51773a0d7ca0fb775d353102e960fcfc1651b126806dd2c74d362d90be
die(){ echo "STOP: $*" >&2; exit 1; }
if [[ ${1:-} == --help ]]; then echo 'Usage: bash YakouSuite-Access-Resume.sh (resume previous completed RC1 access build)';exit 0;fi
(($#==0)) || die 'Unknown argument.'
[[ $EUID != 0 ]] || die 'Use the original normal SSH account (ubuntu), not root.'
[[ $(uname -m) == x86_64 ]] || die 'amd64 required.'
sudo -n true || die 'Passwordless sudo required.'
sudo -n test -f /etc/yakou-local-release || die 'YakouPanel core marker missing.'
sudo -n test -x "$PANEL_BIN" || die 'Panel binary missing.'
sudo -n test -f "$WORKER" || die 'Original tenant worker missing.'
sudo -n test -d "$LIVE/panel-ui/dist" || die 'Original deployed UI missing.'
grep -Fqx '2.0 RC1 native web bundle (core 1.5.0-beta.1)' "$RELEASE/suite-app-release" || die 'Unsupported installed suite release.'
printf '%s  %s\n' "$ORIG_ARCHIVE" "$SRC" | sha256sum -c - || die 'Original source archive differs.'
expected_commit=$(sed -n '2p' /etc/yakou-local-release)
[[ $expected_commit =~ ^[a-f0-9]{40}$ ]] || die 'Unrecognized core release commit.'
live_commit=$(sudo -n git -C "$LIVE" rev-parse HEAD)
[[ $live_commit == "$expected_commit" ]] || die 'Core checkout changed after installation; do not replace it with RC1.'
sudo -n systemctl is-active --quiet yakoupanel-panel || die 'Panel is not currently healthy.'

for c in python3 curl sha256sum; do command -v "$c" >/dev/null || die "Missing $c"; done
GO=/usr/local/go/bin/go
[[ -x $GO ]] || die 'Original Go toolchain missing.'
# Only resume a previous explicit build that reached Phase 3.
WORK=$(python3 - "$HOME" <<'PICK'
import pathlib,sys,os,stat
home=pathlib.Path(sys.argv[1])
paths=[]
for d in home.glob("yakou-suite-access.*"):
    log=d/"build.log"
    if d.is_symlink() or not d.is_dir() or d.stat().st_uid!=os.getuid() or d.stat().st_mode&0o077 or not log.is_file() or log.is_symlink():continue
    txt=log.read_text(errors="replace")
    if "Phase 3: back up and deploy the verified panel build" in txt and "yakoupanel.local/core/panel-api/internal/api" in txt and (d/"yakoupanel-panel").is_file() and (d/"src/panel-ui/dist/index.html").is_file():
        paths.append((log.stat().st_mtime,d))
if not paths:raise SystemExit("No completed previous access build found; do not redeploy an incomplete build.")
print(max(paths)[1])
PICK
)
echo "Reusing completed build: $WORK"
echo "Resume log: $WORK/deploy-resume.log"
exec > >(tee -a "$WORK/deploy-resume.log") 2>&1
python3 - "$WORK" <<'VERIFY'
import hashlib, pathlib, re, sys, os, stat
w=pathlib.Path(sys.argv[1])
expected={'src/panel-api/internal/api/yakou_gps.go': 'f712e1d23bba82b01605178eba246200ad4b3db0b4e4e8e1b8bcde8c69b639e7', 'src/panel-api/internal/api/yakou_gps_test.go': '1f056ced7fc4329e81bfce5d7c242437063cdbeca008830af2891dffbda22f4b', 'src/panel-api/internal/api/mailboxes.go': '299151eb8bb135119d328bfcfab9ca0ed6bbda7244c8a3fe8a96a75d1b6803cb', 'src/panel-ui/src/shells/shared/YakouTenantSuite.tsx': '9be7b36ed82b3a66ca915029031b40e091d4e653e20c833b1c6999c9de55e4a0', 'gps-tenant-worker.py': '7b10c99bf220ca897c42a4a0a1db0dac645dd6bed691f513909e95c9f4bedbcf', 'gps-sso-broker.py': 'b755b4972f1814939b8bf6de93d6bb7954141b5facbb86a01b90f4bf7b0cada9', 'yakou-gps-sso.service': '658a05d3aca9571b059f55e2eb4f202de2f2f494a464d948567e112d9c3aa3e7', 'test-sso.py': 'd98f577f1bdbbeb451f0319196af22ccc8a20e3cb86f53d6c8cfdf7fa4a6e081', 'test-reactivate.py': '39fb04818b3327cebdc3827ef8e55a113a4b2585b3671a0b47e4308b38aaf513', 'nginx-locations.txt': 'a100d3445f817c14dcc8d8f904ca42251c89eda366c1ce2cac2c86c8d80e856d'}
for rel,h in expected.items():
    p=w/rel
    if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=h:
        raise SystemExit("STOP: Prior build input did not match the pinned release: "+rel)
b=w/"yakoupanel-panel"
if b.is_symlink() or b.stat().st_uid!=os.getuid() or not b.stat().st_mode&stat.S_IXUSR:
    raise SystemExit("STOP: unexpected binary ownership or mode")
raw=b.read_bytes()
if not raw.startswith(b"\x7fELF") or b"1.5.0-beta.1-suite-access.1" not in raw or b"roundcube-sso" not in raw or b"/gps/password" not in raw:
    raise SystemExit("STOP: compiled panel binary does not contain the intended release and routes")
dist=w/"src/panel-ui/dist"
for p in dist.rglob("*"):
    if p.is_symlink() or (not p.is_dir() and not p.is_file()):
        raise SystemExit("STOP: unsafe artifact type "+str(p))
html=(dist/"index.html").read_text()
entries=re.findall(r'<script[^>]+src=["\'](/assets/[^"\']+\.js)["\']',html)
if not entries or any(not re.fullmatch(r"/assets/[A-Za-z0-9_.-]+\.js",e) or not (dist/e.lstrip("/")).is_file() for e in entries):
    raise SystemExit("STOP: compiled UI entry script missing")
markers=(b"Open GPS (automatic login)",b"Set GPS password",b"Open Roundcube (automatic login)",b"Set mailbox password")
found={}
for p in (dist/"assets").glob("*.js"):
    raw=p.read_bytes()
    for marker in markers:
        if marker in raw:found[marker]=p
if len(found)!=len(markers):raise SystemExit("STOP: missing controls in previous compiled UI")
# Verify on deployed HTTPS the exact JS chunks that implement the four controls.
(w/"resume-assets.txt").write_text("\n".join(sorted(set(str(p.relative_to(dist)) for p in found.values())))+"\n")
(w/"resume-entries.txt").write_text("\n".join(entries)+"\n")
print("Verified pinned build inputs; compiled binary includes new release/routes; UI has all four controls.")
VERIFY
"$GO" version -m "$WORK/yakoupanel-panel" | grep -F 'yakoupanel.local/core/panel-api/cmd/server' >/dev/null || die 'Build binary is not the original panel server.'
python3 -B "$WORK/test-reactivate.py"
SSO_REQUIRE_UNIX_TEST=1 python3 -B "$WORK/test-sso.py"
echo 'Resume: deploy the already-built panel and check both HTTPS locations after Nginx reload'
sudo -n bash -s -- "$WORK" "$expected_commit" <<'ROOT_DEPLOY'
set -Eeuo pipefail
umask 077
work=$1; commit=$2
release=/opt/yakou-release
live=/opt/yakoupanel-panel
binary=/usr/local/bin/yakoupanel-panel
worker=$release/gps-tenant-worker.py
dist=$live/panel-ui/dist
timer=yakou-gps-tenant.timer
service=yakou-gps-tenant.service
die(){ echo "STOP: $*" >&2; exit 1; }
health(){
 local h ip
 h=$(hostname -f)
 [[ $h =~ ^[A-Za-z0-9.-]+$ ]] || return 1
 ip=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++)if($i=="src"){print $(i+1);exit}}')
 curl --noproxy '*' -fsS --max-time 10 --resolve "$h:8443:127.0.0.1" "https://$h:8443/health" >/dev/null 2>&1 ||
 curl --noproxy '*' -fsS --max-time 10 --resolve "$h:8443:$ip" "https://$h:8443/health" >/dev/null 2>&1
}
exec 9>/run/lock/yakou-gps-reactivate-hotfix.lock
flock -n 9 || die 'Another hotfix is in progress.'
[[ $(git -C "$live" rev-parse HEAD) == "$commit" ]] || die 'Live core updated during build.'
systemctl is-active --quiet yakoupanel-panel && health || die 'Existing panel HTTPS health check failed; no changes.'
# Check the original files again immediately before deployment.
python3 - "$live" "$worker" <<'PY'
import hashlib,pathlib,sys
root=pathlib.Path(sys.argv[1]); worker=pathlib.Path(sys.argv[2])
checks={
 root/'panel-api/internal/api/yakou_gps.go':('e493cc1057bc32a61e42fdb0c40163a689fd37ff633ac7c48864c0adcadc09c4', '79d772416fa52fa4161307548620e948dd2cf6e48fbd71f9550067c9d8f096b4', 'f576e742db468759d4e8c0840669f0837ea1a69a63e28a1959abd9de27cf544e', 'f712e1d23bba82b01605178eba246200ad4b3db0b4e4e8e1b8bcde8c69b639e7'),
 root/'panel-api/internal/api/yakou_gps_test.go':('17d10685ff205617bb6ce631e94cde5e471bd868eaeebb89088a6fdbf171b486', '2ee67547c391a6fa5271714a91f49b0fa83b343da715e6e7f794435253a7f1d1', '1f056ced7fc4329e81bfce5d7c242437063cdbeca008830af2891dffbda22f4b'),
 root/'panel-api/internal/api/mailboxes.go':('9dd8301f113a9b54d485b2a8367bf27c75af6ef496d85316852f4741b4a67303', '299151eb8bb135119d328bfcfab9ca0ed6bbda7244c8a3fe8a96a75d1b6803cb'),
 root/'panel-ui/src/shells/shared/YakouTenantSuite.tsx':('b99e34fc03dfeec324ec9cd6d8279c61788f5775c3c273e7f642eaa8187e768e', '53c9829481b5b52668d75afc7974cc38589ea1f028fa253fa1579890feffa43b', 'd2e560a38d138e06cd6e8e058e40575c9a97b58789ae610e4cd2616daf0f7dc5', '9be7b36ed82b3a66ca915029031b40e091d4e653e20c833b1c6999c9de55e4a0'),
 worker:('221362ceb12e4831b67c7fe735f8c02d79d648c9c8e017b378582474f42d2eff', '7b10c99bf220ca897c42a4a0a1db0dac645dd6bed691f513909e95c9f4bedbcf'),
}
for p,allowed in checks.items():
    if p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() not in allowed:
        raise SystemExit('Live source/worker changed: '+str(p))
PY
gps_conf=/etc/nginx/conf.d/90-yakou-app-traccar.conf
mail_conf=/etc/nginx/conf.d/90-yakou-app-roundcube.conf
broker=$release/gps-sso-broker.py
sso_unit=/etc/systemd/system/yakou-gps-sso.service
[[ $(hostname -f) == panel.boxed.website ]] || die 'Expected panel.boxed.website hostname.'
[[ -f "$gps_conf" && ! -L "$gps_conf" ]] || die 'Expected published GPS Nginx configuration missing.'
[[ -f "$mail_conf" && ! -L "$mail_conf" ]] || die 'Expected published Roundcube Nginx config missing.'
old_sso=0;old_sso_active=0;old_sso_enabled=0
if [[ -e "$broker" || -e "$sso_unit" ]]; then
 [[ -f "$broker" && ! -L "$broker" && -f "$sso_unit" && ! -L "$sso_unit" ]] || die 'Incomplete old SSO installation.'
 python3 - "$broker" "$sso_unit" <<'PYOLD'
import hashlib,sys,pathlib
for p,allowed in zip(sys.argv[1:],[('943fcbdd64d6ed927c01ab2ec9bcb8c6c583b38b668b2c1635011ca9ac44edd8', 'b755b4972f1814939b8bf6de93d6bb7954141b5facbb86a01b90f4bf7b0cada9'), ('0f88c86c3d48580cc17c62d3cf1b58ce69899d50527763c2d08b602f963cb5e2', '658a05d3aca9571b059f55e2eb4f202de2f2f494a464d948567e112d9c3aa3e7')]):
    if hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() not in allowed:
        raise SystemExit("Independent broker or systemd version; refusing overwrite")
PYOLD
 old_sso=1
 systemctl is-active --quiet yakou-gps-sso.service && old_sso_active=1 || true
 systemctl is-enabled --quiet yakou-gps-sso.service && old_sso_enabled=1 || true
fi
[[ $(systemctl show -p User --value yakoupanel-panel) == yakoupanel ]] || die 'Unexpected panel service user.'
getent group yakoupanel >/dev/null && getent group www-data >/dev/null || die 'Required isolated socket groups missing.'
systemctl is-active --quiet nginx && systemctl is-active --quiet docker || die 'GPS web service or Docker not running.'
local_ip=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++)if($i=="src"){print $(i+1);exit}}')
[[ $local_ip =~ ^[0-9.]+$ ]] || die 'Could not determine local IPv4.'
gps_curl(){ curl --noproxy '*' --silent --show-error --max-time 15 --resolve "gps.boxed.website:443:$local_ip" "$@"; }
gps_curl --fail 'https://gps.boxed.website/api/server' | python3 -c 'import sys,json; v=json.load(sys.stdin); assert v.get("registration") is False' || die 'GPS HTTPS or closed-registration check failed.'
python3 -B "$work/gps-sso-broker.py" --check-admin || die 'GPS administrator session is unavailable; no production change.'
python3 -B "$work/gps-sso-broker.py" --check-mail || die 'Roundcube login endpoint unavailable; no production change.'
python3 - "$gps_conf" "$mail_conf" "$work/nginx-locations.txt" "$work" <<'PYNGINX'
import pathlib,sys
gps,mail,loc,work=map(pathlib.Path,sys.argv[1:])
gps_loc=loc.read_text()
mail_loc=gps_loc.replace('/yakou/sso/','/yakou/mail/').replace('YakouGPS RC1','Roundcube RC1')
for p,host,port,locations,name in ((gps,'gps.boxed.website',19083,gps_loc,'gps'),(mail,'webmail.boxed.website',19082,mail_loc,'mail')):
    s=p.read_text()
    anchor=f'    location / {{\n        proxy_pass http://127.0.0.1:{port};'
    if s.count(anchor)!=1 or s.count('server_name '+host+';')!=2 or f'ssl_certificate /etc/letsencrypt/live/{host}/fullchain.pem;' not in s:
        raise SystemExit('Unexpected '+name+' Nginx configuration; refusing overwrite.')
    # Only known exact previous locations can be updated, never an arbitrary config.
    if locations in s:s=s.replace(locations,'',1)
    if '/yakou/sso/' in s or '/yakou/mail/' in s:raise SystemExit('Unexpected SSO Nginx location.')
    (work/(name+'-nginx.new')).write_text(s.replace(anchor,locations+anchor,1))
PYNGINX
backup=$(mktemp -d "$release/suite-access-backup.XXXXXXXX")
stage=$(mktemp -d "$live/panel-ui/.suite-access-stage.XXXXXXXX")
old_dist="$live/panel-ui/.suite-access-previous.$(basename "$backup")"
install -m 0644 "$gps_conf" "$backup/gps-nginx.conf"
install -m 0644 "$mail_conf" "$backup/mail-nginx.conf"
if ((old_sso));then install -m 0700 "$broker" "$backup/old-broker.py";install -m 0644 "$sso_unit" "$backup/old-sso.service";fi
install -m 0755 "$binary" "$backup/panel"
install -m 0755 "$worker" "$backup/worker.py"
files=(panel-api/internal/api/mailboxes.go panel-api/internal/api/yakou_gps.go panel-api/internal/api/yakou_gps_test.go panel-ui/src/shells/shared/YakouTenantSuite.tsx)
for rel in "${files[@]}"; do install -D -m 0644 "$live/$rel" "$backup/src/$rel"; done
cp -a "$work/src/panel-ui/dist/." "$stage/"
# Preserve old hashed client chunks during the transition.
if [[ -d "$dist/assets" && -d "$stage/assets" ]]; then cp -a --update=none "$dist/assets/." "$stage/assets/"; fi
chown -R root:root "$stage"; chmod -R a+rX,go-w "$stage"
timer_was_active=0; systemctl is-active --quiet "$timer" && timer_was_active=1 || true
swapped=0
sso_changed=0
conf_changed=0
rollback(){
 local rc=$1
 trap - EXIT ERR INT TERM
 if ((rc==0));then return 0;fi
 set +e
 echo "Deployment failed (exit $rc), restoring previous panel, worker and both web configurations." >&2
 if ((conf_changed));then
   install -m 0644 "$backup/gps-nginx.conf" "$gps_conf"
   install -m 0644 "$backup/mail-nginx.conf" "$mail_conf"
   nginx -t && systemctl reload nginx
 fi
 if ((sso_changed));then
   systemctl stop yakou-gps-sso.service >/dev/null 2>&1 || true
   systemctl disable yakou-gps-sso.service >/dev/null 2>&1 || true
   rm -f "$sso_unit" "$broker"
   if ((old_sso));then
     install -m 0700 "$backup/old-broker.py" "$broker"
     install -m 0644 "$backup/old-sso.service" "$sso_unit"
   fi
   systemctl daemon-reload
   if ((old_sso_enabled));then systemctl enable yakou-gps-sso.service;fi
   if ((old_sso_active));then systemctl start yakou-gps-sso.service;fi
 fi
 if ((swapped));then
   install -m 0755 "$backup/panel" "$binary.rollback"; mv -Tf "$binary.rollback" "$binary"
   install -m 0755 "$backup/worker.py" "$worker"
   for rel in "${files[@]}";do install -m 0644 "$backup/src/$rel" "$live/$rel";done
   if [[ ! -d "$old_dist" && -d "$backup/previous-dist" ]];then old_dist="$backup/previous-dist";fi
   if [[ -d "$old_dist" ]];then
     [[ ! -d "$dist" ]] || mv "$dist" "$backup/failed-dist"
     mv "$old_dist" "$dist"
   fi
   systemctl restart yakoupanel-panel
 fi
 if ((timer_was_active));then systemctl start "$timer";fi
 echo "Backup: $backup" >&2
 exit "$rc"
}
trap 'rollback "$?"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
systemctl stop "$timer"
exec 8>/run/lock/yakou-gps-tenant.lock
flock -w 120 8
# By holding the worker lock, no simultaneous provisioning/revocation can run.
sso_changed=1
if ((old_sso_active));then systemctl stop yakou-gps-sso.service;fi
install -m 0700 "$work/gps-sso-broker.py" "$broker"
install -m 0644 "$work/yakou-gps-sso.service" "$sso_unit"
systemctl daemon-reload
systemctl enable --now yakou-gps-sso.service
for _ in $(seq 1 15); do [[ -S /run/yakou-gps-sso/issue.sock && -S /run/yakou-gps-sso/consume.sock ]] && break; sleep 1; done
systemctl is-active --quiet yakou-gps-sso.service
[[ $(stat -c '%U:%G:%a' /run/yakou-gps-sso/issue.sock) == root:yakoupanel:660 ]]
[[ $(stat -c '%U:%G:%a' /run/yakou-gps-sso/consume.sock) == root:www-data:660 ]]
# Verify service user socket access, without generating an actual grant.
[[ $(sudo -n -u yakoupanel curl --noproxy '*' -sS --max-time 8 -o /dev/null -w '%{http_code}' --unix-socket /run/yakou-gps-sso/issue.sock http://localhost/issue) == 405 ]]
[[ $(sudo -n -u www-data curl --noproxy '*' -sS --max-time 8 -o /dev/null -w '%{http_code}' --unix-socket /run/yakou-gps-sso/consume.sock -H 'Host: gps.boxed.website' -H 'Referer: https://panel.boxed.website:8443/' http://localhost/yakou/sso/start) == 200 ]]
# Only exact SSO paths are added to the two existing TLS vhosts.
cmp -s "$gps_conf" "$backup/gps-nginx.conf"
cmp -s "$mail_conf" "$backup/mail-nginx.conf"
conf_changed=1
install -m 0644 "$work/gps-nginx.new" "$gps_conf"
install -m 0644 "$work/mail-nginx.new" "$mail_conf"
nginx -t
systemctl reload nginx
# A successful reload command only signals the master. The old workers may
# still answer with upstream 404s before the new configuration is active.
# Verify both socket-backed locations with a bounded retry, no nginx restart.
probe_dir=$(mktemp -d "$backup/https-probe.XXXXXXXX")
probe(){
 local host=$1 path=$2 body="$probe_dir/body" status
 status=$(curl --noproxy '*' --silent --show-error --connect-timeout 3 --max-time 8 \
   --resolve "$host:443:$local_ip" -H 'Connection: close' \
   -H 'Referer: https://panel.boxed.website:8443/' \
   -o "$body" -w '%{http_code}' "https://$host$path" 2>/dev/null) || status=000
 if [[ $status == 200 ]] && grep -Fq 'history.replaceState' "$body" && grep -Fq "$path" "$body";then
   echo "200 verified: $host$path"
   return 0
 fi
 echo "Waiting for Nginx: $host$path HTTP $status"
 return 1
}
gps_ready=0;mail_ready=0
for attempt in $(seq 1 30);do
 if ((gps_ready==0));then if probe gps.boxed.website /yakou/sso/start;then gps_ready=1;fi;fi
 if ((mail_ready==0));then if probe webmail.boxed.website /yakou/mail/start;then mail_ready=1;fi;fi
 if ((gps_ready && mail_ready));then break;fi
 sleep 1
done
if ((gps_ready==0 || mail_ready==0));then
 echo 'Nginx did not route one or both paths to the verified socket. Relevant effective directives (no config secrets):'
 nginx -T 2>&1 | grep -E '^# configuration file .*90-yakou-app-(roundcube|traccar)\.conf|^[[:space:]]*server_name (gps|webmail)\.boxed\.website;|^[[:space:]]*location = /yakou/(sso|mail)/(start|consume)|conflicting server name' || true
 die 'SSO HTTPS routing did not converge after Nginx reload; old production files will be restored.'
fi
mail_curl(){ curl --noproxy '*' --silent --show-error --max-time 20 --resolve "webmail.boxed.website:443:$local_ip" "$@"; }
expect_status(){
 local name=$1 expected=$2 status
 shift 2
 status=$("$@" -o /dev/null -w '%{http_code}') || status=000
 echo "$name: HTTP $status (expected $expected)"
 [[ $status == "$expected" ]] || die "$name failed"
}
expect_status 'GPS start without panel referrer' 403 gps_curl 'https://gps.boxed.website/yakou/sso/start'
expect_status 'GPS invalid grant' 403 gps_curl -H 'Origin: https://gps.boxed.website' -H 'Content-Type: application/x-www-form-urlencoded' --data 'code=invalid' 'https://gps.boxed.website/yakou/sso/consume'
expect_status 'Roundcube start without panel referrer' 403 mail_curl 'https://webmail.boxed.website/yakou/mail/start'
expect_status 'Roundcube invalid grant' 403 mail_curl -H 'Origin: https://webmail.boxed.website' -H 'Content-Type: application/x-www-form-urlencoded' --data 'code=invalid' 'https://webmail.boxed.website/yakou/mail/consume'
gps_curl --fail 'https://gps.boxed.website/api/server' >/dev/null
python3 -B "$work/gps-sso-broker.py" --check-mail
rm -rf -- "$probe_dir"

swapped=1
mv "$dist" "$old_dist"; mv "$stage" "$dist"
for rel in "${files[@]}";do install -m 0644 "$work/src/$rel" "$live/$rel";done
install -m 0755 "$work/gps-tenant-worker.py" "$worker.new"; mv -Tf "$worker.new" "$worker"
install -m 0755 "$work/yakoupanel-panel" "$binary.new"; mv -Tf "$binary.new" "$binary"
systemctl restart yakoupanel-panel
panel_curl(){
 curl --noproxy '*' --silent --show-error --max-time 10 --resolve "panel.boxed.website:8443:127.0.0.1" "$@" 2>/dev/null ||
 curl --noproxy '*' --silent --show-error --max-time 10 --resolve "panel.boxed.website:8443:$local_ip" "$@"
}
ok=0
for _ in $(seq 1 30);do
 if systemctl is-active --quiet yakoupanel-panel && panel_curl --fail 'https://panel.boxed.website:8443/health' | python3 -c 'import sys,json; r=json.load(sys.stdin); assert r.get("status")=="ok" and r.get("version")=="1.5.0-beta.1-suite-access.1"' 2>/dev/null;then ok=1;break;fi
 sleep 1
done
[[ $ok == 1 ]] || die 'New panel API version was not actually served'
echo 'PASS: live API version 1.5.0-beta.1-suite-access.1'
panel_curl --fail -H 'Cache-Control: no-cache' 'https://panel.boxed.website:8443/' > "$backup/served-index.html"
while IFS= read -r asset;do
 grep -Fq "$asset" "$backup/served-index.html" || die "Live HTML does not reference new entry: $asset"
done < "$work/resume-entries.txt"
while IFS= read -r asset;do
 [[ $asset =~ ^assets/[A-Za-z0-9_.-]+\.js$ ]] || die 'Unexpected asset path'
 panel_curl --fail -H 'Cache-Control: no-cache' "https://panel.boxed.website:8443/$asset" > "$backup/served-asset.js"
 cmp -s "$dist/$asset" "$backup/served-asset.js" || die "Live UI asset differs from built artifact: $asset"
 echo "PASS: deployed UI asset $asset"
done < "$work/resume-assets.txt"
rm -f "$backup/served-index.html" "$backup/served-asset.js"
# Release the lock before automatic worker processing.
flock -u 8
systemctl enable --now "$timer"
mv "$old_dist" "$backup/previous-dist"
trap - EXIT ERR INT TERM
echo "SUITE ACCESS DEPLOYED. Backup: $backup"
echo 'VERIFIED: both SSO HTTPS launch pages, invalid-code rejection, live panel API release, and all four controls in live served UI assets.'
echo 'Real tenant login and password change still require customer acceptance.'

ROOT_DEPLOY
echo 'Open https://panel.boxed.website:8443, sign in as the hosting customer, refresh with Ctrl+F5, then open Connected services.'

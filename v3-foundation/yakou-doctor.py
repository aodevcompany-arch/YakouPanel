#!/usr/bin/env python3
"""YakouPanel V3 readiness doctor. Read-only, no raw logs or secrets in report."""
import collections
import datetime
import glob
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

PROJECT='yakou-traccar'
APP=Path('/opt/yakou-apps/traccar')
LIVE=Path('/opt/yakoupanel-panel')
DB='yakoupanel_panel'
REQUIRED_VOLUMES=('database','data','media','logs')
PHP_MODULES=('PDO','pdo_mysql','mysqli','curl','mbstring','gd','intl','zip','xml','dom','simplexml','fileinfo','openssl','bcmath','soap','sodium','Zend OPcache')
SIGNATURES={
 'fpm_socket_missing':r'connect\(\).*?(?:No such file or directory|ENOENT)',
 'upstream_refused':r'connect\(\).*?Connection refused',
 'permission_denied':r'Permission denied|Operation not permitted',
 'primary_script_unknown':r'Primary script unknown',
 'php_fatal':r'PHP Fatal error|Uncaught (?:Error|Exception|TypeError)',
 'missing_php_extension':r'Call to undefined function|could not find driver|Unable to load dynamic library',
 'php_memory_limit':r'Allowed memory size .* exhausted',
 'upstream_timeout':r'upstream timed out|Maximum execution time',
 'php_legacy_compatibility':r'Deprecated:|Creation of dynamic property|Unsupported operand types|must be of type',
 'php_config_error':r'failed to load configuration|ERROR:.*unable to bind|FPM initialization failed',
 'tls_error':r'SSL_do_handshake\(\) failed|certificate has expired',
}
counts=collections.Counter()

def line(level,key,value):
    counts[level]+=1
    print(f'[{level:5}] {key}: {value}',flush=True)

def cmd(args,timeout=12):
    if not shutil.which(args[0]):return 127,'',''
    try:
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',timeout=timeout,check=False)
        return p.returncode,p.stdout,p.stderr
    except subprocess.TimeoutExpired:return 124,'',''
    except OSError:return 126,'',''

def section(name):print('\n=== '+name+' ===',flush=True)
def active(unit):
    rc,out,_=cmd(['systemctl','is-active',unit])
    s=out.strip().splitlines()[0] if out.strip() else 'unknown'
    return s if re.fullmatch(r'[a-z-]+',s) else 'unknown'
def safe_atom(v):return v if re.fullmatch(r'[a-zA-Z0-9_.-]{1,70}',v) else 'other'
def mysql(q):
    return cmd(['mariadb','--no-defaults','--protocol=socket','-uroot','--batch','--skip-column-names','--raw',DB,'-e',q],timeout=12)

def host_info():
    section('Server')
    print('UTC:',datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'))
    try:
        disk=shutil.disk_usage('/')
        free=round(disk.free/1024**3,1)
        line('OK' if free>=10 else 'WARN','Root free disk',f'{free} GiB')
        fs=os.statvfs('/')
        pct=100*fs.f_favail/max(1,fs.f_files)
        line('OK' if pct>=10 else 'WARN','Free inodes',f'{pct:.1f}%')
    except OSError:line('WARN','Disk','unable to inspect')
    print('Reboot required:', 'yes' if Path('/var/run/reboot-required').exists() else 'no')
    for unit in ('nginx','mariadb','redis-server','yakoupanel-panel','yakoupanel-agent','yakoupanel-kratos','docker'):
        state=active(unit)
        line('OK' if state=='active' else 'FAIL',unit,state)
    for unit in ('certbot.timer','yakou-suite-recovery.timer','yakou-gps-tenant.timer','yakou-gps-sso.service'):
        state=active(unit)
        line('OK' if state=='active' else 'WARN',unit,state)
    rc,out,_=cmd(['systemctl','--failed','--no-legend','--plain','--no-pager'])
    if rc==0:
        n=sum(1 for l in out.splitlines() if l.strip())
        line('OK' if n==0 else 'WARN','Failed systemd units',str(n))

def parse_php_sockets(config):
    # nginx -T supplies only the active configuration; comments excluded.
    found=set()
    for text in config.splitlines():
        clean=text.split('#',1)[0]
        for m in re.finditer(r'\bfastcgi_pass\s+unix:(/[^;\s]+)\s*;',clean):
            p=m.group(1)
            if '$' not in p and len(p)<=300:found.add(p)
    return sorted(found)

def nginx_and_php():
    section('Nginx and PHP')
    rc,_,err=cmd(['nginx','-t'])
    line('OK' if rc==0 else 'FAIL','Nginx syntax','valid' if rc==0 else 'validation failed; inspect nginx -t locally')
    rc,config,_=cmd(['nginx','-T'],timeout=20)
    config_valid=rc==0
    sockets=parse_php_sockets(config) if config_valid else []
    line('INFO','Nginx Unix FastCGI destinations',str(len(sockets)) if rc==0 else 'configuration unavailable')
    rc_ss,ss_out,_=cmd(['ss','-H','-lx'])
    missing=stale=denied=0
    nginx_worker='www-data'
    m=re.search(r'(?m)^\s*user\s+([a-zA-Z0-9_-]+)(?:\s+[a-zA-Z0-9_-]+)?\s*;',config)
    if m:nginx_worker=m.group(1)
    # Never emit tenant socket paths or raw nginx config.
    for p in sockets:
        try:exists=stat.S_ISSOCK(os.stat(p).st_mode)
        except OSError:exists=False
        if not exists:missing+=1;continue
        if rc_ss==0 and p not in ss_out:stale+=1
        if shutil.which('runuser') and len(sockets)<=100:
            rc,_,_=cmd(['runuser','-u',nginx_worker,'--','test','-w',p],timeout=3)
            if rc!=0:denied+=1
    line('FAIL' if missing else 'OK' if config_valid else 'WARN','Missing FastCGI socket files',str(missing) if config_valid else 'not verified')
    line('FAIL' if stale else 'OK' if config_valid and rc_ss==0 else 'WARN','Socket files without observed listener',str(stale) if config_valid and rc_ss==0 else 'not verified')
    checked=config_valid and len(sockets)<=100 and bool(shutil.which('runuser'))
    line('FAIL' if denied else 'OK' if checked else 'INFO','Nginx user socket write/traverse check',str(denied)+' denied' if checked else 'not checked')
    rc,out,_=cmd(['systemctl','list-units','yakoupanel-fpm@*.service','--all','--no-legend','--plain','--no-pager'])
    instances=[]
    if rc==0:
        for l in out.splitlines():
            cols=l.split()
            if len(cols)>=4 and re.fullmatch(r'yakoupanel-fpm@[^\s]+\.service',cols[0]):
                instances.append((cols[0],cols[2]))
    summary=collections.Counter(s for _,s in instances)
    line('FAIL' if summary.get('failed',0) else 'INFO','Per-tenant FPM services',json.dumps(dict(summary),sort_keys=True))
    print('Note: stock phpX.Y-fpm service may be intentionally masked; YakouPanel uses per-tenant masters.')
    paths=sorted(glob.glob('/usr/bin/php[0-9]*.[0-9]*'))
    paths=[p for p in paths if re.fullmatch(r'/usr/bin/php[0-9]+\.[0-9]+',p)]
    if not paths:line('FAIL','Versioned PHP CLI','none detected')
    for path in paths:
        ver=path.removeprefix('/usr/bin/php')
        rc,_,_=cmd([path,'-v'])
        fpm=next((p for p in (f'/usr/sbin/php-fpm{ver}',f'/usr/sbin/php{ver}-fpm') if Path(p).is_file()),None)
        line('OK' if rc==0 and fpm else 'WARN',f'PHP {ver}',('CLI ready' if rc==0 else 'CLI failed')+(', FPM executable present' if fpm else ', FPM missing'))
        if fpm:
            rc,modules,_=cmd([fpm,'-m'])
            if rc==0:
                existing={s.strip().lower() for s in modules.splitlines()}
                missing_mod=[x for x in PHP_MODULES if x.lower() not in existing]
                line('INFO',f'PHP-FPM {ver} base modules not seen',', '.join(missing_mod) if missing_mod else 'all common modules present')
            else:line('WARN',f'PHP-FPM {ver} base modules','inspection failed')
    rc,out,_=mysql('SELECT php_version,status,COUNT(*) FROM php_pools GROUP BY php_version,status ORDER BY php_version,status')
    if rc==0:
        for row in out.splitlines():
            items=row.split('\t')
            if len(items)==3 and items[2].isdigit():
                version,status,n=items
                line('INFO','Pool database',f'PHP {safe_atom(version)} / {safe_atom(status)}: {n}')
    else:line('WARN','Pool database','query unavailable')
    return instances

def logs(instances):
    section('Recent error categories (no raw logs)')
    summary=collections.Counter()
    sources=0
    def collect(text):
        for line_ in text.splitlines():
            for k,p in SIGNATURES.items():
                if re.search(p,line_,flags=re.I):summary[k]+=1
    candidates=['/var/log/nginx/error.log','/var/log/php-fpm-pma.log']
    candidates+=sorted(glob.glob('/var/log/php[0-9]*-fpm.log'))[:12]
    for path in candidates:
        if Path(path).is_file():
            rc,out,_=cmd(['tail','-n','250',path])
            if rc==0:collect(out);sources+=1
    for unit,_ in instances[:20]:
        rc,out,_=cmd(['journalctl','-u',unit,'--since','24 hours ago','-n','100','--no-pager','-o','cat'],timeout=5)
        if rc==0:collect(out);sources+=1
    if not summary:line('INFO','Matched error categories',f'none in {sources} sampled sources; not proof all PHP scripts work')
    for k,n in summary.most_common():line('WARN',k,f'{n} matching lines')

def gps():
    section('GPS Docker and persistent data')
    rc,out,_=cmd(['docker','ps','-a','--filter','label=com.docker.compose.project='+PROJECT,'--format','{{.Names}}\t{{.Status}}'])
    n=0
    if rc==0:
        for row in out.splitlines():
            if row.startswith(PROJECT+'-'):
                n+=1
                # Only fixed project containers and their state, never env/credentials.
                name,status=(row.split('\t',1)+[''])[:2]
                line('OK' if status.startswith('Up ') else 'FAIL',safe_atom(name),status.split(' (')[0][:100])
        if n==0:line('FAIL','GPS containers','none detected')
    else:line('FAIL','Docker inspection','unavailable')
    line('OK' if (APP/'compose.json').is_file() else 'FAIL','Existing compose config','present' if (APP/'compose.json').is_file() else 'missing')
    missing=[]
    for volume in REQUIRED_VOLUMES:
        rc,out,_=cmd(['docker','volume','inspect','-f','{{.Mountpoint}}',PROJECT+'_'+volume])
        mount=Path(out.strip()) if rc==0 and out.strip().startswith('/') else None
        if mount is None:
            missing.append(volume);line('FAIL','GPS volume '+volume,'missing or inaccessible')
            continue
        line('OK','GPS volume '+volume,'exists')
        if volume=='database':
            initialized=(mount/'mysql').is_dir() and (mount/'traccar').is_dir()
            users_table=any((mount/'traccar').glob('tc_users.*')) if initialized else False
            line('OK' if initialized and users_table else 'FAIL','GPS MariaDB files','existing system and Traccar user table files detected' if initialized and users_table else 'not verified; DO NOT initialize a replacement')
    if missing:line('FAIL','GPS recovery guard','missing volumes: '+', '.join(missing)+'; recover original storage/snapshot before creating containers')
    rc,out,_=cmd(['curl','--noproxy','*','-fsS','--max-time','6','http://127.0.0.1:19083/api/server'])
    if rc==0:
        try:
            obj=json.loads(out); version=safe_atom(str(obj.get('version','unknown')))
            registration=obj.get('registration')
            line('OK' if registration is False else 'WARN','Traccar local API',f'version={version}; public registration={registration if isinstance(registration,bool) else "unknown"}')
        except (ValueError,TypeError,AttributeError):line('FAIL','Traccar local API','not a valid API JSON response')
    else:line('FAIL','Traccar local API',f'unreachable (curl exit {rc})')

def web():
    section('Local-origin HTTPS checks (strict certificates)')
    rc,out,_=cmd(['ip','-4','route','get','1.1.1.1'])
    match=re.search(r'\bsrc\s+([0-9.]+)',out) if rc==0 else None
    ips=['127.0.0.1']
    if match and match.group(1) not in ips:ips.append(match.group(1))
    for host,port,path in [('panel.boxed.website',8443,'/health'),('boxed.website',443,'/'),('gps.boxed.website',443,'/api/server'),('webmail.boxed.website',443,'/')]:
        last_rc,last_code=127,'000'
        for ip in ips:
            rc,out,_=cmd(['curl','--noproxy','*','-sS','-o','/dev/null','-w','%{http_code}','--max-time','6','--resolve',f'{host}:{port}:{ip}',f'https://{host}:{port}{path}'],timeout=9)
            last_rc,last_code=rc,out.strip()
            if rc==0:break
        code=last_code if re.fullmatch(r'\d{3}',last_code) else '000'
        ok=last_rc==0 and 200<=int(code)<400
        line('OK' if ok else 'FAIL' if last_rc!=0 or int(code)>=500 else 'WARN',host,f'HTTP {code}; curl exit {last_rc}')

def app_installs():
    section('Application installer')
    src=LIVE/'panel-api/internal/api/applications.go'
    try:present=src.is_file() and '/applications/registry' in src.read_text(errors='replace')
    except OSError:present=False
    line('INFO','Generic application catalog source','detected' if present else 'not verified')
    rc,out,_=mysql('SELECT app_type,status,COUNT(*) FROM application_installs GROUP BY app_type,status ORDER BY app_type,status')
    if rc==0:
        if not out.strip():line('INFO','Application installs','none recorded')
        for row in out.splitlines():
            parts=row.split('\t')
            if len(parts)==3 and parts[2].isdigit():
                app,status,n=parts
                line('INFO','Installed app records',f'{safe_atom(app)} / {safe_atom(status)}: {n}')
    else:line('WARN','Application installs','inventory query unavailable')
    print('Catalog detection is not proof every installer works; test each app with its PHP/DB requirements.')

def main():
    if os.geteuid()!=0:sys.exit('Run with sudo for system, socket and volume checks.')
    print('YakouPanel V3 readiness | read-only report | no passwords, raw logs, emails or database records emitted')
    for f in (host_info,):
        try:f()
        except Exception as e:line('WARN',f.__name__,'inspection error '+type(e).__name__)
    try:instances=nginx_and_php()
    except Exception as e:line('WARN','Nginx/PHP inspection','inspection error '+type(e).__name__);instances=[]
    for f,args in ((logs,(instances,)),(gps,()),(web,()),(app_installs,())):
        try:f(*args)
        except Exception as e:line('WARN',f.__name__,'inspection error '+type(e).__name__)
    section('Summary')
    print('FAIL:',counts['FAIL'],'WARN:',counts['WARN'],'OK:',counts['OK'],'INFO:',counts['INFO'])
    print('No software installed, services restarted, firewall changed, or database records written.')
    print('Paste this report for a targeted repair. A single PASS is not a full application compatibility test.')
if __name__=='__main__':main()

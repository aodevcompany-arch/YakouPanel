#!/usr/bin/env python3
"""YakouPanel comprehensive audit: read-only configuration and availability checks."""
import collections
import datetime
import glob
import hashlib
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
        p=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',timeout=timeout,check=False)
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
                line('WARN' if missing_mod else 'OK',f'PHP-FPM {ver} base modules not seen',', '.join(missing_mod) if missing_mod else 'all common modules present')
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
    rc,out,_=cmd(['curl','--noproxy','*','-fsS','--max-time','6','-H','Accept: application/json','-H','Content-Type: application/json','http://127.0.0.1:19083/api/server'])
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
            rc,out,_=cmd(['curl','--noproxy','*','-sS','-o','/dev/null','-w','%{http_code}','--max-time','6','-H','Content-Type: application/json','--resolve',f'{host}:{port}:{ip}',f'https://{host}:{port}{path}'],timeout=9)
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


# All database queries below are fixed aggregate SELECTs.
def aggregate(label, query, columns):
    rc,out,_=mysql(query)
    vals=out.strip().split('\t')
    if rc!=0 or len(vals)!=len(columns) or not all(v.isdecimal() for v in vals):
        line('WARN',label,'query unavailable; not zero')
        return None
    numbers=tuple(int(v) for v in vals)
    line('INFO',label,', '.join(f'{k}={v}' for k,v in zip(columns,numbers)))
    return numbers

def account_inventory():
    section('Tenant inventory and mail eligibility (aggregates only)')
    n=aggregate('Main web domain registration',"SELECT COUNT(*) FROM domains WHERE name='boxed.website'",('records',))
    if n is not None:
        line('INFO' if n==(1,) else 'FAIL','Main domain ownership','one associated record (ownership still needs validation)' if n==(1,) else 'not uniquely registered; do not change virtual-host ownership automatically')
    aggregate('GPS mappings',"SELECT COUNT(*),COALESCE(SUM(status='active'),0),COALESCE(SUM(status='revoked'),0) FROM yakou_gps_accounts",('total','active','revoked'))
    aggregate('Active GPS mappings missing eligible hosting identity',
        "SELECT COUNT(*) FROM yakou_gps_accounts g LEFT JOIN users u ON u.id=g.user_id WHERE g.status='active' AND (u.id IS NULL OR u.is_admin<>0 OR u.suspended<>0 OR u.username IS NULL OR u.linux_uid IS NULL OR g.gps_id IS NULL OR g.gps_id<=0 OR g.email IS NULL OR u.email IS NULL OR BINARY g.email<>BINARY u.email OR g.device_limit IS NULL OR g.device_limit NOT BETWEEN 1 AND 500)",('inconsistent',))
    aggregate('Mailboxes',"SELECT COUNT(*),COALESCE(SUM(m.send_only=1),0),COALESCE(SUM(m.is_disabled=1),0),COALESCE(SUM(m.send_only=0 AND m.is_disabled=0),0) FROM mailboxes m WHERE m.`system`=0",('total','send_only','disabled','enabled_inbox'))
    aggregate('Roundcube eligible mailboxes',
        "SELECT COUNT(*) FROM mailboxes m JOIN domains d ON d.id=m.domain_id JOIN users u ON u.id=d.user_id LEFT JOIN hosting_packages p ON p.id=u.package_id WHERE u.is_admin=0 AND u.suspended=0 AND m.is_disabled=0 AND m.send_only=0 AND m.`system`=0 AND d.webmail_enabled=1 AND (u.package_id IS NULL OR p.webmail_enabled=1) AND m.password_enc IS NOT NULL",('eligible',))
    rc,out,_=cmd(['docker','ps','-q','--filter','label=com.docker.compose.project=yakou-traccar','--filter','label=com.docker.compose.service=db'])
    ids=out.splitlines()
    if rc==0 and len(ids)==1 and re.fullmatch(r'[0-9a-f]{12,64}',ids[0]):
        # The container resolves its own credentials internally. Never emit them.
        q="SELECT COUNT(*) FROM tc_users; SELECT COUNT(*) FROM tc_devices;"
        rc,out,_=cmd(['docker','exec',ids[0],'sh','-c','MYSQL_PWD="$MARIADB_PASSWORD" mariadb -N -B -u "$MARIADB_USER" "$MARIADB_DATABASE" -e "$1"','sh',q],timeout=15)
        vals=out.split()
        if rc==0 and len(vals)==2 and all(v.isdecimal() for v in vals):
            line('INFO','Traccar database inventory',f'users={vals[0]}, devices={vals[1]}')
        else:line('WARN','Traccar database inventory','read unavailable')
    else:line('WARN','Traccar database inventory','unique running database container not detected')
    line('INFO','Account actions','password changes, SSO grant issuance and tenant impersonation deliberately not attempted')

def isolation_and_mail():
    section('Docker isolation and Roundcube storage')
    rc,root,_=cmd(['docker','info','--format','{{.DockerRootDir}}'])
    rc2,sec,_=cmd(['docker','info','--format','{{json .SecurityOptions}}'])
    if rc==rc2==0:
        remap='userns' in sec.lower()
        line('OK' if remap else 'WARN','Docker user namespace remapping','enabled' if remap else 'not detected')
        line('INFO','Docker storage layout','isolated default namespace' if root.strip()=='/var/lib/docker/100000.100000' else 'other root')
    else:line('WARN','Docker root/isolation','not verified')
    for app,volumes in (('traccar',('database','data','media','logs')),('roundcube',('metadata','web'))):
        project='yakou-'+app
        if app=='roundcube':
            rc,out,_=cmd(['docker','ps','-a','--filter','label=com.docker.compose.project='+project,'--format','{{.State}}'])
            states=collections.Counter(x.strip() for x in out.splitlines() if x.strip() in ('running','exited','created','paused','restarting','dead'))
            healthy=rc==0 and bool(states) and set(states)=={'running'}
            line('OK' if healthy else 'FAIL' if rc==0 else 'WARN','Roundcube containers',json.dumps(dict(states)) if rc==0 else 'inventory unavailable')
            for vol in volumes:
                rc,out,_=cmd(['docker','volume','inspect','-f','{{.Mountpoint}}',project+'_'+vol])
                line('OK' if rc==0 and Path(out.strip()).is_dir() else 'FAIL','Roundcube '+vol+' volume','present' if rc==0 and Path(out.strip()).is_dir() else 'missing or inaccessible')
        count=sum((Path('/var/lib/docker/volumes')/(project+'_'+v)/'_data').is_dir() for v in volumes)
        line('INFO',app+' original storage candidates',f'{count}/{len(volumes)}; never delete, chown or prune original data')
    rc,out,_=cmd(['curl','--noproxy','*','-sS','--max-time','6','-o','/dev/null','-w','%{http_code}','http://127.0.0.1:19082/'])
    code=out.strip()
    line('OK' if rc==0 and re.fullmatch(r'[23]\d\d',code) else 'FAIL','Roundcube local HTTP',f'curl={rc}; HTTP={code if re.fullmatch(r"\d{3}",code) else "000"}')

def origin_addresses():
    rc,out,_=cmd(['ip','-4','route','get','1.1.1.1'])
    m=re.search(r'\bsrc\s+([0-9.]+)',out) if rc==0 else None
    ips=['127.0.0.1']
    if m and m.group(1) not in ips:ips.append(m.group(1))
    return ips

def origin_get(host,port,path):
    result=(127,'000','')
    for ip in origin_addresses():
        rc,out,_=cmd(['curl','--noproxy','*','-sS','--max-time','6','--max-filesize','524288','--resolve',f'{host}:{port}:{ip}', '-w','\n%{http_code}',f'https://{host}:{port}{path}'],timeout=8)
        body,sep,code=out.rpartition('\n')
        result=(rc,code if sep and re.fullmatch(r'\d{3}',code) else '000',body if sep else '')
        if rc==0:break
    return result

def sso_and_proxy():
    section('SSO broker and deployed release')
    broker=Path('/opt/yakou-release/gps-sso-broker.py')
    if broker.is_file():
        sha=hashlib.sha256(broker.read_bytes()).hexdigest()
        old='b755b4972f1814939b8bf6de93d6bb7954141b5facbb86a01b90f4bf7b0cada9'
        fixed='8f678e0ca973d0cbb790b4292364f560c97e8ece138b484015168de7b2544b81'
        if sha==old:line('FAIL','SSO broker revision','original suite-access revision; Roundcube form-action fix absent')
        elif sha==fixed:line('OK','SSO broker revision','known Roundcube fix installed; login still requires independent validation')
        else:line('INFO','SSO broker revision','unrecognized revision; sha256='+sha)
    else:line('FAIL','SSO broker revision','file not found')
    for name,group in (('issue.sock','yakoupanel'),('consume.sock','www-data')):
        import grp
        path=Path('/run/yakou-gps-sso')/name
        try:
            st=path.lstat()
            valid=stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and st.st_gid==grp.getgrnam(group).gr_gid and stat.S_IMODE(st.st_mode)==0o660
        except (OSError,KeyError):valid=False
        line('OK' if valid else 'FAIL',name+' permission', 'expected owner/group/mode' if valid else 'missing or unexpected socket permissions')
    rc,status,body=origin_get('panel.boxed.website',8443,'/health')
    try: j=json.loads(body)
    except (ValueError,TypeError):j={}
    if not isinstance(j,dict):j={}
    ok=rc==0 and status=='200' and j.get('status')=='ok'
    line('OK' if ok else 'FAIL','Panel live health',f'HTTP {status}; version={safe_atom(str(j.get("version","unknown")))}')
    for host,path in (('gps.boxed.website','/yakou/sso/start'),('webmail.boxed.website','/yakou/mail/start')):
        rc,status,body=origin_get(host,443,path)
        # Direct navigation has no trusted panel referrer; only expected refusal is healthy.
        ok=rc==0 and status=='403' and body.strip()=='Open GPS directly from YakouPanel.'
        line('OK' if ok else 'FAIL',host+' protected SSO start',f'HTTP {status}; expected broker refusal without panel referrer (not authenticated SSO)')
    rc,out,_=cmd(['journalctl','-u','yakou-gps-sso.service','--since','24 hours ago','-n','300','--no-pager','-o','cat'],timeout=12)
    if rc==0:
        allowed=('MAIL_BINDING_CHANGED','MAIL_LOGIN_PAGE','MAIL_LOGIN_FORM','MAIL_LOGIN_COOKIE','MAIL_LOGIN_REJECTED','MAIL_IMAP_UNAVAILABLE','MAIL_INVALID_REQUEST','MAIL_COOKIE_POLICY','MAIL_NO_AUTH_COOKIE','MAIL_SESSION_NOT_ROTATED','MAIL_INBOX_NOT_VERIFIED','MAIL_UPSTREAM_HTTP','MAIL_UPSTREAM_CONNECTION')
        known=collections.Counter()
        for l in out.splitlines():
            for k in allowed:
                if re.search(r'\b'+k+r'\b',l):known[k]+=1
            if re.search(r'SSO request rejected|SSO mail request rejected',l,re.I):known['GENERIC_REJECTION']+=1
        line('WARN' if known else 'INFO','SSO log categories (24 h, up to 300 lines)',json.dumps(known,sort_keys=True) if known else 'none observed; not a verified login')
    else:line('WARN','SSO log categories','journal inaccessible')

def mail_dns_tls():
    section('Mail and DNS transport')
    rc,out,_=cmd(['systemctl','list-units','--type=service','--all','--no-legend','--plain','--no-pager'])
    matches=[]
    if rc==0:
        for row in out.splitlines():
            cols=row.split()
            if len(cols)>=4 and re.fullmatch(r'(?:stalwart(?:-mail)?|postfix|dovecot|rspamd)\.service',cols[0]):
                matches.append((cols[0],safe_atom(cols[2])))
    line('INFO' if matches else 'WARN','Mail service inventory',', '.join(f'{n}={s}' for n,s in matches) if matches else 'no recognized unit; may use other service names')
    for port in (25,465,587,993,143,443,8443):
        rc,out,_=cmd(['ss','-H','-ltn','sport','=',':'+str(port)])
        line('OK' if rc==0 and out.strip() else 'WARN','TCP listener '+str(port),'present' if rc==0 and out.strip() else 'not observed (may not be required)')
    for port,protocol in ((993,None),(587,'smtp')):
        ok=False
        for ip in origin_addresses():
            args=['openssl','s_client','-connect',f'{ip}:{port}','-servername','mail.panel.boxed.website','-verify_hostname','mail.panel.boxed.website','-verify_return_error','-brief']
            if protocol:args+=['-starttls',protocol]
            rc,out,err=cmd(args,timeout=8)
            if rc==0 and 'Verification: OK' in out+err:ok=True;break
        line('OK' if ok else 'WARN',f'Mail TLS {port}','strict hostname verification passed' if ok else 'not verified using mail.panel.boxed.website; check configured endpoint')
    for domain in ('boxed.website','yakou.beauty'):
        for name,record,prefix in ((domain,'MX',''),(domain,'TXT','v=spf1'),('_dmarc.'+domain,'TXT','v=DMARC1')):
            rc,out,_=cmd(['dig','+short','+time=2','+tries=1',name,record],timeout=5)
            present=any((prefix.lower() in x.lower() if prefix else bool(re.match(r'^\d+\s+\S+',x))) for x in out.splitlines())
            line('OK' if rc==0 and present else 'WARN',f'{domain} {prefix.split("=")[-1] if prefix else record}','record detected' if rc==0 and present else 'not verified; no DNS change')
    for host in ('panel.boxed.website','mail.panel.boxed.website','boxed.website','gps.boxed.website','webmail.boxed.website'):
        cert=Path('/etc/letsencrypt/live')/host/'fullchain.pem'
        if not cert.is_file():
            line('INFO',host+' certbot file','not at standard path; may use a shared/native certificate')
            continue
        rc,out,_=cmd(['openssl','x509','-in',str(cert),'-noout','-checkend','2592000','-enddate'])
        end=re.search(r'notAfter=([A-Za-z]{3} +[0-9]{1,2} +[0-9:]{8} +[0-9]{4} GMT)',out)
        line('OK' if rc==0 else 'WARN',host+' certificate >30 days',end.group(1) if end else 'expiry check not verified')
    line('INFO','Mail delivery','SMTP/IMAP authentication, inbound/outbound delivery, DKIM alignment and IP reputation require separate test')

def maintenance():
    section('Maintenance, backups and readiness')
    rc,out,_=cmd(['apt','list','--upgradable'],timeout=15)
    if rc==0:
        updates=sum('/' in l and '[upgradable from:' in l for l in out.splitlines())
        line('WARN' if updates else 'OK','Pending package updates (local apt index)',str(updates))
    else:line('WARN','Pending package updates','not verified')
    try:
        m=Path('/proc/meminfo').read_text()
        v=dict((k,int(n)) for k,n in re.findall(r'(?m)^(MemTotal|MemAvailable|SwapTotal):\s+(\d+)',m))
        if v.get('MemTotal'):
            pct=100*v.get('MemAvailable',0)/v['MemTotal']
            line('OK' if pct>=15 else 'WARN','Memory available',f'{pct:.1f}%')
        line('OK' if v.get('SwapTotal',0)>0 else 'WARN','Swap','configured' if v.get('SwapTotal',0)>0 else 'none')
    except OSError:line('WARN','Memory','not verified')
    rc,out,_=cmd(['systemctl','list-unit-files','--type=timer','--no-legend','--no-pager'])
    if rc==0:
        for row in out.splitlines():
            name=row.split()[0] if row.split() else ''
            if re.fullmatch(r'(?:yakou(?:panel)?-[a-z0-9-]*(?:backup|recovery|cert|aide)[a-z0-9-]*|certbot)\.timer',name):
                s=active(name);line('OK' if s=='active' else 'WARN',name,s)
    known_backups=list(Path('/opt/yakou-release').glob('isolated-*/legacy-app-volumes.tar'))
    line('INFO','Local recovery archives',str(sum(p.is_file() and p.stat().st_size>0 for p in known_backups))+' nonempty candidate(s); not proof of restorable full-server backup')
    line('INFO','Restic executable','detected' if shutil.which('restic') else 'not detected')
    paths=('/usr/local/softaculous','/usr/local/cpanel/whostmgr/docroot/cgi/softaculous','/var/softaculous')
    line('INFO','Softaculous common installation paths','detected; license/integration unverified' if any(Path(x).exists() for x in paths) else 'not detected; not proof of support')
    line('INFO','Unverified commercial gates','app installs over real PHP/DB stacks, full restore, tenant/reseller isolation, billing, tracking protocols, email delivery, renewal dry run, vulnerability review, load testing')

def main():
    if os.geteuid()!=0:sys.exit('Run with sudo for system, socket and volume checks.')
    print('YakouPanel comprehensive audit | READ ONLY | 2027-01-02 revision 1')
    print('No credentials, mailbox addresses, tenant IDs, raw logs, certificates or database rows emitted.')
    for f in (host_info,account_inventory,isolation_and_mail,gps,web,sso_and_proxy,mail_dns_tls):
        try:f()
        except Exception as e:line('WARN',f.__name__,'inspection error '+type(e).__name__)
    try:instances=nginx_and_php()
    except Exception as e:line('WARN','Nginx/PHP inspection','inspection error '+type(e).__name__);instances=[]
    for f,args in ((logs,(instances,)),(app_installs,()),(maintenance,())):
        try:f(*args)
        except Exception as e:line('WARN',f.__name__,'inspection error '+type(e).__name__)
    section('Summary')
    print('FAIL:',counts['FAIL'],'WARN:',counts['WARN'],'OK:',counts['OK'],'INFO:',counts['INFO'])
    print('No software installed, services restarted, firewall changed, or database records written.')
    print('Availability checks do not validate authenticated services, actual tracking, real apps or disaster recovery.')

if __name__=='__main__':main()

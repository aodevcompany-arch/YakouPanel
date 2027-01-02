#!/usr/bin/env python3
"""Read-only second-stage diagnosis: Docker remap, PHP and main-domain TLS."""
import glob, json, os, pathlib, re, shutil, subprocess, sys

P=pathlib.Path
PROJECTS={'yakou-traccar':('database','data','media','logs'),'yakou-roundcube':('metadata','web')}
KNOWN_ROOTS=('/var/lib/docker','/var/lib/docker.old','/var/lib/docker-backup','/var/snap/docker/common/var-lib-docker','/mnt/docker','/srv/docker','/data/docker','/opt/docker','/var/lib/yakoupanel/docker-apps')
def cmd(args,timeout=15,stdin=None):
    if not shutil.which(args[0]):return 127,'',''
    try:
        r=subprocess.run(args,input=stdin,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',timeout=timeout)
        return r.returncode,r.stdout.strip(),r.stderr
    except (OSError,subprocess.TimeoutExpired) as e:return 126,'',type(e).__name__
def say(key,val):print(f'{key}: {val}',flush=True)
def docker(*args):return cmd(['docker',*args])
def docker_roots(live,configured,known=KNOWN_ROOTS):
    # Docker user namespace roots usually use a numeric UID.GID directory.
    roots=set(P(x) for x in known if x.startswith('/'))
    for x in (live,configured):
        if x and x.startswith('/'):
            roots.add(P(x))
            if re.fullmatch(r'[0-9]+\.[0-9]+',P(x).name):roots.add(P(x).parent)
    for root in list(roots):
        try:
            for child in root.iterdir():
                if child.is_dir() and re.fullmatch(r'[0-9]+\.[0-9]+',child.name):roots.add(child)
        except OSError:pass
    return sorted(roots,key=str)
def volume_dirs(root,project,names):
    return {n:root/'volumes'/f'{project}_{n}'/'_data' for n in names}
def old_db_valid(p):
    return (p/'mysql').is_dir() and (p/'traccar').is_dir() and any((p/'traccar').glob('tc_users.*'))
def summarize_root(root):
    found={}
    for project,names in PROJECTS.items():
        paths=volume_dirs(root,project,names)
        existing=[name for name,p in paths.items() if p.is_dir()]
        if existing:
            found[project]=(existing, old_db_valid(paths['database']) if project=='yakou-traccar' and 'database' in existing else None)
    return found

def storage():
    print('\n=== Docker isolation and data recovery ===')
    rc,root,_=docker('info','--format','{{.DockerRootDir}}')
    if rc!=0 or not root.startswith('/'):
        say('Docker root','unavailable');return
    say('Active Docker root',root)
    rc,sec,_=docker('info','--format','{{json .SecurityOptions}}')
    try:remap=any('userns' in x.lower() for x in json.loads(sec)) if rc==0 else None
    except (ValueError,TypeError):remap=None
    say('Live user namespace remapping',str(remap))
    say('YakouPanel tenant-Docker flag','present' if P('/etc/yakoupanel/docker-tenant-enabled').exists() else 'absent')
    configured=''
    try:
        cfg=json.loads(P('/etc/docker/daemon.json').read_text())
        configured=cfg.get('data-root','')
        if not isinstance(configured,str):configured=''
        say('Docker daemon config userns-remap','set' if cfg.get('userns-remap') else 'not set')
    except (ValueError,OSError,AttributeError):say('Docker daemon config','not verified')
    rc,context,_=docker('context','show')
    say('Docker CLI context',context if rc==0 and re.fullmatch(r'[a-zA-Z0-9_.-]{1,60}',context) else 'not verified')
    rc,allcont,_=docker('ps','-a','-q')
    say('Visible Docker containers',len(allcont.splitlines()) if rc==0 and allcont else 0 if rc==0 else 'not verified')
    rc,allvol,_=docker('volume','ls','-q')
    say('Visible Docker volumes',len(allvol.splitlines()) if rc==0 and allvol else 0 if rc==0 else 'not verified')
    for project,names in PROJECTS.items():
        rc,ps,_=docker('ps','-a','--filter','label=com.docker.compose.project='+project,'-q')
        say(project+' visible containers',len(ps.splitlines()) if rc==0 and ps else 0 if rc==0 else 'not verified')
        say(project+' config','present' if P('/opt/yakou-apps',project.removeprefix('yakou-'),'compose.json').is_file() else 'missing')
        for n in names:
            rc,_,_=docker('volume','inspect',f'{project}_{n}')
            say(project+' '+n+' in active namespace','present' if rc==0 else 'missing')
    recovered=0
    for candidate in docker_roots(root,configured):
        found=summarize_root(candidate)
        if not found:continue
        recovered+=1
        print('DATA CANDIDATE:',candidate,'(active namespace)' if str(candidate)==root else '(alternate namespace/root)')
        for project,(names,dbok) in found.items():
            say('  '+project,'volumes: '+', '.join(names))
            if dbok is not None:say('  Traccar database table files', 'present' if dbok else 'NOT verified')
    if not recovered:
        say('Existing raw data in inspected Docker roots','not found; inspect EBS snapshots/other storage before reinstalling')
    else:
        say('Recovery','candidate data exists; do not disable userns-remap, chown original data, prune or create blank databases')
    rc,blk,_=cmd(['lsblk','-o','NAME,SIZE,FSTYPE,MOUNTPOINTS'])
    if rc==0:print('Block device/mount map:\n'+blk)

def php_and_ssl():
    print('\n=== PHP compatibility and main domain ===')
    for pkg in ('php8.3-cli','php8.3-fpm','php8.3-mysql','php8.3-soap','php8.4-soap'):
        rc,out,_=cmd(['apt-cache','policy',pkg])
        info=[]
        for l in out.splitlines():
            m=re.match(r'\s*(Installed|Candidate):\s*(\S+)',l)
            if m:info.append(m.group(1)+'='+m.group(2))
        say(pkg,', '.join(info) if info else 'not in package cache')
    # Use the panel database inventory for the explicitly requested domain only.
    query=("SELECT IF(d.is_enabled=1,'enabled','disabled'),"
           "COALESCE(p.php_version,'default'),COALESCE(s.status,'no certificate row'),"
           "COALESCE(CAST(s.expires_at AS CHAR),'none') FROM domains d "
           "LEFT JOIN php_pools p ON p.id=d.php_pool_id "
           "LEFT JOIN ssl_certificates s ON s.domain_id=d.id "
           "WHERE d.name='boxed.website' AND d.deleted_at IS NULL")
    rc,out,_=cmd(['mariadb','--no-defaults','--protocol=socket','-uroot','--batch','--skip-column-names','--raw','yakoupanel_panel','-e',query])
    if rc==0:
        if not out:say('boxed.website panel domain','not found in domain table')
        else:
            cols=out.split('\t')
            if len(cols)==4:
                safe=[x if re.fullmatch(r'[A-Za-z0-9 .:-]{1,60}',x) else 'invalid' for x in cols]
                say('boxed.website panel domain',f'{safe[0]}; PHP {safe[1]}; cert {safe[2]}; expiry {safe[3]}')
            else:say('boxed.website panel domain','unexpected inventory format')
    else:say('boxed.website panel domain','database read unavailable')
    rc,out,_=cmd(['ip','-4','route','get','1.1.1.1'])
    match=re.search(r'\bsrc\s+([0-9.]+)',out)
    ip=match.group(1) if match else '127.0.0.1'
    for host in ('boxed.website','gps.boxed.website','webmail.boxed.website'):
        rc,code,_=cmd(['curl','--noproxy','*','-sS','-o','/dev/null','-w','%{http_code}','--max-time','8','--resolve',f'{host}:443:{ip}',f'https://{host}/'])
        say(host+' strict TLS/HTTP',f'curl={rc}, HTTP={code if re.fullmatch(r"\d{3}",code) else "000"}')
    # Print certificate hostname-match and expiry, not private key or other SANs.
    rc,cert,_=cmd(['openssl','s_client','-connect',ip+':443','-servername','boxed.website','-showcerts'],timeout=10,stdin='')
    m=re.search(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----',cert,re.S)
    if m:
        _,out,_=cmd(['openssl','x509','-noout','-checkhost','boxed.website','-enddate'],stdin=m.group(0)+'\n')
        for l in out.splitlines():
            if l.startswith('Hostname boxed.website') or l.startswith('notAfter='):print('  '+l)
    else:say('boxed.website served certificate','not verified')
    # DNS checks compare public A to the saved suite public IP without printing private settings.
    rc,dns,_=cmd(['dig','@1.1.1.1','boxed.website','A','+short','+time=3','+tries=1'])
    ips=[x for x in dns.splitlines() if re.fullmatch(r'[0-9.]+',x)]
    say('boxed.website public A records',', '.join(ips) if ips else 'not found')
    try:
        expected=json.loads(P('/opt/yakou-release/suite-settings.json').read_text()).get('public_ip')
        say('boxed.website A matches configured VPS public IP',str(bool(expected and set(ips)=={expected})))
    except (ValueError,OSError,AttributeError):say('Configured public IP match','not verified')

def main():
    if os.geteuid()!=0:sys.exit('Run with sudo.')
    print('Yakou V3 recovery inspection — read-only; no secrets or raw logs')
    for f in (storage,php_and_ssl):
        try:f()
        except Exception as e:say(f.__name__+' inspection exception',type(e).__name__)
    print('\nNo Docker settings, PHP packages, SSL files or databases were changed.')
if __name__=='__main__':main()

#!/usr/bin/env python3
"""Recover RC1 operator apps into Docker's active user namespace.
Original volumes are never written, removed or remapped. Applies only to the
verified Boxed.website RC1 layout; fails closed on unexpected storage/config.
"""
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import select
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

OLD=Path('/var/lib/docker/volumes')
APPS=Path('/opt/yakou-apps')
RELEASE=Path('/opt/yakou-release')
EXPECTED_ROOT=Path('/var/lib/docker/100000.100000')
PROJECTS={
 'traccar': {'volumes':('database','data','media','logs'),
             'images':{'app':'traccar/traccar@sha256:8fb8b477131f9f46987c53e10cc67be98e9d9757acb11402421feaeb39be8b34',
                       'db':'mariadb@sha256:221c31c85c2243416cd7067326bc803694243bcf1d1edd3e655bee3e3124a476'}},
 'roundcube': {'volumes':('metadata','web'),
               'images':{'app':'roundcube/roundcubemail@sha256:b67ff95c367b3c191bc2379e2dc3a4f51ea7d4709614c0233ca79d3ecc6a77a1'}}
}
LOG=None
class Stop(Exception):pass
def say(s):print(s,flush=True)
def expect(ok,msg):
    if not ok:raise Stop(msg)
def run(args,timeout=30,label=None,private_log=False):
    try:
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',timeout=timeout,check=False)
    except subprocess.TimeoutExpired:raise Stop((label or args[0])+' timed out') from None
    except OSError as e:raise Stop((label or args[0])+' failed to execute: '+type(e).__name__) from None
    if private_log and LOG:
        with LOG.open('a') as f:
            f.write('\n=== '+(label or args[0])+' ===\n'+p.stdout+'\n'+p.stderr)
    if p.returncode!=0:raise Stop((label or args[0])+f' failed (exit {p.returncode})'+('; private log in backup' if private_log and LOG else ''))
    return p.stdout.strip()
def docker(*args,timeout=30,label=None,private_log=False):
    return run(['docker',*args],timeout=timeout,label=label,private_log=private_log)
def project(app):return 'yakou-'+app
def compose(app,*args,timeout=30,label=None,private_log=False):
    return docker('compose','--project-name',project(app),'--project-directory',str(APPS/app),'-f',str(APPS/app/'compose.json'),*args,timeout=timeout,label=label,private_log=private_log)
def secure_path(p,kind):
    expect(not p.is_symlink() and p.resolve()==p,kind+' must be a real path')
    expect(p.is_dir() if kind.endswith('directory') else p.is_file(),kind+' missing')
def src_vol(app,vol):return OLD/(project(app)+'_'+vol)/'_data'
def root_config():
    root=Path(docker('info','--format','{{.DockerRootDir}}',label='Docker root'))
    sec=json.loads(docker('info','--format','{{json .SecurityOptions}}',label='Docker isolation'))
    expect(root==EXPECTED_ROOT,'Unexpected Docker data-root; no changes')
    expect(any('userns' in s.lower() for s in sec),'Docker user namespace is not active')
    expect(docker('context','show',label='Docker context')=='default','Unexpected Docker CLI context')
    expect(Path('/etc/yakoupanel/docker-tenant-enabled').is_file(),'Tenant isolation flag missing')
    cfg=json.loads(Path('/etc/docker/daemon.json').read_text())
    name=cfg.get('userns-remap')
    expect(isinstance(name,str) and name,'Docker remap configuration missing')
    remap_user='dockremap' if name=='default' else name.split(':',1)[0]
    try:
        entry=pwd.getpwuid(int(remap_user)) if remap_user.isdecimal() else pwd.getpwnam(remap_user)
    except KeyError:raise Stop('Docker remap user not found') from None
    def subranges(path):
        rows=[]
        for line in Path(path).read_text().splitlines():
            a=line.split(':')
            if len(a)==3 and a[0] in (entry.pw_name,str(entry.pw_uid)) and a[1].isdigit() and a[2].isdigit():
                rows.append((int(a[1]),int(a[2])))
        return rows
    uidrows,gidrows=subranges('/etc/subuid'),subranges('/etc/subgid')
    expect(len(uidrows)==len(gidrows)==1,'Subordinate UID/GID ranges are not single continuous ranges')
    u,ulen=uidrows[0];g,glen=gidrows[0]
    expect((u,g)==(100000,100000) and min(ulen,glen)>=65536,'Remap ranges differ from confirmed server layout')
    expect(root.name==f'{u}.{g}','Docker root and userns ranges disagree')
    return root,(u,g,ulen,glen)
def check_empty_destinations():
    volumes=set(docker('volume','ls','-q',label='Active Docker volume list').splitlines())
    for app,spec in PROJECTS.items():
        expect(not docker('ps','-a','-q','--filter','label=com.docker.compose.project='+project(app),label=app+' container inventory'),app+' already has active-namespace containers; refusing replacement')
        for name in spec['volumes']:
            expect(f'{project(app)}_{name}' not in volumes,'Destination volume already exists: '+project(app)+'_'+name+'; do not overwrite it')
def verify_compose(app,spec):
    path=APPS/app/'compose.json'
    secure_path(path,'Compose configuration file')
    info=path.stat()
    expect(info.st_uid==0 and not (info.st_mode&0o077),'Unsafe Compose config permissions: '+app)
    # The output contains database credentials and must never be printed or logged.
    c=json.loads(compose(app,'config','--format','json',label=app+' Compose resolution'))
    expect(c.get('name')==project(app),'Unexpected Compose project name: '+app)
    expect(set(c.get('services',{}))==set(spec['images']),'Unexpected Compose services: '+app)
    vols=c.get('volumes',{})
    expect(set(vols)==set(spec['volumes']),'Unexpected Compose volumes: '+app)
    for name,conf in vols.items():
        expect(conf.get('name')==project(app)+'_'+name and not conf.get('external') and not conf.get('driver_opts') and conf.get('driver','local')=='local','Unexpected Compose volume mapping: '+app+'/'+name)
    refs=set()
    for name,image in spec['images'].items():
        svc=c['services'][name]
        expect(svc.get('image')==image,'Compose image digest changed: '+app+'/'+name)
        expect(not svc.get('privileged') and not svc.get('userns_mode') and not svc.get('network_mode') and not svc.get('build'),'Unexpected container isolation settings: '+app+'/'+name)
        for mount in svc.get('volumes',[]):
            expect(isinstance(mount,dict),'Unexpected Compose mount format')
            if mount.get('type')=='volume':refs.add(mount.get('source'))
            elif mount.get('type')=='bind':
                # Verify the original trusted bind sources exist without changing them.
                source=Path(mount.get('source',''))
                expect(source.is_absolute() and source.exists(),'Missing configured bind mount: '+app)
            else:raise Stop('Unexpected Compose mount type: '+app)
    expect(refs==set(spec['volumes']),'Compose named volume references do not match: '+app)
    port='19083' if app=='traccar' else '19082'
    expect(any(str(x.get('published'))==port and x.get('host_ip')=='127.0.0.1' for x in c['services']['app'].get('ports',[]) if isinstance(x,dict)),'Local-only web binding not verified: '+app)
def old_volume_holders(paths):
    needles=[str(p) for p in paths]
    hits={}
    # Catch stale live-restore processes using old bind mounts or files.
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name)==os.getpid():continue
        reasons=set()
        try:
            text=(proc/'mountinfo').read_text(errors='replace')
            if any(n in text for n in needles):reasons.add('mount')
        except OSError:pass
        try:
            for fd in (proc/'fd').iterdir():
                try:target=os.readlink(fd)
                except OSError:continue
                if any(target==n or target.startswith(n+'/') for n in needles):reasons.add('file');break
        except OSError:pass
        if reasons:hits[int(proc.name)]=','.join(sorted(reasons))
    return hits
def no_old_users(paths):
    hits=old_volume_holders(paths)
    expect(not hits,'Old volume is still mounted/open by process(es) '+','.join(map(str,sorted(hits)))+'; stop and take a consistent snapshot before copying')
CONTAINER_ID=re.compile(r'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])')
def normalize_image(name):
    if not isinstance(name,str):return ''
    name=name.removeprefix('docker.io/').removeprefix('library/')
    return name
def old_container_records(base=Path('/var/lib/docker/containers')):
    records={}
    for path in base.glob('*/config.v2.json'):
        cid=path.parent.name
        if not re.fullmatch(r'[0-9a-f]{64}',cid) or path.is_symlink() or path.parent.is_symlink() or path.stat().st_uid!=0:continue
        try:
            cfg=json.loads(path.read_text())
            c=cfg.get('Config') or {};labels=c.get('Labels') or {}
            app=(labels.get('com.docker.compose.project') or '').removeprefix('yakou-')
            service=labels.get('com.docker.compose.service')
            if app not in PROJECTS or service not in PROJECTS[app]['images']:continue
            if labels.get('com.docker.compose.project')!=project(app):continue
            name=cfg.get('Name','')
            # Verify known operator-created project labels, name, ID and image.
            if name.lstrip('/') not in (f'{project(app)}-{service}-1',f'{project(app)}_{service}_1'):continue
            if cfg.get('ID',cid)!=cid or normalize_image(c.get('Image'))!=normalize_image(PROJECTS[app]['images'][service]):continue
            mounts=cfg.get('MountPoints') or {}
            expected={str(src_vol(app,v)) for v in PROJECTS[app]['volumes']}
            if not any(isinstance(m,dict) and m.get('Source') in expected for m in mounts.values()):continue
            raw_signal=c.get('StopSignal') or 'SIGTERM'
            aliases={'15':'SIGTERM','2':'SIGINT','3':'SIGQUIT','28':'SIGWINCH','TERM':'SIGTERM','INT':'SIGINT','QUIT':'SIGQUIT','WINCH':'SIGWINCH'}
            sig=aliases.get(str(raw_signal),raw_signal)
            if service=='db':sig='SIGTERM'
            if sig not in ('SIGTERM','SIGINT','SIGQUIT','SIGWINCH'):continue
            pid=(cfg.get('State') or {}).get('Pid')
            records[cid]={'name':name.lstrip('/'),'app':app,'service':service,
                          'pid':pid if type(pid) is int and pid>1 else None,'signal':sig}
        except (ValueError,TypeError,AttributeError,OSError):continue
    return records
def proc_info(pid):
    p=Path('/proc')/str(pid)
    try:
        cgroup=(p/'cgroup').read_text()
        status=(p/'status').read_text()
        comm=(p/'comm').read_text().strip()
        ids=set(CONTAINER_ID.findall(cgroup))
        nsline=re.search(r'(?m)^NSpid:\s*([0-9 \t]+)$',status)
        nspids=[int(x) for x in nsline.group(1).split()] if nsline else []
        # Containerd shim is a helper, never signal it directly.
        shim_ids=set()
        if comm.startswith('containerd-shim'):
            argv=(p/'cmdline').read_bytes().split(b'\0')
            for i,arg in enumerate(argv[:-1]):
                if arg==b'-id':
                    candidate=argv[i+1].decode('ascii','ignore')
                    if re.fullmatch(r'[0-9a-f]{64}',candidate):shim_ids.add(candidate)
        return {'ids':ids,'shim_ids':shim_ids,'comm':comm,'init':len(nspids)>=2 and nspids[-1]==1}
    except (OSError,ValueError):return None
def task_pids():
    # Docker CE normally uses the system containerd moby namespace. A task
    # PID gives independent confirmation; stale config metadata alone is
    # also checked against the exact cgroup and innermost namespace PID 1.
    if not shutil.which('ctr'):return {}
    try:out=run(['ctr','--namespace','moby','tasks','list'],timeout=12,label='Legacy containerd task inventory')
    except Stop:return {}
    result={}
    for l in out.splitlines():
        a=l.split()
        if len(a)>=3 and re.fullmatch(r'[0-9a-f]{64}',a[0]) and a[1].isdigit() and a[2] in ('RUNNING','PAUSED'):
            result[a[0]]=int(a[1])
    return result
def attribute_holders(holders,records,read_proc=proc_info):
    known={};unknown={}
    for pid,why in holders.items():
        info=read_proc(pid)
        if not info:continue # process disappeared between scans
        direct=info['ids']&records.keys()
        helper=info['shim_ids']&records.keys()
        candidates=direct|helper
        if len(candidates)==1:
            cid=next(iter(candidates));known.setdefault(cid,[]).append(pid)
        else:unknown[pid]=(info['comm'],why)
    return known,unknown
def verified_init(cid,rec,taskmap):
    candidates={x for x in (rec['pid'],taskmap.get(cid)) if type(x) is int and x>1}
    valid=[]
    for pid in candidates:
        info=proc_info(pid)
        if info and info['init'] and info['ids']=={cid}:valid.append(pid)
    expect(len(valid)==1,'Cannot prove exact container-init PID for '+rec['name']+'; no signal sent')
    return valid[0]
def stop_verified(cid,rec,taskmap):
    pid=verified_init(cid,rec,taskmap)
    expect(hasattr(os,'pidfd_open') and hasattr(signal,'pidfd_send_signal'),'Linux pidfd signalling unavailable')
    try:fd=os.pidfd_open(pid,0)
    except OSError:raise Stop('Container init exited or could not be opened: '+rec['name']) from None
    try:
        # Re-check the process identity *after* opening pidfd to prevent PID
        # reuse races. Only the innermost PID 1 of this exact old container.
        info=proc_info(pid)
        expect(info and info['init'] and info['ids']=={cid},'Container identity changed before signalling')
        say('Graceful stop '+rec['name']+' (verified init '+str(pid)+', '+rec['signal']+').')
        try:signal.pidfd_send_signal(fd,getattr(signal,rec['signal']),None,0)
        except ProcessLookupError:return
        poll=select.poll();poll.register(fd,select.POLLIN)
        expect(bool(poll.poll(180000 if rec['service']=='db' else 90000)),rec['name']+' did not exit gracefully; NO SIGKILL sent. Review before copying.')
    finally:os.close(fd)
def retire_orphans(paths,apply):
    records=old_container_records()
    holders=old_volume_holders(paths)
    if not holders:say('No legacy volume holders remain.');return
    known,unknown=attribute_holders(holders,records)
    if unknown:
        # Output only process name and reason, not cmdline/env or file contents.
        for pid,(name,why) in sorted(unknown.items()):
            safe_name=re.sub(r'[^A-Za-z0-9_. -]','?',name[:40])
            say(f'Unverified volume holder PID {pid}: {safe_name} ({why})')
        raise Stop('Unverified processes still use original volumes; no signals sent')
    expect(known,'Volume holder identity not verified; retry inspection')
    taskmap=task_pids()
    # Preflight every container before sending any signal. No broad kill.
    ordered=sorted(known,key=lambda cid:(records[cid]['service']=='db',records[cid]['name']))
    for cid in ordered:
        rec=records[cid];pid=verified_init(cid,rec,taskmap)
        say(f"Verified orphan: {rec['name']} (init {pid}, {len(known[cid])} volume holder(s))")
    if not apply:
        raise Stop('Plan only: verified old containers can be gracefully stopped using --apply --stop-orphans')
    for cid in ordered:
        rec=records[cid]
        # Re-scan before each signal; refuse an unrecognized or restarted app.
        fresh,unknown=attribute_holders(old_volume_holders(paths),records)
        expect(not unknown,'Unexpected process opened a legacy volume; stopped before further signals')
        if cid not in fresh:continue
        if rec['service']=='db':
            expect(not any(records[x]['service']!='db' for x in fresh),'Application volume holders remain; database will not be stopped yet')
        stop_verified(cid,rec,task_pids())
        # Let containerd/shim cleanup detach private mounts before next stop.
        for _ in range(20):
            fresh,unknown=attribute_holders(old_volume_holders(paths),records)
            if cid not in fresh:break
            time.sleep(1)
        expect(cid not in fresh,'Legacy mounts still attached after graceful stop: '+rec['name'])
    for _ in range(30):
        if not old_volume_holders(paths):
            say('All original volumes are offline; safe-copy checks can continue.')
            return
        time.sleep(1)
    no_old_users(paths)
def tree(root):
    """Yield paths without following symlink entries (including symlink dirs)."""
    todo=[(Path('.'),root)]
    while todo:
        rel,p=todo.pop()
        s=p.lstat()
        yield rel,p,s
        if stat.S_ISDIR(s.st_mode):
            for child in sorted(p.iterdir(),key=lambda x:x.name,reverse=True):
                todo.append((rel/child.name,child))
def check_attrs(path):
    attrs=os.listxattr(path,follow_symlinks=False)
    expect(not any(x in ('system.posix_acl_access','system.posix_acl_default','security.capability') for x in attrs),'Nontrivial ACL/capability requires manual UID migration')
    return attrs
def hash_file(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def inspect_source(root,mapping,hash_content=False):
    _,_,ulen,glen=mapping
    source={}
    total=0
    for rel,p,s in tree(root):
        mode=s.st_mode
        expect(stat.S_ISDIR(mode) or stat.S_ISREG(mode) or stat.S_ISLNK(mode),'Special file in legacy volume; manual review required')
        expect(0<=s.st_uid<ulen and 0<=s.st_gid<glen,'Owner outside subordinate range in legacy volume')
        expect(not (stat.S_ISREG(mode) and mode&(stat.S_ISUID|stat.S_ISGID)),'Unexpected setuid/setgid file; manual review required')
        attrs=check_attrs(p)
        if stat.S_ISREG(mode):total+=s.st_size
        source[rel]={'mode':mode,'uid':s.st_uid,'gid':s.st_gid,'mtime':s.st_mtime_ns,
                     'size':s.st_size if stat.S_ISREG(mode) else None,
                     'link':os.readlink(p) if stat.S_ISLNK(mode) else None,
                     'hash':hash_file(p) if stat.S_ISREG(mode) and hash_content else None,
                     'attrs':{k:os.getxattr(p,k,follow_symlinks=False) for k in attrs}}
    return source,total
def mapped_copy(src,dst,mapping,source):
    expect(src.resolve()==src and dst.resolve()==dst and src!=dst,'Unsafe source/destination path')
    expect(dst.is_dir() and not any(dst.iterdir()),'Destination volume is not empty')
    run(['cp','-a','--reflink=auto','--sparse=always','--',str(src)+'/.',str(dst)+'/'],timeout=3600,label='Offline data copy',private_log=True)
    dst_entries={rel:(p,s) for rel,p,s in tree(dst)}
    expect(set(dst_entries)==set(source),'Copied file tree differs')
    u,g,_,_=mapping
    # Deepest first; owner change never follows symlinks and is applied only
    # to new destination data. For hard links the same old UID is used each time.
    for rel in sorted(source,key=lambda x:len(x.parts),reverse=True):
        p,s=dst_entries[rel];meta=source[rel]
        expect(stat.S_IFMT(s.st_mode)==stat.S_IFMT(meta['mode']),'Copied file type mismatch')
        os.lchown(p,meta['uid']+u,meta['gid']+g)
        if not stat.S_ISLNK(meta['mode']):os.chmod(p,stat.S_IMODE(meta['mode']),follow_symlinks=False)
    # Validate content, ownership, modes, links and safe extended attributes.
    for rel,p,s in tree(dst):
        meta=source[rel]
        expect((s.st_uid,s.st_gid)==(meta['uid']+u,meta['gid']+g),'UID/GID remap verification failed')
        expect(s.st_mode==meta['mode'],'Mode verification failed')
        if stat.S_ISREG(s.st_mode):
            expect(s.st_size==meta['size'] and hash_file(p)==meta['hash'],'File content verification failed')
        if stat.S_ISLNK(s.st_mode):expect(os.readlink(p)==meta['link'],'Symlink verification failed')
        expect({k:os.getxattr(p,k,follow_symlinks=False) for k in check_attrs(p)}==meta['attrs'],'Extended attribute verification failed')
    # Never trust a hot-changing source snapshot.
    current,_=inspect_source(src,mapping,hash_content=True)
    expect(current==source,'Original data changed during copy; do not start migrated containers')
def mapping_selftest(mapping,where):
    # Real Linux ownership shift test in a disposable root-only directory.
    # No old or active volume paths are touched.
    with tempfile.TemporaryDirectory(prefix='uid-map-test.',dir=where) as t:
        d=Path(t);src=d/'source';dst=d/'destination'
        src.mkdir();dst.mkdir()
        data=src/'record';data.write_bytes(b'Yakou isolated copy self-test\n')
        os.chown(data,33,33);os.chmod(data,0o640)
        os.link(data,src/'hardlink')
        (src/'sym').symlink_to('record')
        source,_=inspect_source(src,mapping,hash_content=True)
        mapped_copy(src,dst,mapping,source)
        expect((dst/'record').stat().st_ino==(dst/'hardlink').stat().st_ino,'Hardlink copy self-test failed')
        expect((src/'record').stat().st_uid==33 and (dst/'record').stat().st_uid==mapping[0]+33,'Actual mapped UID self-test failed')
    say('Real ownership, hardlink, symlink and content migration self-test passed.')
def make_backup(paths,backup):
    archive=backup/'legacy-app-volumes.tar'
    rel=[str(p.relative_to(OLD)) for p in paths]
    run(['tar','--numeric-owner','--acls','--xattrs','--sparse','-cpf',str(archive),'-C',str(OLD),*rel],timeout=3600,label='Offline volume backup',private_log=True)
    os.chmod(archive,0o600)
    # Verify the archive can be listed without leaking customer file names.
    try:
        check=subprocess.run(['tar','-tf',str(archive)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=3600)
    except (OSError,subprocess.TimeoutExpired):raise Stop('Backup archive validation failed') from None
    expect(check.returncode==0,'Backup archive validation failed')
    (backup/'SHA256SUMS').write_text(hash_file(archive)+'  legacy-app-volumes.tar\n')
    for app in PROJECTS:
        d=backup/'config'/app;d.mkdir(parents=True,mode=0o700)
        for name in ('compose.json','traccar.xml','initial-admin.json','certificate-host'):
            p=APPS/app/name
            if p.is_file() and not p.is_symlink():shutil.copy2(p,d/name);os.chmod(d/name,0o600)
    say('Verified local backup: '+str(backup))
def create_volume(root,app,vol,tag):
    name=f'{project(app)}_{vol}'
    result=docker('volume','create','--driver','local','--label','com.docker.compose.project='+project(app),
                  '--label','com.docker.compose.volume='+vol,'--label','com.yakou.recovery='+tag,name,label='Create isolated '+name,private_log=True)
    expect(result==name,'Unexpected volume create result')
    mount=Path(docker('volume','inspect','-f','{{.Mountpoint}}',name,label='Inspect isolated '+name))
    expect(mount==root/'volumes'/name/'_data' and mount.resolve()==mount,'Docker returned an unexpected destination mountpoint')
    return mount
def curl_code(url,extra=()):
    try:return run(['curl','--noproxy','*','-sS','-o','/dev/null','-w','%{http_code}','--connect-timeout','3','--max-time','8',*extra,url],timeout=12,label='HTTP health')
    except Stop:return '000'
def wait_ready(app):
    url='http://127.0.0.1:19083/api/server' if app=='traccar' else 'http://127.0.0.1:19082/'
    for _ in range(90):
        code=curl_code(url,('-H','Accept: application/json','-H','Content-Type: application/json') if app=='traccar' else ())
        if code in ('200','301','302','303','307','308'):
            if app=='traccar':
                try:
                    data=json.loads(run(['curl','--noproxy','*','-fsS','--max-time','8','-H','Accept: application/json','-H','Content-Type: application/json',url],timeout=12,label='GPS server API'))
                    if data.get('version')=='6.18.1' and data.get('registration') is False:return
                except (Stop,ValueError):pass
            else:return
        time.sleep(3)
    raise Stop(app+' local API did not become ready')
def verify_gps():
    sql="SELECT 'users',COUNT(*) FROM tc_users UNION ALL SELECT 'devices',COUNT(*) FROM tc_devices"
    out=compose('traccar','exec','-T','db','sh','-c','MYSQL_PWD="$MARIADB_PASSWORD" mariadb -N -B -u "$MARIADB_USER" "$MARIADB_DATABASE" -e "$1"','sh',sql,timeout=30,label='Read-only restored GPS inventory')
    rows={}
    for r in out.splitlines():
        parts=r.split('\t')
        if len(parts)==2 and parts[0] in ('users','devices') and parts[1].isdigit():rows[parts[0]]=int(parts[1])
    expect(set(rows)=={'users','devices'} and rows['users']>0,'Restored GPS user inventory not verified')
    say(f"Restored GPS database: {rows['users']} users, {rows['devices']} devices")
    # Confirm the existing private administrator credential works; do not print it.
    p=APPS/'traccar'/'initial-admin.json'
    expect(p.is_file() and not p.is_symlink() and p.stat().st_uid==0 and not p.stat().st_mode&0o077,'GPS administrator credential is unavailable/unsafe')
    cred=json.loads(p.read_text());base='http://127.0.0.1:19083'
    jar=http.cookiejar.CookieJar()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(jar))
    def req(method,body=None):
        request=urllib.request.Request(base+'/api/session',data=body,method=method,headers={'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded','Origin':base})
        with opener.open(request,timeout=12) as r:return json.loads(r.read()) if r.status!=204 else None
    try:
        user=req('POST',urllib.parse.urlencode({'email':cred['email'],'password':cred['password']}).encode())
        expect(user.get('administrator') is True and user.get('disabled') is False,'GPS admin authentication not verified')
        say('Existing GPS administrator credential verified; no password reset.')
    except (urllib.error.URLError,ValueError,TypeError,KeyError,AttributeError) as e:raise Stop('Restored GPS API login failed: '+type(e).__name__) from None
    finally:
        try:req('DELETE')
        except Exception:pass
def https():
    iproute=run(['ip','-4','route','get','1.1.1.1'],label='Local IPv4')
    ip=re.search(r'\bsrc\s+([0-9.]+)',iproute)
    expect(ip is not None,'Unable to verify origin HTTPS')
    failed=[]
    for host,path in (('gps.boxed.website','/api/server'),('webmail.boxed.website','/')):
        code=curl_code('https://'+host+path,('--resolve',host+':443:'+ip.group(1)))
        say(host+' HTTPS: '+code)
        if code not in ('200','301','302','303','307','308'):failed.append(host)
    return failed
def hosting_inventory():
    query=("SELECT IF(d.is_enabled=1,'enabled','disabled'),COALESCE(p.php_version,'default'),"
           "COALESCE(s.status,'no certificate row') FROM domains d LEFT JOIN php_pools p ON p.id=d.php_pool_id "
           "LEFT JOIN ssl_certificates s ON s.domain_id=d.id WHERE d.name='boxed.website'")
    try:
        out=run(['mariadb','--no-defaults','--protocol=socket','-uroot','--batch','--skip-column-names','--raw','yakoupanel_panel','-e',query],timeout=12,label='Main-domain inventory')
        fields=out.split('\t')
        if len(fields)==3 and all(re.fullmatch(r'[A-Za-z0-9 .:-]{1,60}',x) for x in fields):
            say('boxed.website inventory: '+', '.join(fields))
        elif not out:say('boxed.website is not a registered web domain in the panel.')
        else:say('boxed.website inventory format not verified.')
    except Stop:say('Main-domain inventory not verified; PHP and SSL left unchanged.')
@contextlib.contextmanager
def lock(path,timeout=60):
    with open(path,'a') as f:
        end=time.monotonic()+timeout
        while True:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>end:raise Stop('Another application operation is running') from None
                time.sleep(1)
        yield
def main(apply=False,stop_orphans=False):
    global LOG
    expect(os.geteuid()==0,'Use sudo as server operator')
    os.umask(0o077)
    for tool in ('docker','cp','tar','curl','ip'):
        expect(shutil.which(tool),'Required command missing: '+tool)
    expect((RELEASE/'suite-app-release').read_text().strip()=='2.0 RC1 native web bundle (core 1.5.0-beta.1)','Unexpected YakouPanel app release')
    root,mapping=root_config()
    say('Confirmed Docker user namespace '+root.name+'; isolation remains enabled.')
    paths=[src_vol(app,vol) for app,spec in PROJECTS.items() for vol in spec['volumes']]
    with lock(APPS/'.lock'),lock(Path('/run/lock/yakou-gps-tenant.lock'),120):
        check_empty_destinations()
        for app,spec in PROJECTS.items():verify_compose(app,spec)
        for path in paths:secure_path(path,'Legacy volume directory')
        db=src_vol('traccar','database')
        expect((db/'mysql').is_dir() and (db/'traccar').is_dir() and any((db/'traccar').glob('tc_users.*')),'Original Traccar table files missing')
        expect(shutil.disk_usage(RELEASE).free>=10*1024**3 and shutil.disk_usage(root).free>=10*1024**3,'Not enough reserve space; no orphan processes stopped')
        if stop_orphans:retire_orphans(paths,apply)
        no_old_users(paths)
        total=0
        for path in paths:
            _,size=inspect_source(path,mapping);total+=size
        need=2*total+10*1024**3
        expect(shutil.disk_usage(RELEASE).free>need and shutil.disk_usage(root).free>need,'Insufficient free space for backup, copied data and images')
        say(f'All six legacy volumes and original GPS database verified ({total/1024**2:.1f} MiB apparent file data).')
        if not apply:say('PLAN ONLY: pass --apply to create separate verified copies; no containers started.');return
        backup=Path(tempfile.mkdtemp(prefix='isolated-app-recovery.',dir=RELEASE))
        LOG=backup/'operations.private.log';say('Recovery log (root-only): '+str(LOG))
        mapping_selftest(mapping,backup)
        make_backup(paths,backup)
        say('Pulling the exact already-configured image digests into the isolated Docker namespace.')
        for app in PROJECTS:compose(app,'pull',timeout=1800,label=app+' pinned images',private_log=True)
        check_empty_destinations();no_old_users(paths)
        for app,spec in PROJECTS.items():
            for vol in spec['volumes']:
                src=src_vol(app,vol);source,_=inspect_source(src,mapping,hash_content=True)
                dst=create_volume(root,app,vol,backup.name)
                mapped_copy(src,dst,mapping,source)
                say(f'Copied and verified {project(app)}_{vol}; original retained.')
        # Recheck source inactivity and Docker root immediately before starting.
        no_old_users(paths);expect(root_config()[0]==root,'Docker root changed during recovery')
        issues=[]
        for app in PROJECTS:
            say('Starting '+app+' from verified isolated copies.')
            try:
                compose(app,'up','-d','--pull','never','--no-recreate',timeout=600,label=app+' Compose startup',private_log=True)
                wait_ready(app)
                say(app+' local HTTP API ready.')
                if app=='traccar':verify_gps()
            except Stop as e:
                # The other application is independent; don't prevent its recovery.
                say('APP CHECK FAILED: '+app+': '+str(e));issues.append(app)
        issues.extend(https())
        hosting_inventory()
        expect(not issues,'Some app checks failed: '+', '.join(issues)+'; copied volumes and original data retained')
        say('RECOVERY COMPLETE: GPS and Roundcube restored in isolated Docker namespace.')
        say('Original volumes and offline backup preserved. No Docker isolation, PHP, SSL or hosting settings changed.')

# Integrated operator recovery: independent service phases and real verification.
import socket
import secrets

MAIN_HOST='boxed.website'
HOSTS={'traccar':'gps.boxed.website','roundcube':'webmail.boxed.website'}
PORTS={'traccar':19083,'roundcube':19082}
AGENT=Path('/run/yakoupanel/agent.sock')
CORE=Path('/usr/local/bin/yakoupanel-panel')


def status_code(url, host=None):
    args=['curl','--noproxy','*','-sS','-o','/dev/null','-w','%{http_code}',
          '--connect-timeout','5','--max-time','12','-H','Accept: application/json']
    if '/api/' in url:args+=['-H','Content-Type: application/json']
    if host:
        route=run(['ip','-4','route','get','1.1.1.1'],label='Origin IP')
        found=re.search(r'\bsrc\s+([0-9.]+)',route)
        expect(found is not None,'Origin IP not found')
        args+=['--resolve',host+':443:'+found.group(1)]
    p=subprocess.run(args+[url],capture_output=True,text=True,timeout=18)
    return p.returncode,p.stdout.strip()


def good_http(result):
    rc,status=result
    return rc==0 and status in ('200','301','302','303','307','308')


def app_url(app,external=False):
    path='/api/server' if app=='traccar' else '/'
    return ('https://'+HOSTS[app] if external else 'http://127.0.0.1:'+str(PORTS[app]))+path


def app_healthy(app):
    if not good_http(status_code(app_url(app))):return False
    if app=='traccar':
        try:
            v=json.loads(run(['curl','--noproxy','*','-fsS','--max-time','8','-H','Accept: application/json','-H','Content-Type: application/json',app_url(app)],
                             timeout=12,label='GPS API'))
            return v.get('registration') is False
        except (Stop,ValueError):return False
    return True


def active_inventory(app):
    names=set(docker('volume','ls','-q',label='Docker volume inventory').splitlines())
    vols={v for v in PROJECTS[app]['volumes'] if project(app)+'_'+v in names}
    containers=docker('ps','-a','-q','--filter','label=com.docker.compose.project='+project(app),label='App container inventory').splitlines()
    return vols,containers


def check_active_volumes(root,app,vols):
    expect(vols==set(PROJECTS[app]['volumes']),'Incomplete active volume set; no replacement or empty database created')
    for v in vols:
        name=project(app)+'_'+v
        mount=Path(docker('volume','inspect','-f','{{.Mountpoint}}',name,label='Active volume mount'))
        expect(mount==root/'volumes'/name/'_data' and mount.resolve()==mount and mount.is_dir(),
               'Active volume path not verified')
    if app=='traccar':
        db=root/'volumes'/'yakou-traccar_database'/'_data'
        expect((db/'mysql').is_dir() and (db/'traccar').is_dir() and any((db/'traccar').glob('tc_users.*')),
               'Active GPS database missing original user table files')


def recover_one(root,mapping,app):
    global LOG
    spec=PROJECTS[app]
    verify_compose(app,spec)
    paths=[src_vol(app,v) for v in spec['volumes']]
    vols,containers=active_inventory(app)
    if vols or containers:
        check_active_volumes(root,app,vols)
        for cid in containers:
            labels=json.loads(docker('inspect','-f','{{json .Config.Labels}}',cid,label='Active container labels'))
            service=labels.get('com.docker.compose.service')
            expect(labels.get('com.docker.compose.project')==project(app) and service in spec['images'],
                   'Unrecognized existing app container')
            image=docker('inspect','-f','{{.Config.Image}}',cid,label='Active container image')
            expect(normalize_image(image)==normalize_image(spec['images'][service]),'Existing container image differs from pinned release')
        # Existing active storage is authoritative; never replace it with an older copy.
        if app_healthy(app):
            say(app+': existing healthy instance preserved.')
        else:
            # Do not race a legacy writer when restarting the same logical service.
            retire_orphans(paths,True)
            no_old_users(paths)
            # Pull only configured digest images if missing; no update/tag resolution.
            for image in spec['images'].values():
                try:docker('image','inspect',image,label='Pinned image presence')
                except Stop:docker('pull',image,timeout=1800,label='Pinned image pull',private_log=True)
            compose(app,'up','-d','--pull','never','--no-recreate',timeout=600,label='Start existing '+app,private_log=True)
            wait_ready(app)
    else:
        for path in paths:secure_path(path,'Legacy volume directory')
        if app=='traccar':
            db=src_vol(app,'database')
            expect((db/'mysql').is_dir() and (db/'traccar').is_dir() and any((db/'traccar').glob('tc_users.*')),
                   'Original GPS database not found; no empty database created')
        expect(shutil.disk_usage(root).free>10*1024**3,'Insufficient free disk reserve')
        # Stop only verified old app processes, never the daemon or tenant containers.
        retire_orphans(paths,True)
        no_old_users(paths)
        total=sum(inspect_source(path,mapping)[1] for path in paths)
        expect(shutil.disk_usage(root).free>2*total+10*1024**3,'Insufficient free disk for safe volume copy')
        backup=Path(tempfile.mkdtemp(prefix='isolated-'+app+'-',dir=RELEASE))
        old_log=LOG
        try:
            LOG=backup/'operations.private.log'
            mapping_selftest(mapping,backup)
            make_backup(paths,backup)
            compose(app,'pull',timeout=1800,label=app+' pinned image pull',private_log=True)
            expect(active_inventory(app)==(set(),[]),'Active app state changed during recovery')
            no_old_users(paths)
            for v in spec['volumes']:
                src=src_vol(app,v);source,_=inspect_source(src,mapping,hash_content=True)
                dst=create_volume(root,app,v,backup.name)
                mapped_copy(src,dst,mapping,source)
                say('Verified migrated volume: '+project(app)+'_'+v)
            no_old_users(paths)
            check_active_volumes(root,app,set(spec['volumes']))
            compose(app,'up','-d','--pull','never','--no-recreate',timeout=600,label='Start restored '+app,private_log=True)
            wait_ready(app)
        finally:LOG=old_log
    expect(app_healthy(app),app+' local service not healthy')
    if app=='traccar':verify_gps()
    expect(good_http(status_code(app_url(app,True),HOSTS[app])),HOSTS[app]+' local-origin HTTPS failed')
    say('PASS: '+HOSTS[app]+' | verified service and TLS.')


def ulid():
    alphabet='0123456789ABCDEFGHJKMNPQRSTVWXYZ'
    n=(int(time.time()*1000)<<80)|int.from_bytes(secrets.token_bytes(10),'big')
    out=[]
    for _ in range(26):
        out.append(alphabet[n&31]);n>>=5
    return ''.join(reversed(out))


def agent_call(command,params=None,timeout=120):
    # Root is the documented operator-CLI peer for this private Unix socket.
    expect(AGENT.exists() and stat.S_ISSOCK(AGENT.stat().st_mode),'Panel agent socket unavailable')
    request={'id':ulid(),'command':command,
             'deadline':(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=timeout)).isoformat()}
    if params is not None:request['params']=params
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout+5);conn.connect(str(AGENT))
        conn.sendall(json.dumps(request).encode()+b'\n');conn.shutdown(socket.SHUT_WR)
        with conn.makefile('rb') as f:raw=f.readline(8*1024*1024)
    reply=json.loads(raw)
    expect(reply.get('id') in (None,'',request['id']),'Agent response ID mismatch')
    if reply.get('ok') is not True:
        if LOG:
            with LOG.open('a') as f:f.write('\nAgent '+command+': '+json.dumps(reply)+'\n')
        raise Stop('Native agent '+command+' failed; root-only operation log retained')
    return reply.get('data')


def php_module(ver,mod):
    p=Path('/usr/sbin/php-fpm'+ver)
    if not p.is_file():return False
    try:return mod.lower() in {v.strip().lower() for v in run([str(p),'-m'],label='PHP FPM modules').splitlines()}
    except Stop:return False


def repair_php():
    # Use the same privileged methods as the Panel PHP Manager: packages,
    # security configuration, per-tenant FPM integration, and extension state.
    agent_call('php.version.list')
    failed=[]
    for version in ('8.4','8.3'):
        try:
            if version=='8.3' and (not Path('/usr/bin/php8.3').is_file() or not Path('/usr/sbin/php-fpm8.3').is_file()):
                say('Installing PHP 8.3 side-by-side through native PHP Manager (may take several minutes).')
                agent_call('php.version.install',{'version':'8.3'},timeout=1800)
            expect(Path('/usr/bin/php'+version).is_file() and Path('/usr/sbin/php-fpm'+version).is_file(),'PHP '+version+' runtime not installed')
            if not php_module(version,'soap'):
                say('Adding SOAP to PHP '+version+' through native extension manager.')
                state=agent_call('php.ext.list',{'version':version})
                rows=state.get('extensions',[]) if isinstance(state,dict) else []
                soap=next((x for x in rows if x.get('name')=='soap'),None)
                action='enable' if soap and soap.get('installed') else 'install'
                agent_call('php.ext.apply',{'version':version,'ext':'soap','action':action},timeout=300)
                if not php_module(version,'soap'):
                    agent_call('php.ext.apply',{'version':version,'ext':'soap','action':'enable'},timeout=300)
            expect(php_module(version,'soap'),'PHP '+version+' SOAP not loaded in base FPM')
            say('PASS: PHP '+version+' FPM and SOAP.')
        except (Stop,OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as e:
            failed.append(version)
            say('PHP '+version+' NOT VERIFIED: '+(str(e) if isinstance(e,Stop) else type(e).__name__))
    say('Existing domain PHP assignments and server default preserved; application-specific compatibility still needs testing.')
    expect(not failed,'Some PHP runtimes/extensions not verified: '+', '.join(failed))


def db_query(query):
    return run(['mariadb','--no-defaults','--protocol=socket','-uroot','--batch','--skip-column-names',
                'yakoupanel_panel','-e',query],timeout=20,label='Panel domain lookup')


def repair_main_ssl():
    host=MAIN_HOST
    rc,code=status_code('https://'+host+'/',host)
    if rc==0:
        say('PASS: '+host+' TLS trusted (HTTP '+code+').')
        expect(not code.startswith('5'),'Main site application still returns a server error')
        return
    # Do not overwrite tenant vhost or issue an unrelated certificate.
    expect(db_query("SELECT COUNT(*) FROM domains WHERE name='boxed.website'")=='1',
           'Main domain is not uniquely registered in YakouPanel; ownership must be resolved')
    mode=db_query("SELECT ssl_mode FROM domains WHERE name='boxed.website'")
    expect(mode in ('none','le','self','selfsigned',''),'Existing custom/shared SSL is not replaced automatically')
    # Native CLI performs ownership and ACME policy; check its actual available command.
    cli=shutil.which('yakoupanel') or str(CORE)
    def ssl_args(action):
        # Installed command exposes its own syntax. Capture both help streams.
        helps=[]
        for args in ([cli,'ssl',action,'--help'],[cli,'ssl','--help']):
            cp=subprocess.run(args,capture_output=True,text=True,timeout=20)
            helps.append(cp.stdout+'\n'+cp.stderr)
        text='\n'.join(helps)
        if re.search(r'(?im)\b'+action+r'\s+(?:<|\[)?(?:domain|hostname|fqdn|name)\b',text):
            return [cli,'ssl',action,host]
        if re.search(r'(?im)\b'+action+r'\s+.*--domain\b',text):
            return [cli,'ssl',action,'--domain',host]
        raise Stop('Native SSL '+action+' command syntax not verified; no arbitrary vhost change')
    enable_args=ssl_args('enable')
    if mode=='le':
        status=db_query("SELECT s.status FROM ssl_certificates s JOIN domains d ON d.id=s.domain_id WHERE d.name='boxed.website'")
        if status=='issued':
            # Do not keep ordering certificates when a deployed certificate is inconsistent.
            say('Existing issued LE record found; requesting native renew once.')
            run(ssl_args('renew'),timeout=180,label='Native SSL renew',private_log=True)
        else:run(enable_args,timeout=180,label='Native SSL enable',private_log=True)
    else:run(enable_args,timeout=180,label='Native SSL enable',private_log=True)
    for _ in range(36):
        rc,code=status_code('https://'+host+'/',host)
        if rc==0:
            say('PASS: '+host+' strict TLS (HTTP '+code+').')
            expect(not code.startswith('5'),'Main site application still returns a server error')
            return
        time.sleep(5)
    raise Stop('Native SSL operation requested; trusted certificate not yet served. No forced Certbot or vhost replacement.')


def repair_all():
    global LOG
    expect(os.geteuid()==0,'Run with sudo as server operator')
    os.umask(0o077)
    expect((RELEASE/'suite-app-release').read_text().strip()=='2.0 RC1 native web bundle (core 1.5.0-beta.1)','Unsupported installed suite release')
    expect(Path('/etc/yakou-local-release').is_file(),'Existing panel marker missing')
    expect(shutil.disk_usage('/').free>10*1024**3,'Less than 10 GiB available; no production repair attempted')
    logdir=Path(tempfile.mkdtemp(prefix='boxed-maintenance-',dir=RELEASE))
    LOG=logdir/'operations.private.log'
    say('YakouPanel integrated recovery — no reset, no reinstall, no password changes.')
    say('Root-only operation log: '+str(LOG))
    results={}
    def phase(name,fn):
        say('\n=== '+name+' ===')
        try:
            fn();results[name]='PASS'
        except (Stop,OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as e:
            results[name]='NOT VERIFIED'
            say('NOT VERIFIED: '+(str(e) if isinstance(e,Stop) else type(e).__name__))
    with lock(Path('/run/lock/yakou-boxed-repair.lock'),5):
        def app_phase(app):
            root,mapping=root_config()
            with lock(APPS/'.lock'),lock(Path('/run/lock/yakou-gps-tenant.lock'),120):
                recover_one(root,mapping,app)
        phase('GPS',lambda:app_phase('traccar'))
        phase('Roundcube',lambda:app_phase('roundcube'))
        phase('PHP compatibility',repair_php)
        phase('Main domain SSL',repair_main_ssl)
        phase('Nginx syntax',lambda:run(['nginx','-t'],label='Nginx validation',private_log=True))
        def check_panel():
            expect(good_http(status_code('https://panel.boxed.website/','panel.boxed.website')),
                   'Existing panel HTTPS did not pass')
            expect(run(['systemctl','is-active','yakoupanel-panel'],label='Panel service')=='active','Panel service inactive')
        phase('Control panel',check_panel)
        # Enable the existing normal renewal timer if installed, not an app provisioning timer.
        phase('SSL renewal timer',lambda:run(['systemctl','enable','--now','certbot.timer'],label='Certbot renewal timer',private_log=True))
        say('\n=== Final results ===')
        for name,value in results.items():say(f'{name}: {value}')
        say('Original Docker volumes retained. No account deletion, password reset, Docker remap disable, or panel rebuild.')
        if Path('/var/run/reboot-required').exists():say('Ubuntu restart required; not performed automatically.')
        say('SSO and individual PHP application workflows are not validated by these checks.')
        return 0 if all(v=='PASS' for v in results.values()) else 1


if __name__=='__main__':
    try:sys.exit(repair_all())
    except (Stop,OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as e:
        say('STOP: '+(str(e) if isinstance(e,Stop) else type(e).__name__))
        sys.exit(1)

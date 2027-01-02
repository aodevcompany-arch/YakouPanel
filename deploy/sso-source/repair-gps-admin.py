#!/usr/bin/env python3
"""Validate/synchronize only the private local Traccar worker credential."""
import fcntl
import getpass
import http.cookiejar
import json
import os
from pathlib import Path
import stat
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import sys

ROOT=Path('/opt/yakou-apps/traccar')
CREDS=ROOT/'initial-admin.json'
BASE='http://127.0.0.1:19083'
PUBLIC='https://gps.boxed.website'
class Reject(Exception): pass
class LoginFailure(Reject):
    def __init__(self,status,totp=False):
        self.status=status
        self.totp=totp
        super().__init__('Traccar login rejected: HTTP '+str(status)+(' (TOTP required)' if totp else ''))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def private(p,directory=False):
    info=p.lstat()
    if info.st_uid!=0 or info.st_mode&0o077 or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise Reject('Unsafe private app directory/credential file: '+str(p))
def data():
    private(ROOT,True); private(CREDS)
    v=json.loads(CREDS.read_text())
    if not isinstance(v,dict) or not isinstance(v.get('email'),str) or not isinstance(v.get('password'),str):
        raise Reject('Invalid credential file')
    return v
def check(c,style):
    # Same request headers as the existing worker and the SSO broker.
    headers={'Accept':'application/json',
        'Origin':PUBLIC if style=='SSO' else BASE}
    if style=='SSO':headers['Host']='gps.boxed.website'
    jar=http.cookiejar.CookieJar()
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPCookieProcessor(jar))
    def call(path,method='GET',fields=None):
        req_headers={**headers,'Content-Type':'application/x-www-form-urlencoded' if path=='/api/session' or path.startswith('/api/session/') else 'application/json'}
        req=urllib.request.Request(BASE+path,data=urllib.parse.urlencode(fields).encode() if fields is not None else None,headers=req_headers,method=method)
        try:
            with op.open(req,timeout=12) as r:
                raw=r.read(1024*1024+1)
                if len(raw)>1024*1024:raise Reject('Unexpectedly large API response')
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if path=='/api/session' and method=='POST':
                raise LoginFailure(e.code,'TOTP' in e.headers.get('WWW-Authenticate','').upper()) from None
            raise Reject(style+' '+method+' '+path+' failed: HTTP '+str(e.code)) from None
    logged_in=False
    try:
        a=call('/api/session','POST',{'email':c['email'],'password':c['password']})
        logged_in=True
        if not isinstance(a,dict) or a.get('administrator') is not True or a.get('disabled') is not False or type(a.get('id')) is not int:
            raise Reject('Authenticated account is not an enabled GPS administrator.')
        print(style+': GPS administrator login verified.',flush=True)
        if not any(x.name=='JSESSIONID' and x.path=='/' for x in jar):
            raise Reject(style+': Traccar session cookie missing.')
        identity=call('/api/session')
        if not isinstance(identity,dict) or identity.get('id')!=a['id'] or identity.get('administrator') is not True or identity.get('disabled') is not False:
            raise Reject(style+': GPS session identity mismatch.')
        state=call('/api/server')
        if not isinstance(state,dict) or state.get('registration') is not False or state.get('version')!='6.18.1':
            raise Reject(style+': unexpected Traccar version or public registration policy.')
        print(style+': private session, Traccar 6.18.1, closed registration verified.',flush=True)
        return a['id']
    finally:
        if logged_in:
            try:call('/api/session','DELETE')
            except Exception as e:print(style+': session cleanup not verified.',file=sys.stderr)
def both(c):
    # If the original worker can authenticate but SSO cannot, the credential
    # is valid: report the protocol difference rather than replacing it.
    a=check(c,'Worker')
    try:
        b=check(c,'SSO')
    except LoginFailure as e:
        raise Reject('Existing GPS worker authenticated, but SSO-header login failed: HTTP '+str(e.status)+'. No credential changed.') from None
    if b!=a:raise Reject('Worker and SSO administrator identity mismatch.')
def synchronize(c,old):
    # Backup remains root-only in a private directory. Do not touch the GPS database.
    if data()!=old:raise Reject('Credential file changed during verification; retry.')
    backup=Path(tempfile.mkdtemp(prefix='admin-sync-backup.',dir=ROOT))
    os.chmod(backup,0o700)
    with open(backup/'initial-admin.json','x') as f:
        json.dump(old,f);f.write('\n')
    os.chmod(backup/'initial-admin.json',0o600)
    fd,temp=tempfile.mkstemp(prefix='.admin-sync.',dir=ROOT)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(c,f);f.write('\n');f.flush();os.fsync(f.fileno())
        os.chmod(temp,0o600)
        os.replace(temp,CREDS)
    finally:
        if os.path.exists(temp):os.unlink(temp)
    print('Private local worker credential synchronized. Backup: '+str(backup))
def main():
    if os.geteuid()!=0:raise Reject('Must run with sudo.')
    os.umask(0o077)
    # Serialize with the existing GPS worker; automatically release on exit.
    with open('/run/lock/yakou-gps-tenant.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old=data()
        try:
            both(old)
        except LoginFailure as e:
            print(str(e),flush=True)
            if e.totp:raise Reject('GPS administrator requires TOTP. No security settings were changed; a dedicated authorized service integration is required.')
            if e.status!=401:raise Reject('Not an invalid-password response; no credential changed.')
            print('The stored login is no longer accepted. Enter the CURRENT GPS administrator login locally (not the hosting customer).',flush=True)
            try:
                with open('/dev/tty','r+') as tty:
                    tty.write('GPS administrator email (Enter keeps stored email): ');tty.flush()
                    email=tty.readline().strip() or old['email']
                    password=getpass.getpass('Current GPS administrator password: ',stream=tty)
            except (OSError,EOFError):raise Reject('No interactive SSH terminal. No credential changed.')
            if not email or not password:raise Reject('Cancelled; no credential changed.')
            c={**old,'email':email,'password':password}
            both(c)
            synchronize(c,old)
        else:
            print('Stored administrator credential is valid. No credential change.')
if __name__=='__main__':
    try:main()
    except (Reject,OSError,ValueError,urllib.error.URLError) as e:
        # Reject contains only sanitized paths/status. Other exceptions: class only.
        msg=str(e) if isinstance(e,Reject) else type(e).__name__
        print('STOP: '+msg,file=sys.stderr);sys.exit(1)

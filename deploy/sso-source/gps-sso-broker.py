#!/usr/bin/env python3
"""Local, single-use SSO bridge for Boxed.website / Traccar 6.18.1.
No TCP listener, no browser-facing administrator token, no password transfer.
The two Unix sockets have independent service-account permissions.
"""
import datetime
import grp
import hashlib
import http.cookiejar
import http.server
import json
import os
from pathlib import Path
import re
import secrets
import socketserver
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DIR = Path('/run/yakou-gps-sso')
APP = Path('/opt/yakou-apps/traccar')
BASE = 'http://127.0.0.1:19083'
GPS_HOST = 'gps.boxed.website'
GPS_ORIGIN = 'https://' + GPS_HOST
PANEL_REFERRER = 'https://panel.boxed.website:8443/'
UID = re.compile(r'[0-7][0-9A-HJKMNP-TV-Z]{25}')
CODE = re.compile(r'[A-Za-z0-9_-]{43}')
COOKIE = re.compile(r'[A-Za-z0-9._-]{1,512}')
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&*+/=?^_`{|}~\-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

class Rejected(Exception):
    pass

def mapping(uid):
    if not isinstance(uid, str) or not UID.fullmatch(uid):
        raise Rejected('invalid hosting identity')
    query = (
        'SELECT g.gps_id, HEX(g.email), g.device_limit FROM yakou_gps_accounts g '
        'JOIN users u ON u.id=g.user_id WHERE g.user_id=\'' + uid + '\' '
        "AND g.status='active' AND g.gps_id IS NOT NULL AND g.device_limit BETWEEN 1 AND 500 "
        'AND u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL '
        'AND BINARY g.email=BINARY u.email'
    )
    out = subprocess.check_output(
        ['mariadb','--no-defaults','--protocol=socket','-uroot','--batch',
         '--skip-column-names','--raw','yakoupanel_panel','-e',query],
        timeout=6,text=True,stderr=subprocess.DEVNULL).strip()
    parts=out.split('\t')
    if len(parts)!=3 or '\n' in out: raise Rejected('hosting GPS mapping not active')
    gps,email,limit=int(parts[0]),bytes.fromhex(parts[1]).decode(),int(parts[2])
    if gps<=0 or not 1<=limit<=500 or len(email)>255 or not EMAIL.fullmatch(email):
        raise Rejected('invalid mapping')
    return gps,email,limit

class Codes:
    """Single-use, short-lived, bounded in-memory grants. Tokens never logged."""
    def __init__(self, clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.items={}
        self.recent={}
    def _prune(self, now):
        self.items={k:v for k,v in self.items.items() if v[1]>now}
        self.recent={k:v for k,v in self.recent.items() if v+5>now}
    def issue(self, uid, binding):
        now=self.clock()
        with self.lock:
            self._prune(now)
            if uid in self.recent or len(self.items)>=256 or len(self.recent)>=256:
                raise Rejected('SSO temporarily rate limited')
            code=secrets.token_urlsafe(32)
            key=hashlib.sha256(code.encode()).digest()
            self.items[key]=((uid,binding),now+45)
            self.recent[uid]=now
            return code
    def consume(self, code):
        if not isinstance(code,str) or not CODE.fullmatch(code): raise Rejected('invalid code')
        now=self.clock()
        with self.lock:
            self._prune(now)
            row=self.items.pop(hashlib.sha256(code.encode()).digest(),None)
            if row is None or row[1]<=now: raise Rejected('expired or used code')
            return row[0]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def call(opener,path,method='GET',form=None):
    payload=None if form is None else urllib.parse.urlencode(form).encode()
    # Traccar 6.18.1 JAX-RS resources declare different @Consumes types,
    # including for bodyless GET requests. SessionResource consumes form data;
    # ServerResource and UserResource consume JSON. Sending form Content-Type
    # to /api/server or /api/users causes HTTP 415 on this release.
    session_path=path=='/api/session' or re.fullmatch(r'/api/session/[1-9][0-9]*',path) is not None
    if not session_path and path not in ('/api/server','/api/users'):
        raise Rejected('unknown GPS API route')
    if form is not None and not session_path:
        raise Rejected('unexpected form data for GPS API route')
    content_type='application/x-www-form-urlencoded' if session_path else 'application/json'
    req=urllib.request.Request(BASE+path,data=payload,method=method,headers={
        'Content-Type':content_type,'Accept':'application/json',
        'Origin':GPS_ORIGIN,'Host':GPS_HOST})
    try:
        with opener.open(req,timeout=12) as r:
            if r.status==204:return None
            raw=r.read(8*1024*1024+1)
            if len(raw)>8*1024*1024: raise Rejected('response too large')
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        # Report status and an allowlisted route only. Never dump response
        # bodies, request headers, credentials or cookies.
        route='/api/session/{id}' if session_path and path!='/api/session' else path
        raise Rejected(f'{method} {route}: HTTP {e.code}') from None

def read_admin():
    p=APP/'initial-admin.json'
    if APP.is_symlink() or APP.stat().st_uid!=0 or APP.stat().st_mode&0o077:
        raise Rejected('unsafe GPS app directory')
    if p.is_symlink() or not p.is_file() or p.stat().st_uid!=0 or p.stat().st_mode&0o077:
        raise Rejected('unsafe GPS admin credential file')
    value=json.loads(p.read_text())
    if not isinstance(value.get('email'),str) or not isinstance(value.get('password'),str):
        raise Rejected('invalid GPS admin credentials')
    return value

def session_cookie(jar):
    vals=[c.value for c in jar if c.name=='JSESSIONID' and c.path=='/' and not c.is_expired()]
    if len(vals)!=1 or not COOKIE.fullmatch(vals[0]):
        raise Rejected('session cookie policy mismatch')
    return vals[0]

def validate_user(user,binding):
    gps,email,limit=binding
    if not isinstance(user,dict) or type(user.get('id')) is not int or user['id']!=gps:
        raise Rejected('wrong GPS identity')
    if user.get('email')!=email or user.get('administrator') is not False or user.get('disabled') is not False or user.get('userLimit')!=0 or user.get('deviceLimit')!=limit or user.get('fixedEmail') is not True or user.get('limitCommands') is not True:
        raise Rejected('GPS account disabled or policy mismatch')
    exp=user.get('expirationTime')
    if exp is not None:
        if not isinstance(exp,str):raise Rejected('invalid account expiration')
        try:
            dt=datetime.datetime.fromisoformat(exp.replace('Z','+00:00'))
        except ValueError:raise Rejected('invalid account expiration')
        if dt.tzinfo is None or dt<=datetime.datetime.now(datetime.timezone.utc):
            raise Rejected('GPS account expired')

def new_opener(jar):
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
        NoRedirect(),urllib.request.HTTPCookieProcessor(jar))

def browser_session(uid,binding):
    """Switch a trusted admin's private session to the exact tenant, verify it,
    and return only the rotated tenant cookie. A new cookie jar per launch.
    """
    if mapping(uid)!=binding: raise Rejected('changed or revoked GPS mapping')
    jar=http.cookiejar.CookieJar()
    opener=new_opener(jar)
    success=False
    try:
        admin=read_admin()
        account=call(opener,'/api/session','POST',{'email':admin['email'],'password':admin['password']})
        if not isinstance(account,dict) or account.get('administrator') is not True or account.get('disabled') is not False:
            raise Rejected('GPS administrator login not verified')
        admin_cookie=session_cookie(jar)
        state=call(opener,'/api/server')
        if not isinstance(state,dict) or state.get('registration') is not False or state.get('version') != '6.18.1':
            raise Rejected('GPS registration policy invalid')
        gps=binding[0]
        users=call(opener,'/api/users')
        if not isinstance(users,list): raise Rejected('GPS user list not available')
        matches=[u for u in users if isinstance(u,dict) and u.get('id')==gps]
        if len(matches)!=1: raise Rejected('mapped GPS account missing')
        validate_user(matches[0],binding)
        if mapping(uid)!=binding: raise Rejected('changed or revoked GPS mapping')
        # Traccar v6.18.1 SessionResource GET /session/{id} authorizes
        # the admin, invalidates its old session, and creates the target session.
        target=call(opener,f'/api/session/{gps}')
        validate_user(target,binding)
        tenant_cookie=session_cookie(jar)
        if tenant_cookie==admin_cookie: raise Rejected('session was not rotated')
        validate_user(call(opener,'/api/session'),binding)
        if session_cookie(jar)!=tenant_cookie or mapping(uid)!=binding:
            raise Rejected('session or mapping changed before delivery')
        success=True
        return tenant_cookie
    finally:
        # Never let a failed or unverified administrator identity escape.
        if not success:
            try:call(opener,'/api/session','DELETE')
            except Exception:pass

CODES=Codes()

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    server_version='YakouGPS-SSO'
    sys_version=''
    def address_string(self):return 'local'
    def log_message(self,*args):pass
    def setup(self):
        self.request.settimeout(8)
        super().setup()
    def respond(self,status,body=b'',content='text/plain; charset=utf-8',extra=None):
        self.send_response(status)
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Type',content)
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        if body:self.wfile.write(body)
    def read_body(self):
        if self.headers.get('Transfer-Encoding') is not None:
            raise Rejected('transfer encoding unsupported')
        vals=self.headers.get_all('Content-Length') or []
        if len(vals)!=1 or not vals[0].isdigit() or not 0<int(vals[0])<=2048:
            raise Rejected('invalid length')
        b=self.rfile.read(int(vals[0]))
        if len(b)!=int(vals[0]):raise Rejected('incomplete body')
        return b
    def do_GET(self):
        if self.server.kind!='consume' or self.path!='/yakou/sso/start' or self.headers.get('Host')!=GPS_HOST:
            self.respond(405,b'Method not allowed');return
        # Browser navigation must originate at the authenticated panel, not a
        # third-party link carrying somebody else's login grant.
        if self.headers.get('Referer') != PANEL_REFERRER:
            self.respond(403,b'Open GPS directly from YakouPanel.');return
        nonce=secrets.token_urlsafe(24)
        page=(
            '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>YakouGPS secure login</title><body><main><h1>YakouGPS</h1>'
            '<p id="message">Connecting your hosting account securely…</p></main>'
            '<script nonce="'+nonce+'">'
            'const code=window.location.hash.slice(1);'
            'window.history.replaceState(null,"","/yakou/sso/start");'
            'if(!/^[A-Za-z0-9_-]{43}$/.test(code)){document.getElementById("message").textContent="Return to YakouPanel and open GPS again.";}'
            'else{const form=document.createElement("form");form.method="POST";form.action="/yakou/sso/consume";'
            'const field=document.createElement("input");field.type="hidden";field.name="code";field.value=code;'
            'form.appendChild(field);document.body.appendChild(form);form.submit();}'
            '</script></body></html>'
        ).encode()
        self.respond(200,page,'text/html; charset=utf-8',extra={
            'Content-Security-Policy':"default-src 'none'; script-src 'nonce-"+nonce+"'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
            'X-Frame-Options':'DENY'})

    def do_POST(self):
        try:
            if self.server.kind=='issue' and self.path=='/issue':
                if self.headers.get('Content-Type','').split(';')[0]!='application/json':
                    raise Rejected('invalid issue content')
                data=json.loads(self.read_body())
                if not isinstance(data,dict) or set(data)!={'user_id'}:
                    raise Rejected('invalid issue request')
                uid=data['user_id']
                code=CODES.issue(uid,mapping(uid))
                self.respond(200,json.dumps({'code':code}).encode(),'application/json')
            elif self.server.kind=='consume' and self.path=='/yakou/sso/consume':
                if self.headers.get('Origin')!=GPS_ORIGIN or self.headers.get('Host')!=GPS_HOST:
                    raise Rejected('invalid origin')
                if self.headers.get('Content-Type','').split(';')[0]!='application/x-www-form-urlencoded':
                    raise Rejected('invalid consume content')
                form=urllib.parse.parse_qs(self.read_body().decode(),strict_parsing=True,max_num_fields=2)
                if set(form)!={'code'} or len(form['code'])!=1:raise Rejected('invalid form')
                uid,binding=CODES.consume(form['code'][0])
                cookie=browser_session(uid,binding)
                self.respond(303,b'',extra={'Location':'/','Set-Cookie':f'JSESSIONID={cookie}; Path=/; Secure; HttpOnly; SameSite=Lax'})
            else:self.respond(404,b'Not found')
        except Exception as e:
            # Log the class only, never body, credentials, code or cookie.
            print('SSO request rejected:',self.server.kind,type(e).__name__,flush=True)
            if self.server.kind=='issue':
                self.respond(403,b'{"error":"sso_unavailable"}','application/json')
            else:
                self.respond(403,b'SSO expired, account suspended, or access not verified. Return to YakouPanel and try again.')

class UnixServer(socketserver.UnixStreamServer):
    request_queue_size=8
    def __init__(self,path,kind,group):
        self.kind=kind
        if os.path.lexists(path):
            if not Path(path).is_socket() or Path(path).is_symlink():raise RuntimeError('unsafe socket path')
            os.unlink(path)
        super().__init__(str(path),Handler)
        os.chown(path,0,grp.getgrnam(group).gr_gid)
        os.chmod(path,0o660)

def main():
    if os.geteuid()!=0 or not DIR.is_dir() or DIR.is_symlink() or DIR.stat().st_uid!=0:
        raise SystemExit('Root service and root-owned runtime directory required')
    issue=UnixServer(DIR/'issue.sock','issue','yakoupanel')
    consume=UnixServer(DIR/'consume.sock','consume','www-data')
    print('YakouGPS SSO broker ready (Unix sockets only)',flush=True)
    thread=threading.Thread(target=issue.serve_forever,daemon=True)
    thread.start()
    try:consume.serve_forever()
    finally:issue.shutdown();issue.server_close();consume.server_close()

def check_admin():
    jar=http.cookiejar.CookieJar()
    opener=new_opener(jar)
    try:
        admin=read_admin()
        account=call(opener,'/api/session','POST',{'email':admin['email'],'password':admin['password']})
        if not isinstance(account,dict) or account.get('administrator') is not True or account.get('disabled') is not False or type(account.get('id')) is not int:
            raise Rejected('administrator policy')
        session_cookie(jar)
        identity=call(opener,'/api/session')
        if not isinstance(identity,dict) or identity.get('id')!=account['id'] or identity.get('administrator') is not True or identity.get('disabled') is not False:
            raise Rejected('administrator session identity could not be verified')
        print('Traccar administrator session verified.',flush=True)
        state=call(opener,'/api/server')
        if not isinstance(state,dict) or state.get('registration') is not False or state.get('version') != '6.18.1':
            raise Rejected('GPS registration/version policy')
        print('Traccar server API verified: 6.18.1, public registration closed.',flush=True)
        users=call(opener,'/api/users')
        if not isinstance(users,list):
            raise Rejected('GPS user list not available')
        print('Traccar user API verified. No administrator password changed.',flush=True)
    finally:
        try:call(opener,'/api/session','DELETE')
        except Exception:pass

if __name__=='__main__':
    import sys
    if sys.argv[1:] == ['--check-admin']:
        try:check_admin()
        except Exception as e:
            print('Traccar SSO preflight rejected:',str(e) if isinstance(e,Rejected) else type(e).__name__,file=sys.stderr)
            sys.exit(1)
    elif len(sys.argv)==1:main()
    else:sys.exit('Invalid arguments')


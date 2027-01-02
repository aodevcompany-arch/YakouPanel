#!/usr/bin/env python3
"""Fixed-function local GPS provisioning worker. No HTTP listener or shell input."""
import fcntl, http.cookiejar, json, os, re, secrets, subprocess, sys, urllib.request, urllib.parse
from pathlib import Path
BASE='http://127.0.0.1:19083'
ROOT=Path('/opt/yakou-apps/traccar')
DB='yakoupanel_panel'

def db(q):
    return subprocess.check_output(['mariadb','--no-defaults','--protocol=socket','-uroot','--batch','--skip-column-names','--raw',DB,'-e',q],text=True,timeout=20).rstrip('\n')

def ident(s):
    if not re.fullmatch(r'[0-7][0-9A-HJKMNP-TV-Z]{25}',s): raise ValueError('Invalid hosting ID')
    return "'"+s+"'"

def request(opener,path,method='GET',data=None,form=False):
    payload=None if data is None else (urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode())
    req=urllib.request.Request(BASE+path,data=payload,method=method,headers={'Content-Type':'application/x-www-form-urlencoded' if form else 'application/json','Accept':'application/json','Origin':BASE})
    with opener.open(req,timeout=20) as r:
        raw=r.read(); return json.loads(raw) if raw else None

def login():
    if ROOT.is_symlink() or ROOT.stat().st_uid!=0 or ROOT.stat().st_mode&0o077: raise ValueError('Unsafe GPS data directory')
    p=ROOT/'initial-admin.json'
    if p.is_symlink() or p.stat().st_uid!=0 or p.stat().st_mode&0o077: raise ValueError('Unsafe administrator credentials')
    c=json.loads(p.read_text())
    o=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    a=request(o,'/api/session','POST',{'email':c['email'],'password':c['password']},True)
    if not a or a.get('administrator') is not True or a.get('disabled'): raise ValueError('GPS admin authentication failed')
    if request(o,'/api/server').get('registration') is not False: raise ValueError('GPS public registration must be closed')
    return o

def valid_email(s): return len(s)<=255 and bool(re.fullmatch(r'[A-Za-z0-9.!#$%&*+/=?^_`{|}~\-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',s))

def payload(email,password,limit):
    if not valid_email(email) or type(limit) is not int or not 1<=limit<=500: raise ValueError('Invalid account policy')
    return {'name':email,'email':email,'password':password,'administrator':False,'disabled':True,'readonly':False,'deviceLimit':limit,'userLimit':0,'fixedEmail':True,'limitCommands':True,'attributes':{}}

def check_created(a,email,limit,disabled=True):
    return isinstance(a,dict) and type(a.get('id')) is int and a['id']>0 and a.get('email')==email and a.get('administrator') is False and a.get('disabled') is disabled and a.get('userLimit')==0 and a.get('deviceLimit')==limit and a.get('fixedEmail') is True

def decrypt_password(uid,cipher):
    ident(uid)
    key=ROOT/'tenant-password-key.pem'
    if key.is_symlink() or key.stat().st_uid!=os.geteuid() or key.stat().st_mode&0o077: raise ValueError('Unsafe password key')
    if len(cipher)!=256: raise ValueError('Invalid encrypted password')
    label=('yakou-gps:'+uid).encode().hex()
    result=subprocess.run(['openssl','pkeyutl','-decrypt','-inkey',str(key),'-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256','-pkeyopt','rsa_mgf1_md:sha256','-pkeyopt','rsa_oaep_label:'+label],input=cipher,capture_output=True,check=True,timeout=10)
    pw=result.stdout.decode('ascii')
    if not re.fullmatch(r'[!-~]{12,64}',pw): raise ValueError('Invalid selected password')
    return pw

def provision(o,uid,email,limit,cipher=None,has_cipher=False):
    u=ident(uid)
    if not valid_email(email) or not 1<=limit<=500: raise ValueError('Invalid queued account')
    # Compare-and-set; never retry ambiguous creates. The operator reconciles processing/failed rows.
    claim="g.status='processing'"; policy=" AND HEX(g.email)='"+email.encode().hex().upper()+"' AND g.device_limit="+str(limit)
    guard=policy
    if has_cipher and cipher is None: guard+=" AND g.password_cipher IS NULL"
    if cipher is not None:
        if len(cipher)!=256: raise ValueError('Invalid encrypted password')
        claim+=",g.password_cipher=NULL"
        guard+=" AND HEX(g.password_cipher)='"+cipher.hex().upper()+"'"
    n=db("UPDATE yakou_gps_accounts g JOIN users u ON u.id=g.user_id SET "+claim+" WHERE g.user_id="+u+" AND g.status='queued' AND u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email"+guard+"; SELECT ROW_COUNT();")
    if n!='1': return
    account=None
    try:
        if any(str(x.get('email','')).casefold()==email.casefold() for x in request(o,'/api/users')): raise ValueError('Existing GPS email; no automatic linking')
        folder=ROOT/'tenant-credentials'; folder.mkdir(mode=0o700,exist_ok=True)
        if folder.is_symlink() or folder.stat().st_uid!=os.geteuid() or folder.stat().st_mode&0o077: raise ValueError('Unsafe credential directory')
        path=folder/(uid+'.json')
        if os.path.lexists(path): raise ValueError('Existing credential requires review')
        if cipher is not None:
            pw=decrypt_password(uid,cipher)
        else:
            pw=secrets.token_urlsafe(32)+'Aa1!'
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'w') as f: json.dump({'email':email,'password':pw},f);f.write('\n');f.flush();os.fsync(f.fileno())
        account=request(o,'/api/users','POST',payload(email,pw,limit))
        if not check_created(account,email,limit): raise ValueError('GPS API result does not match required policy')
        gps=account['id']
        n=db(f"UPDATE yakou_gps_accounts g JOIN users u ON u.id=g.user_id SET g.gps_id={gps} WHERE g.user_id={u} AND g.status='processing' AND u.is_admin=0 AND u.suspended=0 AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email{policy}; SELECT ROW_COUNT();")
        if n!='1': raise ValueError('GPS mapping not committed; account remains disabled')
        # Activate only after persisted identity binding. Never submit password on update.
        enabled=dict(account,disabled=False)
        for k in ('password','hashedPassword','salt','token'): enabled.pop(k,None)
        if not check_created(request(o,f'/api/users/{gps}','PUT',enabled),email,limit,False): raise ValueError('GPS activation not verified')
        n=db(f"UPDATE yakou_gps_accounts g JOIN users u ON u.id=g.user_id SET g.status='active' WHERE g.user_id={u} AND g.status='processing' AND g.gps_id={gps} AND u.is_admin=0 AND u.suspended=0 AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email{policy}; SELECT ROW_COUNT();")
        if n!='1': raise ValueError('GPS activation not committed')
        print('Provisioned hosting ID',uid,flush=True)
    except Exception as e:
        # Best-effort fail-closed after a confirmed creation. Never modify a pre-existing user.
        if isinstance(account,dict) and type(account.get('id')) is int and account['id']>0 and account.get('email')==email and account.get('administrator') is False:
            try:
                disabled=dict(account,disabled=True)
                for k in ('password','hashedPassword','salt','token'): disabled.pop(k,None)
                request(o,f"/api/users/{account['id']}",'PUT',disabled)
            except Exception: print('URGENT: verify disabled GPS account manually:',uid,file=sys.stderr)
        db("UPDATE yakou_gps_accounts SET status='failed' WHERE user_id="+u+" AND status='processing'")
        print('Provisioning requires operator reconciliation:',uid,type(e).__name__,file=sys.stderr,flush=True)

def revoke(o,uid,email,gps):
    u=ident(uid)
    users=request(o,'/api/users'); a=next((x for x in users if x.get('id')==gps),None)
    if a is None: raise ValueError('Mapped GPS account missing')
    if a.get('email')!=email or a.get('administrator') is not False or a.get('userLimit')!=0: raise ValueError('Mapped GPS account drift; manual review')
    if not a.get('disabled'):
        a['disabled']=True
        for key in ('password','hashedPassword','salt','token'): a.pop(key,None)
        updated=request(o,f'/api/users/{gps}','PUT',a)
        if not updated or updated.get('disabled') is not True: raise ValueError('Disable not verified')
    db("UPDATE yakou_gps_accounts SET status='revoked' WHERE user_id="+u+" AND status IN ('active','revoking','reactivating','restore_failed')")
    print('Disabled GPS for hosting ID',uid,flush=True)

def reactivate(o,uid,email,limit,gps):
    """Restore access only to the persisted ordinary tenant, with no new user/password."""
    u=ident(uid)
    if not valid_email(email) or type(limit) is not int or not 1<=limit<=500 or type(gps) is not int or gps<=0:
        raise ValueError('Invalid reactivation identity or quota')
    bound=f"g.user_id={u} AND g.status='reactivating' AND g.gps_id={gps} AND g.device_limit={limit} AND HEX(g.email)='{email.encode().hex().upper()}'"
    eligible=bound+" AND u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email"
    joined="yakou_gps_accounts g JOIN users u ON u.id=g.user_id"
    verified=None
    try:
        if db("SELECT COUNT(*) FROM "+joined+" WHERE "+eligible)!='1':
            return
        found=[x for x in request(o,'/api/users') if x.get('id')==gps]
        if len(found)!=1: raise ValueError('Mapped GPS account missing or ambiguous')
        a=found[0]
        disabled=a.get('disabled')
        if type(disabled) is not bool or not check_created(a,email,limit,disabled) or a.get('limitCommands') is not True:
            raise ValueError('Mapped GPS account policy drift; manual review')
        verified=a
        if db("SELECT COUNT(*) FROM "+joined+" WHERE "+eligible)!='1':
            raise ValueError('Hosting owner no longer eligible')
        if disabled:
            enable=dict(a,disabled=False)
            for key in ('password','hashedPassword','salt','token'): enable.pop(key,None)
            updated=request(o,f'/api/users/{gps}','PUT',enable)
            if not check_created(updated,email,limit,False) or updated.get('limitCommands') is not True:
                raise ValueError('GPS reactivation not verified')
        # An interrupted worker may already have enabled the exact mapped
        # account. Finish the same compare-and-set, never create a duplicate.
        n=db("UPDATE "+joined+" SET g.status='active' WHERE "+eligible+"; SELECT ROW_COUNT();")
        if n!='1': raise ValueError('Reactivation not committed')
        print('Reactivated existing GPS account for hosting ID',uid,flush=True)
    except Exception as e:
        # If a PUT could have succeeded, fail closed on this known identity.
        if verified is not None:
            try:
                rollback=dict(verified,disabled=True)
                for key in ('password','hashedPassword','salt','token'): rollback.pop(key,None)
                result=request(o,f'/api/users/{gps}','PUT',rollback)
                if not check_created(result,email,limit,True): raise ValueError('Disable not verified')
            except Exception: print('URGENT: verify disabled GPS account manually:',uid,file=sys.stderr,flush=True)
        db("UPDATE yakou_gps_accounts g SET g.status='restore_failed' WHERE "+bound.replace("g.status='reactivating'", "g.status IN ('reactivating','active')",1))
        print('GPS reactivation needs operator reconciliation:',uid,type(e).__name__,file=sys.stderr,flush=True)

def rows(q): return [line.split('\t') for line in db(q).splitlines() if line]

def process_pending(o,row):
    uid,em,lim,*extra=row
    u=ident(uid)
    try:
        email=bytes.fromhex(em).decode()
        limit=int(lim)
        if not valid_email(email) or not 1<=limit<=500:
            raise ValueError('Invalid account policy')
    except (ValueError,UnicodeError):
        # No GPS user has been created. Return only this unmapped queued row
        # to explicit administrator approval; leave active/mapped rows untouched.
        if re.fullmatch(r'[0-9A-Fa-f]*',em) and re.fullmatch(r'-?[0-9]+',lim):
            db(f"UPDATE yakou_gps_accounts SET status='pending' WHERE user_id={u} AND status='queued' AND gps_id IS NULL AND HEX(email)=UPPER('{em}') AND device_limit={int(lim)}")
        print('GPS request requires valid contact email and quota:',uid,file=sys.stderr,flush=True)
        return
    if extra and extra[0]:
        provision(o,uid,email,limit,bytes.fromhex(extra[0]),True)
    elif extra:
        provision(o,uid,email,limit,has_cipher=True)
    else:
        provision(o,uid,email,limit)

def main():
    if os.geteuid()!=0: raise ValueError('Root-only worker')
    os.umask(0o077)
    with open('/run/lock/yakou-gps-tenant.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        # Contact changes invalidate only an unstarted request; re-approval is required.
        db("UPDATE yakou_gps_accounts g JOIN users u ON u.id=g.user_id SET g.status='pending' WHERE g.status='queued' AND g.gps_id IS NULL AND BINARY g.email<>BINARY u.email")
        # A stale processing row is intentionally not retried automatically.
        has_cipher=db("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='yakou_gps_accounts' AND COLUMN_NAME='password_cipher'")=='1'
        extra=",COALESCE(HEX(g.password_cipher),'')" if has_cipher else ""
        pending=rows("SELECT g.user_id,HEX(g.email),g.device_limit"+extra+" FROM yakou_gps_accounts g JOIN users u ON u.id=g.user_id WHERE g.status='queued' AND u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email ORDER BY g.created_at LIMIT 20")
        invalid=rows("SELECT g.user_id,HEX(g.email),g.gps_id FROM yakou_gps_accounts g LEFT JOIN users u ON u.id=g.user_id WHERE g.status='revoking' OR (g.status IN ('active','reactivating','restore_failed') AND (u.id IS NULL OR u.suspended=1 OR u.is_admin=1 OR u.username IS NULL OR u.linux_uid IS NULL OR BINARY u.email<>BINARY g.email)) LIMIT 100")
        restores=rows("SELECT g.user_id,HEX(g.email),g.device_limit,g.gps_id FROM yakou_gps_accounts g JOIN users u ON u.id=g.user_id WHERE g.status='reactivating' AND g.gps_id IS NOT NULL AND u.is_admin=0 AND u.suspended=0 AND u.username IS NOT NULL AND u.linux_uid IS NOT NULL AND BINARY g.email=BINARY u.email ORDER BY g.updated_at LIMIT 20")
        if not pending and not invalid and not restores: return
        o=login()
        try:
            for uid,em,gps in invalid:
                try: revoke(o,uid,bytes.fromhex(em).decode(),int(gps))
                except Exception as e: print('Revocation needs review:',uid,type(e).__name__,file=sys.stderr)
            for uid,em,lim,gps in restores:
                try: reactivate(o,uid,bytes.fromhex(em).decode(),int(lim),int(gps))
                except Exception as e: print('GPS reactivation requires review:',uid,type(e).__name__,file=sys.stderr,flush=True)
            for row in pending:
                try:
                    process_pending(o,row)
                except Exception as e:
                    print('GPS request requires review:',type(e).__name__,file=sys.stderr,flush=True)
        finally:
            try: request(o,'/api/session','DELETE',form=True)
            except Exception: pass
if __name__=='__main__':
    try: main()
    except Exception as e: sys.exit('GPS worker stopped: '+type(e).__name__)

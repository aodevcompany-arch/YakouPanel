"""Original YakouGPS persistence and tenant authorization. Development SQLite/WAL store."""
import base64, hashlib, hmac, json, math, secrets, sqlite3, time, uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY,name TEXT NOT NULL,quota INTEGER NOT NULL CHECK(quota>=1),active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL REFERENCES tenants(id),email TEXT NOT NULL UNIQUE,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('owner','member')),active INTEGER NOT NULL DEFAULT 1,panel_subject TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),csrf TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sso_nonces(nonce TEXT PRIMARY KEY,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL REFERENCES tenants(id),name TEXT NOT NULL,protocol TEXT NOT NULL CHECK(protocol IN ('http','teltonika8')),imei TEXT UNIQUE,source_cidr TEXT,token_digest TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1,speed_limit REAL NOT NULL DEFAULT 100,created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS devices_tenant ON devices(tenant_id);
CREATE TABLE IF NOT EXISTS positions(id INTEGER PRIMARY KEY AUTOINCREMENT,device_id TEXT NOT NULL REFERENCES devices(id),event_key TEXT NOT NULL,ts INTEGER NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,speed REAL NOT NULL,heading REAL NOT NULL,valid INTEGER NOT NULL,received INTEGER NOT NULL,UNIQUE(device_id,event_key));
CREATE INDEX IF NOT EXISTS position_history ON positions(device_id,ts DESC,id DESC);
CREATE TABLE IF NOT EXISTS latest(device_id TEXT PRIMARY KEY REFERENCES devices(id),position_id INTEGER NOT NULL REFERENCES positions(id),ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS geofences(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL REFERENCES tenants(id),name TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,radius_m REAL NOT NULL);
CREATE TABLE IF NOT EXISTS fence_state(device_id TEXT NOT NULL REFERENCES devices(id),fence_id TEXT NOT NULL REFERENCES geofences(id),inside INTEGER NOT NULL,PRIMARY KEY(device_id,fence_id));
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT,device_id TEXT NOT NULL REFERENCES devices(id),position_id INTEGER NOT NULL REFERENCES positions(id),kind TEXT NOT NULL,detail TEXT NOT NULL,ts INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS alerts_device ON alerts(device_id,ts DESC);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant_id TEXT NOT NULL REFERENCES tenants(id),actor TEXT NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL,ts INTEGER NOT NULL);
"""

class Problem(Exception):
    def __init__(self,code,message):
        super().__init__(message);self.code=code;self.message=message

def now():return int(time.time())
def uid():return uuid.uuid4().hex
def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def password_hash(value):
    if not 12<=len(value)<=128:raise Problem(422,"Password must contain 12–128 characters")
    salt=secrets.token_bytes(16)
    key=hashlib.scrypt(value.encode(),salt=salt,n=16384,r=8,p=1)
    return salt.hex()+":"+key.hex()
def password_ok(value,encoded):
    if not 1<=len(value)<=128:return False
    try:
        salt,key=encoded.split(":")
        actual=hashlib.scrypt(value.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1)
        return hmac.compare_digest(actual,bytes.fromhex(key))
    except (ValueError,TypeError):return False
def distance(lat1,lon1,lat2,lon2):
    a=math.sin(math.radians(lat2-lat1)/2)**2+math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(math.radians(lon2-lon1)/2)**2
    return 6371000*2*math.asin(math.sqrt(min(1,max(0,a))))

class Store:
    def __init__(self,path):
        self.path=str(path)
        with self.db() as c:
            c.execute("PRAGMA journal_mode=WAL");c.executescript(SCHEMA)
    @contextmanager
    def db(self,write=False):
        c=sqlite3.connect(self.path,timeout=10,isolation_level=None);c.row_factory=sqlite3.Row
        try:
            c.execute("PRAGMA foreign_keys=ON");c.execute("PRAGMA busy_timeout=10000")
            if write:c.execute("BEGIN IMMEDIATE")
            yield c
            if write:c.commit()
        except BaseException:
            if write:c.rollback()
            raise
        finally:c.close()
    @staticmethod
    def audit(c,t,actor,action,target):
        c.execute("INSERT INTO audit(tenant_id,actor,action,target,ts) VALUES(?,?,?,?,?)",(t,actor,action,target,now()))
    def create_tenant(self,name,email,password,quota,panel_subject=None):
        if not name.strip() or not 1<=quota<=10000 or "@" not in email:raise Problem(422,"Invalid tenant details")
        t,u=uid(),uid();hashed=password_hash(password)
        with self.db(True) as c:
            try:
                c.execute("INSERT INTO tenants(id,name,quota) VALUES(?,?,?)",(t,name.strip(),quota))
                c.execute("INSERT INTO users(id,tenant_id,email,password_hash,role,panel_subject) VALUES(?,?,?,?,?,?)",(u,t,email.strip().lower(),hashed,"owner",panel_subject))
            except sqlite3.IntegrityError:raise Problem(409,"Email or panel subject already enrolled")
            self.audit(c,t,u,"tenant.created",t)
        return t
    def login(self,email,password):
        with self.db() as c:
            user=c.execute("SELECT u.*,t.active AS tenant_active FROM users u JOIN tenants t ON t.id=u.tenant_id WHERE u.email=?",(email.strip().lower(),)).fetchone()
        # Dummy scrypt avoids a cheap account enumeration path.
        dummy="00"*16+":"+"00"*32
        ok=password_ok(password,user["password_hash"] if user else dummy)
        if not user or not ok or not user["active"] or not user["tenant_active"]:raise Problem(401,"Invalid credentials")
        with self.db(True) as c:return self.new_session(c,user["id"])
    def new_session(self,c,user):
        token,csrf=secrets.token_urlsafe(32),secrets.token_urlsafe(24)
        c.execute("DELETE FROM sessions WHERE expires<=?",(now(),))
        c.execute("INSERT INTO sessions VALUES(?,?,?,?)",(digest(token),user,csrf,now()+43200))
        return token,csrf
    def session(self,token):
        if not token or len(token)>200:raise Problem(401,"Authentication required")
        with self.db() as c:
            row=c.execute("""SELECT u.id,u.tenant_id,u.email,u.role,t.name AS tenant,t.quota,s.csrf
             FROM sessions s JOIN users u ON u.id=s.user_id JOIN tenants t ON t.id=u.tenant_id
             WHERE s.digest=? AND s.expires>? AND u.active=1 AND t.active=1""",(digest(token),now())).fetchone()
        if not row:raise Problem(401,"Authentication required")
        return dict(row)
    def logout(self,token):
        with self.db(True) as c:c.execute("DELETE FROM sessions WHERE digest=?",(digest(token),))
    def consume_ticket(self,ticket,key):
        # Compact HMAC-SHA256 ticket; panel issuer must be configured separately.
        if not key or len(key)<32 or len(ticket)>4096:raise Problem(401,"SSO unavailable")
        try:
            encoded,sig=ticket.split(".")
            expected=hmac.new(key,encoded.encode(),hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected,sig):raise ValueError()
            p=json.loads(base64.urlsafe_b64decode(encoded+"="*(-len(encoded)%4)))
            if set(p)!={"aud","iss","sub","iat","exp","nonce"} or p["aud"]!="yakougps" or p["iss"]!="yakoupanel":raise ValueError()
            if type(p["iat"]) is not int or type(p["exp"]) is not int or not now()-90<=p["iat"]<=now()+5 or not now()<p["exp"]<=p["iat"]+90:raise ValueError()
            if not isinstance(p["nonce"],str) or not 24<=len(p["nonce"])<=128 or not isinstance(p["sub"],str) or not 1<=len(p["sub"])<=128:raise ValueError()
        except (ValueError,TypeError,KeyError,UnicodeError):raise Problem(401,"Invalid or expired SSO ticket")
        with self.db(True) as c:
            u=c.execute("SELECT u.id FROM users u JOIN tenants t ON u.tenant_id=t.id WHERE u.panel_subject=? AND u.active=1 AND t.active=1",(p["sub"],)).fetchone()
            if not u:raise Problem(401,"Account not enrolled")
            c.execute("DELETE FROM sso_nonces WHERE expires<=?",(now(),))
            try:c.execute("INSERT INTO sso_nonces VALUES(?,?)",(p["nonce"],p["exp"]))
            except sqlite3.IntegrityError:raise Problem(401,"SSO ticket already used")
            return self.new_session(c,u["id"])
    def create_device(self,tenant,actor,data):
        key=secrets.token_urlsafe(32);d=uid()
        with self.db(True) as c:
            q=c.execute("SELECT quota,active FROM tenants WHERE id=?",(tenant,)).fetchone()
            if not q or not q["active"]:raise Problem(403,"Tenant suspended")
            used=c.execute("SELECT COUNT(*) FROM devices WHERE tenant_id=? AND active=1",(tenant,)).fetchone()[0]
            if used>=q["quota"]:raise Problem(409,"Device quota reached")
            try:c.execute("INSERT INTO devices(id,tenant_id,name,protocol,imei,source_cidr,token_digest,speed_limit,created) VALUES(?,?,?,?,?,?,?,?,?)",(d,tenant,data["name"],data["protocol"],data.get("imei"),data.get("source_cidr"),digest(key),data["speed_limit"],now()))
            except sqlite3.IntegrityError:raise Problem(409,"Device identifier already enrolled")
            self.audit(c,tenant,actor,"device.created",d)
        return {"id":d,"token":key if data["protocol"]=="http" else None}
    def rotate(self,tenant,actor,d):
        key=secrets.token_urlsafe(32)
        with self.db(True) as c:
            rows=c.execute("UPDATE devices SET token_digest=? WHERE id=? AND tenant_id=? AND active=1 AND protocol='http'",(digest(key),d,tenant)).rowcount
            if not rows:raise Problem(404,"Device not found")
            self.audit(c,tenant,actor,"device.token_rotated",d)
        return key
    def revoke(self,tenant,actor,d):
        with self.db(True) as c:
            if not c.execute("UPDATE devices SET active=0 WHERE id=? AND tenant_id=? AND active=1",(d,tenant)).rowcount:raise Problem(404,"Device not found")
            self.audit(c,tenant,actor,"device.revoked",d)
    def devices(self,t):
        with self.db() as c:
            return [dict(r) for r in c.execute("""SELECT d.id,d.name,d.protocol,d.imei,d.active,d.speed_limit,p.ts,p.lat,p.lon,p.speed,p.heading,p.received
             FROM devices d LEFT JOIN latest l ON l.device_id=d.id LEFT JOIN positions p ON p.id=l.position_id
             WHERE d.tenant_id=? ORDER BY d.name,d.id""",(t,))]
    def owned(self,c,t,d):
        if not c.execute("SELECT 1 FROM devices WHERE tenant_id=? AND id=?",(t,d)).fetchone():raise Problem(404,"Device not found")
    def history(self,t,d,start,end,limit):
        with self.db() as c:
            self.owned(c,t,d)
            return [dict(r) for r in c.execute("SELECT ts,lat,lon,speed,heading,valid,received FROM positions WHERE device_id=? AND ts BETWEEN ? AND ? ORDER BY ts DESC,id DESC LIMIT ?",(d,start,end,limit))]
    def fences(self,t):
        with self.db() as c:return [dict(r) for r in c.execute("SELECT id,name,lat,lon,radius_m FROM geofences WHERE tenant_id=? ORDER BY name",(t,))]
    def create_fence(self,t,actor,data):
        f=uid()
        with self.db(True) as c:
            if c.execute("SELECT COUNT(*) FROM geofences WHERE tenant_id=?",(t,)).fetchone()[0]>=100:raise Problem(409,"Geofence limit reached")
            c.execute("INSERT INTO geofences VALUES(?,?,?,?,?,?)",(f,t,data["name"],data["lat"],data["lon"],data["radius_m"]))
            self.audit(c,t,actor,"geofence.created",f)
        return f
    def alerts(self,t,limit):
        with self.db() as c:return [dict(r) for r in c.execute("SELECT a.id,a.kind,a.detail,a.ts,d.name AS device,d.id AS device_id FROM alerts a JOIN devices d ON d.id=a.device_id WHERE d.tenant_id=? ORDER BY a.ts DESC,a.id DESC LIMIT ?",(t,limit))]
    def tcp_device(self,imei,peer):
        import ipaddress
        with self.db() as c:
            d=c.execute("SELECT d.id,d.source_cidr FROM devices d JOIN tenants t ON t.id=d.tenant_id WHERE d.imei=? AND d.protocol='teltonika8' AND d.active=1 AND t.active=1",(imei,)).fetchone()
        if not d or not d["source_cidr"] or ipaddress.ip_address(peer) not in ipaddress.ip_network(d["source_cidr"]):return None
        return d["id"]
    def ingest(self,d,records,token=None,tcp_imei=None,tcp_peer=None):
        import ipaddress
        accepted=0;inserted=0
        with self.db(True) as c:
            dev=c.execute("SELECT d.*,t.active AS tenant_active FROM devices d JOIN tenants t ON t.id=d.tenant_id WHERE d.id=?",(d,)).fetchone()
            if not dev or not dev["active"] or not dev["tenant_active"]:raise Problem(401,"Device not authorized")
            if token is not None:
                if dev["protocol"]!="http" or not hmac.compare_digest(dev["token_digest"],digest(token)):raise Problem(401,"Device not authorized")
            elif dev["protocol"]!="teltonika8" or dev["imei"]!=tcp_imei or not tcp_peer or ipaddress.ip_address(tcp_peer) not in ipaddress.ip_network(dev["source_cidr"]):
                raise Problem(401,"Device not authorized")
            # Atomic batch, chronological order for events; replays return accepted count.
            for row in sorted(records,key=lambda a:a["ts"]):
                accepted+=1
                cur=c.execute("INSERT OR IGNORE INTO positions(device_id,event_key,ts,lat,lon,speed,heading,valid,received) VALUES(?,?,?,?,?,?,?,?,?)",
                    (d,row["event_id"],row["ts"],row["lat"],row["lon"],row["speed"],row["heading"],int(row["valid"]),now()))
                if cur.rowcount==0:
                    prev=c.execute("SELECT ts,lat,lon,speed,heading,valid FROM positions WHERE device_id=? AND event_key=?",(d,row["event_id"])).fetchone()
                    if tuple(prev)!=(row["ts"],row["lat"],row["lon"],row["speed"],row["heading"],int(row["valid"])):
                        raise Problem(409,"Event ID already used with different data")
                    continue
                inserted+=1;pid=cur.lastrowid
                last=c.execute("SELECT l.ts,p.speed FROM latest l JOIN positions p ON p.id=l.position_id WHERE l.device_id=?",(d,)).fetchone()
                if not row["valid"] or (last and row["ts"]<=last["ts"]):continue
                c.execute("INSERT INTO latest VALUES(?,?,?) ON CONFLICT(device_id) DO UPDATE SET position_id=excluded.position_id,ts=excluded.ts",(d,pid,row["ts"]))
                def alert(kind,detail):
                    c.execute("INSERT INTO alerts(device_id,position_id,kind,detail,ts) VALUES(?,?,?,?,?)",(d,pid,kind,detail,row["ts"]))
                if row["speed"]>dev["speed_limit"] and (not last or last["speed"]<=dev["speed_limit"]):
                    alert("speed",f'{row["speed"]:.1f} km/h exceeds {dev["speed_limit"]:.1f} km/h')
                for f in c.execute("SELECT * FROM geofences WHERE tenant_id=?",(dev["tenant_id"],)).fetchall():
                    inside=int(distance(row["lat"],row["lon"],f["lat"],f["lon"])<=f["radius_m"])
                    prev=c.execute("SELECT inside FROM fence_state WHERE device_id=? AND fence_id=?",(d,f["id"])).fetchone()
                    if prev and prev["inside"]!=inside:alert("enter" if inside else "exit",f["name"])
                    c.execute("INSERT INTO fence_state VALUES(?,?,?) ON CONFLICT(device_id,fence_id) DO UPDATE SET inside=excluded.inside",(d,f["id"],inside))
        return {"accepted":accepted,"inserted":inserted}

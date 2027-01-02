"""YakouGPS Next development API and original UI. Start through an HTTPS reverse proxy."""
import csv, io, os, ipaddress, hmac, time, threading
from collections import deque
from pathlib import Path
from typing import Literal, Annotated
from fastapi import FastAPI, Request, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, FileResponse, Response, RedirectResponse
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from store import Store, Problem

class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True,allow_inf_nan=False)
class Login(Strict):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=False)
    email: str=Field(min_length=3,max_length=254)
    password: str=Field(min_length=1,max_length=128)
class Device(Strict):
    name: str=Field(min_length=1,max_length=100)
    protocol: Literal["http","teltonika8"]="http"
    imei: str|None=Field(default=None,pattern=r"^[0-9]{15}$")
    source_cidr: str|None=Field(default=None,max_length=60)
    speed_limit: float=Field(default=100,gt=0,le=500)
    @model_validator(mode="after")
    def validate_protocol(self):
        if self.protocol=="teltonika8":
            if not self.imei or not self.source_cidr:raise ValueError("Teltonika requires IMEI and restricted source CIDR")
            try:net=ipaddress.ip_network(self.source_cidr,strict=True)
            except ValueError:raise ValueError("Invalid source CIDR")
            if net.prefixlen==0:raise ValueError("Unrestricted source CIDR forbidden")
            self.source_cidr=str(net)
        elif self.imei or self.source_cidr:raise ValueError("HTTP uses a dedicated device token")
        return self
class Position(Strict):
    event_id: str=Field(min_length=1,max_length=128)
    ts: int=Field(ge=946684800000)
    lat: float=Field(ge=-90,le=90)
    lon: float=Field(ge=-180,le=180)
    speed: float=Field(default=0,ge=0,le=1000)
    heading: float=Field(default=0,ge=0,lt=360)
    valid: bool=True
    @field_validator("ts")
    @classmethod
    def timestamp(cls,v):
        if v>int(time.time()*1000)+300000:raise ValueError("Timestamp is in the future")
        return v
class Fence(Strict):
    name: str=Field(min_length=1,max_length=100)
    lat: float=Field(ge=-90,le=90)
    lon: float=Field(ge=-180,le=180)
    radius_m: float=Field(ge=10,le=100000)
class Ticket(Strict):
    ticket: str=Field(min_length=60,max_length=4096)

def create_app(db,secure_cookie=True,sso_key=None):
    store=Store(db);api=FastAPI(title="YakouGPS Next",version="0.1.0-development",docs_url=None,redoc_url=None,openapi_url=None)
    api.state.store=store
    hits={};gate=threading.Lock()
    def slow(key):
        # Single-process development throttle. Production requires proxy/distributed limits.
        at=time.monotonic()
        with gate:
            if len(hits)>4096:
                for k in list(hits):
                    if not hits[k] or hits[k][-1]<at-300:del hits[k]
            if len(hits)>4096 and key not in hits:raise Problem(429,"Too many login attempts")
            q=hits.setdefault(key,deque())
            while q and q[0]<at-300:q.popleft()
            if len(q)>=10:raise Problem(429,"Too many login attempts")
            q.append(at)
    @api.middleware("http")
    async def headers(request,call_next):
        if request.method in ("POST","PUT","PATCH","DELETE"):
            # Uvicorn/proxy should also set body limits; reject declared large requests here.
            n=request.headers.get("content-length","")
            if request.headers.get("transfer-encoding") or (n and (not n.isdigit() or int(n)>262144)):
                return JSONResponse({"error":"request too large or unsupported transfer encoding"},413)
            if request.url.path in ("/api/login","/api/devices","/api/geofences","/api/sso/consume","/sso/consume") or request.url.path.startswith("/api/ingest/"):
                if not n:return JSONResponse({"error":"content-length required"},411)
        result=await call_next(request)
        result.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            "Permissions-Policy":"geolocation=(), camera=(), microphone=()"})
        return result
    @api.exception_handler(Problem)
    def problem(request,exc):
        return JSONResponse({"error":exc.message},status_code=exc.code)
    # Prevent echoing secrets or device tokens in validation errors.
    from fastapi.exceptions import RequestValidationError
    @api.exception_handler(RequestValidationError)
    def invalid(request,exc):
        return JSONResponse({"error":"Invalid request fields","fields":[".".join(map(str,e["loc"])) for e in exc.errors()]},422)
    def auth(request:Request):
        return store.session(request.cookies.get("yakou_session",""))
    def change(request:Request,user=Depends(auth)):
        csrf=request.headers.get("x-csrf-token","")
        if not csrf or not hmac.compare_digest(csrf,user["csrf"]):raise Problem(403,"CSRF verification failed")
        if user["role"]!="owner":raise Problem(403,"Owner access required")
        return user
    def set_session(response,tokens):
        token,csrf=tokens
        response.set_cookie("yakou_session",token,max_age=43200,httponly=True,secure=secure_cookie,samesite="lax",path="/")
        response.set_cookie("yakou_csrf",csrf,max_age=43200,httponly=False,secure=secure_cookie,samesite="lax",path="/")
        return response
    @api.get("/")
    def home():return FileResponse(Path(__file__).with_name("static")/"index.html",media_type="text/html")
    @api.get("/ui.js")
    def script():return FileResponse(Path(__file__).with_name("static")/"ui.js",media_type="application/javascript")
    @api.get("/ui.css")
    def css():return FileResponse(Path(__file__).with_name("static")/"ui.css",media_type="text/css")
    @api.get("/health")
    def health():
        with store.db() as c:c.execute("SELECT 1").fetchone()
        return {"status":"ready","version":"0.1.0-development"}
    @api.post("/api/login")
    def login(payload:Login,request:Request):
        slow(request.client.host if request.client else "unknown")
        return set_session(JSONResponse({"authenticated":True}),store.login(payload.email,payload.password))
    @api.post("/api/logout")
    def logout(request:Request,user=Depends(auth)):
        if not hmac.compare_digest(request.headers.get("x-csrf-token",""),user["csrf"]):raise Problem(403,"CSRF verification failed")
        store.logout(request.cookies["yakou_session"]);r=JSONResponse({"authenticated":False})
        r.delete_cookie("yakou_session",path="/");r.delete_cookie("yakou_csrf",path="/");return r
    @api.post("/api/sso/consume")
    def sso(payload:Ticket):
        return set_session(JSONResponse({"authenticated":True}),store.consume_ticket(payload.ticket,sso_key))
    @api.post("/sso/consume")
    async def browser_sso(request:Request):
        # Standard signed, single-use form handoff; token never appears in a URL.
        from urllib.parse import parse_qs
        if request.headers.get("content-type","").split(";")[0]!="application/x-www-form-urlencoded":
            raise Problem(415,"Expected signed form handoff")
        raw=await request.body()
        if len(raw)>8192:raise Problem(413,"Ticket too large")
        try:
            values=parse_qs(raw.decode(),strict_parsing=True,max_num_fields=1)
            if set(values)!={"ticket"} or len(values["ticket"])!=1:raise ValueError()
        except (ValueError,UnicodeError):raise Problem(400,"Invalid handoff")
        return set_session(RedirectResponse("/",status_code=303),store.consume_ticket(values["ticket"][0],sso_key))
    @api.get("/api/me")
    def me(user=Depends(auth)):return {k:v for k,v in user.items() if k!="csrf"}
    @api.get("/api/devices")
    def devices(user=Depends(auth)):return store.devices(user["tenant_id"])
    @api.post("/api/devices",status_code=201)
    def add(payload:Device,user=Depends(change)):return store.create_device(user["tenant_id"],user["id"],payload.model_dump())
    @api.post("/api/devices/{d}/token")
    def rotate(d:str,user=Depends(change)):return {"token":store.rotate(user["tenant_id"],user["id"],d)}
    @api.post("/api/devices/{d}/revoke")
    def revoke(d:str,user=Depends(change)):
        store.revoke(user["tenant_id"],user["id"],d);return {"revoked":True}
    @api.post("/api/ingest/{d}")
    def ingest(d:str,request:Request,points:Annotated[list[Position],Field(min_length=1,max_length=100)]):
        authz=request.headers.get("authorization","")
        if not authz.startswith("Bearer ") or not 32<=len(authz[7:])<=128:raise Problem(401,"Device not authorized")
        return store.ingest(d,[p.model_dump() for p in points],token=authz[7:])
    @api.get("/api/devices/{d}/history")
    def history(d:str,start:int=0,end:int=2**63-1,limit:int=Query(500,ge=1,le=5000),user=Depends(auth)):
        if start>end:raise Problem(422,"Invalid date interval")
        return store.history(user["tenant_id"],d,start,end,limit)
    @api.get("/api/devices/{d}/history.csv")
    def export(d:str,start:int=0,end:int=2**63-1,user=Depends(auth)):
        if start>end:raise Problem(422,"Invalid date interval")
        rows=store.history(user["tenant_id"],d,start,end,10000);buf=io.StringIO()
        fields=["ts","lat","lon","speed","heading","valid","received"]
        writer=csv.DictWriter(buf,fieldnames=fields);writer.writeheader();writer.writerows(rows)
        return Response(buf.getvalue(),media_type="text/csv",headers={"Content-Disposition":'attachment; filename="positions.csv"'})
    @api.get("/api/geofences")
    def fences(user=Depends(auth)):return store.fences(user["tenant_id"])
    @api.post("/api/geofences",status_code=201)
    def fence(payload:Fence,user=Depends(change)):return {"id":store.create_fence(user["tenant_id"],user["id"],payload.model_dump())}
    @api.get("/api/alerts")
    def alerts(limit:int=Query(100,ge=1,le=1000),user=Depends(auth)):return store.alerts(user["tenant_id"],limit)
    return api

def from_env():
    os.umask(0o077)
    db=os.environ.get("YAKOU_GPS_DB")
    if not db:raise RuntimeError("Set YAKOU_GPS_DB to a private persistent database path")
    keypath=os.environ.get("YAKOU_GPS_SSO_KEY_FILE")
    key=None
    if keypath:
        kp=Path(keypath)
        if kp.is_symlink() or not kp.is_file() or kp.stat().st_mode & 0o007 or not 32<=kp.stat().st_size<=4096:
            raise RuntimeError("SSO key must be a private 32–4096 byte file")
        key=kp.read_bytes()
    return create_app(db,secure_cookie=os.environ.get("YAKOU_GPS_DEV_HTTP")!="1",sso_key=key)

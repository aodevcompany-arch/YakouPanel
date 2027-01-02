import base64, hashlib, hmac, json, secrets, struct, tempfile, time, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app import create_app
from teltonika import crc16, decode_frame, FrameError

class GPS(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.key=b"test-key-only-not-for-production-"+b"x"*32
        self.api=create_app(Path(self.temp.name)/"gps.db",sso_key=self.key)
        self.store=self.api.state.store
        self.store.create_tenant("Fleet A","a@example.test","Secret-A-12345",2,"panel-a")
        self.store.create_tenant("Fleet B","b@example.test","Secret-B-12345",1,"panel-b")
        self.a=TestClient(self.api,base_url="https://testserver")
        self.b=TestClient(self.api,base_url="https://testserver")
        self.login(self.a,"a@example.test","Secret-A-12345")
        self.login(self.b,"b@example.test","Secret-B-12345")
    def tearDown(self):
        self.a.close();self.b.close();self.temp.cleanup()
    def login(self,c,email,pw):
        self.assertEqual(c.post("/api/login",json={"email":email,"password":pw}).status_code,200)
    def post(self,c,path,body=None):
        return c.post(path,json=body,headers={"X-CSRF-Token":c.cookies["yakou_csrf"]})
    def enroll(self,c,name="Truck",**args):
        r=self.post(c,"/api/devices",{"name":name,**args});self.assertEqual(r.status_code,201,r.text);return r.json()
    def point(self,event="p1",**args):
        return {"event_id":event,"ts":int(time.time()*1000)-10000,"lat":33.57,"lon":-7.59,"speed":10,"heading":90,"valid":True,**args}
    def ingest(self,d,points,key=None):
        return self.a.post("/api/ingest/"+d["id"],json=points,headers={"Authorization":"Bearer "+(key or d["token"])})
    def test_real_ingest_history_and_tenant_isolation(self):
        d=self.enroll(self.a);original=self.point();self.assertEqual(self.ingest(d,[original]).json(),{"accepted":1,"inserted":1})
        self.assertEqual(self.a.get("/api/devices/"+d["id"]+"/history").json()[0]["lat"],33.57)
        self.assertEqual(self.b.get("/api/devices").json(),[])
        self.assertEqual(self.b.get("/api/devices/"+d["id"]+"/history").status_code,404)
        self.assertEqual(self.b.get("/api/devices/"+d["id"]+"/history.csv").status_code,404)
        self.assertEqual(self.post(self.b,"/api/devices/"+d["id"]+"/revoke").status_code,404)
        self.assertEqual(self.ingest(d,[original]).json()["inserted"],0)
        self.assertEqual(self.ingest(d,[{**original,"lat":30}]).status_code,409)
        self.assertEqual(self.ingest(d,[self.point("invalid",lat=200)]).status_code,422)
        self.assertEqual(self.ingest(d,[self.point("bad")],"x"*43).status_code,401)
    def test_quota_csrf_and_revocation(self):
        self.assertEqual(self.a.post("/api/devices",json={"name":"Bad"}).status_code,403)
        d=self.enroll(self.b)
        self.assertEqual(self.post(self.b,"/api/devices",{"name":"Second"}).status_code,409)
        new=self.post(self.b,"/api/devices/"+d["id"]+"/token").json()["token"]
        self.assertEqual(self.ingest(d,[self.point()]).status_code,401)
        self.assertEqual(self.ingest(d,[self.point()],new).status_code,200)
        self.assertEqual(self.post(self.b,"/api/devices/"+d["id"]+"/revoke").status_code,200)
        self.assertEqual(self.ingest(d,[self.point("p2")],new).status_code,401)
        self.enroll(self.b,"Replacement")
    def test_geofence_speed_and_delayed_location(self):
        d=self.enroll(self.a,speed_limit=50)
        self.assertEqual(self.post(self.a,"/api/geofences",{"name":"Depot","lat":33.57,"lon":-7.59,"radius_m":200}).status_code,201)
        t=int(time.time()*1000)-10000
        points=[self.point("first",ts=t,lat=33.58),self.point("enter",ts=t+1000,speed=80),self.point("exit",ts=t+2000,lat=33.58,speed=80)]
        self.assertEqual(self.ingest(d,points).status_code,200)
        types=[x["kind"] for x in self.a.get("/api/alerts").json()]
        self.assertCountEqual(types,["enter","exit","speed"])
        self.assertEqual(self.b.get("/api/alerts").json(),[])
        self.ingest(d,[self.point("late",ts=t-1000,lat=10)])
        self.assertEqual(self.a.get("/api/devices").json()[0]["lat"],33.58)
        self.assertIn("33.57",self.a.get("/api/devices/"+d["id"]+"/history.csv").text)
    def test_sso_single_use_and_unknown_subject(self):
        def mint(sub):
            payload={"iss":"yakoupanel","aud":"yakougps","sub":sub,"iat":int(time.time()),"exp":int(time.time())+45,"nonce":secrets.token_urlsafe(24)}
            enc=base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
            return enc+"."+hmac.new(self.key,enc.encode(),hashlib.sha256).hexdigest()
        c=TestClient(self.api,base_url="https://testserver")
        ticket=mint("panel-a")
        self.assertEqual(c.post("/api/sso/consume",json={"ticket":ticket}).status_code,200)
        self.assertEqual(c.get("/api/me").json()["email"],"a@example.test")
        self.assertEqual(c.post("/api/sso/consume",json={"ticket":ticket}).status_code,401)
        self.assertEqual(c.post("/api/sso/consume",json={"ticket":mint("missing")}).status_code,401)
        form=mint("panel-b")
        self.assertEqual(c.post("/sso/consume",data={"ticket":form},follow_redirects=False).status_code,303)
        self.assertEqual(c.get("/api/me").json()["email"],"b@example.test")
        c.close()
    def test_teltonika_packet_and_ip_binding(self):
        d=self.enroll(self.a,"Tracker",protocol="teltonika8",imei="123456789012345",source_cidr="10.2.0.0/24")
        stamp=int(time.time()*1000)-1000
        rec=struct.pack(">QBii h H B H",stamp,0,-75900000,335700000,25,180,8,36)+bytes([0,0,0,0,0,0])
        data=bytes([8,1])+rec+bytes([1]);frame=b"\0"*4+struct.pack(">I",len(data))+data+struct.pack(">I",crc16(data))
        decoded=decode_frame(frame);self.assertEqual(decoded[0]["lat"],33.57)
        self.assertEqual(self.store.tcp_device("123456789012345","10.2.0.5"),d["id"])
        self.assertIsNone(self.store.tcp_device("123456789012345","10.3.0.5"))
        self.assertEqual(self.store.ingest(d["id"],decoded,tcp_imei="123456789012345",tcp_peer="10.2.0.5")["inserted"],1)
        self.assertEqual(self.a.get("/api/devices/"+d["id"]+"/history").json()[0]["speed"],36)
        with self.assertRaises(FrameError):decode_frame(frame[:-1]+bytes([frame[-1]^1]))
        self.assertEqual(crc16(b"123456789"),0xbb3d)
    def test_unauthenticated(self):
        c=TestClient(self.api,base_url="https://testserver")
        self.assertEqual(c.get("/api/devices").status_code,401)
        self.assertEqual(c.get("/").status_code,200)
        c.close()

if __name__=="__main__":unittest.main(verbosity=2)

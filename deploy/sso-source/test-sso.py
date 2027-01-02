import io, types, http.client, importlib.util, json, pathlib, socket, socketserver, tempfile, threading, unittest, urllib.parse
from unittest.mock import patch
p=pathlib.Path(__file__).with_name('patched')/'gps-sso-broker.py'
if not p.exists(): p=pathlib.Path(__file__).with_name('gps-sso-broker.py')
spec=importlib.util.spec_from_file_location('broker',p)
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
UID='01ARZ3NDEKTSV4RRFFQ69G5FAV'
BIND=(12,'tenant@example.com',5)
def user(**kw):
    result={'id':12,'email':BIND[1],'administrator':False,'disabled':False,'userLimit':0,'deviceLimit':5,'fixedEmail':True,'limitCommands':True}
    result.update(kw);return result
class UnixClient(http.client.HTTPConnection):
    def __init__(self,path):
        super().__init__('localhost',timeout=5);self.path=path
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX);self.sock.settimeout(5);self.sock.connect(self.path)
class SSOTests(unittest.TestCase):
    def test_traccar_resource_media_types(self):
        # Reproduce the deployed 415 if the resource's declared media type
        # is wrong. Exercise every real broker call, not a mocked b.call().
        class StrictOpener:
            def __init__(self):self.calls=[]
            def open(self,req,timeout):
                path=urllib.parse.urlsplit(req.full_url).path
                content=req.get_header('Content-type')
                expected='application/x-www-form-urlencoded' if path.startswith('/api/session') else 'application/json'
                if content!=expected:
                    raise b.urllib.error.HTTPError(req.full_url,415,'Unsupported Media Type',{},None)
                self.calls.append((req.get_method(),path,content,req.data))
                class Response(io.BytesIO):status=200
                return Response(b'{}')
        opener=StrictOpener()
        b.call(opener,'/api/session','POST',{'email':'admin@example.com','password':'dummy'})
        b.call(opener,'/api/session')
        b.call(opener,'/api/server')
        b.call(opener,'/api/users')
        b.call(opener,'/api/session/12')
        b.call(opener,'/api/session')
        b.call(opener,'/api/session','DELETE')
        self.assertEqual(len(opener.calls),7)
        self.assertEqual(urllib.parse.parse_qs(opener.calls[0][3].decode())['password'],['dummy'])
        self.assertEqual(opener.calls[2][2],'application/json')
        self.assertEqual(opener.calls[3][2],'application/json')
        self.assertEqual(opener.calls[4][2],'application/x-www-form-urlencoded')
    def test_api_http_error_safe_diagnostic(self):
        class FailingOpener:
            def open(self,req,timeout):
                raise b.urllib.error.HTTPError(req.full_url,415,'error',{},io.BytesIO(b'private response'))
        with self.assertRaisesRegex(b.Rejected,r'^GET /api/server: HTTP 415$'):
            b.call(FailingOpener(),'/api/server')
    def test_admin_preflight_checks_all_media_routes(self):
        admin={'id':1,'administrator':True,'disabled':False}
        calls=[admin,admin,{'registration':False,'version':'6.18.1'},[admin],None]
        with patch.object(b,'read_admin',return_value={'email':'admin@example.com','password':'dummy'}),patch.object(b,'call',side_effect=calls) as api,patch.object(b,'session_cookie',return_value='adminCookie'):
            b.check_admin()
            self.assertEqual([x.args[1] for x in api.call_args_list],['/api/session','/api/session','/api/server','/api/users','/api/session'])
    def test_codes_single_use(self):
        c=b.Codes(); code=c.issue(UID,BIND)
        self.assertEqual(c.consume(code),(UID,BIND))
        with self.assertRaises(b.Rejected):c.consume(code)
    def test_expired_and_rate_limited(self):
        now=[0.0];c=b.Codes(lambda:now[0]);code=c.issue(UID,BIND)
        with self.assertRaises(b.Rejected):c.issue(UID,BIND)
        now[0]=46
        with self.assertRaises(b.Rejected):c.consume(code)
    def test_cookie_exact_tenant(self):
        calls=[{'administrator':True,'disabled':False},{'registration':False,'version':'6.18.1'},[user()],user(),user()]
        with patch.object(b,'mapping',return_value=BIND),patch.object(b,'read_admin',return_value={'email':'admin@example.com','password':'secret'}),patch.object(b,'call',side_effect=calls) as api,patch.object(b,'session_cookie',side_effect=['adminCookie','tenantCookie','tenantCookie']):
            self.assertEqual(b.browser_session(UID,BIND),'tenantCookie')
            self.assertEqual(api.call_args_list[3].args[1],'/api/session/12')
    def test_wrong_or_disabled_gps_rejected(self):
        for account in (user(id=99),user(disabled=True),user(administrator=True),user(email='other@example.com'),user(deviceLimit=99),user(expirationTime='2000-01-01T00:00:00Z')):
            with self.assertRaises(b.Rejected):b.validate_user(account,BIND)
    def test_revoked_before_launch(self):
        with patch.object(b,'mapping',side_effect=b.Rejected('revoked')),patch.object(b,'call') as api:
            with self.assertRaises(b.Rejected):b.browser_session(UID,BIND)
            api.assert_not_called()
    def test_admin_cookie_never_forwarded(self):
        calls=[{'administrator':True,'disabled':False},{'registration':False,'version':'6.18.1'},[user()],user(),None]
        with patch.object(b,'mapping',return_value=BIND),patch.object(b,'read_admin',return_value={'email':'admin@example.com','password':'secret'}),patch.object(b,'call',side_effect=calls) as api,patch.object(b,'session_cookie',side_effect=['same','same']):
            with self.assertRaises(b.Rejected):b.browser_session(UID,BIND)
            self.assertEqual(api.call_args.args[1:3],('/api/session','DELETE'))
    def test_mapping_changes_after_switch_logs_out(self):
        calls=[{'administrator':True,'disabled':False},{'registration':False,'version':'6.18.1'},[user()],user(),user(),None]
        with patch.object(b,'mapping',side_effect=[BIND,BIND,b.Rejected('changed')]),patch.object(b,'read_admin',return_value={'email':'admin@example.com','password':'secret'}),patch.object(b,'call',side_effect=calls) as api,patch.object(b,'session_cookie',side_effect=['admin','tenant','tenant']):
            with self.assertRaises(b.Rejected):b.browser_session(UID,BIND)
            self.assertEqual(api.call_args.args[1:3],('/api/session','DELETE'))
    def test_http_handler_in_memory(self):
        class FakeRequest:
            def __init__(self,raw):self.source=io.BytesIO(raw);self.target=io.BytesIO()
            def settimeout(self,val):pass
            def makefile(self,*_,**__):return self.source
            def sendall(self,data):self.target.write(data)
        def raw_request(method,path,body='',origin=b.GPS_ORIGIN,referer=b.PANEL_REFERRER):
            headers={'Host':b.GPS_HOST,'Origin':origin,'Referer':referer,'Content-Type':'application/x-www-form-urlencoded','Content-Length':str(len(body))}
            request=FakeRequest((f'{method} {path} HTTP/1.0\r\n'+''.join(f'{k}: {v}\r\n' for k,v in headers.items())+'\r\n'+body).encode())
            b.Handler(request,None,types.SimpleNamespace(kind='consume'))
            return request.target.getvalue()
        with patch.object(b,'CODES',b.Codes()),patch.object(b,'browser_session',return_value='tenantCookie') as session:
            code=b.CODES.issue(UID,BIND)
            self.assertIn(b'403 Forbidden',raw_request('GET','/yakou/sso/start',referer='https://evil.example/'))
            page=raw_request('GET','/yakou/sso/start')
            self.assertIn(b'200 OK',page);self.assertIn(b'history.replaceState',page);self.assertIn(b'Referrer-Policy: same-origin',page)
            payload=urllib.parse.urlencode({'code':code})
            self.assertIn(b'403 Forbidden',raw_request('POST','/yakou/sso/consume',payload,origin='https://evil.example'))
            response=raw_request('POST','/yakou/sso/consume',payload)
            self.assertIn(b'303 See Other',response);self.assertIn(b'Set-Cookie: JSESSIONID=tenantCookie; Path=/; Secure; HttpOnly; SameSite=Lax',response)
            self.assertIn(b'403 Forbidden',raw_request('POST','/yakou/sso/consume',payload))
            session.assert_called_once_with(UID,BIND)
    def test_consume_scope_and_replay(self):
        with tempfile.TemporaryDirectory() as t,patch.object(b,'CODES',b.Codes()),patch.object(b,'browser_session',return_value='tenantCookie') as session:
            code=b.CODES.issue(UID,BIND)
            path=t+'/socket'
            try:server=socketserver.UnixStreamServer(path,b.Handler)
            except PermissionError:
                # Restricted development sandboxes may reject AF_UNIX.
                # The deployment script sets SSO_REQUIRE_UNIX_TEST=1.
                import os
                if os.getenv('SSO_REQUIRE_UNIX_TEST')=='1':raise
                self.skipTest('Unix sockets blocked by sandbox')
            server.kind='consume'
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def request(method,url,body=None,origin=b.GPS_ORIGIN):
                c=UnixClient(path)
                c.request(method,url,body,{'Host':b.GPS_HOST,'Origin':origin,'Referer':b.PANEL_REFERRER,'Content-Type':'application/x-www-form-urlencoded'})
                r=c.getresponse();res=r.status,dict(r.getheaders()),r.read();c.close();return res
            try:
                page=request('GET','/yakou/sso/start')
                self.assertEqual(page[0],200);self.assertIn(b'history.replaceState',page[2]);self.assertIn('nonce-',page[1]['Content-Security-Policy'])
                payload=urllib.parse.urlencode({'code':code})
                self.assertEqual(request('POST','/yakou/sso/consume',payload,'https://evil.example')[0],403)
                status,headers,_=request('POST','/yakou/sso/consume',payload)
                self.assertEqual(status,303);self.assertEqual(headers['Location'],'/')
                self.assertEqual(headers['Set-Cookie'],'JSESSIONID=tenantCookie; Path=/; Secure; HttpOnly; SameSite=Lax')
                self.assertEqual(request('POST','/yakou/sso/consume',payload)[0],403)
                session.assert_called_once_with(UID,BIND)
            finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':unittest.main()

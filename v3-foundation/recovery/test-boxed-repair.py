import importlib.util, pathlib, unittest, tempfile, os, json, socket, threading
from unittest.mock import patch

p=pathlib.Path(__file__).with_name('boxed-repair.py')
spec=importlib.util.spec_from_file_location('boxed',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Tests(unittest.TestCase):
    def test_keep_healthy_active_app(self):
        volumes=set(m.PROJECTS['roundcube']['volumes'])
        with patch.object(m,'verify_compose'),patch.object(m,'active_inventory',return_value=(volumes,[])),patch.object(m,'check_active_volumes'),patch.object(m,'app_healthy',return_value=True),patch.object(m,'status_code',return_value=(0,'200')),patch.object(m,'retire_orphans') as retire,patch.object(m,'compose') as compose,patch.object(m,'mapped_copy') as copy:
            m.recover_one(pathlib.Path('/unused'),(1,1,65536,65536),'roundcube')
            retire.assert_not_called();compose.assert_not_called();copy.assert_not_called()

    def test_partial_active_data_never_replaced(self):
        with patch.object(m,'verify_compose'),patch.object(m,'active_inventory',return_value=({'database'},[])),patch.object(m,'retire_orphans') as retire,patch.object(m,'mapped_copy') as copy:
            with self.assertRaisesRegex(m.Stop,'Incomplete active volume'):
                m.recover_one(pathlib.Path('/unused'),(1,1,65536,65536),'traccar')
            retire.assert_not_called();copy.assert_not_called()

    def test_native_agent_ndjson(self):
        import io
        from unittest.mock import MagicMock
        conn=MagicMock()
        received=[]
        def send(raw):received.append(json.loads(raw))
        conn.sendall.side_effect=send
        def stream(*args):
            return io.BytesIO(json.dumps({'id':received[0]['id'],'ok':True,'data':{'version':'8.3'}}).encode()+b'\n')
        conn.makefile.side_effect=stream
        conn.__enter__.return_value=conn
        with patch.object(m,'AGENT') as agent,patch.object(m.stat,'S_ISSOCK',return_value=True),patch.object(m.socket,'socket',return_value=conn):
            self.assertEqual(m.agent_call('php.version.install',{'version':'8.3'},timeout=3),{'version':'8.3'})
        self.assertEqual(received[0]['command'],'php.version.install')
        self.assertEqual(received[0]['params'],{'version':'8.3'})
        self.assertEqual(len(received[0]['id']),26)
        conn.shutdown.assert_called_once_with(socket.SHUT_WR)

    def test_strict_http(self):
        self.assertTrue(m.good_http((0,'200')))
        self.assertFalse(m.good_http((60,'000')))
        self.assertFalse(m.good_http((0,'502')))

    def test_real_copy_and_nonempty_guard(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);src=root/'src';dst=root/'dst';src.mkdir();dst.mkdir()
            (src/'data').write_text('original');os.link(src/'data',src/'link')
            mapping=(0,0,2**31,2**31);meta,_=m.inspect_source(src,mapping,True)
            m.mapped_copy(src,dst,mapping,meta)
            self.assertEqual((dst/'data').read_text(),'original')
            self.assertEqual((dst/'data').stat().st_ino,(dst/'link').stat().st_ino)
            with self.assertRaisesRegex(m.Stop,'not empty'):
                m.mapped_copy(src,dst,mapping,meta)

    def test_main_ssl_does_not_touch_healthy_cert(self):
        with patch.object(m,'status_code',return_value=(0,'200')),patch.object(m,'db_query') as db,patch.object(m,'run') as run:
            m.repair_main_ssl()
            db.assert_not_called();run.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)

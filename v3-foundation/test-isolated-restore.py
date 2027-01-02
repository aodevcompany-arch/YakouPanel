import importlib.util,os,pathlib,tempfile,unittest
from unittest.mock import patch
p=pathlib.Path(__file__).with_name('yakou-restore-isolated-apps.py')
spec=importlib.util.spec_from_file_location('restore',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class RestoreTests(unittest.TestCase):
    def test_copy_metadata_contents_links(self):
        with tempfile.TemporaryDirectory() as t:
            base=pathlib.Path(t);src=base/'source';dst=base/'destination';src.mkdir();dst.mkdir()
            file=src/'mydata';file.write_bytes(b'old data\x00contents');os.chmod(file,0o640)
            os.link(file,src/'hardlink');(src/'symlink').symlink_to('mydata')
            # Local sandbox cannot chown arbitrary mapped IDs; identity mapping
            # tests the real copy, content, hardlink and symlink code.
            mapping=(0,0,2**31,2**31)
            before,_=m.inspect_source(src,mapping,hash_content=True)
            m.mapped_copy(src,dst,mapping,before)
            self.assertEqual((dst/'mydata').read_bytes(),file.read_bytes())
            self.assertEqual((dst/'mydata').stat().st_ino,(dst/'hardlink').stat().st_ino)
            self.assertEqual(os.readlink(dst/'symlink'),'mydata')
            self.assertEqual(before,m.inspect_source(src,mapping,hash_content=True)[0])
    def test_refuse_nonempty_dest(self):
        with tempfile.TemporaryDirectory() as t:
            r=pathlib.Path(t);s=r/'s';d=r/'d';s.mkdir();d.mkdir();(d/'existing').write_text('keep')
            with self.assertRaisesRegex(m.Stop,'not empty'):
                m.mapped_copy(s,d,(0,0,2**31,2**31),{})
            self.assertEqual((d/'existing').read_text(),'keep')
    def test_outside_range_refused(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(m.Stop,'outside subordinate range'):
                m.inspect_source(pathlib.Path(t),(100000,100000,0,0))
    def test_active_volume_prevents_overwrite(self):
        with patch.object(m,'docker',side_effect=['yakou-traccar_database','']):
            with self.assertRaisesRegex(m.Stop,'Destination volume already exists'):
                m.check_empty_destinations()
    def test_active_containers_prevent_restore(self):
        with patch.object(m,'docker',side_effect=['','containerid']):
            with self.assertRaisesRegex(m.Stop,'already has active-namespace containers'):
                m.check_empty_destinations()
    def test_attribute_only_known_container(self):
        a='a'*64;b='b'*64;records={a:{'name':'yakou-traccar-db-1'}}
        proc={
            11:{'ids':{a},'shim_ids':set(),'comm':'mariadbd','init':True},
            12:{'ids':set(),'shim_ids':{a},'comm':'containerd-shim','init':False},
            13:{'ids':{b},'shim_ids':set(),'comm':'unrelated','init':True},
        }
        known,unknown=m.attribute_holders({11:'mount',12:'file',13:'mount'},records,proc.get)
        self.assertEqual(known,{a:[11,12]})
        self.assertEqual(unknown,{13:('unrelated','mount')})
    def test_refuse_unknown_before_signal(self):
        a='a'*64
        with patch.object(m,'old_container_records',return_value={a:{}}),patch.object(m,'old_volume_holders',return_value={11:'mount'}),patch.object(m,'attribute_holders',return_value=({}, {11:('unknown','mount')})),patch.object(m,'stop_verified') as send:
            with self.assertRaisesRegex(m.Stop,'Unverified processes'):
                m.retire_orphans([],True)
            send.assert_not_called()
    def test_verified_init_refuses_wrong_cgroup_or_noninit(self):
        a='a'*64;b='b'*64
        for info in ({'ids':{b},'init':True},{'ids':{a},'init':False}):
            with patch.object(m,'proc_info',return_value=info):
                with self.assertRaisesRegex(m.Stop,'Cannot prove'):
                    m.verified_init(a,{'pid':50,'name':'test'}, {})
        with patch.object(m,'proc_info',return_value={'ids':{a},'init':True}):
            self.assertEqual(m.verified_init(a,{'pid':50,'name':'test'},{a:50}),50)
    def test_retire_apps_before_db(self):
        a='a'*64;b='b'*64;c='c'*64
        records={a:{'name':'yakou-traccar-db-1','service':'db','pid':11},
                 b:{'name':'yakou-traccar-app-1','service':'app','pid':12},
                 c:{'name':'yakou-roundcube-app-1','service':'app','pid':13}}
        remaining={a:[11],b:[12],c:[13]};order=[]
        def holders(_):return {p:'mount' for ps in remaining.values() for p in ps}
        def classify(*args):return dict(remaining),{}
        def stop(cid,rec,taskmap):order.append(cid);remaining.pop(cid)
        with patch.object(m,'old_container_records',return_value=records),patch.object(m,'old_volume_holders',side_effect=holders),patch.object(m,'attribute_holders',side_effect=classify),patch.object(m,'task_pids',return_value={}),patch.object(m,'verified_init',side_effect=lambda cid,rec,t:rec['pid']),patch.object(m,'stop_verified',side_effect=stop):
            m.retire_orphans([],True)
        self.assertEqual(order,[c,b,a])
if __name__=='__main__':unittest.main()

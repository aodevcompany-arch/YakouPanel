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
if __name__=='__main__':unittest.main()

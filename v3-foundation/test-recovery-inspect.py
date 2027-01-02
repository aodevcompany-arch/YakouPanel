import importlib.util,pathlib,tempfile,unittest
p=pathlib.Path(__file__).with_name('yakou-recovery-inspect.py')
spec=importlib.util.spec_from_file_location('inspect_recovery',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class RecoveryTests(unittest.TestCase):
    def test_old_namespace_detection(self):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t);new=root/'231072.231072';new.mkdir()
            db=root/'volumes/yakou-traccar_database/_data'
            (db/'mysql').mkdir(parents=True);(db/'traccar').mkdir()
            (db/'traccar/tc_users.frm').touch()
            (root/'volumes/yakou-traccar_media/_data').mkdir(parents=True)
            candidates=m.docker_roots(str(new),'',known=())
            self.assertIn(root,candidates);self.assertIn(new,candidates)
            info=m.summarize_root(root)
            self.assertEqual(info['yakou-traccar'],(['database','media'],True))
            self.assertEqual(m.summarize_root(new),{})
    def test_missing_database_table_not_verified(self):
        with tempfile.TemporaryDirectory() as t:
            r=pathlib.Path(t);db=r/'volumes/yakou-traccar_database/_data'
            (db/'mysql').mkdir(parents=True);(db/'traccar').mkdir()
            self.assertFalse(m.summarize_root(r)['yakou-traccar'][1])
    def test_all_roundcube_volumes_identified(self):
        with tempfile.TemporaryDirectory() as t:
            r=pathlib.Path(t)
            for x in ['metadata','web']:(r/'volumes'/('yakou-roundcube_'+x)/'_data').mkdir(parents=True)
            self.assertEqual(m.summarize_root(r)['yakou-roundcube'],(['metadata','web'],None))
if __name__=='__main__':unittest.main()

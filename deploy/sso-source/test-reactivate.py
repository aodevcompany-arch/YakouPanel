import importlib.util, pathlib, unittest
from unittest.mock import patch
p=pathlib.Path(__file__).with_name('patched')/'gps-tenant-worker.py'
if not p.exists(): p=pathlib.Path(__file__).with_name('gps-tenant-worker.py')
spec=importlib.util.spec_from_file_location('worker',p)
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
UID='01ARZ3NDEKTSV4RRFFQ69G5FAV'
EMAIL='aodev@example.com'
def account(**kw):
    a={'id':12,'email':EMAIL,'administrator':False,'disabled':True,'userLimit':0,'deviceLimit':5,'fixedEmail':True,'limitCommands':True,'password':'should-not-send','hashedPassword':'hash','salt':'salt','token':'token'}
    a.update(kw);return a
class ReactivateTests(unittest.TestCase):
    def test_same_identity_no_password(self):
        with patch.object(w,'db',side_effect=['1','1','1']) as db, patch.object(w,'request',side_effect=[[account()],account(disabled=False)]) as req:
            w.reactivate(None,UID,EMAIL,5,12)
            self.assertEqual(req.call_count,2)
            _,path,method,data=req.call_args.args
            self.assertEqual((path,method),('/api/users/12','PUT'))
            self.assertFalse(data['disabled']);self.assertEqual(data['deviceLimit'],5)
            self.assertFalse({'password','hashedPassword','salt','token'} & data.keys())
            self.assertIn("g.status='active'",db.call_args.args[0])
    def test_ineligible_never_call_api(self):
        with patch.object(w,'db',return_value='0'), patch.object(w,'request') as req:
            w.reactivate(None,UID,EMAIL,5,12)
            req.assert_not_called()
    def test_mapping_drift_never_write(self):
        with patch.object(w,'db',side_effect=['1','1']) as db, patch.object(w,'request',return_value=[account(email='other@example.com')]) as req:
            w.reactivate(None,UID,EMAIL,5,12)
            self.assertEqual(req.call_count,1)
            self.assertIn('restore_failed',db.call_args.args[0])
    def test_failed_commit_disables_account(self):
        with patch.object(w,'db',side_effect=['1','1','0','1']) as db, patch.object(w,'request',side_effect=[[account()],account(disabled=False),account()]) as req:
            w.reactivate(None,UID,EMAIL,5,12)
            self.assertTrue(req.call_args.args[3]['disabled'])
            self.assertIn('restore_failed',db.call_args.args[0])
    def test_resume_same_already_active_account(self):
        with patch.object(w,'db',side_effect=['1','1','1']) as db, patch.object(w,'request',return_value=[account(disabled=False)]) as req:
            w.reactivate(None,UID,EMAIL,5,12)
            self.assertEqual(req.call_count,1)
            self.assertIn("g.status='active'",db.call_args.args[0])
    def test_privileged_user_never_reenabled(self):
        with patch.object(w,'db',side_effect=['1','1']), patch.object(w,'request',return_value=[account(administrator=True)]) as req:
            w.reactivate(None,UID,EMAIL,5,12)
            self.assertEqual(req.call_count,1)
if __name__=='__main__': unittest.main()

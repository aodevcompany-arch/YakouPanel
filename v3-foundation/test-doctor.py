import contextlib
import importlib.util
import io
import pathlib
import tempfile
import unittest
from unittest.mock import patch

p=pathlib.Path(__file__).with_name('yakou-doctor.py')
s=importlib.util.spec_from_file_location('doctor',p)
d=importlib.util.module_from_spec(s);s.loader.exec_module(d)

class DoctorTests(unittest.TestCase):
    def test_nginx_active_sockets_dedup_and_excludes_comments(self):
        cfg='''fastcgi_pass unix:/run/php/one.sock;
# fastcgi_pass unix:/secret.sock;
fastcgi_pass unix:/run/php/one.sock;
fastcgi_pass unix:/run/php/two.sock;
fastcgi_pass unix:/run/php/$user.sock;
fastcgi_pass backend;
'''
        self.assertEqual(d.parse_php_sockets(cfg),['/run/php/one.sock','/run/php/two.sock'])
    def test_gps_missing_storage_does_not_start_or_create(self):
        calls=[]
        def mock(args,timeout=12):
            calls.append(args)
            if args[:3]==['docker','ps','-a']:return 0,'',''
            if args[:3]==['docker','volume','inspect']:return 1,'','sensitive diagnostics'
            if args[0]=='curl':return 7,'','sensitive response'
            return 0,'',''
        out=io.StringIO()
        with patch.object(d,'cmd',side_effect=mock),contextlib.redirect_stdout(out):d.gps()
        self.assertIn('missing volumes: database, data, media, logs',out.getvalue())
        self.assertIn('GPS containers: none detected',out.getvalue())
        self.assertNotIn('sensitive',out.getvalue())
        for args in calls:
            self.assertFalse(any(x in args for x in ['up','start','create','rm','prune','down']))
    def test_application_db_output_sanitized(self):
        out=io.StringIO()
        with patch.object(d,'mysql',return_value=(0,'wordpress\tactive\t3\nsecret email@example.test\tunknown\t1\n','raw private error')),contextlib.redirect_stdout(out):
            d.app_installs()
        self.assertIn('wordpress / active: 3',out.getvalue())
        self.assertNotIn('email@example.test',out.getvalue())
        self.assertNotIn('raw private error',out.getvalue())
    def test_log_signatures(self):
        import re
        self.assertIsNotNone(re.search(d.SIGNATURES['fpm_socket_missing'],'connect() to unix:/private.sock failed (2: No such file or directory)'))
        self.assertIsNotNone(re.search(d.SIGNATURES['primary_script_unknown'],'FastCGI sent in stderr: Primary script unknown'))
        self.assertIsNotNone(re.search(d.SIGNATURES['php_memory_limit'],'Allowed memory size of 128 bytes exhausted'))
if __name__=='__main__':unittest.main()

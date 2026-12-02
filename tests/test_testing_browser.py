import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TestingBrowserTests(unittest.TestCase):
    def test_multiuser_research_journey_and_backend_archive(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            proc=subprocess.Popen([sys.executable,str(root/'server.py'),'--account-login','--port','0','--db',str(Path(folder)/'db')],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            try:
                url=proc.stdout.readline().strip()
                subprocess.run(['node',str(root/'tests/test_testing_ui.cjs')],input=json.dumps({'url':url}),text=True,check=True,timeout=90)
                from scripts.export_usage import export
                archive=export(Path(folder)/'db')
                self.assertEqual({u['username'] for u in archive['users']},{'Researcher-A','Researcher-B'})
                self.assertTrue(archive['research'])
                self.assertEqual({r['username'] for r in archive['research']},{'Researcher-A'})
                self.assertEqual({r['username'] for r in archive['feedback']},{'Researcher-A'})
                self.assertTrue(any(e.get('path')=='/research/start' for e in archive['usage']))
                self.assertNotIn('password-for-user-testing',json.dumps(archive))
            finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()

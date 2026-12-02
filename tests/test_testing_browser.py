import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TestingBrowserTests(unittest.TestCase):
    def test_testing_journey(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            proc=subprocess.Popen([sys.executable,str(root/'server.py'),'--account-login','--port','0','--db',str(Path(folder)/'db')],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            try:
                url=proc.stdout.readline().strip()
                subprocess.run(['node',str(root/'tests/test_testing_ui.cjs')],input=json.dumps({'url':url}),text=True,check=True,timeout=90)
            finally:proc.terminate();proc.wait(timeout=10);proc.stdout.close()

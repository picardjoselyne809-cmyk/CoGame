import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class AccountBrowserTests(unittest.TestCase):
    def test_account_journey(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            proc=subprocess.Popen([sys.executable,str(root/'server.py'),'--account-login','--port','0','--db',str(Path(folder)/'db')],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            try:
                url=proc.stdout.readline().strip()
                subprocess.run(['node',str(root/'tests/test_account_ui.cjs')],input=json.dumps({'url':url}),text=True,check=True,timeout=60)
            finally:
                proc.terminate();proc.wait(timeout=10);proc.stdout.close()

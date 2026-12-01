import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent.parent


class HostedTests(unittest.TestCase):
    def test_hosted_auth_boundary(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'var/test-tmp') as folder:
            code="""import co.server as app
class Server(app.ThreadingHTTPServer):
    def serve_forever(self):
        print(self.server_port,flush=True)
        super().serve_forever()
app.ThreadingHTTPServer=Server
app.run(app.ROOT/'examples/regions.json',None,DB,0,account_login=True,public_origin='https://cogame.example')
""".replace('DB',repr(str(Path(folder)/'db')))
            env={**os.environ,'COGAME_ADMIN_USERNAME':'owner','COGAME_ADMIN_PASSWORD':'hosted-test-password'}
            proc=subprocess.Popen([sys.executable,'-u','-c',code],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                self.assertEqual(proc.stdout.readline().strip(),'https://cogame.example')
                port=int(proc.stdout.readline().strip())
                def request(path,origin='https://cogame.example',cookie=None):
                    connection=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
                    headers={'Content-Type':'application/json','Origin':origin}
                    if cookie:headers['Cookie']=cookie
                    connection.request('POST',path,json.dumps({'username':'owner','password':'hosted-test-password'}),headers)
                    response=connection.getresponse()
                    result=response.status,response.getheader('Set-Cookie'),json.loads(response.read())
                    connection.close()
                    return result
                self.assertEqual(request('/auth/login','https://attacker.example')[0],400)
                status,cookie,_=request('/auth/login')
                self.assertEqual(status,200)
                self.assertIn('; Secure',cookie)
                self.assertIn('HttpOnly',cookie)
                self.assertEqual(request('/research/options','https://attacker.example',cookie)[0],403)
                self.assertEqual(request('/research/options',cookie=cookie)[0],200)
                self.assertEqual(request('/auth/setup')[0],400)
                connection=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
                connection.request('GET','/healthz')
                response=connection.getresponse()
                self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read()),{'ok':True})
                connection.close()
            finally:
                proc.terminate();proc.wait(timeout=10);proc.stdout.close();proc.stderr.close()
            from co.accounts import Accounts
            from co.evidence import Evidence
            auth=Accounts(Evidence(Path(folder)/'db',[],folder),'agent-d11')
            self.assertTrue(auth.exists())
            self.assertIsNotNone(auth.viewer(auth.authenticate('owner','hosted-test-password')))

    def test_rejects_insecure_public_origin(self):
        from co.server import run
        for origin in ('http://cogame.example','https://cogame.example/path','https://user:password@cogame.example'):
            with self.assertRaises(ValueError):
                run(ROOT/'examples/regions.json',None,None,0,account_login=True,public_origin=origin)

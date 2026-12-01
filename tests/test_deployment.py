import base64
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from uuid import uuid4
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from http.server import BaseHTTPRequestHandler,HTTPServer
from cryptography import x509
from cryptography.exceptions import InvalidSignature,InvalidTag
from cryptography.fernet import Fernet,InvalidToken
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from co.protection import Boundary,verify,Vault
from test_tasks import setup_task
from test_evidence import ROOT

A,B='agent-d11','agent-d12'
CANARY='PRIVATE-COST-ALPHA'
PRICE=7.53127


def certificates(folder):
    key=ec.generate_private_key(ec.SECP256R1())
    subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')])
    now=datetime.now(timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
          .not_valid_after(now+timedelta(days=1))
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),False)
          .sign(key,hashes.SHA256()))
    (folder/'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder/'tls.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                                     serialization.NoEncryption()))


class Capture(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(('GET',self.path))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'Public regulatory note')

    def do_POST(self):
        self.server.requests.append(('POST',json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"choices":[{"message":{"content":"{}"}}]}')

    def log_message(self,*args):
        pass


class DeploymentTests(unittest.TestCase):
    def start(self,mode):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        certificates(self.folder)
        mock=HTTPServer(('127.0.0.1',0),Capture)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.folder/'cert.pem',self.folder/'tls.pem')
        mock.socket=ctx.wrap_socket(mock.socket,server_side=True)
        mock.requests=[]
        Thread(target=mock.serve_forever,daemon=True).start()
        self.addCleanup(mock.server_close)
        self.addCleanup(mock.shutdown)
        self.mock=mock
        endpoint=f'https://127.0.0.1:{mock.server_port}'
        def save(name,data):
            (self.folder/name).write_text(json.dumps(data),'utf8')
        tokens={f'agent-d{i}{j}':secrets.token_urlsafe(32) for i in (1,2) for j in (1,2)}
        self.tokens=tokens
        self.reportkeys={k:Fernet.generate_key().decode() for k in tokens}
        self.cfg=dict(mode=mode,namespace='acceptance',externalSearch=mode=='hosted',externalModels=mode=='hosted',
                      tlsCert='cert.pem',tlsKey='tls.pem',vaultKeyEnv='VAULT_KEY',signingKeyEnv='SIGN_KEY',
                      tokensEnv='ROLE_TOKENS',reportKeysEnv='REPORT_KEYS',vault='state.vault',auditors=[A],
                      messages=[dict(field='budget.requested',values=[90],to='agent-d21',**{'from':B}),
                                dict(field='schedule',values=['ready'],to=B,**{'from':A})],
                      experimentPresets={'public':'setup.json'})
        save('deployment.json',self.cfg)
        profile=json.loads((ROOT/'examples/run-public.json').read_text('utf8'))
        profile['setup']['transfers']['request'][0]['parameter']='alpha-only'
        save('setup.json',profile)
        bad=deepcopy(profile)
        bad['setup']['transfers']['request'][0]['to']=B
        save('bad-setup.json',bad)
        self.cfg['experimentPresets']['unsafe']='bad-setup.json'
        save('deployment.json',self.cfg)
        save('catalog.json',[dict(entity='d11',published='2025-01-01',access='*',topic='财务',kind='直接事实',
                                  field='职责',source='外部来源',provider='Source Org',url=endpoint+'/document',format='txt')])
        models=json.loads((ROOT/'examples/model-services.json').read_text('utf8'))
        for layer,m in models.items():
            m['services']['local']['endpoint']=endpoint+'/chat'
            m['default']=['local',m['services']['local']['models'][0]]
        save('models.json',models)
        legacy,task=setup_task(temp.name,'public')
        task['assumptions']['privateCosts']=[A]
        task['assumptions']['parameters']['alpha-only']={'value':PRICE,'memo':CANARY}
        task['assumptions']['proposals'][A]['costs']=[{'parameter':'alpha-only'}]
        self.task_spec=task
        draft=legacy.handle('create',task,A)
        self.version=legacy.handle('freeze',dict(task=draft['task'],revision=1,confirmed=True),A)['version']
        self.env={**os.environ,'SSL_CERT_FILE':str(self.folder/'cert.pem'),'VAULT_KEY':base64.b64encode(os.urandom(32)).decode(),
                  'SIGN_KEY':base64.b64encode(os.urandom(32)).decode(),'ROLE_TOKENS':json.dumps(tokens),'REPORT_KEYS':json.dumps(self.reportkeys)}
        self.log=open(self.folder/'stderr.log','wb')
        self.proc=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--deployment',str(self.folder/'deployment.json'),
            '--config',str(ROOT/'examples/regions.json'),'--model-config',str(self.folder/'models.json'),
            '--catalog',str(self.folder/'catalog.json'),'--import-sqlite',str(legacy.store.db),'--port','0'],
            env=self.env,stdout=subprocess.PIPE,stderr=self.log,text=True)
        self.addCleanup(self.stop)
        self.url=self.proc.stdout.readline().strip()
        self.assertTrue(self.url.startswith('https://'),(self.folder/'stderr.log').read_text(errors='replace'))
        self.ssl=ssl.create_default_context(cafile=str(self.folder/'cert.pem'))

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()
        self.log.close()

    def post(self,path,data,actor):
        req=Request(self.url+'/'+path,json.dumps(data).encode(),headers={'Authorization':'Bearer '+self.tokens[actor]})
        with urlopen(req,context=self.ssl) as r:
            return json.load(r)

    def pipeline(self,mode):
        self.start(mode)
        with self.assertRaises(URLError):
            urlopen(self.url+'/tasks',context=ssl.create_default_context())
        p=dict(filename=CANARY+'.csv',topic='财务',published='2025-01-01',field='单位成本',kind='直接事实',
               when='2025-06-01',target=A,provider='spoof')
        p['data']=base64.b64encode(('主体,指标,时期,值,单位,来源\nd11,单位成本,2024,7.53127,元,'+CANARY).encode()).decode()
        preview=self.post('preview',p,A)
        card=preview['cards'][0]
        self.assertEqual((card['provider'],card['grant']['readers'],card['sourceVersion']),(A,[A],card['digest']))
        self.post('import',dict(p,ticket=preview['ticket']),A)
        for actor in (A,B):
            response=self.post('confirm',dict(p,topics=['财务']),actor)
            self.assertEqual(CANARY in str(response),actor==A)
        migrated=self.post('interaction/run',dict(version=self.version,preset='public',seed=31),A)
        self.assertEqual((migrated['termination'],migrated['version']),('task-condition',self.version))
        # Use the newly authorized record as the actual numeric input in a second freeze and run.
        spec=deepcopy(self.task_spec)
        spec['assumptions']['parameters']['alpha-only'].update(value=card['value'],basis=[card['id']])
        draft=self.post('task/create',spec,A)
        self.assertIn(card['id'],[c['id'] for c in draft['actors'][0]['evidence']])
        frozen=self.post('task/freeze',dict(task=draft['task'],revision=draft['revision'],confirmed=True),A)
        self.version=frozen['version']
        bview=self.post('task/version',{'version':self.version},B)
        self.assertNotIn(CANARY,str(bview))
        self.assertNotIn(str(PRICE),str(bview))
        with self.assertRaises(HTTPError):
            self.post('solver/analyze',{'version':self.version},B)
        analysis=self.post('solver/analyze',{'version':self.version},A)
        self.assertEqual(analysis['status'],'unsupported')  # Frozen hybrid timing remains outside the baseline solver.
        with self.assertRaises(HTTPError):
            self.post('experiment/open',dict(version=self.version,preset='unsafe'),A)
        state=self.post('experiment/open',dict(version=self.version,preset='public',seed=31),A)
        msg=dict(run=state['run'],version=self.version,round=1,to=B,field='schedule',claim='ready',id=uuid4().hex)
        self.assertEqual(self.post('experiment/message',msg,A)['status'],'accepted')
        self.assertEqual(self.post('experiment/message',msg,A)['status'],'already-accepted')
        for principal,bad in [(B,dict(msg,sender=A)),(A,dict(msg,claim=PRICE)),(A,dict(msg,field='alpha-only')),
                              (A,dict(msg,round=2)),(A,dict(msg,version='different'))]:
            with self.assertRaises(HTTPError):
                self.post('experiment/message',bad,principal)
        while not state.get('termination'):
            state=self.post('experiment/advance',state,A)
        self.assertEqual(state['termination'],'task-condition')
        answer=self.post('interaction/ask',dict(run=state['run'],text='本次收益是多少？'),A)
        self.assertAlmostEqual(answer['citations'][0]['value'],8-PRICE)
        report=self.post('report/export',dict(run=state['run']),B)
        with self.assertRaises(InvalidToken):
            Fernet(self.reportkeys[A].encode()).decrypt(report['ciphertext'].encode())
        clear=json.loads(Fernet(self.reportkeys[B].encode()).decrypt(report['ciphertext'].encode()))
        self.assertNotIn(CANARY,str(clear))
        self.assertNotIn(str(PRICE),str(clear))
        msgs=clear['report']['turns'][1]['observation']['messages']
        self.assertEqual([m['id'] for m in msgs],[msg['id']])
        self.assertEqual(msgs[0]['experiment'],state['run'])
        self.assertTrue(msgs[0]['signature'])
        bundle=self.post('audit/export',{},A)
        with self.assertRaises(HTTPError):
            self.post('audit/export',{},B)
        self.assertNotIn(CANARY,str(bundle))
        self.assertNotIn(str(PRICE),str(self.mock.requests))
        self.assertNotIn(CANARY,str(self.mock.requests))
        self.assertEqual(bool(self.mock.requests),mode=='hosted')
        if mode=='hosted':
            self.assertEqual({r[0] for r in self.mock.requests},{'GET','POST'})
        stored=(self.folder/'state.vault').read_bytes()
        self.assertNotIn(CANARY.encode(),stored)
        self.assertNotIn(b'SQLite format',stored)
        self.assertNotIn(CANARY.encode(),(self.folder/'stderr.log').read_bytes())
        freeze_export=self.post('report/export',dict(version=self.version),B)
        decoded=Fernet(self.reportkeys[B].encode()).decrypt(freeze_export['ciphertext'].encode())
        self.assertNotIn(CANARY.encode(),decoded)
        self.assertNotIn(str(PRICE).encode(),decoded)
        grant=next(r for r in bundle['records'] if r['kind']=='source-grant')
        opening=self.post('audit/receipt',dict(seq=grant['seq']),A)
        from co.protection import digest
        self.assertEqual(grant['commitment'],digest(opening['opening']))
        with self.assertRaises(HTTPError):
            self.post('audit/receipt',dict(seq=grant['seq']),B)
        return bundle,msgs[0]

    def test_hosted(self):
        self.pipeline('hosted')

    def test_dedicated_tampering(self):
        bundle,msg=self.pipeline('dedicated')
        if os.environ.get('COGAME_BROWSER_TEST')=='1':
            from hashlib import sha256
            cert=x509.load_pem_x509_certificate((self.folder/'cert.pem').read_bytes())
            spki=cert.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
            args=dict(url=self.url,token=self.tokens[B],version=self.version,
                      pin=base64.b64encode(sha256(spki).digest()).decode(),price=str(PRICE),secretMarker=CANARY)
            subprocess.run(['node',str(ROOT/'tests/test_deployment_ui.cjs')],input=json.dumps(args),text=True,check=True)
        from unittest.mock import patch
        with patch.dict(os.environ,self.env):
            boundary=Boundary(self.cfg,self.folder)
        # Deployment operators holding the vault key really can read plaintext.
        with boundary.vault.connection() as c:
            self.assertIn(CANARY,c.execute('SELECT body FROM frozen WHERE id=?',(self.version,)).fetchone()[0])
        pin=bundle['checkpoint']
        records=bundle['records']
        self.assertEqual(verify(records,boundary.public,'acceptance',pin),pin)
        new={k:v for k,v in msg.items() if k!='signature'}
        new['experiment']=uuid4().hex
        with self.assertRaises(ValueError):
            boundary.record_message(boundary.sign_message(A,new))
        for changed in (records[:-1],records[1:],list(reversed(records))):
            with self.assertRaises((ValueError,InvalidSignature)):
                verify(changed,boundary.public,'acceptance',pin)
        changed=deepcopy(records)
        changed[-1]['kind']='other'
        with self.assertRaises(InvalidSignature):
            verify(changed,boundary.public,'acceptance',pin)
        with self.assertRaises(InvalidSignature):
            boundary.verify_message(dict(msg,claim=PRICE),B,msg['experiment'],self.version,1)
        for bad in ((A,msg['experiment'],self.version,1),(B,'another',self.version,1),(B,msg['experiment'],self.version,2)):
            with self.assertRaises(ValueError):
                boundary.verify_message(msg,*bad)
        blob=bytearray((self.folder/'state.vault').read_bytes())
        blob[-1]^=1
        path=self.folder/'changed.vault'
        path.write_bytes(blob)
        vault=Vault(path,base64.b64decode(self.env['VAULT_KEY']),'acceptance')
        with self.assertRaises(InvalidTag),vault.connection():
            pass
        wrong=Vault(self.folder/'state.vault',os.urandom(32),'acceptance')
        with self.assertRaises(InvalidTag),wrong.connection():
            pass

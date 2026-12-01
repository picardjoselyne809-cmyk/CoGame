import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from urllib.request import Request,urlopen
from test_evidence import Workflow,ROOT
from co.tasks import Tasks
from co.evidence import Evidence
import subprocess


def read(p):
    return json.loads((ROOT/p).read_text('utf8'))


def setup_task(folder,example):
    config='examples/'+('regions' if example=='public' else 'enterprise')+'.json'
    spec=read(config)
    def role(a):
        result=subprocess.check_output(['node',str(ROOT/'model/cli.mjs'),'read',str(ROOT/config),a],encoding='utf8')
        return json.loads(result)
    roles={a['id']:role(a['id']) for a in spec['agents']}
    store=Evidence(Path(folder)/'db',read('fixtures/task-'+example+'.json'),ROOT/'fixtures')
    return Tasks(store,roles,[]),read('examples/task-'+example+'.json')


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.service,self.p=setup_task(self.tmp.name,'public')
        self.owner='agent-d12'

    def test_checks_and_hidden_metric(self):
        p=self.p['assumptions']['proposals']
        a=p['agent-d11']['actions'][0]
        a.update(permission='ungranted',after=['respond'])
        p['agent-d11']['resources'][0]['amount']=100
        p['agent-d11']['partners'][0]['response']='absent'
        s=self.service.store
        s.catalog=read('fixtures/catalog.json')
        s.catalog=[s.catalog[0],s.catalog[2]]
        public=self.service.handle('create',self.p,self.owner)
        codes={q['code'] for q in public['questions']}
        self.assertTrue({'allocation','response','permission','order'}<=codes)
        self.assertNotIn('metric',codes)
        for key in ['限制传阅标题','restricted.csv','20000']:
            self.assertNotIn(key,json.dumps(public,ensure_ascii=False))
        owner=self.service.handle('read',{'task':public['task']},'agent-d11')
        self.assertIn('metric',[q['code'] for q in owner['questions']])
        self.assertIn('限制传阅标题',json.dumps(owner,ensure_ascii=False))
        frozen=self.service.handle('freeze',dict(task=public['task'],revision=1,confirmed=True),self.owner)
        self.assertEqual(frozen['solveStatus'],'blocked')
        self.assertNotIn('restricted.csv',str(self.service.handle('version',frozen,self.owner)))
        self.assertIn('restricted.csv',str(self.service.handle('version',frozen,'agent-d11')))
        self.assertIn('metric',[q['code'] for q in self.service.engine_input(frozen['version'])['questions']])

    def test_trace_and_revision(self):
        d=self.service.handle('create',self.p,self.owner)
        key=dict(task=d['task'],revision=1)
        with self.assertRaises(ValueError):
            self.service.handle('freeze',key,self.owner)
        f=self.service.handle('freeze',dict(**key,confirmed=True),self.owner)
        actor=f['actors'][0]
        a=actor['proposal']['actions'][0]
        self.assertEqual(actor['actor'],'agent-d11')
        self.assertEqual(a['value']['permission'],'act')
        self.assertTrue(a['value']['effects'] and a['value']['observers'])
        self.assertEqual(a['labelBasis'],[actor['evidence'][0]['id']])
        self.p['assumptions']['parameters']['unitCost'].pop('range')
        with self.assertRaises(ValueError):
            self.service.handle('edit',dict(self.p,**key),'agent-d11')
        edited=self.service.handle('edit',dict(self.p,**key),self.owner)
        self.assertEqual(edited['solveStatus'],'blocked')
        self.assertEqual(f['solveStatus'],'interval')
        self.assertEqual(self.service.handle('version',f,self.owner),f)
        with self.assertRaises(ValueError):
            self.service.handle('freeze',dict(**key,confirmed=True),self.owner)

    def test_enterprise(self):
        service,p=setup_task(self.tmp.name,'enterprise')
        d=service.handle('create',p,self.owner)
        actions=d['actors'][0]['proposal']['actions']
        self.assertEqual(actions[0]['value']['label'],'报价预留产能')
        self.assertEqual(d['actors'][0]['proposal']['constraints'][0]['value']['state'],'capacity.committed')
        self.assertEqual(d['solveStatus'],'interval')

    def test_private_role_proposal(self):
        aid='agent-d11'
        self.service.roles[aid]['task']['constraints']=['仅内部可见的约束']
        self.service.roles[aid]['visible']=['内部预警']
        del self.p['assumptions']['proposals'][aid]['constraints']
        d=self.service.handle('create',self.p,self.owner)
        for secret in ('仅内部可见的约束','内部预警'):
            self.assertNotIn(secret,json.dumps(d,ensure_ascii=False))
            self.assertIn(secret,json.dumps(self.service.handle('read',d,aid),ensure_ascii=False))

    def test_open_request_and_metric_scope(self):
        d=self.service.handle('create',dict(brief='安排下期联合项目',when=self.p['when']),self.owner)
        self.assertEqual(d['solveStatus'],'blocked')
        self.assertEqual(d['actors'][0]['proposal']['actions'][0]['value']['label'],'申请共享预算')
        self.assertTrue(d['actors'][0]['proposal']['actions'][0]['labelBasis'])
        for aid,unit in [('agent-d11','人'),('agent-d21','户')]:
            self.p['assumptions']['proposals'][aid]['goals'][0]['unit']=unit
        d=self.service.handle('create',self.p,self.owner)
        self.assertIn('metric',[q['code'] for q in d['questions']])


class HttpTask(unittest.TestCase):
    setUp=Workflow.setUp
    stop=Workflow.stop
    post=Workflow.post

    def test_page_and_api(self):
        with urlopen(self.url+'/tasks') as r:
            self.assertIn('冻结已审阅版本',r.read().decode())
        d=self.post('task/create',read('examples/task-public.json'))
        f=self.post('task/freeze',dict(task=d['task'],revision=1,confirmed=True))
        self.assertEqual(f,self.post('task/version',dict(version=f['version'])))

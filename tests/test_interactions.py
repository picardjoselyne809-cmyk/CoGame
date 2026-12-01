import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from test_evidence import ROOT
from co.evidence import Evidence
from co.model_services import Models, PROMPTS


class ModelTransport(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.received.append((self.path, self.headers.get('Authorization'), body))
        if body['model'] == 'offline':
            self.send_error(503)
            return
        prompt = body['messages'][0]['content']
        if 'operations' in prompt:
            answer = {'operations': ['first', 'hideCost']}
        elif 'order' in prompt:
            answer = {'order': [0]}
        else:
            answer = {'index': 0, 'field': '职责'}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(
            {'choices': [{'message': {'content': json.dumps(answer)}}]}).encode())

    def log_message(self, *args):
        pass


class InteractionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

        self.mock = HTTPServer(('127.0.0.1', 0), ModelTransport)
        self.mock.received = []
        Thread(target=self.mock.serve_forever, daemon=True).start()
        self.addCleanup(self.mock.shutdown)
        self.addCleanup(self.mock.server_close)

        url = 'http://127.0.0.1:' + str(self.mock.server_port)

        public = b'Approved public evidence'
        private = b'PRIVATE-DOCUMENT-CANARY'

        catalog = []
        for i, data in enumerate([public, private]):
            path = self.root / f'{i}.txt'
            path.write_bytes(data)
            catalog.append(dict(
                entity='d11', published='2025-01-01',
                access='*' if i == 0 else ['agent-d11'],
                topic='政策制度', kind='直接事实',
                field='职责' if i == 0 else '内部备忘',
                source='public' if i == 0 else 'PRIVATE-TITLE',
                path=path.name, format='txt'))

        cat = self.root / 'catalog.json'
        cat.write_text(json.dumps(catalog), 'utf8')

        cfg = json.loads((ROOT / 'examples/model-services.json').read_text('utf8'))
        cfg['internal']['services'] = {'internal-a': dict(
            endpoint=url + '/internal', models=['internal-a'], keyEnv='COGAME_TEST_KEY')}
        cfg['internal']['default'] = ['internal-a', 'internal-a']
        cfg['internal']['exportableDigests'] = [
            hashlib.sha256(public).hexdigest(),
            hashlib.sha256(private).hexdigest(),
        ]
        cfg['interaction']['services'] = {'lab': dict(
            endpoint=url + '/interaction',
            models=['chat-a', 'chat-b', 'offline'],
            keyEnv='COGAME_TEST_KEY')}
        cfg['interaction']['default'] = ['lab', 'chat-a']
        cfg['interaction']['exportableDigests'] = []

        self.root.joinpath('models.json').write_text(json.dumps(cfg), 'utf8')

        os.environ['COGAME_TEST_KEY'] = 'TEST-KEY-NOT-A-REAL-CREDENTIAL'

        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / 'server.py'), '--port', '0',
             '--db', str(self.root / 'state.db'),
             '--config', str(ROOT / 'examples/enterprise.json'),
             '--catalog', str(cat),
             '--model-config', str(self.root / 'models.json')],
            env=os.environ, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)
        self.url = self.proc.stdout.readline().strip()
        self.tokens = dict(self.proc.stdout.readline().split() for _ in range(4))

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()

    def post(self, path, p, viewer):
        req = Request(self.url + '/' + path, json.dumps(p).encode(),
                      headers={'Authorization': 'Bearer ' + self.tokens[viewer]})
        with urlopen(req) as response:
            return json.load(response)

    def frozen(self):
        p = json.loads((ROOT / 'examples/task-enterprise.json').read_text('utf8'))
        p['assumptions']['proposals']['agent-d12']['actions'][0]['after'] = []
        p['assumptions']['parameters']['unitCost']['memo'] = 'PRIVATE-PARAM-CANARY'
        d = self.post('task/create', p, 'agent-d11')
        return self.post('task/freeze',
                         dict(task=d['task'], revision=d['revision'], confirmed=True),
                         'agent-d11')

    def test_http_privacy_versions_and_runs(self):
        # 1. Select model
        opts = self.post('model/select', dict(service='lab', model='chat-b'), 'agent-d11')
        self.assertEqual(opts['choice'], ['lab', 'chat-b'])
        self.assertNotIn('TEST-KEY', str(opts))

        # 2. Try select model from internal service (should fail for interaction layer)
        with self.assertRaises(HTTPError):
            self.post('model/select', dict(service='lab', model='internal-a'), 'agent-d11')

        # 3. Confirm - private doc IS visible to owner agent-d11
        role = self.post('confirm',
                         dict(target='agent-d11', when='2025-06-01',
                              topics=['政策制度'],
                              description='政策 PRIVATE-USER-TEXT'),
                         'agent-d11')
        self.assertIn('PRIVATE-DOCUMENT-CANARY', str(role))
        self.assertEqual(role['extraction']['field'], '职责')

        # 4. Create frozen task
        f = self.frozen()

        # 5. Interaction preview
        preview = self.post('interaction/preview',
                            dict(version=f['version'], target='agent-d11',
                                 text='甲方先报价，但其他方看不到甲方成本 PRIVATE-USER-TEXT'),
                            'agent-d11')
        self.assertEqual(preview['modelStatus'], 'ok')
        self.assertEqual(len(preview['differences']), 2)
        self.assertEqual(preview['algorithmAfter']['payoffKnowledge'], 'not-common')

        # 6. task/version revision check
        self.assertEqual(
            self.post('task/version', dict(version=f['version']), 'agent-d11')['revision'], 1)

        # 7. confirm(False) fails
        with self.assertRaises(HTTPError):
            self.post('interaction/confirm',
                      dict(ticket=preview['ticket'], confirmed=False),
                      'agent-d11')

        # 8. interaction/confirm confirmed=True → edited task revision=2
        # viewer='agent-d11' (owner) → CANARY strings ARE visible
        edited = self.post('interaction/confirm',
                           dict(ticket=preview['ticket'], confirmed=True),
                           'agent-d11')
        self.assertEqual(edited['revision'], 2)

        # Agent-d11 IS the owner/author of private params, so CANARY IS present
        for key in ('PRIVATE-PARAM-CANARY', 'PRIVATE-TITLE', 'PRIVATE-DOCUMENT-CANARY'):
            self.assertIn(key, str(edited))

        # 9. task/version for agent-d11 also shows private param
        private_view = self.post('task/version', dict(version=edited['version']), 'agent-d11')
        self.assertIn('PRIVATE-PARAM-CANARY', str(private_view))

        # 10. Costs hidden from agent-d11 in actor view? Actually agent-d11 sees own costs
        # The 'hideCost' op adds agent-d11 to privateCosts, so agent-d12/21/22's view will hide it
        # Verify agent-d11's proposal has costs (it's not masked for the owner)
        self.assertTrue(next(
            (a['proposal']['costs'] for a in edited['actors']
             if a['actor'] == 'agent-d11'), None))

        # 11. interaction/confirm again fails (already applied)
        with self.assertRaises(HTTPError):
            self.post('interaction/confirm',
                      dict(ticket=preview['ticket'], confirmed=True),
                      'agent-d11')

        # 12. Run experiment
        r = self.post('interaction/run',
                      dict(version=edited['version'], preset='enterprise', seed=31),
                      'agent-d11')

        # 13. Ask for payoff（引用的是提问角色 d11 自己的结算：收到补贴 8、支付成本 3）
        answer = self.post('interaction/ask',
                           dict(run=r['run'], text='本次收益是多少？'),
                           'agent-d11')
        self.assertEqual(answer['citations'][0]['value'], 5)
        self.assertIn('ref', answer['citations'][0])

        # 14. calls_before
        calls_before = len(self.mock.received)

        # 15. What-if → needs-experiment (no additional model call needed)
        whatif = self.post('interaction/ask',
                           dict(run=r['run'], text='如果改变成本，收益是多少？'),
                           'agent-d11')
        self.assertEqual(whatif['status'], 'needs-experiment')
        self.assertNotIn('citations', whatif)
        self.assertEqual(calls_before, len(self.mock.received))

        # 16. Other actor (agent-d22) cannot see results
        with self.assertRaises(HTTPError):
            self.post('interaction/ask',
                      dict(run=r['run'], text='本次收益是多少？'),
                      'agent-d22')

        # 17. Undo interaction
        restored = self.post('interaction/undo',
                             dict(version=edited['version'], confirmed=True),
                             'agent-d11')
        self.assertEqual(restored['assumptions'], f['assumptions'])
        self.assertNotEqual(restored['version'], f['version'])

        # 18. Clear model choice
        self.post('model/select', dict(service=None), 'agent-d11')
        before = len(self.mock.received)

        # 19. Run again with parameter override
        run2 = self.post('interaction/run',
                         dict(version=restored['version'], preset='enterprise', seed=31,
                              parameters=dict(unitCost=4)),
                         'agent-d11')
        ans2 = self.post('interaction/ask',
                         dict(run=run2['run'], text='本次收益是多少？'),
                         'agent-d11')
        self.assertEqual(ans2['citations'][0]['value'], 4)
        self.assertEqual(len(self.mock.received), before)

        # 20. Verify assumptions match frozen baseline after undo+run
        self.assertEqual(
            self.post('task/version', dict(version=run2['version']), 'agent-d11')['assumptions'],
            f['assumptions'])

        # 21. Model egress privacy verification
        outbound = []
        for path, auth, body in self.mock.received:
            self.assertEqual(auth, 'Bearer TEST-KEY-NOT-A-REAL-CREDENTIAL')
            expected_model = 'internal-a' if '/internal' in path else 'chat-b'
            self.assertEqual(body['model'], expected_model)

            scope = next(s for s, prompt in PROMPTS.items() if prompt in body['messages'][0]['content'])
            prompt_body = json.loads(body['messages'][1]['content'])
            allowed = {
                'retrieve': {'terms', 'topics', 'excerpts', 'options'},
                'extract': {'terms', 'topics', 'excerpts', 'options'},
                'propose': {'terms', 'topics', 'excerpts', 'options'},
                'edit': {'terms', 'options'},
                'answer': {'terms', 'options'},
            }
            self.assertLessEqual(set(prompt_body.keys()), allowed[scope])
            outbound.append(json.dumps(body, ensure_ascii=False))

        wire = ' '.join(outbound)
        for forbidden in ('PRIVATE-', 'TEST-KEY', 'unitCost', 'agent-d11', 'Bearer'):
            self.assertNotIn(forbidden, wire)
        self.assertIn('Approved public evidence', wire)

    def test_failure_manual_and_scope(self):
        self.post('model/select', dict(service='lab', model='offline'), 'agent-d11')
        f = self.frozen()

        preview = self.post('interaction/preview',
                            dict(version=f['version'], target='agent-d11',
                                 text='甲方先报价，隐藏成本'),
                            'agent-d11')
        self.assertEqual(preview['modelStatus'], 'unavailable')

        self.assertTrue(any(b.get('model') == 'offline'
                            for _, _, b in self.mock.received))

        self.post('model/select', dict(service='lab', model='chat-a'), 'agent-d11')
        opts = self.post('model/options', {}, 'agent-d11')
        self.assertEqual(opts['choice'], ['lab', 'chat-a'])

    def test_restrict_fields_and_stop_on_failure(self):
        store = Evidence(self.root / 'policy.db', [], ROOT)
        cfg = json.loads((ROOT / 'examples/model-services.json').read_text('utf8'))
        cfg['interaction'].update(
            scopes=['edit'], fields=['terms'], failure='stop',
            services={'stop': dict(
                endpoint='http://127.0.0.1:' + str(self.mock.server_port),
                models=['offline'], keyEnv='COGAME_TEST_KEY')},
            default=['stop', 'offline'],
            exportableDigests=['PRIVATE-EXCERPT'])

        models = Models(cfg, store)

        # 'answer' scope not in policy scopes → returns disabled dict
        self.assertEqual(
            models.call('interaction', 'answer', 'agent-d11', text='收益是多少？'),
            {'status': 'disabled'})

        # 'edit' scope is allowed but model returns 503 + stop policy → ValueError
        os.environ['COGAME_TEST_KEY'] = 'TEST-KEY'
        with self.assertRaisesRegex(ValueError, '停止'):
            models.call('interaction', 'edit', 'agent-d11',
                        text='先报价 PRIVATE-SENTINEL')


if __name__ == '__main__':
    unittest.main()

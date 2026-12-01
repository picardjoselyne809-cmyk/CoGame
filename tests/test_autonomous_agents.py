import csv
import json
import tempfile
import unittest
from pathlib import Path

from co.agent_runtime import AgentRuntime
from co.evidence import Evidence
from co.memory import AgentMemory
from co.temporal import decision

ROOT = Path(__file__).resolve().parent.parent


class OfflineModels:
    def call(self, layer, scope, viewer, **kwargs):
        return {'status': 'disabled'}

    def extract(self, viewer, cards, **kwargs):
        return {'status': 'disabled'}


def role(actor='agent-d11'):
    return {'id': actor, 'entity': {'id': 'd11', 'name': '规划1'}, 'relations': [],
            'permissions': [{'from': 'r1', 'permission': 'act'}], 'visible': [],
            'task': {key: [] for key in ('goals', 'actions', 'costs', 'resources', 'constraints', 'partners', 'information', 'exit')}}


class AutonomousAgentTests(unittest.TestCase):
    def test_completed_or_result_sources_are_ignored(self):
        self.assertEqual(decision({'event_end_at': '2025-05-31'}, '2025-06-01')['status'], 'ignored')
        self.assertEqual(decision({'result_at': '2025-06-01'}, '2025-06-01')['status'], 'ignored')
        self.assertEqual(decision({'status': 'completed'}, '2025-06-01')['status'], 'ignored')
        self.assertEqual(decision({'status': 'planned'}, '2025-06-01')['status'], 'accepted')

    def test_memory_isolated_by_agent_task_and_run(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'var' / 'test-tmp') as folder:
            store = Evidence(Path(folder) / 'state.db', [], Path(folder))
            memory = AgentMemory(store)
            memory.remember('agent-d11', 'task-1', 'run-1', 'research', {'x': 1}, ['source-1'])
            memory.remember('agent-d12', 'task-1', 'run-1', 'research', {'x': 2}, ['source-2'])
            self.assertEqual(len(memory.read('agent-d11', 'task-1', 'run-1')), 1)
            self.assertEqual(memory.read('agent-d11', 'task-1', 'run-1')[0]['body']['x'], 1)
            self.assertEqual(memory.read('agent-d11', 'task-2', 'run-1'), [])
            with self.assertRaises(ValueError):
                memory.remember('agent-d11', 'task-1', 'run-1', 'research', {'x': 3}, [], temporal_status='ignored')

    def test_research_uses_role_scoped_sources_and_persists_memory(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'var' / 'test-tmp') as folder:
            root = Path(folder)
            with (root / 'facts.csv').open('w', encoding='utf8', newline='') as output:
                csv.writer(output).writerows([['主体', '指标', '时期', '值', '单位', '来源'],
                                              ['d11', '年度总支出', '2025', '120', '元', '本地资料']])
            catalog = [{'entity': 'd11', 'published': '2025-01-01', 'start': '2025-01-01', 'end': '2025-12-31',
                        'access': '*', 'topic': '财务', 'kind': '直接事实', 'field': '年度总支出',
                        'format': 'csv', 'path': 'facts.csv', 'source': '本地资料'}]
            store = Evidence(root / 'state.db', catalog, root)
            runtime = AgentRuntime(store, {'agent-d11': role()}, OfflineModels())
            result = runtime.research('agent-d11', 'task-1', 'run-1', '2025-06-01', ['财务'], '整理成本')
            self.assertEqual(result['role']['id'], 'agent-d11')
            self.assertTrue(result['evidence'])
            self.assertTrue(runtime.read_memory('agent-d11', 'task-1', 'run-1'))

    def test_collect_does_not_ingest_completed_event(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'var' / 'test-tmp') as folder:
            root = Path(folder)
            for name, value in (('live.csv', '10'), ('ended.csv', '99')):
                (root / name).write_text('主体,指标,时期,值,单位,来源\nd11,业务量,2025,' + value + ',件,' + name + '\n', encoding='utf8')
            base = {'entity': 'd11', 'published': '2025-01-01', 'start': '2025-01-01', 'end': '2025-12-31',
                    'access': '*', 'topic': '财务', 'kind': '直接事实', 'field': '业务量', 'format': 'csv'}
            catalog = [dict(base, path='live.csv', source='live'),
                       dict(base, path='ended.csv', source='ended', event_end_at='2025-05-31')]
            store = Evidence(root / 'state.db', catalog, root)
            cards, statuses = store.collect('agent-d11', 'd11', '2025-06-01', ['财务'])
            self.assertEqual([card['value'] for card in cards], [10])
            self.assertIn('ignored_temporal_end', [status['result'] for status in statuses])


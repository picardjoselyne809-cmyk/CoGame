import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from co.scenarios import catalog, research_plan, assessment
from co.solve import analyze
from co.agent_runtime import AgentRuntime
from co.evidence import Evidence
from co.search_provider import HttpJsonSearchProvider
from tests.test_autonomous_agents import OfflineModels, role

ROOT = Path(__file__).resolve().parent.parent
ID = 'cross-boundary-water-emergency'


def scenario():
    return dict(id=ID, version=1, evidenceMode='synthetic', modelScope='finite-abstraction',
                roleBindings={'agent-d11':'upstream-environment'})


class ScenarioTests(unittest.TestCase):
    def benchmark(self, name='static'):
        task=json.loads((ROOT / f'examples/benchmark-{name}.json').read_text('utf8'))
        task['scenario']=scenario()
        return task

    def test_case_name_does_not_select_algorithm(self):
        for name, method in [('static','pure-nash'),('bayes','pure-bayes-nash'),('tree','backward-induction')]:
            result=analyze(self.benchmark(name))
            self.assertEqual(result['method'],method,result)
            self.assertEqual(result['scenario']['evidenceMode'],'synthetic')

    def test_four_party_example_returns_multiple_equilibria(self):
        task=json.loads((ROOT/'examples/benchmark-water-synthetic.json').read_text('utf8'))
        result=analyze(task)
        self.assertEqual(result['method'],'pure-nash')
        self.assertEqual(result['structure']['jointActionCount'],16)
        self.assertEqual(len(result['solutions']),2)

    def test_calibration_requires_dimensions_and_independent_validation(self):
        task=self.benchmark(); task['scenario']['evidenceMode']='calibrated'
        self.assertEqual(analyze(task)['status'],'needs-input')
        evidence=[dict(dimension=d, sourceId='s', locator='section 2', caseId='case-a',purpose='calibration')
                  for d in catalog()[ID]['requiredEvidence']]
        task['scenario']['evidence']=evidence+[dict(sourceId='v',locator='section 3',caseId='case-a',purpose='validation')]
        self.assertTrue(any('验证案例' in m for m in analyze(task)['missing']))
        task['scenario']['evidence'][-1]['caseId']='case-b'
        self.assertEqual(analyze(task)['method'],'pure-nash')

    def test_dynamic_and_unknown_profiles_fail_closed(self):
        task=self.benchmark();task['scenario']['modelScope']='dynamic-physical'
        self.assertIsNone(analyze(task)['method'])
        task['scenario']['id']='unknown'
        self.assertEqual(analyze(task)['status'],'needs-input')
        with self.assertRaises(ValueError):research_plan(scenario(),'unbound')

    def test_private_dynamic_information_still_not_supported(self):
        task=self.benchmark('tree');task['game']['typeKnowledge']='private'
        self.assertEqual(analyze(task)['status'],'unsupported')

    def test_four_focuses_are_distinct_and_versioned(self):
        focuses=catalog()[ID]['researchRoles']
        self.assertEqual(len(focuses),4)
        self.assertEqual(len({tuple(r['terms']) for r in focuses.values()}),4)
        bad=scenario();bad['version']=99
        with self.assertRaises(ValueError):research_plan(bad,'agent-d11')

    def test_runtime_and_task_preserve_plan_and_unknown_authority(self):
        from co.tasks import Tasks
        with tempfile.TemporaryDirectory(dir=ROOT/'var/test-tmp') as folder:
            store=Evidence(Path(folder)/'state.db',[],Path(folder))
            roles={'agent-d11':role()}
            runtime=AgentRuntime(store,roles,OfflineModels())
            result=runtime.research('agent-d11','t','r','2026-11-26',['财务'],'研究',scenario())
            self.assertEqual(result['scenarioResearch']['focus'],'upstream-environment')
            self.assertEqual(result['proposal']['grants'],role()['permissions'])
            self.assertTrue(runtime.read_memory('agent-d11','t','r')[0]['body']['scenarioResearch'])
            tasks=Tasks(store,roles,[])
            definition=tasks.build('水污染','2026-11-26',{'scenario':scenario()})
            self.assertEqual(definition['scenario'],scenario())
            self.assertEqual(definition['actors'][0]['scenarioResearch']['focus'],'upstream-environment')

    def test_search_query_uses_public_profile_terms(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return b'[]'
        class Opener:
            def open(self,request,**kwargs):
                query=parse_qs(urlsplit(request.full_url).query)
                self.query=query
                return Response()
        opener=Opener()
        provider=HttpJsonSearchProvider('https://example.org/search')
        plan=research_plan(scenario(),'agent-d11')
        with patch('co.search_provider.build_opener',return_value=opener):
            provider.collect_research(None,'agent-d11','d11','2026-11-26',['财务'],plan)
        self.assertEqual(opener.query['focus'],['upstream-environment'])
        self.assertIn('溯源断源',opener.query['q'][0])
        self.assertNotIn('roleBindings',opener.query)


if __name__=='__main__':unittest.main()

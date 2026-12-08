import unittest
from copy import deepcopy
from co.research_timeline import validate_times,build_timeline
from co.research_pipeline import ResearchPipeline
from tests.test_research_pipeline import FakeSearch,FakeLLM,doc_fixture
import tests.test_research_pipeline as fixtures


class TimelineTests(unittest.TestCase):
    def source(self):
        text='本办法于2024年3月1日发布，自2024年4月1日起施行，于2025年6月1日废止。2024年8月11日18时30分完成通报。'
        return dict(id='d',url='https://example.gov.cn/a',published='2026-01-01',segments=[dict(locator='正文行1',text=text)])

    def test_lifecycle_and_event_times_are_distinct_and_future_publication_not_known(self):
        doc=self.source();rows=[]
        for kind,time in [('published','2024-03-01'),('effective','2024-04-01'),('repealed','2025-06-01'),('notified','2024-08-11T18:30')]:
            rows.append(dict(kind=kind,time=time,precision='minute' if 'T' in time else 'day',subject='办法A',sourceId='d',locator='正文行1',quote=doc['segments'][0]['text'],documentId='办法A-v1'))
        accepted,errors=validate_times(rows,[doc]);self.assertEqual(len(accepted),4);self.assertFalse(errors)
        timeline=build_timeline(accepted,[doc],'2024-12-31')
        self.assertEqual(len(timeline['rows']),4)
        self.assertFalse(any(r['knownAtCutoff'] for r in timeline['rows']))
        self.assertTrue(next(r for r in timeline['rows'] if r['kind']=='repealed')['afterCutoff'])

    def test_unstated_date_and_relative_date_rejected(self):
        doc=self.source();row=dict(kind='occurred',time='2023-08-11',subject='事件',sourceId='d',locator='正文行1',quote=doc['segments'][0]['text'])
        self.assertFalse(validate_times([row],[doc])[0])
        row['time']='当日';self.assertFalse(validate_times([row],[doc])[0])


class DirectedTests(unittest.TestCase):
    setUp=fixtures.ResearchTests.setUp
    def test_directed_child_preserves_completed_parent_and_owner(self):
        service=ResearchPipeline(self.store,self.roles,search=FakeSearch(),llm=FakeLLM(),reader=lambda u:doc_fixture(u))
        job=service.create(dict(description='测试县测试河跨界水污染',when='2025-01-01',shareDescription=True,allowSynthetic=True),'a',auto=False)
        for _ in range(20):job=service.advance(job['id'],'a')
        child=service.directed(dict(run=job['id'],directions=['versions','chronology'],question='补查正式通知'),'a',auto=False)
        self.assertNotEqual(child['id'],job['id']);self.assertEqual(child['parentRun'],job['id'])
        self.assertEqual(service.read(job['id'],'a')['status'],'completed')
        for _ in range(len(child['queue'])+4):child=service.advance(child['id'],'a')
        self.assertIn('timeline',child['report'])
        with self.assertRaises(ValueError):service.directed(dict(run=job['id'],directions=['versions']),'b',auto=False)
        with self.assertRaises(ValueError):service.directed(dict(run=job['id'],directions=['unknown']),'a',auto=False)

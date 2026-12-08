import json
import threading
import unittest
from unittest.mock import patch
from co.web_research import BaiduSearch, BraveSearch
from co.research_event import identify,matches
from co.research_pipeline import ResearchPipeline
from co.research_timeline import validate_times
from tests.test_research_pipeline import FakeLLM,FakeSearch,doc_fixture
import tests.test_research_pipeline as fixtures


class EventResearchTests(unittest.TestCase):
    setUp=fixtures.ResearchTests.setUp

    def test_pipeline_uses_supported_limit_with_real_search_adapters(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return json.dumps({'references':[{'url':'https://example.gov.cn/report','title':'测试河污染通报'}]}).encode()
        class Opener:
            def open(self,request,**kwargs):self.called=True;self.request=request;return Response()
        opener=Opener();opener.called=False
        with patch.dict('os.environ',{'BAIDU_SEARCH_API_KEY':'test-only','BRAVE_SEARCH_API_KEY':'test-only'}):
            providers=[BaiduSearch({'allowedDomains':['gov.cn']},opener),BraveSearch({'allowedDomains':['gov.cn']},lambda *args:(json.dumps({'web':{'results':[{'url':'https://example.gov.cn/report','title':'测试河污染通报'}]}}).encode(),'application/json'))]
            for provider in providers:
                service=ResearchPipeline(self.store,self.roles,search=provider,llm=FakeLLM(),reader=lambda u:doc_fixture(u))
                job=service.create(dict(description='测试县测试河水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
                job=service.advance(job['id'],'a')
                self.assertNotEqual(job['status'],'stopped')
                self.assertEqual(job['searches'][0]['statuses'][0]['code'],'read')
        self.assertTrue(opener.called)
        self.assertEqual(json.loads(opener.request.data)['resource_type_filter'][0]['top_k'],20)

    def test_abbreviated_place_names_keep_case_identity(self):
        event=identify('研究四川通江 — 陕西镇巴铁溪河跨界水体异常事件。')
        doc=dict(title='跨界联合执法',segments=[dict(text='陕西省汉中市镇巴县施工影响铁溪河，四川省通江县联合处置。')])
        self.assertTrue(matches(event,doc))
        self.assertFalse(matches(identify('荆州丹水河偷排问题，研究利益相关方'),dict(title='河南丹水河',segments=[dict(text='河南丹水河取水口')])))

    def test_long_brief_queries_remain_on_event_and_unrelated_case_stops(self):
        search=FakeSearch()
        service=ResearchPipeline(self.store,self.roles,search=search,llm=FakeLLM(),reader=lambda u:doc_fixture(u))
        description='研究四川通江 — 陕西镇巴铁溪河跨界水污染事件。'+('请根据公开资料研究治理措施。'*30)
        job=service.create(dict(description=description,when='2026-12-08',shareDescription=True),'a',auto=False)
        for _ in range(20):job=service.advance(job['id'],'a')
        self.assertEqual(job['status'],'stopped');self.assertFalse(job['queue']);self.assertFalse(job['claims'])
        self.assertTrue(all('铁溪河' in q and len(q)<180 and '不同地区事件调查案例' not in q for q in search.calls))
        self.assertIn('直接原文',job['stopReason']);self.assertIsNone(job['candidateModel'])
        self.assertTrue(job['endedAt']);self.assertIn('# 事件研究报告',service.read(job['id'],'a')['reportMarkdown'])
        with self.assertRaises(ValueError):service.control(dict(run=job['id'],action='resume'),'a')

    def test_policy_and_other_event_never_enter_current_chronology(self):
        service=ResearchPipeline(self.store,self.roles)
        job=service.create(dict(description='荆州丹水河水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
        job['documents']=[dict(id='news',url='https://example.gov.cn/n',title='丹水河处置',published='2026-12-02',publicationStatus='detected',digest='n',researchScope='event'),dict(id='law',url='https://example.gov.cn/l',title='应急办法',published='2020-01-01',publicationStatus='detected',digest='l',researchScope='policy')]
        def row(source,kind,subject):return dict(id=source+kind+subject,sourceId=source,kind=kind,time='2026-12-02',precision='day',subject=subject,url='https://example.gov.cn/'+source,quote='2026年12月2日已通报丹水河事件',knowledgeDate='2026-12-02')
        good=row('news','notified','丹水河污染通报')
        job['temporalRecords']=[good,dict(good,id='duplicate',caseId='another-id'),row('news','occurred','甘肃尾矿库事件'),row('law','effective','应急办法'),row('law','occurred','其他河流污染')]
        service.stop(job,'缺少关键行动成本，停止。')
        self.assertEqual(len(job['timeline']['rows']),1)
        self.assertEqual(job['policyAnalysis'][0]['lifecycle'][0]['kind'],'effective')
        self.assertNotIn('甘肃',service.read(job['id'],'a')['reportMarkdown'])

    def test_publication_metadata_is_not_an_administrative_report(self):
        doc=dict(id='d',url='https://example.gov.cn/n',segments=[dict(locator='1',text='来源：央视新闻客户端 时间：2026-12-02 14:48:18')])
        accepted,_=validate_times([dict(sourceId='d',locator='1',quote=doc['segments'][0]['text'],kind='reported',time='2026-12-02',subject='丹水河事件上报')],[doc])
        self.assertFalse(accepted)

    def test_running_is_persisted_before_slow_search(self):
        entered=threading.Event();release=threading.Event()
        class Slow:
            def search(self,*args,**kwargs):entered.set();release.wait(5);return []
        service=ResearchPipeline(self.store,self.roles,search=Slow())
        job=service.create(dict(description='荆州丹水河水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
        worker=threading.Thread(target=service.advance,args=(job['id'],'a'));worker.start()
        try:
            self.assertTrue(entered.wait(3));current=service.read(job['id'],'a')
            self.assertEqual(current['status'],'running');self.assertTrue(current['isRunning'])
        finally:release.set();worker.join(5)

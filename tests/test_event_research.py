import json
import threading
import unittest
from unittest.mock import patch
from co.web_research import BaiduSearch, BraveSearch
from co.web_research import fetch_public, PublicReadError
from urllib.parse import urlsplit
import gzip
from co.research_event import identify,matches
from co.research_pipeline import ResearchPipeline
from co.research_timeline import validate_times
from tests.test_research_pipeline import FakeLLM,FakeSearch,doc_fixture
import tests.test_research_pipeline as fixtures


class EventResearchTests(unittest.TestCase):
    setUp=fixtures.ResearchTests.setUp

    def test_hanjiang_entities_and_short_queries_match_official_article(self):
        text='武汉蔡甸 — 孝感汉川汉江船舶排污跨区域协同处置事件'
        event=identify(text)
        self.assertEqual(event['anchors'],['汉江'])
        self.assertEqual(event['places'],['武汉','蔡甸','孝感','汉川'])
        self.assertIn('蔡甸 汉川 汉江 船舶 排污',event['queries'])
        self.assertFalse(any('污跨区' in q or '川汉江' in q for q in event['queries']))
        doc=dict(title='跨域联动聚力治污 协同共护汉江碧水',segments=[dict(text='武汉市生态环境局蔡甸区分局联合孝感市生态环境局汉川市分局开展跨区域船舶排污隐患协同处置。')])
        self.assertTrue(matches(event,doc))
        self.assertFalse(matches(event,dict(title='河南丹水河',segments=[])))
        extracted=identify(text,dict(locations=['蔡甸','汉川','污跨区'],waterbodies=['川汉江','汉江']))
        self.assertEqual(extracted['anchors'],['汉江']);self.assertNotIn('污跨区',extracted['places'])

    def test_safe_redirect_and_gzip_reader(self):
        requests=[]
        class Response:
            def __init__(self,status,headers,data=b''):self.status,self.headers,self.data=status,headers,data
            def getheader(self,key,default=None):return self.headers.get(key,default)
            def read(self,*args):return self.data
        responses=[Response(302,{'Location':'https://second.gov.cn/article'}),Response(200,{'Content-Type':'text/plain','Content-Encoding':'gzip'},gzip.compress('官方正文'.encode()))]
        class Connection:
            def __init__(self,*args):self.response=responses.pop(0)
            def request(self,*args,**kwargs):requests.append(kwargs['headers'])
            def getresponse(self):return self.response
            def close(self):pass
        with patch('co.web_research.public_target',side_effect=lambda u:(urlsplit(u),'1.1.1.1')) as target,patch('co.web_research.PinnedHTTPS',Connection):
            data,mime=fetch_public('https://first.gov.cn/a',{'Authorization':'test-secret'})
        self.assertEqual(data,'官方正文'.encode());self.assertEqual(mime,'text/plain')
        self.assertGreaterEqual(target.call_count,3)
        self.assertNotIn('Authorization',requests[1])

    def test_redirect_to_private_address_is_rejected(self):
        class Response:
            status=302
            def getheader(self,*args):return 'https://127.0.0.1/private'
        class Connection:
            def __init__(self,*args):pass
            def request(self,*args,**kwargs):pass
            def getresponse(self):return Response()
            def close(self):pass
        with patch('co.web_research.public_target',side_effect=[(urlsplit('https://first.gov.cn/a'),'1.1.1.1'),ValueError('private')]),patch('co.web_research.PinnedHTTPS',Connection):
            with self.assertRaises(ValueError):fetch_public('https://first.gov.cn/a')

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

    def test_context_dates_and_unknown_year_survive_model_stop(self):
        from co.research_timeline import extract_event_dates
        doc=dict(id='news',url='https://example.gov.cn/n',researchScope='event',published=None,segments=[
            dict(locator='header',text='发布时间：2026-07-31 08:55'),
            dict(locator='intro',text='近日，蔡甸与汉川联合处置汉江船舶排污。'),
            dict(locator='body',text='7月21日，蔡甸分局发现汉江船舶排污，移交汉川。7月24日，企业对船舶实施处罚。')])
        rows=extract_event_dates([doc],'汉江船舶排污')
        self.assertEqual([r['time'] for r in rows],['2026-07-21','2026-07-24'])
        self.assertTrue(all('推定' in r['dateBasis'] for r in rows))
        invalid=dict(rows[0],time='2025-07-21',dateBasis='publication-context')
        self.assertFalse(validate_times([invalid],[doc])[0])
        doc['segments']=doc['segments'][2:]
        unknown=extract_event_dates([doc],'汉江船舶排污')
        self.assertEqual([r['time'] for r in unknown],['07-21','07-24'])
        self.assertTrue(all(r['precision']=='month-day' for r in unknown))
        service=ResearchPipeline(self.store,self.roles)
        job=service.create(dict(description='蔡甸汉川汉江船舶排污水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
        doc.update(title='本案报道',digest='news',publicationStatus='unknown')
        job['documents']=[doc];job['temporalRecords']=rows
        service.stop(job,'关键参数不足')
        self.assertEqual(len(job['timeline']['rows']),2)
        self.assertIn('日期依据',job['reportMarkdown'])

    def test_source_assessment_rejects_same_region_background(self):
        class SourceLLM(FakeLLM):
            supports_source=True
            def call(self,operation,payload):
                if operation=='source':return dict(status='ok',data=dict(category='background',quote=payload['document']['segments'][0]['text'],reason='年度工作方向，并非本案处置'))
                return super().call(operation,payload)
        service=ResearchPipeline(self.store,self.roles,search=FakeSearch(),llm=SourceLLM(),reader=lambda u:doc_fixture(u))
        job=service.create(dict(description='测试县测试河水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
        job=service.advance(job['id'],'a')
        self.assertFalse(job['documents']);self.assertFalse(job['claims'])
        self.assertEqual(job['searches'][0]['statuses'][0]['code'],'background')
        event=identify('武汉蔡甸 — 孝感汉川汉江船舶排污')
        for title in ('汉江武汉段通航管理规定','汉江禁捕','水污染典型案例','武汉市水生态环境保护规划'):
            self.assertFalse(matches(event,dict(title=title,segments=[dict(text='武汉蔡甸汉江船舶排污')])) )

    def test_date_context_cannot_override_direct_or_retrospective_date(self):
        from co.research_timeline import extract_event_dates
        doc=dict(id='d',url='https://example.gov.cn/a',researchScope='event',segments=[dict(locator='h',text='发布时间：2026-07-31'),dict(locator='b',text='近日回顾：2022年7月21日发现汉江排污。')])
        item=dict(sourceId='d',locator='b',quote=doc['segments'][1]['text'],kind='discovered',time='2026-07-21',subject='汉江污染',dateBasis='publication-context',contextQuote=doc['segments'][0]['text'],contextLocator='h')
        self.assertFalse(validate_times([item],[doc])[0])
        doc['segments'][1]['text']='2022年开展整治，7月21日发现汉江排污。'
        item['quote']='7月21日发现汉江排污。'
        self.assertFalse(validate_times([item],[doc])[0])
        doc['segments'][0]['text']='发布时间：2026-01-05'
        doc['segments'][1]['text']='近日，12月30日发现汉江排污。'
        rows=extract_event_dates([doc],'汉江污染')
        self.assertEqual(rows[0]['time'],'12-30')
        self.assertEqual(rows[0]['precision'],'month-day')
        doc['researchScope']='policy'
        self.assertFalse(extract_event_dates([doc],'汉江污染'))

    def test_claim_model_failure_keeps_independent_timeline(self):
        class ClaimsDown(FakeLLM):
            supports_source=True
            def call(self,operation,payload):
                if operation=='source':return dict(status='ok',data=dict(category='event',quote='测试县测试河水污染。',reason='直接处置报道'))
                return dict(status='provider-error',data={})
        def reader(url):
            doc,raw=doc_fixture(url)
            doc['segments']=[dict(locator='h',text='发布时间：2026-07-31'),dict(locator='body',text='近日，测试县测试河水污染。7月21日，部门发现排污并移交。')]
            return doc,raw
        service=ResearchPipeline(self.store,self.roles,search=FakeSearch(),llm=ClaimsDown(),reader=reader)
        job=service.create(dict(description='测试县测试河水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
        job=service.advance(job['id'],'a')
        self.assertEqual(job['status'],'stopped')
        self.assertFalse(job['queue'])
        self.assertEqual(job['timeline']['rows'][0]['time'],'2026-07-21')
        self.assertIn('推定',service.read(job['id'],'a')['reportMarkdown'])

    def test_public_connection_falls_back_and_keeps_tls_hostname(self):
        from co.web_research import PinnedHTTPS
        from unittest.mock import Mock
        conn=PinnedHTTPS('example.gov.cn','1.1.1.1');sock=Mock();tls=Mock();conn._context=Mock();conn._context.wrap_socket.return_value=tls
        with patch('co.web_research.socket.create_connection',side_effect=[TimeoutError(),sock]) as connect,patch('co.web_research.socket.getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',443))]):
            conn.connect()
        self.assertEqual(connect.call_count,2)
        conn._context.wrap_socket.assert_called_once_with(sock,server_hostname='example.gov.cn')
        self.assertIs(conn.sock,tls)

    def test_failed_source_is_not_read_repeatedly_and_waf_urls_deduplicate(self):
        from co.web_research import canonical_source_url
        url='https://www.hanchuan.gov.cn/report?id=12&COLLCC=123&LMCL=abc'
        self.assertEqual(canonical_source_url(url),'https://www.hanchuan.gov.cn/report?id=12')
        calls=[]
        def reader(url):calls.append(url);raise TimeoutError()
        service=ResearchPipeline(self.store,self.roles,search=FakeSearch(),llm=FakeLLM(),reader=reader)
        job=service.create(dict(description='测试县测试河水污染',when='2026-12-08',shareDescription=True),'a',auto=False)
        for _ in range(12):job=service.advance(job['id'],'a')
        self.assertEqual(len(calls),1)
        self.assertTrue(any(x['code']=='read-failed-cached' for search in job['searches'] for x in search['statuses']))
        self.assertEqual(job['status'],'stopped')
        child=service.directed(dict(run=job['id'],directions=['chronology']),'a',auto=False)
        self.assertFalse(child.get('sourceReadFailures'))
        service.advance(child['id'],'a')
        self.assertEqual(len(calls),2)

    def test_unrelated_local_policies_are_not_archived(self):
        from co.research_event import policy_relevant
        event=identify('武汉蔡甸 — 孝感汉川汉江船舶排污')
        for title in ('安康市汉江水质保护条例','汕尾市无废城市建设实施方案'):
            self.assertFalse(policy_relevant(event,dict(title=title,segments=[dict(text='本市实施本条例。')])) )
        self.assertTrue(policy_relevant(event,dict(title='中华人民共和国水污染防治法',segments=[])))
        self.assertTrue(policy_relevant(event,dict(title='蔡甸区应急预案',segments=[])))

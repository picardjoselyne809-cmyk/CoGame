import json
import os
import unittest
from unittest.mock import patch
from co.web_research import BaiduSearch,create_public_search,public_sources_config


class BaiduTests(unittest.TestCase):
    def test_request_and_normalization(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,*args):return json.dumps({'references':[{'url':'https://www.mee.gov.cn/a','title':'官方原文'}, {'url':'https://evil.example/a'}]}).encode()
        class Opener:
            def open(self,req,**kwargs):
                self.request=req
                return Response()
        opener=Opener()
        with patch.dict(os.environ,{'BAIDU_SEARCH_API_KEY':'test-secret'}):
            rows=BaiduSearch({'allowedDomains':['gov.cn']},opener).search('水污染',2)
        self.assertEqual(len(rows),1)
        body=json.loads(opener.request.data)
        self.assertEqual(body['search_source'],'baidu_search_v2')
        self.assertEqual(body['resource_type_filter'][0]['top_k'],10)
        self.assertNotIn('search_filter',body)
        self.assertNotIn('test-secret',opener.request.full_url)
        self.assertEqual(rows[0]['provider'],'baidu')

    def test_factory(self):
        cfg=public_sources_config({'webResearch':{'provider':'baidu'}})
        self.assertIsInstance(create_public_search(cfg),BaiduSearch)

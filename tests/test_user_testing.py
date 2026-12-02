import tempfile
import unittest
from pathlib import Path
from co.evidence import Evidence
from co.user_testing import UserTesting


class Research:
    def read(self,rid,viewer):
        if viewer!='owner':raise ValueError('访问拒绝')
        return dict(id=rid,status='needs-input',description='公开事件',modelGaps=['缺事件成本'],result=None)


class TestingTests(unittest.TestCase):
    def test_journal_snapshot_case_and_isolation(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            store=Evidence(Path(folder)/'db',[],folder);testing=UserTesting(store,Research())
            request=dict(tester='组员A',title='<script>事件</script>',description='跨区域水污染',asOf='2026-01-01',expected='缺少成本应说明',sources='https://www.gov.cn/test',publicOnly=True)
            test=testing.handle('create',request,'owner');tid=test['id']
            with self.assertRaises(ValueError):testing.handle('read',dict(test=tid),'other')
            with self.assertRaises(ValueError):testing.handle('promote',dict(test=tid),'owner')
            testing.record_request(tid,'owner','/research/start',200,dict(id='run1',apiKey='secret',description='should-not-log'))
            testing.handle('attach',dict(test=tid,run='run1'),'owner')
            testing.handle('note',dict(test=tid,step='成本',expected='列缺口',actual='已列出',severity='observation',reproduction='读取研究run1'),'owner')
            testing.handle('finish',dict(test=tid,outcome='partial',summary='有缺口，未校准'),'owner')
            candidate=testing.handle('promote',dict(test=tid),'owner')
            self.assertEqual(candidate['reviewStatus'],'unreviewed')
            self.assertEqual(testing.handle('promote',dict(test=tid),'owner')['id'],candidate['id'])
            self.assertEqual(len(testing.handle('list',{},'other')['tests']),0)
            exported=testing.handle('export',dict(test=tid),'owner')
            self.assertEqual(len(exported['events']),5)
            self.assertNotIn('secret',str(exported));self.assertNotIn('should-not-log',str(exported))
            self.assertEqual(exported['events'][2]['snapshot']['modelGaps'],['缺事件成本'])
            reopened=UserTesting(store,Research())
            self.assertEqual(len(reopened.handle('list',{},'owner')['cases']),1)
            request['sourceCase']=candidate['id'];request['tester']='组员B'
            self.assertNotEqual(reopened.handle('create',request,'owner')['id'],tid)

    def test_rejects_sensitive_source_urls_and_unconfirmed_cases(self):
        root=Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory(dir=root/'var/test-tmp') as folder:
            testing=UserTesting(Evidence(Path(folder)/'db',[],folder),Research())
            for url in ('javascript:alert(1)','https://user:secret@example.com','https://example.com?key=secret'):
                with self.assertRaises(ValueError):testing.sources(url)
            with self.assertRaises(ValueError):testing.handle('create',{},'owner')

import base64
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from http.server import SimpleHTTPRequestHandler, HTTPServer
from functools import partial
from urllib.request import Request, urlopen

from co.evidence import Evidence
from co.inputs import parse
from co.search_provider import SearchBatch

ROOT = Path(__file__).resolve().parent.parent


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        config = json.loads((ROOT / 'examples/regions.json').read_text('utf8'))
        for unit in config['units']:
            if unit['id'] in ('d11', 'd21'):
                unit['name'] = '同名部门'
        filename = directory / 'model.json'
        filename.write_text(json.dumps(config), 'utf8')
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / 'server.py'), '--port', '0',
             '--config', str(filename),
             '--db', str(directory / 'test.db'),
             '--catalog', str(ROOT / 'fixtures/catalog.json')],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)
        self.url = self.proc.stdout.readline().strip()
        self.tokens = dict(self.proc.stdout.readline().split() for _ in range(4))

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()

    def post(self, path, p, viewer='agent-d12'):
        data = dict(target='agent-d11', when='2025-06-01', topics=['财务'])
        data.update(p)
        req = Request(self.url + '/' + path, json.dumps(data).encode(),
                      headers={'Authorization': 'Bearer ' + self.tokens[viewer]})
        with urlopen(req) as response:
            return json.load(response)

    def test_retrieval(self):
        r = self.post('confirm', {'viewer': 'agent-d11'})
        self.assertEqual(r['role']['entity']['name'], '同名部门')
        self.assertEqual(len(r['evidence']), 2)
        self.assertEqual(r['fields'][0]['status'], '来源冲突，待核实')
        self.assertTrue(r['gaps'][0]['missing'])

        text = json.dumps(r, ensure_ascii=False)
        for hidden in ('限制传阅标题', '同名机构测试报告', '未来报告', '20000'):
            self.assertNotIn(hidden, text)

        owner = self.post('confirm', {}, 'agent-d11')
        self.assertIn('限制传阅标题', json.dumps(owner, ensure_ascii=False))

        other = self.post('confirm', {'target': 'agent-d21'}, 'agent-d21')
        self.assertEqual(other['role']['entity']['name'], '同名部门')
        self.assertEqual([c['value'] for c in other['evidence']], [32000])

        self.assertFalse(self.post('confirm', {'when': '2026-01-01'})['evidence'])

    def test_import(self):
        data = dict(filename='internal.csv', published='2025-01-01', topic='财务',
                    field='财务指标', kind='直接事实')
        raw = (ROOT / 'fixtures/report-a.csv').read_bytes()
        data['data'] = base64.b64encode(raw + b'd11,broken\n').decode()
        invalid = self.post('preview', data)
        self.assertTrue(invalid['errors'])
        self.assertIsNone(invalid['ticket'])

        data['data'] = base64.b64encode(raw).decode()
        preview = self.post('preview', data)
        self.assertNotIn('internal.csv', str(self.post('confirm', {})))
        self.post('import', {'ticket': preview['ticket']})
        self.assertIn('internal.csv', str(self.post('confirm', {})))
        self.assertNotIn('internal.csv', str(self.post('confirm', {}, 'agent-d11')))

    def test_search_provider_contract_can_be_replaced(self):
        class StubProvider:
            name = 'stub'

            def collect(self, store, viewer, entity, when, topics):
                return SearchBatch([], [dict(source='stub', provider=self.name,
                                             code='ok', result='适配器已调用', count=0)])

        with tempfile.TemporaryDirectory() as folder:
            store = Evidence(Path(folder) / 'data.db', [], ROOT, provider=StubProvider())
            cards, statuses = store.collect('agent-d11', 'd11', '2025-06-01', ['财务'])
            self.assertEqual(cards, [])
            self.assertEqual(statuses[0]['provider'], 'stub')
            self.assertEqual(statuses[0]['code'], 'ok')


class Formats(unittest.TestCase):
    def test_binary_formats(self):
        try:
            from reportlab.pdfgen.canvas import Canvas
            from docx import Document
            from openpyxl import Workbook
        except ImportError:
            self.skipTest('optional binary-format libraries not installed')

        buf = io.BytesIO()
        pdf = Canvas(buf)
        pdf.drawString(50, 700, 'Annual report')
        pdf.save()
        self.assertIn('Annual report', parse('pdf', buf.getvalue(), 'd11')[0][0]['quote'])

        buf = io.BytesIO()
        doc = Document()
        doc.add_paragraph('年度报告')
        doc.save(buf)
        self.assertEqual(parse('docx', buf.getvalue(), 'd11')[0][0]['locator'], '段落1')

        buf = io.BytesIO()
        wb = Workbook()
        for line in (ROOT / 'fixtures/report-a.csv').read_text('utf8').splitlines():
            wb.active.append(line.split(','))
        wb.save(buf)
        rows, errors = parse('xlsx', buf.getvalue(), 'd11')
        self.assertFalse(errors)
        self.assertEqual(rows[0]['value'], 12000)

    def test_http_catalog(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        (directory / 'report-a.csv').write_bytes((ROOT / 'fixtures/report-a.csv').read_bytes())

        handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
        server = HTTPServer(('127.0.0.1', 0), handler)
        Thread(target=server.serve_forever, daemon=True).start()

        source = json.loads((ROOT / 'fixtures/catalog.json').read_text('utf8'))[0]
        source['url'] = 'http://127.0.0.1:' + str(server.server_port) + '/report-a.csv'

        with tempfile.TemporaryDirectory() as folder:
            store = Evidence(Path(folder) / 'data.db', [source], ROOT)
            cards, status = store.collect('agent-d12', 'd11', '2025-06-01', ['财务'])
            self.assertEqual(cards[0]['value'], 12000)
            self.assertEqual(status[0]['result'], '已检索')
            self.assertEqual(store.preview('agent-d12', 'd11', '2025-06-01', dict(url=source['url']))[0], cards)

            (directory / 'search.json').write_text(json.dumps([
                source,
                dict(source, access=['agent-d11'], source='private', url='http://invalid.test')
            ]), 'utf8')
            store.catalog = [dict(source, index=source['url'].replace('report-a.csv', 'search.json'))]

            indexed, status = store.collect('agent-d12', 'd11', '2025-06-01', ['财务'])
            self.assertEqual(indexed, cards)
            self.assertEqual(status[0]['count'], 1)

        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    unittest.main()

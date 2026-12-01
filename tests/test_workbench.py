"""Repeat both browser journeys. Optionally save results with COGAME_ACCEPTANCE_OUTPUT."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from http.server import HTTPServer,BaseHTTPRequestHandler
import unittest
from test_evidence import ROOT


class Offline(BaseHTTPRequestHandler):
    def do_POST(self):
        self.send_error(503)

    def log_message(self,*args):
        pass


class BrowserAcceptance(unittest.TestCase):
    def test_two_scenarios(self):
        stub=HTTPServer(('127.0.0.1',0),Offline)
        Thread(target=stub.serve_forever,daemon=True).start()
        self.addCleanup(stub.server_close)
        self.addCleanup(stub.shutdown)
        cases=[('public','regions','区域规划与执行部门如何分配联合项目预算？','联合申请奖励',8,10),
               ('enterprise','enterprise','事业群如何报价并协商有限产能？','产能承诺补贴',7,9)]
        for name,config,brief,label,base,new in cases:
            with self.subTest(scenario=name),tempfile.TemporaryDirectory() as temp:
                cfg=json.loads((ROOT/'examples/model-services.json').read_text('utf8'))
                cfg['interaction']['services']['local']['endpoint']=f'http://127.0.0.1:{stub.server_port}/offline'
                cfg['interaction']['default']=['local','chat-model']
                models=Path(temp)/'models.json'
                models.write_text(json.dumps(cfg),'utf8')
                proc=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--config',str(ROOT/f'examples/{config}.json'),
                     '--catalog',str(ROOT/f'fixtures/task-{name}.json'),'--model-config',str(models),
                     '--db',str(Path(temp)/'state.db'),'--port','0'],stdout=subprocess.PIPE,text=True)
                try:
                    url=proc.stdout.readline().strip()
                    tokens=dict(proc.stdout.readline().split() for _ in range(4))
                    dest=os.environ.get('COGAME_ACCEPTANCE_OUTPUT')
                    if dest:
                        Path(dest).mkdir(parents=True,exist_ok=True)
                    options=dict(url=url,tokens=tokens,scenario=name,description=brief,label=label,baseRate=base,newRate=new,
                                 output=str(Path(dest)/f'{name}.json') if dest else None)
                    subprocess.run(['node',str(ROOT/'tests/test_workbench_ui.cjs')],input=json.dumps(options),text=True,check=True,timeout=100)
                finally:
                    proc.terminate()
                    proc.wait(timeout=10)
                    proc.stdout.close()

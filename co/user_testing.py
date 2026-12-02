"""Append-only user testing journal and explicitly unreviewed case candidates."""
from datetime import datetime, timezone
import json
from urllib.parse import urlsplit
from uuid import uuid4
from co.evidence import require, day


def now():return datetime.now(timezone.utc).isoformat()


def field(p,key,limit=4000,required=False):
    value=p.get(key,'')
    require(isinstance(value,str) and len(value)<=limit and (not required or value.strip()),f'{key} 内容为空或过长')
    return value.strip()


class UserTesting:
    def __init__(self,store,research):
        self.store,self.research=store,research
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS user_tests(id TEXT PRIMARY KEY,owner TEXT,body TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS user_test_events(id INTEGER PRIMARY KEY AUTOINCREMENT,test TEXT,body TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS case_candidates(id TEXT PRIMARY KEY,owner TEXT,test TEXT UNIQUE,body TEXT)')

    def load(self,tid,viewer):
        with self.store.connection() as c:row=c.execute('SELECT owner,body FROM user_tests WHERE id=?',(tid,)).fetchone()
        require(row and row[0]==viewer,'没有此测试记录的访问权限')
        return json.loads(row[1])

    def event(self,tid,viewer,kind,data):
        self.load(tid,viewer)
        with self.store.connection() as c:
            c.execute('INSERT INTO user_test_events(test,body) VALUES (?,?)',(tid,json.dumps(dict(time=now(),kind=kind,**data),ensure_ascii=False)))

    def sources(self,text):
        lines=[x.strip() for x in text.splitlines() if x.strip()]
        require(len(lines)<=20,'最多记录20个来源网址')
        for url in lines:
            parts=urlsplit(url)
            require(parts.scheme in ('http','https') and parts.hostname and not parts.username and not parts.password and not parts.query and not parts.fragment,'来源须为不含凭证、查询参数的公开网页网址')
        return lines

    def handle(self,op,p,viewer):
        if op=='list':
            with self.store.connection() as c:
                rows=c.execute('SELECT body FROM user_tests WHERE owner=? ORDER BY rowid DESC LIMIT 300',(viewer,)).fetchall()
                cases=c.execute('SELECT body FROM case_candidates WHERE owner=? ORDER BY rowid DESC LIMIT 300',(viewer,)).fetchall()
            return dict(tests=[json.loads(r[0]) for r in rows],cases=[json.loads(r[0]) for r in cases])
        if op=='create':
            require(p.get('publicOnly') is True,'请确认只记录公开案例与测试反馈，不含密码或个人敏感资料')
            body=dict(id=uuid4().hex,tester=field(p,'tester',80,True),title=field(p,'title',200,True),
                      description=field(p,'description',2000,True),asOf=day(p['asOf']),
                      expected=field(p,'expected',4000,True),sources=self.sources(field(p,'sources',8000)),
                      createdAt=now(),status='testing',sourceCase=None)
            if p.get('sourceCase'):
                with self.store.connection() as c:row=c.execute('SELECT body FROM case_candidates WHERE id=? AND owner=?',(p['sourceCase'],viewer)).fetchone()
                require(row,'案例候选不存在');body['sourceCase']=p['sourceCase']
            with self.store.connection() as c:c.execute('INSERT INTO user_tests VALUES (?,?,?)',(body['id'],viewer,json.dumps(body,ensure_ascii=False)))
            self.event(body['id'],viewer,'created',{})
            return body
        tid=field(p,'test',80,True);body=self.load(tid,viewer)
        if op=='read' or op=='export':
            with self.store.connection() as c:rows=c.execute('SELECT id,body FROM user_test_events WHERE test=? ORDER BY id',(tid,)).fetchall()
            return dict(schema='cogame.user-test.v1',test=body,events=[dict(seq=r[0],**json.loads(r[1])) for r in rows],
                        attribution='测试者代号为自填；共用账号不能认证真实操作者身份。')
        if op=='note':
            require(p.get('severity') in ('observation','minor','major','blocking'),'请选择有效的问题影响程度')
            self.event(tid,viewer,'feedback',dict(step=field(p,'step',200,True),expected=field(p,'expected',4000,True),
                actual=field(p,'actual',4000,True),severity=field(p,'severity',40,True),
                reproduction=field(p,'reproduction',4000,True)))
        elif op=='attach':
            job=self.research.read(field(p,'run',80,True),viewer)
            snapshot={k:job.get(k) for k in ('id','status','description','asOf','scenario','stage','claims','documents','temporalRecords','modelGaps','candidateModel','result','report')}
            require(len(json.dumps(snapshot))<=2_000_000,'研究快照过大，请导出研究报告并在反馈中记录编号')
            self.event(tid,viewer,'research-snapshot',dict(run=job['id'],snapshot=snapshot))
        elif op=='finish':
            outcome=field(p,'outcome',40,True)
            require(outcome in ('pass','partial','blocked'),'请选择通过、部分通过或阻塞')
            self.event(tid,viewer,'assessment',dict(outcome=outcome,summary=field(p,'summary',6000,True)))
            body['status']=outcome
            with self.store.connection() as c:c.execute('UPDATE user_tests SET body=? WHERE id=?',(json.dumps(body,ensure_ascii=False),tid))
        elif op=='promote':
            require(body['status']!='testing','请先保存本轮测试结论')
            candidate=dict(id=uuid4().hex,test=tid,title=body['title'],description=body['description'],
                           asOf=body['asOf'],sources=body['sources'],reviewStatus='unreviewed',
                           createdAt=now(),notice='用户测试案例候选；不代表事实已核验、参数已校准或算法结论正确。')
            with self.store.connection() as c:
                c.execute('INSERT OR IGNORE INTO case_candidates VALUES (?,?,?,?)',(candidate['id'],viewer,tid,json.dumps(candidate,ensure_ascii=False)))
                row=c.execute('SELECT body FROM case_candidates WHERE test=? AND owner=?',(tid,viewer)).fetchone()
            return json.loads(row[0])
        else:raise ValueError('未知测试操作')
        return self.handle('read',dict(test=tid),viewer)

    def record_request(self,tid,viewer,path,status,content):
        if not tid or not viewer or path.startswith('/testing/'):return
        if not path.startswith(('/research/','/task/','/workbench/','/interaction/','/agent/')):return
        detail=dict(path=path,status=status)
        if isinstance(content,dict):
            for key in ('id','run','version','status','stage'):
                value=content.get(key)
                if isinstance(value,(str,int)) and len(str(value))<100:detail[key]=value
        self.event(tid,viewer,'request',detail)

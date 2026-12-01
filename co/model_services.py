"""Two server-owned model policies. Only these projections can cross the HTTP boundary."""
import json
import os
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from co.evidence import NoRedirect, TOPICS, require

SCOPES={'internal':{'retrieve','extract','propose'},'interaction':{'edit','answer'}}
FIELDS={'retrieve':{'topics','terms'},'extract':{'excerpts'},'propose':{'excerpts','options'},
        'edit':{'terms'},'answer':{'terms','options'}}
PROMPTS={
    'retrieve':'按相关性返回主题序号数组 order；不得新增主题。',
    'extract':'从公开原文中选择证据，返回 index 和 field（职责、目标、约束之一）。',
    'propose':'按公开原文选择可供审阅的动作编号，返回 index。无依据返回 null。',
    'edit':'从请求词汇提取修改意图，返回 operations 数组，只允许 first 和 hideCost。',
    'answer':'选择与问题对应的引用类别编号，返回 index。不得生成数值或结论。'}
VOCAB=('先','优先','首先','报价','申请','成本','其他方','看不到','不可见','隐藏','保密','私有',
       '收益','事件','动作','指标','证据','退出','组织','历史','政策','财务','绩效','发展','检索')
from co.scenarios import catalog as scenario_catalog
VOCAB += tuple(dict.fromkeys(term for p in scenario_catalog().values()
                             for role in p['researchRoles'].values() for term in role['terms']))


def terms(text):
    return [w for w in VOCAB if w in text]


class Models:
    def __init__(self, config,store):
        self.config=config or {}
        self.store=store
        for layer in SCOPES:
            policy=self.config.get(layer,{})
            require(set(policy.get('scopes',[]))<=SCOPES[layer],'服务调用范围越界')
            require(set(policy.get('fields',[]))<=set.union(*(FIELDS[s] for s in SCOPES[layer])),'不允许的外发字段')
            require(policy.get('failure','manual') in ('manual','stop'),'未知失败策略')
            for service in policy.get('services',{}).values():
                url=urlsplit(service['endpoint'])
                require(not url.username and not url.password and not url.query and not url.fragment and
                        (url.scheme=='https' or url.scheme=='http' and url.hostname in ('localhost','127.0.0.1','::1')),
                        '模型服务需要 HTTPS 或本机地址')
                require(service.get('models') and all(isinstance(m,str) and m for m in service['models']),'需要模型名单')
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS model_preferences(viewer TEXT PRIMARY KEY, choice TEXT)')

    def options(self,viewer):
        p=self.config.get('interaction',{})
        return dict(services={k:v['models'] for k,v in p.get('services',{}).items()},choice=self.choice('interaction',viewer),
                    deploymentDisabled=bool(self.store.boundary and not self.store.boundary.cfg['externalModels']))

    def choose(self,viewer,service,model):
        if service is not None:
            require(model in self.config.get('interaction',{}).get('services',{}).get(service,{}).get('models',[]),'服务或模型未获准')
        choice=[service,model] if service else None
        with self.store.connection() as c:
            c.execute('INSERT OR REPLACE INTO model_preferences VALUES (?,?)',(viewer,json.dumps(choice)))
        return self.options(viewer)

    def choice(self,layer,viewer):
        p=self.config.get(layer,{})
        selection=p.get('default')
        if layer=='interaction':
            with self.store.connection() as c:
                row=c.execute('SELECT choice FROM model_preferences WHERE viewer=?',(viewer,)).fetchone()
            if row:
                selection=json.loads(row[0])
        if selection and selection[1] in p.get('services',{}).get(selection[0],{}).get('models',[]):
            return selection
        return None

    def call(self,layer,scope,viewer,*,text='',topics=(),cards=(),options=(),cutoff_time=''):
        require(scope in SCOPES[layer],'层级与操作不匹配')
        boundary=self.store.boundary
        if boundary and not boundary.cfg['externalModels']:
            return {'status':'deployment-disabled'}
        policy=self.config.get(layer,{})
        selected=self.choice(layer,viewer)
        if not selected or scope not in policy.get('scopes',[]):
            return {'status':'disabled'}
        approved=set(policy.get('exportableDigests',[]))
        # An ACL permitting user access alone does not authorize external transmission.
        public=[c for c in cards if c.get('access')=='*' and c.get('digest') in approved
                and c.get('field') in ('职责','动作','actions','目标','约束','政策制度')]
        source=[c['quote'][:1000] for c in public[:12]]
        fields=set(policy.get('fields',[])) & FIELDS[scope]
        payload={}
        if 'excerpts' in fields:
            payload['excerpts']=source
        if 'topics' in fields:
            payload['topics']=[t for t in topics if t in TOPICS]
        if 'terms' in fields:
            payload['terms']=terms(text)
        if 'options' in fields:
            # No raw role/task/action names, balances, parameters, messages or user text.
            allowed={'latest','earliest','all'} if scope=='answer' else set()
            payload['options']=[v if v in allowed else terms(v) or ['action'] for v in options[:64]]
        if scope=='extract' and not payload.get('excerpts'):
            return {'status':'no-exportable-input'}
        if not any(payload.values()):
            return {'status':'no-exportable-input'}
        service=self.config[layer]['services'][selected[0]]
        if boundary:
            require(urlsplit(service['endpoint']).scheme=='https','部署模式的模型传输需要 HTTPS')
            boundary.audit('model-egress',dict(layer=layer,scope=scope,viewer=viewer,fields=sorted(payload)))
        try:
            headers={'Content-Type':'application/json'}
            if service.get('keyEnv'):
                key=os.environ[service['keyEnv']]
                headers['Authorization']='Bearer '+key
            temporal = f' 当前任务时间边界为 {cutoff_time}；不得使用该时间边界前已结束或已产生结果的事件。' if cutoff_time else ''
            body={'model':selected[1],'messages':[{'role':'system','content':PROMPTS[scope]+temporal+' 仅返回 JSON 对象。'},
                   {'role':'user','content':json.dumps(payload,ensure_ascii=False)}]}
            if service.get('jsonMode') is True:
                body['response_format']={'type':'json_object'}
            if service.get('thinking') in ('disabled','enabled'):
                body['thinking']={'type':service['thinking']}
            req=Request(service['endpoint'],json.dumps(body).encode(),headers=headers)
            with build_opener(NoRedirect()).open(req,timeout=min(120,max(1,float(service.get('timeoutSeconds',5))))) as r:
                raw=r.read(65537)
            require(len(raw)<=65536,'响应过大')
            answer=json.loads(json.loads(raw)['choices'][0]['message']['content'])
            require(isinstance(answer,dict),'响应无效')
            return {'status':'ok','data':answer,'sourceIds':[c['id'] for c in public[:12]] if 'excerpts' in payload else []}
        except Exception:
            if policy.get('failure')=='stop':
                raise ValueError('模型调用失败，本次辅助操作已停止') from None
            return {'status':'unavailable'}

    def extract(self,viewer,cards,*,cutoff_time=''):
        result=self.call('internal','extract',viewer,cards=cards,cutoff_time=cutoff_time)
        data=result.get('data',{})
        idx=data.get('index')
        if type(idx) is int and 0<=idx<len(result.get('sourceIds',[])) and data.get('field') in ('职责','目标','约束'):
            return dict(status='待确认推断',basis=result['sourceIds'][idx],field=data['field'])
        return dict(status='invalid-model-output' if result['status']=='ok' else result['status'])

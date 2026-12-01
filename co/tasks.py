"""Task proposals and immutable, audience-scoped experiment definitions."""
import json
from copy import deepcopy
from hashlib import sha256
from math import isfinite
from uuid import uuid4
from co.evidence import TOPICS, day, require
from co.scenarios import profile, research_plan

SECTIONS = ('goals','actions','costs','resources','constraints','partners','information','exit')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',',':'))


def proposal(role, brief, hints, cards):
    actor = role['id']
    grant = next(iter(role['permissions']), {})
    action = dict(id=actor+'.propose', label='就“'+brief+'”提出'+role['entity']['name']+'方案',
                  issuer=grant.get('from'), permission=grant.get('permission'), after=[],
                  effects=[dict(state=actor+'.proposal',op='set',value='submitted')], observers=[actor])
    candidates=[]
    for c in cards:
        if c['access']=='*' and c['field'] in ('动作','actions') and isinstance(c['value'],str):
            candidates.append(dict(action,id=actor+'.'+c['id'][:12],label=c['value']))
    defaults = dict(goals=[brief], actions=candidates or [action], costs=[dict(parameter=actor+'.cost')],
                    resources=[], constraints=[], partners=[],
                    information=[], exit=['退出本次协商'])
    result={}
    unspecified=[]
    for key in SECTIONS:
        values=hints.get(key,defaults[key])
        require(isinstance(values,list),key+' 应为数组')
        origin='task:/assumptions/proposals/'+actor+'/'+key if key in hints else 'role:/'+actor
        result[key]=[dict(value=v,status='待确认推断',basis=[],origin=origin) for v in values]
        if key in ('goals','actions','resources','constraints','partners') and key not in hints:
            unspecified.append(key)
    # Extract only explicit section matches. Keep the original kind and ACL.
    notes=[]
    for c in cards:
        notes.append(dict(field=c['field'],value=c['value'],kind=c['kind'],basis=c['id'],
                          access=c['access'],period=c.get('period'),unit=c.get('unit')))
        if c['field'] in ('职责','目标','约束','成本','资源','所需信息'):
            notes[-1]['proposedSection']={'职责':'goals','目标':'goals','约束':'constraints',
                '成本':'costs','资源':'resources','所需信息':'information'}[c['field']]
            notes[-1]['status']='待确认推断'
        if c['field'] in ('动作','actions') and c['access']!='*' and 'actions' not in hints:
            notes[-1]['actionCandidate']=dict(action,id=actor+'.'+c['id'][:12],label=c['value'])
        for item in result.get(c['field'],[]):
            if c['access']=='*' and item['value']==c['value'] and c['kind']=='直接事实':
                item.update(status='有直接证据',basis=[c['id']])
    return dict(actor=actor,entity=role['entity'],relations=role['relations'],grants=role['permissions'],proposal=result,
                evidence=cards,notes=notes,unspecified=unspecified,
                roleInputs={k:v for k,v in {'information':role['visible'],**role['task']}.items()
                            if k in SECTIONS and k not in hints and v})


def values(actor, key):
    return [x['value'] for x in actor['proposal'][key]]


def number(x):
    return type(x) in (int,float) and isfinite(x)


def integrate(definition):
    actors=definition['actors']
    roster={a['actor'] for a in actors}
    problems=[]
    def ask(code, detail):
        problems.append(dict(code=code,question=detail))
    actions={}
    allocated={}
    pools={r['id']:r for r in definition['resources']}
    require(len(pools)==len(definition['resources']), '共享资源 ID 重复')
    for pool in pools.values():
        require(pool.get('capacity') is None or number(pool['capacity']) and pool['capacity']>=0,'资源容量无效')
    for actor in actors:
        aid=actor['actor']
        prompts={'goals':'以哪项指标和方向衡量目标','actions':'哪种具体动作能改变任务状态',
                 'resources':'需要哪种共享资源及多少份额','constraints':'哪些可检验的条件限制行动',
                 'partners':'是否需要其他角色回应，若需要由谁回应'}
        for field in actor['unspecified']:
            ask('scope',f'{aid}：{prompts[field]}？')
        for k in ('goals','actions','exit'):
            if not values(actor,k):
                ask('missing',f'{aid} 的 {k} 应如何定义？')
        for a in values(actor,'actions'):
            if not isinstance(a,dict) or not isinstance(a.get('id'),str) or a['id'] in actions:
                ask('action',f'{aid} 的动作需要唯一 ID、执行权限和状态变化，应如何定义？')
                continue
            actions[a['id']]=(aid,a)
            if not any(g['from']==a.get('issuer') and g['permission']==a.get('permission') for g in actor['grants']):
                ask('permission',f"{aid} 的 {a['id']} 由谁授予 {a.get('permission')} 权限？")
            if not a.get('effects') or not a.get('observers') or not set(a['observers'])<=roster:
                ask('transition',f"{a['id']} 改变哪些状态，由哪些有效主体观察？")
            for effect in a.get('effects',[]):
                if not effect.get('state') or effect.get('op') not in ('set','add') or 'value' not in effect:
                    ask('transition',f"{a['id']} 的状态变量、更新操作及数值是什么？")
        for claim in values(actor,'resources'):
            if not isinstance(claim,dict) or 'pool' not in claim or 'amount' not in claim:
                ask('allocation',f'{aid} 的申请应计入哪个资源池，数量是多少？')
                continue
            pool=claim['pool']
            require(number(claim['amount']) and claim['amount']>=0,'资源申请量应为非负数')
            allocated[pool]=allocated.get(pool,0)+claim['amount']
    for pool,total in allocated.items():
        if pool not in pools or not number(pools[pool].get('capacity')) or total>pools[pool]['capacity']:
            ask('allocation',f'{pool} 的申请合计 {total}，可用总量是多少，应削减谁的份额？')
    edges={}
    for key,(aid,a) in actions.items():
        edges[key]=set(a.get('after',[]))
        if edges[key]-actions.keys():
            ask('order',f'{key} 的前置动作不存在，实际应等待哪项动作？')
    remaining=dict(edges)
    while remaining:
        ready=[k for k,v in remaining.items() if not v.intersection(remaining)]
        if not ready:
            ask('order','这些动作互相等待，应调整哪条依赖？ '+', '.join(remaining))
            break
        for k in ready:
            del remaining[k]
    for actor in actors:
        for info in values(actor,'information'):
            if isinstance(info,str) and info in actions and actor['actor'] not in actions[info][1].get('observers',[]):
                ask('visibility',f"{actor['actor']} 需要 {info} 的结果，但未获观察权限，应如何传递？")
        for request in values(actor,'partners'):
            response=actions.get(request.get('response'))
            if (not response or response[0]!=request.get('actor') or
                request.get('request') not in response[1].get('after',[]) or
                actions.get(request.get('request'),(None,))[0]!=actor['actor']):
                ask('response',f"{request.get('actor')} 用哪个动作回应 {request.get('request')}？")
    if not definition['termination']:
        ask('termination','达到哪个可检测条件后终止？')
    for t in definition['termination']:
        require(isinstance(t,dict) and t.get('state') and t.get('op') in ('==','>=','<=','>','<') and 'value' in t,'终止条件需要 state、比较运算和 value')
    for event in definition['events']:
        prob=event.get('probability')
        if not number(prob) or not 0<=prob<=1 or not event.get('effects') or not event.get('at'):
            ask('event',f"{event.get('id','随机事件')} 的触发概率和状态变化是什么？")
    parameters=definition['parameters']
    required={x['parameter'] for a in actors for x in values(a,'costs') if isinstance(x,dict) and 'parameter' in x}
    for key in sorted(required-parameters.keys()):
        parameters[key]={'value':None}
    for k,p in parameters.items():
        if p.get('value') is not None:
            require(number(p['value']),k+' 需要数值')
            p['handling']='known'
        elif 'range' in p:
            b=p['range']
            require(isinstance(b,list) and len(b)==2 and all(number(x) for x in b) and b[0]<=b[1],k+' 区间无效')
            p['handling']='interval'
        else:
            p['handling']='blocking'
            ask('parameter',f'{k} 缺少值，能否提供可复核的上下界？')
    return problems


def view(raw,viewer,*,engine=False):
    d=deepcopy(raw)
    hidden=set(d['visibility'].get('privateCosts',[]))-{viewer} if not engine else set()
    masked=set()
    for a in d['actors']:
        if a['actor'] in hidden:
            hints=d.get('assumptions',{}).get('proposals',{}).get(a['actor'],{})
            costs=values(a,'costs')+a.get('roleInputs',{}).get('costs',[])+hints.pop('costs',[])
            masked.update(v['parameter'] for v in costs if isinstance(v,dict) and 'parameter' in v)
            a['proposal']['costs']=[]
            a.get('roleInputs',{}).pop('costs',None)
            a.update(evidence=[],notes=[],retrieval=[])
            a.pop('modelProposal',None)
    if hidden:
        game=d.get('assumptions',{}).get('game',{})
        for k in ('payoffs','tree','prior'):
            game.pop(k,None)
    groups={}
    for a in d['actors']:
        private=a.pop('roleInputs',{})
        if not engine and viewer!=a['actor']:
            a.pop('visibleState',None)
        if engine or viewer==a['actor']:
            for key,values_ in private.items():
                a['proposal'][key]=[dict(value=v,status='待确认推断',basis=[],access=[a['actor']],
                    origin='role:/'+a['actor']+'/task/'+key) for v in values_]
                if key in a['unspecified']:
                    a['unspecified'].remove(key)
    d['questions']=integrate(d)
    for k in masked:
        d['parameters'].pop(k,None)
        d.get('assumptions',{}).get('parameters',{}).pop(k,None)
    for a in d['actors']:
        def visible(c):
            return engine or c['access']=='*' or viewer in c['access']
        a['evidence']=[c for c in a['evidence'] if visible(c)]
        a['notes']=[c for c in a['notes'] if visible(c)]
        a['retrieval']=[s for s in a['retrieval'] if visible(s)]
        for item in a['proposal']['actions']:
            if not isinstance(item['value'],dict):
                continue
            item['labelBasis']=[c['id'] for c in a['evidence'] if c['field'] in ('动作','actions')
                                and c['value']==item['value'].get('label') and c['kind']=='直接事实']
        for n in a['notes']:
            if 'actionCandidate' in n:
                a['proposal']['actions'].append(dict(value=n['actionCandidate'],status='待确认推断',
                    basis=[n['basis']],access=n['access']))
            if 'proposedSection' in n:
                a['proposal'][n['proposedSection']].append(dict(value=n['value'],status=n['status'],
                    basis=[n['basis']],access=n['access']))
            groups.setdefault(n['field'],[]).append((a['actor'],n))
    issues=list(d['questions'])
    definitions={}
    for a in d['actors']:
        for goal in values(a,'goals'):
            if not isinstance(goal,dict) or not isinstance(goal.get('metric'),str):
                continue
            for key in ('unit','period','denominator','scope'):
                if key in goal:
                    definitions.setdefault((goal['metric'],key),set()).add(canonical(goal[key]))
    for (metric,key),specs in definitions.items():
        if len(specs)>1:
            issues.append(dict(code='metric',question=f'{metric} 的 {key} 有多个定义，应统一到哪种口径？'))
    for field,items in groups.items():
        scopes={(n['unit'],n['period']) for _,n in items}
        by_actor={}
        for aid,n in items:
            if n['kind']=='直接事实':
                by_actor.setdefault((aid,n['period'],n['unit']),set()).add(canonical(n['value']))
        if len(scopes)>1 or any(len(vals)>1 for vals in by_actor.values()):
            issues.append(dict(code='metric',question=field+' 的值或口径不同，应采用哪条记录、何种时期和单位？',
                               basis=[n['basis'] for _,n in items]))
    d['questions']=issues
    d['assessmentScope']='trusted-engine' if engine else viewer
    d['solveStatus']='blocked' if issues else ('interval' if any(p['handling']=='interval' for p in d['parameters'].values()) else 'defined')
    return d


class Tasks:
    def __init__(self, store, roles, pools, models=None):
        self.store,self.roles,self.pools=store,roles,pools
        self.models=models
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, owner TEXT, revision INTEGER, body TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS frozen (id TEXT PRIMARY KEY, task TEXT, body TEXT)')

    def engine_input(self, version):
        """Trusted local engine only. This method is never routed through HTTP."""
        with self.store.connection() as c:
            row=c.execute('SELECT body FROM frozen WHERE id=?',(version,)).fetchone()
        require(row,'版本不存在')
        return view(json.loads(row[0]),None,engine=True)

    def build(self, brief, when, assumptions):
        require(isinstance(brief,str) and brief.strip(),'任务说明不能为空')
        day(when)
        actors=[]
        hints=assumptions.get('proposals',{})
        scenario=assumptions.get('scenario')
        profile(scenario)
        if scenario:
            require(isinstance(scenario.get('roleBindings'),dict)
                    and set(scenario['roleBindings'])==set(self.roles),'情景研究职责必须精确覆盖当前角色')
        require(set(hints)<=self.roles.keys(),'提案引用了未知角色')
        for aid,role in self.roles.items():
            plan=research_plan(scenario,aid) if scenario else None
            cards,status=self.store.collect(aid,role['entity']['id'],when,plan['topics'] if plan else TOPICS,
                                           **({'research':plan} if plan else {}))
            a=proposal(role,brief,hints.get(aid,{}),cards)
            if plan:
                a['scenarioResearch']=plan
            if self.models:
                actions=values(a,'actions')
                reply=self.models.call('internal','propose',aid,text=brief,
                                       cards=[] if aid in assumptions.get('privateCosts',[]) else cards,
                                       options=[v.get('label','') for v in actions if isinstance(v,dict)])
                idx=reply.get('data',{}).get('index')
                valid=type(idx) is int and 0<=idx<len(actions)
                a['modelProposal']=dict(status='待确认推断' if valid else
                    ('no-recommendation' if reply['status']=='ok' else reply['status']),
                    action=actions[idx]['id'] if valid else None,basis=[],consulted=reply.get('sourceIds',[]) if valid else [])
            a['visibleState']=role['visible']
            a['retrieval']=[dict(**s,access=[aid]) for s in status]
            actors.append(a)
        d=dict(schema='cogame.task.v1',brief=brief,asOf=when,actors=actors,
               resources=deepcopy(assumptions.get('resources',self.pools)),
               parameters=deepcopy(assumptions.get('parameters',{})),
               events=deepcopy(assumptions.get('events',[])),termination=deepcopy(assumptions.get('termination',[])))
        d['timing']={'mode':'partial-order','dependencies':'actions[].value.after'}
        if scenario:
            d['scenario']=deepcopy(scenario)
        d['visibility']={'evidence':'source-acl','effects':'actions[].value.observers'}
        protected=assumptions.get('privateCosts',[])
        require(isinstance(protected,list) and set(protected)<=self.roles.keys(),'成本可见范围无效')
        if protected:
            d['visibility']['privateCosts']=protected
        return d

    def handle(self,op,p,viewer):
        with self.store.connection() as c:
            if op=='version':
                row=c.execute('SELECT body FROM frozen WHERE id=?',(p['version'],)).fetchone()
                require(row,'版本不存在')
                return view(json.loads(row[0]),viewer)
            if op=='create':
                tid=uuid4().hex
                revision=1
            else:
                tid=p['task']
                row=c.execute('SELECT owner,revision,body FROM experiments WHERE id=?',(tid,)).fetchone()
                require(row,'任务不存在')
                owner,revision,body=row
                d=json.loads(body)
                if op=='read':
                    return view(d,viewer)
                require(owner==viewer,'仅创建者可以修改或冻结')
                require(p['revision']==revision,'草案已更新，请重新读取')
                if op=='freeze':
                    require(p.get('confirmed') is True,'需要明确确认任务')
                    version=sha256(canonical(d).encode()).hexdigest()
                    d.update(version=version,confirmedBy=viewer)
                    c.execute('INSERT OR IGNORE INTO frozen VALUES (?,?,?)',(version,tid,canonical(d)))
                    if self.store.boundary:
                        self.store.boundary.audit('version-authorized',dict(task=tid,version=version,viewer=viewer,visibility=d['visibility']))
                    return view(d,viewer)
                require(op=='edit','未知任务操作')
                require(not (set(d['visibility'].get('privateCosts',[]))-{viewer}),
                        '包含其他角色私有成本，请通过字段差异修改，不能用脱敏表单覆盖原稿')
                revision+=1
            assumptions=p.get('assumptions',{})
            d=self.build(p['brief'],p['when'],assumptions)
            d.update(task=tid,revision=revision,assumptions=assumptions)
            if op=='create':
                c.execute('INSERT INTO experiments VALUES (?,?,?,?)',(tid,viewer,revision,canonical(d)))
            else:
                changed=c.execute('UPDATE experiments SET revision=?,body=? WHERE id=? AND revision=?',
                                  (revision,canonical(d),tid,revision-1))
                require(changed.rowcount==1,'草案已更新')
            return view(d,viewer)

"""Role-scoped experiment summaries and explicit, restricted-policy benchmarks."""
import json
from copy import deepcopy
from itertools import product
from fractions import Fraction
from uuid import uuid4
from co.evidence import require
from co.simulation import Environment,replay
from co.simulate import advance
from co.solve import analyze,structure,route
from co.benchmarks import Issue
from co.mechanism import Mechanism
from co.tasks import view,canonical


def payment_setup(preset,rate):
    setup=deepcopy(preset['setup'])
    rule=preset.get('workbench',{}).get('payment')
    if rate is None and not rule:
        return setup,None
    require(rule,'实验设置未配置可调支付')
    transfer=setup['transfers'][rule['action']][rule['transferIndex']]
    rate=transfer['rate'] if rate is None else rate
    require(type(rate) in (int,float) and rule['min']<=rate<=rule['max'],'支付值超出配置范围')
    require('rate' in transfer and 'parameter' not in transfer and transfer['quantity']==1
            and transfer['from'] not in preset['workbench']['publishedActors']
            and transfer['to'] in preset['workbench']['publishedActors'],
            '支付规则需要外部付款人及单单位奖励')
    transfer['rate']=rate
    return setup,rate


def differences(a,b,path=()):
    if isinstance(a,dict) and isinstance(b,dict):
        return [change for k in sorted(a.keys()|b.keys()) for change in differences(a.get(k),b.get(k),(*path,k))]
    return [] if a==b else [dict(field='/'.join(path),before=a,after=b)]


class CommitPolicy:
    version='commit-participate-or-exit-v1'
    def __init__(self,plans):
        self.plans=plans

    def choose(self,o):
        action='@exit' if self.plans[o['actor']]=='exit' else next(iter(o['actions']),'@pass')
        return action,{},[]


class Workbench:
    def __init__(self,interaction):
        self.i=interaction
        self.store=interaction.tasks.store

    def frozen(self,version):
        with self.store.connection() as c:
            row=c.execute('SELECT body FROM frozen WHERE id=?',(version,)).fetchone()
        require(row,'请先读取已冻结的任务版本')
        return json.loads(row[0])

    def record(self,rid,viewer):
        with self.store.connection() as c:
            row=c.execute('SELECT body FROM experiment_runs WHERE id=?',(rid,)).fetchone()
        require(row,'找不到实验记录')
        record=json.loads(row[0])
        require(viewer in record['actors'],'角色不在本次实验中')
        return record

    def global_access(self,raw,viewer):
        return (not set(raw['visibility'].get('privateCosts',[]))-{viewer} and
                all((not a.get('roleInputs') or a['actor']==viewer) and
                    all(c['access']=='*' or viewer in c['access'] for c in a['evidence']) for a in raw['actors']))

    def algorithm(self,p,viewer):
        raw=self.frozen(p['version'])
        require(viewer in {a['actor'] for a in raw['actors']},'角色不在冻结任务中')
        if self.global_access(raw,viewer):
            if self.store.boundary:
                return self.i.solve(p,viewer)
            return analyze(self.i.tasks.engine_input(p['version']))
        visible=view(raw,viewer)
        s,_=structure(visible,visible_to=viewer)
        try:
            method=route(s)
        except Issue as e:
            method=None
        return dict(method=method,status='restricted',structure=s,reason='当前凭证可查看结构；全局求解含不可见输入。')

    def conditions(self,r,raw,viewer):
        projected=view(raw,viewer)
        settings=r.get('workbench',{})
        return dict(version=r['taskVersion'],brief=raw['brief'],asOf=raw['asOf'],seed=r['seed'],strategy=r['strategyVersion'],preset=settings.get('preset'),
                    payment=settings.get('payment'),paymentRule=settings.get('paymentRule'),parameters={k:v for k,v in r['setup'].get('parameters',{}).items()
                                                              if k in projected['parameters']})

    def summary(self,p,viewer):
        r=self.record(p['run'],viewer)
        raw=self.frozen(r['taskVersion'])
        visible=view(raw,viewer)
        is_public=self.global_access(raw,viewer)
        rows=[]
        for a in visible['actors']:
            aid=a['actor']
            row=dict(actor=aid,name=a['entity']['name'])
            if aid==viewer or (is_public and aid in r.get('workbench',{}).get('publishedActors',[])):
                settlements=[f['settlement'][aid] for f in r['rounds'] if aid in f['settlement']]
                row.update(paid=sum(s['paid'] for s in settlements),received=sum(s['received'] for s in settlements),
                           payoff=settlements[-1]['cumulativePayoff'] if settlements else None,
                           exited=aid in r['final']['exited'],willingness='未估计（固定策略）',
                           uncertainCosts={item['value']['parameter']:visible['parameters'][item['value']['parameter']].get('range')
                               for item in a['proposal']['costs'] if isinstance(item['value'],dict)
                               and item['value'].get('parameter') in visible['parameters']
                               and visible['parameters'][item['value']['parameter']].get('value') is None},
                           goals=settlements[-1]['goals'] if settlements else [])
            else:
                row['restricted']=True
            rows.append(row)
        return dict(run=p['run'],termination=r['termination'],rounds=len(r['rounds']),conditions=self.conditions(r,raw,viewer),
                    participants=rows,uncertainty={k:v for k,v in visible['parameters'].items() if v.get('value') is None},
                    evidence=[dict(actor=a['actor'],id=c['id'],source=c['source'],locator=c['locator']) for a in visible['actors'] for c in a['evidence']],
                    assumptions=visible['assumptions'],brief=visible['brief'],method=self.algorithm({'version':raw['version']},viewer),
                    decisions=[dict(actor=a['actor'],actions=[i['value'] for i in a['proposal']['actions']],grants=a['grants']) for a in visible['actors']])

    def comparison(self,p,viewer):
        left=self.summary(dict(run=p['left']),viewer)
        right=self.summary(dict(run=p['right']),viewer)
        require(left['run']!=right['run'],'请选择两次不同的运行')
        rows=[]
        for actor in sorted({a['actor'] for s in (left,right) for a in s['participants']}):
            a,b=[next((r for r in s['participants'] if r['actor']==actor),None) for s in (left,right)]
            rows.append(dict(actor=actor,left=a,right=b))
        return dict(leftRun=p['left'],rightRun=p['right'],conditions=differences(left['conditions'],right['conditions']),
                    taskChanges=differences(left['assumptions'],right['assumptions']),participants=rows,
                    uncertainty=[left['uncertainty'],right['uncertainty']])

    def impact(self,p,viewer):
        raw=self.frozen(p['version'])
        preset=self.i.presets[p['preset']]
        setup,rate=payment_setup(preset,p.get('payment'))
        overrides=p.get('parameters',{})
        allowed=view(raw,viewer)['parameters']
        require(isinstance(overrides,dict) and all(k in allowed and allowed[k].get('range') and
            type(v) in (float,int) and allowed[k]['range'][0]<=v<=allowed[k]['range'][1] for k,v in overrides.items()),'参数未知、不可见或超出区间')
        prior=self.summary(dict(run=p['base']),viewer) if p.get('base') else None
        before=prior['conditions'] if prior else {}
        require(type(p.get('seed',31)) is int,'随机种子必须为整数')
        after=dict(version=p['version'],brief=raw['brief'],asOf=raw['asOf'],preset=p['preset'],payment=rate,seed=p.get('seed',31),strategy='fixed-regression-v1',
                   parameters={k:v for k,v in {**setup.get('parameters',{}),**overrides}.items() if k in allowed})
        if rate is not None:
            rule=preset['workbench']['payment']
            transfer=setup['transfers'][rule['action']][rule['transferIndex']]
            after['paymentRule']=dict(label=rule['label'],action=rule['action'],payer=transfer['from'],recipient=transfer['to'])
        changes=differences(before,after)
        fields={c['field'] for c in changes}
        affected=[]
        if 'payment' in fields and after.get('paymentRule'):
            affected.append('重新结算 '+after['paymentRule']['payer']+' 向 '+after['paymentRule']['recipient']+' 支付的动作奖励及双方净收益。')
        if any(k.startswith('parameters') for k in fields):
            affected.append('重新计算引用变更参数的动作成本、预算检查和累计收益。')
        if 'seed' in fields:
            affected.append('按新种子重放随机事件，检查后续观察与行动。')
        if 'version' in fields or 'preset' in fields:
            affected.append('重新检查动作、观察者、约束、算法适用条件与终止记录。')
        return dict(changes=changes,affected=affected,method=self.algorithm(p,viewer),beforeMethod=prior['method'] if prior else None,
                    taskChanges=differences(prior['assumptions'],view(raw,viewer)['assumptions']) if prior else [],
                    result='变更后的收支、退出和终局需要重新运行。历史记录继续绑定原条件。')

    def mechanism(self,p,viewer):
        record=self.record(p['run'],viewer)
        raw=self.frozen(record['taskVersion'])
        require(self.global_access(raw,viewer),'机制计算需要所有参与方输入的读取权限')
        cfg=record.get('workbench',{})
        players=record['actors']
        require(set(players)<=set(cfg.get('publishedActors',[])) and len(players)<=4,'当前机制验收支持至多四方，并需各方公开结算指标')
        task=self.i.tasks.engine_input(raw['version'])
        preset=self.i.presets[cfg['preset']]
        rule=preset['workbench']['payment']
        require(isinstance(p['rates'],list) and 1<=len(p['rates'])<=5,'每次比较一至五个支付值')
        require(all(a['proposal']['exit'] for a in task['actors']),'预承诺退出基准要求每方有真实退出选项')
        rows=[]
        for rate in p['rates']:
            setup,_=payment_setup(preset,rate)
            setup.update(taskVersion=raw['version'],parameters=record['setup']['parameters'])
            outcomes=[]
            payoff_rows=[]
            for choices in product(('participate','exit'),repeat=len(players)):
                policy=CommitPolicy(dict(zip(players,choices)))
                env=Environment(task,setup,policy.version,record['seed'],boundary=self.store.boundary,run_id=uuid4().hex)
                while not env.reason:
                    advance(env,policy)
                executed=rule['action'] in env.done
                recipient=setup['transfers'][rule['action']][rule['transferIndex']]['to']
                weights=[int(executed and actor==recipient) for actor in players]
                # Sum the actual ledger entries before removing this candidate's reward.
                cash={a:Fraction(0) for a in players}
                for frame in env.record['rounds']:
                    for event in frame['events']:
                        for transfer in event.get('transfers',[]):
                            amount=Fraction(str(transfer['amount']))
                            if transfer['payer'] in cash:
                                cash[transfer['payer']]-=amount
                            if transfer['recipient'] in cash:
                                cash[transfer['recipient']]+=amount
                u=[str(cash[a]-Fraction(str(rate))*w) for a,w in zip(players,weights)]
                cooperate='exit' not in choices
                payoff_rows.append(dict(actions=list(choices),payoffs=u))
                outcomes.append(dict(actions=list(choices),paymentWeights=weights,cooperation=cooperate,
                                     plannerValue=rule['completionValue'] if env.reason=='task-condition' else 0))
            game=dict(order='simultaneous',rounds=1,payoffKnowledge='common',typeKnowledge='public',history='restricted',agreements='none',coalitional=False,payoffs=payoff_rows)
            spec=dict(schema='cogame.benchmark.v1',players=players,actions={a:['participate','exit'] for a in players},game=game,
                      mechanism=dict(parameter=dict(meaning=rule['label'],unit='实验单位',range=[rule['min'],rule['max']]),
                      budgetScope='maximum-promised-payment',budget=rule['max'],objective=dict(paymentCost=1),selection='highest-objective',
                      steps=dict(coarse=1,local='1/2',reference='1/4'),outside={a:dict(action='exit',payoff=0) for a in players},outcomes=outcomes))
            row=Mechanism(spec).evaluate(Fraction(str(rate)),False)
            rows.append(json.loads(json.dumps(row,default=str)))
        return dict(run=p['run'],seed=record['seed'],method='pure-nash',profilesPerRate=2**len(players),rows=rows,
                    meaning='条件基准：各方在运行前选择参与或立即退出。逐组合运行原环境，再比较纯策略均衡；同一种子，不代表原动态博弈的均衡或退出概率。')

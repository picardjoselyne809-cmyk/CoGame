"""Single-writer, barrier-based execution of frozen CoGame tasks."""
import operator
import random
from uuid import uuid4
from collections import Counter
from copy import copy, deepcopy
from hashlib import sha256
from co.tasks import canonical, number, values
from co.evidence import require

OPS={'==':operator.eq,'>=':operator.ge,'<=':operator.le,'>':operator.gt,'<':operator.lt}


def matches(state, rule):
    key=rule['state']
    if key not in state:
        return False
    return OPS[rule['op']](state[key],rule['value'])


def apply_effect(state, effect):
    key=effect['state']
    if effect['op']=='set':
        state[key]=effect['value']
    else:
        require(effect['op']=='add' and number(state.get(key)) and number(effect['value']), '加法需要已初始化的数值状态 '+key)
        state[key]+=effect['value']


class Environment:
    def __init__(self, task, setup, strategy_version, seed,*,boundary=None,run_id=None):
        require(task.get('schema')=='cogame.task.v1' and task.get('assessmentScope')=='trusted-engine'
                and task.get('version'), '需要受信任的冻结任务定义')
        require(task['solveStatus'] in ('defined','interval'),'任务有阻断问题')
        require(task['timing']['mode']=='partial-order','暂不支持该时序模式')
        require(setup.get('taskVersion',task['version'])==task['version'],'实验设置与冻结版本不匹配')
        self.task=deepcopy(task)
        self.boundary=boundary
        if boundary:
            boundary.validate_cost_flows(task,setup)
        self.run_id=run_id
        self.message_ids={}
        self.delivered=set()
        self.setup=deepcopy(setup)
        self.roles={a['actor']:a for a in self.task['actors']}
        self.actions={v['id']:(actor,v) for actor,a in self.roles.items() for v in values(a,'actions')}
        require(all(not key.startswith('@') for key in self.actions),'动作 ID 不能占用环境指令')
        for role in self.roles.values():
            for rule in values(role,'constraints'):
                require(isinstance(rule,dict) and rule.get('op') in OPS and 'state' in rule and 'value' in rule,
                        '约束缺少可执行的状态比较，需要补充任务定义')
        require(setup['limit']>0 and type(setup['limit']) is int,'轮次上限无效')
        self.params={}
        for k,p in task['parameters'].items():
            v=p['value'] if p['value'] is not None else setup.get('parameters',{}).get(k)
            require(number(v) and ('range' not in p or p['range'][0]<=v<=p['range'][1]),'需明确选取参数 '+k)
            self.params[k]=v
        self.rng=random.Random(seed)
        self.state=deepcopy(setup['initialState'])
        self.pools={p['id']:p['capacity'] for p in task['resources']}
        for k,v in setup.get('reserved',{}).items():
            require(k in self.pools and number(v) and 0<=v<=self.pools[k],'无效预留量')
            self.pools[k]-=v
        self.cash=dict(setup.get('balances',{}))
        self.opening_cash=self.cash.copy()
        require(setup.get('payoff') in (None,'net-cash'),'暂不支持该收益口径')
        require(all(number(v) and v>=0 for v in self.cash.values()),'初始余额无效')
        self.charges=setup.get('transfers',{})
        for action,entries in self.charges.items():
            require(action in self.actions,'结算引用未知动作')
            for t in entries:
                require(t['from'] in self.cash and t['to'] in self.cash and t['from']!=t['to'],'结算账户无效')
                require(number(t['quantity']) and t['quantity']>=0 and self.rate(t)>=0,'结算单价或数量无效')
        for key,(aid,_) in self.actions.items():
            cost_terms=values(self.roles[aid],'costs')
            for term in cost_terms:
                require(isinstance(term,dict) and 'parameter' in term,'成本描述需要先绑定到可执行参数')
                require(any(t.get('parameter')==term['parameter'] for t in self.charges.get(key,[])),
                        '缺少动作成本的计量数量或收支双方：'+key)
        self.claims={}
        for aid,role in self.roles.items():
            candidates=values(role,'actions')
            for r in values(role,'resources'):
                key=r.get('action',candidates[0]['id'] if len(candidates)==1 else None)
                require(key in self.actions and self.actions[key][0]==aid,'资源申请需绑定唯一动作')
                pool=next(p for p in task['resources'] if p['id']==r['pool'])
                require(not pool.get('users') or role['entity']['id'] in pool['users'],'角色无权使用资源 '+r['pool'])
                self.claims.setdefault(key,Counter())[r['pool']]+=r['amount']
        self.done=set()
        self.exited=set()
        self.fired=set()
        self.knowledge={a:{k:deepcopy(self.state[k]) for k in r.get('visibleState',[]) if k in self.state} for a,r in self.roles.items()}
        self.seen={a:set() for a in self.roles}
        self.inbox={a:[] for a in self.roles}
        self.sent={a:[] for a in self.roles}
        self.notices={a:[] for a in self.roles}
        self.beliefs={a:{} for a in self.roles}
        self.feedback={a:None for a in self.roles}
        self.pending_messages=[]
        self.receipts={}
        self.reason=None
        self.round=0
        self.record=dict(schema='cogame.run.v1',taskVersion=task['version'],taskDigest=sha256(canonical(task).encode()).hexdigest(),
                         strategyVersion=strategy_version,seed=seed,actors=sorted(self.roles),
                         setup=deepcopy(setup),initial=self.global_state(),rounds=[])
        self.check_end()
        if not self.reason:
            self.begin()

    def rate(self,t):
        v=self.params[t['parameter']] if 'parameter' in t else t['rate']
        require(number(v),'结算单价无效')
        return v

    def global_state(self):
        return deepcopy(dict(state=self.state,pools=self.pools,balances=self.cash,executed=sorted(self.done),exited=sorted(self.exited)))

    def check_end(self):
        if any(matches(self.state,r) for r in self.task['termination']):
            self.reason='task-condition'
        elif len(self.exited)==len(self.roles):
            self.reason='all-exited'
        elif all(aid in self.exited or k in self.done for k,(aid,a) in self.actions.items()):
            self.reason='actions-exhausted'
        elif self.round>=self.setup['limit']:
            self.reason='round-limit'
        if self.reason:
            self.record.update(termination=self.reason,final=self.global_state())

    def begin(self):
        self.round+=1
        self.pending={}
        self.active=sorted(self.roles.keys()-self.exited)
        self.views={}
        for aid in self.active:
            role=self.roles[aid]
            available=[k for k,(owner,a) in self.actions.items() if owner==aid and k not in self.done
                       and set(a['after'])<=self.done]
            self.views[aid]=dict(actor=aid,round=self.round,state=deepcopy(self.knowledge[aid]),
                completed=sorted(self.seen[aid]),actions=available,exit=values(role,'exit'),
                messages=deepcopy(self.inbox[aid]),beliefs=deepcopy(self.beliefs[aid]),
                sent=deepcopy(self.sent[aid]),notices=deepcopy(self.notices[aid]),
                previousOutcome=deepcopy(self.feedback[aid]),
                balance=self.cash.get(aid),proposal=deepcopy(role['proposal']),
                evidence=[deepcopy(c) for c in role['evidence'] if c['access']=='*' or aid in c['access']])
        self.frame=dict(round=self.round,observations=deepcopy(self.views),events=[])
        self.record['rounds'].append(self.frame)

    def observe(self,actor):
        require(not self.reason and actor in self.views,'角色当前无决策轮次')
        return deepcopy(self.views[actor])

    def send(self,sender,to,key,value,*,message_id=None):
        require(not self.reason and sender in self.active and to in self.active,'消息参与方无效')
        msg=dict(sender=sender,to=to,field=key,claim=deepcopy(value),sentRound=self.round)
        if self.boundary:
            msg.update(namespace=self.boundary.ns,experiment=self.run_id,version=self.task['version'],id=uuid4().hex if message_id is None else message_id)
            msg=self.boundary.sign_message(sender,msg)
            self.boundary.verify_message(msg,to,self.run_id,self.task['version'],self.round)
            prior=self.message_ids.get(msg['id'])
            if prior:
                require(prior==msg,'重复消息 ID 内容冲突')
                return 'already-accepted'
            self.boundary.record_message(msg)
            self.message_ids[msg['id']]=deepcopy(msg)
        self.pending_messages.append(msg)
        self.frame['events'].append(dict(type='message-sent',message=deepcopy(msg)))
        return 'accepted'

    def submit(self,actor,turn,action,beliefs=None):
        request=dict(action=action,beliefs=deepcopy(beliefs or {}))
        token=(turn,actor)
        if token in self.receipts:
            if self.receipts[token]==request:
                return 'already-locked'
            return self.reject(actor,turn,'duplicate-submission')
        if self.reason or turn!=self.round or actor not in self.active:
            return self.reject(actor,turn,'inactive-or-stale')
        if action=='@exit':
            if not values(self.roles[actor],'exit'):
                return self.reject(actor,turn,'exit-unavailable')
        elif action!='@pass':
            pair=self.actions.get(action)
            if not pair or pair[0]!=actor:
                return self.reject(actor,turn,'invalid-action')
            a=pair[1]
            if not any(g['from']==a['issuer'] and g['permission']==a['permission'] for g in self.roles[actor]['grants']):
                return self.reject(actor,turn,'permission-denied')
            if action not in self.views[actor]['actions'] or not set(a['after'])<=self.done:
                return self.reject(actor,turn,'unavailable-action')
        self.pending[actor]=request
        self.receipts[token]=deepcopy(request)
        self.frame['events'].append(dict(type='locked',actor=actor,**deepcopy(request)))
        return 'locked'

    def reject(self,actor,turn,reason):
        self.record.setdefault('rejections',[]).append(dict(actor=actor,submittedRound=turn,currentRound=self.round,reason=reason))
        return reason

    def disclose(self,observers,effects):
        for aid in observers:
            for e in effects:
                self.knowledge[aid][e['state']]=deepcopy(self.state[e['state']])

    def settle(self):
        require(not self.reason and self.pending.keys()==set(self.active),'等待所有活动角色锁定提交')
        # Stage only mutable execution state and this frame; historical rounds are immutable.
        staged=copy(self)
        for key in ('state','pools','cash','exited','done','seen','knowledge','beliefs','feedback',
                    'inbox','sent','notices','pending_messages','delivered','fired','rng','frame'):
            setattr(staged,key,deepcopy(getattr(self,key)))
        staged.record=dict(self.record,rounds=[*self.record['rounds'][:-1],staged.frame])
        staged._resolve()
        self.__dict__.update(staged.__dict__)

    def _resolve(self):
        selected={aid:r['action'] for aid,r in self.pending.items() if not r['action'].startswith('@')}
        errors={}
        # Resolve against the same opening balances. Incompatible claims all fail.
        needs=Counter()
        outgoing=Counter()
        writers={}
        for aid,key in selected.items():
            needs.update(self.claims.get(key,{}))
            for t in self.charges.get(key,[]):
                outgoing[t['from']]+=self.rate(t)*t['quantity']
            for e in self.actions[key][1]['effects']:
                writers.setdefault(e['state'],[]).append((aid,e['op']))
        for aid,key in selected.items():
            for pool in self.claims.get(key,{}):
                if needs[pool]>self.pools[pool]:
                    errors[aid]='insufficient-resource:'+pool
            for t in self.charges.get(key,[]):
                if outgoing[t['from']]>self.cash[t['from']]:
                    errors[aid]='insufficient-balance'
            for e in self.actions[key][1]['effects']:
                group=writers[e['state']]
                if len({who for who,_ in group})>1 and any(op=='set' for _,op in group):
                    errors[aid]='simultaneous-write-conflict'
        # Reject failing constraints monotonically; never use a removed peer effect.
        while True:
            projected=deepcopy(self.state)
            for aid,key in sorted(selected.items()):
                if aid not in errors:
                    for e in self.actions[key][1]['effects']:
                        apply_effect(projected,e)
            failures=[aid for aid in selected if aid not in errors and
                      not all(matches(projected,r) for r in values(self.roles[aid],'constraints'))]
            if not failures:
                break
            for aid in failures:
                missing=[r['state'] for r in values(self.roles[aid],'constraints') if r['state'] not in projected]
                errors[aid]='constraint-state-unknown:'+','.join(missing) if missing else 'constraint-unsatisfied'
        self.frame['events'].append(dict(type='barrier',actors=self.active.copy()))
        self.state=projected
        for aid,r in sorted(self.pending.items()):
            key=r['action']
            self.beliefs[aid].update(r['beliefs'])
            self.feedback[aid]=dict(action=key,result=errors.get(aid,'accepted'))
            if aid in errors:
                self.frame['events'].append(dict(type='rejected',actor=aid,action=key,reason=errors[aid]))
                continue
            if key=='@exit':
                self.exited.add(aid)
            if key.startswith('@'):
                self.frame['events'].append(dict(type=key[1:],actor=aid))
                continue
            a=self.actions[key][1]
            claims=dict(self.claims.get(key,{}))
            for pool,amount in claims.items():
                self.pools[pool]-=amount
            transfers=[]
            for t in self.charges.get(key,[]):
                amount=self.rate(t)*t['quantity']
                self.cash[t['from']]-=amount
                self.cash[t['to']]+=amount
                transfers.append(dict(payer=t['from'],recipient=t['to'],amount=amount))
            self.done.add(key)
            observers=set(a['observers'])
            self.seen[aid].add(key)
            for who in observers:
                self.seen[who].add(key)
            self.disclose(observers,a['effects'])
            self.frame['events'].append(dict(type='executed',actor=aid,action=key,claims=claims,
                effects=deepcopy(a['effects']),observers=sorted(observers),transfers=transfers))
        self.random_events()
        for msg in self.pending_messages:
            if self.boundary:
                self.boundary.verify_message(msg,msg['to'],self.run_id,self.task['version'],self.round)
                require(self.message_ids.get(msg['id'])==msg,'消息收据与内容不一致')
                if msg['id'] in self.delivered:
                    continue
                self.delivered.add(msg['id'])
            self.inbox[msg['to']].append(deepcopy(msg))
            self.sent[msg['sender']].append(deepcopy(msg))
        self.pending_messages.clear()
        self.frame['closing']=self.global_state()
        transfers=[t for e in self.frame['events'] for t in e.get('transfers',[])]
        self.frame['settlement']={aid:dict(received=sum(t['amount'] for t in transfers if t['recipient']==aid),
            paid=sum(t['amount'] for t in transfers if t['payer']==aid),
            netCash=self.cash[aid]-self.opening_cash[aid] if aid in self.cash else None,
            cumulativePayoff=self.cash[aid]-self.opening_cash[aid] if self.setup.get('payoff')=='net-cash' and aid in self.cash else None,
            goals=[dict(metric=g['metric'],value=self.state.get(g['metric']),status='observed' if g['metric'] in self.state else 'unknown')
                   for g in values(role,'goals') if isinstance(g,dict) and 'metric' in g])
            for aid,role in self.roles.items()}
        self.check_end()
        if not self.reason:
            self.begin()

    def random_events(self):
        for event in self.task['events']:
            at=event['at']
            if event['id'] in self.fired or at['after'] not in self.done or at['before'] in self.done:
                continue
            self.fired.add(event['id'])
            draw=self.rng.random()
            hit=draw<event['probability']
            if hit:
                for effect in event['effects']:
                    apply_effect(self.state,effect)
                self.disclose(event['observers'],event['effects'])
                for actor in event['observers']:
                    self.notices[actor].append(dict(round=self.round,event=event['id']))
            self.frame['events'].append(dict(type='chance',event=event['id'],draw=draw,occurred=hit,
                effects=deepcopy(event['effects']) if hit else [],observers=event['observers']))


def replay(record,actor):
    turns=[]
    for frame in record['rounds']:
        if actor not in frame['observations']:
            continue
        choice=next((x for x in frame['events'] if x['type']=='locked' and x['actor']==actor),None)
        sent=[deepcopy(e['message']) for e in frame['events'] if e['type']=='message-sent' and e['message']['sender']==actor]
        turns.append(dict(observation=deepcopy(frame['observations'][actor]),choice=deepcopy(choice),outgoing=sent))
    require(actor in record['actors'],'未知角色')
    return turns

"""Local validation, versioned edits and citation-only experiment answers."""
import json
import re
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4
from co.evidence import require
from co.tasks import canonical, view, values
from co.solve import structure, route
from co.benchmarks import Issue
from co.simulate import advance,FixedPolicy
from co.simulation import Environment,replay

class Interaction:
    def __init__(self,tasks,models,presets):
        self.tasks,self.models,self.presets=tasks,models,presets
        self.pending={}
        self.live={}
        with tasks.store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS experiment_runs (id TEXT PRIMARY KEY, owner TEXT, version TEXT, body TEXT)')

    def base(self,c,version,actor):
        row=c.execute('SELECT f.body,e.owner,e.revision FROM frozen f JOIN experiments e ON e.id=f.task WHERE f.id=?',(version,)).fetchone()
        require(row and row[1]==actor,'需要任务创建者及有效冻结版本')
        return json.loads(row[0]),row[2]

    def diagnosis(self,d,viewer):
        safe=view(d,viewer)
        s,_=structure(safe,visible_to=viewer)
        try:
            method=route(s)
            reason='满足此方法的结构前提，完整收益表或博弈树仍需检验'
        except Issue as e:
            method=e.status
            reason=str(e)
        return {k:s[k] for k in ('order','historyVisibility','payoffKnowledge','typeKnowledge')}|{'method':method,'reason':reason,'scope':viewer}

    def preview(self,p,viewer):
        with self.tasks.store.connection() as c:
            base,revision=self.base(c,p['version'],viewer)
        require(base['revision']==revision,'请读取并冻结最新草案')
        target=p['target']
        require(target in self.tasks.roles,'请选择明确的角色')
        text=p['text']
        reply=self.models.call('interaction','edit',viewer,text=text)
        ops=reply.get('data',{}).get('operations',[])
        if reply['status']=='ok':
            require(isinstance(ops,list) and set(ops)<={'first','hideCost'},'模型建议不在允许字段内')
        else:
            ops=[]
        if re.search('优先|首先|先',text):
            ops.append('first')
        if '成本' in text and re.search('看不到|不可见|隐藏|保密|私有|不公开',text):
            ops.append('hideCost')
        require(ops,'无法确定字段，请明确要调整的顺序或成本范围')
        d=deepcopy(base)
        diff=[]
        affected={target}
        if 'first' in ops:
            require(not any(a.get('roleInputs',{}).get('actions') for a in d['actors']),
                    '存在角色自有动作，请先确认可共同修改的时序')
            role=next(a for a in d['actors'] if a['actor']==target)
            actions=values(role,'actions')
            match=[a for a in actions if a['id']==p.get('action') or a['label'] in text]
            if not match and '报价' in text:
                match=[a for a in actions if '报价' in a['label']]
            if not match and len(actions)==1:
                require('报价' not in text or '报价' in actions[0]['label'],'所选角色没有可核对的报价动作')
                match=actions
            require(len(match)==1,'请明确唯一的动作 ID')
            first=match[0]['id']
            for a in d['actors']:
                hints=d['assumptions'].setdefault('proposals',{}).setdefault(a['actor'],{})
                action_list=values(a,'actions')
                for item in action_list:
                    old=item['after']
                    new=[] if item['id']==first else list(dict.fromkeys([*old,first]))
                    if old!=new:
                        diff.append(dict(path=['actors',a['actor'],'actions',item['id'],'after'],before=old,after=new))
                        affected.add(a['actor'])
                        item['after']=new
                hints['actions']=deepcopy(action_list)
        if 'hideCost' in ops:
            old=d['visibility'].get('privateCosts',[])
            if target not in old:
                d['visibility']['privateCosts']=[*old,target]
                d['assumptions']['privateCosts']=[*old,target]
                affected.update(self.tasks.roles)
                diff.append(dict(path=['visibility','privateCosts'],before=old,after=[*old,target]))
        require(diff,'请求字段已是目标值，没有待确认修改')
        ticket=uuid4().hex
        self.pending[viewer]=(ticket,d,base['version'])
        return dict(ticket=ticket,differences=diff,affectedRoles=sorted(affected),
                    algorithmBefore=self.diagnosis(base,viewer),algorithmAfter=self.diagnosis(d,viewer),modelStatus=reply['status'])

    def commit(self,p,viewer,undo=False):
        require(p.get('confirmed') is True,'需要确认版本变更')
        with self.tasks.store.connection() as c:
            if undo:
                base,rev=self.base(c,p['version'],viewer)
                require(base.get('previousVersion'),'此版本没有可撤销的交互修改')
                d,_=self.base(c,base['previousVersion'],viewer)
                if self.tasks.store.boundary:
                    released=set(base['visibility'].get('privateCosts',[]))-set(d['visibility'].get('privateCosts',[]))
                    require(not released-{viewer},'撤销不能代其他角色公开成本')
            else:
                entry=self.pending.get(viewer)
                require(entry and entry[0]==p['ticket'],'修改预览已过期')
                d=deepcopy(entry[1])
                base,rev=self.base(c,entry[2],viewer)
            require(rev==base['revision'],'草案已更新，原预览已失效')
            d.pop('version',None)
            d.pop('confirmedBy',None)
            d.update(revision=rev+1,previousVersion=base['version'])
            changed=c.execute('UPDATE experiments SET revision=?,body=? WHERE id=? AND revision=?',(rev+1,canonical(d),d['task'],rev))
            require(changed.rowcount==1,'版本冲突')
            version=sha256(canonical(d).encode()).hexdigest()
            d.update(version=version,confirmedBy=viewer)
            c.execute('INSERT INTO frozen VALUES (?,?,?)',(version,d['task'],canonical(d)))
            if self.tasks.store.boundary:
                self.tasks.store.boundary.audit('visibility-authorized',dict(viewer=viewer,version=version,
                    previous=base['version'],visibility=d['visibility']))
            result=view(d,viewer)
        self.pending.pop(viewer,None)
        return result

    def open_run(self,p,viewer):
        from co.workbench import payment_setup
        with self.tasks.store.connection() as c:
            raw,_=self.base(c,p['version'],viewer)
        task=self.tasks.engine_input(p['version'])
        preset=self.presets[p['preset']]
        setup,rate=payment_setup(preset,p.get('payment'))
        setup['taskVersion']=p['version']
        overrides=p.get('parameters',{})
        require(isinstance(overrides,dict) and set(overrides)<=task['parameters'].keys(),'需要已声明的实验参数')
        if overrides:
            visible=view(raw,viewer)
            require(set(overrides)<=visible['parameters'].keys(),'参数不在当前角色可见范围')
            require(all(task['parameters'][k].get('value') is None for k in overrides),'已知值请通过新任务版本修改')
            setup['parameters']={**setup.get('parameters',{}),**overrides}
        seed=p.get('seed',31)
        require(type(seed) is int,'种子必须为整数')
        rid=uuid4().hex
        policy=FixedPolicy(preset['policy'])
        env=Environment(task,setup,policy.version,seed,boundary=self.tasks.store.boundary,run_id=rid)
        env.record['experiment']=rid
        env.record['workbench']=dict(preset=p['preset'],payment=rate,publishedActors=preset.get('workbench',{}).get('publishedActors',[]))
        if rate is not None:
            rule=preset['workbench']['payment']
            t=setup['transfers'][rule['action']][rule['transferIndex']]
            env.record['workbench']['paymentRule']=dict(label=rule['label'],action=rule['action'],payer=t['from'],recipient=t['to'])
        self.live[rid]=(viewer,env,policy)
        return dict(run=rid,version=p['version'],round=env.round)

    def message(self,p,viewer):
        require(self.tasks.store.boundary,'消息入口需要安全部署')
        require(p['run'] in self.live,'实验不在运行')
        _,env,_=self.live[p['run']]
        require(p.get('sender',viewer)==viewer and viewer in env.active,'发送身份无效')
        require(p['round']==env.round and p['version']==env.task['version'],'实验版本或轮次不符')
        status=env.send(viewer,p['to'],p['field'],p['claim'],message_id=p['id'])
        return dict(status=status,id=p['id'])

    def step(self,p,viewer):
        rid=p['run']
        require(rid in self.live,'实验不在运行')
        owner,env,policy=self.live[rid]
        require(owner==viewer and p['round']==env.round,'实验所有者或轮次不符')
        if not env.reason:
            advance(env,policy)
        if not env.reason:
            return dict(run=rid,round=env.round,termination=None)
        record=env.record
        with self.tasks.store.connection() as c:
            c.execute('INSERT INTO experiment_runs VALUES (?,?,?,?)',(rid,viewer,record['taskVersion'],canonical(record)))
            if self.tasks.store.boundary:
                self.tasks.store.boundary.audit('run-sealed',dict(experiment=rid,version=record['taskVersion'],recordDigest=sha256(canonical(record).encode()).hexdigest()))
        del self.live[rid]
        return dict(run=rid,version=record['taskVersion'],termination=record['termination'],rounds=len(record['rounds']))

    def experiment(self,p,viewer):
        state=self.open_run(p,viewer)
        try:
            while not state.get('termination'):
                state=self.step(state,viewer)
            return state
        finally:
            self.live.pop(state['run'],None)

    def report(self,p,viewer):
        if 'run' in p:
            with self.tasks.store.connection() as c:
                row=c.execute('SELECT body FROM experiment_runs WHERE id=?',(p['run'],)).fetchone()
            require(row,'实验不存在')
            result=dict(run=p['run'],viewer=viewer,turns=replay(json.loads(row[0]),viewer))
            from co.workbench import Workbench
            result['summary']=Workbench(self).summary(p,viewer)
        else:
            result=self.tasks.handle('version',p,viewer)
        if self.tasks.store.boundary:
            self.tasks.store.boundary.audit('report-export',dict(viewer=viewer,object=p.get('run') or p['version'],
                digest=sha256(canonical(result).encode()).hexdigest()))
            return self.tasks.store.boundary.export(viewer,result)
        return result

    def solve(self,p,viewer):
        from co.solve import analyze
        boundary=self.tasks.store.boundary
        require(boundary,'需要部署计算边界')
        with self.tasks.store.connection() as c:
            row=c.execute('SELECT body FROM frozen WHERE id=?',(p['version'],)).fetchone()
            require(row,'版本不存在')
            raw=json.loads(row[0])
            require(not set(raw['visibility'].get('privateCosts',[]))-{viewer},'当前角色不能获得全局收益结果')
            for a in raw['actors']:
                require(not a.get('roleInputs') or a['actor']==viewer,'求解包含其他角色私有输入')
                require(all(card['access']=='*' or viewer in card['access'] for card in a['evidence']),
                        '求解包含不可见证据')
            boundary.audit('solve-authorized',dict(version=p['version'],viewer=viewer))
            return analyze(self.tasks.engine_input(p['version']))

    def answer(self,p,viewer):
        with self.tasks.store.connection() as c:
            row=c.execute('SELECT owner,version,body FROM experiment_runs WHERE id=?',(p['run'],)).fetchone()
        require(row and row[0]==viewer,'没有可访问的本次运行记录')
        text=p['text'].strip()
        suggestion=dict(status='needs-experiment',run=p['run'],version=row[1],
                        suggestion='保留当前冻结版本作为基线，在表单修改假设或种子后重新运行，再按运行 ID 比较。')
        # Only explicit historical queries qualify. Ambiguous hypotheticals never borrow baseline numbers.
        if re.search('如果|假如|要是|倘若|假设|换|改|提高|降低|增加|减少|调整|设为|翻倍|加倍|what if|instead',text,re.I):
            suggestion['configuration']={'baseVersion':row[1],'editable':['seed','parameters'],'rerunRequired':True}
            return suggestion
        kind=next((k for word,k in [('收益','payoff'),('事件','event'),('动作','event'),('指标','metric'),('证据','evidence')] if word in text),None)
        if not kind or not re.fullmatch(r'(本次|这次|该次|我的|我|运行|实验|最后|最终|实际|发生|执行|为什么|下降|变化|如何|了|的|什么|多少|是|有|哪些|收益|事件|动作|指标|证据|[？?。，\s])*',text):
            return dict(status='clarify',message='请选择本次收益、动作、指标或证据；其他情景请重新运行。')
        record=json.loads(row[2])
        citations=[]
        for i,frame in enumerate(record['rounds']):
            prefix=f"run/{p['run']}/rounds/{i}"
            settlement=frame['settlement'].get(viewer,{})
            if kind=='payoff' and settlement:
                citations.append(dict(ref=prefix+'/settlement/'+viewer+'/cumulativePayoff',value=settlement['cumulativePayoff']))
            if kind=='metric' and settlement:
                citations.append(dict(ref=prefix+'/settlement/'+viewer+'/goals',value=settlement['goals']))
            if kind=='event':
                for j,e in enumerate(frame['events']):
                    if e.get('type')=='chance' and not e.get('occurred'):
                        continue
                    if e.get('actor')==viewer or viewer in e.get('observers',[]):
                        citations.append(dict(ref=prefix+f'/events/{j}',value={k:e[k] for k in ('type','action','event') if k in e}))
            if kind=='evidence' and viewer in frame['observations']:
                for j,c in enumerate(frame['observations'][viewer]['evidence']):
                    if c['access']=='*' or viewer in c['access']:
                        citations.append(dict(ref=prefix+f'/observations/{viewer}/evidence/{j}',value=[c['id'],c['source'],c['locator']]))
        citations.reverse()
        reply=self.models.call('interaction','answer',viewer,text=text,options=['latest','earliest','all'])
        idx=reply.get('data',{}).get('index')
        highlighted=citations[0 if idx==0 else -1] if type(idx) is int and idx in (0,1) and citations else None
        if kind=='payoff' and citations:
            latest=citations[0]
            message='本次最后一轮记录的累计收益为 '+str(latest['value'])+'。' if latest['value'] is not None else '本次记录没有累计收益值。'
        else:
            message='找到 '+str(len(citations))+' 条当前角色可见的运行引用。'
        return dict(status='cited' if citations else 'no-visible-result',run=p['run'],version=row[1],message=message,
                    citations=citations,highlight=highlighted,modelStatus=reply['status'])

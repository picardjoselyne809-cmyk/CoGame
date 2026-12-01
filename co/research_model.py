"""Compile referenced finite outcome models, never execute LLM code or payoff tables."""
from copy import deepcopy
from fractions import Fraction
from itertools import product
from math import prod
from co.benchmarks import check, rational, labels, Issue
from co.research_evidence import number_supported
from co.solve import analyze


def resolve_parameters(model, claims, allow_synthetic=False, overrides=None):
    check(model.get('schema')=='cogame.research-model.v1','未知研究模型格式')
    check(model.get('scope')=='finite-abstraction','动态隐藏信息与连续过程尚不能使用有限近似冒充')
    check(model.get('evidenceMode') in ('grounded','synthetic'),'声明模型依据性质')
    parameters=model.get('parameters')
    check(isinstance(parameters,dict) and 0<len(parameters)<=80,'需要1至80个有依据参数')
    lookup={c['id']:c for c in claims}
    values, uncertain={},[]
    for key,p in parameters.items():
        check(isinstance(p,dict) and isinstance(p.get('unit'),str) and p['unit'],'参数缺单位：'+key)
        kind=p.get('kind'); basis=p.get('basis',[])
        check(isinstance(basis,list) and all(b in lookup for b in basis),'参数引用不存在：'+key)
        if kind=='observed':
            check(basis and p.get('value') is not None,'观测参数缺值或来源：'+key)
            check(number_supported(p['value'],basis,lookup),'观测数字不在引用中：'+key)
            check(all(lookup[b].get('unit')==p['unit'] for b in basis),'参数与引用单位不一致：'+key)
            if 'range' in p:
                check(isinstance(p['range'],list) and len(p['range'])==2 and
                      all(number_supported(v,basis,lookup) for v in p['range']), '观测区间端点不在引用中：'+key)
        elif kind in ('assumed','estimated'):
            check(allow_synthetic and model['evidenceMode']=='synthetic','尚未授权使用假设或估计参数：'+key)
            check(isinstance(p.get('rationale'),str) and p['rationale'].strip(),'假设需要说明：'+key)
            uncertain.append(key)
        else:
            raise Issue('needs-input','未知参数依据：'+key)
        if 'range' in p:
            b=p['range']; check(isinstance(b,list) and len(b)==2,'参数区间格式无效：'+key)
            lo,hi=map(rational,b);check(lo<=hi,'参数区间颠倒：'+key)
            value=rational(p['value']) if p.get('value') is not None else (lo+hi)/2
            check(lo<=value<=hi,'参数值不在区间：'+key)
        else:
            check(p.get('value') is not None,'关键参数缺值及区间：'+key)
            value=rational(p['value'])
        if overrides and key in overrides:
            check('range' in p and lo<=rational(overrides[key])<=hi,'覆盖值超出参数区间')
            value=rational(overrides[key])
        values[key]=value
    return values,uncertain


def compile_model(model, claims=(), allow_synthetic=False, overrides=None):
    p,uncertain=resolve_parameters(model,claims,allow_synthetic,overrides)
    if model.get('game',{}).get('typeKnowledge')=='private':
        return compile_bayesian_model(model,claims,allow_synthetic,overrides,p,uncertain)
    def param(key,unit):
        check(key in p and model['parameters'][key]['unit']==unit,'参数不存在或单位不符：'+str(key))
        return p[key]
    unit=model.get('payoffUnit');check(unit in ('CNY','utility'),'收益单位需要CNY或utility')
    actors=model.get('actors');check(isinstance(actors,list) and actors,'缺少参与方')
    players=labels([a['id'] for a in actors],'参与方','players')
    known={c['id']:c for c in claims}
    for a in actors:
        check(isinstance(a.get('authority'),list),'主体需要授权依据数组')
        if model['evidenceMode']=='grounded':
            check(any(b in known and known[b]['dimension']=='authority' and known[b]['actor']==a['id']
                      for b in a['authority']),'主体缺少匹配的授权引用：'+a['id'])
    states=model.get('states');check(isinstance(states,list) and 0<len(states)<=20,'需要1至20个结果状态')
    state_units={s['id']:s['unit'] for s in states}
    check(len(state_units)==len(states),'状态标识重复')
    initial={s['id']:param(s['initial'],s['unit']) for s in states}
    check(all(v>=0 for v in initial.values()),'初始状态不能为负')
    spaces=[labels([a['id'] for a in actor['actions']],'行动','actionsPerPlayer') for actor in actors]
    check(prod(map(len,spaces))<=4096,'联合行动超过4096','size-limit')
    options=[{a['id']:a for a in actor['actions']} for actor in actors]
    rows=[]; outcomes=[]
    transfers=model.get('transfers',[])
    check(isinstance(transfers,list) and len(transfers)<=32,'转移支付格式或数量无效')
    for joint in product(*spaces):
        state=dict(initial);costs=[]
        for actor,actions,chosen in zip(actors,options,joint):
            action=actions[chosen]
            if model['evidenceMode']=='grounded':
                check(isinstance(action.get('basis'),list) and action['basis'] and
                      all(b in known and known[b]['actor']==actor['id'] for b in action['basis']),
                      '行动缺少同一主体的证据：'+chosen)
            cost=param(action['cost'],unit);check(cost>=0,'行动成本不能为负')
            costs.append(cost)
            effects=action.get('effects',{});check(isinstance(effects,dict),'行动效果必须为对象')
            for key,ref in effects.items():
                check(key in state_units,'行动引用未知状态')
                state[key]+=param(ref,state_units[key])
        check(all(v>=0 for v in state.values()),'联合行动导致负状态；需要修正容量或过程模型')
        utilities=[]
        for actor,cost in zip(actors,costs):
            weights=actor.get('damageWeights');check(isinstance(weights,dict) and weights,'缺少明确目标权重')
            loss=Fraction(0)
            for key,ref in weights.items():
                check(key in state,'目标引用未知状态')
                weight=param(ref,unit+'/'+state_units[key]);check(weight>=0,'损害权重不能为负')
                loss+=weight*state[key]
            utilities.append(-cost-loss)
        net=[Fraction(0)]*len(players)
        for transfer in transfers:
            src,dst=transfer['from'],transfer['to']
            check(src in players and dst in players and src!=dst,'支付双方无效')
            condition=transfer.get('when',{})
            check(isinstance(condition,dict) and all(a in players and v in spaces[players.index(a)] for a,v in condition.items()),'支付条件无效')
            amount=param(transfer['amount'],unit);check(amount>=0,'支付金额不能为负')
            if all(joint[players.index(a)]==v for a,v in condition.items()):
                net[players.index(src)]-=amount;net[players.index(dst)]+=amount
        check(sum(net)==0,'转移支付不守恒')
        payoffs=[u+t for u,t in zip(utilities,net)]
        row=dict(actions=list(joint),payoffs=list(map(str,payoffs)));rows.append(row)
        outcomes.append(dict(actions=dict(zip(players,joint)),state={k:str(v) for k,v in state.items()},
                             directCosts=list(map(str,costs)),transfers=list(map(str,net)),
                             aggregateUtility=str(sum(payoffs))))
    game=deepcopy(model.get('game',{}))
    check(game.get('order') in ('simultaneous','sequential'),'需要明确同时或顺序行动')
    if game['order']=='simultaneous':
        game.update(rounds=1,payoffs=rows)
    else:
        table={tuple(r['actions']):r['payoffs'] for r in rows}
        def tree(i,path):
            if i==len(players):return dict(payoffs=table[tuple(path)])
            return dict(actor=players[i],moves=[dict(action=a,next=tree(i+1,[*path,a])) for a in spaces[i]])
        game.update(rounds=len(players),tree=tree(0,[]))
    task=dict(schema='cogame.benchmark.v1',players=players,actions=dict(zip(players,spaces)),game=game)
    return task,dict(outcomes=outcomes,uncertainParameters=uncertain,
                     parameterValues={k:str(v) for k,v in p.items()},
                     meaning='显式有限近似；总效用只是已声明权重下的加总，不自动等于社会福利。')


def compile_bayesian_model(model,claims,allow_synthetic,overrides,parameters,uncertain):
    game=deepcopy(model['game'])
    check(game.get('order')=='simultaneous','动态私有信息需要信息集及信念更新','unsupported')
    check(game.get('commonPrior') is True and game.get('commonPayoffRule') is True,'静态私有类型需要共同先验和共同收益规则')
    players=[a['id'] for a in model['actors']]
    types=game.get('types',{})
    check(isinstance(types,dict) and set(types)==set(players),'类型必须精确覆盖全部玩家')
    spaces=[labels(types[a],'类型','typesPerPlayer') for a in players]
    count=prod(len(a['actions']) for a in model['actors'])*prod(map(len,spaces))
    check(count<=4096,'类型与行动组合超过4096','size-limit')
    priors=game.get('prior');check(isinstance(priors,list) and priors,'缺少联合先验参数')
    probabilities={}
    for row in priors:
        ts=row['types'];ref=row['probability']
        check(isinstance(ts,list) and len(ts)==len(players) and all(t in s for t,s in zip(ts,spaces)), '先验类型组合无效')
        check(ref in parameters and model['parameters'][ref]['unit']=='probability','概率参数不存在或单位错误')
        key=tuple(ts);check(key not in probabilities and parameters[ref]>=0,'先验重复或为负')
        probabilities[key]=parameters[ref]
    check(sum(probabilities.values())==1,'联合先验之和必须为1')
    variants=model.get('typeVariants',{})
    check(isinstance(variants,dict) and set(variants)<=set(players),'类型条件引用未知主体')
    for actor,items in variants.items():
        check(isinstance(items,dict) and set(items)<=set(types[actor]),'未知私有类型')
    outcomes=[];rows=[];task=None
    for ts in product(*spaces):
        candidate=deepcopy(model);candidate['game'].update(typeKnowledge='public',payoffKnowledge='common')
        for actor,t in zip(candidate['actors'],ts):
            changes=variants.get(actor['id'],{}).get(t,{})
            check(isinstance(changes,dict) and set(changes)<= {'actionCosts','actionEffects','damageWeights'},'类型条件字段无效')
            ids={a['id'] for a in actor['actions']}
            for field in ('actionCosts','actionEffects'):
                check(isinstance(changes.get(field,{}),dict) and set(changes.get(field,{}))<=ids,'类型条件引用未知行动')
            for action in actor['actions']:
                action['cost']=changes.get('actionCosts',{}).get(action['id'],action['cost'])
                action['effects']=changes.get('actionEffects',{}).get(action['id'],action['effects'])
            if 'damageWeights' in changes:actor['damageWeights']=changes['damageWeights']
        task,compiled=compile_model(candidate,claims,allow_synthetic,overrides)
        rows.extend(dict(row,types=list(ts)) for row in task['game']['payoffs'])
        outcomes.extend(dict(o,types=dict(zip(players,ts)),probability=str(probabilities.get(ts,0))) for o in compiled['outcomes'])
    game.update(rounds=1,payoffs=rows,prior=[dict(types=list(ts),probability=str(prob)) for ts,prob in probabilities.items()])
    task['game']=game
    return task,dict(outcomes=outcomes,uncertainParameters=uncertain,parameterValues={k:str(v) for k,v in parameters.items()},
                     meaning='静态私有类型近似；只求纯策略贝叶斯均衡，不包含跨期信念更新。')


def solve_model(model, claims=(), allow_synthetic=False):
    try:
        task,compiled=compile_model(model,claims,allow_synthetic)
        result=analyze(task)
        # Observation and simulation are not interpreted as an optimal solution.
        result['modelHash']=__import__('hashlib').sha256(__import__('json').dumps(model,sort_keys=True).encode()).hexdigest()
        result['compiled']=compiled
        result['nature']='assumption-simulation' if model['evidenceMode']=='synthetic' else 'evidence-supported-provisional-model'
        reference=model.get('referencePolicy')
        result['referenceBaseline']=dict(status='not-provided',meaning='尚未提供有依据的现行规则策略，不把输入第一项或历史结果自动当作基准。')
        if reference:
            check(isinstance(reference,dict) and isinstance(reference.get('actions'),dict),'现行规则基准格式无效')
            check(set(reference['actions'])==set(task['players']),'现行规则基准须覆盖全部主体')
            refs={c['id'] for c in claims}
            check(isinstance(reference.get('basis',[]),list) and all(k in refs for k in reference.get('basis',[])), '现行规则引用不存在')
            if model['evidenceMode']=='grounded':check(reference.get('basis'),'现行规则基准缺少引用')
            matching=[o for o in compiled['outcomes'] if o['actions']==reference['actions']]
            check(matching,'现行规则包含未知行动')
            result['referenceBaseline']=dict(status='computed',outcomes=matching,basis=reference.get('basis',[]),
                  meaning='仅按明确提供的固定策略计算，不能作为均衡或最优性证明。')
        result['baseline']=dict(kind='maximum-declared-aggregate-utility',
             outcomes=[o for o in compiled['outcomes'] if rational(o['aggregateUtility'])==max(
                 rational(x['aggregateUtility']) for x in compiled['outcomes'])],
             meaning='同一有限行动集上的加总效用基准，不是已验证的现实最优政策。')
        if model.get('game',{}).get('typeKnowledge')=='private':
            groups={}
            for outcome in compiled['outcomes']:
                groups.setdefault(tuple(outcome['types'].items()),[]).append(outcome)
            oracle=sum(max(rational(o['aggregateUtility']) for o in group)*rational(group[0]['probability'])
                       for group in groups.values())
            result['baseline']=dict(kind='perfect-information-oracle-bound',expectedAggregateUtility=str(oracle),
                 meaning='假设协调者知道全部私有类型的事后上界，不是玩家现有信息下可实施的最优政策。')
        checks=[]
        ranges=[(k,v['range']) for k,v in model['parameters'].items() if 'range' in v]
        if len(ranges)>16:
            result['sensitivity']=dict(status='size-limit',reason='超过16个区间参数，需分组实验')
        else:
            for key,bounds in ranges:
                for value in bounds:
                    try:
                        candidate,_=compile_model(model,claims,allow_synthetic,{key:value})
                        answer=analyze(candidate)
                        checks.append(dict(parameter=key,value=value,status=answer['status'],
                                           solutions=answer.get('solutions',[]),reason=answer.get('reason')))
                    except (Issue,KeyError,TypeError,ValueError) as exc:
                        checks.append(dict(parameter=key,value=value,status='invalid-scenario',reason=str(exc)))
            result['sensitivity']=dict(status='completed',runs=checks,
                                      meaning='逐参数端点检查，未穷举区间联合变化；不能据此证明全区间稳健。')
        return result
    except (Issue,KeyError,TypeError,ValueError) as exc:
        return dict(status=exc.status if isinstance(exc,Issue) else 'needs-input',method=None,
                    missing=[str(exc)],meaning='未形成可信可求解的模型，不输出均衡结论。')


def validate_external(model,claims,documents,validation):
    try:
        check(isinstance(validation,dict),'缺少独立验证记录')
        used=set()
        for p in model.get('parameters',{}).values():used.update(p.get('basis',[]))
        for actor in model.get('actors',[]):
            used.update(actor.get('authority',[]))
            for action in actor.get('actions',[]):used.update(action.get('basis',[]))
        refs=[c for c in claims if c['id'] in used]
        check(validation.get('caseId') and all(c.get('caseId') and c['caseId']!=validation['caseId'] for c in refs),
              '案例身份未知或验证案例已用于建模')
        check(validation.get('sourceId') not in {c['sourceId'] for c in refs},'验证来源已用于模型拟合')
        doc=next((d for d in documents if d['id']==validation.get('sourceId')),None)
        check(doc and any(s['locator']==validation.get('locator') and isinstance(validation.get('quote'),str)
                          and validation['quote'] in s['text'] for s in doc['segments']),'验证原文引用不匹配')
        observed=validation.get('observed');tolerance=validation.get('tolerances')
        check(isinstance(observed,dict) and observed and isinstance(tolerance,dict),'缺少验证观测和容差')
        task,compiled=compile_model(model,claims,False)
        actions=validation.get('actions')
        check(isinstance(actions,dict) and set(actions)==set(task['players']),'验证需要完整行动记录')
        if model.get('game',{}).get('typeKnowledge')=='private':
            check(isinstance(validation.get('types'),dict),'私有类型模型验证需要对应类型记录')
        outcome=next((o for o in compiled['outcomes'] if o['actions']==actions
                      and ('types' not in o or o['types']==validation.get('types'))),None)
        check(outcome,'验证行动不在模型内')
        errors={}
        for state,value in observed.items():
            check(state in outcome['state'] and state in tolerance,'验证状态或容差缺失')
            check(number_supported(value,['v'],{'v':{'quote':validation['quote']}}),'验证数字不在原文中')
            limit=rational(tolerance[state]);check(limit>=0,'验证容差为负')
            error=abs(rational(outcome['state'][state])-rational(value))
            errors[state]=dict(predicted=outcome['state'][state],observed=value,error=str(error),
                               tolerance=tolerance[state],passed=error<=limit)
        return dict(status='passed' if all(e['passed'] for e in errors.values()) else 'failed',errors=errors,
                    caseId=validation['caseId'],meaning='引用及误差检查；案例独立性、行动对应和容差合理性仍需实质审查。')
    except (Issue,KeyError,ValueError,TypeError) as exc:
        return dict(status='needs-input',reason=str(exc))

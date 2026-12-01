"""Explainable routing for finite benchmarks and trusted frozen CoGame tasks."""
import argparse
import json
from math import prod
from pathlib import Path
from co.benchmarks import CRITERION, LIMITS, Issue, backward, bayesian, check, labels, normal
from co.tasks import values
from co.scenarios import assessment

METHODS={
    'pure-nash':(normal,'一次同时行动，收益为共同知识且无私有类型。','枚举所有纯策略纳什均衡'),
    'pure-bayes-nash':(bayesian,'一次同时行动，各方观察自身有限类型并共享收益规则与联合先验。','枚举所有纯策略贝叶斯纳什均衡'),
    'backward-induction':(backward,'有限顺序决策，收益为共同知识，历史可观察。','构造一个纯策略子博弈精炼均衡')}


def schedule(actions):
    predecessors={a['id']:set(a['after']) for _,a in actions}
    disclosures={a['id']:set(a['observers'])|{owner} for owner,a in actions}
    for key,parents in predecessors.items():
        stack=list(parents)
        while stack:
            parent=stack.pop()
            check(parent in predecessors and parent!=key,'行动依赖缺失或有环')
            for origin in predecessors[parent]-parents:
                parents.add(origin)
                stack.append(origin)
    history='public' if all(owner in disclosures[prior] for owner,a in actions
                            for prior in predecessors[a['id']]) else 'restricted'
    if not any(predecessors.values()):
        return 'simultaneous','no-prior-decisions'
    for i,(owner,a) in enumerate(actions):
        for peer,b in actions[:i]:
            if peer!=owner and a['id'] not in predecessors[b['id']] and b['id'] not in predecessors[a['id']]:
                return 'hybrid',history
    return 'sequential',history


def structure(task,*,visible_to=None):
    frozen=task.get('schema')=='cogame.task.v1'
    if frozen:
        check((task.get('assessmentScope')=='trusted-engine' or visible_to is not None and task.get('assessmentScope')==visible_to)
              and task.get('version'),'求解需使用可信完整冻结版本')
        roles=task['actors']
        players=[a['actor'] for a in roles]
        data=task.get('assumptions',{}).get('game',{})
        spaces=[[a['id'] for a in values(role,'actions')]+['@pass']+
                (['@exit'] if values(role,'exit') else []) for role in roles]
        actions=[(r['actor'],a) for r in roles for a in values(r,'actions')]
        order,history=schedule(actions)
        observable=all(set(players)<=set(a['observers'])|{owner} for owner,a in actions)
        disclosure='public' if observable else 'restricted'
        mode=task['timing']['mode']
        check(mode=='partial-order','冻结文件使用未知行动时序')
    else:
        check(task.get('schema')=='cogame.benchmark.v1','未知任务格式')
        players=task['players']
        check(isinstance(task['actions'],dict) and set(task['actions'])==set(players),'动作表必须精确覆盖全部主体')
        spaces=[task['actions'][p] for p in players]
        data=task['game']
        check(isinstance(data,dict),'game 必须是结构化对象')
        order=data.get('order')
        history=data.get('history')
        disclosure=history
    check(isinstance(data,dict),'game 必须是结构化对象')
    labels(players,'参与方','players')
    rounds=data.get('rounds')
    if rounds is not None:
        check(type(rounds) is int and rounds>=1,'rounds 必须为正整数')
    result=dict(players=players,playerCount=len(players),actions=dict(zip(players,spaces)),order=order,
                historyVisibility=history,actionDisclosure=disclosure,payoffKnowledge=data.get('payoffKnowledge'),typeKnowledge=data.get('typeKnowledge'),
                commonPayoffRule=data.get('commonPayoffRule'),commonPrior=data.get('commonPrior'),
                rounds=rounds,multiRound=rounds>1 if rounds else (True if frozen and order!='simultaneous' else None),
                agreements=data.get('agreements'),coalitional=data.get('coalitional'),
                jointActionCount=prod(len(s) for s in spaces))
    if frozen and task.get('visibility',{}).get('privateCosts'):
        result['payoffKnowledge']='not-common'
    return result,data


def route(s):
    order=s['order']
    if s['coalitional'] is True or s['agreements']=='binding':
        raise Issue('unsupported','需要联盟形成、可执行契约或转移支付的偏离模型')
    if order not in ('simultaneous','sequential','hybrid'):
        raise Issue('needs-input','需要同时或顺序行动及其决策时点')
    if order!='simultaneous' and (s['typeKnowledge']=='private' or s['payoffKnowledge']=='type-dependent'):
        raise Issue('unsupported','动态不完全信息需要信息集、信念更新和序贯最优性检验')
    if order=='hybrid':
        raise Issue('unsupported','依赖图同时含顺序和并行决策，需要支持多阶段同时行动子博弈')
    if order=='sequential' and s['historyVisibility']=='restricted':
        raise Issue('unsupported','历史非公开，需要信息集上的策略求解，不能在每个真实节点分别优化')
    if order=='simultaneous' and s['multiRound']:
        raise Issue('unsupported','多轮同时行动需要跨轮条件策略和延续收益')
    missing=[]
    if order=='sequential' and s['rounds']==1:
        missing.append('声明的单决策时点与顺序行动矛盾，请确认时域')
    if s['coalitional'] is not False:
        missing.append('是否允许联盟偏离')
    if s['agreements'] not in ('none','nonbinding'):
        missing.append('协议是否可执行')
    if s['typeKnowledge'] not in ('public','private'):
        missing.append('类型是公开还是私有')
    if s['payoffKnowledge'] not in ('common','type-dependent'):
        missing.append('实际收益是否为共同知识或依赖私有类型')
    if order=='simultaneous' and s['rounds']!=1:
        missing.append('一次同时选择的时域')
    if order=='sequential' and s['historyVisibility']!='public':
        missing.append('决策者是否能观察完整历史')
    if missing:
        raise Issue('needs-input','；'.join(missing))
    if s['typeKnowledge']=='private':
        check(s['commonPayoffRule'] is True or
              (s['payoffKnowledge']=='common' and s['commonPayoffRule'] is None),
              '贝叶斯基准需要类型条件收益规则为共同知识')
        check(s['commonPrior'] is not False,'已明确没有共同先验；异质信念博弈未获支持','unsupported')
        check(s['commonPrior'] is True,'需确认共同先验')
        return 'pure-bayes-nash'
    check(s['payoffKnowledge']=='common','公开类型仍缺少共同知识的收益函数')
    return 'pure-nash' if order=='simultaneous' else 'backward-induction'


def analyze(task):
    report=dict(method=None,status=None,reason=None,missing=[],objective=None,limits=LIMITS,criterion=CRITERION,
                taskVersion=task.get('version'),meaning='尚无均衡结论。')
    try:
        domain=assessment(task)
        if domain:
            report['scenario']=domain
            if domain['missing']:
                raise Issue('needs-input','；'.join(domain['missing']))
        s,data=structure(task)
        report['structure']=s
        if task.get('solveStatus')=='blocked':
            raise Issue('needs-input','冻结任务仍有阻断问题：'+str([q['question'] for q in task['questions']]))
        method=route(s)
        solver,reason,objective=METHODS[method]
        report.update(method=method,reason=reason,objective=objective)
        spaces=[labels(s['actions'][p],'动作集合','actionsPerPlayer') for p in s['players']]
        if task.get('events'):
            raise Issue('unsupported','冻结任务含机会事件；当前顺序树无机会节点，静态表也未验证其期望收益归约')
        options={}
        if method=='backward-induction' and task['schema']=='cogame.task.v1':
            options['dependencies']={a['id']:a['after'] for actor in task['actors'] for a in values(actor,'actions')}
        report.update(solver(s['players'],spaces,data,**options))
    except (Issue,KeyError,TypeError,ValueError) as e:
        status=e.status if isinstance(e,Issue) else 'needs-input'
        msg=str(e)
        report.update(status=status,reason=(report['reason']+' '+msg) if report['reason'] else msg)
        if status=='needs-input':
            report['missing']=msg.split('；')
        elif 'structure' in report:
            report['missing']=[k for k in ('payoffKnowledge','typeKnowledge','agreements','coalitional')
                               if report['structure'][k] is None]
    return report


def main():
    from co.simulate import load,run,FixedPolicy
    parser=argparse.ArgumentParser(description='CoGame 有限博弈基准')
    parser.add_argument('task',type=Path)
    parser.add_argument('--simulate',type=Path,metavar='EXPERIMENT')
    parser.add_argument('--seed',type=int,default=31)
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    # Preserve JSON decimal literals for exact comparisons; the simulator uses its native numeric loader.
    task=json.loads(args.task.read_text('utf-8'),parse_float=str)
    result=analyze(task)
    if args.simulate:
        sim=dict(kind='fixed-policy-simulation',meaning='指定策略的一次样本路径，不能作为均衡或最优性证明。')
        try:
            profile=load(args.simulate)
            record=run(load(args.task),profile['setup'],FixedPolicy(profile['policy']),args.seed)
            sim.update(status='completed',record=record)
        except (KeyError,ValueError,OSError,TypeError) as e:
            sim.update(status='unavailable',reason=str(e))
        result['simulation']=sim
    body=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
    if args.out:
        args.out.write_text(body+'\n',encoding='utf8')
    else:
        print(body)


if __name__=='__main__':
    main()

"""Outer rule search; the inner optimization is delegated to solve.analyze."""
import argparse
import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from platform import python_version
from statistics import median
from time import perf_counter_ns
from co.benchmarks import Issue, check, labels, payoff_table, rational
from co.solve import analyze, route, structure

SELECTIONS=('highest-objective','lowest-objective')
VERSIONS=('grid','screen','refine','reference')


def grid(lo,hi,step):
    check(step>0 and hi>=lo,'参数区间或步长无效')
    count=(hi-lo)/step
    check(count.denominator==1,'步长必须整除区间')
    check(count<=10000,'单次网格上限为 10001 点','size-limit')
    return [lo+i*step for i in range(int(count)+1)]


class Mechanism:
    def __init__(self, task):
        structure_info,data=structure(task)
        check(route(structure_info)=='pure-nash' and task['schema']=='cogame.benchmark.v1',
              '支付搜索目前支持有限静态完全信息收益表','unsupported')
        self.task=task
        self.players=structure_info['players']
        spaces=[labels(structure_info['actions'][p],'动作集合','actionsPerPlayer') for p in self.players]
        self.base=payoff_table(data.get('payoffs'),spaces)
        config=task['mechanism']
        check(config.get('budgetScope')=='maximum-promised-payment','需要显式声明全结果最大承诺支付预算口径')
        parameter=config['parameter']
        check(parameter['meaning'] and parameter['unit'],'参数需要配置含义和单位')
        self.lo,self.hi=map(rational,parameter['range'])
        check(0<=self.lo<self.hi,'支付参数需要非负区间')
        self.steps={k:rational(config['steps'][k]) for k in ('coarse','local','reference')}
        coarse,local,ref=self.steps.values()
        check(0<ref<local<coarse and (coarse/local).denominator==1 and (local/ref).denominator==1,
              '粗网格、局部网格和参考网格必须嵌套')
        grid(self.lo,self.hi,coarse)
        grid(self.lo,self.hi,ref)
        self.budget=rational(config['budget'])
        self.cost=rational(config['objective']['paymentCost'])
        check(self.budget>=0 and self.cost>=0,'预算或目标中的支付成本系数为负')
        self.primary=config['selection']
        check(self.primary in SELECTIONS,'未知均衡选择规则')
        exits=config['outside']
        check(set(exits)==set(self.players),'每个主体均需退出动作与退出收益')
        self.outside=[rational(exits[p]['payoff']) for p in self.players]
        for p,space in zip(self.players,spaces):
            check(exits[p]['action'] in space,'退出动作未出现在内层动作空间')
        self.effects={}
        self.coop=set()
        for row in config['outcomes']:
            a=tuple(row['actions'])
            w=tuple(map(rational,row['paymentWeights']))
            check(a in self.base and a not in self.effects and len(w)==len(self.players) and min(w)>=0,
                  '结果重复、未知或支付权重无效')
            check(type(row['cooperation']) is bool,'需明确是否为合作结果')
            for i,p in enumerate(self.players):
                if a[i]==exits[p]['action']:
                    check(self.base[a][i]==self.outside[i] and w[i]==0,'退出动作必须保证配置的退出收益')
                    check(not row['cooperation'],'合作结果不能包含退出动作')
            self.effects[a]=(w,rational(row['plannerValue']))
            if row['cooperation']:
                self.coop.add(a)
        check(set(self.effects)==set(self.base) and self.coop,'需要覆盖全部结果并指定合作结果')
        self.maxWeight=max(sum(w) for w,_ in self.effects.values())
        # For nonnegative linear transfers, these necessary conditions are exact intervals.
        self.windows=[]
        for a in sorted(self.coop):
            low=self.lo
            high=min(self.hi,self.budget/self.maxWeight) if self.maxWeight else self.hi
            for u,w,reserve in zip(self.base[a],self.effects[a][0],self.outside):
                if w:
                    low=max(low,(reserve-u)/w)
                elif u<reserve:
                    break
            else:
                if low<=high:
                    self.windows.append((low,high))

    def evaluate(self,x,screen):
        commitment=x*self.maxWeight
        over=max(Fraction(0),commitment-self.budget)
        if screen and not any(lo<=x<=hi for lo,hi in self.windows):
            return dict(x=x,pruned='budget' if over else 'cooperation-exit-bounds',
                        budgetExcess=over,selected={})
        payoffs=[dict(actions=list(a),payoffs=[str(u+x*w) for u,w in zip(base,self.effects[a][0])])
                 for a,base in self.base.items()]
        inner=dict(self.task,game=dict(self.task['game'],payoffs=payoffs))
        result=analyze(inner)
        check(result['status'] in ('solved','no-pure-equilibrium'),result['reason'],result['status'])
        equilibria=[]
        for s in result['solutions']:
            a=tuple(s['actions'][p] for p in self.players)
            u=list(map(rational,s['payoffs']))
            w,value=self.effects[a]
            payment=x*sum(w)
            deficits={p:max(Fraction(0),v-pay) for p,v,pay in zip(self.players,self.outside,u)}
            equilibria.append(dict(actions=a,payoffs=dict(zip(self.players,u)),payments=dict(zip(self.players,[x*v for v in w])),
                objective=value-self.cost*payment,cooperation=a in self.coop,exitShortfalls=deficits,
                feasible=a in self.coop and not over and not any(deficits.values())))
        selected={}
        for name in SELECTIONS:
            if equilibria:
                sign=-1 if name=='highest-objective' else 1
                # Equilibrium selection precedes the outer feasibility test.
                selected[name]=min(equilibria,key=lambda e:(sign*e['objective'],e['actions']))
        return dict(x=x,pruned=None,budgetExcess=over,commitment=commitment,equilibriumCount=len(equilibria),selected=selected)

    def search(self,version):
        check(version in VERSIONS,'未知搜索版本')
        start=perf_counter_ns()
        points=grid(self.lo,self.hi,self.steps['reference' if version=='reference' else 'coarse'])
        records={x:self.evaluate(x,version in ('screen','refine')) for x in points}
        brackets=[]
        if version=='refine':
            def signature(row):
                return tuple(row['selected'].get(s,{}).get('feasible',False) for s in SELECTIONS)
            edges=[v for window in self.windows for v in window]
            for lo,hi in zip(points,points[1:]):
                if signature(records[lo])!=signature(records[hi]) or any(lo<=v<=hi for v in edges):
                    brackets.append([lo,hi])
                    for x in grid(lo,hi,self.steps['local'])[1:-1]:
                        records[x]=self.evaluate(x,True)
        records=dict(sorted(records.items()))
        stats={}
        for name in SELECTIONS:
            feasible=[(x,row['selected'][name]) for x,row in records.items()
                      if row['selected'].get(name,{}).get('feasible')]
            best=max(feasible,key=lambda pair:(pair[1]['objective'],-pair[0]),default=None)
            stats[name]=dict(feasibleCount=len(feasible),best=dict(x=best[0],**best[1]) if best else None,
                observedRejected=Counter(reason for row in records.values() if not row['pruned']
                    for reason in violations(row,name)))
        calls=sum(row['pruned'] is None for row in records.values())
        return dict(version=version,considered=len(records),innerSolves=calls,pruned=len(records)-calls,
                    pruningReasons=Counter(r['pruned'] for r in records.values() if r['pruned']),
                    multipleEquilibriaObserved=sum(r.get('equilibriumCount',0)>1 for r in records.values()),
                    selectionChangesFeasibility=sum(selection_disagrees(r) for r in records.values()),
                    selections=stats,refinedBrackets=brackets,elapsedMs=(perf_counter_ns()-start)/1e6,
                    candidates=list(records.values()))


def selection_disagrees(row):
    feasible=[row['selected'].get(s,{}).get('feasible',False) for s in SELECTIONS]
    return feasible[0]!=feasible[1]


def violations(row,selection):
    if row['budgetExcess']:
        yield 'budget'
    e=row['selected'].get(selection)
    if not e:
        yield 'no-pure-equilibrium'
    else:
        if not e['cooperation']:
            yield 'noncooperation'
        if any(e['exitShortfalls'].values()):
            yield 'below-exit'


def compare(task,repeats=3):
    check(type(repeats) is int and 1<=repeats<=20,'重复次数范围为 1–20')
    start=perf_counter_ns()
    model=Mechanism(task)
    preparation_ms=(perf_counter_ns()-start)/1e6
    reports={}
    for name in VERSIONS:
        times=[]
        for _ in range(repeats):
            r=model.search(name)
            times.append(r['elapsedMs'])
        r.update(elapsedMs=median(times),runsMs=times)
        reports[name]=r
    ref=reports['reference']
    for r in reports.values():
        for s in SELECTIONS:
            current=r['selections'][s]
            b=current['best']
            target=ref['selections'][s]['best']
            current['gapToReference']=target['objective']-b['objective'] if target and b else None
            current['referenceComparison']=('compared' if b and target else
                'missed-reference-feasibility' if target else 'neither-grid-has-feasible-point')
    # --mode reference exports the complete point-by-point reference audit.
    ref.pop('candidates')
    digest=sha256(json.dumps(task,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    return dict(schema='cogame.mechanism-comparison.v1',inputDigest=digest,innerMethod='pure-nash',
                pythonVersion=python_version(),repeats=repeats,players=model.players,
                parameter=task['mechanism']['parameter'],budget=model.budget,outside=task['mechanism']['outside'],
                objective=task['mechanism']['objective'],primarySelection=model.primary,steps=model.steps,
                necessaryIntervals=model.windows,continuousInfeasibilityCertified=not model.windows,
                preparationMs=preparation_ms,budgetScope=task['mechanism']['budgetScope'],
                timing='同进程，每次独立执行，含筛选、内层求解与汇总，不含配置验证及文件读写；单位毫秒',
                versions=reports)


def main():
    parser=argparse.ArgumentParser(description='协调机制参数搜索')
    parser.add_argument('task',type=Path)
    parser.add_argument('--mode',choices=('compare',*VERSIONS),default='compare')
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    task=json.loads(args.task.read_text('utf8'),parse_float=str)
    report=compare(task,args.repeats) if args.mode=='compare' else Mechanism(task).search(args.mode)
    body=json.dumps(report,ensure_ascii=False,indent=2,default=str)
    if args.out:
        args.out.write_text(body+'\n','utf8')
    else:
        print(body)


if __name__=='__main__':
    try:
        main()
    except (Issue,KeyError,TypeError,OSError,ValueError) as exc:
        raise SystemExit('搜索未完成：'+str(exc)) from None

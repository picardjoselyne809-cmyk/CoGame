"""Exact finite-game algorithms. Player order is preserved in every vector."""
from fractions import Fraction
from itertools import product
from math import prod

LIMITS=dict(players=8,actionsPerPlayer=8,typesPerPlayer=4,payoffRows=4096,
            strategyProfiles=32768,deviationWork=1000000,treeNodes=2048,treeDepth=64)
CRITERION='精确有理数；仅当单方偏离增益严格大于 0 时排除，容差为 0。'


class Issue(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status=status


def check(condition,message,status='needs-input'):
    if not condition:
        raise Issue(status,message)


def bounded(n,key):
    check(n<=LIMITS[key],f'{key} 需要 {n}，上限为 {LIMITS[key]}','size-limit')


def rational(v):
    check(type(v) in (int,float,str),'收益和概率需要有限有理数')
    try:
        return Fraction(str(v))
    except (ValueError,ZeroDivisionError,OverflowError):
        raise Issue('needs-input','收益或概率不是有效有理数') from None


def labels(xs,label,limit):
    check(isinstance(xs,list) and xs and all(isinstance(x,str) and x for x in xs),label+' 需要非空标识数组')
    check(len(set(xs))==len(xs),label+' 含重复标识')
    bounded(len(xs),limit)
    return xs


def vector(v,n):
    check(isinstance(v,list) and len(v)==n,'收益向量必须覆盖每个参与方，并采用主体清单顺序')
    return tuple(map(rational,v))


def profile(v,spaces):
    check(isinstance(v,list) and len(v)==len(spaces) and all(x in s for x,s in zip(v,spaces)),'组合引用未知行动、类型或遗漏主体')
    return tuple(v)


def payoff_table(rows,spaces,types=None):
    n=len(spaces)
    expected=prod(map(len,spaces))*(prod(map(len,types)) if types else 1)
    bounded(expected,'payoffRows')
    check(isinstance(rows,list) and len(rows)==expected,f'需要完整收益表，共 {expected} 行')
    table={}
    for r in rows:
        a=profile(r['actions'],spaces)
        key=(profile(r['types'],types),a) if types else a
        check(key not in table,'收益表有重复组合')
        table[key]=vector(r['payoffs'],n)
    return table


def finish(solutions,checked,scope):
    return dict(status='solved' if solutions else 'no-pure-equilibrium',solutions=solutions,checked=checked,
                meaning=('列出该搜索范围内的全部纯策略均衡。' if solutions else
                         '已穷举该范围，未发现纯策略均衡；混合策略未经搜索。'),searchScope=scope)


def normal(players,spaces,data):
    size=prod(map(len,spaces))
    bounded(size,'strategyProfiles')
    bounded(size*sum(map(len,spaces)),'deviationWork')
    table=payoff_table(data.get('payoffs'),spaces)
    solutions=[]
    for a,u in table.items():
        deviations=[{alt:table[a[:i]+(alt,)+a[i+1:]][i]-u[i] for alt in space}
                    for i,space in enumerate(spaces)]
        gains=[max(row.values()) for row in deviations]
        if max(gains)==0:
            solutions.append(dict(actions=dict(zip(players,a)),payoffs=list(map(str,u)),
                                  maxDeviationGain=dict(zip(players,map(str,gains))),
                                  deviationGains={p:{k:str(v) for k,v in row.items()} for p,row in zip(players,deviations)}))
    return finish(solutions,size,'全部联合纯动作组合')


def bayesian(players,spaces,data):
    raw=data.get('types')
    check(isinstance(raw,dict) and set(raw)==set(players),'需要每个主体完整的有限类型集合')
    types=[labels(raw[p],'类型','typesPerPlayer') for p in players]
    plan_count=prod(len(s)**len(t) for s,t in zip(spaces,types))
    bounded(plan_count,'strategyProfiles')
    bounded(plan_count*prod(map(len,types))*sum(map(len,spaces)),'deviationWork')
    prior=data.get('prior')
    check(isinstance(prior,list) and prior,'需要共同先验的联合类型概率表')
    weights={}
    for row in prior:
        t=profile(row['types'],types)
        w=rational(row['probability'])
        check(w>=0 and t not in weights,'先验概率为负或类型组合重复')
        weights[t]=w
    check(sum(weights.values())==1,'共同先验概率之和必须精确等于 1')
    mass={(i,t):sum(w for ts,w in weights.items() if ts[i]==t) for i,ts in enumerate(types) for t in ts}
    check(all(mass.values()),'有零边际概率类型；请明确其条件信念或移除该类型')
    table=payoff_table(data.get('payoffs'),spaces,types)
    if data.get('payoffKnowledge')=='common':
        reference={}
        for (_,actions),u in table.items():
            check(reference.setdefault(actions,u)==u,'已声明实际收益为共同知识，但收益表随私有类型变化')
    indices={t:tuple(types[i].index(v) for i,v in enumerate(t)) for t in weights}
    strategies=[list(product(actions,repeat=len(ts))) for actions,ts in zip(spaces,types)]
    solutions=[]
    for plans in product(*strategies):
        # At each type compare every alternative with the prescribed action.
        delta={(i,v,a):Fraction(0) for i,ts in enumerate(types) for v in ts for a in spaces[i]}
        expected=[Fraction(0)]*len(players)
        for t,w in weights.items():
            if not w:
                continue
            a=tuple(plan[idx] for plan,idx in zip(plans,indices[t]))
            u=table[t,a]
            for i,space in enumerate(spaces):
                expected[i]+=w*u[i]
                for alt in space:
                    delta[i,t[i],alt]+=w*(table[t,a[:i]+(alt,)+a[i+1:]][i]-u[i])
        if max(delta.values())==0:
            certificate={p:{t:str(max(delta[i,t,a] for a in spaces[i])/mass[i,t]) for t in types[i]}
                         for i,p in enumerate(players)}
            solutions.append(dict(plans={p:dict(zip(ts,plan)) for p,ts,plan in zip(players,types,plans)},
                                  expectedPayoffs=list(map(str,expected)),maxInterimDeviationGain=certificate,
                                  interimDeviationGains={p:{t:{a:str(delta[i,t,a]/mass[i,t]) for a in spaces[i]}
                                      for t in types[i]} for i,p in enumerate(players)}))
    return finish(solutions,plan_count,'每个主体从自身类型到行动的全部确定性映射组合')


def backward(players,spaces,data,*,dependencies=None):
    root=data.get('tree')
    check(isinstance(root,dict),'需要完整博弈树（所有合法分支、决策者与终局收益）')
    count=0
    policy=[]
    def visit(node,path,exited=()):
        nonlocal count
        count+=1
        bounded(count,'treeNodes')
        bounded(len(path),'treeDepth')
        check(isinstance(node,dict),'无效树节点')
        check(not any(k in node for k in ('chance','probability','informationSet','simultaneous')),
              '机会、非单点信息集与同时行动节点不在此逆向归纳基准范围','unsupported')
        if 'payoffs' in node:
            check('moves' not in node and 'actor' not in node,'终局不能同时有行动')
            return vector(node['payoffs'],len(players)),[]
        check(node.get('actor') in players,'需要单一已知决策者；当前不支持机会或同时行动节点')
        i=players.index(node['actor'])
        check(players[i] not in exited,'已退出的主体不能再行动')
        moves=node.get('moves')
        check(isinstance(moves,list) and moves,'决策节点缺少合法行动')
        names=labels([m['action'] for m in moves],'节点动作','actionsPerPlayer')
        check(all(a in spaces[i] for a in names),'树节点出现未声明的行动')
        if dependencies is not None:
            for a in names:
                if a not in ('@pass','@exit'):
                    check(a not in path and set(dependencies[a])<=set(path),'树路径重复执行动作或缺少冻结任务的前置动作：'+a)
        options=[visit(m['next'],path+[m['action']],exited+(players[i],) if m['action']=='@exit' else exited)
                 for m in moves]
        best=max(range(len(options)),key=lambda j:options[j][0][i])
        u,continuation=options[best]
        policy.append(dict(history=path,actor=players[i],action=names[best],
                           continuationPayoffs={a:list(map(str,v[0])) for a,v in zip(names,options)},
                           maxDeviationGain=str(max(v[0][i]-u[i] for v in options))))
        return u,[names[best],*continuation]
    u,path=visit(root,[])
    check({row['actor'] for row in policy}==set(players),'博弈树没有为每个声明的参与方给出决策节点')
    for p,actions in zip(players,spaces):
        included={a for node in policy if node['actor']==p for a in node['continuationPayoffs']}
        check(included==set(actions),'博弈树未覆盖该参与方声明的动作：'+p)
    return dict(status='solved',meaning='一个纯策略子博弈精炼均衡；并列时按输入分支顺序取首项。包含离轨子博弈。',
                checkedNodes=count,solution=dict(path=path,payoffs=list(map(str,u)),policy=policy))

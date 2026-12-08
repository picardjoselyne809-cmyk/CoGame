"""Event-anchored search and readable, deterministic research reports."""
import re


def identify(description):
    first=re.split(r'[。！？\n]',description)[0]
    name=re.sub(r'^(请|研究|分析|关于|请研究)+','',first).strip()[:90]
    name=re.split(r'[，,；;]',name)[0]
    rivers=[]
    for word in re.findall(r'[\u4e00-\u9fff]{2,12}(?:河|湖|江)',first):
        tail=word[-3:]
        if tail not in ('跨区域','长江','沿线河','水污染','跨界河','交界河','上游河','下游河') and tail not in rivers:rivers.append(tail)
    places=list(dict.fromkeys(w[-3:] for w in re.findall(r'[\u4e00-\u9fff]{2,10}(?:县|市|区)',first)))
    preferred=[x for x in rivers if x.endswith(('河','湖'))]
    if preferred:rivers=preferred
    if not places and rivers:
        prefix=first[:first.find(rivers[0])]
        found=re.search(r'[\u4e00-\u9fff]{2,6}$',prefix)
        if found:
            place=re.sub(r'^(研究|分析|关于|请研究)','',found.group())
            if len(place)>=2:places=[place[-2:]]
    # A name/river alone can be ambiguous; carry the original short place context too.
    lead=re.split(r'[，,；;]',name)[0][:50]
    query=' '.join(dict.fromkeys([lead,*places,*rivers])) or name[:55]
    return dict(name=name,anchors=rivers,places=places,query=query[:90],specific=bool(rivers))


def matches(event,doc):
    title=doc.get('title','')
    body=' '.join(s['text'] for s in doc.get('segments',[]))
    text=title+' '+body
    return bool(event.get('anchors') and any(x in text for x in event['anchors'])
                and (not event['places'] or any(x in text for x in event['places'])))


def markdown(job):
    labels={'queued':'等待执行','running':'进行中','paused':'已暂停','stopped':'已停止联网分析',
            'needs-input':'已结束：资料不足','failed':'已结束：执行失败','completed':'研究完成'}
    def clean(value):return str(value or '未取得').replace('|','／').replace('\n',' ')
    out=['# 事件研究报告','',f"**状态：{labels.get(job['status'],job['status'])}**",'',
         '## 研究对象',job.get('event',{}).get('name',job['description']),
         f"研究时点：{job['asOf']}  ",f"研究编号：{job['id']}  ",f"结束时间：{job.get('endedAt') or '尚未结束'}",'',
         '## 停止原因或研究结论',job.get('stopReason') or ('模型已完成计算，请结合参数假设审阅。' if job['status']=='completed' else '研究仍在进行，以下为当前资料。'),'',
         '## 已取得的本案资料']
    event_docs=[d for d in job['documents'] if d.get('researchScope')=='event']
    if not event_docs:out.append('尚未取得可匹配本事件名称与地点的直接原文。输入描述不作为已核实事实。')
    for d in event_docs:out.append(f"- {clean(d.get('title'))}：{d['url']}")
    out+=['','## 本案事实摘录（待人工核查）']
    seen=set()
    for c in job['claims']:
        if c['sourceId'] not in {d['id'] for d in event_docs}:continue
        key=(c['sourceId'],c['quote'])
        if key in seen:continue
        seen.add(key);out.append(f"- {clean(c.get('statement'))}\n  - 原文：{clean(c['quote'])}\n  - 来源：{c.get('sourceUrl','')}；位置：{clean(c.get('locator'))}")
    if not seen:out.append('暂无可列出的本案事实摘录。')
    out+=['','## 本案事件发展时间线','| 时间 | 事件 | 类型 | 来源 |','| --- | --- | --- | --- |']
    rows=job.get('timeline',{}).get('rows',[])
    for r in rows:out.append(f"| {r['time']} | {clean(r['subject'])} | {r['label']} | {r['url']} |")
    if not rows:out.append('尚无带明确日期和本案原文依据的事件节点。')
    out+=['','## 法律政策单独分析','法律政策的发布、生效、修订及废止记录不计入本案事件时间线。适用性未知时保留未知。']
    laws=job.get('policyAnalysis',[])
    for d in laws:
        out.append(f"\n### {clean(d.get('title'))}\n来源：{d['url']}\n\n适用性：{d.get('applicability','尚未核实适用主体、地域、版本和效力，不能直接作为授权结论。')}")
        for kind,label in (('published','文件发布'),('effective','生效'),('amended','修订'),('repealed','废止')):
            dates=list(dict.fromkeys(r['time'] for r in d.get('lifecycle',[]) if r['kind']==kind))
            out.append(f"- {label}时间："+('、'.join(dates) if dates else '未知'))
        for r in d.get('lifecycle',[]):out.append(f"- {r['label']}：{r['time']}；{clean(r['subject'])}")
        for c in d.get('provisions',[]):out.append(f"- 条文或政策陈述：{clean(c['statement'])}；原文：{clean(c['quote'])}；位置：{clean(c['locator'])}")
    if not laws:out.append('本轮未取得可单独分析的法律政策原文。')
    out+=['','## 建模与算法']
    result=job.get('result') or {}
    out.append('算法：'+clean(result.get('method')))
    out.append('计算状态：'+clean(result.get('status')))
    if not job.get('candidateModel'):out.append('未形成可计算模型，未实施博弈求解，不能据此给出理想治理结果。')
    else:
        out.append('候选主体：'+ '、'.join(clean(a.get('name') or a.get('id')) for a in job['candidateModel'].get('actors',[])))
        for key in ('equilibria','sensitivity','missing','validation'):
            if result.get(key):out.append(f"- {key}：{clean(result[key])}")
    out+=['','## 已记录的数据缺口']
    for gap in dict.fromkeys(job.get('modelGaps',[])):out.append('- '+clean(gap))
    if not job.get('modelGaps'):out.append('本轮尚未完成数据缺口分析。')
    out+=['','## 搜索与读取记录',f"执行 {len(job['searches'])} 次查询，读取 {len(job['documents'])} 份不同原文。未找到不等于资料不存在。"]
    for s in job['searches']:out.append(f"- 查询：{clean(s['query'])}；结果："+'、'.join(x['code'] for x in s['statuses']))
    return '\n'.join(out)+'\n'

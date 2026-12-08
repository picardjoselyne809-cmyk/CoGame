"""Event-anchored search and readable, deterministic research reports."""
import re


def identify(description, extracted=None):
    first=re.split(r'[。！？\n]',description)[0]
    name=re.split(r'[，,；;]',re.sub(r'^(?:请研究|研究|分析|关于|请)+','',first).strip())[0][:90]
    # Common two-character water names cannot be recovered by taking the last three characters.
    known=('汉江','长江','黄河','珠江','淮河','海河','辽河','松花江','黑龙江','嘉陵江')
    rivers=[x for x in known if x in name]
    if not rivers:
        rivers=list(dict.fromkeys(w[-3:] for w in re.findall(r'[\u4e00-\u9fff]{2,12}(?:河|湖|江)',name)
                                  if w[-3:] not in ('跨界河','交界河','上游河','下游河','沿线河')))
        preferred=[x for x in rivers if x.endswith(('河','湖'))]
        if preferred:rivers=preferred
    prefix=name[:min((name.find(x) for x in rivers),default=len(name))]
    # Strip administrative suffixes as boundaries; never extract 区 from 跨区域.
    prefix=re.sub(r'跨区域|跨地区|跨界|协同处置|污染事件',' ',prefix)
    places=[]
    for chunk in re.findall(r'[\u4e00-\u9fff]+',prefix):
        for piece in re.split(r'省|市|县|区|镇|乡',chunk):
            if len(piece)==2:places.append(piece)
            elif len(piece)==4:places.extend([piece[:2],piece[2:]])
            elif len(piece)==6:places.extend([piece[:2],piece[2:4],piece[4:]])
    places=list(dict.fromkeys(places))
    terms=[x for x in ('船舶','排污','偷排','浑浊','施工','泄漏','镉','铊','锑') if x in description]
    if isinstance(extracted,dict):
        def entities(key,water=False):
            values=extracted.get(key,[])
            if not isinstance(values,list):return []
            return list(dict.fromkeys(x for x in values if isinstance(x,str) and 2<=len(x)<=16 and x in description
                and not any(w in x for w in ('跨区','区域','协同','处置','事件','污染')) and (not water or x.endswith(('江','河','湖','水库')))
                and (not water or not any(x!=core and x.endswith(core) for core in known))))[:8]
        waters=entities('waterbodies',True);locations=entities('locations')
        if waters:rivers=waters
        if locations:places=locations
    query=' '.join(dict.fromkeys([*places,*rivers,*terms[:2]]))[:90]
    variants=list(dict.fromkeys([query,' '.join([*places[1::2],*rivers,*terms[:2]]),' '.join([*rivers,*places[:2],*terms[:2]]),' '.join([*places[-2:],*rivers,*terms[:2]])]))
    return dict(name=name,anchors=rivers,places=places,keywords=terms,query=query,queries=variants,
                specific=bool(rivers and places),extraction='model-validated' if extracted else 'fallback-tokenized')


def policy_document(doc):
    title=doc.get('title','')
    return bool(re.search(r'规定|条例|办法|预案|规划|实施方案|协议|细则|政策解读|防治法|保护法|法律|法规|印发.*通知',title))


def policy_relevant(event,doc):
    title=doc.get('title','')
    if any(t in title for t in ('中华人民共和国','国务院','生态环境部')):return True
    if any(t in title for t in event.get('places',[])):return True
    text=' '.join(x['text'] for x in doc.get('segments',[]))
    return any(t in text for t in event.get('anchors',[])) and any(t in text for t in event.get('places',[]))


def matches(event,doc):
    title=doc.get('title','')
    if policy_document(doc) or any(x in title for x in ('政府工作报告','典型案例','整改情况的公示','禁捕')):return False
    body=' '.join(s['text'] for s in doc.get('segments',[]))
    text=title+' '+body
    return bool(event.get('anchors') and any(x in text for x in event['anchors'])
                and (not event['places'] or any(x in text for x in event['places']))
                and (not event.get('keywords') or any(x in text for x in event['keywords'])))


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
    out+=['','## 本案事件发展时间线','| 时间 | 事件 | 类型 | 日期依据 | 来源 |','| --- | --- | --- | --- | --- |']
    rows=job.get('timeline',{}).get('rows',[])
    for r in rows:out.append(f"| {r['time']} | {clean(r['subject'])} | {r['label']} | {clean(r.get('dateBasis','原文完整日期'))} | {r['url']} |")
    if not rows:out.append('尚无带明确日期和本案原文依据的事件节点。')
    contexts=list(dict.fromkeys((r.get('contextQuote',''),r.get('contextLocator',''),r['url']) for r in rows if r.get('contextQuote')))
    for quote,locator,url in contexts:out.append(f'\n日期上下文：{clean(quote)}；位置：{clean(locator)}；来源：{url}')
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
    for s in job['searches']:
        out.append(f"- 查询：{clean(s['query'])}")
        names={'read-failed-cached':'沿用本轮读取失败记录','separate-policy':'政策资料另列分析','unrelated-policy':'政策地域不匹配','background':'背景资料，非本案','other-event':'其他事件','read':'已读取原文','unrelated-to-event':'未匹配本案实体或主题','read-failed':'读取失败','not-policy-document':'不是法律政策原文','document-limit':'达到原文数量上限','search-failed':'搜索调用失败'}
        for item in s['statuses']:out.append(f"  - {clean(item.get('url'))}：{item.get('reason') or names.get(item['code'],item['code'])}")
    return '\n'.join(out)+'\n'

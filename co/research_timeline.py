"""Evidence-bound source chronology and event chronology; unknown dates stay unknown."""
from datetime import date, datetime
import hashlib
import json
import re

KINDS={'published':'发布','effective':'生效','amended':'修订','repealed':'废止',
       'occurred':'发生','discovered':'发现','reported':'上报','notified':'通报',
       'response':'响应','dispatched':'调度','controlled':'控制','terminated':'终止'}


def resolve_date(item,doc):
    """Only resolve month/day against a separately cited, same-document context."""
    value=item['time'];precision=item.get('precision','day');quote=item['quote']
    if precision=='month-day':
        found=re.fullmatch(r'(\d{2})-(\d{2})',value)
        if not found:raise ValueError()
        month,day=map(int,found.groups());date(2000,month,day)
        if not re.search(rf'0?{month}\s*月\s*0?{day}\s*日',quote):raise ValueError()
        return dict(item,dateBasis='年份未知，仅保留原文月日')
    if precision!='day' or re.search(r'\d{4}\s*年|\d{4}-\d{2}-\d{2}',quote):
        direct=dict(item,dateBasis='原文完整日期');direct.pop('contextQuote',None);direct.pop('contextLocator',None)
        return direct
    full=date.fromisoformat(value)
    if not re.search(rf'0?{full.month}\s*月\s*0?{full.day}\s*日',quote):raise ValueError()
    context=item.get('contextQuote','');locator=item.get('contextLocator')
    if not context or not any(s['locator']==locator and context in s['text'] for s in doc['segments']):raise ValueError()
    years=set(re.findall(r'\b(20\d{2})\b|(?<!\d)(20\d{2})\s*年',context))
    years={a or b for a,b in years}
    if years!={str(full.year)}:raise ValueError()
    basis=item.get('dateBasis')
    if basis=='explicit-context':
        if not re.search(rf'{full.year}\s*年',context):raise ValueError()
        label='年份由同篇明确年份上下文确定'
    elif basis=='publication-context':
        if doc.get('researchScope')!='event':raise ValueError()
        if not any('近日' in s['text'] or '近期' in s['text'] for s in doc['segments']):raise ValueError()
        source_text=next(s['text'] for s in doc['segments'] if s['locator']==item['locator'] and quote in s['text'])
        explicit_years=set(re.findall(r'(20\d{2})\s*年',source_text))
        if explicit_years and explicit_years!={str(full.year)}:raise ValueError()
        matched=re.search(r'(20\d{2})[-年](\d{1,2})[-月](\d{1,2})',context)
        if not matched or not re.search(r'发布|时间|日期',context):raise ValueError()
        published=date(*map(int,matched.groups()))
        if published.year!=full.year or not 0<=(published-full).days<=90:raise ValueError()
        if re.search(r'去年|往年|前年|回顾|曾于|当年|历史',quote):raise ValueError()
        label='年份据同篇发布时间与近期叙述推定（待核）'
    else:raise ValueError()
    return dict(item,dateBasis=label,contextQuote=context,contextLocator=locator)


def validate_times(items,documents):
    accepted=[];errors=[];docs={d['id']:d for d in documents}
    if not isinstance(items,list):return [],['时间记录必须为数组']
    for item in items[:100]:
        try:
            doc=docs[item['sourceId']];kind=item['kind'];quote=item['quote'];value=item['time']
            if kind not in KINDS or not isinstance(quote,str) or len(quote)<4:raise ValueError()
            if not any(s['locator']==item['locator'] and quote in s['text'] for s in doc['segments']):raise ValueError()
            item=resolve_date(item,doc)
            precision=item.get('precision','day')
            if precision=='day':date.fromisoformat(value)
            elif precision=='month':datetime.strptime(value,'%Y-%m')
            elif precision=='year':datetime.strptime(value,'%Y')
            elif precision=='month-day':date(2000,*map(int,value.split('-')))
            elif precision=='minute':
                datetime.fromisoformat(value)
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}',value):raise ValueError()
            else:raise ValueError()
            # Complete dates require direct evidence; contextual dates were checked separately above.
            nums=list(map(int,re.findall(r'\d+',value)))
            patterns=[rf'{nums[0]}\s*年'] if len(nums)==1 else [rf'{nums[0]}\s*年\s*0?{nums[1]}\s*月']
            if len(nums)>=3:patterns=[patterns[0]+rf'\s*0?{nums[2]}\s*日']
            iso=value in quote or (len(nums)>=3 and value[:10] in quote)
            contextual=item.get('contextQuote') or precision=='month-day'
            if not contextual and not iso and not any(re.search(p,quote) for p in patterns):raise ValueError()
            if precision=='minute' and not (value in quote or re.search(rf'0?{nums[3]}\s*(?:时|:)\s*0?{nums[4]}\s*(?:分)?',quote)):raise ValueError()
            target=item.get('subject')
            if kind in ('reported','notified','response','dispatched','controlled','terminated','discovered'):
                verbs={'reported':('上报','报送','报告'), 'notified':('通报','告知'), 'response':('响应','启动'),
                       'dispatched':('调度','下泄'), 'controlled':('控制','阻断'), 'terminated':('终止','解除'), 'discovered':('发现','监测')}
                if not any(v in quote for v in verbs[kind]):raise ValueError()
                if kind=='reported' and re.search(r'来源[:：].*(?:时间|发布)',quote) and not re.search(r'上报|报送',quote):raise ValueError()
            if not isinstance(target,str) or not target.strip() or len(target)>300:raise ValueError()
            record={k:item.get(k) for k in ('kind','time','precision','subject','sourceId','locator','quote','caseId','documentId','jurisdiction','supersedes')}
            record.update({k:item[k] for k in ('dateBasis','contextQuote','contextLocator') if k in item})
            record.update(precision=precision,url=doc['url'],knowledgeDate=doc.get('published'),verification='date-and-excerpt-matched; interpretation-needs-review')
            record['id']=hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            accepted.append(record)
        except (KeyError,ValueError,TypeError):errors.append('时间引用、日期精度或原文日期不匹配，未加入时间线')
    return list({r['id']:r for r in accepted}.values()),errors


def build_timeline(records,documents,cutoff):
    records=list({r['id']:r for r in records}.values())
    rows=[]
    for record in records:
        unresolved=record.get('precision')=='month-day'
        row=dict(record,label=KINDS[record['kind']],afterCutoff=False if unresolved else record['time'][:10]>cutoff,
                 knownAtCutoff=bool(not unresolved and record.get('knowledgeDate') and record['knowledgeDate']<=cutoff))
        rows.append(row)
    rows.sort(key=lambda r:(r.get('precision')=='month-day',r['time'],r['kind'],r['id']))
    conflicts=[];groups={}
    for row in rows:
        groups.setdefault((row.get('documentId') or row['subject'],row.get('caseId'),row['kind']),[]).append(row)
    for key,group in groups.items():
        if len({(r['time'],r['precision']) for r in group})>1:
            conflicts.append(dict(subject=key[0],kind=key[2],basis=[r['id'] for r in group],status='待核对版本或时间差异'))
    dates=[]
    for doc in documents:
        legal=[r for r in rows if r['sourceId']==doc['id'] and r['kind'] in ('published','effective','amended','repealed')]
        dates.append(dict(sourceId=doc['id'],url=doc['url'],published=doc.get('published'),
                          lifecycle=legal,meaning='未记录生效或废止时间表示未知，不表示已生效或仍有效。'))
    return dict(title='重要事件发展时间线',rows=rows,sourceDates=dates,conflicts=conflicts,
                missing=[dict(sourceId=d['id'],field='publication-date') for d in documents if not d.get('published')],
                meaning='事件时间与资料发布时间分别展示；事后报道可还原历史，不因此成为当时可见信息。相对日期和未知日期不强行补全。')


def extract_event_dates(documents,case_id):
    """Conservative fallback: dated event actions, never policy lifecycle or inferred relative days."""
    items=[]
    for doc in documents:
        if doc.get('researchScope')!='event':continue
        contexts=[s for s in doc['segments'] if re.search(r'(?:发布时间|发布日期|时间)[:：\s]*(20\d{2})[-年]\d{1,2}[-月]\d{1,2}',s['text'])]
        for segment in doc['segments']:
            text=segment['text']
            for match in re.finditer(r'(?:(20\d{2})年)?(\d{1,2})月(\d{1,2})日',text):
                following=re.search(r'(?:(?:20\d{2})年)?\d{1,2}月\d{1,2}日',text[match.end():])
                end=match.end()+following.start() if following else len(text)
                quote=text[match.start():end][:1500]
                if re.search(r'去年|往年|前年|回顾|曾于|历史',text[max(0,match.start()-20):match.end()]):continue
                kind=next((k for k,verbs in [('discovered',('发现','监测')),('reported',('上报','报送')),('notified',('通报','告知')),('response',('启动','响应')),('controlled',('控制','阻断')),('occurred',('约谈','处罚','处置','移交'))] if any(v in quote for v in verbs)),None)
                if not kind:continue
                year,month,day=match.groups();item=dict(sourceId=doc['id'],locator=segment['locator'],quote=quote,kind=kind,subject=case_id+'：'+quote[:100],caseId=case_id)
                if year:item.update(time=f'{year}-{int(month):02d}-{int(day):02d}',precision='day')
                elif contexts and any('近日' in x['text'] for x in doc['segments']):
                    context=contexts[0];year=re.search(r'20\d{2}',context['text']).group()
                    item.update(time=f'{year}-{int(month):02d}-{int(day):02d}',precision='day',dateBasis='publication-context',contextQuote=context['text'],contextLocator=context['locator'])
                else:item.update(time=f'{int(month):02d}-{int(day):02d}',precision='month-day')
                accepted,_=validate_times([item],[doc])
                if not accepted and not match.group(1):
                    item.update(time=f'{int(month):02d}-{int(day):02d}',precision='month-day');item.pop('contextQuote',None);item.pop('contextLocator',None)
                    accepted,_=validate_times([item],[doc])
                items.extend(accepted)
    return list({r['id']:r for r in items}.values())

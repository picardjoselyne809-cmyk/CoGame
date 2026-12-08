"""Evidence-bound source chronology and event chronology; unknown dates stay unknown."""
from datetime import date, datetime
import hashlib
import json
import re

KINDS={'published':'发布','effective':'生效','amended':'修订','repealed':'废止',
       'occurred':'发生','discovered':'发现','reported':'上报','notified':'通报',
       'response':'响应','dispatched':'调度','controlled':'控制','terminated':'终止'}


def validate_times(items,documents):
    accepted=[];errors=[];docs={d['id']:d for d in documents}
    if not isinstance(items,list):return [],['时间记录必须为数组']
    for item in items[:100]:
        try:
            doc=docs[item['sourceId']];kind=item['kind'];quote=item['quote'];value=item['time']
            if kind not in KINDS or not isinstance(quote,str) or len(quote)<4:raise ValueError()
            if not any(s['locator']==item['locator'] and quote in s['text'] for s in doc['segments']):raise ValueError()
            precision=item.get('precision','day')
            if precision=='day':date.fromisoformat(value)
            elif precision=='month':datetime.strptime(value,'%Y-%m')
            elif precision=='year':datetime.strptime(value,'%Y')
            elif precision=='minute':
                datetime.fromisoformat(value)
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}',value):raise ValueError()
            else:raise ValueError()
            # Require the full stated date in the cited text. Never infer a year from publication.
            nums=list(map(int,re.findall(r'\d+',value)))
            patterns=[rf'{nums[0]}\s*年'] if len(nums)==1 else [rf'{nums[0]}\s*年\s*0?{nums[1]}\s*月']
            if len(nums)>=3:patterns=[patterns[0]+rf'\s*0?{nums[2]}\s*日']
            iso=value in quote or (len(nums)>=3 and value[:10] in quote)
            if not iso and not any(re.search(p,quote) for p in patterns):raise ValueError()
            if precision=='minute' and not (value in quote or re.search(rf'0?{nums[3]}\s*(?:时|:)\s*0?{nums[4]}\s*(?:分)?',quote)):raise ValueError()
            target=item.get('subject')
            if kind in ('reported','notified','response','dispatched','controlled','terminated','discovered'):
                verbs={'reported':('上报','报送','报告'), 'notified':('通报','告知'), 'response':('响应','启动'),
                       'dispatched':('调度','下泄'), 'controlled':('控制','阻断'), 'terminated':('终止','解除'), 'discovered':('发现','监测')}
                if not any(v in quote for v in verbs[kind]):raise ValueError()
                if kind=='reported' and re.search(r'来源[:：].*(?:时间|发布)',quote) and not re.search(r'上报|报送',quote):raise ValueError()
            if not isinstance(target,str) or not target.strip() or len(target)>300:raise ValueError()
            record={k:item.get(k) for k in ('kind','time','precision','subject','sourceId','locator','quote','caseId','documentId','jurisdiction','supersedes')}
            record.update(precision=precision,url=doc['url'],knowledgeDate=doc.get('published'),verification='date-and-excerpt-matched; interpretation-needs-review')
            record['id']=hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            accepted.append(record)
        except (KeyError,ValueError,TypeError):errors.append('时间引用、日期精度或原文日期不匹配，未加入时间线')
    return list({r['id']:r for r in accepted}.values()),errors


def build_timeline(records,documents,cutoff):
    records=list({r['id']:r for r in records}.values())
    rows=[]
    for record in records:
        row=dict(record,label=KINDS[record['kind']],afterCutoff=record['time'][:10]>cutoff,
                 knownAtCutoff=bool(record.get('knowledgeDate') and record['knowledgeDate']<=cutoff))
        rows.append(row)
    rows.sort(key=lambda r:(r['time'],r['kind'],r['id']))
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

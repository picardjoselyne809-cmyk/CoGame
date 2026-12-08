"""Resumable, owner-scoped public research through six explicit stages."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from threading import RLock, Thread
from uuid import uuid4
from co.evidence import require, day
from co.scenarios import profile, research_plan, catalog
from co.web_research import BraveSearch, canonical_source_url, ResearchDocuments, read_document, create_public_search
from co.research_llm import ResearchLLM
from co.research_evidence import validate_claims, assess_claims, DIMENSIONS
from co.research_model import solve_model, validate_external
from co.research_timeline import validate_times, build_timeline, extract_event_dates
from co.research_event import identify, matches, markdown, policy_document

TERMINAL={'completed','needs-input','failed','stopped'}


class ResearchPipeline:
    def __init__(self, store, roles, search_cfg=None, model_cfg=None, *, search=None, llm=None, reader=None):
        self.store,self.roles=store,roles
        self.search_cfg=search_cfg
        self.search=search if search is not None else create_public_search(search_cfg) if search_cfg else None
        self.llm=llm if llm is not None else ResearchLLM(model_cfg,store)
        self.reader=reader or read_document
        self.documents=ResearchDocuments(store)
        self.lock=RLock();self.active=set()
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS research_runs (id TEXT PRIMARY KEY, owner TEXT, body TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS research_feedback (id TEXT PRIMARY KEY,run TEXT,owner TEXT,created_at TEXT,body TEXT)')

    def history(self,viewer):
        with self.store.connection() as c:
            rows=c.execute('SELECT body FROM research_runs WHERE owner=? ORDER BY rowid DESC',(viewer,)).fetchall()
            feedback=c.execute('SELECT id,run,created_at,body FROM research_feedback WHERE owner=? ORDER BY rowid',(viewer,)).fetchall()
        return dict(records=[{k:job.get(k) for k in ('id','description','asOf','scenario','status','stage','updatedAt','createdAt','parentRun')} for job in map(lambda r:json.loads(r[0]),rows)],
                    feedback=[dict(id=r[0],run=r[1],createdAt=r[2],**json.loads(r[3])) for r in feedback])

    def feedback(self,p,viewer):
        self.read(p['run'],viewer)
        text=p.get('text');require(isinstance(text,str) and 1<=len(text.strip())<=6000,'反馈需要1至6000字')
        entry=dict(id=uuid4().hex,run=p['run'],createdAt=datetime.now(timezone.utc).isoformat(),text=text.strip())
        with self.store.connection() as c:c.execute('INSERT INTO research_feedback VALUES (?,?,?,?,?)',(entry['id'],entry['run'],viewer,entry['createdAt'],json.dumps(dict(text=entry['text']),ensure_ascii=False)))
        return entry

    def capabilities(self):
        import os
        return dict(searchConfigured=self.search is not None,
                    searchKeyConfigured=bool(self.search and (not hasattr(self.search,'key_env') or os.environ.get(self.search.key_env))),
                    modelConfigured=bool(getattr(self.llm,'cfg',{}).get('enabled')),
                    stages=['联网检索与原文','四角色研究','证据核验','模型草案','确定性求解与敏感性','结果报告'],
                    limits=dict(searchRounds=2,resultsPerQuery=5,maxDocuments=30,maxAdvance=36),
                    meaning='事件描述按授权发送至所配置服务；私人角色资料不进入此公共研究流程。')

    def _load(self,rid,viewer):
        with self.store.connection() as c:
            row=c.execute('SELECT owner,body FROM research_runs WHERE id=?',(rid,)).fetchone()
        require(row and row[0]==viewer,'没有本次研究的访问权限')
        return json.loads(row[1])

    def _save(self,job):
        job['updatedAt']=datetime.now(timezone.utc).isoformat()
        with self.store.connection() as c:
            c.execute('UPDATE research_runs SET body=? WHERE id=?',(json.dumps(job,ensure_ascii=False),job['id']))

    def create(self,p,viewer,auto=True):
        require(viewer in self.roles,'角色不存在')
        brief=p.get('description');require(isinstance(brief,str) and 1<=len(brief.strip())<=2000,'事件描述需要1至2000字')
        when=day(p['when']);scenario=deepcopy(p.get('scenario') or {})
        if not scenario:
            matches=[s for s in catalog().values() if any(t in brief for t in s.get('triggers',[]))]
            require(len(matches)==1,'无法唯一识别情景，请选择研究情景')
            scenario=dict(id=matches[0]['id'],version=matches[0]['version'])
        spec=profile(scenario);require(spec,'请指定已注册研究情景')
        bindings=scenario.get('roleBindings')
        if not bindings:
            focuses=list(spec['researchRoles'])
            require(len(self.roles)==len(focuses),'请显式分配研究职责')
            scenario['roleBindings']=dict(zip(self.roles,focuses))
        require(set(scenario['roleBindings'])==set(self.roles),'职责分配必须覆盖全部角色')
        plans={a:research_plan(scenario,a) for a in self.roles}
        require(type(p.get('shareDescription',False)) is bool and p.get('shareDescription') is True,
                '请确认这段事件描述可发送到已配置搜索与研究模型服务')
        allow=p.get('allowSynthetic',False);require(type(allow) is bool,'假设模拟授权无效')
        job=dict(id=uuid4().hex,owner=viewer,status='queued',stage=0,description=brief.strip(),asOf=when,
                 createdAt=datetime.now(timezone.utc).isoformat(),
                 scenario=scenario,allowSynthetic=allow,shareDescription=True,plans=plans,
                 queue=[dict(actor=a,round=0,query=brief.strip()[:240]+' '+ ' '.join(plan['terms'][:3]))
                        for a,plan in plans.items()],
                 searches=[],documents=[],claims=[],errors=[],modelGaps=[],candidateModel=None,result=None,
                 temporalRecords=[],eventLog=[],attempts=0,pauseRequested=False,report=None)
        job['event']=identify(brief)
        for index,item in enumerate(job['queue']):
            item['query']=job['event']['queries'][index%len(job['event']['queries'])]+' '+('通报','联合处置','污染','新闻')[index]
        with self.lock:
            require(len(self.active)<4,'同时研究数量已达上限，请稍后重试')
            with self.store.connection() as c:
                c.execute('INSERT INTO research_runs VALUES (?,?,?)',(job['id'],viewer,json.dumps(job,ensure_ascii=False)))
        if auto:self.launch(job['id'],viewer)
        return self.read(job['id'],viewer)

    def read(self,rid,viewer):
        with self.lock:
            job=self._load(rid,viewer)
        if 'event' not in job:
            job['event']=identify(job['description'])
            for d in job['documents']:
                d['researchScope']='event' if matches(job['event'],d) else 'policy' if policy_document(d) else 'background'
            if job['status'] in TERMINAL:
                job['endedAt']=job.get('updatedAt')
                self._report(job)
        job['reportMarkdown']=markdown(job)
        job['isRunning']=job['status'] in ('queued','running')
        return job

    def stop(self,job,reason):
        job.update(status='stopped',stopReason=reason,endedAt=datetime.now(timezone.utc).isoformat(),queue=[])
        job['result']=dict(status='not-run',method=None,missing=[reason])
        self._report(job)

    def control(self,p,viewer):
        rid=p['run'];action=p['action']
        with self.lock:
            job=self._load(rid,viewer)
            if action=='pause':
                require(job['status'] not in TERMINAL,'本次研究已结束，不能重新暂停或恢复。')
                job['pauseRequested']=True
                if rid not in self.active:job['status']='paused'
                self._save(job)
            elif action=='resume':
                require(job['status']!='stopped','本次联网分析已结束，请修正事件信息后新建研究。')
                require(job['status'] not in ('completed',),'已完成研究请创建新运行，保留旧结果')
                job.update(pauseRequested=False,status='queued')
                if job['stage']>=5:
                    job.update(stage=0,queue=[dict(actor=a,round=0,query=job['description'][:160]+' '+
                                                  ' '.join(plan['terms'][:3])) for a,plan in job['plans'].items()])
                self._save(job)
            else:raise ValueError('未知研究控制操作')
        if action=='resume':self.launch(rid,viewer)
        return self.read(rid,viewer)

    def launch(self,rid,viewer):
        with self.lock:
            if rid in self.active:return
            self._load(rid,viewer)
            self.active.add(rid)
        Thread(target=self._worker,args=(rid,viewer),daemon=True).start()

    def _worker(self,rid,viewer):
        try:
            with self.lock:budget=36
            for _ in range(budget):
                result=self.advance(rid,viewer)
                if result['status'] in TERMINAL|{'paused'}:return
        except Exception as exc:
            with self.lock:
                job=self._load(rid,viewer)
                job['status']='failed';job['errors'].append(dict(stage=job['stage'],code=type(exc).__name__,
                                                               message='研究步骤失败，可恢复；不保留外部错误正文或密钥'))
                self.stop(job,'研究服务执行失败（'+type(exc).__name__+'），已停止联网分析。')
                self._save(job)
        finally:
            with self.lock:
                self.active.discard(rid)
                latest=self._load(rid,viewer)
                if latest['status']=='running':
                    self.stop(latest,'本轮执行预算已用尽，已停止联网分析。');self._save(latest)
                restart=latest['status']=='queued' and not latest['pauseRequested']
            if restart:self.launch(rid,viewer)

    def advance(self,rid,viewer):
        with self.lock:
            job=self._load(rid,viewer)
            if job['pauseRequested']:
                job['status']='paused';self._save(job);return job
            if job['status'] in TERMINAL:return job
            job['status']='running';stage=job['stage']
            self._save(job)
        # Work on a detached snapshot; only one worker per run may call advance.
        if stage in (0,1):
            job.setdefault('event',identify(job['description']))
            if stage==0 and self.search is not None and not job.get('eventResolutionDone'):
                job['eventResolutionDone']=True
                if getattr(self.llm,'supports_event',False):
                    resolved=self.llm.call('event',dict(description=job['description']))
                    if resolved['status'] not in ('ok','disabled'):
                        self.stop(job,'事件识别模型调用失败（'+resolved['status']+'），本次联网分析已停止。');self._save(job);return job
                    if resolved['status']=='ok':job['event']=identify(job['description'],resolved.get('data'))
                for index,item in enumerate(job['queue']):
                    item['query']=job['event']['queries'][index%len(job['event']['queries'])]+' '+('通报','联合处置','污染','新闻')[index%4]
            if not job['event']['specific']:
                self.stop(job,'无法确定特定事件，请补充河流或湖泊名称、地点与日期。');self._save(job);return job
            self._research(job)
        elif stage==2:
            if not any(d.get('researchScope')=='event' for d in job['documents']):
                failed=len({x.get('url') for s in job['searches'] for x in s['statuses'] if x['code'] in ('read-failed','read-failed-cached')})
                self.stop(job,'当前搜索渠道未取得匹配本案的直接原文；其中 '+str(failed)+' 个候选链接读取失败。仅表示本轮检索或读取未完成，不证明事件不存在。请查看逐链接原因。已停止，不用其他案例替代。');self._save(job);return job
            job['assessment']=assess_claims(job['claims'],list(self.roles))
            job['stage']=3
        elif stage==3:
            self._model(job)
        elif stage==4:
            self._solve(job);job['stage']=5
        else:
            self._report(job)
        job['attempts']+=1
        job['eventLog'].append(dict(stage=stage,nextStage=job['stage'],at=datetime.now(timezone.utc).isoformat()))
        with self.lock:
            latest=self._load(rid,viewer)
            if latest['pauseRequested']:
                job['pauseRequested']=True
                if job['status'] not in TERMINAL:job['status']='paused'
            self._save(job)
        return job

    def _research(self,job):
        if not job['queue']:
            job['stage']=2;return
        work=job['queue'].pop(0);actor=work['actor'];plan=job['plans'][actor]
        documents=[];statuses=[]
        if self.store.boundary and not self.store.boundary.cfg['externalSearch']:
            statuses.append(dict(code='deployment-disabled'))
        elif self.search is None and not work.get('urls'):
            statuses.append(dict(code='search-not-configured'))
        else:
            query=work['query']
            if self.store.boundary:self.store.boundary.audit('public-research-search',dict(run=job['id'],actor=actor))
            try:
                entries=[dict(url=url,title='补充公开原文') for url in work['urls']] if work.get('urls') else self.search.search(query,limit=5)
                seen_urls=set()
                for entry in entries:
                    entry=dict(entry,url=canonical_source_url(entry['url']))
                    if entry['url'] in seen_urls:continue
                    seen_urls.add(entry['url'])
                    previous=job.setdefault('sourceReadFailures',{}).get(entry['url'])
                    if previous:
                        statuses.append(dict(previous,code='read-failed-cached',reason=previous['reason']+'（本轮已失败，不重复读取）'));continue
                    try:
                        existing=next((d for d in job['documents'] if d['url']==entry['url']),None)
                        if existing:
                            doc=existing
                        else:
                            if len(job['documents'])>=job.get('documentLimit',30):
                                statuses.append(dict(code='document-limit'));break
                            doc,raw=self.reader(entry['url'])
                            doc.update(title=entry.get('title',''),searchPublished=entry.get('published'),
                                       publicationStatus='detected' if doc.get('published') else 'unknown')
                            category='policy' if policy_document(doc) else 'event' if matches(job['event'],doc) else 'background'
                            if category=='policy':
                                from co.research_event import policy_relevant
                                if not policy_relevant(job['event'],doc):
                                    statuses.append(dict(code='unrelated-policy',url=doc['url'],reason='地方政策未匹配本案地域与水体'));continue
                            if category=='event' and getattr(self.llm,'supports_source',False):
                                terms=job['event'].get('anchors',[])+job['event'].get('places',[])+job['event'].get('keywords',[])
                                ranked=sorted(doc['segments'],key=lambda x:-sum(t in x['text'] for t in terms))
                                excerpts=[];remaining=18000
                                for segment in ranked:
                                    if remaining<=0:break
                                    text=segment['text'][:min(3000,remaining)];excerpts.append(dict(segment,text=text));remaining-=len(text)
                                result=self.llm.call('source',dict(event=job['event'],description=job['description'],document=dict(title=doc['title'],url=doc['url'],segments=excerpts)))
                                if result.get('status')!='ok':
                                    statuses.append(dict(code='source-model-failed',url=doc['url']));break
                                assessment=result.get('data',{});category=assessment.get('category','background')
                                quote=assessment.get('quote','')
                                if category not in ('event','policy','other-event','background') or not isinstance(quote,str) or len(quote)<8 or not any(quote in x['text'] for x in doc['segments']):
                                    category='background'
                                doc['sourceAssessment']=dict(category=category,quote=quote,reason=str(assessment.get('reason',''))[:500])
                            if category not in ('event','policy'):
                                statuses.append(dict(code=category,url=doc['url'],reason=doc.get('sourceAssessment',{}).get('reason','名称、地点和主题不足以对应本案')));continue
                            doc['researchScope']=category
                            doc=self.documents.archive(doc,raw)
                            job['documents'].append(doc)
                        if doc.get('researchScope')!=work.get('scope','event'):
                            statuses.append(dict(code='separate-policy' if doc.get('researchScope')=='policy' else 'different-source-scope',url=doc['url']));continue
                        documents.append(doc)
                        statuses.append(dict(code='read',sourceId=doc['id'],url=doc['url']))
                    except Exception as exc:
                        from co.web_research import read_failure
                        failure=dict(code='read-failed',url=entry.get('url'),error=type(exc).__name__,reason=read_failure(exc))
                        statuses.append(failure);job.setdefault('sourceReadFailures',{})[entry['url']]=failure
            except Exception as exc:
                from urllib.error import HTTPError, URLError
                reason=('search-count-invalid' if isinstance(exc,ValueError) and str(exc)=='单次搜索数量超限' else
                        'search-key-missing' if isinstance(exc,ValueError) and '密钥' in str(exc) else
                        'search-auth-rejected' if isinstance(exc,HTTPError) and exc.code in (401,403) else
                        'search-rate-limited' if isinstance(exc,HTTPError) and exc.code==429 else
                        'search-network-failed' if isinstance(exc,(URLError,TimeoutError)) else 'search-call-failed')
                statuses.append(dict(code='search-failed',error=type(exc).__name__,reason=reason))
        job['searches'].append(dict(actor=actor,round=work['round'],query=work['query'],statuses=statuses))
        if any(x['code'] in ('search-not-configured','search-failed','deployment-disabled','source-model-failed') for x in statuses):
            reasons={'source-model-failed':'事件归属判断模型调用失败','search-not-configured':'尚未配置搜索服务','deployment-disabled':'当前部署禁用了搜索',
                     'search-count-invalid':'搜索结果数量超过适配器限制（程序配置错误）','search-key-missing':'服务器缺少搜索密钥',
                     'search-auth-rejected':'搜索服务拒绝认证或权限不足','search-rate-limited':'搜索服务限流或配额受限',
                     'search-network-failed':'连接搜索服务超时或网络失败','search-call-failed':'搜索接口调用失败'}
            failure=next(x for x in statuses if x['code'] in ('search-not-configured','search-failed','deployment-disabled','source-model-failed'))
            self.stop(job,reasons.get(failure.get('reason',failure['code']),'搜索调用失败')+'，本次联网分析已停止。');return
        # A completed case may be extracted for calibration, but is not put into role decision memory.
        if documents:
            fallback=extract_event_dates(documents,job['event']['name'])
            job['temporalRecords']=list({r['id']:r for r in [*job.get('temporalRecords',[]),*fallback]}.values())
            projected=[]
            for d in documents:
                ranked=sorted(d['segments'],key=lambda s:-sum(t in s['text'] for t in plan['terms']))
                selected=[];remaining=12000
                for segment in ranked:
                    if remaining<=0:break
                    text=segment['text'][:min(3000,remaining)]
                    selected.append(dict(segment,text=text));remaining-=len(text)
                projected.append(dict(id=d['id'],url=d['url'],published=d.get('published'),segments=selected))
            payload=dict(actor=actor,description=job['description'],cutoff=job['asOf'],research=plan,
                         event=job['event'],sourceScope=work.get('scope','event'),documents=projected)
            answer=self.llm.call('claims',payload)
            if answer['status']!='ok':
                self.stop(job,'资料研究模型不可用（'+answer['status']+'），已停止联网分析。');return
            accepted,errors=validate_claims(answer.get('data',{}).get('claims',[]),documents,actor,job['asOf'])
            dates,date_errors=validate_times(answer.get('data',{}).get('temporalRecords',[]),documents)
            job['temporalRecords']=list({r['id']:r for r in [*job.get('temporalRecords',[]),*dates]}.values())
            errors.extend(date_errors)
            job['claims']=list({c['id']:c for c in [*job['claims'],*accepted]}.values())
            job['errors'].extend(dict(stage=1,actor=actor,code='claim-rejected',message=e) for e in errors)
            if answer['status']!='ok':job['errors'].append(dict(stage=1,actor=actor,code=answer['status']))
            gaps=answer.get('data',{}).get('gaps',[])
            if isinstance(gaps,list):job['modelGaps'].extend(str(g)[:500] for g in gaps[:12])
            followup=answer.get('data',{}).get('followup',[])
        else:followup=[]
        if work['round']==0:
            extra=next((q for q in followup if isinstance(q,str) and 1<=len(q)<=180),None) if isinstance(followup,list) else None
            has_event=any(d.get('researchScope')=='event' for d in job['documents'])
            focus=(extra or ' '.join(plan['terms'][3:]+plan['deliverables'][:1]))[:65] if has_event else '协同 处置 报道'
            base=job['event']['query'] if has_event else job['event']['queries'][-1]
            job['queue'].append(dict(actor=actor,round=1,query=base+' '+focus))
        if not job['queue'] and not job.get('policySearchDone') and any(d.get('researchScope')=='event' for d in job['documents']):
            job['policySearchDone']=True
            job['queue'].append(dict(actor=actor,round=1,scope='policy',query=job['event']['query']+' 生态环境 应急预案 联动协议 职责'))
        job['stage']=1 if job['queue'] else 2

    def _model(self,job):
        selected=[]
        for actor in self.roles:
            for dimension in DIMENSIONS:
                selected.extend(c for c in job['claims'] if c['actor']==actor and c['dimension']==dimension)
        # Keep context bounded while preserving IDs and the complete evidence in the run.
        bounded=[];counts={}
        for c in selected:
            key=(c['actor'],c['dimension']);counts[key]=counts.get(key,0)+1
            if counts[key]<=2:bounded.append(dict(c,quote=c['quote'][:1500]))
        payload=dict(description=job['description'],actors=list(self.roles),claims=bounded,
                     timeline=build_timeline([r for r in job.get('temporalRecords',[]) if r['sourceId'] in {d['id'] for d in job['documents'] if d.get('researchScope')=='event'} and r['kind'] not in ('published','effective','amended','repealed') and any(a in r['subject'] for a in job.get('event',{}).get('anchors',[]))],job['documents'],job['asOf']),
                     policyClaims=[c for c in bounded if c['sourceId'] in {d['id'] for d in job['documents'] if d.get('researchScope')=='policy'}],
                     gaps=job['assessment']['gaps'],conflicts=job['assessment']['conflicts'],
                     allowSynthetic=job['allowSynthetic'],schemaHelp='All numeric inputs must be referenced parameters.')
        answer=self.llm.call('model',payload)
        candidate=answer.get('data',{}).get('model')
        job['candidateModel']=candidate if isinstance(candidate,dict) else None
        job.pop('validation',None)
        if isinstance(answer.get('data',{}).get('validation'),dict):
            job['validation']=answer['data']['validation']
        gaps=answer.get('data',{}).get('gaps',[])
        if isinstance(gaps,list):job['modelGaps'].extend(str(g)[:500] for g in gaps[:30])
        if answer['status']!='ok':job['errors'].append(dict(stage=3,code=answer['status']))
        if not job['candidateModel']:
            self.stop(job,'未形成可计算模型：'+('；'.join(dict.fromkeys(gaps))[:900] if gaps else '关键主体、行动、信息或参数依据不足。')+' 已结束联网分析，不再自动补查。');return
        job['stage']=4

    def _solve(self,job):
        if not job['candidateModel']:
            job['result']=dict(status='needs-input',method=None,missing=['缺少满足依据检查的模型草案'])
            return
        model=job['candidateModel']
        actor_ids=[a.get('id') for a in model.get('actors',[]) if isinstance(a,dict)]
        if not set(actor_ids)<=set(self.roles):
            job['result']=dict(status='needs-input',method=None,missing=['候选玩家未与当前研究角色绑定，需核对权限及主体'])
            return
        if model.get('evidenceMode')=='grounded':
            relevant=[g for g in job['assessment']['gaps'] if g['actor'] in actor_ids]
            if relevant or job['assessment']['conflicts']:
                job['result']=dict(status='needs-input',method=None,missing=['角色证据覆盖不足或存在未解决冲突'],gaps=relevant)
                return
            validation=validate_external(model,job['claims'],job['documents'],job.get('validation'))
            job['externalValidation']=validation
            if validation['status']!='passed':
                job['result']=dict(status='needs-input',method=None,missing=['独立案例验证未通过'],validation=validation)
                return
        job['result']=solve_model(model,job['claims'],job['allowSynthetic'])

    def _report(self,job):
        direct={d['id'] for d in job['documents'] if d.get('researchScope')=='event'}
        event_times=[r for r in job.get('temporalRecords',[]) if r['sourceId'] in direct and r['kind'] not in ('published','effective','amended','repealed') and any(a in r['subject'] for a in job.get('event',{}).get('anchors',[]))]
        seen=set();dedup=[]
        for r in event_times:
            key=(r['sourceId'],r['kind'],r['time'],r['quote'])
            if key not in seen:seen.add(key);dedup.append(r)
        job['timeline']=build_timeline(dedup,[d for d in job['documents'] if d['id'] in direct],job['asOf'])
        job['policyAnalysis']=[]
        for d in job['documents']:
            if d.get('researchScope')!='policy':continue
            legal=[dict(r,label={'published':'发布','effective':'生效','amended':'修订','repealed':'废止'}[r['kind']]) for r in job.get('temporalRecords',[]) if r['sourceId']==d['id'] and r['kind'] in ('published','effective','amended','repealed')]
            provisions=list({(c['quote'],c['statement']):dict(statement=c['statement'],quote=c['quote'],locator=c['locator']) for c in job['claims'] if c['sourceId']==d['id']}.values())
            job['policyAnalysis'].append(dict(title=d.get('title'),url=d['url'],lifecycle=legal,provisions=provisions,applicability='待核查主体、地域、版本与条款，网页发布时间不能代替生效时间。'))
        result=job['result'] or dict(status='needs-input')
        solved=result['status'] in ('solved','no-pure-equilibrium')
        job['status']='completed' if solved else 'stopped'
        if not solved and not job.get('stopReason'):job['stopReason']='；'.join(result.get('missing',[])) or '关键建模条件不足，本次联网分析已结束。'
        job['endedAt']=job.get('endedAt') or datetime.now(timezone.utc).isoformat()
        job['report']=dict(status=job['status'],description=job['description'],asOf=job['asOf'],
                           outcome=result.get('nature','insufficient-evidence'),method=result.get('method'),
                           missing=result.get('missing',[]),gaps=job.get('assessment',{}).get('gaps',[]),
                           conflicts=job.get('assessment',{}).get('conflicts',[]),
                           references=[dict(id=d['id'],url=d['url'],digest=d['digest'],published=d.get('published'),
                                            publicationStatus=d['publicationStatus']) for d in job['documents']],
                           modelHash=result.get('modelHash'),
                           timeline=job['timeline'],
                           coverageMeaning='当前渠道、查询和预算内未找到，不代表资料不存在。',
                           furtherSearchDirections=[dict(id=d,label=label) for d,label in (
                               ('versions','政策生效、修订与废止版本'),('chronology','事件发生、通报、响应和调度时间'),
                               ('authority','部门职责与实际授权'),('costs','预算绩效、采购与处置成本'),
                               ('physical','监测、水文、工程容量与技术参数'),('attachments','原始附件与关联文件'))],
                           serviceStatus=self.capabilities(),
                           nextActions=(['配置公开搜索服务及研究模型；核对事件时点、授权、成本和反事实结果；补充来源或明确假设后再算。']
                                        if not solved else ['检查参数与权重适用性；用独立案例复核，不能将本次均衡当作真实最优政策。']),
                           meaning='案例观察不是最优解；引用匹配不等于语义核验。合成结果只在声明假设下成立。')

    def revise(self,p,viewer,auto=True):
        rid=p['run']
        with self.lock:
            require(rid not in self.active,'研究仍在执行，请先暂停并等待当前步骤结束')
            job=self._load(rid,viewer)
            require(job['status'] in ('needs-input','paused','failed'),'请先停止研究或创建新运行')
            require(isinstance(p.get('model'),dict),'需要模型草案对象')
            json.dumps(p['model'],allow_nan=False)
            job.setdefault('revisions',[]).append(dict(model=job['candidateModel'],result=job['result'],report=job['report']))
            job.update(candidateModel=deepcopy(p['model']),result=None,report=None,stage=4,status='queued',pauseRequested=False)
            job.setdefault('assessment',assess_claims(job['claims'],list(self.roles)))
            if p.get('validation'):
                require(isinstance(p['validation'],dict),'外部验证记录无效')
                job['validation']=deepcopy(p['validation'])
            self._save(job)
        if auto:self.launch(rid,viewer)
        return self.read(rid,viewer)

    def supplement(self,p,viewer,auto=True):
        rid=p['run'];urls=p.get('urls')
        require(isinstance(urls,list) and 1<=len(urls)<=2 and all(isinstance(u,str) for u in urls),'每次补充1至2个公开链接')
        policy=BraveSearch(self.search_cfg or {'allowedDomains':['gov.cn']})
        require(all(policy.allowed(url) for url in urls),'补充链接必须在服务器配置的公开来源域名范围内')
        with self.lock:
            require(rid not in self.active,'请等待当前步骤结束后补充')
            job=self._load(rid,viewer)
            require(job['status'] in ('paused','failed','needs-input'),'请先暂停或另建研究，已完成记录不改写')
            job.setdefault('revisions',[]).append(dict(model=job['candidateModel'],result=job['result'],report=job['report']))
            job.update(queue=[dict(actor=a,round=1,query='补充公开原文',urls=urls) for a in job['plans']],
                       candidateModel=None,result=None,report=None,stage=1,status='queued',pauseRequested=False)
            self._save(job)
        if auto:self.launch(rid,viewer)
        return self.read(rid,viewer)

    def directed(self,p,viewer,auto=True):
        directions={
            'versions':'生效日期 施行 修订 废止 现行有效 文号',
            'chronology':'事件发生时间 发现 通报 上报 启动响应 水利调度 终止响应 调查结果',
            'authority':'机构职能 三定 授权 调度权限 应急预案',
            'costs':'部门绩效 考核细则 应急采购 成交公告 处置费用 核定',
            'physical':'断面监测 水文流量 水库容量 工程运行 技术标准',
            'attachments':'原文 附件 协议全文 实施细则 PDF'}
        selected=p.get('directions',[]);question=p.get('question','')
        require(isinstance(selected,list) and len(selected)<=6 and all(x in directions for x in selected),'定向搜索方向无效')
        require(isinstance(question,str) and len(question)<=400,'补充问题最多400字')
        require(selected or question.strip(),'请选择搜索方向或填写补充问题')
        rid=p['run']
        with self.lock:
            require(rid not in self.active,'请等待当前步骤结束后继续搜索')
            parent=self._load(rid,viewer)
            require(parent['status'] in TERMINAL|{'paused'},'请先暂停研究')
            child=deepcopy(parent)
            child.update(id=uuid4().hex,parentRun=rid,stage=1,status='queued',pauseRequested=False,
                         candidateModel=None,result=None,report=None,eventLog=[],attempts=0,
                         directedRequest=dict(directions=selected,question=question),queue=[],
                         documentLimit=min(100,len(parent['documents'])+20))
            child.pop('timeline',None)
            child.pop('sourceReadFailures',None)
            child.pop('stopReason',None);child.pop('endedAt',None)
            for actor,plan in child['plans'].items():
                for direction in selected or ['custom']:
                    focus=directions.get(direction,'人工补充问题')
                    child['queue'].append(dict(actor=actor,round=1,direction=direction,
                                              scope='policy' if direction=='versions' else 'event',query=(child.get('event',identify(child['description']))['query']+' '+focus+' '+question[:100])[:220]))
            with self.store.connection() as c:
                c.execute('INSERT INTO research_runs VALUES (?,?,?)',(child['id'],viewer,json.dumps(child,ensure_ascii=False)))
        if auto:self.launch(child['id'],viewer)
        return self.read(child['id'],viewer)

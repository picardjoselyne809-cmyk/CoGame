import argparse
import hashlib
import json
import mimetypes
import os
import secrets
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from pathlib import Path
from co.evidence import Evidence, TOPICS, day, draft, require
from co.tasks import Tasks
from co.services.llm_service import LLMService
from co.interactions import Interaction
from co.workbench import Workbench
from co.api_contracts import model_selection
from co.agent_runtime import AgentRuntime
from co.scenarios import catalog as scenario_catalog
from co.search_provider import CatalogSearchProvider, CompositeSearchProvider, HttpJsonSearchProvider
from co.research_pipeline import ResearchPipeline
from co.web_research import public_sources_config
from co.accounts import Accounts
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent


def run(config, catalog_path, db, port, model_config=None,deployment=None,import_db=None,search_provider=None,account_login=False,public_origin=None):
    require(not (deployment and account_login),'多用户账号模式不能混用独立加密部署配置')
    if public_origin:
        parsed=urlsplit(public_origin)
        require(parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password
                and not parsed.path and not parsed.query and not parsed.fragment,'公网来源须为完整HTTPS域名且不含路径')
        require(account_login and not deployment,'托管模式必须启用账号登录且不能混用独立TLS部署')
    require(deployment or os.environ.get('COGAME_REQUIRE_DEPLOYMENT')!='1','必须指定商业部署配置')
    boundary=None
    if deployment:
        from co.protection import Boundary
        require(db is None,'部署库路径由部署配置管理')
        boundary=Boundary(json.loads(deployment.read_text('utf8')),deployment.parent)
        tls=boundary.tls()
        if import_db:
            boundary.vault.import_legacy(import_db)
        db=boundary.vault.path
        boundary.check_history()
    else:
        require(not import_db,'导入需要安全部署')
    if db is None:
        namespace = hashlib.sha256(config.read_bytes()).hexdigest()[:16]
        (ROOT/'var').mkdir(exist_ok=True)
        db = ROOT / 'var' / f'cogame-{namespace}.sqlite'
    catalog = json.loads(catalog_path.read_text('utf-8')) if catalog_path else []
    providers = [CatalogSearchProvider()]
    search_spec = json.loads(search_provider.read_text('utf8')) if search_provider else (
        boundary.cfg.get('searchProvider') if boundary else None)
    if search_spec and (not boundary or boundary.cfg['externalSearch']):
        require(isinstance(search_spec,dict),'外部搜索配置无效')
        if search_spec.get('endpoint'):
            providers.append(HttpJsonSearchProvider(search_spec['endpoint'], search_spec.get('apiKeyEnv'),
                                                    search_spec.get('name','external-json')))
        else:
            require(search_spec.get('webResearch'),'外部搜索配置需要endpoint或webResearch')
    store = Evidence(db, catalog, catalog_path.parent if catalog_path else ROOT,boundary,
                     CompositeSearchProvider(providers) if len(providers)>1 else providers[0])

    def model(*args):
        result = subprocess.run(['node',str(ROOT/'model/cli.mjs'),args[0],str(config),*args[1:]],
                                capture_output=True,encoding='utf-8',check=True)
        return json.loads(result.stdout)

    agents = model('validate')['agents']
    roles = {a:model('read',a) for a in agents}
    config_data=json.loads(config.read_text('utf-8'))
    model_spec=json.loads(model_config.read_text('utf8')) if model_config else {}
    models=LLMService(model_spec,store)
    tasks=Tasks(store, roles, [dict(id=b['id'],capacity=b['amount'],users=b['users'])
                               for b in config_data['environment']['budgets']],models)
    presets={k:json.loads((ROOT/f'examples/run-{k}.json').read_text('utf8')) for k in ('public','enterprise')}
    if boundary:
        for k,path in boundary.cfg.get('experimentPresets',{}).items():
            presets[k]=json.loads((boundary.root/path).read_text('utf8'))
    interaction=Interaction(tasks,models,presets)
    workbench=Workbench(interaction)
    agents_runtime=AgentRuntime(store, roles, models)
    research_pipeline=ResearchPipeline(store,roles,public_sources_config(search_spec),model_spec.get('research'))
    if boundary:
        credentials=json.loads(os.environ[boundary.cfg['tokensEnv']])
        require(set(credentials)==set(boundary.report_keys),'每个部署角色必须有独立导出密钥')
        require(set(credentials)==set(agents) and len(set(credentials.values()))==len(agents)
                and all(isinstance(v,str) and len(v)>=32 for v in credentials.values()),'部署凭证必须独立覆盖所有角色')
        tokens={v:k for k,v in credentials.items()}
        boundary.audit('deployment-start',dict(mode=boundary.cfg['mode'],externalModels=boundary.cfg['externalModels'],
            externalSearch=boundary.cfg['externalSearch'],modelConfigDigest=hashlib.sha256(model_config.read_bytes()).hexdigest() if model_config else None))
    else:
        tokens = {secrets.token_urlsafe(24):a for a in agents}
    previews = {}
    accounts=Accounts(store,agents[0]) if account_login else None
    if public_origin and not accounts.exists() and os.environ.get('COGAME_ADMIN_USERNAME') and os.environ.get('COGAME_ADMIN_PASSWORD'):
        username=os.environ.get('COGAME_ADMIN_USERNAME','')
        password=os.environ.get('COGAME_ADMIN_PASSWORD','')
        require(username and password,'首次托管启动须设置管理员账号环境变量')
        initial=accounts.authenticate(username,password,setup=True)
        accounts.logout(initial)
    mutations=Lock()
    original=(store,models,tasks,interaction,workbench,agents_runtime,research_pipeline,previews)
    contexts={}
    def context_for(user):
        if not user or user['legacy']:return original
        if user['id'] not in contexts:
            directory=Path(db).resolve().parent/'users';directory.mkdir(exist_ok=True)
            workspace=Evidence(directory/(user['id']+'.sqlite'),catalog,catalog_path.parent if catalog_path else ROOT,None,
                               CompositeSearchProvider(providers) if len(providers)>1 else providers[0])
            services=LLMService(model_spec,workspace)
            user_tasks=Tasks(workspace,roles,[dict(id=b['id'],capacity=b['amount'],users=b['users']) for b in config_data['environment']['budgets']],services)
            user_interaction=Interaction(user_tasks,services,presets)
            contexts[user['id']]=(workspace,services,user_tasks,user_interaction,Workbench(user_interaction),
                AgentRuntime(workspace,roles,services),ResearchPipeline(workspace,roles,public_sources_config(search_spec),model_spec.get('research')), {})
        return contexts[user['id']]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,fmt,*args):
            if not boundary:
                super().log_message(fmt,*args)
        def session_token(self):
            try:
                cookie=SimpleCookie(self.headers.get('Cookie',''))
                return cookie['cogame_session'].value if 'cogame_session' in cookie else ''
            except Exception:return ''

        def reply(self, content, status=200, mime='application/json; charset=utf-8',cookie=None):
            self.test_response=(status,content)
            body = content if isinstance(content,bytes) else json.dumps(content,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type',mime)
            self.send_header('Cache-Control','no-store')
            if cookie is not None:self.send_header('Set-Cookie',cookie)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path=self.path.partition('?')[0]
            if path=='/healthz':return self.reply({'ok':True})
            if accounts and path=='/auth/status':return self.reply({'initialized':accounts.exists(),'registrationOpen':True})
            if accounts and path=='/login':return self.reply((ROOT/'web/login.html').read_bytes(),mime='text/html; charset=utf-8')
            if accounts and path in ('/workbench','/tasks','/intake','/history') and not accounts.viewer(self.session_token()):
                self.send_response(302);self.send_header('Location','/login');self.end_headers();return
            if accounts and path in ('/workbench','/tasks','/intake','/history'):
                accounts.record(accounts.user(self.session_token()),dict(action='page-view',path=path))
            if path in ('/history','/history.js'):
                return self.reply((ROOT/'web'/('history.html' if path=='/history' else 'history.js')).read_bytes(),mime='text/html; charset=utf-8' if path=='/history' else 'text/javascript; charset=utf-8')
            if path in ('/','/welcome','/welcome/') or path.startswith('/welcome/assets/'):
                welcome=(ROOT/'dist/welcome').resolve()
                asset=(welcome/'index.html' if path in ('/','/welcome','/welcome/')
                       else welcome/path[len('/welcome/'):]).resolve()
                if not asset.is_relative_to(welcome) or not asset.is_file():
                    if path in ('/','/welcome','/welcome/'):
                        return self.reply('请先在项目目录运行 npm run build。'.encode('utf8'),503,
                                          'text/plain; charset=utf-8')
                    return self.reply({},404)
                mime=mimetypes.guess_type(asset.name)[0] or 'application/octet-stream'
                return self.reply(asset.read_bytes(),mime=mime)
            if path in ('/workbench','/workbench.js','/workbench.css'):
                if path=='/workbench':
                    page=(ROOT/'web/task.html').read_text('utf8').replace('</html>','<script src="/workbench.js"></script></html>')
                    if accounts:
                        page+='<script>document.getElementById("token").closest("label").hidden=true;document.getElementById("token").value="account-session";document.getElementById("connect").click();const out=document.createElement("button");out.textContent="退出登录";out.onclick=async()=>{await fetch("/auth/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});location.href="/login"};document.getElementById("session").append(out);</script>'
                    return self.reply(page.encode(),mime='text/html; charset=utf-8')
                return self.reply((ROOT/'web'/path[1:]).read_bytes(),mime='text/javascript' if path.endswith('.js') else 'text/css')
            if self.path in ('/examples/task-public.json','/examples/task-enterprise.json'):
                return self.reply((ROOT/self.path[1:]).read_bytes())
            if path not in ('/intake','/tasks'):
                return self.reply({},404)
            page='intake.html' if path=='/intake' else 'task.html'
            self.reply((ROOT/'web'/page).read_bytes(),mime='text/html; charset=utf-8')

        def do_POST(self):
            with mutations:
                started=time.monotonic()
                user=accounts.user(self.session_token()) if accounts else None
                self.handle_post()
                user=user or (accounts.user(self.session_token()) if accounts else None)
                if user and hasattr(self,'test_response'):
                    status,content=self.test_response
                    refs={k:content[k] for k in ('id','run','version','status','stage') if isinstance(content,dict) and isinstance(content.get(k),(str,int))}
                    accounts.record(user,dict(action='request',path=self.path,status=status,durationMs=round((time.monotonic()-started)*1000),references=refs))

        def handle_post(self):
            if accounts and self.path.startswith('/auth/'):
                try:
                    origin=self.headers.get('Origin')
                    require(not origin or origin==(public_origin or ('https://' if boundary else 'http://')+self.headers.get('Host','')),'请求来源不匹配')
                    require(self.headers.get('Content-Type','').startswith('application/json'),'需要JSON请求')
                    n=int(self.headers.get('Content-Length',0));require(0<n<=4096,'登录请求过大')
                    p=json.loads(self.rfile.read(n))
                    suffix='; HttpOnly; SameSite=Strict; Path=/'+('; Secure' if boundary or public_origin else '')
                    if self.path=='/auth/logout':
                        accounts.logout(self.session_token());return self.reply({'ok':True},cookie='cogame_session=; Max-Age=0'+suffix)
                    require(self.path in ('/auth/login','/auth/setup','/auth/register'),'未知认证操作')
                    if self.path=='/auth/setup':require(not public_origin and self.client_address[0] in ('127.0.0.1','::1'),'首次账号须在本机初始化')
                    token=accounts.authenticate(p.get('username'),p.get('password'),self.path=='/auth/setup',self.client_address[0],register=self.path=='/auth/register')
                    return self.reply({'ok':True},cookie='cogame_session='+token+'; Max-Age=28800'+suffix)
                except Exception as exc:return self.reply({'error':str(exc)},400)
            auth=self.headers.get('Authorization','')
            viewer = accounts.viewer(self.session_token()) if accounts else (tokens.get(auth[7:]) if auth.startswith('Bearer ') else None)
            if accounts and viewer:
                origin=self.headers.get('Origin')
                if origin and origin!=(public_origin or ('https://' if boundary else 'http://')+self.headers.get('Host','')):return self.reply({'error':'请求来源不匹配'},403)
            if not viewer:
                return self.reply({'error':'角色凭证无效'},403)
            user=accounts.user(self.session_token()) if accounts else None
            store,models,tasks,interaction,workbench,agents_runtime,research_pipeline,previews=context_for(user)
            try:
                n = int(self.headers.get('Content-Length',0))
                require(0<n<=6_000_000,'请求大小无效')
                p = json.loads(self.rfile.read(n))
                if self.path.startswith('/testing/'):
                    return self.reply({'error':'此入口已停用，请使用正常研究工作台和我的研究'},404)
                if self.path=='/account/me':
                    return self.reply({'username':user['username'] if user else viewer})
                if self.path=='/research/history':
                    return self.reply(research_pipeline.history(viewer))
                if self.path=='/research/feedback':
                    return self.reply(research_pipeline.feedback(p,viewer))
                if self.path=='/research/options':
                    return self.reply(research_pipeline.capabilities())
                if self.path=='/research/start':
                    return self.reply(research_pipeline.create(p,viewer))
                if self.path in ('/research/read','/research/export'):
                    return self.reply(research_pipeline.read(p['run'],viewer))
                if self.path=='/research/control':
                    return self.reply(research_pipeline.control(p,viewer))
                if self.path=='/research/revise':
                    return self.reply(research_pipeline.revise(p,viewer))
                if self.path=='/research/sources':
                    return self.reply(research_pipeline.supplement(p,viewer))
                if self.path=='/research/directed':
                    return self.reply(research_pipeline.directed(p,viewer))
                if self.path=='/audit/export':
                    require(boundary,'未启用部署存证')
                    return self.reply(boundary.bundle(viewer))
                if self.path=='/audit/receipt':
                    require(boundary,'未启用部署存证')
                    return self.reply(boundary.opening(viewer,p['seq']))
                if self.path=='/report/export':
                    return self.reply(interaction.report(p,viewer))
                if self.path=='/model/options':
                    return self.reply(models.options(viewer))
                if self.path=='/model/select':
                    service, selected_model = model_selection(p)
                    return self.reply(models.choose(viewer,service,selected_model))
                if self.path=='/agent/research':
                    require(isinstance(p.get('taskId'),str) and p['taskId'].strip(),'缺少 taskId')
                    require(isinstance(p.get('runId','research'),str) and p.get('runId','research').strip(),'runId 无效')
                    require(isinstance(p.get('topics'),list) and p['topics'],'缺少检索主题')
                    return self.reply(agents_runtime.research(viewer,p['taskId'],p.get('runId','research'),
                                                              day(p['when']),p['topics'],p.get('description',''),p.get('scenario')))
                if self.path=='/scenarios':
                    return self.reply({'scenarios':scenario_catalog()})
                if self.path=='/agent/memory':
                    require(isinstance(p.get('taskId'),str) and p['taskId'].strip(),'缺少 taskId')
                    return self.reply({'memory':agents_runtime.read_memory(viewer,p['taskId'],p.get('runId','research'))})
                if self.path=='/workbench/role':
                    require(p['target'] in roles,'角色不存在')
                    return self.reply(model('read',viewer,p['target']))
                operations={'/interaction/preview':interaction.preview,'/interaction/confirm':interaction.commit,
                            '/interaction/undo':lambda x,v:interaction.commit(x,v,undo=True),
                            '/interaction/run':interaction.experiment,'/interaction/ask':interaction.answer}
                operations.update({'/workbench/method':workbench.algorithm,'/workbench/impact':workbench.impact,
                                   '/workbench/summary':workbench.summary,'/workbench/compare':workbench.comparison,
                                   '/workbench/mechanism':workbench.mechanism})
                if boundary:
                    operations.update({'/experiment/open':interaction.open_run,'/experiment/message':interaction.message,
                                       '/experiment/advance':interaction.step,'/solver/analyze':interaction.solve})
                if self.path in operations:
                    return self.reply(operations[self.path](p,viewer))
                if self.path.startswith('/task/'):
                    return self.reply(tasks.handle(self.path[6:],p,viewer))
                if self.path == '/roles':
                    return self.reply(dict(viewer=viewer,topics=TOPICS,roles=[
                        dict(agent=a,entity=r['entity'],relations=r['relations']) for a,r in roles.items()]))
                target=p['target']
                require(target in roles,'请确认角色稳定标识')
                entity=roles[target]['entity']['id']
                when=day(p['when'])
                if self.path=='/preview':
                    previews.pop(viewer,None)
                    cards, errors=store.preview(viewer,entity,when,p)
                    extraction=models.extract(viewer,cards) if not errors else None
                    ticket=secrets.token_urlsafe(16)
                    if not errors:
                        previews[viewer]=(ticket,target,when,[] if p.get('url') else cards)
                    return self.reply(dict(cards=cards,errors=errors,ticket=ticket if not errors else None,extraction=extraction))
                if self.path=='/import':
                    entry=previews.get(viewer)
                    require(entry and entry[:3]==(p['ticket'],target,when),'预览已失效')
                    store.save(entry[3])
                    del previews[viewer]
                    return self.reply({'result':'已确认资料'})
                require(self.path=='/confirm','未知操作')
                topics=p['topics']
                retrieval=models.call('internal','retrieve',viewer,text=p.get('description',''),topics=topics)
                order=retrieval.get('data',{}).get('order')
                if isinstance(order,list) and all(type(i) is int and 0<=i<len(topics) for i in order):
                    topics=list(dict.fromkeys([*(topics[i] for i in order),*topics]))
                cards,status=store.collect(viewer,entity,when,topics)
                cards.sort(key=lambda card:topics.index(card['topic']))
                result=draft(model('read',viewer,target),cards,p['topics'],p.get('description',''))
                result.update(search=status,remote='已配置' if any('url' in s or 'index' in s for s in catalog) else '未配置外部检索来源',
                              asOf=when,modelService=retrieval['status'],extraction=models.extract(viewer,cards))
                # Immutable per-viewer record; historical snapshots are not search inputs.
                if boundary and not boundary.cfg['externalSearch']:
                    result['remote']='部署已禁用外部检索'
                with store.connection() as conn:
                    conn.execute('CREATE TABLE IF NOT EXISTS drafts (viewer TEXT, target TEXT, body TEXT)')
                    conn.execute('INSERT INTO drafts VALUES (?,?,?)',(viewer,target,json.dumps(result)))
                self.reply(result)
            except Exception as exc:
                if boundary:
                    boundary.audit('request-rejected',dict(viewer=viewer))
                self.reply({'error':'请求未通过部署校验' if boundary else str(exc)},400)

    host=boundary.cfg.get('listen','127.0.0.1') if boundary else ('0.0.0.0' if public_origin else '127.0.0.1')
    server=ThreadingHTTPServer((host,port),Handler)
    if boundary:
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        print(f'https://{host}:{server.server_port}',flush=True)
    else:
        print(public_origin or f'http://127.0.0.1:{server.server_port}',flush=True)
        for token,agent in (tokens.items() if not accounts else []):
            print(agent,token,flush=True)
    server.serve_forever()


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--config',type=Path,default=ROOT/'examples/regions.json')
    args.add_argument('--catalog',type=Path)
    args.add_argument('--model-config',type=Path)
    args.add_argument('--deployment',type=Path)
    args.add_argument('--import-sqlite',type=Path)
    args.add_argument('--search-provider',type=Path)
    args.add_argument('--account-login',action='store_true')
    args.add_argument('--db')
    args.add_argument('--port',type=int,default=8765)
    opts=args.parse_args()
    run(opts.config,opts.catalog,opts.db,opts.port,opts.model_config,opts.deployment,opts.import_sqlite,opts.search_provider,opts.account_login)

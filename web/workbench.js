// Compose the existing task controls and the evidence intake without copying either workflow.
document.title='CoGame · 协作实验工作台'
const old=[...document.querySelectorAll('body > section')]
const titles=['任务与角色','资料与证据','任务草案','博弈与算法','实验比较','报告与追问']
const shell=document.createElement('main')
shell.className='workbench-shell'
shell.innerHTML='<header><div class="workbench-topline"><a class="workbench-brand" href="/">CoGame<span>COOPERATION, EXPLAINED.</span></a><a class="back-home" href="/">← 返回首页</a></div><div class="eyebrow">COGAME LAB / 协作实验室</div><h1>多主体实验工作台</h1><p class="workbench-intro">从证据到选择，让每一步协作都有迹可循。</p><div id="session"></div></header><nav aria-label="工作区"></nav><div id="notice" aria-live="polite"></div><div id="panels"></div>'
document.body.prepend(shell)
const historyLink=document.createElement('a');historyLink.href='/history';historyLink.textContent='我的研究';shell.querySelector('.workbench-topline').append(historyLink)
document.querySelector('body > h1')?.remove()
document.querySelector('body > a')?.remove()
const panels=titles.map((name,i)=>{
 const s=document.createElement('article');s.className='workspace';s.id='area'+i;s.hidden=i!==0
 s.innerHTML='<h2>'+name+'</h2>';el('panels').append(s)
 const b=document.createElement('button');b.innerHTML='<span class="step-index">0'+(i+1)+'</span><span>'+name+'</span>';b.dataset.area=i;b.setAttribute('aria-label','第'+(i+1)+'步 '+name);shell.querySelector('nav').append(b)
 b.onclick=()=>go(i);return s
})
const explanations=['输入任务说明，读取凭证对应的角色名单。可载入验收配置后再改写说明。',
 '确认角色身份和来源。只有确认导入的资料才会进入后续提案。',
 '检查每个角色的依据、假设和权限。确认后保存独立冻结版本。',
 '先查看结构与可用方法，再预览条件变化并运行。固定策略用于观察样本路径。',
 '对照两次运行的支付条件、资金变化和退出记录。退出意愿需要单独建模。',
 '报告按当前角色的权限生成。分享链接的接收者需使用自己的凭证。']
panels.forEach((s,i)=>{const p=document.createElement('p');p.textContent=explanations[i];s.append(p)})
const tokenLabel=el('token').closest('label');el('session').append(tokenLabel)
el('session').insertAdjacentHTML('beforeend','<button id="connect">连接并读取角色</button> <span id="identity"></span>')
el('notice').append(el('status'))
panels[0].append(old[0]);panels[0].insertAdjacentHTML('beforeend','<div id="roster" class="cards"></div><label>查看角色卡 <select id="inspectActor"></select></label><button id="inspectRole">读取职责与权限</button><pre id="roleCard"></pre>')
const models=document.createElement('section');models.innerHTML='<h3>交互模型设置</h3>'
for(const id of ['modelLoad','modelChoice','modelSave'])models.append(el(id))
panels[0].append(models)
panels[1].insertAdjacentHTML('beforeend','<iframe id="evidenceFrame" title="角色资料入口" src="/intake"></iframe>')
panels[2].append(el('create'),el('edit'),old[1],old[2],old[4])
const preview=document.createElement('div');old[4].prepend(preview)
const raw=document.createElement('details');raw.append(node('summary','完整角色提案 JSON'),el('out'));old[4].append(raw)
document.addEventListener('cogame-task',({detail:d})=>{
 preview.replaceChildren(node('h3','角色提案 · 修订 '+d.revision))
 table(preview,['角色','拟定动作','所需权限','行动依据'],d.actors.flatMap(a=>a.proposal.actions.map(i=>[
  a.entity.name,i.value.label??'待确认',i.value.permission??'待授权',(i.labelBasis||[]).join('、')||i.status])))
 for(const a of d.actors)dataBox(preview,a.entity.name+' · 目标、成本和限制',a.proposal)
 if(d.questions.length)preview.append(node('p',d.questions.map(q=>q.question).join('；')))
})
panels[3].insertAdjacentHTML('beforeend','<button id="method">识别博弈并选择算法</button><div id="routeResult"></div><section id="runForm"><h3>实验条件</h3></section>')
const runForm=el('runForm')
for(const id of ['preset','seed','runParams'])runForm.append(el(id).closest('label'))
runForm.insertAdjacentHTML('beforeend','<label>动作完成支付（留空沿用实验设置）<input id="payment" type="number" step="any"></label><button id="impact">预览受影响的条件和结果</button><pre id="impactResult"></pre>')
runForm.append(el('experiment'))
panels[4].insertAdjacentHTML('beforeend','<section><label>基线运行 ID<input id="left"></label><label>对照运行 ID<input id="right"></label><button id="compareRuns">比较两次运行</button><div id="comparison"></div></section><section><h3>支付机制基准</h3><label>要比较的支付值（逗号分隔）<input id="rates" value="8,10"></label><button id="mechanisms">运行机制比较</button><div id="mechanismResult"></div></section>')
panels[5].append(old[3]);panels[5].insertAdjacentHTML('beforeend','<button id="report">读取本次报告</button><button id="share">生成接收方链接</button><p id="shareLink"></p><div id="reportResult"></div>')
el('notice').insertAdjacentHTML('beforeend','<span id="stale"></span>')

// Recompose the original controls without replacing their IDs, state or handlers.
const sidebar=document.createElement('aside');sidebar.className='workbench-sidebar'
sidebar.innerHTML='<div class="sidebar-label">WORKSPACE / 工作区</div><div class="sidebar-bottom"><span id="stepPosition">01 / 06</span><p>循序探索，也可以随时回到任一步。</p></div>'
sidebar.insertBefore(shell.querySelector('nav'),sidebar.lastElementChild);shell.append(sidebar)
function block(panel,key,title,span=6){
 const section=document.createElement('section');section.className='work-block span-'+span;section.dataset.block=key
 const heading=document.createElement('div');heading.className='block-heading'
 heading.append(node('span',String(panel.querySelectorAll('.work-block').length+1).padStart(2,'0')),node('h3',title))
 section.append(heading);panel.append(section);return section
}
function move(target,...nodes){target.append(...nodes)}
function label(id){return el(id).closest('label')}
const taskBlock=block(panels[0],'task','任务起点',7)
move(taskBlock,label('brief'),label('when'))
const roleBlock=block(panels[0],'roles','角色与权限',5)
move(roleBlock,el('roster'),label('inspectActor'),el('inspectRole'),el('roleCard'))
const assumptionsBlock=block(panels[0],'assumptions','公共假设与案例',7)
move(assumptionsBlock,el('spec').closest('details'));old[0].remove()
const scenarioBlock=block(panels[0],'scenario','研究情景',7)
scenarioBlock.innerHTML+='<p>按情景分配研究重点。研究职责需要核实后才能成为博弈角色；案例实际处置不代表最优解。</p><label>情景<select id="scenarioSelect"><option value="">通用情景</option></select></label><label>依据类型<select id="scenarioMode"><option value="synthetic">合成实验（不作现实最优性结论）</option><option value="calibrated">历史校准（需独立验证案例）</option></select></label><div id="scenarioBindings"></div><button id="scenarioApply">应用到当前任务</button><p id="scenarioStatus" role="status"></p>'
let scenarioProfiles={},scenarioActors=[]
function scenarioBindings(){
 const p=scenarioProfiles[el('scenarioSelect').value],dest=el('scenarioBindings');dest.replaceChildren()
 if(!p)return
 const existing=JSON.parse(el('spec').value||'{}').scenario?.roleBindings||{}
 for(const actor of scenarioActors){
  const label=node('label',actor.entity.name+' 的研究重点'),select=document.createElement('select')
  select.dataset.scenarioActor=actor.agent;select.append(new Option('请选择研究职责',''))
  for(const [id,r] of Object.entries(p.researchRoles))select.append(new Option(r.name,id))
  select.value=existing[actor.agent]||'';label.append(select);dest.append(label)
 }
}
el('scenarioSelect').onchange=scenarioBindings
bind('scenarioApply',async()=>{
 const spec=JSON.parse(el('spec').value||'{}'),id=el('scenarioSelect').value
 if(!id)delete spec.scenario
 else{
  if(!scenarioActors.length)throw Error('请先连接并读取角色')
  const roleBindings={}
  for(const select of el('scenarioBindings').querySelectorAll('select')){
   if(!select.value)throw Error('请为每个智能体选择研究职责')
   roleBindings[select.dataset.scenarioActor]=select.value
  }
  spec.scenario={...(spec.scenario?.id===id?spec.scenario:{}),id,version:scenarioProfiles[id].version,
   roleBindings,evidenceMode:el('scenarioMode').value,modelScope:'finite-abstraction'}
 }
 el('spec').value=JSON.stringify(spec,null,2)
 el('scenarioStatus').textContent='已应用研究配置；请保存并重新审阅任务。有限模型不包含连续水质仿真。'
})
const modelBlock=block(panels[0],'models','交互模型',5)
move(modelBlock,node('p','按部署允许的服务选择模型，未配置时可继续使用本地规则。'),el('modelLoad'),el('modelChoice'),el('modelSave'));models.remove()
const sourceBlock=block(panels[1],'sources','资料工作区',8)
move(sourceBlock,el('evidenceFrame'))
const sourceGuide=block(panels[1],'source-guide','证据使用约定',4)
sourceGuide.innerHTML+='<div class="guide-step"><span>01 / 核对</span><p>确认角色、主体和模拟时点。</p></div><div class="guide-step"><span>02 / 导入</span><p>先预览来源和字段，再确认导入。</p></div><div class="guide-step"><span>03 / 审阅</span><p>事实、假设与未知值分别保留。只有已获授权的资料才进入角色视图。</p></div>'
const researchBlock=block(panels[1],'research','自主联网研究',8)
researchBlock.innerHTML+='<p>当前凭证对应的角色会独立整理资料。研究时点之前已经结束或已经有结果的事件会自动忽略。</p><label>研究任务 ID<input id="researchTask" placeholder="例如 task-001"></label><label>研究运行 ID<input id="researchRun" value="research-1"></label><label>研究主题（每行一个）<textarea id="researchTopics" rows="3" placeholder="财务\n市场\n成本与目标"></textarea></label><button id="researchStart">启动当前角色研究</button><button id="memoryRead">读取本次独立记忆</button><div id="researchStatus" role="status"></div><div id="researchResult"></div>'
const autoBlock=block(panels[1],'auto-research','从事件描述开始研究',12)
autoBlock.innerHTML+='<p>使用任务中的事件描述和研究时点，自动执行四方公开研究、证据检查、模型草案和求解。没有配置外部服务时会列出缺口。</p><label><input type="checkbox" id="autoShare">事件描述可发送至已配置的搜索与研究模型服务</label><label><input type="checkbox" id="autoSynthetic">资料不足时允许明确标注的假设模拟</label><button id="autoStart">开始自动研究</button><label>研究记录<input id="autoRun" placeholder="运行后自动填写，可粘贴以前的记录"></label><button id="autoRead">读取进度</button><button id="autoPause">暂停</button><button id="autoResume">恢复或补查</button><button id="autoExport">导出研究报告</button><div id="autoStatus" role="status" aria-live="polite"></div><div id="autoResult"></div><details><summary>补充模型后重新计算</summary><p>保留旧修订。参数须有来源或明确假设，不能直接填入收益表。</p><textarea id="autoModel" rows="10" aria-label="模型草案"></textarea><button id="autoRevise">保存模型修订并计算</button></details>'
let autoTimer=null,autoGeneration=0
const supplementBox=document.createElement('details')
supplementBox.innerHTML='<summary>补充公开原文</summary><p>每次提供1至2个公开原文链接，继续按四方职责核验；只能读取服务器允许的来源域名。</p><textarea id="autoSources" rows="3" aria-label="公开原文链接"></textarea><button id="autoSupplement">补充并继续研究</button>'
autoBlock.append(supplementBox)
const directedBox=document.createElement('details')
directedBox.innerHTML='<summary>进一步定向搜索</summary><p>选择要补查的资料，新建关联研究并保留当前报告。</p><div id="autoDirections"></div><label>补充问题<textarea id="autoDirectionQuestion" rows="3"></textarea></label><button id="autoDirected">按所选方向继续搜索</button>'
autoBlock.append(directedBox)
for(const [id,text] of [['versions','政策版本与生效废止'],['chronology','事件发展时间'],['authority','职责与授权'],['costs','考核与费用'],['physical','监测与工程参数'],['attachments','原始附件']]){
 const label=node('label',text),input=document.createElement('input');input.type='checkbox';input.value=id;label.prepend(input);el('autoDirections').append(label)
}
function markdownView(parent,source){
 let table=null
 for(const line of source.split('\n')){
  const heading=line.match(/^(#{1,3})\s+(.*)/)
  if(heading){parent.append(node('h'+heading[1].length,heading[2]));table=null;continue}
  if(line.startsWith('|')){
   if(/^\|[\s|:-]+\|$/.test(line))continue
   if(!table){table=document.createElement('table');parent.append(table)}
   const row=document.createElement('tr');for(const value of line.split('|').slice(1,-1))row.append(node('td',value.trim()));table.append(row);continue
  }
  table=null;if(line.trim())parent.append(node('p',line.replace(/^\*\*(.*)\*\*$/,'$1')))
 }
}
function renderAuto(job){
 const stages=['联网检索与原文','四方研究','证据核验','模型草案','求解验证','结果报告']
 el('autoRun').value=job.id
 el('autoStatus').textContent=(stages[job.stage]||'研究')+' · '+job.status+' · '+job.documents.length+'份原文 · '+job.claims.length+'条引用'
 const dest=el('autoResult');dest.replaceChildren()
 const stateNames={queued:'等待执行',running:'进行中',paused:'已暂停',stopped:'已停止联网分析',completed:'研究完成','needs-input':'已结束：资料不足',failed:'已结束：执行失败'}
 el('autoStatus').textContent=(stateNames[job.status]||job.status)+' · '+(stages[job.stage]||'研究')+' · 已执行 '+job.searches.length+' 次查询'
 el('autoStatus').dataset.running=String(['queued','running'].includes(job.status))
 if(job.stopReason)dest.append(node('p','停止原因：'+job.stopReason))
 if(job.endedAt)dest.append(node('p','结束时间：'+job.endedAt))
 if(job.event)dest.append(node('p','指定事件：'+job.event.name))
 const report=document.createElement('div');report.className='research-markdown';report.style.overflowWrap='anywhere';markdownView(report,job.reportMarkdown||'报告尚未生成。');dest.append(report)
 el('autoStart').disabled=['queued','running'].includes(job.status)
 el('autoResume').disabled=job.status==='stopped'
 el('autoPause').disabled=!['queued','running'].includes(job.status)

}
function stopAutoPolling(){clearTimeout(autoTimer);autoGeneration++}
async function pollAuto(run,generation){
 if(generation!==autoGeneration)return
 try{
  const job=await service('/research/read',{run})
  if(generation!==autoGeneration)return
  renderAuto(job)
  if(['queued','running'].includes(job.status))autoTimer=setTimeout(()=>pollAuto(run,generation),1800)
 }catch(error){if(generation===autoGeneration)el('autoStatus').textContent='连接中断，无法确认后台是否结束。请点击读取进度：'+error.message}
}
function watchAuto(job){stopAutoPolling();if(el('autoRun').value!==job.id)el('autoModel').value='';renderAuto(job);if(['queued','running'].includes(job.status))autoTimer=setTimeout(()=>pollAuto(job.id,autoGeneration),1000)}
bind('autoStart',async()=>{
 el('autoStart').disabled=true;el('autoStatus').textContent='进行中 · 正在创建研究……';
 let job;try{job=await service('/research/start',{description:el('brief').value,when:el('when').value,
  scenario:JSON.parse(el('spec').value||'{}').scenario,shareDescription:el('autoShare').checked,allowSynthetic:el('autoSynthetic').checked})}catch(e){el('autoStart').disabled=false;el('autoStatus').textContent='启动失败，研究未开始：'+e.message;throw e}
 watchAuto(job)
})
bind('autoRead',async()=>watchAuto(await service('/research/read',{run:el('autoRun').value.trim()})))
for(const [button,action] of [['autoPause','pause'],['autoResume','resume']])bind(button,async()=>{
 watchAuto(await service('/research/control',{run:el('autoRun').value.trim(),action}))
})
bind('autoRevise',async()=>watchAuto(await service('/research/revise',{run:el('autoRun').value.trim(),model:JSON.parse(el('autoModel').value)})))
bind('autoSupplement',async()=>watchAuto(await service('/research/sources',{run:el('autoRun').value.trim(),
 urls:el('autoSources').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)})))
bind('autoDirected',async()=>watchAuto(await service('/research/directed',{run:el('autoRun').value.trim(),
 directions:[...el('autoDirections').querySelectorAll('input:checked')].map(x=>x.value),question:el('autoDirectionQuestion').value.trim()})))
bind('autoExport',async()=>{
 const job=await service('/research/export',{run:el('autoRun').value.trim()})
 const url=URL.createObjectURL(new Blob([job.reportMarkdown||'报告尚未生成'],{type:'text/markdown;charset=utf-8'}))
 const a=document.createElement('a');a.href=url;a.download='research-'+job.id+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
})
el('token').addEventListener('input',()=>{stopAutoPolling();el('autoRun').value='';el('autoModel').value='';el('autoSources').value='';el('autoResult').replaceChildren();el('autoStatus').textContent=''})
const proposalActions=block(panels[2],'proposal-actions','生成与保存',5)
move(proposalActions,node('p','依据当前任务与资料整理提案；修改后保存，再审阅并冻结。'),el('create'),el('edit'))
const freezeBlock=block(panels[2],'freeze','审阅与冻结版本',7)
move(freezeBlock,...old[1].childNodes);old[1].remove()
const editBlock=block(panels[2],'editing','自然语言修改',5)
old[2].querySelector('h2')?.remove();move(editBlock,...old[2].childNodes);old[2].remove()
const proposalBlock=block(panels[2],'proposals','提案与依据',7)
old[4].querySelector('h2')?.remove();move(proposalBlock,...old[4].childNodes);old[4].remove()
const routeBlock=block(panels[3],'routing','方法与适用范围',5)
move(routeBlock,el('method'),el('routeResult'))
const conditionsBlock=block(panels[3],'conditions','实验条件',7);conditionsBlock.classList.add('block-tall')
runForm.querySelector('h3')?.remove();move(conditionsBlock,...runForm.childNodes);runForm.remove()
const impactBlock=block(panels[3],'impact','条件变更预览',5)
move(impactBlock,node('p','先预览条件变化，再运行当前冻结版本。'),el('impactResult'))
const comparisonControls=panels[4].querySelectorAll(':scope > section')
const compareBlock=block(panels[4],'comparison','运行对照',7)
move(compareBlock,...comparisonControls[0].childNodes);comparisonControls[0].remove()
const mechanismBlock=block(panels[4],'mechanism','支付机制基准',5)
comparisonControls[1].querySelector('h3')?.remove();move(mechanismBlock,...comparisonControls[1].childNodes);comparisonControls[1].remove()
const reportControls=block(panels[5],'report-controls','运行与导出',5)
move(reportControls,label('runId'),el('report'),el('runExport'),el('share'),el('shareLink'))
const answerBlock=block(panels[5],'answer','带着问题回看',7)
move(answerBlock,label('question'),el('ask'),el('answer'));old[3].remove()
const reportBlock=block(panels[5],'report','本角色报告',12)
move(reportBlock,node('p','运行后读取报告，结论与证据只展示本角色获准查看的范围。'),el('reportResult'))

function go(i){
 panels.forEach((p,n)=>{p.hidden=i!==n;document.querySelector('[data-area="'+n+'"]').setAttribute('aria-current',n===i?'step':'false')})
 alignSidebar()
 el('stepPosition').textContent=String(i+1).padStart(2,'0')+' / 06'
 document.dispatchEvent(new CustomEvent('cogame-panel',{detail:{index:i}}))
 if(i===1) syncEvidence()
}
function alignSidebar(){
 const panel=panels.find(p=>!p.hidden),card=panel?.querySelector('.work-block')
 if(card)shell.style.setProperty('--sidebar-offset',Math.max(0,card.getBoundingClientRect().top-el('panels').getBoundingClientRect().top)+'px')
}
const sidebarAlignment=new ResizeObserver(alignSidebar)
panels.forEach(panel=>{
 sidebarAlignment.observe(panel)
 for(const heading of panel.querySelectorAll(':scope > h2, :scope > p'))sidebarAlignment.observe(heading)
})
document.fonts.ready.then(alignSidebar)
async function syncEvidence(){
 const d=el('evidenceFrame').contentDocument,t=d?.getElementById('token')
 if(!t||!el('token').value)return
 const changed=t.value!==el('token').value
 if(changed){t.value=el('token').value;t.dispatchEvent(new Event('input'));await d.getElementById('login').onclick()}
 if(el('when').value)d.getElementById('when').value=el('when').value
 if(d.getElementById('desc')&&!d.getElementById('desc').value)d.getElementById('desc').value=el('brief').value
}
el('evidenceFrame').addEventListener('load',()=>{if(!panels[1].hidden)syncEvidence()})
function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
function dataBox(dest,title,data){
 const wrap=document.createElement('details');wrap.append(node('summary',title),node('pre',JSON.stringify(data,null,2)));dest.append(wrap)
}
function table(dest,headers,rows){
 const t=document.createElement('table');const head=t.createTHead().insertRow()
 headers.forEach(x=>head.append(node('th',x)));const body=t.createTBody()
 for(const row of rows){const tr=body.insertRow();row.forEach(x=>tr.append(node('td',x??'未知')))}
 const wrap=document.createElement('div');wrap.className='table-scroll';wrap.append(t);dest.append(wrap)
}
bind('connect',async()=>{
 const r=await service('/roles');el('identity').textContent='当前角色　'+r.viewer
 try{const me=await service('/account/me');el('identity').textContent=me.username+' · 当前角色 '+r.viewer}catch{}
 el('inspectActor').replaceChildren(...r.roles.map(a=>new Option(a.entity.name+' · '+a.agent,a.agent)))
 el('roster').replaceChildren(...r.roles.map(a=>node('p',a.entity.name+' · '+a.agent+'　'+a.relations.filter(x=>['member','located'].includes(x.type)).map(x=>x.to).join(' / '))))
 choices(await service('/model/options'));syncEvidence()
 const sc=await service('/scenarios');scenarioProfiles=sc.scenarios;scenarioActors=r.roles
 el('scenarioSelect').replaceChildren(new Option('通用情景',''),...Object.values(scenarioProfiles).map(p=>new Option(p.name,p.id)))
 const selected=JSON.parse(el('spec').value||'{}').scenario
 el('scenarioSelect').value=selected?.id||'';el('scenarioMode').value=selected?.evidenceMode||'synthetic';scenarioBindings()
 const capabilities=await service('/research/options')
 el('autoStatus').textContent='公开搜索：'+(capabilities.searchConfigured?(capabilities.searchKeyConfigured?'已配置':'缺少密钥'):'未配置')+'；研究模型：'+(capabilities.modelConfigured?'已配置':'未配置')
 const previous=new URLSearchParams(location.search).get('research')
 if(previous){const job=await service('/research/read',{run:previous});el('brief').value=job.description;el('when').value=job.asOf;watchAuto(job)}
})
function researchTopics(){
 const topics=el('researchTopics').value.split(/\r?\n|[,，]/).map(x=>x.trim()).filter(Boolean)
 if(!topics.length&&JSON.parse(el('spec').value||'{}').scenario)return ['政策制度']
 if(!topics.length)throw Error('请至少填写一个研究主题')
 return [...new Set(topics)]
}
function renderResearch(d){
 const dest=el('researchResult');dest.replaceChildren()
 dest.append(node('p','角色：'+(d.agent||'当前角色')+' · 研究时点：'+(d.asOf||el('when').value)))
 if(d.search?.length)table(dest,['来源','状态'],d.search.map(x=>[x.source||x.id||'未命名',x.status||'已处理']))
 if(d.evidence?.length)table(dest,['主题','标题','时间安全'],d.evidence.map(x=>[x.topic,x.title||x.name||'未命名',x.temporal_status||'已接受']))
 if(d.gaps?.length)dest.append(node('p','资料缺口：'+d.gaps.join('；')))
 if(d.scenarioResearch){dest.append(node('p','本角色研究重点：'+d.scenarioResearch.name));dataBox(dest,'重点资料与核查要求',d.scenarioResearch)}
 if(d.proposal)dataBox(dest,'当前角色提案',d.proposal)
 if(d.memory)dataBox(dest,'已写入的独立记忆',d.memory)
 dataBox(dest,'完整研究结果',d)
}
bind('researchStart',async()=>{
 const taskId=el('researchTask').value.trim()||el('task').value.trim()
 if(!taskId)throw Error('请先填写研究任务 ID，或先保存任务草案')
 el('researchStatus').textContent='正在按当前角色整理资料……'
 const d=await service('/agent/research',{taskId,runId:el('researchRun').value.trim()||'research',when:el('when').value,
  topics:researchTopics(),description:el('brief').value,scenario:JSON.parse(el('spec').value||'{}').scenario})
 renderResearch(d);el('researchStatus').textContent='研究完成 · 已按时点过滤历史结果，并保存当前角色独立记忆'
})
bind('memoryRead',async()=>{
 const taskId=el('researchTask').value.trim()||el('task').value.trim()
 if(!taskId)throw Error('请先填写研究任务 ID，或先保存任务草案')
 const d=await service('/agent/memory',{taskId,runId:el('researchRun').value.trim()||'research'})
 dataBox(el('researchResult'),'当前角色独立记忆',d.memory)
 el('researchStatus').textContent='已读取当前角色、当前任务、当前运行的记忆'
})
bind('inspectRole',async()=>{el('roleCard').textContent=JSON.stringify(await service('/workbench/role',{target:el('inspectActor').value}),null,2)})
for(const b of document.querySelectorAll('[data-example]'))b.onclick=async()=>{
 const brief=el('brief').value.trim(),s=await (await fetch('/examples/task-'+b.dataset.example+'.json')).json()
 reset();el('version').value='';el('task').value=''
 el('brief').value=brief||s.brief;el('when').value=s.when;el('spec').value=JSON.stringify(s.assumptions,null,2);el('preset').value=b.dataset.example
 el('status').textContent='已载入配置，请确认任务说明和资料。'
}
const oldReset=el('token').oninput
el('token').oninput=()=>{oldReset();for(const k of ['roster','identity','inspectActor','roleCard','routeResult','comparison','mechanismResult','reportResult','impactResult','shareLink','stale','researchResult'])el(k).replaceChildren()
 el('researchStatus').textContent='';
 preview.replaceChildren();for(const k of ['left','right','payment'])el(k).value='';el('evidenceFrame').src='/intake';previewKey=null
 if(shared)el('runId').value=shared}
let previewKey=null
function options(){
 if(!current?.version||current.version!==el('version').value||current.brief!==el('brief').value||
    current.asOf!==el('when').value||JSON.stringify(current.assumptions)!==JSON.stringify(JSON.parse(el('spec').value)))
    throw Error('任务有未冻结的修改，请回到任务草案保存并确认。')
 const p={version:current.version,preset:el('preset').value,seed:Number(el('seed').value),parameters:JSON.parse(el('runParams').value)}
 if(el('payment').value!=='')p.payment=Number(el('payment').value)
 return p
}
function invalidateRun(){previewKey=null;el('stale').textContent='条件已更改。旧记录保持原版本；新结果需预览并重新运行。'}
for(const k of ['brief','when','spec','seed','preset','runParams','payment','version'])el(k).addEventListener('input',invalidateRun)
function routeText(r){return (r.method||'无可用均衡方法')+' · '+r.status+'　'+r.reason+(r.scenario?'　'+r.scenario.meaning:'')}
bind('method',async()=>{const r=await service('/workbench/method',options());const dest=el('routeResult');dest.replaceChildren(node('p',routeText(r)));dataBox(dest,'结构、缺项与搜索范围',r)})
bind('impact',async()=>{const p=options(),base=el('left').value;const d=await service('/workbench/impact',{...p,base})
 previewKey=JSON.stringify([p,base]);el('impactResult').textContent=[...d.changes.map(c=>c.field+'：'+JSON.stringify(c.before)+' → '+JSON.stringify(c.after)),
 ...d.taskChanges.map(c=>'任务 '+c.field+'：'+JSON.stringify(c.before)+' → '+JSON.stringify(c.after)),
 ...(d.beforeMethod?['此前方法　'+routeText(d.beforeMethod)]:[]),'当前方法　'+routeText(d.method),...d.affected,d.result].join('\n');el('stale').textContent='已预览当前条件。'})
bind('experiment',async()=>{const p=options();if(JSON.stringify([p,el('left').value])!==previewKey)throw Error('请先预览当前实验条件')
 const r=await service('/interaction/run',p);el('runId').value=r.run;if(!el('left').value)el('left').value=r.run;else el('right').value=r.run
 el('answer').textContent=JSON.stringify(r,null,2);el('status').textContent='运行完成 · '+r.run+' · '+r.termination
})
bind('compareRuns',async()=>{const d=await service('/workbench/compare',{left:el('left').value,right:el('right').value})
 const dest=el('comparison');dest.replaceChildren(node('h3','条件差异'))
 table(dest,['条件','基线','对照'],d.conditions.map(x=>[x.field,JSON.stringify(x.before),JSON.stringify(x.after)]))
 function cell(a){return !a?'未参与':a.restricted?'权限不足':[a.payoff,a.paid,a.exited?'退出':'留在实验'].join(' / ')}
 table(dest,['角色','基线：净收益 / 成本 / 退出','对照：净收益 / 成本 / 退出','退出意愿','不确定成本区间'],d.participants.map(r=>[r.actor,cell(r.left),cell(r.right),(r.right||r.left).willingness||'不可见',JSON.stringify((r.right||r.left).uncertainCosts)||'不可见']))
 dataBox(dest,'参数不确定性与任务假设变化',{uncertainty:d.uncertainty,taskChanges:d.taskChanges})
})
bind('mechanisms',async()=>{const d=await service('/workbench/mechanism',{run:el('runId').value,rates:el('rates').value.split(',').map(Number)})
 const dest=el('mechanismResult');dest.replaceChildren(node('p',d.meaning))
 table(dest,['支付','枚举策略组合','纯均衡数','最高目标均衡下四方合作'],d.rows.map(r=>[r.x,d.profilesPerRate,r.equilibriumCount,r.selected['highest-objective']?.feasible?'是':'否']))
 dataBox(dest,'多均衡规则与各方收益',d.rows)
})
bind('report',async()=>{const d=await service('/workbench/summary',{run:el('runId').value});const dest=el('reportResult')
 dest.replaceChildren(node('h3',d.brief),node('p','任务版本 '+d.conditions.version),node('p',routeText(d.method)))
 table(dest,['角色','净收益','支付成本','退出','意愿'],d.participants.map(a=>[a.name,a.restricted?'不可见':a.payoff,a.paid,a.restricted?'不可见':a.exited?'已退出':'未退出',a.willingness]))
 dataBox(dest,'证据和定位',d.evidence);dataBox(dest,'关键假设、决策权与运行条件',{assumptions:d.assumptions,decisions:d.decisions,conditions:d.conditions,uncertainty:d.uncertainty})
})
bind('share',async()=>{const rid=el('runId').value;await service('/workbench/summary',{run:rid})
 const a=node('a','接收方报告（需使用自己的角色凭证）');a.href='/workbench?run='+encodeURIComponent(rid);el('shareLink').replaceChildren(a)})
const shared=new URLSearchParams(location.search).get('run');if(shared){el('runId').value=shared;go(5)}else go(0)

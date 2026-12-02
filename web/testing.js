const $=id=>document.getElementById(id)
let current=null,sourceCase=null,listing={tests:[],cases:[]}
$('asOf').value=new Date().toLocaleDateString('en-CA')
async function api(op,data={}){
 const response=await fetch('/testing/'+op,{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+$('credential').value},body:JSON.stringify(data)})
 const result=await response.json();if(!response.ok)throw Error(result.error||'请求失败，请重新登录后重试');return result
}
function bind(id,fn){$(id).onclick=async()=>{const b=$(id);b.disabled=true;$('message').textContent='正在保存或读取……';try{await fn();$('message').textContent='已完成'}catch(e){$('message').textContent=e.message}finally{b.disabled=false}}}
function text(tag,value){const node=document.createElement(tag);node.textContent=value;return node}
function show(record){
 current=record.test;$('selected').textContent=current.tester+' · '+current.title+' · '+current.id+' · '+current.status
 $('launch').hidden=false;$('launch').href='/workbench?test='+encodeURIComponent(current.id)
 for(const id of ['attach','note','finish','promote','export'])$(id).disabled=false
 $('events').textContent=JSON.stringify(record.events,null,2)
 const assessments=record.events.filter(e=>e.kind==='assessment');const last=assessments.at(-1)
 $('summary').value=last?.summary||'';if(last)$('outcome').value=last.outcome
 $('run').value=record.events.filter(e=>e.kind==='research-snapshot').at(-1)?.run||''
 history.replaceState(null,'','/testing?test='+encodeURIComponent(current.id))
}
async function refresh(){listing=await api('list');renderList()}
function renderList(){
 const filter=$('filter').value.trim().toLowerCase();$('tests').replaceChildren();$('cases').replaceChildren()
 for(const item of listing.tests.filter(t=>(t.tester+' '+t.title).toLowerCase().includes(filter))){
  const article=text('article','');article.append(text('h3',item.title),text('p',item.tester+' · '+item.status+' · '+item.createdAt))
  const b=text('button','打开测试记录');b.onclick=()=>api('read',{test:item.id}).then(show).catch(e=>$('message').textContent=e.message);article.append(b);$('tests').append(article)
 }
 if(!$('tests').children.length)$('tests').append(text('p','暂无匹配的测试。可在上方建立第一轮测试。'))
 for(const item of listing.cases){
  const article=text('article','');article.append(text('h3',item.title+' · 待核验'),text('p',item.description))
  const b=text('button','以此案例建立新测试');b.onclick=()=>{sourceCase=item.id;for(const key of ['title','description','asOf'])$(key).value=key==='asOf'?item.asOf:item[key];$('sources').value=item.sources.join('\n');$('reuse').textContent='复用案例候选：'+item.id+'；请填写自己的测试者代号、时点与预期。';$('title').focus();window.scrollTo({top:0,behavior:'smooth'})}
  const origin=text('button','查看原始测试');origin.onclick=()=>api('read',{test:item.test}).then(show).catch(e=>$('message').textContent=e.message);article.append(b,origin);$('cases').append(article)
 }
 if(!listing.cases.length)$('cases').append(text('p','尚无案例候选。保存本轮结论后，可将案例加入候选库。'))
}
bind('create',async()=>{const data={sourceCase,publicOnly:$('publicOnly').checked};for(const key of ['tester','title','description','asOf','expected','sources'])data[key]=$(key).value;const result=await api('create',data);show(await api('read',{test:result.id}));await refresh()})
bind('refresh',refresh);$('filter').oninput=renderList
bind('note',async()=>{show(await api('note',{test:current.id,step:$('step').value,expected:$('feedbackExpected').value,actual:$('actual').value,severity:$('severity').value,reproduction:$('reproduction').value}))})
bind('attach',async()=>show(await api('attach',{test:current.id,run:$('run').value.trim()})))
bind('finish',async()=>{show(await api('finish',{test:current.id,outcome:$('outcome').value,summary:$('summary').value}));await refresh()})
bind('promote',async()=>{await api('promote',{test:current.id});await refresh()})
bind('export',async()=>{const data=await api('export',{test:current.id});const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='cogame-test-'+current.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)})
async function boot(){try{await refresh();const id=new URLSearchParams(location.search).get('test');if(id)show(await api('read',{test:id}));$('message').textContent='记录保存到项目数据库；请为每轮测试使用独立编号。'}catch(e){$('message').textContent=e.message}}
$('credential').onchange=boot;boot()

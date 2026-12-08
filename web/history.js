const $=id=>document.getElementById(id);let data={records:[],feedback:[]}
async function request(path,body={}){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const value=await response.json();if(!response.ok)throw Error(value.error||'请重新登录后重试');return value}
const node=(tag,value)=>{const el=document.createElement(tag);el.textContent=value;return el}
const labels={queued:'等待研究',running:'研究中',completed:'研究完成','needs-input':'已结束：资料不足',failed:'研究失败',paused:'已暂停',stopped:'已停止联网分析'}
function render(){
 $('records').replaceChildren();const filter=$('filter').value.trim().toLowerCase()
 for(const r of data.records.filter(x=>x.description.toLowerCase().includes(filter))){
  const article=node('article','');article.append(node('h2',r.description),node('p',(labels[r.status]||r.status)+' · 研究时点 '+r.asOf),node('p','创建：'+(r.createdAt||'旧记录未记录')+' · 更新：'+(r.updatedAt||'尚无')))
  const actions=node('div','');actions.className='actions';const open=node('a','继续研究 / 查看报告');open.href='/workbench?research='+encodeURIComponent(r.id);const download=node('button','导出研究');download.onclick=async()=>{download.disabled=true;try{const job=await request('/research/export',{run:r.id});const url=URL.createObjectURL(new Blob([job.reportMarkdown||'报告尚未生成'],{type:'text/markdown;charset=utf-8'}));const a=node('a','');a.href=url;a.download='cogame-research-'+r.id+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){$('status').textContent=e.message}finally{download.disabled=false}};actions.append(open,download);article.append(actions)
  const details=node('details','');details.append(node('summary','研究反馈与核查笔记'));const label=node('label','追加反馈（只填写公开信息；可写预期、实际表现、依据网址、操作步骤和资料缺口）');const input=node('textarea','');input.maxLength=6000;label.append(input);details.append(label);const save=node('button','保存反馈');save.onclick=async()=>{save.disabled=true;try{await request('/research/feedback',{run:r.id,text:input.value});await load();$('status').textContent='反馈已保存'}catch(e){$('status').textContent=e.message}finally{save.disabled=false}};details.append(save)
  for(const f of data.feedback.filter(x=>x.run===r.id))details.append(node('p',f.createdAt),node('pre',f.text));article.append(details);$('records').append(article)
 }
 if(!$('records').children.length)$('records').append(node('p','暂无匹配记录。从工作台开始一次研究后，会自动出现在这里。'))
}
async function load(){try{const me=await request('/account/me');$('who').textContent=me.username+' 的独立工作区';data=await request('/research/history');render();$('status').textContent='已读取 '+data.records.length+' 条研究记录'}catch(e){$('status').textContent=e.message}}
$('filter').oninput=render;$('refresh').onclick=load;load()

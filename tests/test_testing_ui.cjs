const {chromium}=require('playwright'),fs=require('fs'),path=require('path'),assert=require('assert/strict');
(async()=>{const {url}=JSON.parse(fs.readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:path.join(process.env.ProgramFiles,'Google/Chrome/Application/chrome.exe'),headless:true});try{
 const a=await browser.newContext(),b=await browser.newContext();const pa=await a.newPage(),pb=await b.newPage();const errors=[];pa.on('pageerror',e=>errors.push(e.message));
 async function signup(page,name){await page.goto(url+'/login');await page.getByRole('button',{name:'没有账号？注册'}).isVisible().then(async visible=>{if(visible)await page.locator('#switch').click()});await page.locator('#username').fill(name);await page.locator('#password').fill('password-for-user-testing');await page.locator('#submit').click();await page.waitForURL('**/workbench');await page.waitForFunction(()=>document.getElementById('identity').textContent.includes('agent-'))}
 async function api(page,endpoint,body={}){return page.evaluate(async({endpoint,body})=>{const response=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return {status:response.status,body:await response.json()}},{endpoint,body})}
 await signup(pa,'Researcher-A');await signup(pb,'Researcher-B');
 assert.equal((await api(pa,'/account/me')).body.username,'Researcher-A');assert.equal((await api(pb,'/account/me')).body.username,'Researcher-B');
 const job=await api(pa,'/research/start',{description:'甲乙两市跨界河流突发水污染，核查职责和成本',when:'2026-12-02',shareDescription:true,allowSynthetic:false});assert.equal(job.status,200);const rid=job.body.id;
 assert.equal((await api(pb,'/research/history')).body.records.length,0);
 for(const endpoint of ['/research/read','/research/export','/research/control','/research/feedback'])assert.equal((await api(pb,endpoint,{run:rid,action:'pause',text:'应无法访问'})).status,400);
 assert.equal((await api(pa,'/research/feedback',{run:rid,text:'只有公开检索；成本未知应明确列缺口。'})).status,200);
 assert.equal((await api(pb,'/research/history')).body.feedback.length,0);
 await pa.getByRole('link',{name:'我的研究'}).click();await pa.waitForURL('**/history');await pa.waitForFunction(()=>document.getElementById('records').textContent.includes('跨界河流'));
 const downloadPromise=pa.waitForEvent('download');await pa.getByRole('button',{name:'导出研究'}).click();const download=await downloadPromise;assert.equal(JSON.parse(fs.readFileSync(await download.path(),'utf8')).id,rid);
 await pa.getByRole('link',{name:'继续研究 / 查看报告'}).click();await pa.waitForFunction(()=>document.getElementById('autoRun').value.length>0);assert.equal(await pa.locator('#autoRun').inputValue(),rid);
 await pa.getByRole('button',{name:'退出登录',exact:true}).click();await pa.waitForURL('**/login');await pa.locator('#username').fill('Researcher-A');await pa.locator('#password').fill('password-for-user-testing');await pa.locator('#submit').click();await pa.waitForURL('**/workbench');await pa.getByRole('link',{name:'我的研究'}).click();await pa.waitForFunction(()=>document.getElementById('records').textContent.includes('跨界河流'));
 assert.equal((await api(pa,'/testing/list')).status,404);
 fs.mkdirSync('var',{recursive:true});await pa.setViewportSize({width:1280,height:900});await pa.screenshot({path:'var/history-desktop.png',fullPage:true});await pa.setViewportSize({width:390,height:844});assert(await pa.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await pa.screenshot({path:'var/history-mobile.png',fullPage:true});assert.deepEqual(errors,[]);
 console.log('PASS separate registration, private history/export/control/feedback, logout/login, history reopen, retired testing route, responsive layout');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});

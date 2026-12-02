const {chromium}=require('playwright'),fs=require('fs'),path=require('path'),assert=require('assert/strict');
(async()=>{const {url}=JSON.parse(fs.readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:path.join(process.env.ProgramFiles,'Google/Chrome/Application/chrome.exe'),headless:true});try{
 const context=await browser.newContext();const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(url+'/testing');await page.waitForURL('**/login');await page.locator('#username').fill('test-owner');await page.locator('#password').fill('test-only-password');await page.locator('#submit').click();await page.waitForURL('**/workbench');
 await page.getByRole('link',{name:'用户测试与案例库'}).click();await page.waitForURL('**/testing');
 for(const [key,value] of Object.entries({tester:'组员A',title:'<script>跨区域水污染</script>',description:'甲乙两市交界河流发生水污染，需要确认职责与成本',expected:'成本缺失时显示缺口',sources:'https://www.gov.cn/test'}))await page.locator('#'+key).fill(value);
 await page.locator('#publicOnly').check();await page.locator('#create').click();await page.waitForURL('**/testing?test=*');
 const tid=new URL(page.url()).searchParams.get('test');assert(tid);
 const popupPromise=page.waitForEvent('popup');await page.locator('#launch').click();const workbench=await popupPromise;await workbench.waitForLoadState();
 await workbench.waitForFunction(()=>document.getElementById('identity').textContent.includes('agent-'));
 // Perform a real research API request with the test header, and confirm the journal records it.
 const response=await workbench.evaluate(async()=>{const id=new URLSearchParams(location.search).get('test');return (await fetch('/research/options',{method:'POST',headers:{'Content-Type':'application/json','X-CoGame-Test':id},body:'{}'})).status});assert.equal(response,200);
 await page.locator('details').filter({has:page.locator('#step')}).locator('summary').click();
 for(const [key,value] of Object.entries({step:'成本',feedbackExpected:'列出缺口',actual:'有待补充',reproduction:'打开工作台，读取研究能力并核查成本依据'}))await page.locator('#'+key).fill(value);
 await page.locator('#note').click();await page.waitForFunction(()=>document.getElementById('events').textContent.includes('research/options'));
 await page.locator('#summary').fill('测试仅验证操作记录，不证明模型正确。');await page.locator('#finish').click();await page.waitForFunction(()=>document.getElementById('selected').textContent.includes('partial'));
 await page.locator('#promote').click();await page.waitForFunction(()=>document.getElementById('cases').textContent.includes('待核验'));
 assert.equal(await page.locator('#cases script').count(),0);
 const downloadPromise=page.waitForEvent('download');await page.locator('#export').click();const download=await downloadPromise;const data=JSON.parse(fs.readFileSync(await download.path(),'utf8'));assert.equal(data.test.id,tid);assert(data.events.some(e=>e.kind==='feedback'));
 await page.reload();await page.waitForFunction(()=>document.getElementById('selected').textContent.includes('partial'));
 fs.mkdirSync('var',{recursive:true});await page.setViewportSize({width:1280,height:900});await page.screenshot({path:'var/testing-desktop.png',fullPage:true});await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:'var/testing-mobile.png',fullPage:true});assert.deepEqual(errors,[]);
 console.log('PASS testing create, tracked request, feedback, candidate, export, persistence, mobile layout');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});

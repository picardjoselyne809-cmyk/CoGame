const {chromium}=require('playwright');const fs=require('fs'),path=require('path'),assert=require('assert/strict');
(async()=>{const {url}=JSON.parse(fs.readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:path.join(process.env.ProgramFiles,'Google/Chrome/Application/chrome.exe'),headless:true});try{
 const page=await browser.newPage();await page.goto(url+'/workbench');await page.waitForURL('**/login');
 await page.locator('#username').fill('test-owner');await page.locator('#password').fill('test-only-password-123');await page.locator('#submit').click();await page.waitForURL('**/workbench');
 await page.waitForFunction(()=>document.getElementById('identity').textContent.includes('agent-'));
 assert.equal(await page.locator('#token').isVisible(),false);
 await page.getByRole('button',{name:'退出登录',exact:true}).click();await page.waitForURL('**/login');
 await page.locator('#username').fill('test-owner');await page.locator('#password').fill('test-only-password-123');await page.locator('#submit').click();await page.waitForURL('**/workbench');
 console.log('PASS account setup, cookie login, hidden role credential, logout and repeat login');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});

// Run via COGAME_BROWSER_TEST=1 and test_deployment. Trust only the temporary test certificate's SPKI.
const {chromium}=require('playwright')
const fs=require('node:fs')
const path=require('node:path')
async function check(){
  const {url,token,version,pin,secretMarker,price}=JSON.parse(fs.readFileSync(0,'utf8'))
  const browser=await chromium.launch({headless:true,executablePath:process.env.COGAME_CHROME ||
    path.join(process.env.ProgramFiles,'Google','Chrome','Application','chrome.exe'),
    args:['--ignore-certificate-errors-spki-list='+pin]})
  try {
    const page=await browser.newPage()
    page.setDefaultTimeout(8000)
    const field=id=>page.locator('#'+id)
    function clean(text){if(text.includes(secretMarker)||text.includes(price))throw Error('Private data visible')}
    await page.goto(url+'/tasks')
    await field('token').fill(token)
    await field('version').fill(version)
    await field('versionRead').click()
    await page.waitForFunction(()=>document.querySelector('#out').textContent.includes('cogame.task.v1'))
    clean(await field('out').innerText());clean(await field('spec').inputValue())
    const downloading=page.waitForEvent('download');await field('download').click()
    const download=await downloading
    const report=JSON.parse(fs.readFileSync(await download.path(),'utf8'))
    if(report.format!=='cogame.report.fernet.v1')throw Error('Expected recipient-encrypted export')
    await page.goto(url+'/intake')
    await field('token').fill(token)
    await field('login').click()
    await field('target').selectOption('agent-d11')
    await field('when').fill('2025-06-01')
    await field('confirm').click()
    await page.waitForFunction(()=>document.querySelector('#out').textContent.includes('尚无证据'))
    clean(await field('out').innerText())
    console.log('TLS browser check passed: recipient view, search and encrypted download')
  } finally {await browser.close()}
}
check().catch(err=>{console.error(err);process.exitCode=1})

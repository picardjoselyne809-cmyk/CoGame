import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, rmSync, rmdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const root = fileURLToPath(new URL('../', import.meta.url))
const temp = mkdtempSync(path.join(tmpdir(), 'cogame-welcome-'))
const database = path.join(temp, 'state.sqlite')
const bundledPython = path.join(process.env.USERPROFILE || '', '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe')
const python = process.env.COGAME_PYTHON || (existsSync(bundledPython) ? bundledPython : 'python')
const server = spawn(python, ['-B', path.join(root, 'server.py'), '--db', database, '--port', '0'], { cwd: root, stdio: ['ignore', 'pipe', 'pipe'] })
server.stderr.on('data', () => {}) // Request logs and credentials are not test output.
let browser
const tokens = {}
try {
  const lines = createInterface({ input: server.stdout })
  const iterator = lines[Symbol.asyncIterator]()
  const startup = (async () => {
    const url = (await iterator.next()).value
    assert.match(url || '', /^http:\/\/127\.0\.0\.1:\d+$/)
    // Keep only ephemeral test credentials in memory; never emit them.
    for (let index = 0; index < 4; index++) {
      const [role, token] = (await iterator.next()).value.split(' ')
      tokens[role] = token
    }
    return url
  })()
  let timer
  const url = await Promise.race([startup, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('Python startup timed out')), 15000) })]).finally(() => clearTimeout(timer))
  const chrome = process.env.COGAME_CHROME || path.join(process.env.ProgramFiles || 'C:/Program Files', 'Google/Chrome/Application/chrome.exe')
  browser = await chromium.launch({ executablePath: chrome, headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('response', response => { if (response.status() >= 400) errors.push(`HTTP ${response.status()} ${response.url()}`) })
  const response = await page.goto(url)
  assert.equal(response.status(), 200)
  await page.locator('#hero-title').waitFor()
  assert.match(await page.title(), /CoGame/)
  assert.equal(await page.locator('body').evaluate(el => getComputedStyle(el).backgroundColor), 'rgba(0, 0, 0, 0)')
  assert.equal(await page.locator('html').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(17, 17, 17)')
  assert.match(await page.locator('h1').evaluate(el => getComputedStyle(el).fontFamily), /KaiTi/)
  await page.locator('.cg-cursor-ring').waitFor({ state: 'attached' })
  await page.getByRole('link', { name: '开启协作实验' }).hover()
  await page.waitForFunction(() => {
    const ring = document.querySelector('.cg-cursor-ring')
    const button = document.querySelector('.primary-button')
    return ring?.getAttribute('data-morph') === 'true' &&
      Math.abs(ring.getBoundingClientRect().width - button.getBoundingClientRect().width - 10) < 1
  })
  assert.equal(await page.locator('html').evaluate(el => el.classList.contains('cg-cursor-enabled')), true)
  assert.equal(await page.locator('.cg-cursor-layer').evaluate(el => getComputedStyle(el).pointerEvents), 'none')
  await page.getByRole('button', { name: '第一次使用？' }).click()
  assert.equal(await page.getByRole('button', { name: '收起使用说明' }).getAttribute('aria-expanded'), 'true')
  assert.match(await page.locator('#getting-started').innerText(), /角色凭证/)
  await page.getByRole('button', { name: '收起使用说明' }).click()

  // The fallback is independently authored; official installs still run all
  // navigation/mobile checks, and can use their own animation markup.
  const prism = page.locator('.letter-prism').first()
  if (await prism.count()) {
    const initial = await prism.evaluate(el => getComputedStyle(el).transform)
    await page.locator('.headline-effect').hover()
    await page.waitForTimeout(1000)
    const hovered = await prism.evaluate(el => getComputedStyle(el).transform)
    assert.notEqual(hovered, initial, 'Hover must rotate the letters')
    await page.mouse.move(0, 0)
    await page.waitForTimeout(1000)
    await page.locator('.headline-effect').focus()
    await page.waitForTimeout(1000)
    assert.notEqual(await prism.evaluate(el => getComputedStyle(el).transform), initial, 'Keyboard focus must rotate the letters')
    await page.emulateMedia({ reducedMotion: 'reduce' })
    assert.equal(await prism.evaluate(el => getComputedStyle(el).transform), 'none')
    await page.waitForFunction(() => !document.documentElement.classList.contains('cg-cursor-enabled') && !document.querySelector('.cg-cursor-layer'))
    await page.emulateMedia({ reducedMotion: 'no-preference' })
  }
  await page.locator('.headline-effect').evaluate(el => el.blur())
  await page.mouse.move(0, 0)
  await page.waitForTimeout(1000)
  const output = path.join(root, 'test-results')
  mkdirSync(output, { recursive: true })
  await page.screenshot({ path: path.join(output, 'welcome-desktop.png'), fullPage: true })
  for (const width of [360, 390, 768]) {
    await page.setViewportSize({ width, height: 844 })
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `No horizontal overflow at ${width}px`)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({ path: path.join(output, 'welcome-mobile.png'), fullPage: true })
  await page.getByRole('link', { name: '开启协作实验' }).click()
  await page.locator('#token').waitFor()
  assert.equal(new URL(page.url()).pathname, '/workbench')
  assert.equal(await page.locator('#evidenceFrame').getAttribute('src'), '/intake')
  await page.frameLocator('#evidenceFrame').locator('#login').waitFor({ state: 'attached' })
  await page.locator('.cg-cursor-ring').waitFor({ state: 'attached' })
  assert.equal(await page.locator('body').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(17, 17, 17)')
  assert.match(await page.locator('h1').evaluate(el => getComputedStyle(el).fontFamily), /KaiTi/)
  await page.locator('#token').fill(tokens['agent-d11'])
  await page.locator('#connect').click()
  await page.locator('#identity').filter({ hasText: 'agent-d11' }).waitFor()
  // A delayed real response makes pending feedback observable without replacing
  // the endpoint's result; both success and local rejection must clear it.
  await page.route('**/model/options', async route => {
    await new Promise(resolve => setTimeout(resolve, 650))
    await route.continue()
  })
  await page.locator('#modelLoad').click()
  await page.waitForFunction(() => document.querySelector('[data-block="models"]')?.getAttribute('aria-busy') === 'true')
  await page.waitForFunction(() => document.querySelector('[data-block="models"]')?.getAttribute('aria-busy') === 'false')
  await page.unroute('**/model/options')
  await page.locator('#brief').focus()
  await page.waitForTimeout(250)
  assert.notEqual(await page.locator('[data-block="task"]').evaluate(el => getComputedStyle(el, '::before').borderTopColor), 'rgba(0, 0, 0, 0)', 'Focused card has an edge highlight')
  assert.equal(await page.locator('[data-block="task"]').evaluate(el => getComputedStyle(el, '::before').pointerEvents), 'none')
  await page.locator('#token').hover()
  await page.waitForFunction(() => !document.documentElement.classList.contains('cg-cursor-enabled'))
  assert.equal(await page.locator('#token').evaluate(el => getComputedStyle(el).cursor), 'text')
  await page.locator('#connect').hover()
  await page.waitForFunction(() => document.querySelector('.cg-cursor-ring')?.getAttribute('data-morph') === 'true')
  await page.setViewportSize({ width: 1440, height: 1100 })
  const navigation = await page.locator('[data-area]').evaluateAll(elements => elements.map(el => { const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width } }))
  const contentRight = await page.locator('#panels').evaluate(el => el.getBoundingClientRect().right)
  assert(navigation.every((item, index) => item.x > contentRight && (index === 0 || item.y > navigation[index - 1].y)), 'Six entries stack vertically at the right')
  await page.mouse.move(0, 0)
  await page.screenshot({ path: path.join(output, 'workbench-desktop.png'), fullPage: true })
  for (let step = 0; step < 6; step++) {
    await page.setViewportSize({ width: 1440, height: 1100 })
    await page.locator(`[data-area="${step}"]`).click()
    // Let the portal commit its new animation before observing completion.
    await page.waitForTimeout(150)
    await page.waitForFunction(() => {
      const ghosts = [...document.querySelectorAll('.workspace:not([hidden]) .cg-ghost')]
      return ghosts.length > 0 && ghosts.every(el => el.getAttribute('data-phase') === 'complete')
    })
    const positions = await page.locator(`#area${step} > .work-block`).evaluateAll(elements => elements.map(el => el.getBoundingClientRect().x))
    assert(Math.max(...positions) - Math.min(...positions) > 50, `Panel ${step} has multiple card columns`)
    await page.mouse.move(0, 0)
    await page.waitForTimeout(500)
    await page.screenshot({ path: path.join(output, `workbench-layout-${step}.png`), fullPage: true })
    for (const width of [360, 390]) {
      await page.setViewportSize({ width, height: 844 })
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `Workbench step ${step} must fit ${width}px`)
    }
  }
  await page.locator('[data-area="0"]').click()
  await page.mouse.move(0, 0)
  await page.screenshot({ path: path.join(output, 'workbench-mobile.png'), fullPage: true })
  await page.locator('[data-area="1"]').click()
  const evidence = page.frameLocator('#evidenceFrame')
  assert.equal(await evidence.locator('body').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(17, 17, 17)')
  await page.setViewportSize({ width: 360, height: 844 })
  assert.equal(await evidence.locator('html').evaluate(el => el.scrollWidth <= innerWidth), true, 'Embedded evidence must fit narrow phones')
  await evidence.locator('.cg-cursor-ring').waitFor({ state: 'attached' })
  await evidence.locator('#login').hover()
  await page.waitForFunction(() => !document.documentElement.classList.contains('cg-cursor-enabled'))
  assert.equal(await evidence.locator('html').evaluate(el => el.classList.contains('cg-cursor-enabled')), true, 'Only iframe cursor active inside evidence')
  await page.locator('[data-area="0"]').hover()
  await page.locator('.cg-cursor-ring').waitFor({ state: 'attached' })
  await page.waitForFunction(() => document.documentElement.classList.contains('cg-cursor-enabled'))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.waitForFunction(() => !document.querySelector('.workbench-shell .cg-ghost'))
  assert.match(await page.locator('h1').innerText(), /多主体实验工作台/)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto(url + '/intake')
  await page.locator('#login').waitFor()
  assert.deepEqual(errors, [])
  const traversal = await page.request.get(url + '/welcome/assets/%2e%2e/%2e%2e/server.py')
  assert.equal(traversal.status(), 404)
  const secret = await page.request.get(url + '/.env.local')
  assert.equal(secret.status(), 404)
  const touchContext = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const touchPage = await touchContext.newPage()
  await touchPage.goto(url)
  await touchPage.getByRole('button', { name: '第一次使用？' }).tap()
  assert.equal(await touchPage.locator('.cg-cursor-layer').count(), 0, 'Touch device keeps native pointer behavior')
  await touchContext.close()
  console.log('PASS: right sidebar, six bento panels, ghost headings/reduced motion, pending/hover/focus feedback, mobile layouts, cursor/iframe handoff, navigation and static isolation; no browser errors.')
} finally {
  if (browser) await browser.close()
  server.kill()
  if (server.exitCode === null) await new Promise(resolve => server.once('exit', resolve))
  // Only remove the exact database files created in our own temporary directory.
  for (const suffix of ['', '-wal', '-shm', '-journal']) rmSync(database + suffix, { force: true })
  rmdirSync(temp)
}

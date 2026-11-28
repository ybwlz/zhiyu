// 一次性截图脚本：登录 + 应用内关键页
import puppeteer from 'puppeteer-core'
import path from 'node:path'
import fs from 'node:fs'

const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
const OUT = path.resolve('public/shots')
const BASE = 'http://127.0.0.1:5173'
fs.mkdirSync(OUT, { recursive: true })

const browser = await puppeteer.launch({
  executablePath: EDGE,
  headless: 'new',
  args: ['--no-sandbox', '--disable-gpu', '--window-size=1440,900'],
  defaultViewport: { width: 1440, height: 900 },
})
const page = await browser.newPage()
page.setDefaultTimeout(20000)

const shot = async (name) => {
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false })
  console.log('shot', name)
}

// 登录
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle2' })
await shot('login-before')

// 切到密码登录
const pwdTab = await page.$$('button, .el-tabs__item, [role="tab"]')
for (const el of pwdTab) {
  const t = await page.evaluate((e) => e.textContent || '', el)
  if (t.includes('密码')) { await el.click(); break }
}
await new Promise((r) => setTimeout(r, 400))

const inputs = await page.$$('input')
console.log('inputs', inputs.length)
// 账号 / 密码
if (inputs[0]) await inputs[0].click({ clickCount: 3 })
if (inputs[0]) await inputs[0].type('505340458', { delay: 20 })
if (inputs[1]) await inputs[1].type('ybwlz0426', { delay: 20 })

// 勾选条款（若有）
const checks = await page.$$('input[type=checkbox]')
for (const c of checks) {
  try { if (!(await page.evaluate((e) => e.checked, c))) await c.click() } catch {}
}

await shot('login-filled')

// 点登录按钮
const btns = await page.$$('button')
for (const b of btns) {
  const t = await page.evaluate((e) => (e.textContent || '').trim(), b)
  if (t === '登录' || t.includes('登 录') || t === '登 录') {
    await b.click()
    console.log('clicked login', t)
    break
  }
}
await new Promise((r) => setTimeout(r, 2500))
console.log('url after login', page.url())
await shot('after-login')

const pages = [
  ['learn', '/zhiyu/learn'],
  ['notes', '/zhiyu/notes'],
  ['docs', '/zhiyu/docs'],
  ['edit', '/zhiyu/edit'],
  ['ai', '/zhiyu/ai'],
  ['profile', null], // 稍后用当前用户
]
for (const [name, url] of pages) {
  if (!url) continue
  try {
    await page.goto(BASE + url, { waitUntil: 'networkidle2', timeout: 25000 })
    await new Promise((r) => setTimeout(r, 800))
    await shot(name)
  } catch (e) {
    console.log('fail', name, e.message)
  }
}

await browser.close()
console.log('done')

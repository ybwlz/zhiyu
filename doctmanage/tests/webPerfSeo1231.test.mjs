import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync, readdirSync, statSync } from 'node:fs'

// 网页首屏性能守卫（2026-12-31）：
// ① MathJax tex-svg.js 2.1MB 不许在 index.html 急载（官网/下载/广场
//    根本不用公式）；阅读/编辑页经 ensureMathJax 按需补载根路径脚本。
// ② 英文词典 548KB 源码不许静态进首屏入口 chunk：中文用户白下载；
//    改动态 import，英文模式 init/切换时加载、就绪后响应式重渲染。
// ③ 若本地有 dist 产物，入口主 chunk 须 < 300KB（防词典/大包回潮）。

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')

test('index.html 不急载 MathJax，配置保留、按需补载走根路径', () => {
  const html = read('../index.html')
  assert.ok(!/<script[^>]+src="[^"]*tex-svg\.js"/.test(html),
    'index.html 不许再急载 tex-svg.js（2.1MB，每页都下）')
  assert.ok(html.includes('window.MathJax'), 'MathJax 配置预置保留')
  const mj = read('../src/utils/mathjax-render.js')
  assert.ok(mj.includes("'/mathjax/tex-svg.js'"), '按需补载走根路径')
  assert.ok(mj.includes('ensureMathJax'), 'ensureMathJax 按需加载保留')
})

test('i18n 入口不静态 import 英文词典，动态加载', () => {
  const src = read('../src/i18n/index.js')
  assert.ok(!/^import .* from '\.\/en-/m.test(src),
    'i18n/index.js 不许静态 import en-* 词典（会进首屏入口）')
  assert.ok(src.includes("import('./en-all.js')"), '英文词典走动态 import')
})

const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
Object.defineProperty(globalThis, 'navigator', { value: { language: 'zh-CN' }, configurable: true })
const i18n = await import('../src/i18n/index.js')
globalThis.document = { documentElement: { lang: '' } }

test('英文词典按需加载后 t() 与 EN 齐全，中文模式不依赖词典', async () => {
  i18n.setLanguage('zh')
  assert.equal(i18n.t('设置'), '设置')
  i18n.setLanguage('en')
  await i18n.whenEnReady()
  assert.equal(i18n.t('设置'), 'Settings')
  assert.ok(Object.keys(i18n.EN).length > 1000, 'EN 词典应全量加载')
  assert.equal(i18n.i18nState.enReady, true)
  i18n.setLanguage('zh')
  assert.equal(i18n.t('设置'), '设置')
})

test('dist 入口主 chunk < 300KB（有产物时）', () => {
  const assets = new URL('../dist/assets/', import.meta.url)
  if (!existsSync(assets)) return // 未构建环境跳过，源码守卫已覆盖回潮路径
  const entries = readdirSync(assets).filter((f) => /^index-.*\.js$/.test(f))
  assert.ok(entries.length >= 1, '应有入口 chunk')
  for (const f of entries) {
    const size = statSync(new URL(f, assets)).size
    assert.ok(size < 300 * 1024, `入口 chunk ${f} ${size}B 超 300KB 上限`)
  }
})

test('DEPLOY.md 写明缓存头与真 404 的 nginx 片段（服务器配置不擅改）', () => {
  const doc = read('../../DEPLOY.md')
  assert.ok(doc.includes('immutable'), 'DEPLOY.md 应写明 /assets/ immutable 缓存片段')
  assert.ok(doc.includes('no-cache'), 'DEPLOY.md 应写明 HTML no-cache 片段')
  assert.ok(doc.includes('error_page 404'), 'DEPLOY.md 应写明真 404 片段')
})

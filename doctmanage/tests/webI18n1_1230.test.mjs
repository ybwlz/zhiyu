import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// 网页语言中英全翻译第一刀：翻译层 + 外壳/高频页覆盖
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
Object.defineProperty(globalThis, 'navigator', { value: { language: 'en-US' }, configurable: true })
const i18n = await import('../src/i18n/index.js')
await i18n.whenEnReady() // 词典动态加载（2026-12-31），断言英文前先等就绪
globalThis.document = { documentElement: { lang: '' } }
const { t, setLanguage, resolveLocale, i18nState, EN } = i18n

test('跟随系统：浏览器英文→en，中文→zh；显式选择优先', () => {
  assert.equal(resolveLocale('system', 'en-US'), 'en')
  assert.equal(resolveLocale('system', 'zh-CN'), 'zh')
  assert.equal(resolveLocale('zh', 'en-US'), 'zh')
  assert.equal(resolveLocale('en', 'zh-CN'), 'en')
  assert.equal(resolveLocale('xx', 'en-US'), 'en') // 非法回跟随系统
})

test('切英文关键文案变英文，切回中文恢复，即时生效不刷新', () => {
  setLanguage('zh')
  assert.equal(t('设置'), '设置')
  setLanguage('en')
  assert.equal(i18nState.locale, 'en')
  assert.equal(t('设置'), 'Settings')
  assert.equal(t('主页'), 'Home')
  assert.equal(t('广场'), 'Square')
  assert.equal(t('书房'), 'Library')
  assert.equal(t('消息'), 'Messages')
  assert.equal(t('登录'), 'Log in')
  assert.equal(document.documentElement.lang, 'en')
  assert.equal(store.get('zhiyu_language'), 'en')
  setLanguage('zh')
  assert.equal(t('设置'), '设置')
  assert.equal(document.documentElement.lang, 'zh-CN')
})

test('缺译回退中文原文，不露 key', () => {
  setLanguage('en')
  assert.equal(t('这条文案还没有翻译xyz'), '这条文案还没有翻译xyz')
  setLanguage('zh')
})

test('带参数文案插值，中英都行', () => {
  setLanguage('en')
  assert.equal(t('共 {n} 篇', { n: 3 }), '3 notes in total')
  setLanguage('zh')
  assert.equal(t('共 {n} 篇', { n: 3 }), '共 3 篇')
})

test('英文词典不含中文残留（知屿专名除外）', () => {
  for (const [zh, en] of Object.entries(EN)) {
    const stripped = en.replace(/知屿|中文|注销/g, '') // 专名/语言自称/注销确认词保留 // 专名与语言自称保留
    assert.ok(!/[一-鿿]/.test(stripped), `词典英文含中文: ${zh} -> ${en}`)
  }
})

test('设置页旧「英文未上线」提示已删除，语言选项不再说上线后生效', () => {
  const settings = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')
  const webSettings = readFileSync(new URL('../src/utils/webSettings.js', import.meta.url), 'utf8')
  assert.ok(!settings.includes('英文界面上线后'), 'Settings 仍有未上线提示')
  assert.ok(!webSettings.includes('英文界面上线后'), 'webSettings 仍有未上线提示')
  assert.ok(!webSettings.includes('现在页面仍是中文'))
})

test('外壳与高频页模板已接翻译层（$t）', () => {
  const files = [
    '../src/shells/app/AppShell.vue', '../src/shells/mobile/MobileHeader.vue',
    '../src/shells/mobile/MobileTabBar.vue', '../src/components/NavBar.vue',
    '../src/views/Learn.vue', '../src/views/NotesSquare.vue', '../src/views/Docs.vue',
    '../src/views/Messages.vue', '../src/views/Settings.vue', '../src/views/Login.vue',
    '../src/views/Home.vue', '../src/views/Download.vue', '../src/views/Admin.vue',
  ]
  for (const f of files) {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    assert.ok(src.includes('$t(') || src.includes("from '@/i18n"), `${f} 未接翻译层`)
  }
  const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8')
  assert.ok(main.includes('initI18n'), 'main.js 未初始化语言')
})

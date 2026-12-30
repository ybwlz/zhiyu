import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'

// 网页英文第四刀·收尾：管理员/官网子页/备份/MCP/帮助/导入/404/条款界面
// + 服务端下发文案前端词典映射（商城/宠物/性格/AI模型/成就/等级）
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
Object.defineProperty(globalThis, 'navigator', { value: { language: 'en-US' }, configurable: true })
const { t, setLanguage, EN, whenEnReady} = await import('../src/i18n/index.js')
await whenEnReady() // 词典动态加载（2026-12-31），断言英文前先等就绪
globalThis.document = { documentElement: { lang: '' } }

const unesc = (s) => s.replace(/\\\\/g, '\x00').replace(/\\'/g, "'").replace(/\\"/g, '"').replace(/\\n/g, '\n').replace(/\x00/g, '\\')
const NAMES = [
  'AdminPanel', 'Features', 'Guide', 'Contact', 'Changelog', 'LegalPage',
  'BackupRestore', 'McpManage', 'HelpFeedback', 'StudyImport', 'StudyBatch',
  'NotFound',
]
const TARGETS = NAMES.map((n) => `../src/views/${n}.vue`)
const UTILS = ['webBackupRestore', 'webMcpConfirm'].map((n) => `../src/utils/${n}.js`)

test('第四刀目标文件都接了翻译层', () => {
  for (const f of [...TARGETS, ...UTILS]) {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    assert.ok(src.includes('$t(') || src.includes('i18n/index.js'),
      `${f} 未接翻译层`)
  }
})

test('目标文件里 $t/t 的中文 key 词典零缺译', () => {
  const missing = []
  for (const f of [...TARGETS, ...UTILS]) {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    for (const m of src.matchAll(/(?:\$t|\bt|\btr)\(\s*'((?:[^'\\]|\\.)*)'/g)) {
      const key = unesc(m[1])
      if (/[一-鿿]/.test(key) && !(key in EN)) missing.push(`${f}: ${key}`)
    }
    for (const m of src.matchAll(/(?:\$t|\bt|\btr)\(\s*"((?:[^"\\]|\\.)*)"/g)) {
      const key = unesc(m[1])
      if (/[一-鿿]/.test(key) && !(key in EN)) missing.push(`${f}: ${key}`)
    }
  }
  assert.deepEqual(missing, [], `缺译 ${missing.length} 条:\n` + missing.slice(0, 40).join('\n'))
})

test('词典分片之间无冲突（同 key 不同译文）', async () => {
  const dir = new URL('../src/i18n/', import.meta.url)
  const seen = new Map()
  const conflicts = []
  for (const name of readdirSync(dir).filter((n) => /^en-.*\.js$/.test(n)).sort()) {
    const dict = (await import(new URL(name, dir))).default
    for (const [k, v] of Object.entries(dict)) {
      if (seen.has(k) && seen.get(k) !== v) conflicts.push(`${k}: ${seen.get(k)} vs ${v} (${name})`)
      seen.set(k, v)
    }
  }
  assert.deepEqual(conflicts, [])
})

test('英文词典不含中文残留（专名/语言自称/注销确认词除外）', () => {
  for (const [zh, en] of Object.entries(EN)) {
    const stripped = String(en).replace(/知屿|中文|注销/g, '')
    assert.ok(!/[一-鿿]/.test(stripped), `词典英文含中文: ${zh} -> ${en}`)
  }
})

test('目标页模板无未译中文残留（值型比较/option value/动态 $t 除外）', () => {
  const bad = []
  for (const f of TARGETS) {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    const tpl = (src.match(/<template>([\s\S]*?)<\/template>\s*<script/) || [, ''])[1]
    let s = tpl.replace(/<!--[\s\S]*?-->/g, '')
    s = s.replace(/\$t\(\s*'(?:[^'\\]|\\.)*'/g, '$t(').replace(/\$t\(\s*"(?:[^"\\]|\\.)*"/g, '$t(')
    s = s.replace(/(?:===|!==|==|!=)\s*'(?:[^'\\]|\\.)*'/g, "===''")
    s = s.replace(/\.includes\(\s*'(?:[^'\\]|\\.)*'/g, '.includes(')
    s = s.replace(/\bvalue="[^"]*"/g, 'value=""')
    for (const line of s.split('\n')) {
      if (/[一-鿿]/.test(line)) bad.push(`${f}: ${line.trim().slice(0, 120)}`)
    }
  }
  assert.deepEqual(bad, [], `模板中文残留 ${bad.length} 行:\n` + bad.slice(0, 40).join('\n'))
})

test('关键文案切英文（管理员/官网子页/备份/MCP/帮助/导入/404）', () => {
  setLanguage('en')
  for (const zh of ['管理员', '功能', '使用指南', '联系我们', '更新日志',
    '备份与恢复', '帮助与反馈', '页面不存在']) {
    assert.ok(zh in EN, `词典缺: ${zh}`)
    assert.ok(!/[一-鿿]/.test(t(zh).replace(/知屿/g, '')), `${zh} 未译: ${t(zh)}`)
  }
  setLanguage('zh')
  assert.equal(t('更新日志'), '更新日志')
})

test('服务端下发文案词典映射（宠物种类/心情/性格/成就/等级/AI能力）', () => {
  setLanguage('en')
  // 宠物种类与默认名、心情、性格预设（backend/routes/pet_routes.py 目录）
  for (const zh of ['像素猫', '像素苔藓', '卡通苔藓', '小墨滴', '小书页', '小夜灯',
    '饿', '想你', '困', '开心', '平静',
    '活泼', '安静', '傲娇', '软萌', '沉稳', '话多']) {
    assert.ok(zh in EN, `服务端文案词典缺: ${zh}`)
  }
  // 成就名与单位（backend/achievements.py）
  for (const zh of ['坚持学习', '博览群书', '笔耕不辍', '收藏家', '专注达人',
    '天', '篇', '分钟']) {
    assert.ok(zh in EN, `成就词典缺: ${zh}`)
  }
  setLanguage('zh')
})

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'

// 网页英文第三刀：学习（题库/闪卡/复习/专注/计划/掌握度）与余下高频页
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
  'Questions', 'Flashcards', 'Review', 'Focus', 'Plans', 'Mastery',
  'TaskCenter', 'DraftBox', 'RecycleBin', 'Notifications',
  'Series', 'SeriesEdit', 'Friends', 'Follows', 'FriendRemark',
  'MeFavorites', 'MeStats', 'Achievements', 'Activity', 'Rankings', 'TagManage',
]
const TARGETS = NAMES.map((n) => `../src/views/${n}.vue`)
const UTILS = ['webSync3', 'humanError', 'webSeriesAuthor', 'webExportSeries', 'webImportTasks', 'webExamHistory', 'webMcpScope']
  .map((n) => `../src/utils/${n}.js`)

test('第三刀目标文件都接了翻译层', () => {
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
    const stripped = en.replace(/知屿|中文|注销/g, '')
    assert.ok(!/[一-鿿]/.test(stripped), `词典英文含中文: ${zh} -> ${en}`)
  }
})

test('目标页模板无未译中文残留（值型比较/option value 除外）', () => {
  const bad = []
  for (const f of TARGETS) {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    const tpl = (src.match(/<template>([\s\S]*?)<\/template>\s*<script/) || [, ''])[1]
    let s = tpl.replace(/<!--[\s\S]*?-->/g, '')
    // 已译调用
    s = s.replace(/\$t\(\s*'(?:[^'\\]|\\.)*'/g, '$t(').replace(/\$t\(\s*"(?:[^"\\]|\\.)*"/g, '$t(')
    // 值型：比较、includes、option 静态 value、:value 字面量
    s = s.replace(/(?:===|!==|==|!=)\s*'(?:[^'\\]|\\.)*'/g, "===''")
    s = s.replace(/\.includes\(\s*'(?:[^'\\]|\\.)*'/g, '.includes(')
    s = s.replace(/\bvalue="[^"]*"/g, 'value=""')
    for (const line of s.split('\n')) {
      if (/[一-鿿]/.test(line)) bad.push(`${f}: ${line.trim().slice(0, 120)}`)
    }
  }
  assert.deepEqual(bad, [], `模板中文残留 ${bad.length} 行:\n` + bad.slice(0, 40).join('\n'))
})

test('关键文案切英文（学习/任务/草稿/回收站/通知/合集/好友/成就/动态/排行/标签）', () => {
  setLanguage('en')
  const cases = {
    '题库': 'Question bank', '闪卡': 'Flashcards', '复习': 'Review',
    '专注': 'Focus', '计划': 'Plans', '掌握度': 'Mastery',
    '任务中心': 'Task center', '草稿箱': 'Drafts', '回收站': 'Recycle bin',
    '通知': 'Notifications', '合集': 'Series', '好友': 'Friends',
    '成就': 'Achievements', '动态': 'Activity', '排行榜': 'Rankings',
    '标签管理': 'Manage tags',
  }
  for (const [zh, en] of Object.entries(cases)) assert.equal(t(zh), en, zh)
  setLanguage('zh')
  assert.equal(t('题库'), '题库')
})

test('工具文案随语言切换（专注时长/任务状态/错误人话）', async () => {
  const sync3 = await import('../src/utils/webSync3.js')
  const { humanError } = await import('../src/utils/humanError.js')
  setLanguage('en')
  assert.equal(sync3.fmtMinutes(90), '1 h 30 min')
  assert.equal(sync3.taskStatusLabel('running'), 'In progress')
  assert.equal(humanError({ response: { data: { error: 'not_found' } } }, 'x'),
    'Not found — it may have been deleted or already handled')
  setLanguage('zh')
  assert.equal(sync3.fmtMinutes(90), '1 小时 30 分')
  assert.equal(sync3.taskStatusLabel('running'), '进行中')
})

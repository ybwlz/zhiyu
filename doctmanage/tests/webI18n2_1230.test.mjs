import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'

// 网页英文第二刀：阅读器/编辑器/个人主页/商城/宠物/AI 页与工具文案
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
const TARGETS = [
  '../src/views/NoteReader.vue', '../src/views/EditNote.vue',
  '../src/views/Profile.vue', '../src/views/EditProfile.vue',
  '../src/views/Mall.vue', '../src/views/Pet.vue',
  '../src/views/AiPage.vue', '../src/views/AiMemory.vue', '../src/views/AiSettings.vue',
  '../src/components/AIAssistant.vue',
  '../src/utils/profileEdit.js', '../src/utils/webVoice.js',
  '../src/utils/searchPaging.js', '../src/utils/webSync2.js',
  '../src/utils/netState.js', '../src/utils/webPipeline.js',
  '../src/utils/webGroupSearch.js', '../src/utils/webPet.js',
  '../src/utils/webSync4.js', '../src/utils/attachmentPreview.js',
]

test('第二刀目标文件都接了翻译层', () => {
  for (const f of TARGETS) {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    assert.ok(src.includes('$t(') || src.includes("from '@/i18n") || src.includes("from '../i18n"),
      `${f} 未接翻译层`)
  }
})

test('目标文件里 $t/t 的中文 key 词典零缺译', () => {
  const missing = []
  for (const f of TARGETS) {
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

test('关键文案切英文（阅读/编辑/主页/商城/宠物/AI/工具）', () => {
  setLanguage('en')
  const cases = {
    '评论': 'Comments', '点赞': 'Likes', '收藏': 'Favorites',
    '编辑资料': 'Edit profile', '商城': 'Shop', '宠物': 'Pet',
    'AI 记忆': 'AI memory', 'AI 设置': 'AI settings',
    '昵称不能为空': 'Nickname cannot be empty',
    '先输入要找的词': 'Enter a word to search for first',
    '单选': 'Single choice', '幼年': 'Young',
    '服务器开小差了，稍后再试': 'The server hit a snag — try again later',
  }
  for (const [zh, en] of Object.entries(cases)) assert.equal(t(zh), en, zh)
  setLanguage('zh')
  assert.equal(t('评论'), '评论')
})

test('工具文案随语言切换（语音/搜索分页/群摘要/流水线）', async () => {
  const voice = await import('../src/utils/webVoice.js')
  const paging = await import('../src/utils/searchPaging.js')
  const group = await import('../src/utils/webGroupSearch.js')
  const pipe = await import('../src/utils/webPipeline.js')
  const sync2 = await import('../src/utils/webSync2.js')
  setLanguage('en')
  assert.equal(voice.voicePreview(8), '[Voice] 8s')
  assert.equal(paging.searchMoreLabel(30, 10), 'Load more notes (10 of 30 shown)')
  assert.equal(group.groupMsgSummary(null), '(Empty message)')
  assert.equal(group.searchKeywordError(''), 'Enter a word to search for first')
  assert.equal(pipe.aiTaskTitle('pipeline', 'questions', ''), 'Generate questions')
  assert.equal(sync2.qtypeLabel('single'), 'Single choice')
  assert.equal(sync2.petStageLabel(1), 'Young')
  setLanguage('zh')
  assert.equal(voice.voicePreview(8), '[语音] 8秒')
  assert.equal(paging.searchMoreLabel(30, 10), '加载更多笔记（共 30 篇，已显示 10 篇）')
  assert.equal(group.groupMsgSummary(null), '（空消息）')
  assert.equal(sync2.qtypeLabel('single'), '单选')
})

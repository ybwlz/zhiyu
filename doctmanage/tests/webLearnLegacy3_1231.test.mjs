// 网页学习遗留第三刀前端守卫（2026-12-31）：
// ①闪卡草稿原文依据没核到时明说，不拿编造句冒充原文。
// ③阅览室 AI 追加/改稿事件有监听者接通；动作按钮不发假成功 toast。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const fc = read('src/views/Flashcards.vue')
const docs = read('src/views/Docs.vue')
const ai = read('src/components/AIAssistant.vue')
const reader = read('src/views/NoteReader.vue')

t('闪卡草稿：原文依据没核到时明说', () => {
  assert(fc.includes('没核到原文') || fc.includes('未核到原文'), '闪卡草稿应明说没核到原文句子')
  assert(fc.includes('source_quote_verified'), '应认后端核验标记')
})

t('阅览室：AI 追加/改稿/刷新事件都有监听者', () => {
  for (const ev of ['zhiyu:ai-insert', 'zhiyu:ai-local-edit', 'zhiyu:ai-goto-edit', 'zhiyu:ai-goto-current-edit', 'zhiyu:ai-changed'])
    assert(docs.includes(`'${ev}'`) && docs.includes('addEventListener'), `Docs 应监听 ${ev}`)
})

t('阅览室：追加/改稿作用于正在读的书并走编辑页确认，没书如实报', () => {
  assert(docs.includes('currentRead'), '应以正在读的书为目标')
  assert(docs.includes('zhiyu_draft_'), '应写本地草稿走 diff 确认，不直接改正式笔记')
  assert(/请先打开一篇笔记|先打开一篇/.test(docs), '没打开的笔记时要如实报，不假装成功')
})

t('AI 动作按钮：不发无条件假成功 toast', () => {
  assert(!ai.includes("toast.success(tr('已插入到当前笔记末尾，请检查修改'))"), '插入按钮不许先报成功（监听者才知道成没成）')
  assert(!ai.includes("toast.success(tr('评论草稿已填入评论框，可修改后发表'))"), '评论按钮不许先报成功')
  assert(!ai.includes('zhiyu:ai-preview-doc'), '无监听者的死事件 apply-doc 应去掉')
})

t('阅读页：插入如实说明去编辑页确认', () => {
  const seg = reader.slice(reader.indexOf('const onAiInsert'), reader.indexOf('const onAiGotoCurrentEdit'))
  assert(/toast\.\w+\(tr\('[^']*编辑页/.test(seg), '阅读页插入应明说去编辑页确认，不假装已插入')
})

console.log(pass + ' passed')

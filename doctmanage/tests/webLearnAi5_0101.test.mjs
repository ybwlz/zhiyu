// 网页学习/AI 五走前端守卫（2027-01-01）：
// ①AI 欢迎语渲染时现算，英文词典后到/切语言不冻中文。
// ②AI 建议卡走服务端双语字段 serverText。
// ③题库问 AI 暂存按账号隔离，换号不恢复上一个人的练习/草稿。
// ④考试记录摘要带整卷得分（有总分时）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ai = read('src/components/AIAssistant.vue')
const q = read('src/views/Questions.vue')
const hist = read('src/utils/webExamHistory.js')

t('AI 欢迎语：标记 welcome 且渲染现算', () => {
  assert(ai.includes('welcome: true'), '欢迎消息应带 welcome 标记')
  assert(/m\.welcome \? welcomeText/.test(ai), '渲染应现算欢迎语，不用冻住的 content')
})

t('AI 建议卡：走 serverText 双语字段', () => {
  assert(ai.includes("serverText(c, 'action')"), '建议卡标签应走双语字段')
  assert(ai.includes("serverText(c, 'prompt')"), '建议卡提问应走双语字段')
})

t('题库暂存：按账号隔离', () => {
  assert(q.includes('stashOwner'), '暂存应带账号标识')
  assert(/st\.owner !== stashOwner\(\)/.test(q), '恢复时账号不一致不许恢复')
})

t('考试记录摘要：带整卷得分', () => {
  assert(hist.includes('total_score'), '摘要应认整卷总分')
  assert(hist.includes('得分'), '摘要应明说得分')
})

console.log(pass + ' passed')

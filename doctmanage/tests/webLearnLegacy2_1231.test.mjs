// 网页学习遗留第二刀前端守卫（2026-12-31）：
// ①复习超 20 条做完一批不报完成、续下一批；真总数口径展示。
// ②点问 AI 这道题返回后整轮练习/未入库草稿不丢（暂存恢复）。
// ③草稿原文依据核验不过时明说，不拿编造句冒充原文。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const rv = read('src/views/Review.vue')
const qs = read('src/views/Questions.vue')

t('复习：真总数+剩余口径，做完一批续拉下一批不报完成', () => {
  assert(rv.includes('remaining'), '应有剩余（含未拉批次）口径')
  assert(/queue\.value\.length === 0|!queue\.value\.length/.test(rv), '队列空时应判断是否还有下一批')
  assert(rv.includes('loadMoreDue') || rv.includes('loadDueBatch'), '应有续拉下一批逻辑')
  assert(!rv.includes("total.value = r.data.total || 0\n  } catch"), 'total 不再只是本批条数')
})

t('复习：完成态只在真没到期时出现', () => {
  assert(/stats\.due|remaining\.value|hasMoreDue/.test(rv), '完成态应看真剩余/stats.due')
})

t('问AI：离开前暂存整轮练习与未入库草稿，回来恢复', () => {
  assert(qs.includes('sessionStorage'), '应暂存到 sessionStorage')
  assert(qs.includes('stashQuestionsState') || qs.includes('saveAskAiStash'), 'askAi 前应暂存')
  assert(qs.includes('restoreQuestionsState') || qs.includes('restoreAskAiStash'), '挂载时应恢复暂存')
  for (const k of ['queue', 'idx', 'answers', 'drafts', 'draftIdx', 'draftPicked'])
    assert(qs.includes(k), '暂存应含 ' + k)
  const ask = qs.slice(qs.indexOf('function askAi'))
  assert(ask.indexOf('stash') >= 0 && ask.indexOf('stash') < ask.indexOf('router.push'), '暂存须在跳转 AI 之前')
})

t('草稿：原文依据没核到时明说', () => {
  assert(qs.includes('没核到原文') || qs.includes('没有核到原文') || qs.includes('未核到原文'), '草稿应明说没核到原文句子')
})

console.log(pass + ' passed')

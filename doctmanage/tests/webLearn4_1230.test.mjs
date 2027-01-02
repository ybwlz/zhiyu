// 2026-12-30 网页学习题库三走（learn4）+ downloads 同步 build95
// 核真发现：①仓内 downloads 副本停在 build94，部署会把线上 95 盖回；
// ②错题「重做」不进 URL 且冲掉本轮练习队列/作答，重做完只能随机再抽；
// ③主观题看参考答案自评时写好的答案文本不提交，作答记录里是空的；
// ④草稿/闪卡部分入库失败后已入库的还留在草稿里可再勾，会重复入库；
// ⑤就题问 AI 从草稿/考试记录问时，会串上当前练习题的答案/解析；
// ⑥闪卡切 tab 回今日复习重置已复习数，复习完切走再回来误报没卡；
// 搜索空态看输入框现值不看已提交的搜索词，改字不搜就谎报；
// ⑦按笔记出题已选笔记被搜索过滤藏起来时没法取消；
// ⑧评分标准粘贴框跨题保留，可能把上一题的标准传到下一题。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const readRoot = p => fs.readFileSync(new URL('../../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const q = read('src/views/Questions.vue')
const cards = read('src/views/Flashcards.vue')
const sync2 = read('src/utils/webSync2.js')

// 版本号不钉死（发版即假红）：断言 downloads/package.json/更新日志四处一致
t('downloads 副本与 package.json/更新日志版本一致', () => {
  const v = JSON.parse(readRoot('downloads/version.json'))
  const c = JSON.parse(readRoot('downloads/checksums.json'))
  const n = v.build.android
  assert.ok(Number.isInteger(n) && n > 0, 'build.android 异常')
  assert.ok(Number.isInteger(v.build.windows) && v.build.windows > 0, 'build.windows 异常')
  assert.strictEqual(v.apk_url, `https://www.zhiyur.cn/downloads/zhiyu-flutter-v${n}.apk`)
  assert.strictEqual(c[`zhiyu-flutter-v${n}.apk`].sha256, v.sha256)
  assert.strictEqual(c[`zhiyu-flutter-v${n}.apk`].size, v.size)
  assert(v.notes[0].includes(`build ${n}`) && v.notes[0].includes(v.version), '最新日志不是当前 build')
  assert.strictEqual(JSON.parse(read('package.json')).version, v.version, 'package.json 版本未同步')
  const cl = read('src/views/Changelog.vue')
  assert(cl.includes(`version: '${v.version}'`), '更新日志页无当前版本')
  assert.strictEqual(cl.match(/version: '([\d.]+)'/)[1], v.version, '更新日志最新条不是当前版本')
})

t('错题重做进 URL、不冲掉本轮练习、重做完能回错题本', () => {
  assert(/redoWrong[\s\S]{0,600}savedPractice/.test(q), '重做未保存本轮练习队列/作答')
  assert(/redoWrong[\s\S]{0,800}router\.replace/.test(q), '重做未同步 URL tab，刷新就丢')
  assert(q.includes('回到错题本'), '重做完没有回错题本入口')
})

t('主观题自评带上写好的答案文本一起存', () => {
  assert(/selfRated[\s\S]{0,200}given_answer/.test(sync2), 'buildGiven 自评丢弃答案文本')
  assert(/submitEssay[\s\S]{0,160}text/.test(q), 'submitEssay 未传答案文本')
})

t('部分入库失败后已入库草稿标记且不可再勾（题库+闪卡）', () => {
  assert(q.includes('draftSaved'), '题库草稿无已入库标记，会重复入库')
  assert(cards.includes('genSaved'), '闪卡草稿无已入库标记，会重复收进牌组')
})

t('就题问 AI 不串当前练习题的答案/解析', () => {
  assert(/askAi[\s\S]{0,400}q\.id === cur\.value\.id/.test(q),
    'askAi 无条件回退到当前练习题 result，草稿/记录问答会串题')
})

t('闪卡切 tab 回今日复习不重置已复习数', () => {
  assert(cards.includes('dueLoaded'), '切回今日复习无条件重拉并重置 doneCount')
})

t('闪卡搜索空态认已提交的搜索词', () => {
  assert(cards.includes('appliedQuery'), '空态看输入框现值，改字未搜就谎报')
})

t('按笔记出题已选笔记有常驻可取消的标记', () => {
  assert(q.includes('pickedNoteChips') || q.includes('已选笔记'), '已选被搜索藏起后无法取消')
})

t('评分标准粘贴框开新题时清空', () => {
  assert(/openRubric[\s\S]{0,300}rubricPaste\.value = ''/.test(q), '粘贴内容跨题保留')
})

console.log(pass + ' passed')

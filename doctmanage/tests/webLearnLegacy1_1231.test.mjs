// 2026-12-31 网页学习遗留第一刀 + downloads 同步 build99
// ①主观题 AI 判分失败（ai_unavailable）结果区无重试入口；
//   评分标准浮窗确认后不补打分（已交作答悬着）；
//   补打分 200 但没判成（correct=null）也 toast「已打完分」误报。
// ②计划页「去专注」不带 plan_id，专注完成不推进计划。
// ③downloads 仓内副本同步线上 build99/1.17.14，老包恰 v97/v98/v99。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const readRoot = p => fs.readFileSync(new URL('../../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const q = read('src/views/Questions.vue')
const plans = read('src/views/Plans.vue')
const focus = read('src/views/Focus.vue')

// 版本号不钉死（发版即假红）：断言 downloads/package.json/更新日志四处一致、老包恰最新 3 个
t('downloads 副本版本一致（老包恰最新 3 个）', () => {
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
  const builds = Object.keys(c).map(k => k.match(/^zhiyu-flutter-v(\d+)\.apk$/)?.[1]).filter(Boolean).map(Number).sort((a, b) => a - b)
  assert.deepStrictEqual(builds, [n - 2, n - 1, n], 'checksums 安卓包应恰为最新 3 个')
})

t('主观题判分失败有重试入口，失败如实说', () => {
  assert(q.includes("ai_unavailable"), '结果区不认 ai_unavailable 失败态')
  assert(/retryGrade/.test(q), '没有重试打分函数')
  assert(/gradePendingAttempt[\s\S]{0,300}ai-grade/.test(q) && /retryGrade[\s\S]{0,400}gradePendingAttempt/.test(q), '重试没走 attempts ai-grade 补打分')
  assert(q.includes('重新判分'), '结果区没有重新判分按钮文案')
})

t('确认标准后补打分，没判成不误报打完分', () => {
  const body = q.slice(q.indexOf('async function confirmRubricAndGrade'))
  const seg = body.slice(0, body.indexOf('\nconst submitEssay'))
  assert(/gradePendingAttempt/.test(seg), '确认打分没走带判成检查的补打分')
  const gp = q.slice(q.indexOf('async function gradePendingAttempt'))
  assert(/d\.correct === null/.test(gp.slice(0, 900)), '补打分没判成时不检查结果就报成功')
  const only = q.slice(q.indexOf('async function confirmRubricOnly'))
  const onlySeg = only.slice(0, only.indexOf('async function confirmRubricAndGrade'))
  assert(/ai-grade|retryGrade|gradePending/.test(onlySeg),
    '浮窗确认标准后不给已交作答补打分')
})

t('计划去专注带 plan_id，专注页接住并在开始时带上', () => {
  assert(/focus\?plan_id=|query:\s*\{\s*plan_id/.test(plans), '去专注没带 plan_id')
  assert(/route\.query\.plan_id/.test(focus), '专注页不读 plan_id')
  assert(/plan_id:\s*planId/.test(focus), '开始专注没把 plan_id 发给后端')
  assert(focus.includes('完成后推进'), '专注页没明说这次完成会推进哪个计划')
})
console.log(pass + ' passed')

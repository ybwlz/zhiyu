// 2026-12-29 网页管理员第三刀（390+1280+玄黑1280 截图实测）：
// ①填东西还走弹窗：用户行发币/调整权限/通知选人/拒绝原因四处弹窗，
//   与「填东西用页面不用弹窗」口径相悖，改页内完成（小确认/预览除外）。
// ②用户表昵称列被挤成竖排字（长昵称整列竖排撑高行），名字列须截断。
// ③侧栏 18 项在 1000 高装不下，操作日志藏在折叠下；收紧行距全露出。
// ④笔记操作列按钮数不同时删除键位置跳；仪表盘待办为 0 还橙色报警。
// ⑤长反馈正文被截断且无处看全文；筛选「待处理」下回复后条目不消失。
// ⑥批量勾选能勾到自己（辅助管理员批量封禁/删除自己）；未知枚举漏英文
//   （操作日志对象/AI 页面/宠物动作）；更多菜单滚动后与行脱离。
// ⑦生成兑换码/发通知/发币成功后旧筛选把新条目藏住，看着像没成功。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const style = ap.split('<style')[1]

t('填东西不用弹窗：发币/权限/选人/拒绝原因无业务弹窗', () => {
  assert(!ap.includes('coinForModal'), '发币弹窗还在')
  assert(!ap.includes('permModal'), '权限弹窗还在')
  assert(!ap.includes('userPickModal'), '选人弹窗还在')
  assert(!ap.includes('askPrompt') && !ap.includes('promptState'), '输入弹窗还在')
  assert(ap.includes("mod.value = 'coins'"), '发币未跳知屿币页预选')
  assert(ap.includes('permEdit'), '权限未改行内展开')
  assert(ap.includes('选择通知用户（可多选）'), '选人未改页内展开')
  assert(ap.includes('rejectState'), '拒绝原因未改页内填写')
  assert(ap.includes('请填写拒绝原因'), '拒绝原因必填明说丢了')
})
t('名字列截断不竖排', () => {
  assert(/\.ap-table td\.name-cell \{[^}]*text-overflow: ellipsis/.test(style))
  assert(/\.ap-table td\.name-cell \{[^}]*white-space: nowrap/.test(style))
  assert((ap.match(/class="name-cell"/g) || []).length >= 6, '名字列未普遍加截断')
})
t('侧栏收紧且当前项 aria-current', () => {
  assert(ap.includes(':aria-current="mod === m.id'))
  assert(/\.ap-nav-item \{[^}]*padding: 7px 10px/.test(style))
})
t('操作列右对齐、手机端左对齐', () => {
  assert(/\.ops \{[^}]*justify-content: flex-end/.test(style))
  const mobile = style.split('@media (max-width: 900px)')[1]
  assert(/td\.ops \{[^}]*justify-content: flex-start/.test(mobile))
})
t('仪表盘待办为 0 不橙色报警', () => {
  assert((ap.match(/has-warn/g) || []).length >= 5)
  assert(/\.stat-card\.warn\.has-warn b/.test(style))
  assert(!/^\.stat-card\.warn b/m.test(style))
})
t('长反馈可展开看全文，回复后筛选列表重查', () => {
  assert(ap.includes('fbExpand'))
  assert(ap.includes('展开全文'))
  const seg = ap.split('async function replyFeedback')[1].split('async function loadCrashLog')[0]
  assert(seg.includes("fbStatus.value && fbStatus.value !== 'done'"), '回复后未按筛选重查')
})
t('批量不能勾到自己', () => {
  assert(ap.includes('selectableUsers'))
  assert(ap.includes("u.id !== auth.user?.id"))
  const ban = ap.split('async function batchBanUsers')[1].split('async function batchDelUsers')[0]
  // 第八刀起排除自己收进 canManageUser（连其他管理员一起排除）
  assert(ban.includes('canManageUser'), '批量封禁未排除自己')
})
t('未知枚举不漏英文原值', () => {
  assert(!ap.includes('|| l.target_type'))
  assert(ap.includes("'其他对象'"))
  assert(!ap.includes('AI_PAGE_LABELS[v] || v'))
  assert(!ap.includes('CP_ACTION_LABELS[a] || a'))
})
t('更多菜单滚动/缩放时关闭不脱离行', () => {
  assert(ap.includes("addEventListener('scroll', closeMore"))
  assert(ap.includes("addEventListener('resize', closeMore"))
})
t('成功后清掉会藏新条目的旧筛选', () => {
  const gen = ap.split('async function genCodes')[1].split('async function loadCodes')[0]
  assert(gen.includes("codeQuery.value = ''") && gen.includes("codeStatusFilter.value = ''"))
  const send = ap.split('async function sendNotice')[1].split('// ── 意见反馈')[0]
  assert(send.includes("noticeQuery.value = ''"))
  const grant = ap.split('async function grantCoins')[1].split('async function loadCoins')[0]
  assert(grant.includes("coinQuery.value = ''") && grant.includes("coinReason.value = ''"))
})
t('图表浮层随主题、toast 长文不溢出、备案保存先去空格', () => {
  assert(ap.includes("tooltip: { trigger: 'axis', backgroundColor:"))
  assert(/\.ap-toast \{[^}]*overflow-wrap: anywhere/.test(style))
  const save = ap.split('async function saveBeian')[1].split('// ── AI 日志')[0]
  assert(save.includes('.trim()'), '备案保存未去首尾空格')
})
t('评论/摘要长文可展开，审核标题左对齐', () => {
  assert(ap.includes('cExpand') && ap.includes('dgExpand'))
  assert(/\.audit-head b \{[^}]*text-align: left/.test(style))
})
console.log(`\n${pass} passed`)

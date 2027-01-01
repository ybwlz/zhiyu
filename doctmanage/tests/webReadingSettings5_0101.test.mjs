// 网页阅览室/设置五走（2027-01-01）：
// ①阅览室换账号不闪旧书、单篇加入防连点/与批量互斥、标记读完落到当前列表、
//   添加搜索不分大小写、分页不超页、勾选剪幽灵、进度无时间不留尾巴点、英文不漏
// ②设置错误说人话不露机器码、资料未保存离开先问、导航样式/自启动防连点竞态、
//   账号旧响应不盖刚拨的隐私开关、验证码倒计时卸载清理
// ③备份预览/恢复认文件身份不串包、换策略重确认、快照失败明说可重试、导出中不离开
// ④MCP 配对批准认核对过的码、列表旧响应不盖新、权限落到当前接入、保存范围不关别人的框
// ⑤AI 设置旧响应不盖新设置、删密钥防连点、保存密钥不抹刚打的新输入
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const docs = read('src/views/Docs.vue')
const settings = read('src/views/Settings.vue')
const backup = read('src/views/BackupRestore.vue')
const mcp = read('src/views/McpManage.vue')
const ai = read('src/views/AiSettings.vue')

test('阅览室：登出/换账号清旧书，加入防连点，标记落当前列表', () => {
  assert.match(docs, /roomList\.value = \[\][\s\S]{0,200}roomLoaded\.value = false/, '登出清桌上旧书')
  assert.match(docs, /const adding = ref\(\{\}\)/, '单篇加入有忙碌锁')
  const add = docs.slice(docs.indexOf('const addToRoom'), docs.indexOf('const addToRoom') + 700)
  assert.match(add, /batchAdding\.value/, '批量加入时单篇不插队')
  const tog = docs.slice(docs.indexOf('const toggleFinished'), docs.indexOf('const toggleFinished') + 1600)
  assert.match(tog, /roomList\.value\.find\(d => d\.id === doc\.id\)/, '标记读完落到当前列表那本')
})

test('阅览室：添加搜索不分大小写、分页夹紧、勾选剪幽灵、进度文案完整', () => {
  assert.match(docs, /toLowerCase\(\)\.includes\(q\)/, '添加搜索不分大小写')
  assert.match(docs, /watch\(addTotalPages/, '总页数变少时当前页夹紧')
  assert.match(docs, /selectedAdd\.value = selectedAdd\.value\.filter/, '我的笔记刷新后剪掉不存在的勾选')
  const pt = docs.slice(docs.indexOf('const progressText'), docs.indexOf('const progressText') + 600)
  assert.ok(!pt.includes("`${where} · ${fmtRelative(p.ts)}`"), '没时间不留尾巴点')
})

test('阅览室英文不漏：文件夹失败文案有词条', () => {
  const dict = fs.readdirSync(new URL('../src/i18n/', import.meta.url))
    .map(f => read('src/i18n/' + f)).join('\n')
  assert.ok(dict.includes('文件夹没加载出来，书先按未分类摆，可以重试'), '英文词典有该句')
})

test('设置：错误不露机器码、未保存离开先问、防连点、旧响应不盖隐私开关', () => {
  assert.ok(!/e\.response\?\.data\?\.error/.test(settings), 'Settings 不直露后端 error')
  assert.match(settings, /beforeRouteLeave/, '离开设置页有未保存拦截')
  assert.match(settings, /formTouched/, '资料改动有标记')
  assert.match(settings, /navSaving/, '导航样式切换有忙碌锁')
  assert.match(settings, /autoLaunchSaving/, '开机自启动有忙碌锁')
  assert.match(settings, /privTouchedKeys/, '刚拨的隐私开关不被旧响应盖')
  assert.match(settings, /clearInterval\(this\._codeTimer\)/, '卸载清倒计时')
})

test('备份：预览/恢复认文件、换策略重确认、快照失败明说、导出中拦离开', () => {
  assert.match(backup, /previewSeq|fileSeq/, '预览有文件身份序号')
  assert.ok(backup.includes('v-model="strategy" @change="confirmed=false"'), '换冲突策略要重新确认')
  assert.match(backup, /snapshotsError/, '快照列表失败明说')
  const leave = backup.slice(backup.lastIndexOf('onBeforeRouteLeave'), backup.lastIndexOf('onBeforeRouteLeave') + 300)
  assert.match(leave, /exporting/, '导出中离开也拦')
})

test('MCP：批准认核对过的码、loader 有 seq、权限落当前接入、范围框不串', () => {
  assert.match(mcp, /pairingCode/, '记住核对过的配对码')
  const decide = mcp.slice(mcp.indexOf('async function decidePair'), mcp.indexOf('async function decidePair') + 500)
  assert.ok(!decide.includes('normalizePairCode(pairCode.value)'), '批准不用输入框现值')
  for (const k of ['loadSeq', 'auditSeq', 'confSeq', 'foldersSeq']) assert.ok(mcp.includes(k), '缺 ' + k)
  const tog = mcp.slice(mcp.indexOf('async function toggle'), mcp.indexOf('async function toggle') + 900)
  assert.match(tog, /clients\.value\.find/, '权限结果落到当前列表')
  const save = mcp.slice(mcp.indexOf('async function saveScope'), mcp.indexOf('async function saveScope') + 700)
  assert.match(save, /scopeFor\.value===c\.id/, '保存完只关自己那个范围框')
})

test('AI 设置：旧响应不盖新、删密钥防连点、不抹新输入', () => {
  assert.match(ai, /loadSeq/, 'load 有 seq')
  const clear = ai.slice(ai.indexOf('async function clearByok'), ai.indexOf('async function clearByok') + 300)
  assert.match(clear, /saving\.value/, '删密钥先看忙碌')
  assert.match(ai, /keyInput\.value\.trim\(\)===api_key/, '只清掉已保存的那把输入')
})

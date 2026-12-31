// 2026-12-31 网页外部接入/备份/帮助复走：配对过期明说可重发、权限开关
// 有反馈、备份下载不装成功、恢复有失败不报喜、英文不漏服务端静态中文、
// 设置里找得到备份与帮助入口、联系邮箱格式校验。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('MCP 配对：过期/已拒绝/已连接各说各的，过期明说让对方重新生成', () => {
  const v = read('src/views/McpManage.vue')
  assert.ok(v.includes('这个配对码过期了'), '过期应明说')
  assert.ok(v.includes('重新生成'), '过期应说可让对方重新生成再输')
  assert.ok(v.includes("pairing.status==='expired'"), '过期态单独文案')
  assert.ok(v.includes("pairing.status==='denied'"), '已拒绝态单独文案')
  assert.ok(v.includes("pairing.status==='approved'"), '已连接态单独文案')
})

test('MCP 权限开关：改成功有反馈、aria-pressed、文件夹按钮不冒充选中态', () => {
  const v = read('src/views/McpManage.vue')
  assert.ok(v.includes('aria-pressed'), '权限开关应有 aria-pressed')
  assert.ok(v.includes('权限已{state}'), '开关成功应有反馈')
  assert.ok(!v.includes(":class=\"{on:(c.folder_ids||[]).length}\""), '文件夹按钮不应黑底冒充开关')
})

test('errMsg 走 humanError：错误码翻人话、英文查服务端词典、超时不说断网', async () => {
  const src = read('src/utils/webSync3.js')
  assert.ok(src.includes('humanError'), 'errMsg 应委托 humanError')
  const m = await import('../src/utils/webSync3.js')
  assert.equal(m.errMsg({ response: { data: { error: 'server_error' } } }, '兜底'), '服务器开小差了，稍后再试')
  assert.equal(m.errMsg({ response: { data: { error: '配对码不存在，核对一下再输' } } }, '兜底'), '配对码不存在，核对一下再输')
  assert.ok(m.errMsg({}, '兜底').includes('连不上服务器'), '无响应应明说连不上，不装兜底')
})

test('备份：下载校验内容类型、错误 blob 读出人话、不把错误 JSON 存成 zip', () => {
  const v = read('src/views/BackupRestore.vue')
  assert.ok(v.includes('application/json') || v.includes('content-type'), '应校验响应是不是 zip')
  assert.ok(v.includes('.text()'), '错误 blob 应读出 error 文案')
})

test('备份恢复：有失败不报喜、全失败明说', () => {
  const v = read('src/views/BackupRestore.vue')
  assert.ok(v.includes('counts?.failed') || v.includes('counts.failed'), '应看失败数决定提示')
  assert.ok(v.includes('toast.warning'), '有失败应用 warning 不是 success')
})

test('备份英文：服务端静态中文（unsupported/逐项 error）过词典', () => {
  const v = read('src/views/BackupRestore.vue')
  assert.ok(v.includes('$t(u)'), 'unsupported 应过 $t')
  assert.ok(v.includes('$t(it.error)') && v.includes('$t(r.error)'), '逐项 error 应过 $t')
  const dict = read('src/i18n/en-final.js') + read('src/i18n/en-tools4.js') + read('src/i18n/en-server-copy.js')
  for (const k of ['回收站里的笔记不在备份里，恢复不了', '备份包里缺这篇的文件，恢复不了', '这篇读不出来，可能已损坏'])
    assert.ok(dict.includes(k), '词典应有：' + k)
})

test('设置入口：整库备份与恢复、帮助与反馈找得到', () => {
  const v = read('src/views/Settings.vue')
  assert.ok(v.includes("path: '/zhiyu/backup-restore'"), '设置应有备份入口')
  assert.ok(v.includes("path: '/zhiyu/help-feedback'"), '设置应有帮助入口')
})

test('联系页：邮箱格式不对不能发', () => {
  const v = read('src/views/Contact.vue')
  assert.ok(/@\[^|email.*test|EMAIL_RE|邮箱格式/.test(v), '应校验邮箱格式')
})

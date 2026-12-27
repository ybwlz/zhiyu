// 2026-12-27 整库备份一键恢复前端契约：预览→策略确认→执行→逐项结果，
// 默认跳过冲突、离开拦截、失败可重试、旧「可用导入导回」文案下线。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('恢复页：先预览后确认，默认跳过冲突，确认写清快照后果', () => {
  const v = read('src/views/BackupRestore.vue')
  assert.ok(v.includes('/backup/restore/preview'), '应先调预览接口')
  assert.ok(v.includes("strategy=ref('skip')") || v.includes('strategy = ref(\'skip\')'),
    '默认策略应是跳过冲突')
  assert.ok(v.includes('快照'), '确认区应明说恢复前自动快照')
  assert.ok(v.includes('confirm'), '执行应带确认')
  assert.ok(v.includes('unsupported'), '应展示恢复不了什么')
})

test('恢复页：执行中离开拦截，失败可重试，逐项结果与快照下载', () => {
  const v = read('src/views/BackupRestore.vue')
  assert.ok(v.includes('onBeforeRouteLeave'), '应有路由离开拦截')
  assert.ok(v.includes('beforeunload'), '应有刷新/关页拦截')
  assert.ok(v.includes('重试'), '失败应可重试')
  assert.ok(v.includes('results'), '应展示逐项结果')
  assert.ok(v.includes('/backup/snapshots/'), '应能下载恢复前快照')
})

test('任务中心：旧「做不到一键恢复」文案下线，给恢复入口', () => {
  const t = read('src/views/TaskCenter.vue')
  assert.ok(!t.includes('做不到一键恢复'), '旧文案应下线')
  assert.ok(t.includes('/zhiyu/backup-restore'), '应有恢复页入口')
})

test('路由：恢复页注册且需登录', () => {
  const r = read('src/router/index.js')
  assert.ok(r.includes('/zhiyu/backup-restore'), '路由应注册')
  const needBlock = r.slice(r.indexOf('const need'), r.indexOf('].some', r.indexOf('const need')))
  assert.ok(needBlock.includes('/zhiyu/backup-restore'), '恢复页应需登录')
})

test('口径工具：策略三选一文案与文件校验', async () => {
  const m = await import('../src/utils/webBackupRestore.js')
  assert.equal(m.RESTORE_STRATEGIES[0].value, 'skip')
  assert.equal(m.RESTORE_STRATEGIES.length, 3)
  assert.ok(m.backupFileCheck({ name: 'a.md', size: 10 }))
  assert.equal(m.backupFileCheck({ name: 'a.zip', size: 10 }), '')
  assert.ok(m.previewSummary({ total: 3, counts: { new: 1, conflict: 2 } }).includes('冲突'))
})

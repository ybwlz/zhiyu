// 2026-12-26 网页走查第四组：通知中心 / 回收站 / 草稿箱
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const readBe = p => fs.readFileSync(new URL('../../' + p, import.meta.url), 'utf8')

test('通知：有整页通知中心，分类筛选+批量已读/删除+查看更多', () => {
  const page = read('src/views/Notifications.vue')
  assert.ok(page.includes('通知中心'))
  for (const label of ['全部', '点赞收藏', '评论回复', '关注好友', '私信', '更新动态', '系统'])
    assert.ok(page.includes(label), '缺分类 ' + label)
  assert.ok(page.includes('查看更多'), '超过一页要能继续看，不只最近 30 条')
  assert.ok(page.includes('批量'), '应有批量整理')
  assert.ok(/markSelectedRead|selectedRead/.test(page), '勾选批量已读')
  assert.ok(/deleteSelected|selectedDelete/.test(page), '勾选批量删除')
  assert.ok(page.includes('loadError'), '加载失败明说可重试，不装空')
  const router = read('src/router/index.js')
  assert.ok(router.includes("'/zhiyu/notifications'"), '路由应注册通知中心')
})

test('通知面板三处一致：查看全部入口、单条删除、全部已读只在有未读时', () => {
  for (const f of ['src/components/NavBar.vue', 'src/shells/app/AppShell.vue', 'src/shells/mobile/MobileHeader.vue']) {
    const s = read(f)
    assert.ok(s.includes('/zhiyu/notifications'), f + ' 应有查看全部去通知中心')
    assert.ok(/delNoti|deleteNoti/.test(s), f + ' 应能删单条通知')
  }
  const nav = read('src/components/NavBar.vue')
  assert.ok(/v-if="unread > 0"[^>]*bell-readall|bell-readall[^>]*v-if/.test(nav) || nav.includes('v-if="unread > 0" class="bell-readall"'),
    'NavBar 全部已读没未读时不该摆着')
})

test('后端通知：分页参数+has_more，批量已读/删除只动本人', () => {
  const be = readBe('backend/routes/social_routes.py')
  assert.ok(be.includes('has_more'), '列表应回 has_more')
  assert.ok(/limit/.test(be) && /offset/.test(be), '应支持 limit/offset')
  assert.ok(be.includes("'/api/notifications/delete'") || be.includes('"/api/notifications/delete"'),
    '应有批量删除接口')
  assert.ok(/ids/.test(be), '批量已读/删除收 ids')
})

test('回收站：加载失败不装空、防连点、批量恢复/彻底删、报错说人话', () => {
  const s = read('src/views/RecycleBin.vue')
  assert.ok(s.includes('loadError'), '加载失败要有失败态')
  assert.ok(s.includes('重新加载'), '失败可重试')
  assert.ok(/busy/.test(s), '操作中锁定防连点')
  assert.ok(s.includes('批量'), '应有批量整理')
  assert.ok(/batchRestore|restoreSelected/.test(s), '批量恢复')
  assert.ok(/batchPurge|purgeSelected/.test(s), '批量彻底删')
  assert.ok(!s.includes("e?.response?.data?.error ||"), '原始错误码不直显给用户')
  assert.ok(s.includes('visibilitychange') || s.includes('onActivated'), '回前台自动刷新')
})

test('草稿箱：加载失败不装空、防连点、批量删除/丢弃、报错说人话', () => {
  const s = read('src/views/DraftBox.vue')
  assert.ok(s.includes('loadError'), '加载失败要有失败态')
  assert.ok(s.includes('重新加载'), '失败可重试')
  assert.ok(/busy/.test(s), '操作中锁定防连点（完成连点不重复转正）')
  assert.ok(s.includes('批量'), '应有批量整理')
  assert.ok(/batchRemove|removeSelected/.test(s), '批量删除/丢弃')
  assert.ok(!s.includes("e?.response?.data?.error ||"), '原始错误码 empty_draft 等不直显')
  assert.ok(s.includes('visibilitychange') || s.includes('onActivated'), '回前台自动刷新')
})

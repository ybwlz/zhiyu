// 2027-01-01 网页阅读主页遗留刀：
// ① 注销/主页未公开用户前端认状态：不摆必失败的关注/好友/消息按钮，
//    热力与 tab 不装假空态，明说状态。
// ② 评分加载失败不装 0 人评分；没拿到评分前不许打开评分面板覆盖已有评分。
// ③ Profile 原始后端错误走 humanError（英文模式查词典翻译，不漏中文原文）。
// ④ 编辑资料未保存改动离开先确认；直达保存/取消有兜底去处；预置头像可分辨。
// ⑤ 阅读页/主页 tab 无障碍名：tablist/tab/aria-selected、代码组 tab 可键盘操作、
//    工具栏/排版/折叠开关带展开与选中状态名。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const profile = () => read('src/views/Profile.vue')
const reader = () => read('src/views/NoteReader.vue')
const edit = () => read('src/views/EditProfile.vue')
const slice = (v, a, b) => v.slice(v.indexOf(a), v.indexOf(b, v.indexOf(a)))

test('① 注销/未公开主页：认 cancelled/profile_private，不摆关注好友消息', () => {
  const v = profile()
  assert.ok(v.includes('cancelled'), '认后端 cancelled 状态')
  assert.ok(v.includes('profile_private'), '认后端 profile_private 状态')
  const actions = slice(v, 'class="hero-actions"', '</div>')
  assert.ok(!actions.includes('v-if="!isMe"') || v.includes('profileRestricted'),
    '关注/好友/消息按钮对注销/未公开用户隐藏')
  assert.ok(v.includes('已注销') && v.includes('主页未公开'), '明说注销/未公开状态')
})

test('① 注销/未公开主页：热力与 tab 不装假空态', () => {
  const v = profile()
  assert.ok(/heat-card"[^>]*v-if="[^"]*profileRestricted|v-if="auth\.isLogin && !profileRestricted" class="heat-card"/.test(v),
    '受限主页不渲染热力卡（不摆 TA 还没有阅读记录假空态）')
  assert.ok(/tabs-row"[^>]*v-if="!profileRestricted"|v-if="!profileRestricted" class="tabs-row"/.test(v),
    '受限主页不渲染 tab 行（不摆这里还空空的假空态）')
  const load = slice(v, 'const loadProfile', '\nconst loadTab')
  assert.ok(load.includes('profileRestricted') || load.includes('cancelled'),
    '受限时不预加载 tab/热力注定为空的请求')
})

test('② 评分加载失败：不装 0 人、明说失败可重试、面板打不开防覆盖', () => {
  const v = reader()
  const load = slice(v, 'const loadRating', '\nconst openRate')
  assert.ok(load.includes('ratingError'), '评分加载失败记状态，不静默吞')
  assert.ok(!load.includes('/* 忽略 */'), '不再忽略评分加载失败')
  const open = slice(v, 'const openRate', '\nconst toggleTag')
  assert.ok(open.includes('ratingLoaded') || open.includes('ratingError'),
    '没拿到评分（含我的已有评分）前不打开面板，防盲填覆盖')
  assert.ok(v.includes('评分没加载出来'), '界面明说评分没加载出来')
  assert.ok(!v.includes('<span class="rd-fold-sub">{{ rating.count }}'),
    '折叠头失败时不摆 0 人已评分')
})

test('③ Profile 后端错误全走 humanError，不直显原始中文', () => {
  const v = profile()
  assert.ok(v.includes("from '@/utils/humanError.js'"), '引入 humanError')
  assert.ok(!/toast\.error\([^)]*response\?\.data\?\.error/.test(v),
    '没有 toast 直显后端原始错误（英文模式会漏中文）')
})

test('④ 编辑资料：未保存改动离开确认、直达有兜底、预置头像可分辨', () => {
  const v = edit()
  assert.ok(v.includes('isDirty') || v.includes('dirty'), '跟踪未保存改动')
  assert.ok(v.includes('confirmDialog') || v.includes('onBeforeRouteLeave'),
    '离开前确认丢弃未保存改动')
  assert.ok(v.includes('goBack') || v.includes('history'), '返回/取消/保存后有直达兜底，不只 router.back()')
  assert.ok(!v.includes('@click="$router.back()"'), '模板不再裸 router.back()')
  assert.ok(!v.includes("{{ $t('预置') }}"), '预置头像不再全都只写预置二字')
  assert.ok(/预置.*value|presetLabel/.test(v), '预置头像带编号可分辨')
})

test('⑤ 主页 tab 无障碍：tablist/tab/aria-selected', () => {
  const v = profile()
  assert.ok(v.includes('role="tablist"'), '主页 tab 行是 tablist')
  assert.ok((v.match(/role="tab"/g) || []).length >= 5, '每个主页 tab 有 tab 角色')
  assert.ok(v.includes(':aria-selected="tab ==='), 'tab 带 aria-selected 选中状态')
})

test('⑤ 阅读页 tab/开关无障碍名：代码组 tab、工具栏展开、排版选中、搜索上下条', () => {
  const v = reader()
  assert.ok(v.includes('role="tablist"') && v.includes('code-group-tab'),
    '代码组 tab 有 tablist 语义')
  assert.ok(/code-group-tab[^`]*role="tab"/.test(v), '代码组每个 tab 有 tab 角色')
  assert.ok(v.includes('aria-selected'), '代码组 tab 带 aria-selected')
  assert.ok(v.includes(':aria-expanded="outlineOpen"'), '目录开关带展开状态')
  assert.ok(v.includes(':aria-expanded="typesetOpen"'), '排版开关带展开状态')
  assert.ok(v.includes(':aria-pressed="typeset.'), '排版选项带选中状态')
  assert.ok(v.includes("aria-label=\"$t('上一个匹配')\"") || v.includes('上一个匹配'),
    '搜索上/下条有无障碍名，不只 ↑↓')
  assert.ok(v.includes(':aria-expanded="rateSectionOpen"'), '评分折叠头带展开状态')
})

test('⑤ 代码组只有第一块默认 active，tab 切换才有意义', () => {
  for (const f of ['src/views/NoteReader.vue', 'src/views/EditNote.vue']) {
    const v = read(f)
    assert.ok(!v.includes("if (tokens[k].type === 'container_code-group_open') { wrapperClasses.push('active')"),
      f + ' 组内每块都 active 会让所有代码块叠着露出来')
  }
})

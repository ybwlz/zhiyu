// 网页密度专项三（2026-12-30，yao 定：页面套页面/大按钮大列表大文字/滑动区太小、
// 文案人话、页底不堆入口、弹窗只小确认、触控 ≥40）：
// 消息（会话列表/聊天）/通知中心/动态/好友四页收密度；
// 消息页右上三横线是锚定下拉菜单（新建群聊/消息设置），只此一页不扩全站；
// 消息不满一页从上排、打开定位最新一条。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const msg = read('src/views/Messages.vue')
const nt = read('src/views/Notifications.vue')
const act = read('src/views/Activity.vue')
const fr = read('src/views/Friends.vue')

test('消息：右上三横线锚定下拉菜单，不撑开列表', () => {
  assert.match(msg, /msg-menu-btn[^>]*:aria-label="\$t\('消息菜单'\)"[^>]*>\s*<AppIcon name="menu" \/>/, '三横线图标钮（非文字钮）')
  assert.ok(!msg.includes('>菜单</button>'), '不再是「菜单」文字大钮')
  // 锚定下拉：绝对定位贴右上，不占列表流（打开不把搜索/会话往下挤）
  assert.match(msg, /\.msg-menu \{[^}]*position: absolute;[^}]*right:/, '菜单锚定下拉')
  assert.doesNotMatch(msg, /\.msg-menu \{ display: flex; flex-direction: column; gap: 2px; margin: 8px 0 2px;/, '菜单不再占流')
  for (const label of ['新建群聊', '消息与隐私设置', '全部已读']) {
    assert.ok(msg.includes(label), '菜单入口保留：' + label)
  }
  assert.match(msg, /\.msg-menu button \{[^}]*min-height: 40px/, '菜单项触控 ≥40')
  assert.ok(msg.includes('onDocClickMenu'), '点菜单外面关下拉，不盖着列表')
})

test('消息：会话行/聊天区收紧，不满一页从上排、打开定位最新', () => {
  assert.doesNotMatch(msg, /\.msg-item \{\n  display: flex; gap: 11px; padding: 13px 14px;/, '会话行不再 13px')
  assert.doesNotMatch(msg, /\.chat-body \{\n  flex: 1; overflow-y: auto; padding: 18px 20px;/, '聊天区不再大边距')
  assert.doesNotMatch(msg, /\.bubble \{\n  padding: 9px 14px;/, '气泡收紧')
  assert.doesNotMatch(msg, /\.notice-row \{ padding: 14px/, '系统通知行收紧')
  assert.doesNotMatch(msg, /\.center\.empty \{[^}]*padding: 40px/, '空态收紧')
  // 不满一页从上排：聊天区不许 flex-end 把消息顶到屏底
  assert.doesNotMatch(msg, /\.chat-body \{[^}]*justify-content: flex-end/, '消息从上排')
  // 打开定位最新：滚到底逻辑在
  assert.match(msg, /scrollTop = el\.scrollHeight/, '打开定位最新一条')
  assert.match(msg, /\.head-btn \{ min-height: 44px/, '手机菜单钮触控保持')
})

test('通知中心：行/分类/空态收紧，触控 ≥40', () => {
  assert.doesNotMatch(nt, /\.nt-item \{[^}]*padding: 13px/, '通知行不再 13px')
  assert.doesNotMatch(nt, /\.nt-cats \{[^}]*padding: 14px 0 6px/, '分类栏上下距收紧')
  assert.doesNotMatch(nt, /\.nt-tip \{[^}]*padding: 44px 0/, '加载态收紧')
  assert.doesNotMatch(nt, /\.nt-page \{ padding: var\(--page-pad-top\) 32px 96px;/, '页底不再留 96px 空')
  assert.doesNotMatch(nt, /\.nt-title \{[^}]*font-size: var\(--title-sm\)/, '标题不再 20px 大字')
  assert.match(nt, /\.nt-cats button \{[^}]*min-height: 40px/, '分类钮触控 ≥40')
  assert.match(nt, /\.nt-act \{[^}]*min-height: 40px/, '全部已读/批量钮触控 ≥40')
  assert.match(nt, /\.nt-del \{[^}]*min-(?:width|height): 40px/, '删除钮触控 ≥40')
  assert.match(nt, /\.nt-more \{[^}]*min-height: 40px/, '查看更多触控 ≥40')
})

test('动态：标题/说明/卡片收紧，首屏多露内容', () => {
  assert.doesNotMatch(act, /\.act-head \.act-title|\.act-title \{ margin: 0; font-size: var\(--title-md\)/, '动态标题不再 22px')
  assert.ok(!act.includes('你的笔记更新时间线，仅本人可见。'), '说明长句缩短')
  assert.ok(!act.includes('你关注的人的公开笔记更新。'), '说明长句缩短')
  assert.doesNotMatch(act, /\.act-filters \{\n  display: flex; flex-wrap: nowrap; gap: var\(--sp-2\); margin: 0 0 22px;/, '筛选栏下距收紧')
  assert.doesNotMatch(act, /\.act-list \{ display: flex; flex-direction: column; gap: 26px; \}/, '按天间距收紧')
  assert.doesNotMatch(act, /\.act-item \{\n  display: flex; flex-direction: column; gap: var\(--sp-2\);\n  padding: 14px/, '动态卡不再大内距')
  assert.doesNotMatch(act, /\.empty \{ text-align: center; padding: 80px 0;/, '空态不再 80px')
  assert.doesNotMatch(act, /\.empty-guide \{ flex-direction: column; gap: var\(--sp-2\); padding: 56px 20px; \}/, '空态引导收紧')
  assert.match(act, /\.scope-tab \{[^}]*min-height: 40px/, '维度钮触控 ≥40')
  assert.match(act, /\.af-chip \{[^}]*min-height: 40px/, '筛选钮触控 ≥40')
})

test('好友：标题/行/分区收紧，入口一个不少', () => {
  assert.doesNotMatch(fr, /\.page-title \{ font-size: var\(--title-lg\);[^}]*margin: 0 0 18px; \}/, '好友标题不再 28px 大字')
  assert.doesNotMatch(fr, /\.f-row \{\n  display: flex; align-items: center; gap: 14px; padding: var\(--sp-3\) 14px;/, '好友行收紧')
  assert.doesNotMatch(fr, /\.f-list \{ display: flex; flex-direction: column; gap: 10px; \}/, '列表间距收紧')
  assert.doesNotMatch(fr, /\.friends-page \{[^}]*padding: var\(--page-pad-top\) 18px 60px; \}/, '页底收紧')
  for (const label of ['好友请求', '我的好友', '我的关注', '我的粉丝', '发现用户', '删好友']) {
    assert.ok(fr.includes(label), '入口保留：' + label)
  }
  assert.match(fr, /\.f-tab \{[^}]*min-height: 40px/, '页签触控 ≥40')
  assert.match(fr, /\.follow-btn \{[^}]*min-height: 40px/, '关注钮触控 ≥40')
})

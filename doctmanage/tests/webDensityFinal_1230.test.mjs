// 网页密度收尾全站扫描（2026-12-30，yao 定：大按钮贴边满宽/大字标题/行高过大/
// 滑动区写死小高度/页底堆入口/弹窗大段文字/英文内部标签/toast 沉底一律收紧，
// 触控 ≥40、玄黑可读）：密度一至六已覆盖主要页，本批只修真残留——
// 未收子页（AI 记忆/AI 设置/备份恢复/编辑资料/关注/备注/帮助反馈/掌握图/
// MCP/收藏/统计/排行榜/回收站/合集/合集编辑/批量/导入/标签/任务中心页框/
// 通知页底）与官网残留页（功能/引导/联系/条款/登录/404），已收页不重做，
// 设置不作模板。toast 已在视觉中心，只加守卫防回潮。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const V = n => read('src/views/' + n + '.vue')

test('未收子页：页底/标题/空态收紧，触控 ≥40', () => {
  const pages = [
    ['AiMemory', /padding:var\(--page-pad-top\) 32px 76px/],
    ['AiSettings', /padding:var\(--page-pad-top\) 32px 76px/],
    ['BackupRestore', /padding:var\(--page-pad-top\) 32px 76px/],
    ['EditProfile', /padding: var\(--page-pad-top\) 18px 76px;/],
    ['Follows', /padding: var\(--page-pad-top\) 18px 76px;/],
    ['FriendRemark', /padding: var\(--page-pad-top\) 18px 60px;/],
    ['HelpFeedback', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['Mastery', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['McpManage', /padding:var\(--page-pad-top\) 32px 76px/],
    ['MeFavorites', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['MeStats', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['RecycleBin', /padding: var\(--page-pad-top\) 32px 96px;/],
    ['Series', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['SeriesEdit', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['StudyBatch', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['StudyImport', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['TagManage', /padding: var\(--page-pad-top\) 32px 76px;/],
    ['TaskCenter', /padding:var\(--page-pad-top\) 32px 76px/],
    ['Notifications', /padding: var\(--page-pad-top\) 32px 64px;/],
    ['Rankings', /padding: var\(--page-pad-top\) var\(--sp-4\) 48px;/],
  ]
  for (const [name, re] of pages) assert.doesNotMatch(V(name), re, name + ' 页底收紧')
  // 标题不再 20/28 大字（--title-sm=20、--title-lg=28、--fs-xl=20）
  for (const name of ['AiMemory', 'AiSettings', 'BackupRestore', 'EditProfile', 'Follows',
    'HelpFeedback', 'Mastery', 'McpManage', 'MeFavorites', 'MeStats', 'RecycleBin',
    'Series', 'SeriesEdit', 'StudyBatch', 'StudyImport', 'TagManage', 'TaskCenter']) {
    assert.doesNotMatch(V(name), /font-size:\s*var\(--title-sm\)/, name + ' 标题收一档')
  }
  assert.doesNotMatch(V('FriendRemark'), /font-size: var\(--title-lg\);/, '备注标题不再 28')
  assert.doesNotMatch(V('Rankings'), /\.rk-title \{[^}]*font-size: var\(--fs-xl\);/, '排行榜标题收一档')
  // 空态/加载态不再 44/48/72/80
  for (const name of ['AiMemory', 'AiSettings', 'Mastery', 'McpManage', 'MeFavorites',
    'MeStats', 'RecycleBin', 'Series', 'SeriesEdit', 'TaskCenter']) {
    assert.doesNotMatch(V(name), /padding:\s*44px 0/, name + ' 空态收紧')
  }
  assert.doesNotMatch(V('EditProfile'), /\.center \{[^}]*padding: 80px 0;/, '编辑资料加载态收紧')
  assert.doesNotMatch(V('Follows'), /\.center \{[^}]*padding: 80px 0;/, '关注加载态收紧')
  assert.doesNotMatch(V('FriendRemark'), /\.r-state \{[^}]*padding: 48px 0;/, '备注空态收紧')
  assert.doesNotMatch(V('Rankings'), /\.rk-state \{[^}]*padding: 72px/, '排行榜空态收紧')
  assert.doesNotMatch(V('StudyBatch'), /\.sb-empty \{ padding: 40px 0;/, '批量空态收紧')
  // 行高收紧
  assert.doesNotMatch(V('AiSettings'), /\.model-row\{[^}]*padding:14px 12px/, '模型行收紧')
  assert.doesNotMatch(V('Series'), /\.toc-row \{[^}]*padding: 12px/, '合集目录行收紧')
  assert.doesNotMatch(V('StudyBatch'), /\.sb-row \{[^}]*padding: 12px 8px;/, '批量行收紧')
  assert.doesNotMatch(V('HelpFeedback'), /\.hf-item \{ padding: 13px 4px;/, '反馈行收紧')
  assert.doesNotMatch(V('TagManage'), /\.tg-item \{ padding: 13px 4px;/, '标签行收紧')
  assert.doesNotMatch(V('Rankings'), /min-height: 60px;/, '排行榜行不再写死 60 高')
  // 统计数字收一档
  assert.doesNotMatch(V('McpManage'), /\.stat b\{[^}]*font-size:22px/, 'MCP 统计数字收一档')
  assert.doesNotMatch(V('TaskCenter'), /\.stat b\{[^}]*font-size:22px/, '任务统计数字收一档')
  // 触控 ≥40：返回/按钮/输入
  for (const name of ['AiMemory', 'AiSettings', 'BackupRestore', 'McpManage', 'TaskCenter']) {
    assert.match(V(name), /\.box-back\{[^}]*min-height:40px/, name + ' 返回触控 ≥40')
    assert.match(V(name), /\.btn\{[^}]*min-height:40px/, name + ' 按钮触控 ≥40')
  }
  assert.match(V('RecycleBin'), /\.box-back \{[^}]*min-height: 40px/, '回收站返回触控 ≥40')
  assert.match(V('RecycleBin'), /\.box-act, \.box-clear \{[^}]*min-height: 40px/, '回收站批量钮触控 ≥40')
  assert.match(V('RecycleBin'), /\.box-search \{[^}]*min-height: 40px/, '回收站搜索触控 ≥40')
  assert.match(V('Series'), /\.new-btn \{[^}]*min-height: 40px/, '新建合集触控 ≥40')
  assert.match(V('HelpFeedback'), /\.hf-back \{[^}]*min-height: 40px/, '帮助返回触控 ≥40')
  assert.match(V('TagManage'), /\.tg-back \{[^}]*min-height: 40px/, '标签返回触控 ≥40')
  assert.match(V('StudyImport'), /\.si-tab \{[^}]*min-height: 40px/, '导入页签触控 ≥40')
  assert.match(V('StudyBatch'), /\.sb-btn \{[^}]*min-height: 40px/, '批量钮触控 ≥40')
})

test('滑动区随屏高，不再写死小高度', () => {
  assert.doesNotMatch(V('BackupRestore'), /\.pick-list\{max-height:320px/, '备份选篇区不再写死 320')
  assert.match(V('BackupRestore'), /\.pick-list\{max-height:min\(52dvh,520px\)/, '备份选篇区随屏高')
  assert.doesNotMatch(V('StudyImport'), /\.si-preview \{[^}]*max-height: 360px;/, '导入预览不再写死 360')
  assert.match(V('StudyImport'), /\.si-preview \{[^}]*max-height: min\(52dvh, 520px\);/, '导入预览随屏高')
  assert.doesNotMatch(V('Messages'), /\.g-pick \{ max-height: 220px;/, '群成员选人区不再写死 220')
  assert.doesNotMatch(V('Admin'), /\.ai-preview \{[^}]*max-height: 300px;/, '书房 AI 预览不再写死 300')
})

test('官网残留页收密度，英文标签清掉，入口不少', () => {
  const feat = V('Features'), guide = V('Guide'), contact = V('Contact')
  const legal = V('LegalPage'), login = V('Login'), nf = V('NotFound'), home = V('Home')
  assert.doesNotMatch(feat, /\.more-block \{ padding: 72px 0/, '功能更多区收紧')
  assert.doesNotMatch(feat, /\.why-block \{ padding: 84px 0/, '功能为什么区收紧')
  assert.doesNotMatch(feat, /\.page-cta \{[^}]*padding: 64px 0 0;/, '功能页底入口区收紧')
  assert.doesNotMatch(guide, /\.page-cta \{[^}]*padding: 56px 0 0;/, '引导页底入口区收紧')
  assert.doesNotMatch(guide, /\.advanced \{ margin-top: 44px; \}/, '引导进阶区收紧')
  assert.doesNotMatch(contact, /\.contact-aside \{ margin-top: 64px; \}/, '联系附区收紧')
  assert.doesNotMatch(legal, /\.legal-sec \{ padding: 30px 0;/, '条款分区收紧')
  assert.doesNotMatch(login, /padding: 90px 20px 40px;/, '登录页框收紧')
  assert.doesNotMatch(login, /\.brand-name \{ font-size: var\(--title-md\);/, '登录品牌字收一档')
  assert.doesNotMatch(nf, /padding: 100px var\(--sp-6\) 60px;/, '404 页框收紧')
  assert.doesNotMatch(nf, /font-size: 88px;/, '404 大字收一档')
  assert.match(nf, /\.nf-btn \{[^}]*min-height: 40px/, '404 按钮触控 ≥40')
  // 纯英文内部标签漏出：全部文档卡的 BROWSE ALL
  assert.ok(!home.includes('BROWSE ALL'), '首页不再漏纯英文标签')
  assert.ok(home.includes('全部文档'), '全部文档入口保留')
  assert.doesNotMatch(V('HelpFeedback'), /\}\[s\] \|\| s/, '反馈状态未知值不漏英文原码')
  // 原生文件框的英文按钮（Choose Files）不许露：选文件一律中文按钮 + 隐藏 input
  for (const name of ['TaskCenter', 'StudyImport']) {
    for (const m of V(name).matchAll(/<input type="file"[^>]*>/g)) {
      assert.ok(m[0].includes('hidden'), name + ' 文件框隐藏走中文按钮：' + m[0])
    }
  }
})

test('全局空态与更新弹窗收紧，toast 守视觉中心', () => {
  const empty = read('src/components/EmptyState.vue')
  assert.doesNotMatch(empty, /\.empty-state \{ text-align: center; padding: 44px/, '全局空态收紧')
  const upd = read('src/components/UpdateDialog.vue')
  assert.match(upd, /\.upd-btn \{[^}]*min-height: 40px/, '更新弹窗钮触控 ≥40')
  assert.match(upd, /\.upd-x \{[^}]*min-height: 40px/, '更新弹窗关闭触控 ≥40')
  const app = read('src/App.vue')
  assert.match(app, /\.el-message\.zhiyu-toast \{\s*\n\s*top: 50% !important;/, 'toast 在视觉中心不沉底')
  // 确认框只一句话：全站确认文案不许塞大段（抽查最长几条仍是短句级）
  for (const name of ['Messages', 'Questions', 'Plans']) {
    for (const m of V(name).matchAll(/confirmDialog\('([^']{60,})'/g)) {
      assert.ok(m[1].length < 90, name + ' 确认框文案不塞大段：' + m[1].slice(0, 30))
    }
  }
})

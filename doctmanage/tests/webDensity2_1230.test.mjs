// 网页密度专项二（2026-12-30，yao 定：大按钮大列表大文字、滑动区太小、底部不堆入口、文案人话）：
// 主页（Learn）/广场（NotesSquare）/书房（Admin）三页收密度——
// 行高字号 padding 收紧、说明句缩短、内容区更早露出来（滑动区放大）；
// 不动已定案形态：广场合集大横幅、手机触控目标 ≥40px、书房入口一个不少
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const learn = read('src/views/Learn.vue')
const sq = read('src/views/NotesSquare.vue')
const admin = read('src/views/Admin.vue')

test('主页收密度：大日期与区块双倍间距收紧', () => {
  assert.doesNotMatch(learn, /\.dg-date \{\n  margin: 0 0 var\(--sp-2\); font-size: 40px/, '日期不再 40px 大字')
  assert.match(learn, /\.dg-date \{[^}]*font-size: 32px/, '日期 32px')
  assert.doesNotMatch(learn, /\.dg-head \{[^}]*margin-bottom: 30px; padding-bottom: 26px/, '页头不再双倍留白')
  // 区块 margin 32 + 下一区 padding-top 30 是双倍间距，只留一档
  assert.doesNotMatch(learn, /\.dg-sec \{ margin-bottom: var\(--sp-8\); \}/, '区块间距不再 32')
  assert.doesNotMatch(learn, /\.dg-sec \+ \.dg-sec \{[^}]*padding-top: 30px/, '区块顶距不再 30')
})

test('主页收密度：继续阅读/最近更新/工具行收紧', () => {
  assert.doesNotMatch(learn, /\.dg-card \{[^}]*padding: 20px 2px/, '继续阅读卡不再 20px 内距')
  assert.doesNotMatch(learn, /\.dg-row \{[^}]*padding: 14px 0/, '最近更新行不再 14px')
  assert.doesNotMatch(learn, /\.dg-tool \{[^}]*padding: 16px 6px/, '工具格不再 16px 大格')
  assert.doesNotMatch(learn, /\.dg-review-strip \{[^}]*padding: 20px var\(--sp-1\) 0/, '待复习条顶距收紧')
  assert.match(learn, /\.dg-date \{ font-size: 26px; \}/, '手机日期同步收一档')
})

test('广场收密度：信息流行/标题/预览收紧，首屏多露内容', () => {
  assert.doesNotMatch(sq, /\.feed-row \{\n  display: flex;\n  gap: 14px;\n  padding: 20px/, '信息流行不再 20px')
  assert.doesNotMatch(sq, /\.feed-row \{ padding: 18px 2px/, '手机信息流行不再 18px')
  assert.doesNotMatch(sq, /\.row-title \{[^}]*font-size: var\(--title-sm\)/, '帖子标题不再 20px 大字')
  assert.doesNotMatch(sq, /\.row-preview \{[^}]*line-height: 1\.75/, '预览行高收紧')
  assert.match(sq, /\.row-preview \{[^}]*-webkit-line-clamp: 3/, '预览三行不藏字（展开阈值与之配套）')
  assert.doesNotMatch(sq, /\.sq-topics \{[^}]*margin-bottom: var\(--sp-4\)/, '话题栏下距收紧')
  assert.doesNotMatch(sq, /\.loading, \.empty \{[^}]*padding: 50px 0/, '空态不再 50px 大留白')
})

test('广场说明缩短、定案形态不动', () => {
  assert.ok(!sq.includes('广场上还没有合集，等有人把文章编成合集，这里就会出现'), '合集空态长说明删')
  assert.ok(sq.includes('还没有合集'), '空态一句人话')
  // 合集大横幅是 yao 定案（大横屏横幅卡），密度专项不动它
  assert.match(sq, /\.banner-card \{\n  position: relative; flex: 0 0 min\(78vw, 400px\); height: 168px/, '合集横幅尺寸保持定案')
  // 手机触控目标保持
  assert.match(sq, /\.fa-btn \{ min-height: 40px/, '手机点赞等触控 ≥40')
})

test('书房收密度：页头动作行/分区/书架收紧，入口一个不少', () => {
  assert.doesNotMatch(admin, /\.study-main \{ flex: 1; padding: var\(--sp-6\) 56px 60px/, '主区不再大边距')
  assert.doesNotMatch(admin, /\.wb-section \{ margin-bottom: 30px; \}/, '分区距不再 30')
  assert.doesNotMatch(admin, /\.resume-row \{[^}]*padding: 14px var\(--sp-1\)/, '继续写行收紧')
  assert.doesNotMatch(admin, /\.shelf \{ padding: 18px 0 10px/, '书架上下距收紧')
  assert.doesNotMatch(admin, /\.list-empty \{ padding: 26px 0/, '空态收紧')
  for (const label of ['导入成笔记', '上传原文件', 'AI 构建', '批量整理', '导出笔记', '标签管理', '草稿箱', '回收站', '新建笔记']) {
    assert.ok(admin.includes(label), '入口保留：' + label)
  }
  assert.match(admin, /\.act-btn \{ min-height: 44px; \}/, '手机动作钮触控保持 44')
})

test('书房说明缩短、页内滑动区放大', () => {
  assert.ok(!admin.includes('拖动文件夹可调整同层顺序；手机上点 ··· 里上移/下移'), '侧栏长提示缩短')
  assert.doesNotMatch(admin, /\.move-list \{ max-height: 300px/, '移入列表滑动区放大')
  assert.match(admin, /\.move-list \{[^}]*max-height: min\(/, '移入列表随屏高放大')
  assert.doesNotMatch(admin, /\.sentence-pick-list \{ max-height: 320px/, '收藏句子滑动区放大')
  assert.match(admin, /\.sentence-pick-list \{[^}]*max-height: min\(/, '收藏句子随屏高放大')
})

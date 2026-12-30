import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页主页/广场二走（2026-12-30）：mock 真路径走查发现的真问题逐条锁住。
// ① 搜索中点「最新/合集」等 tab：tab 高亮变了，页面还是搜索结果，
//    合集 tab 下连「清除搜索」都藏起来了，人被困在搜索里。
// ② 直达 /zhiyu/notes?search=高数：只有合集+笔记，没有用户/标签区
//    （页内搜索有，直达链接没有，同一搜索两种结果）。
// ③ 合集封面坏图：轮播/合集栏/搜索合集三处都露破图图标。
// ④ 发布框科目下拉是空白的（draftType='' 没有匹配项），展开后还没有收起。
// ⑤ 信息流长昵称把 LV 徽章挤掉行、贴着关注按钮（390 实拍）。
// ⑥ 主页搜索框写「搜索笔记、话题或问题」实际只搜自己的书房。
// ⑦ 合集轮播桌面端藏滚动条又没按钮，第二张卡切一半没法发现能横滑。
// ⑧ 排行榜/广场时间永远「N 天前」，一年前的笔记显示 400 天前。

const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')
const sq = () => read('views/NotesSquare.vue')

test('搜索中切 tab 先退出搜索，不再高亮与内容对不上', () => {
  const s = sq()
  assert.match(s, /setTab\(key\) \{\s*\/\/[^\n]*\n(?:.*\n)*?\s*if \(this\.search\) this\.clearSearchState\(\)/)
  assert.match(s, /clearSearchState\(\) \{/)
  // clearSearch 复用同一份清理，不两处各写一份漂移
  assert.match(s, /clearSearch\(\) \{\s*this\.clearSearchState\(\)\s*this\.load\(\)/)
})

test('直达 ?search= 与页内搜索同结果：用户/标签区也拉', () => {
  const s = sq()
  assert.match(s, /mounted\(\) \{[\s\S]*?if \(this\.search\) \{ this\.loadSearchSeries\(\); this\.loadSearchUsers\(\); this\.loadSearchTags\(\) \}/)
})

test('合集封面坏图三处都隐藏，不露破图图标', () => {
  const s = sq()
  const hits = s.match(/class="banner-img"[^>]*@error="onCoverError"/g) || []
  assert.equal(hits.length, 3, '轮播/合集栏/搜索合集三处 banner-img 都要有 @error')
  assert.match(s, /onCoverError\(e\) \{ e\.target\.style\.display = 'none' \}/)
})

test('发布框科目有默认值、展开能收起且草稿保留', () => {
  const s = sq()
  assert.match(s, /expandComposer\(\) \{ this\.composerOpen = true; if \(!this\.draftType\) this\.draftType = this\.draftTypes\[0\] \|\| '' \}/)
  assert.match(s, /@click="composerOpen = false">\{\{ \$t\('收起'\) \}\}</)
})

test('信息流长昵称省略号收尾，徽章与关注按钮不被挤', () => {
  const s = sq()
  assert.match(s, /\.row-author-name \{[^}]*overflow: hidden; text-overflow: ellipsis; white-space: nowrap;/)
  assert.match(s, /\.row-author-left \{[^}]*flex-wrap: nowrap;/)
})

test('主页搜索框文案与实际去向一致（只搜自己的笔记）', () => {
  const s = read('views/Learn.vue')
  assert.doesNotMatch(s, /搜索笔记、话题或问题/)
  assert.match(s, /:placeholder="\$t\('搜索我的笔记…'\)"/)
})

test('合集轮播有左右翻页按钮，桌面也能发现能横滑', () => {
  const s = sq()
  assert.match(s, /@click="scrollBanner\(-1\)"/)
  assert.match(s, /@click="scrollBanner\(1\)"/)
  assert.match(s, /scrollBanner\(dir\) \{/)
})

test('时间超过 30 天显示日期，不再 400 天前', () => {
  for (const f of ['views/NotesSquare.vue', 'views/Rankings.vue']) {
    const s = read(f)
    assert.match(s, f.includes('NotesSquare') ? /if \(diff < 86400 \* 30\) return t\('\{n\} 天前', \{ n: Math\.floor\(diff \/ 86400\) \}\)/ : /if \(diff < 86400 \* 30\) return tr\('\{a\} 天前', \{ a: Math\.floor\(diff \/ 86400\) \}\)/, f)
    assert.match(s, f.includes('NotesSquare') ? /return t\('\{m\}月\{d\}日', \{ m: d\.getMonth\(\) \+ 1, d: d\.getDate\(\) \}\)/ : /return tr\('\{a\}月\{b\}日', \{ a: d\.getMonth\(\) \+ 1, b: d\.getDate\(\) \}\)/, f)
  }
})

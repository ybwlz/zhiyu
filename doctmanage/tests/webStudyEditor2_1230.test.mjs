// 网页书房/编辑器二走（2026-12-30）：
// ①草稿箱搜索不分大小写、搜索框不因篇数变少消失、无匹配可清空
// ②草稿箱回前台刷新失败不吞已有列表（与回收站同口径）
// ③回收站空状态「回书房」真去书房（/zhiyu/admin，不是阅览室）
// ④编辑器代码块：未知语言（kotlin 等）二次编辑不被吞成 text；代码里有 ``` 围栏不截断；空代码不能存
// ⑤插入新表格光标落进新表（不是文里已有的表）；表格操作条不冲出右屏
// ⑥书房搜索中不闪「没有找到」；继续写按最近更新排；回前台连收藏/待复习一起刷
// ⑦丢弃草稿防与自动保存竞态；更新发布后分类/可见性没改成不谎报整单失败
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const draftBox = read('src/views/DraftBox.vue')
const recycle = read('src/views/RecycleBin.vue')
const edit = read('src/views/EditNote.vue')
const admin = read('src/views/Admin.vue')

test('草稿箱搜索：不分大小写 + 搜索框常驻到清空 + 无匹配可清空', () => {
  assert.match(draftBox, /toLowerCase\(\)\.includes\(q\.value\.toLowerCase\(\)\)/, '搜索要不分大小写')
  assert.match(draftBox, /drafts\.length \+ docDrafts\.length > 5 \|\| q/, '有搜索词时搜索框不许消失')
  assert.ok(draftBox.includes('清空搜索'), '没找到时给清空按钮')
})

test('草稿箱刷新失败：留旧列表 + 明说可重试，不装没加载出来', () => {
  assert.ok(draftBox.includes('refreshError'), '刷新失败单独状态')
  assert.doesNotMatch(draftBox, /catch \(e\) \{ loadError\.value = true \}/, '不许无条件吞列表')
})

test('草稿箱批量条手机上不压底部导航', () => {
  assert.match(draftBox, /\.box-bar \{ bottom: calc\(72px \+ var\(--sab/, '批量条抬到底部导航上方')
})

test('回收站空状态「回书房」去书房', () => {
  assert.match(recycle, /:cta-text="\$t\('回书房'\)" @cta="\$router\.push\('\/zhiyu\/admin'\)"/, '回书房=/zhiyu/admin')
})

test('代码块：未知语言保留、围栏加长防截断、空代码禁用保存', () => {
  assert.ok(edit.includes('codeLangOptions'), '语言选项含当前未知语言')
  assert.doesNotMatch(edit, /CODE_LANGS\.includes\(codeLang\.value\) \? codeLang\.value : 'text'/, '不许把 kotlin 吞成 text')
  assert.match(edit, /longestFence|fenceLen/, '代码含 ``` 时围栏加长')
  assert.match(edit, /:disabled="!codeText\.trim\(\)" @click="saveCode"/, '空代码不能插入/保存')
})

test('插入表格：光标落新表；操作条夹进视口', () => {
  assert.doesNotMatch(edit, /tables\[before\]/, '不许按已有表数猜新表位置')
  assert.match(edit, /Math\.min\(r\.left, window\.innerWidth/, '操作条右缘夹进视口')
})

test('书房：搜索中不闪没有找到；继续写按更新时间；回前台全刷', () => {
  assert.match(admin, /v-else-if="searching && searchText\.trim\(\) && !filteredNotes\.length"/, '搜索中状态')
  assert.match(admin, /resumeList\(\) \{[\s\S]*?sort\(/, '继续写先按更新时间排')
  assert.match(admin, /onVisible\(\) \{[^}]*loadFavorites\(\)[^}]*loadReviewDue\(\)/, '回前台刷收藏与待复习')
})

test('丢弃草稿防竞态；更新发布部分失败说清', () => {
  assert.match(edit, /discardEditDraft = async \(\) => \{\s*if \(busy\.value\) return/, '保存中不许丢弃')
  assert.ok(edit.includes('内容已更新发布，但分类/可见性没改成'), '部分失败说清哪部分没成')
})

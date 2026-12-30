// 网页笔记编辑器/草稿复走（2026-12-29）：
// ①空草稿清掉标题正文后草稿箱行必须消失（不许只 markSaved 留残行）
// ②公式提取不许吃代码块/行内代码里的 $、价格 $..$ 不成公式、\$ 转义不渲染
// ③代码块插入走整页选语言、点已有代码块可二次编辑、标题不被代码块吞
// ④表格二次编辑（加行/加列/删行/删列/删表）
// ⑤丢弃修改稿先小确认（不可逆），丢弃后顶栏状态同步回线上版
// ⑥保存状态顶栏显眼（手机不藏）、草稿横幅走主题色（玄黑不刺眼）
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { extractMath } from '../src/utils/webEditorForm.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const edit = read('src/views/EditNote.vue')

test('公式提取：代码块/行内代码里的 $ 不被吃，价格不成公式', () => {
  const src = '正文 $x^2$ 好\n\n```python\nprint("$HOME and $PATH")\n```\n\n行内 `$a$b` 代码，价格 $5 和 $10 一共。\n\n$$\\frac{a}{b}$$\n\n转义 \\$not math\\$ 完'
  const { text, eqs } = extractMath(src)
  assert.equal(eqs.length, 2, '只提取行内公式与块公式：' + JSON.stringify(eqs))
  assert.equal(eqs[0].eq, 'x^2')
  assert.equal(eqs[1].display, true)
  assert.ok(text.includes('print("$HOME and $PATH")'), '代码块原样')
  assert.ok(text.includes('`$a$b`'), '行内代码原样')
  assert.ok(text.includes('$5 和 $10'), '价格原样不成公式')
})

test('公式提取：占位符不与正文既有 %%EQ%% 冲突', () => {
  const { text, eqs } = extractMath('%%EQ%%0%% 字面 $y$')
  assert.equal(eqs.length, 1)
  assert.ok(!text.includes('%%EQ%%0%% 字面 %%EQ%%'), '占位不能撞车：' + text)
})

test('空草稿：清光后删草稿箱行，不留残行', () => {
  assert.match(edit, /api\.delete\(`\/drafts\/\$\{draftBoxId\.value\}`\)/, '空草稿要真删行')
  assert.doesNotMatch(edit, /if \(!title\.value\.trim\(\) && !content\.value\.trim\(\)\) \{ markSaved\(snap\); return true \}/,
    '不许空草稿短路留残行')
})

test('代码块：整页选语言插入 + 点已有代码块二次编辑，不用 formatBlock 吞标题', () => {
  assert.ok(edit.includes('插入代码块'), '代码块整页')
  assert.ok(edit.includes('codePageOpen'), '代码块子页状态')
  assert.doesNotMatch(edit, /fmtBlock\('pre'\)/, '不许 formatBlock pre 把标题/段落吞成代码')
  assert.match(edit, /closest\('\.code-block-wrapper'\)/, '点已有代码块进二次编辑')
})

test('表格二次编辑：光标在表内出操作条', () => {
  for (const t of ['加一行', '加一列', '删行', '删列', '删表']) assert.ok(edit.includes(t), t)
  assert.ok(edit.includes('tableOps'), '表格操作条状态')
})

test('丢弃修改稿：先小确认，丢弃后状态同步', () => {
  assert.match(edit, /confirmDialog\(/, '丢弃前小确认')
  assert.ok(edit.includes('线上版保持原样'), '确认文案说清线上版不动')
})

test('保存状态顶栏显眼 + 草稿横幅主题色', () => {
  assert.ok(edit.includes('top-save-status'), '顶栏保存状态')
  assert.doesNotMatch(edit, /\.draft-badge \{ display: none; \}/, '手机不许藏保存/暂存状态')
  assert.doesNotMatch(edit, /background: #fff8e6/, '草稿横幅不许写死浅黄（玄黑刺眼）')
})

test('图片上传失败说人话且可重试（不静默丢图）', () => {
  assert.match(edit, /humanError\(err, tr\('图片没传上去/, '图片失败走 humanError')
})

test('没修改稿时状态不谎报草稿已保存；手机顶栏不挤标题', () => {
  assert.ok(edit.includes("mode.value === 'edit-draft' && !hasEditDraft.value"), '丢弃/刚打开显已保存')
  assert.ok(edit.includes('save-clock'), '手机藏时钟保标题宽度')
})

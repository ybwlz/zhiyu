import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  parseCiteLine, parseTodoText, parseCodeDecorations, splitHighlightedLines,
  parseRefLine, isTocLine, escapeHtmlText,
} from '../src/utils/mdNight.js'

test('引用行解析：:::cite id 标题', () => {
  assert.deepEqual(parseCiteLine(':::cite 74 markdownSE 笔记'), { id: '74', title: 'markdownSE 笔记' })
  assert.deepEqual(parseCiteLine(':::cite abc123'), { id: 'abc123', title: '' })
  assert.equal(parseCiteLine(':::tip 提示'), null)
  assert.equal(parseCiteLine('正文 :::cite 1 x'), null)
})

test('待办条解析：[ ]/[x] 只认条首', () => {
  assert.deepEqual(parseTodoText('[ ] 写作业'), { checked: false, text: '写作业' })
  assert.deepEqual(parseTodoText('[x] 写完了'), { checked: true, text: '写完了' })
  assert.deepEqual(parseTodoText('[X] 大写也算'), { checked: true, text: '大写也算' })
  assert.equal(parseTodoText('中间 [ ] 不算'), null)
  assert.equal(parseTodoText('[链接](http://a)'), null)
})

test('代码装饰标记：focus/highlight/diff/error/warning 剥离并标行', () => {
  const src = 'a() // [!code focus]\nb()\nc() // [!code ++]\nd() // [!code --]\ne() # [!code error]\nf() // [!code warning]\ng() // [!code highlight]'
  const { code, lines, hasFocus } = parseCodeDecorations(src)
  assert.equal(hasFocus, true)
  assert.ok(!code.includes('[!code'))
  assert.ok(code.includes('a()'))
  assert.deepEqual(lines[0], ['focus'])
  assert.deepEqual(lines[1], [])
  assert.deepEqual(lines[2], ['diff-add'])
  assert.deepEqual(lines[3], ['diff-del'])
  assert.deepEqual(lines[4], ['error'])
  assert.deepEqual(lines[5], ['warning'])
  assert.deepEqual(lines[6], ['highlight'])
})

test('无装饰代码原样返回', () => {
  const { code, lines, hasFocus } = parseCodeDecorations('x = 1\ny = 2\n')
  assert.equal(code, 'x = 1\ny = 2\n')
  assert.equal(hasFocus, false)
  assert.deepEqual(lines, [[], []])
})

test('高亮 HTML 按行切分且跨行 span 闭合', () => {
  const html = '<span class="a">one\ntwo</span>\nthree'
  const parts = splitHighlightedLines(html)
  assert.equal(parts.length, 3)
  assert.equal(parts[0], '<span class="a">one</span>')
  assert.equal(parts[1], '<span class="a">two</span>')
  assert.equal(parts[2], 'three')
})

test('目录与引用文件行', () => {
  assert.equal(isTocLine('[[toc]]'), true)
  assert.equal(isTocLine(' [[toc]] '), true)
  assert.equal(isTocLine('[[toc]] 后面有字'), false)
  assert.deepEqual(parseRefLine('<<< @/snippets/a.js{2}'), { kind: 'snippet', path: '@/snippets/a.js{2}' })
  assert.deepEqual(parseRefLine('<!--@include: ./part.md-->'), { kind: 'include', path: './part.md' })
  assert.equal(parseRefLine('普通一行'), null)
})

test('转义', () => {
  assert.equal(escapeHtmlText('<a & "b">'), '&lt;a &amp; &quot;b&quot;&gt;')
})

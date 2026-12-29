import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 标签页游客说明收拢（2026-12-29 游客复走遗留）：游客只看一句人话+去登录，
// 改名/合并的长说明只给登录后真正要操作的人（且收成一句，细节在改名时提示）。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('标签页：长说明游客不渲染，只在登录后出现', () => {
  const s = read('views/TagManage.vue')
  assert.match(s, /<p v-if="auth\.isLogin" class="tg-sub">/, 'tg-sub 须登录后才渲染')
})

test('标签页：说明收成一句，不堆改名合并细节', () => {
  const s = read('views/TagManage.vue')
  assert.doesNotMatch(s, /回收站里的也算/, '细节不堆在页首')
  assert.doesNotMatch(s, /两个都贴着的只留一个/, '细节不堆在页首')
  const m = s.match(/class="tg-sub">([^<]+)</)
  assert.ok(m && m[1].length <= 40, `页首说明须一句短话，实际：${m && m[1]}`)
})

test('标签页游客：一句人话+去登录，登录后回本页', () => {
  const s = read('views/TagManage.vue')
  assert.match(s, /登录后能管理你的标签/)
  assert.match(s, /redirect: '\/zhiyu\/tags'/)
})

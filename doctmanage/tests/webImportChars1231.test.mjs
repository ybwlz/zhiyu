// 2026-12-31 网页导入成功提示用上字数/截断（无字数不报假 0）
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('任务文案：done 带字数与截断，无字数不报假0', async () => {
  const u = await import('../src/utils/webImportTasks.js')
  const t1 = u.importTaskLabel({ status: 'done', kind: 'text', chars: 1234, truncated: false })
  assert.match(t1, /1234 字/)
  assert.ok(!/截断/.test(t1))
  const t2 = u.importTaskLabel({ status: 'done', kind: 'text', result: { chars: 200000, truncated: true } })
  assert.match(t2, /200000 字/)
  assert.match(t2, /截断/)
  const t3 = u.importTaskLabel({ status: 'done', kind: 'handwriting', chars: 4790, truncated: false })
  assert.match(t3, /手写/)
  assert.match(t3, /4790 字/)
  const t4 = u.importTaskLabel({ status: 'done', kind: 'text', chars: 0, truncated: false })
  assert.ok(!/0 字/.test(t4), '无字数不许报假 0')
  const t5 = u.importTaskLabel({ status: 'done', kind: 'handwriting', chars: 0 })
  assert.ok(!/0 字/.test(t5))
})

test('导入页与任务中心：图片/整包/转换都用字数截断', () => {
  const s = read('src/views/StudyImport.vue')
  assert.ok(s.includes('importCharsSuffix(res.data'), '图片导入要用回字数')
  assert.ok((s.match(/importCharsSuffix/g)||[]).length>=3, '图片/整包/转换都要用字数截断后缀')
  const c = read('src/views/TaskCenter.vue')
  assert.ok(c.includes('importCharsSuffix'), '任务中心要用字数截断')
  assert.ok(c.includes('importCharsSuffix(r.data'), '任务中心整包/图片要用总字数')
})

test('新文案有英文译文', async () => {
  const { EN, whenEnReady} = await import('../src/i18n/index.js')
await whenEnReady() // 词典动态加载（2026-12-31），断言英文前先等就绪
  const u = await import('../src/utils/webImportTasks.js')
  // 工具里用到的中文 key 必须在词典里（缺译回退中文=英文界面漏中文）
  const src = read('src/utils/webImportTasks.js')
  const keys = [...src.matchAll(/tr\('([^']+)'/g)].map(m => m[1])
  for (const k of keys) assert.ok(EN[k], '缺英文译文：' + k)
  assert.ok(u.importTaskLabel)
})

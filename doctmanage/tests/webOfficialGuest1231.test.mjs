import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 官网游客复走（2026-12-31）：首页/功能/指南/联系/下载/更新日志/404
// 390+1280 截图 + 英文整页文本走查。真问题：
// ① 英文下载页安卓大小显「about About 40MB」：sizeText 已本地化成
//    About 40MB，页面却只剥中文「约 」前缀再套一层 about。
// ② 使用指南文案停在旧版：说编辑器左源码右预览（现为所见即所得、
//    不露 Markdown 源码）、应用固定暖纸/官网才有星空（现主题在设置
//    里换：墨白/玄黑/蓝天/暖纸）、商城只兑换 AI 次数/置顶（现为主题/
//    头像框/徽章/导航样式等）。
// ③ 官网 reveal 渐现无兜底：IntersectionObserver 不可用时整段内容
//    opacity:0 永远不显。
const SRC = new URL('../src/', import.meta.url).pathname
const ROOT = new URL('../../', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('下载大小英文不重复 about：裸大小与带约标签分开', () => {
  const dl = read('utils/downloads.js')
  assert.match(dl, /export function sizeMbText/, '须有裸大小（40MB）出口')
  for (const p of ['views/Download.vue', 'views/Home.vue']) {
    const s = read(p)
    assert.doesNotMatch(s, /\.replace\('约 ',/, `${p} 不许只剥中文前缀拼大小`)
    assert.match(s, /sizeMbText/, `${p} 须用裸大小拼标签`)
  }
})

test('使用指南不写旧形态：编辑器/主题/商城按现状', async () => {
  const g = read('views/Guide.vue')
  assert.doesNotMatch(g, /左侧源码|固定暖纸|星空主题|49 个 LaTeX/, '指南不许留旧形态说法')
  assert.match(g, /墨白/, '主题须提墨白默认')
  assert.match(g, /玄黑/, '主题须提玄黑')
  // 新文案英文词典须有译文，英文档不漏中文（词典分多份，全查）
  const { readdirSync } = await import('node:fs')
  const en = readdirSync(join(SRC, 'i18n')).filter((f) => f.startsWith('en-'))
    .map((f) => read(join('i18n', f))).join('\n')
  const has = (k) => en.includes(JSON.stringify(k)) || en.includes(`'${k}'`)
  for (const m of g.matchAll(/desc: '([^']+)'/g)) {
    assert.ok(has(m[1]), `指南 desc 缺英文译文: ${m[1].slice(0, 24)}`)
  }
  for (const m of g.matchAll(/title: '([^']+)'/g)) {
    assert.ok(has(m[1]), `指南 title 缺英文译文: ${m[1]}`)
  }
})

test('官网 reveal 无 IntersectionObserver 时内容照常显', () => {
  const s = read('design/siteReveal.js')
  assert.match(s, /typeof IntersectionObserver === 'undefined'/, '须有无 IO 兜底')
})

test('downloads v102 一致（防回退）：version 与 checksums 对得上', () => {
  const v = JSON.parse(readFileSync(join(ROOT, 'downloads/version.json'), 'utf8'))
  const c = JSON.parse(readFileSync(join(ROOT, 'downloads/checksums.json'), 'utf8'))
  assert.equal(v.build.android, 102)
  assert.match(v.apk_url, /zhiyu-flutter-v102\.apk$/)
  assert.equal(c['zhiyu-flutter-v102.apk'].sha256, v.sha256)
  assert.equal(c['zhiyu-flutter-v102.apk'].size, v.size)
})

test('更新日志默认只看最近 6 版不整墙（防回退）', () => {
  assert.match(read('views/Changelog.vue'), /displayVersions\.value\.slice\(0, 6\)/)
})

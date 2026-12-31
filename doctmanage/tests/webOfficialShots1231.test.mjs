import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, existsSync, statSync } from 'node:fs'
import { join } from 'node:path'

// 官网产品图重截（2026-12-31）：功能页/指南/首页共用的产品截图侧栏里
// 还留着已下线的「知屿话题」入口（话题后端 2026-12-12 已下线、路由
// 重定向广场），配图是旧形态。现行网页版墨白主题重截全部被引用的
// 产品图，功能图转 webp 压体积；首页 hero 同时是 og:image，保留 jpg
// 兼容不认 webp 的分享爬虫。旧 guide/step-*.jpg（暖纸双栏旧版）早已
// 无引用，残留文件一并清掉，不许再冒充现状或白占部署体积。
const DM = new URL('../', import.meta.url).pathname
const ROOT = new URL('../../', import.meta.url).pathname
const PUBLIC = join(DM, 'public')

function walk(dir, exts) {
  const out = []
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name)
    if (e.isDirectory()) out.push(...walk(p, exts))
    else if (exts.some((x) => e.name.endsWith(x))) out.push(p)
  }
  return out
}

// 官网与应用源码 + index.html + SEO 脚本里所有站内图片引用
function imageRefs() {
  const files = [
    ...walk(join(DM, 'src'), ['.vue', '.js']),
    join(DM, 'index.html'),
    join(ROOT, 'scripts/gen_seo.py'),
  ]
  const refs = new Set()
  for (const f of files) {
    const s = readFileSync(f, 'utf8')
    for (const m of s.matchAll(/(?:https:\/\/www\.zhiyur\.cn)?(\/(?:shots|sacl-guide|guide)\/[\w.-]+\.(?:jpg|jpeg|png|webp|svg))/g)) refs.add(m[1])
    for (const m of s.matchAll(/'(\/(?:gongan-beian\.png|favicon\.svg))'/g)) refs.add(m[1])
    for (const m of s.matchAll(/href="(\/favicon\.svg)"/g)) refs.add(m[1])
  }
  return refs
}

test('官网引用的图片全部存在（无 404）', () => {
  const refs = imageRefs()
  assert.ok(refs.size >= 8, `引用图太少，扫描可能漏了: ${[...refs].join(',')}`)
  for (const r of refs) {
    assert.ok(existsSync(join(PUBLIC, r)), `引用图不存在: ${r}`)
    assert.ok(statSync(join(PUBLIC, r)).size > (r.endsWith('.svg') ? 100 : 1000), `引用图过小疑似空文件: ${r}`)
  }
})

test('不再引用旧产品图：功能图 webp、旧 guide 步图清零', () => {
  const refs = imageRefs()
  for (const r of refs) {
    assert.ok(!r.startsWith('/guide/'), `不许再引用旧 guide 步图: ${r}`)
    assert.ok(!/^\/shots\/feat-.*\.jpg$/.test(r), `功能图须 webp 压体积: ${r}`)
  }
  assert.ok(!existsSync(join(PUBLIC, 'guide')), 'public/guide 旧图残留须删')
  // public/shots 里不许有无引用旧图残留
  for (const name of readdirSync(join(PUBLIC, 'shots'))) {
    assert.ok(refs.has(`/shots/${name}`), `shots 残留无引用旧图: ${name}`)
  }
})

test('产品图体积受控不拖首屏：单张 <90KB、合计 <400KB', () => {
  let total = 0
  for (const name of readdirSync(join(PUBLIC, 'shots'))) {
    const size = statSync(join(PUBLIC, 'shots', name)).size
    total += size
    assert.ok(size < 90 * 1024, `${name} 过大: ${size}`)
  }
  assert.ok(total < 400 * 1024, `shots 合计过大: ${total}`)
})

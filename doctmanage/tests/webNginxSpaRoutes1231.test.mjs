import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// 前端路由 ↔ nginx 真 404 正则同步守卫（2026-12-31）：
// 服务器 cache-404.conf 用两条正则枚举已知 SPA 路由，未知路径真 404。
// 新增前端路由若忘了同步正则，直达/刷新就 404（站内跳转却正常，很难察觉）。
// 清单收在 fixtures/nginx-spa-routes.json（与生产片段逐字一致），本测试断言：
// ① router 每条路由（官网层+旧路径兼容+/zhiyu 应用层）都被清单覆盖；
// ② 清单里没有已删路由（每个正则分支都对应真实路由）；
// ③ 未知路径不被正则误放行（真 404 不被架空）。

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')
const fixture = JSON.parse(read('./fixtures/nginx-spa-routes.json'))
const regexes = fixture.regexes.map((s) => new RegExp(s))
const exact = new Set(fixture.exactLocations)

const routerSrc = read('../src/router/index.js')
const routes = [...routerSrc.matchAll(/\{\s*path:\s*'([^']+)'/g)]
  .map((m) => m[1])
  .filter((p) => !p.includes('pathMatch'))

const covered = (path) => exact.has(path) || regexes.some((re) => re.test(path))
// 路由模板 → 样例真实路径（:key 等参数段换成一段样例）
const sample = (route) => route.replace(/:[^/]+/g, 'sample123')

test('router 路由枚举完整（防解析失效假绿）', () => {
  assert.ok(routes.length >= 70, `应枚举到 70+ 条路由，实际 ${routes.length}`)
  for (const p of ['/', '/login', '/zhiyu/learn', '/zhiyu/notes/:key', '/notes/:key', '/ai']) {
    assert.ok(routes.includes(p), `router 应含 ${p}`)
  }
})

test('每条前端路由都被 nginx 清单覆盖（直达/刷新不 404）', () => {
  const missing = routes.filter((r) => !covered(sample(r)))
  assert.deepEqual(missing, [],
    `这些路由没进 fixtures/nginx-spa-routes.json（及服务器 cache-404.conf）正则：${missing.join(', ')}`)
  // 带尾斜杠的直达也要覆盖（/zhiyu 本身是精确 location，除外）
  const missingSlash = routes
    .filter((r) => r !== '/' && r !== '/zhiyu')
    .filter((r) => !covered(sample(r) + '/'))
  assert.deepEqual(missingSlash, [], `尾斜杠未覆盖：${missingSlash.join(', ')}`)
})

// 拆正则顶层分支：^/(a|b(/.*)?)/?$ 或 ^/zhiyu/(...)/?$ → { prefix, alts }
function parseRegex(src) {
  const m = src.match(/^\^(\/zhiyu\/|\/)\((.*)\)\/\?\$$/)
  assert.ok(m, `正则形态变了，守卫需同步更新解析：${src}`)
  const alts = []
  let depth = 0, cur = ''
  for (const ch of m[2]) {
    if (ch === '(') depth++
    if (ch === ')') depth--
    if (ch === '|' && depth === 0) { alts.push(cur); cur = '' } else cur += ch
  }
  alts.push(cur)
  return { prefix: m[1], alts }
}

test('清单无已删路由（每个正则分支都对应真实路由）', () => {
  for (const src of fixture.regexes) {
    const { prefix, alts } = parseRegex(src)
    for (const alt of alts) {
      const base = alt.replace(/\(\/\.\*\)\?$/, '').replace(/\/\[\^\/\]\+$/, '')
      const basePath = prefix + base
      const hasExact = routes.includes(basePath)
      const hasDeeper = routes.some((r) => r.startsWith(basePath + '/'))
      if (alt.endsWith('(/.*)?')) {
        // /zhiyu/user 这类只有子路由、无自身路由的基座也合法
        assert.ok(hasDeeper,
          `${alt} 用了 (/.*)? 却无对应子路由（${basePath}），路由删了正则没删？`)
      } else if (alt.endsWith('/[^/]+')) {
        assert.ok(hasDeeper, `${alt} 无对应参数路由（${basePath}/:param）`)
      } else {
        assert.ok(hasExact, `${alt} 对应的 ${basePath} 已不在 router 里，清单有已删路由`)
      }
    }
  }
})

test('未知路径不被正则误放行（真 404 不被架空）', () => {
  for (const p of ['/no-such-page', '/zhiyu/no-such', '/zhiyu/learnx', '/featuresx', '/zhiyu/adminx']) {
    assert.ok(!covered(p), `${p} 不应被已知路由正则放行`)
  }
})

test('DEPLOY.md 指明清单与守卫（改路由的人找得到同步口径）', () => {
  const deploy = read('../../DEPLOY.md')
  assert.ok(deploy.includes('nginx-spa-routes.json'), 'DEPLOY.md 应提 fixtures/nginx-spa-routes.json')
  assert.ok(deploy.includes('webNginxSpaRoutes1231'), 'DEPLOY.md 应提守卫测试名')
})

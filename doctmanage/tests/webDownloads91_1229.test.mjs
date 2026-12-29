// 官网首页/下载页/更新日志复走守卫（2026-12-29，build94 同步批）：
// ①三页下载信息唯一来源 version.json，不许写死 apk 文件名/旧版本号；
// ②Windows 旧版必须明说（winStale），不顶手机版号装新；
// ③首页数字没拉到显 — 不装 0；④更新日志静态首条 = package.json = 仓内
// downloads 副本版本（发版同步漏一处即红）；⑤下载按钮真指向当前包。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const read = (p) => readFileSync(join(root, p), 'utf8')
const home = read('src/views/Home.vue')
const dl = read('src/views/Download.vue')
const cl = read('src/views/Changelog.vue')
const pkg = JSON.parse(read('package.json'))
const ver = JSON.parse(readFileSync(join(root, '..', 'downloads', 'version.json'), 'utf8'))

test('三页都读 version.json 唯一来源', () => {
  for (const [name, src] of [['Home', home], ['Download', dl], ['Changelog', cl]]) {
    assert.match(src, /fetchVersionInfo/, name)
  }
})

test('不写死 apk 文件名', () => {
  for (const src of [home, dl, cl]) {
    assert.doesNotMatch(src, /zhiyu-flutter-v\d+\.apk/)
  }
})

test('下载按钮绑当前包地址', () => {
  assert.match(dl, /:href="androidUrl \|\| undefined"/)
  assert.match(home, /:href="androidUrl"/)
  assert.equal(ver.apk_url.endsWith(`zhiyu-flutter-v${ver.build.android}.apk`), true)
})

test('Windows 旧版明说', () => {
  assert.match(dl, /isWinStale/)
  assert.match(dl, /这是旧版安装包/)
  assert.match(home, /旧版安装包/)
})

test('首页数字没拉到不装 0', () => {
  assert.match(home, /statsFailed \|\| !statsLoaded \? '—'/)
})

test('更新日志首条与 package.json、downloads 副本同版', () => {
  const m = cl.match(/version:\s*'([^']+)',\s*date:/)
  assert.ok(m, '日志首条可解析')
  assert.equal(m[1], pkg.version)
  assert.equal(pkg.version, ver.version)
})

test('buildInfo 注释不滞留旧 build/版号', () => {
  const bi = read('src/buildInfo.js')
  assert.doesNotMatch(bi, /Flutter build 9[123]|手机 build 9[123]|v1\.17\.[678]/)
  assert.match(bi, new RegExp(`Flutter build ${ver.build.android}`))
})

test('日志页手机「最新」徽章不被时间线圆点压住', () => {
  const media = cl.slice(cl.indexOf('@media (max-width: 720px)'))
  assert.match(media, /\.tl-ver\s*\{[^}]*flex-wrap:\s*wrap/)
})

test('下载页手机上安卓卡不被 iOS 占位与旧版 Windows 长文压到最后', () => {
  const media = dl.slice(dl.indexOf('@media (max-width: 800px)'))
  // DOM 顺序 网页/iOS/Windows/Android；手机 2×2 须把 Android 提到第二格
  assert.match(media, /\.plat-card:nth-child\(4\)\s*\{[^}]*order:\s*2/)
  assert.match(media, /\.plat-card:nth-child\(2\)\s*\{[^}]*order:\s*4/)
})

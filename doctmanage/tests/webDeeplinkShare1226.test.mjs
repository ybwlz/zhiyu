// 2026-12-26 网页分享深链落地：分享页「在 App 打开」+ 复制链接形态
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('深链工具：zhiyu:// 形态与 App 解析口一致（notes/series）', async () => {
  const m = await import('../src/utils/openInApp.js')
  assert.equal(m.appDeepLink('note', 'AbC123'), 'zhiyu://notes/AbC123')
  assert.equal(m.appDeepLink('series', 42), 'zhiyu://series/42')
  assert.equal(m.shareUrl('note', 'AbC123'),
    'https://www.zhiyur.cn/zhiyu/notes/AbC123')
  assert.equal(m.shareUrl('series', 42),
    'https://www.zhiyur.cn/zhiyu/series/42')
  assert.equal(m.appDeepLink('note', ''), '')
  assert.equal(m.appDeepLink('note', 'a/b'), '', '非法 key 不拼深链')
})

test('唤起失败给下载去处不卡死：超时且页面仍可见才提示', async () => {
  const m = await import('../src/utils/openInApp.js')
  assert.equal(typeof m.tryOpenApp, 'function')
  const src = read('src/utils/openInApp.js')
  assert.ok(src.includes('visibilitychange') || src.includes('document.hidden'),
    '切到 App 后回来不许误报没装')
  assert.ok(src.includes('/download'), '没装 App 要给下载去处')
})

test('只在手机浏览器显「在 App 打开」，桌面不添乱', async () => {
  const m = await import('../src/utils/openInApp.js')
  assert.equal(m.isMobileBrowser('Mozilla/5.0 (Linux; Android 14)'), true)
  assert.equal(m.isMobileBrowser('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0)'), true)
  assert.equal(m.isMobileBrowser('Mozilla/5.0 (Windows NT 10.0; Win64)'), false)
})

test('阅读页/合集页挂分享条：公开才复制链接，私密先提醒不发', () => {
  const reader = read('src/views/NoteReader.vue')
  assert.ok(reader.includes('OpenInAppBar'), '阅读页要挂在 App 打开条')
  assert.ok(reader.includes('doc.public_id'), '分享链接用 public_id 形态')
  const series = read('src/views/Series.vue')
  assert.ok(series.includes('OpenInAppBar'), '合集详情要挂在 App 打开条')
  const bar = read('src/components/OpenInAppBar.vue')
  assert.ok(bar.includes('在 App 打开'))
  assert.ok(bar.includes('复制链接'))
  assert.ok(bar.includes('isMobileBrowser'), '桌面不显示唤起按钮')
})

test('well-known 静态文件在 public 下（nginx 直出，免登录）', () => {
  const a = JSON.parse(read('public/.well-known/assetlinks.json'))
  assert.equal(a[0].target.package_name, 'cn.zhiyur.zhiyu')
  assert.ok(a[0].target.sha256_cert_fingerprints[0]
    .startsWith('CF:BD:B1:7F'))
  const s = JSON.parse(read('public/.well-known/apple-app-site-association'))
  const paths = s.applinks.details[0].components.map(c => c['/'])
  assert.ok(paths.includes('/zhiyu/notes/*'))
  assert.ok(!paths.includes('/*'), '不吞全站')
})

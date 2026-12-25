// 2026-12-26 网页 Profile/官网/消息文件卡遗留
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { attachmentInfo } from '../src/utils/attachmentPreview.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('Profile：签名是左对齐毛玻璃胶囊+前置图标，自己主页显示 home_signature', () => {
  const s = read('src/views/Profile.vue')
  assert.ok(s.includes('home_signature'), '自己主页要显示 App 里设的签名 home_signature')
  assert.ok(s.includes('sig-capsule'), '签名要做成胶囊，不再裸文字')
  assert.match(s, /\.sig-capsule\s*\{[^}]*backdrop-filter/, '胶囊要毛玻璃')
  assert.match(s, /\.sig-capsule\s*\{[^}]*border-radius:\s*999px/, '胶囊圆角')
})

test('Profile：足迹/成就空态收起，不摆空架子', () => {
  const s = read('src/views/Profile.vue')
  assert.match(s, /v-if="heatActiveDays > 0"[^>]*class="heat-grid-wrap"|class="heat-grid-wrap"[^>]*v-if="heatActiveDays > 0"/,
    '足迹为空时不渲染整面空格子')
  assert.ok(s.includes('achCollapsed') || s.includes('earnedTiers === 0'),
    '成就一个没获得时收起成一行，不摆整墙灰卡')
})

test('Profile：玄黑下封面罩暗，不整块发亮突兀', () => {
  const s = read('src/views/Profile.vue')
  assert.match(s, /data-theme='black'\][^{]*\.profile-hero\.has-cover::after|data-theme="black"\][^{]*\.profile-hero\.has-cover::after/,
    '玄黑主题要给封面更强的罩暗渐变')
})

test('官网 hero：不用旧暖纸截图冒充现状，图注如实', () => {
  const s = read('src/views/Home.vue')
  assert.ok(!s.includes('shot-digest.jpg'), '旧暖纸实拍图要换掉')
  assert.ok(!s.includes('实拍 · 每日简报'), '图注不能再称旧图为实拍现状')
})

test('消息文件卡：点开预览复用附件口径，签名链接原样不拼错', () => {
  const s = read('src/views/Messages.vue')
  assert.ok(s.includes('attachmentInfo'), '消息文件卡要用统一附件解析')
  assert.ok(s.includes('filePreview'), '要有文件预览层')
  assert.match(s, /点击预览/, '可预览文件卡文案要明说点击预览')
  assert.match(s, /不支持在线预览|下载后查看/, '不能预览的类型要明说')
  // 签名 URL 原样保留
  const info = attachmentInfo('/uploads/chat/aaa111.pdf?exp=9999999999&sig=SIGPDF')
  assert.equal(info.url, '/uploads/chat/aaa111.pdf?exp=9999999999&sig=SIGPDF')
  assert.equal(info.kind, 'document')
})

test('附件口径：消息文件按文件名判类型（存储名无扩展名时也不误判）', () => {
  const info = attachmentInfo('/uploads/chat/aaa111?exp=1&sig=x', '讲义.pdf')
  assert.equal(info.kind, 'document')
  assert.equal(info.url, '/uploads/chat/aaa111?exp=1&sig=x')
  assert.equal(attachmentInfo('/uploads/chat/b.txt?exp=1&sig=x', '提纲.txt').kind, 'text')
  assert.equal(attachmentInfo('/uploads/chat/c.zip?exp=1&sig=x', '资料.zip').previewable, false)
})

test('下载页：版本/安卓包/校验和以 version.json+checksums 为准，兜底不指向旧包', () => {
  const s = read('src/views/Download.vue')
  assert.ok(s.includes('version.json') && s.includes('checksums.json'))
  assert.ok(!/zhiyu-flutter-v(?!84)\d+\.apk/.test(s), '兜底安卓包不能指向已下线旧版')
})

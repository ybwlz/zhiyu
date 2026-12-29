import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import { join } from 'node:path'

// 官网游客三走（2026-12-30）：登出当游客走首页/下载/登录/广场/阅读器/
// 排行榜/标签/他人主页/通知深链。走查真问题：
// ① 话题后端 2026-12-12 已下线（/api/topics 404），网页还留导航入口+整页，
//    游客/登录用户点进去只看到假空态「还没有话题」，发话题也发不出去。
// ② 游客读公开笔记，阅读器还去拉需登录的云端阅读进度（注定 401）；
//    全局浮层在游客态也拉 /pet（注定 401）。
// ③ 他人主页各 tab 加载失败被吞成空数组：tab 计数装 0、空态装「这里还空空的」。
// ④ 广场游客发笔记唤登录不带回跳，登录完回不到广场。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('话题死页下线：导航无入口、旧链重定向广场、不再有 Topics 页', () => {
  assert.doesNotMatch(read('components/NavBar.vue'), /\/zhiyu\/topics/, 'NavBar 不许留话题入口')
  assert.doesNotMatch(read('shells/app/AppShell.vue'), /\/zhiyu\/topics/, 'AppShell 不许留话题入口')
  const router = read('router/index.js')
  assert.match(router, /path: '\/zhiyu\/topics', redirect: '\/zhiyu\/notes'/, '旧话题链须落到可用广场')
  assert.doesNotMatch(router, /views\/Topics\.vue/, '路由不许再挂话题页')
  assert.equal(existsSync(join(SRC, 'views/Topics.vue')), false, 'Topics.vue 应删除')
})

test('游客阅读器不发注定 401 的云端进度请求（走本地进度）', () => {
  const s = read('views/NoteReader.vue')
  assert.match(s, /if \(auth\.isLogin\) \{\s*try \{\s*const r = await api\.get\('\/reading-progress'/,
    '云端阅读进度只在登录后拉')
})

test('游客全局浮层不发注定 401 的 /pet 请求', () => {
  const s = read('components/ToolBall.vue')
  assert.match(s, /async loadPet\(\) \{\s*if \(!localStorage\.getItem\('kb_token'\)\)/,
    '没登录不拉宠物')
})

test('他人主页 tab 加载失败明说可重试，不装 0 不装空', () => {
  const s = read('views/Profile.vue')
  assert.match(s, /tabErrors/, '须记各 tab 加载失败')
  assert.match(s, /没加载出来/, '失败须明说')
  assert.doesNotMatch(s, /catch \(e\) \{ lists\.value\[t\] = \[\] \}/, '失败不许吞成空数组装没数据')
})

test('广场游客发笔记唤登录带回跳且文案对动作', () => {
  const s = read('views/NotesSquare.vue')
  assert.doesNotMatch(s, /if \(!this\.me\) \{ toast\.warning\('请先登录'\); this\.\$router\.push\('\/login'\); return \}/,
    '发笔记唤登录不许无回跳')
  assert.match(s, /if \(!this\.me\) \{ this\.requireLogin\('发布笔记'\); return \}/)
})

test('通知深链游客：登录引导且不发通知请求（防回退）', () => {
  const s = read('views/Notifications.vue')
  assert.match(s, /登录后查看通知/)
  assert.match(s, /if \(!auth\.isLogin\) \{ loading\.value = false; return \}/)
})

test('全站无 ElMessage 直调（防回退）', () => {
  for (const p of ['views/Home.vue', 'views/Download.vue', 'views/Login.vue',
    'views/NotesSquare.vue', 'views/NoteReader.vue', 'views/Rankings.vue',
    'views/Profile.vue', 'views/Changelog.vue', 'views/TagManage.vue']) {
    assert.doesNotMatch(read(p), /ElMessage/, p + ' 不许直调 ElMessage')
  }
})

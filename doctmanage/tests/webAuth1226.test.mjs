// 2026-12-26 网页登录/注册/找回/会话过期深走回归。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const L = () => read('src/views/Login.vue')
const A = () => read('src/utils/api.js')
const S = () => read('src/stores/auth.js')
const R = () => read('src/router/index.js')
const APP = () => read('src/App.vue')

test('redirect 只认站内 /zhiyu，站外/协议相对/反斜杠一律回官网', async () => {
  const { safeRedirect } = await import('../src/utils/webAuth.js')
  assert.equal(safeRedirect('/zhiyu/learn'), '/zhiyu/learn')
  assert.equal(safeRedirect('/zhiyu'), '/zhiyu')
  assert.equal(safeRedirect('/zhiyu/notes/abc?x=1#y'), '/zhiyu/notes/abc?x=1#y')
  for (const bad of ['https://evil.com', '//evil.com', '/zhiyu//evil.com', '/zhiyu\\evil', '\\\\evil.com', '/login', '', null, 42, '/zhiyu/%0ahttps://evil.com'])
    assert.equal(safeRedirect(bad), '/', String(bad))
})

test('401 会话过期：凭证接口不误伤，其余接口通知全站明说跳登录带回跳', async () => {
  const { isCredentialUrl } = await import('../src/utils/webAuth.js')
  for (const u of ['/auth/login', '/auth/code-login', '/auth/register', '/auth/send-code', '/auth/reset-password', '/auth/captcha'])
    assert.equal(isCredentialUrl(u), true, u)
  for (const u of ['/auth/me', '/docs', '/messages', undefined])
    assert.equal(isCredentialUrl(u), false, String(u))
  assert.ok(A().includes('zhiyu:session-expired'), 'api 401 应发会话过期事件，不能只清 localStorage 静默装空')
  assert.ok(APP().includes('zhiyu:session-expired'), 'App 应接会话过期：清登录态+明说+跳登录带回跳')
  assert.ok(APP().includes('登录过期了'), '过期要明说人话')
})

test('fetchMe 只有 401 才清登录态，断网不把人登出；多标签页登出同步', () => {
  const s = S()
  assert.ok(s.includes("e?.response?.status === 401") || s.includes('status === 401'), 'fetchMe 应只在 401 清态')
  assert.ok(APP().includes("'storage'") || APP().includes('"storage"'), '应监听 storage 同步多标签页登录/登出')
})

test('密码登录连错出图形验证码：有图可换、能填、随登录提交', () => {
  const l = L()
  assert.ok(l.includes('captcha_required'), '应处理后端 captcha_required')
  assert.ok(l.includes('/auth/captcha'), '应拉图形验证码')
  assert.ok(l.includes('captcha_id') && l.includes('换一张'), '验证码图可点击换一张')
  assert.ok(S().includes('captcha'), 'auth.login 应透传验证码')
})

test('防连点：回车/连点不重复提交登录、发码、重置', () => {
  const l = L()
  assert.ok(/if \(loading\.value\) return/.test(l), '登录缺重入守卫')
  assert.ok(/if \(sending\.value \|\| countdown\.value > 0\) return/.test(l), '发码缺重入守卫')
  assert.ok(/if \(resetting\.value\) return/.test(l), '重置缺重入守卫')
  assert.ok(/if \(resetSending\.value \|\| resetCountdown\.value > 0\) return/.test(l), '重置发码缺重入守卫')
})

test('验证码没发出去不假报已发送；码过期/次数过多立刻可重发', () => {
  const l = L()
  assert.ok(l.includes('sent === false') || l.includes('!res.sent'), '应核 send-code 的 sent')
  assert.ok(l.includes('没发出去'), '发失败要明说')
  assert.ok(l.includes('验证码已过期') && l.includes('countdown.value = 0'), '码死了应解除倒计时可重发')
})

test('找回密码做成页面内表单不用大弹窗；预填只认邮箱；重置明说其他设备下线', () => {
  const l = L()
  assert.ok(!l.includes('忘记密码弹窗'), '找回密码不许塞大弹窗')
  assert.ok(l.includes('返回登录'), '找回页应有返回去处')
  assert.ok(l.includes('其他设备已下线'), '重置后旧会话全失效要明说')
})

test('输入体验：验证码数字键盘+自动填充、邮箱/密码 autocomplete、码去空格', () => {
  const l = L()
  assert.ok(l.includes('one-time-code'), '验证码应支持短信/邮件自动填充')
  assert.ok(l.includes('inputmode'), '验证码应唤起数字键盘')
  assert.ok(l.includes('current-password') && l.includes('new-password'), '密码应标 autocomplete')
  assert.ok(l.includes('.code.trim()') || l.includes('code: emailForm.value.code.trim()'), '验证码应去首尾空格')
})

test('错误文案走 humanError：断网/英文码不原样糊脸', () => {
  const l = L()
  assert.ok(l.includes('humanError'), '登录页错误应翻人话')
  assert.ok(!l.includes("e?.response?.data?.error || '登录失败'"), '不许再直显后端原文兜底')
})

test('注册口径明说：首次邮箱登录自动建号，不用单独注册', () => {
  assert.ok(L().includes('自动建号') || L().includes('自动创建账号'), '应明说首次登录即注册')
})

test('路由守卫：复习页需要登录（原被注释吞掉），redirect 走安全校验', () => {
  const r = R()
  assert.ok(r.includes("'/zhiyu/review',"), 'review 应在需登录清单里且不在注释里')
  assert.ok(r.includes('safeRedirect'), '守卫 redirect 应走 safeRedirect')
})

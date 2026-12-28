import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { searchSettings } from '../src/utils/webSettings.js'
import { notiTarget } from '../src/utils/notiText.js'

const vue = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')

test('隐私开关防连点且加载失败明说', () => {
  assert.ok(vue.includes('privSaving'), '隐私开关有保存中状态防连点')
  assert.ok(/togglePriv\(key\) \{\s*\n\s*if \(this\.privSaving/.test(vue), '连点直接挡')
  const privSection = vue.slice(vue.indexOf("section === 'privacy'"), vue.indexOf("section === 'notifications'"))
  assert.ok(privSection.includes('accountLoadError'), '隐私页加载失败明说，不拿旧值冒充')
})

test('私信权限保存失败回滚，不假成功', () => {
  assert.ok(vue.includes('dmSaved'), '保存前记真正生效的旧值')
  assert.ok(/catch[\s\S]{0,300}privacy\.dm_permission = this\.dmSaved/.test(vue), '失败恢复原选项')
})

test('无密码注销验证码走专用接口，不用脱敏邮箱', () => {
  assert.ok(vue.includes('/user/cancel-account/send-code'), '调服务端发码接口')
  assert.ok(!vue.includes("mail.includes('*')"), '不再拿脱敏邮箱判断')
})

test('通知偏好含关注类别', () => {
  assert.ok(vue.includes("key: 'follow'"), '关注开关行')
  assert.ok(/notifPrefs: \{[^}]*follow: true/.test(vue), '默认开')
})

test('搜索设置能搜到 AI 记忆', () => {
  assert.ok(searchSettings('AI 记忆').some(e => e.path === '/zhiyu/ai-memory'))
  assert.ok(searchSettings('记忆').some(e => e.path === '/zhiyu/ai-memory'))
})

test('关注通知点开去对方主页', () => {
  // 跳转统一到 notiTarget（遗留组八）：接口只给 actor_public_id 也要能跳
  assert.equal(notiTarget({ type: 'follow', actor_public_id: 'u9' }), '/zhiyu/user/u9')
})

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  searchSettings, normalizeTypeset, clampFontSize, normalizeLanguage, LANGUAGE_OPTIONS,
} from '../src/utils/webSettings.js'

const settingsVue = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')

test('搜索设置覆盖子项词并直达子页', () => {
  const hit = (q) => searchSettings(q).map(e => e.section || e.path)
  assert.ok(hit('字体').includes('appearance'), '字体→外观')
  assert.ok(hit('字号').includes('appearance'))
  assert.ok(hit('行距').includes('appearance'))
  assert.ok(hit('主题').includes('appearance'))
  assert.ok(hit('密码').includes('account-password'), '密码→密码子页')
  assert.ok(hit('邮箱').includes('account-email'), '邮箱→邮箱子页')
  assert.ok(hit('资料').includes('account-profile'))
  assert.ok(hit('头像').includes('account-profile'))
  assert.ok(hit('通知').length > 0, '通知能搜到')
  assert.ok(hit('私信').includes('privacy'))
  assert.ok(hit('语言').includes('language'), '语言→语言子页')
  assert.ok(hit('注销').includes('account-cancel'))
  assert.equal(searchSettings('不存在的东西xyz').length, 0)
  assert.equal(searchSettings('').length, 0)
})

test('阅读排版归一化与阅读页同一口径（zhiyu_reader_typeset）', () => {
  assert.deepEqual(normalizeTypeset(null), { fs: 15.5, lh: 2, font: 'sans', bg: 'paper', brightness: 100 })
  assert.equal(normalizeTypeset({ fs: 99 }).fs, 19)
  assert.equal(normalizeTypeset({ fs: 1 }).fs, 13.5)
  assert.equal(normalizeTypeset({ fs: 16, font: 'serif', bg: 'dark', lh: 2.3, brightness: 30 }).brightness, 60)
  assert.equal(normalizeTypeset({ fs: 16, font: 'x', bg: 'y' }).font, 'sans')
  assert.equal(clampFontSize(20), 19)
  const util = readFileSync(new URL('../src/utils/webSettings.js', import.meta.url), 'utf8')
  assert.ok(util.includes("READER_TYPESET_KEY = 'zhiyu_reader_typeset'"), '与阅读页同一份本地排版')
  assert.ok(settingsVue.includes('saveTypeset'), '设置页经 saveTypeset 落盘')
})

test('语言三档：中文/English/跟随系统，非法值回跟随系统', () => {
  assert.deepEqual(LANGUAGE_OPTIONS.map(o => o.id), ['system', 'zh', 'en'])
  assert.equal(normalizeLanguage('en'), 'en')
  assert.equal(normalizeLanguage('xx'), 'system')
})

test('账号拆子页：资料/邮箱/密码/注销各自整页，入口行进子页', () => {
  for (const s of ['account-profile', 'account-email', 'account-password', 'account-cancel', 'language']) {
    assert.ok(settingsVue.includes(`section === '${s}'`), `缺子页 ${s}`)
  }
  assert.ok(settingsVue.includes(':placeholder="$t(\'搜索设置\')"'))
  assert.ok(settingsVue.includes('/user/cancel-account'), '注销接真接口')
  assert.ok(settingsVue.includes('退出登录'))
})

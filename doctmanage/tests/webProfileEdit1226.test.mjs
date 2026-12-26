// 2026-12-26 网页编辑资料/头像/账号安全走查
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('签名可在网页编辑：编辑资料与设置资料都有 home_signature 字段并保存', async () => {
  const ep = read('src/views/EditProfile.vue')
  const st = read('src/views/Settings.vue')
  assert.ok(ep.includes('home_signature'), '编辑资料页要有签名')
  assert.ok(ep.includes('maxlength="40"'), '签名上限 40 字（后端口径）')
  assert.ok(st.includes('home_signature'), '设置-个人资料也要有签名，两处口径一致')
  const auth = read('src/stores/auth.js')
  assert.ok(auth.includes("'home_signature'"), '保存后本地用户要同步签名')
})

test('编辑资料加载失败不摆空表单让人覆盖、保存失败留输入明说原因', () => {
  const ep = read('src/views/EditProfile.vue')
  assert.ok(ep.includes('loadError'), '加载失败要有失败态')
  assert.ok(ep.includes('重新加载'), '失败态要能重试')
  assert.ok(ep.includes('humanError'), '保存/上传失败要把后端人话原因说出来')
  assert.ok(ep.includes('validateNickname'), '昵称要按 2–32 校验')
  assert.ok(ep.includes('validateBirthday'), '生日要校验不能填未来（文案在 profileEdit 工具里）')
})

test('头像历史：选中只预览、点完成才换、删历史只删历史', () => {
  const ep = read('src/views/EditProfile.vue')
  assert.ok(ep.includes('avatar_history'), '要读后端头像历史')
  assert.ok(ep.includes('selectedAvatar'), '点历史头像先选中预览')
  assert.ok(ep.includes('完成换上'), '点完成才真正换上')
  assert.ok(ep.includes('/user/avatar/apply'), '完成走 apply 接口')
  assert.ok(ep.includes('/user/avatar/history'), '删历史走 DELETE history 接口')
  assert.ok(ep.includes('只删历史'), '删历史要明说不动当前头像')
  assert.ok(ep.includes('使用中'), '当前头像要标记')
})

test('头像裁剪框偏移与预览一致、上传防连点', () => {
  const crop = read('src/components/AvatarCrop.vue')
  assert.ok(!crop.includes('(10 - this.cssX)'), '裁剪原点不能是写死的 10（框左缘是 50，预览与结果错位）')
  assert.ok(crop.includes('boxLeft'), '裁剪原点要按框位置算')
  const ep = read('src/views/EditProfile.vue')
  assert.ok(ep.includes('uploadingAvatar'), '头像上传中要防连点')
})

test('账号安全：改密文案与后端一致、三子页防连点、ID 不可修改口径纠正', () => {
  const st = read('src/views/Settings.vue')
  assert.ok(!st.includes('其他设备上的登录不会被踢下线'), '后端改密会踢其他设备，文案不能说反')
  assert.ok(st.includes('其他设备会被退出'), '要明说其他设备会被退出')
  for (const k of ['savingProfile', 'savingEmail', 'savingPwd', 'savingId']) {
    assert.ok(st.includes(k), k + ' 防连点状态要有')
  }
  const ep = read('src/views/EditProfile.vue')
  assert.ok(!ep.includes('（不可修改）'), 'ID 每月可改一次，不能写不可修改')
  assert.ok(ep.includes('/zhiyu/settings/account-id'), '编辑资料要给改 ID 去处')
})

test('换邮箱成功不能把脱敏邮箱存成本人邮箱（注销验证码会发到假地址）', () => {
  const st = read('src/views/Settings.vue')
  assert.ok(!st.includes('this.auth.user.email = r.data.email'), '后端回的是脱敏邮箱，不能覆盖 auth.user.email')
})

test('资料校验纯逻辑', async () => {
  const m = await import('../src/utils/profileEdit.js')
  assert.equal(m.validateNickname(''), '昵称不能为空')
  assert.ok(m.validateNickname('a').includes('2'))
  assert.equal(m.validateNickname('阿明'), '')
  assert.ok(m.validateBirthday('2999-01-01').includes('不能晚于今天'))
  assert.equal(m.validateBirthday('2000-01-01'), '')
  assert.equal(m.validateBirthday(''), '')
  assert.ok(m.validateUsername('ab').includes('3'))
  assert.ok(m.validateUsername('a b').includes('字母'))
  assert.equal(m.validateUsername('abc_1'), '')
  assert.equal(m.humanError({ response: { data: { error: 'bad_request' } } }, '上传失败'), '上传失败')
  assert.equal(m.humanError({ response: { data: { error: '头像图片不能超过 2MB' } } }, '上传失败'), '头像图片不能超过 2MB')
  assert.equal(m.humanError({}, '保存失败'), '保存失败')
})

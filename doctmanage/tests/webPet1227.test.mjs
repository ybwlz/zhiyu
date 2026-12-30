// 2026-12-27 网页宠物走查契约（对照 App 五项菜单/性格/心情/喂养记录）：
// 加载失败不装空给重试、喂食/互动 fed=0 不假成功、解锁差多少明说、
// 防连点、改名/性格失败保留输入、自定义性格网页能改（接口已有不推 App）、
// 专注/睡眠/聊天入口齐、气泡贴着宠物、已喂食禁用态可读。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('纯函数：解锁差额、fed 结果话术、性格校验、进度话术', async () => {
  const u = await import('../src/utils/webPet.js')
  assert.equal(u.unlockShortfall({ unlock_coins: 600 }, 450), 150)
  assert.equal(u.unlockShortfall({ unlock_coins: 600 }, 600), 0)
  assert.equal(u.unlockShortfall({ unlock_coins: 600 }, undefined), 600)
  assert.match(u.checkinMsg(5), /喂好/)
  assert.match(u.checkinMsg(0), /已经喂过/)
  assert.match(u.interactMsg('tap', 2), /亲密度/)
  assert.match(u.interactMsg('tap', 0), /这一小时/)
  assert.match(u.interactMsg('focus', 0), /专注/)
  assert.match(u.interactMsg('sleep', 2), /睡/)
  assert.equal(u.personalityError(''), '先写一句性格描述')
  assert.equal(u.personalityError('x'.repeat(501)), '性格描述太长了，500 字以内')
  assert.equal(u.personalityError(' 温柔一点 '), '')
  assert.match(u.intimacyLine({ intimacy: 20, intimacy_level: 1, next_intimacy_at: 30 }), /再攒 10 点/)
  assert.match(u.intimacyLine({ intimacy: 300, intimacy_level: 5, next_intimacy_at: null }), /最亲/)
  assert.match(u.growthLine({ growth: 40, next_stage_at: 100 }), /再攒 60 点/)
  assert.match(u.growthLine({ growth: 320, next_stage_at: null }), /成熟/)
})

test('宠物页：加载失败不装空、给重试', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(p.includes('loadError'), '有加载失败态')
  assert.ok(p.includes('宠物没加载出来'), '失败明说')
  assert.ok(/:cta-text="\$t\('重试'\)"[^>]*@cta="load"/.test(p), '重试按钮真重拉')
})

test('宠物页：防连点 + fed=0 不假成功', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(p.includes('busy'), '有 busy 守卫')
  assert.ok(/if \(busy\.value\) return/.test(p), '动作入口挡连点')
  assert.ok(p.includes('checkinMsg'), '喂食按 fed 说话')
  assert.ok(p.includes('interactMsg'), '互动按 fed 说话')
  assert.ok(!p.includes("'摸摸成功，亲密度涨了'"), '不再无条件假成功')
})

test('宠物页：五项齐（喂食/专注/睡眠/聊天）+ 气泡贴宠物', () => {
  const p = read('src/views/Pet.vue')
  for (const label of ['喂食', '专注', '睡眠', '聊天']) assert.ok(p.includes(label), label)
  assert.ok(p.includes("interact('focus')") || p.includes('interactKind'), '专注走 interact 接口')
  assert.ok(p.includes('/zhiyu/ai'), '聊天去 AI 页')
  assert.ok(p.includes('pet-bubble'), '有贴着宠物的气泡')
  assert.ok(/pet-stage[\s\S]{0,400}pet-bubble/.test(p), '气泡与宠物同容器不脱离')
})

test('宠物页：解锁差多少明说、够了才确认', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(p.includes('unlockShortfall'), '算差额')
  assert.ok(p.includes('还差'), '差额明说')
  assert.ok(p.includes('/zhiyu/mall'), '不够时指去商城赚币')
})

test('宠物页：自定义性格网页可改、失败保留输入', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(p.includes("preset: 'custom'"), '自定义性格走已有接口')
  assert.ok(!p.includes('细改提示词在手机 App 里'), '不再把已有接口推给 App')
  assert.ok(p.includes('customText'), '有自定义输入框')
  assert.ok(/if \(await act\([\s\S]{0,200}newName\.value = ''/.test(p), '改名成功才清输入')
})

test('宠物页：喂养记录空态 + 心情/成长真实值', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(p.includes('还没有喂养记录'), '记录空态明说')
  assert.ok(p.includes('pet.mood'), '心情真实数据')
  assert.ok(p.includes('growthLine'), '成长进度真实数据')
  assert.ok(p.includes('已喂食'), '已喂食态文案与 App 一致')
})

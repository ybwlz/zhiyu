import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// 服务端下发文案双语（2026-12-31）：后端静态目录下发 *_en，前端英文模式
// 优先选 *_en（serverText），中文模式原样；*_en 为空（用户自创内容/旧
// 服务端）回退词典映射/原文，不译用户内容。
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
Object.defineProperty(globalThis, 'navigator', { value: { language: 'en-US' }, configurable: true })
const { setLanguage, serverText, localized, whenEnReady} = await import('../src/i18n/index.js')
await whenEnReady() // 词典动态加载（2026-12-31），断言英文前先等就绪
globalThis.document = { documentElement: { lang: '' } }

const goods = { name: '导航栏 · 墨滴相连', name_en: 'Nav bar · Ink Link', desc: '一滴墨在五个入口间流动相连', desc_en: 'A drop of ink flows between the five entries, linking them' }
const customPet = { default_name: '我家小狗', default_name_en: '', kind: '自定义', kind_en: '' }

test('英文模式优先服务端 *_en', () => {
  setLanguage('en')
  assert.equal(serverText(goods, 'name'), 'Nav bar · Ink Link')
  assert.equal(serverText(goods, 'desc'), goods.desc_en)
  assert.equal(localized('看图', 'Vision'), 'Vision')
})

test('中文模式原样，不受 *_en 影响', () => {
  setLanguage('zh')
  assert.equal(serverText(goods, 'name'), '导航栏 · 墨滴相连')
  assert.equal(serverText(goods, 'desc'), '一滴墨在五个入口间流动相连')
  assert.equal(localized('看图', 'Vision'), '看图')
})

test('用户自创内容 *_en 为空时回退原文不译', () => {
  setLanguage('en')
  assert.equal(serverText(customPet, 'default_name'), '我家小狗')
  assert.equal(serverText(null, 'name'), '')
  assert.equal(serverText(undefined, 'name'), '')
})

test('旧服务端无 *_en 时回退词典映射', () => {
  setLanguage('en')
  assert.equal(serverText({ name: '团团' }, 'name'), 'Tuantuan')
})

test('关键页走 serverText 选服务端双语字段', () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')
  const mall = read('../src/views/Mall.vue')
  const pet = read('../src/views/Pet.vue')
  const ach = read('../src/views/Achievements.vue')
  const ai = read('../src/views/AiSettings.vue')
  for (const [name, src] of [['Mall', mall], ['Pet', pet], ['Achievements', ach], ['AiSettings', ai]]) {
    assert.ok(src.includes('$st('), `${name} 应使用 $st 选服务端双语字段`)
  }
  assert.ok(mall.includes("$st(g, 'name')") && mall.includes("$st(g, 'desc')"))
  assert.ok(pet.includes("$st(c, 'default_name')") && pet.includes("$st(pet.mood, 'label')"))
  assert.ok(ach.includes("$st(a, 'name')") && ach.includes("$st(data.level, 'title')"))
  assert.ok(ai.includes("$st(m, 'desc')") && ai.includes('capability_labels_en'))
})

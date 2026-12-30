import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'

// 网页英文收尾二：ToolBall 本体全译 + Login 条款弹窗与 LegalPage 同口径
// + 旧译文语境修正（用户/再想想/已撤销/备注，ctx 分 key 不全站误改）
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}
Object.defineProperty(globalThis, 'navigator', { value: { language: 'en-US' }, configurable: true })
const { t, setLanguage, EN, whenEnReady} = await import('../src/i18n/index.js')
await whenEnReady() // 词典动态加载（2026-12-31），断言英文前先等就绪
globalThis.document = { documentElement: { lang: '' } }
const { TERMS_SECTIONS, PRIVACY_SECTIONS } = await import('../src/constants/legal.js')

const unesc = (s) => s.replace(/\\\\/g, '\x00').replace(/\\'/g, "'").replace(/\\"/g, '"').replace(/\\n/g, '\n').replace(/\x00/g, '\\')
const read = (f) => readFileSync(new URL(f, import.meta.url), 'utf8')
const TOOLBALL = '../src/components/ToolBall.vue'
const LOGIN = '../src/views/Login.vue'

test('ToolBall 与 Login 条款弹窗接了翻译层', () => {
  const tb = read(TOOLBALL)
  assert.ok(tb.includes('i18n/index.js'), 'ToolBall 未接翻译层')
  const login = read(LOGIN)
  // 与 LegalPage 同口径：节标题与全部段落都译 + 英文注明以中文版为准
  assert.ok(login.includes('$t(sec.title)'), 'Login 条款节标题未译')
  assert.ok(login.includes('{{ $t(p) }}'), 'Login 条款段落未全部译')
  assert.ok(!/j === 0 \? \$t\(p\) : p|i === 0 \? \$t\(p\) : p/.test(login), 'Login 条款仍有余段中文旧口径')
  assert.ok(login.includes("i18nState.locale === 'en'"), 'Login 条款缺英文注明')
  assert.ok(login.includes('本页为英文译文；如有出入，以中文版为准。'), 'Login 条款注明文案与 LegalPage 不一致')
  const legal = read('../src/views/LegalPage.vue')
  assert.ok(legal.includes('{{ $t(p) }}'), 'LegalPage 段落未全部译')
  assert.ok(!/j === 0 \? \$t\(p\) : p|i === 0 \? \$t\(p\) : p/.test(legal), 'LegalPage 仍有余段中文旧口径')
  assert.ok(legal.includes('本页为英文译文；如有出入，以中文版为准。'), 'LegalPage 注明文案未更新')
})

test('ToolBall/Login 里 $t/t 的中文 key 词典零缺译', () => {
  const missing = []
  for (const f of [TOOLBALL, LOGIN]) {
    const src = read(f)
    for (const m of src.matchAll(/(?:\$t|\bt|\btr)\(\s*'((?:[^'\\]|\\.)*)'/g)) {
      const key = unesc(m[1])
      if (/[一-鿿]/.test(key) && !(key in EN)) missing.push(`${f}: ${key}`)
    }
    for (const m of src.matchAll(/(?:\$t|\bt|\btr)\(\s*"((?:[^"\\]|\\.)*)"/g)) {
      const key = unesc(m[1])
      if (/[一-鿿]/.test(key) && !(key in EN)) missing.push(`${f}: ${key}`)
    }
  }
  assert.deepEqual(missing, [], `缺译 ${missing.length} 条:\n` + missing.slice(0, 40).join('\n'))
})

test('ToolBall 无未译中文字符串残留（注释除外，中文串须是词典 key）', () => {
  let src = read(TOOLBALL)
  src = src.replace(/<!--[\s\S]*?-->/g, '').replace(/\/\*[\s\S]*?\*\//g, '')
  src = src.split('\n').map((l) => l.replace(/(^|\s)\/\/.*$/, '$1')).join('\n')
  const bad = []
  for (const m of src.matchAll(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)) {
    const s = unesc(m[1] ?? m[2] ?? m[3] ?? '')
    // 含 $t( 的是模板表达式属性串，里面的 key 已由缺译扫描覆盖
    if (/[一-鿿]/.test(s) && !(s in EN) && !s.includes('$t(')) bad.push(s.slice(0, 80))
  }
  // 模板裸文本中文（不在引号里）
  const tpl = (src.match(/<template>([\s\S]*?)<\/template>/) || [, ''])[1]
  // 先剥 $t('...') 的 key（属性里嵌套引号不能按普通引号串剥），再剥其余引号串
  let bare = tpl.replace(/\$t\(\s*'(?:[^'\\]|\\.)*'/g, '$t(')
  bare = bare.replace(/'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g, "''")
  for (const line of bare.split('\n')) {
    if (/[一-鿿]/.test(line)) bad.push('裸文本: ' + line.trim().slice(0, 80))
  }
  assert.deepEqual(bad, [], `ToolBall 中文残留:\n` + bad.join('\n'))
})

test('条款全部节标题与全部段落词典零缺译（弹窗与 LegalPage 共用）', () => {
  const missing = []
  for (const secs of [TERMS_SECTIONS, PRIVACY_SECTIONS]) {
    for (const sec of secs) {
      if (!(sec.title in EN)) missing.push('标题: ' + sec.title)
      sec.paras.forEach((p, j) => {
        if (!(p in EN)) missing.push(`段落: ${sec.title} 第 ${j + 1} 段`)
      })
    }
  }
  assert.deepEqual(missing, [])
})

test('词典分片之间无冲突（同 key 不同译文）', async () => {
  const dir = new URL('../src/i18n/', import.meta.url)
  const seen = new Map()
  const conflicts = []
  for (const name of readdirSync(dir).filter((n) => /^en-.*\.js$/.test(n)).sort()) {
    const dict = (await import(new URL(name, dir))).default
    for (const [k, v] of Object.entries(dict)) {
      if (seen.has(k) && seen.get(k) !== v) conflicts.push(`${k}: ${seen.get(k)} vs ${v} (${name})`)
      seen.set(k, v)
    }
  }
  assert.deepEqual(conflicts, [])
})

test('英文词典不含中文残留（专名/语言自称/注销确认词除外）', () => {
  for (const [zh, en] of Object.entries(EN)) {
    const stripped = String(en).replace(/知屿|中文|注销/g, '')
    assert.ok(!/[一-鿿]/.test(stripped), `词典英文含中文: ${zh} -> ${en}`)
  }
})

test('旧译文语境修正：ctx 分 key，中文显示不变', () => {
  setLanguage('en')
  // 用户：广场搜人区 People 保留；管理员表头/筛选、设置角色徽标 User
  assert.equal(t('用户'), 'People')
  assert.equal(t('用户', { ctx: 'admin' }), 'User')
  assert.equal(t('用户', { ctx: 'role' }), 'User')
  // 再想想：普遍是破坏性确认的取消键 Not yet；丢弃草稿处 Keep editing
  assert.equal(t('再想想'), 'Not yet')
  assert.equal(t('再想想', { ctx: 'editing' }), 'Keep editing')
  // 已撤销：两处都是 MCP 接入撤销，Revoked 不是 Undone
  assert.equal(t('已撤销'), 'Revoked')
  // 备注：好友备注 Remark 保留；管理员发币备注 Note
  assert.equal(t('备注'), 'Remark')
  assert.equal(t('备注', { ctx: 'coin' }), 'Note')
  // ctx 未知时回退默认译文，不露 key
  assert.equal(t('用户', { ctx: 'nope' }), 'People')
  setLanguage('zh')
  assert.equal(t('用户', { ctx: 'admin' }), '用户')
  assert.equal(t('再想想', { ctx: 'editing' }), '再想想')
  assert.equal(t('备注', { ctx: 'coin' }), '备注')
})

test('语境分 key 的调用点已落到对应页面（不全站误改）', () => {
  const admin = read('../src/views/AdminPanel.vue')
  assert.ok(!admin.includes("$t('用户')"), 'AdminPanel 仍有裸 用户（会显示 People）')
  assert.ok(admin.includes("$t('用户', { ctx: 'admin' })"), 'AdminPanel 未用 admin ctx')
  assert.ok(admin.includes("$t('备注', { ctx: 'coin' })"), 'AdminPanel 发币备注未用 coin ctx')
  const square = read('../src/views/NotesSquare.vue')
  assert.ok(square.includes("$t('用户')"), 'NotesSquare 搜人区应保留 People')
  const settings = read('../src/views/Settings.vue')
  assert.ok(settings.includes("{ ctx: 'role' }"), 'Settings 角色徽标未用 role ctx')
  const edit = read('../src/views/EditNote.vue')
  assert.ok(edit.includes("tr('再想想', { ctx: 'editing' })"), 'EditNote 丢弃草稿未用 editing ctx')
  const friends = read('../src/views/Friends.vue')
  assert.ok(friends.includes("$t('备注')"), 'Friends 好友备注应保留 Remark')
})

test('ToolBall 关键文案切英文', () => {
  setLanguage('en')
  for (const zh of ['打开 AI 助手', '喂食', '已喂食', '专注', '睡眠', '聊天', '主页', '关闭']) {
    assert.ok(zh in EN, `词典缺: ${zh}`)
    assert.ok(!/[一-鿿]/.test(t(zh)), `${zh} 未译: ${t(zh)}`)
  }
  assert.ok(!/[一-鿿]/.test(t('{name}，长按打开菜单，双击摸它，拖动换位置', { name: 'Momo' })))
  assert.ok(!/[一-鿿]/.test(t('今天还有 {n} 篇待复习', { n: 3 })))
  setLanguage('zh')
  assert.equal(t('打开 AI 助手'), '打开 AI 助手')
})

<script setup>
// 知屿币商城（网站版第四片对齐 App）：分类货架（全部/主题/装扮/宠物/权益）、
// 签到与赚币规则、购买走 /mall/buy（幂等）、已拥有可装备/卸下、我的物品、账单中文。
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { t as tr, serverText as st } from '@/i18n/index.js'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import toast from '@/utils/toast.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'
import PetFigure from '@/components/PetFigure.vue'
import { MALL_CATEGORIES, goodsAction, goodsCover, petCompanionAction, myItemAction, filterPinNotes, pinSubmitState, filterGoods, filterCompanions, earnRuleAction, detailBalanceText } from '@/utils/webSync4.js'
import { applyTheme, themeState } from '@/design/theme.js'
import { applyNavStyle, navStyleState } from '@/design/navStyle.js'
import { netErrorText, isUncertainResult, onNetRecovered } from '@/utils/netState.js'

const router = useRouter()
const auth = useAuthStore()
const home = ref(null)
const myItems = ref([])
const bills = ref([])
const loading = ref(true)
const busy = ref(false)
const cat = ref('全部')
const redeemCode = ref('')
const confirmGoods = ref(null)
const pickGoods = ref(null)
const myNotes = ref([])
const loadingNotes = ref(false)
const pinQuery = ref('')
const pinSelected = ref(null)
const pinError = ref('')
const pet = ref(null)
const petError = ref('')
const unlockPet = ref(null)
const itemBusy = ref('')
const homeError = ref('')
const itemsError = ref('')
const billsError = ref('')
const billsHasMore = ref(false)
const billsLoadingMore = ref(false)
const query = ref('')
const sort = ref('default')
const buyError = ref('')
const buyKeys = ref({})
const redeemBusy = ref(false)
const pinNotesError = ref('')
const detailGoods = ref(null)

const balance = computed(() => home.value?.balance ?? 0)
const goods = computed(() => filterGoods(home.value?.goods || [], cat.value, query.value, sort.value))
const errMsg = (e, d) => netErrorText(e, d)
const actionOf = (g) => goodsAction(g, balance.value, themeState.id, navStyleState.id)
const companions = computed(() => filterCompanions(pet.value?.catalog, query.value, sort.value))
const petActionOf = (c) => petCompanionAction(c, !!pet.value?.adopted, balance.value)
const pinNotes = computed(() => filterPinNotes(myNotes.value, pinQuery.value))
const pinSubmit = computed(() => pinSubmitState(pinSelected.value, pickGoods.value?.cost || 0, balance.value))
// 确认框开着时余额可能已变（别处花了）：不够就明说差额，不写「兑换后剩负数」
const confirmShortfall = computed(() => confirmGoods.value ? Math.max(0, confirmGoods.value.cost - balance.value) : 0)
// 全部页搜伙伴名时商品为空但伙伴在下面列着：不报「没搜到商品」自相矛盾
const showGoodsEmpty = computed(() => !goods.value.length && !(cat.value === '全部' && companions.value.length))

function goLogin() {
  toast.warning(tr('登录后兑换，登录完会回到商城'))
  router.push({ path: '/login', query: { redirect: '/zhiyu/mall' } })
}

let itemsSeq = 0
async function loadItems() {
  const seq = ++itemsSeq
  try {
    const items = (await api.get('/mall/my-items')).data.items || []
    if (seq !== itemsSeq) return
    myItems.value = items; itemsError.value = ''
  } catch (e) { if (seq === itemsSeq) itemsError.value = errMsg(e, tr('我的物品没加载出来')) }
}

let billsGen = 0
async function loadBills(reset = true) {
  // 翻页在飞时刷新（兑换后重拉）不许被吞掉：刷新作废旧翻页结果
  if (!reset && billsLoadingMore.value) return
  const gen = reset ? ++billsGen : billsGen
  billsLoadingMore.value = true
  try {
    const offset = reset ? 0 : bills.value.length
    const r = await api.get('/mall/bills', { params: { limit: 20, offset } })
    if (gen !== billsGen) return
    if (reset) bills.value = r.data.bills || []
    else {
      // 翻页间隙有新流水入账时 offset 会错位一格：按 id 去重不重复行
      const seen = new Set(bills.value.map(b => b.id))
      bills.value = [...bills.value, ...(r.data.bills || []).filter(b => !seen.has(b.id))]
    }
    billsHasMore.value = !!r.data.has_more
    billsError.value = ''
  } catch (e) { if (gen === billsGen) billsError.value = errMsg(e, tr('知屿币明细没加载出来')) }
  finally { if (gen === billsGen) billsLoadingMore.value = false }
}

let loadSeq = 0
async function load() {
  const seq = ++loadSeq
  // 已有货架时静默刷新：整页不塌成「加载中」，旧商品/余额留着看
  if (!home.value) loading.value = true
  if (!auth.isLogin) {
    // 游客直达货架（公开商品接口），余额/购买等需要账号的动作才唤起登录
    try {
      const r = await api.get('/mall/goods')
      if (seq !== loadSeq) return
      home.value = { goods: Array.isArray(r.data) ? r.data : [], guest: true }
      homeError.value = ''
    } catch (e) { if (seq === loadSeq) homeError.value = errMsg(e, tr('商城没加载出来')) }
    if (seq === loadSeq) loading.value = false
    return
  }
  try {
    const r = await api.get('/mall/home')
    if (seq !== loadSeq) return // 旧请求后回来不盖新结果
    home.value = r.data
    homeError.value = ''
  } catch (e) { if (seq === loadSeq) homeError.value = errMsg(e, tr('商城没加载出来')) }
  await Promise.all([loadItems(), loadBills(true)])
  if (seq === loadSeq) loading.value = false
  loadPet()
}

let petSeq = 0
async function loadPet() {
  const seq = ++petSeq
  try {
    const p = (await api.get('/pet')).data.pet
    if (seq !== petSeq) return
    pet.value = p; petError.value = ''
  } catch (e) { if (seq === petSeq) petError.value = errMsg(e, tr('宠物伙伴加载失败')) }
}

async function onCompanion(c) {
  if (!auth.isLogin) return goLogin()
  if (busy.value) return
  const a = petActionOf(c)
  if (a.disabled) return
  if (a.key === 'unlock') { unlockPet.value = c; return }
  busy.value = true
  try {
    const r = await api.post('/pet/adopt', { species: c.species })
    if (r.data.pet) pet.value = r.data.pet
    toast.success(tr('{p1} 来陪你了', { p1: st(c, 'default_name') }))
    await load()
  } catch (e) {
    if (isUncertainResult(e)) { toast.error(tr('领养结果没确认成，正在刷新核对')); load() }
    else toast.error(errMsg(e, tr('领养失败')))
  }
  busy.value = false
}

async function doUnlockPet() {
  if (busy.value) return
  const c = unlockPet.value
  busy.value = true
  try {
    const r = await api.post('/pet/unlock', { species: c.species })
    if (r.data.pet) { pet.value = r.data.pet; if (home.value) home.value.balance = r.data.pet.coins }
    unlockPet.value = null
    toast.success(tr('{p1} 解锁了，去宠物页换它陪你', { p1: st(c, 'default_name') }))
    await load()
  } catch (e) {
    if (isUncertainResult(e)) { toast.error(tr('解锁结果没确认成，可能已经扣币解锁了，看下面知屿币明细核对')); unlockPet.value = null; load() }
    else toast.error(errMsg(e, tr('解锁失败')))
  }
  busy.value = false
}

async function onMyItem(it) {
  const a = myItemAction(it, themeState.id, navStyleState.id)
  if (a.disabled || itemBusy.value) return
  const type = it.sku.startsWith('theme:') ? 'theme' : it.sku.startsWith('badge:') ? 'badge' : it.sku.startsWith('nav_style:') ? 'nav_style' : 'avatar_frame'
  if (a.key === 'equip') await equip({ sku: it.sku, type })
  else await unequip({ sku: it.sku, type })
}

async function checkin() {
  if (!auth.isLogin) return goLogin()
  if (busy.value) return
  busy.value = true
  try {
    const r = await api.post('/mall/checkin')
    if (home.value) {
      if (typeof r.data.balance === 'number') home.value.balance = r.data.balance
      home.value.checked_in_today = true
    }
    toast.success(tr('签到成功，+{p1} 知屿币', { p1: r.data.amount }))
    await load()
  } catch (e) {
    if (isUncertainResult(e)) { toast.error(tr('签到结果没确认成，可能已经签上了，正在刷新核对')); load() }
    else toast.error(errMsg(e, tr('签到失败')))
  }
  busy.value = false
}

// 赚币入口：签到 chip 点下去就签（签过了明说），专注/发布去对应页
function onEarn(r) {
  const a = earnRuleAction(r)
  if (!a) return
  if (a.key === 'checkin') {
    if (home.value?.checked_in_today) { toast.success(tr('今天已经签过了，明天再来')); return }
    checkin()
  } else router.push(a.path)
}

async function onGoods(g) {
  if (!auth.isLogin) return goLogin()
  const a = actionOf(g)
  if (a.key === 'poor' || a.key === 'owned') return
  if (a.key === 'equip') return equip(g)
  if (a.key === 'equipped') return unequip(g)
  if (g.type === 'pin') {
    pickGoods.value = g
    pinQuery.value = ''
    pinSelected.value = null
    pinError.value = ''
    loadingNotes.value = true
    pinNotesError.value = ''
    try {
      const res = await api.get('/docs?scope=mine')
      myNotes.value = (res.data || []).filter(n => n.visibility === 'public')
    } catch (e) { pinNotesError.value = errMsg(e, tr('你的笔记没加载出来')) }
    loadingNotes.value = false
    return
  }
  buyError.value = ''
  confirmGoods.value = g
}

async function buy(g, docId) {
  if (busy.value) return
  busy.value = true
  buyError.value = ''
  // 同一次购买重试复用同一幂等键：网络超时后重试不会重复扣币
  const keyId = `${g.id}-${docId || 0}`
  if (!buyKeys.value[keyId]) buyKeys.value[keyId] = `${g.id}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  try {
    const r = await api.post('/mall/buy', {
      goods_id: g.id,
      ...(docId ? { doc_id: docId } : {}),
      idempotency_key: buyKeys.value[keyId],
    })
    delete buyKeys.value[keyId]
    if (home.value && typeof r.data.balance === 'number') home.value.balance = r.data.balance
    toast.success(g.type === 'pin' ? tr('已置顶 24 小时，快去广场看看') : tr('兑换成功，「{p1}」已到账', { p1: st(g, 'name') }))
    confirmGoods.value = null
    pickGoods.value = null
    pinSelected.value = null
    await load()
  } catch (e) {
    if (isUncertainResult(e)) {
      // 超时/断线时可能已经扣币，不能断言没扣：明说去明细核对，
      // 重试复用同一幂等键不会重复扣，并立刻重拉余额/明细对账
      buyError.value = tr('兑换结果没确认成，可能已经扣币了。先看下面知屿币明细核对；再点一次兑换也不会重复扣币')
      if (g.type === 'pin') pinError.value = buyError.value
      toast.error(buyError.value)
      load()
    } else {
      // 服务器明确拒绝（没扣币）：这把幂等键作废，重试换新键，
      // 不然同键冲突类错误会一直失败到刷新页面
      delete buyKeys.value[keyId]
      if (g.type === 'pin') pinError.value = errMsg(e, tr('置顶失败，再试一次'))
      buyError.value = errMsg(e, tr('兑换失败，没有扣币，再试一次'))
      toast.error(buyError.value)
    }
  }
  busy.value = false
}

// 装备/卸下成功先同步本地状态再重拉：重拉失败也不显示旧的已装备/未装备
function applyEquipLocal(sku, equipped) {
  const type = String(sku || '').split(':')[0]
  for (const g of home.value?.goods || []) {
    if (g.sku === sku) { g.equipped = equipped; g.owned = true }
    else if (equipped && g.type === type && ['badge', 'avatar_frame'].includes(type)) g.equipped = false
  }
  for (const it of myItems.value) {
    if (it.sku === sku) it.equipped = equipped
    else if (equipped && String(it.sku).startsWith(type + ':') && ['badge', 'avatar_frame'].includes(type)) it.equipped = false
  }
}
function openDetail(g) { detailGoods.value = g }
async function onDetailAction() {
  const g = detailGoods.value
  detailGoods.value = null
  if (g) await onGoods(g)
}

async function equip(g) {
  if (itemBusy.value) return
  itemBusy.value = g.sku
  try {
    await api.post('/mall/equip', { sku: g.sku })
    applyEquipLocal(g.sku, true)
    if (g.type === 'theme') { applyTheme(g.sku.split(':').pop()); toast.success(tr('主题换好了')) }
    else if (g.type === 'nav_style') { applyNavStyle(g.sku.split(':').pop()); toast.success(tr('导航栏换好了，手机底栏就是新样子')) }
    else toast.success(tr('戴上了'))
    await load()
  } catch (e) { toast.error(errMsg(e, tr('没装备上，还是原来的样子，再试一次'))) }
  itemBusy.value = ''
}

async function unequip(g) {
  if (itemBusy.value) return
  itemBusy.value = g.sku
  try {
    if (g.type === 'theme') { applyTheme('inkwhite'); toast.success(tr('换回墨白了')) }
    else if (g.type === 'nav_style') { await api.post('/mall/equip', { sku: 'nav_style:classic' }); applyNavStyle('classic'); toast.success(tr('换回经典导航栏了')) }
    else if (g.type === 'badge') { await api.post('/mall/badge/unequip', {}); applyEquipLocal(g.sku, false); toast.success(tr('徽章卸下了，主页不再展示，想戴随时回来装备')) }
    else { await api.post('/mall/equip', { sku: '' }); applyEquipLocal(g.sku, false); toast.success(tr('摘下了')) }
    await load()
  } catch (e) { toast.error(errMsg(e, tr('没卸下来，还是原来的样子，再试一次'))) }
  itemBusy.value = ''
}

async function redeem() {
  if (redeemBusy.value) return
  if (!redeemCode.value.trim()) { toast.warning(tr('请输入兑换码')); return }
  redeemBusy.value = true
  try {
    const res = await api.post('/mall/redeem', { code: redeemCode.value })
    if (home.value && typeof res.data.balance === 'number') home.value.balance = res.data.balance
    toast.success(tr('兑换成功！获得 {p1} 知屿币', { p1: res.data.amount }))
    redeemCode.value = ''
    await load()
  } catch (e) {
    if (isUncertainResult(e)) { toast.error(tr('兑换结果没确认成，可能已经到账了，看下面知屿币明细核对；兑换码别重复输')); load() }
    else toast.error(errMsg(e, tr('兑换失败，兑换码没有被用掉')))
  }
  redeemBusy.value = false
}

// 换账号（多标签同步/会话过期后重登）：旧账号余额/物品/账单/伙伴
// 不许留给新会话看，清掉重拉
watch(() => auth.user?.id, () => {
  home.value = null; myItems.value = []; bills.value = []; pet.value = null
  confirmGoods.value = null; detailGoods.value = null; pickGoods.value = null
  unlockPet.value = null; buyKeys.value = {}; redeemCode.value = ''
  homeError.value = ''; itemsError.value = ''; billsError.value = ''; petError.value = ''
  load()
})
onMounted(load)
// 恢复网络/回前台自动刷新（留旧不塌），与 App 口径一致
let offNet = null
onMounted(() => { offNet = onNetRecovered(() => load()) })
onUnmounted(() => { if (offNet) offNet() })
</script>

<template>
  <div v-if="pickGoods" class="mall-page pin-page">
    <button class="pin-back" type="button" @click="pickGoods = null">{{ $t('← 回商城') }}</button>
    <h1 class="page-title"><AppIcon name="pin" /> {{ $t('选一篇笔记置顶') }}</h1>
    <p class="pin-tip">{{ $t('置顶 24 小时，在广场顶部展示一天 · 消耗') }} {{ pickGoods.cost }} {{ $t('知屿币 · 你现在有') }} {{ balance }} {{ $t('· 仅公开笔记可置顶') }}</p>
    <input v-model="pinQuery" class="pin-search" type="search" :aria-label="$t('搜我的公开笔记')" :placeholder="$t('搜我的公开笔记')" />
    <div v-if="pinError" class="pin-error">{{ pinError }}</div>
    <div v-if="loadingNotes" class="center">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="pinNotesError" icon="doc" :title="$t('笔记没加载出来')" :text="pinNotesError" :cta-text="$t('重试')" @cta="onGoods(pickGoods)" />
    <EmptyState v-else-if="!myNotes.length" icon="doc" :title="$t('你还没有公开笔记')" :text="$t('先发布一篇，再回来置顶')" :cta-text="$t('去写一篇')" @cta="router.push('/zhiyu/edit')" />
    <EmptyState v-else-if="!pinNotes.length" icon="doc" :title="$t('没搜到这篇')" :text="$t('换个词试试')" />
    <div v-else class="pin-list" role="radiogroup" :aria-label="$t('选择要置顶的笔记')">
      <button v-for="n in pinNotes" :key="n.id" type="button" class="pin-row" :class="{ on: pinSelected?.id === n.id }"
        role="radio" :aria-checked="pinSelected?.id === n.id" @click="pinSelected = n">
        <span class="pin-radio" aria-hidden="true"></span>
        <span class="pin-title">{{ n.title || $t('无标题') }}</span>
        <span v-if="pinSelected?.id === n.id" class="pin-on">{{ $t('已选') }}</span>
      </button>
    </div>
    <div class="pin-foot">
      <span class="pin-foot-tip">{{ pinSelected ? $t('「{p1}」置顶 24 小时', { p1: pinSelected.title || $t('无标题') }) : $t('选好后在这里确认，不会直接扣币') }}</span>
      <button class="exchange-btn pin-submit" :disabled="busy || pinSubmit.disabled" @click="buy(pickGoods, pinSelected.id)">{{ busy ? $t('置顶中…') : pinSubmit.label }}</button>
    </div>
  </div>
  <div v-else class="mall-page">
    <h1 class="page-title">{{ $t('知屿币商城') }}</h1>
    <div class="balance-card">
      <div v-if="!auth.isLogin" class="balance-main">
        <div>
          <div class="balance-label">{{ $t('知屿币商城') }}</div>
          <div class="balance-guest">{{ $t('先逛逛，登录后兑换、签到赚币') }}</div>
        </div>
        <button class="checkin-btn" @click="goLogin">{{ $t('去登录') }}</button>
      </div>
      <template v-else>
        <div class="balance-main">
          <div>
            <div class="balance-label">{{ $t('我的知屿币') }}</div>
            <div class="balance-num">{{ home ? balance : '—' }}</div>
          </div>
          <button class="checkin-btn" :disabled="busy || !home || home?.checked_in_today" @click="checkin">
            {{ home?.checked_in_today ? $t('已签到') : $t('签到 +{p1}', { p1: home?.checkin_reward ?? 10 }) }}
          </button>
        </div>
        <div v-if="home?.earn_rules?.length" class="earn-row">
          <span class="earn-title">{{ $t('今日怎么赚') }}</span>
          <template v-for="r in home.earn_rules" :key="r.name">
            <button v-if="earnRuleAction(r)" type="button" class="earn-chip earn-go" @click="onEarn(r)">{{ $st(r, 'name') }} +{{ r.amount }}<template v-if="r.cap && r.cap > r.amount">{{ $t('（每日最多 {cap}）', { cap: r.cap }) }}</template> ›</button>
            <span v-else class="earn-chip">{{ $st(r, 'name') }} +{{ r.amount }}<template v-if="r.cap && r.cap > r.amount">{{ $t('（每日最多 {cap}）', { cap: r.cap }) }}</template></span>
          </template>
        </div>
      </template>
    </div>

    <nav class="cat-bar">
      <button v-for="c in MALL_CATEGORIES" :key="c" type="button" class="cat-chip" :class="{ on: cat === c }" :aria-pressed="cat === c" @click="cat = c">{{ $t(c) }}</button>
    </nav>
    <div class="shelf-tools">
      <input v-model="query" class="shelf-search" type="search" :placeholder="$t('搜商品')" :aria-label="$t('搜商品')" />
      <select v-model="sort" class="shelf-sort" :aria-label="$t('排序')">
        <option value="default">{{ $t('默认排序') }}</option>
        <option value="price-asc">{{ $t('价格从低到高') }}</option>
        <option value="price-desc">{{ $t('价格从高到低') }}</option>
      </select>
    </div>

    <p v-if="homeError && home" class="bills-error" role="status">{{ homeError }}{{ $t('，下面还是之前的内容。') }}<button type="button" class="more-btn" @click="load">{{ $t('重试') }}</button></p>
    <div v-if="loading && !home" class="center">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="homeError && !home" icon="coin" :title="$t('商城没加载出来')" :text="homeError" :cta-text="$t('重试')" @cta="load" />
    <template v-else-if="cat === '宠物'">
      <EmptyState v-if="!auth.isLogin" icon="smile" :title="$t('登录后领养伙伴')" :text="$t('伙伴在这里领养和解锁，第一只免费')" :cta-text="$t('去登录')" @cta="goLogin" />
      <template v-else>
      <p class="pet-shelf-tip">{{ $t('伙伴在这里领养和解锁，第一只免费；喂养、改名、性格在宠物页。') }}</p>
      <EmptyState v-if="petError" icon="smile" :title="$t('伙伴没加载出来')" :text="petError" :cta-text="$t('重试')" @cta="loadPet" />
      <EmptyState v-else-if="!companions.length && query" icon="smile" :title="$t('没搜到这只伙伴')" :text="$t('换个词，或者看看全部伙伴')" :cta-text="$t('清空搜索')" @cta="query = ''" />
      <EmptyState v-else-if="!companions.length" icon="smile" :title="$t('伙伴正在赶来')" :text="$t('稍等一下再刷新')" :cta-text="$t('去宠物页看看')" @cta="router.push('/zhiyu/pet')" />
      <div v-else class="goods-grid">
        <div v-for="c in companions" :key="c.species" class="goods-card">
          <div class="goods-cover cover-pet"><span class="cover-pet-fig" aria-hidden="true"><PetFigure :species="c.species" :label="$st(c, 'default_name')" /></span></div>
          <div class="goods-body">
            <h4>{{ $st(c, 'default_name') }}</h4>
            <p>{{ $st(c, 'kind') }}<template v-if="c.locked"> {{ $t('· 解锁后可在宠物页换它陪你') }}</template></p>
            <div class="goods-price">{{ c.locked ? c.unlock_coins + $t(' 知屿币') : $t('免费') }}</div>
            <button class="exchange-btn" :disabled="busy || petActionOf(c).disabled" @click="onCompanion(c)">{{ petActionOf(c).label }}</button>
          </div>
        </div>
      </div>
      </template>
    </template>
    <EmptyState v-else-if="showGoodsEmpty && query" icon="coin" :title="$t('没搜到这个商品')" :text="$t('换个词，或者看看全部商品')" :cta-text="$t('清空搜索')" @cta="query = ''" />
    <EmptyState v-else-if="showGoodsEmpty" icon="coin" :title="$t('这一类暂时没有商品')" />
    <div v-else-if="goods.length" class="goods-grid">
      <div v-for="g in goods" :key="g.id" class="goods-card">
        <button type="button" class="goods-cover" :class="'cover-' + goodsCover(g).kind" :aria-label="$t('详情') + '：' + $st(g, 'name')" @click="openDetail(g)">
          <img loading="lazy" decoding="async" v-if="g.image" :src="g.image" :alt="$st(g, 'name')" />
          <!-- 主题类：预览该主题的真实配色（迷你界面），不是一个大字 -->
          <span v-else-if="goodsCover(g).kind.startsWith('theme-')" class="cover-window" aria-hidden="true">
            <i class="cw-bar"></i><i class="cw-line w70"></i><i class="cw-line w45"></i><i class="cw-btn"></i>
          </span>
          <!-- 装扮类：头像 + 框的场景 -->
          <span v-else-if="goodsCover(g).kind.startsWith('frame')" class="cover-ring" :class="'cf-' + goodsCover(g).kind.slice(6)" aria-hidden="true"><i class="cf-head"></i></span>
          <!-- 徽章类：一枚奖章（圆章+双飘带），和头像框的环分开 -->
          <span v-else-if="goodsCover(g).kind === 'badge'" class="cover-medal" aria-hidden="true"><i class="cm-ribbon left"></i><i class="cm-ribbon right"></i><i class="cm-disc"><AppIcon name="award" /></i></span>
          <!-- 导航样式：迷你底栏场景，四款形态各不同（浮岛/墨滴/伸缩/聚光） -->
          <span v-else-if="goodsCover(g).kind.startsWith('nav-')" class="cover-nav" :class="'cn-' + goodsCover(g).kind.slice(4)" aria-hidden="true">
            <i class="cn-dot"></i><i class="cn-dot"></i><i class="cn-on"></i><i class="cn-dot"></i><i class="cn-dot"></i>
          </span>
          <span v-else class="cover-scene" aria-hidden="true"><AppIcon :name="goodsCover(g).icon" /></span>
        </button>
        <div class="goods-body">
          <h4><button type="button" class="goods-name" @click="openDetail(g)">{{ $st(g, 'name') }}</button></h4>
          <p>{{ $st(g, 'desc') }}</p>
          <div class="goods-price">{{ g.cost }} {{ $t('知屿币') }}</div>
          <button class="exchange-btn" :disabled="auth.isLogin && (busy || itemBusy === g.sku || actionOf(g).disabled)" @click="onGoods(g)">
            {{ !auth.isLogin ? $t('登录后兑换') : itemBusy === g.sku ? $t('处理中…') : actionOf(g).key === 'equipped' ? $t('使用中 · 点按卸下') : actionOf(g).label }}
          </button>
        </div>
      </div>
    </div>

    <template v-if="cat === '全部' && companions.length">
      <h3 class="section-title">{{ $t('宠物伙伴') }}</h3>
      <div class="goods-grid">
        <div v-for="c in companions" :key="c.species" class="goods-card">
          <div class="goods-cover cover-pet"><span class="cover-pet-fig" aria-hidden="true"><PetFigure :species="c.species" :label="$st(c, 'default_name')" /></span></div>
          <div class="goods-body">
            <h4>{{ $st(c, 'default_name') }}</h4>
            <p>{{ $st(c, 'kind') }}<template v-if="c.locked"> {{ $t('· 解锁后可在宠物页换它陪你') }}</template></p>
            <div class="goods-price">{{ c.locked ? c.unlock_coins + $t(' 知屿币') : $t('免费') }}</div>
            <button class="exchange-btn" :disabled="busy || petActionOf(c).disabled" @click="onCompanion(c)">{{ petActionOf(c).label }}</button>
          </div>
        </div>
      </div>
    </template>

    <template v-if="!auth.isLogin">
      <h3 class="section-title">{{ $t('我的物品与明细') }}</h3>
      <EmptyState icon="award" :title="$t('登录后查看')" :text="$t('兑换的头像框、主题、扩容和知屿币明细，登录后在这里看')" :cta-text="$t('去登录')" @cta="goLogin" />
    </template>
    <template v-else>
    <h3 class="section-title">{{ $t('我的物品') }}</h3>
    <EmptyState v-if="itemsError && !myItems.length" icon="award" :title="$t('我的物品没加载出来')" :text="itemsError" :cta-text="$t('重试')" @cta="loadItems" />
    <EmptyState v-else-if="!loading && !myItems.length" icon="award" :title="$t('还没有兑换过东西')" :text="$t('兑换的头像框、主题、扩容会显示在这里')" />
    <div v-else class="log-list">
      <div v-for="it in myItems" :key="it.id" class="log-row">
        <span class="log-reason">{{ $st(it, 'name') }}</span>
        <span v-if="it.expires_at" class="log-time">{{ $t('到') }} {{ String(it.expires_at).slice(0, 10) }}</span>
        <button v-if="!myItemAction(it, themeState.id, navStyleState.id).disabled" type="button" class="item-btn"
          :class="{ on: myItemAction(it, themeState.id, navStyleState.id).key === 'unequip' }"
          :disabled="itemBusy === it.sku" @click="onMyItem(it)">
          {{ itemBusy === it.sku ? $t('处理中…') : myItemAction(it, themeState.id, navStyleState.id).label }}
        </button>
        <span v-else class="ex-status">{{ myItemAction(it, themeState.id, navStyleState.id).label }}</span>
      </div>
    </div>

    <div class="redeem-card">
      <h3 class="section-title"><AppIcon name="ticket" /> {{ $t('兑换码') }}</h3>
      <p class="redeem-tip">{{ $t('输入兑换码领取知屿币（兑换码由管理员发放）') }}</p>
      <div class="redeem-row">
        <input v-model="redeemCode" class="redeem-input" :aria-label="$t('请输入兑换码')" :placeholder="$t('请输入兑换码')" @keyup.enter="redeem" />
        <button class="exchange-btn redeem-btn" :disabled="redeemBusy" @click="redeem">{{ redeemBusy ? $t('兑换中…') : $t('兑换') }}</button>
      </div>
    </div>

    <h3 class="section-title">{{ $t('知屿币明细') }}</h3>
    <div v-if="loading && !bills.length" class="center">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="billsError && !bills.length" icon="coin" :title="$t('明细没加载出来')" :text="billsError" :cta-text="$t('重试')" @cta="loadBills(true)" />
    <EmptyState v-else-if="!bills.length" icon="coin" :title="$t('暂无知屿币记录')" :text="$t('签到、专注、发布笔记赚到的知屿币会记在这里')" />
    <div v-else class="log-list">
      <div v-for="b in bills" :key="b.id" class="log-row">
        <span class="log-reason">{{ $st(b, 'label') }}</span>
        <span class="log-time">{{ String(b.created_at || '').slice(0, 16) }}</span>
        <span class="log-delta" :class="{ plus: b.delta > 0 }">{{ b.delta > 0 ? '+' + b.delta : b.delta }}</span>
      </div>
      <p v-if="billsError" class="bills-error">{{ billsError }}{{ $t('，下面是已加载的记录') }}</p>
      <button v-if="billsHasMore" type="button" class="more-btn" :disabled="billsLoadingMore" @click="loadBills(false)">
        {{ billsLoadingMore ? $t('加载中…') : billsError ? $t('重试加载更多') : $t('查看更多') }}
      </button>
    </div>
    </template>

    <!-- 商品详情：点封面/名字看，兑换/装备/卸下都在这里能做 -->
    <div v-if="detailGoods" class="modal-mask" @click.self="detailGoods = null">
      <div class="modal" role="dialog" aria-modal="true" :aria-label="$t('详情')" v-trap="() => { detailGoods = null }">
        <h3>{{ $st(detailGoods, 'name') }}</h3>
        <p class="modal-tip">{{ $st(detailGoods, 'desc') }}</p>
        <p class="detail-price">{{ $t('价格') }} {{ detailGoods.cost }} {{ $t('知屿币') }}<template v-if="auth.isLogin && detailBalanceText(detailGoods, balance, actionOf(detailGoods).key)"> · {{ detailBalanceText(detailGoods, balance, actionOf(detailGoods).key) }}</template></p>
        <div class="modal-actions">
          <button class="cancel" @click="detailGoods = null">{{ $t('取消') }}</button>
          <button class="exchange-btn modal-buy" :disabled="auth.isLogin && (busy || itemBusy === detailGoods.sku || actionOf(detailGoods).disabled)" @click="onDetailAction">
            {{ !auth.isLogin ? $t('登录后兑换') : actionOf(detailGoods).key === 'equipped' ? $t('使用中 · 点按卸下') : actionOf(detailGoods).label }}
          </button>
        </div>
      </div>
    </div>

    <!-- 兑换确认：一句话确认 -->
    <div v-if="confirmGoods" class="modal-mask" @click.self="!busy && (confirmGoods = null)">
      <div class="modal" role="dialog" aria-modal="true" :aria-label="$t('确认兑换')" v-trap="() => { if (!busy) confirmGoods = null }">
        <h3>{{ $t('确认兑换') }}</h3>
        <p class="modal-tip">{{ $t('用 {cost} 知屿币兑换「{name}」？', { cost: confirmGoods.cost, name: $st(confirmGoods, 'name') }) }}{{ $st(confirmGoods, 'desc') }} <template v-if="confirmShortfall > 0">{{ $t('你现在有 {balance}，还差 {p1} 知屿币。', { balance, p1: confirmShortfall }) }}</template><template v-else>{{ $t('你现在有 {balance}，兑换后剩 {left}。', { balance, left: balance - confirmGoods.cost }) }}</template></p>
        <p v-if="buyError" class="pin-error">{{ buyError }}</p>
        <div class="modal-actions">
          <button class="cancel" :disabled="busy" @click="confirmGoods = null">{{ $t('取消') }}</button>
          <button class="exchange-btn modal-buy" :disabled="busy || confirmShortfall > 0" @click="buy(confirmGoods)">{{ busy ? $t('兑换中…') : confirmShortfall > 0 ? $t('还差 {p1} 知屿币', { p1: confirmShortfall }) : buyError ? $t('再试一次') : $t('确认兑换') }}</button>
        </div>
      </div>
    </div>

    <!-- 解锁伙伴：一句话确认 -->
    <div v-if="unlockPet" class="modal-mask" @click.self="!busy && (unlockPet = null)">
      <div class="modal" role="dialog" aria-modal="true" :aria-label="$t('解锁伙伴')" v-trap="() => { if (!busy) unlockPet = null }">
        <h3>{{ $t('解锁{name}？', { name: $st(unlockPet, 'default_name') }) }}</h3>
        <p class="modal-tip">{{ $t('花') }} {{ unlockPet.unlock_coins }} {{ $t('知屿币解锁，你现在有') }} {{ balance }}{{ $t('。解锁后去宠物页换它陪你。') }}</p>
        <div class="modal-actions">
          <button class="cancel" :disabled="busy" @click="unlockPet = null">{{ $t('取消') }}</button>
          <button class="exchange-btn modal-buy" :disabled="busy" @click="doUnlockPet">{{ busy ? $t('解锁中…') : $t('解锁') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mall-page { max-width: var(--content-narrow); margin: 0 auto; min-height: 100vh; padding: var(--page-pad-top) 24px 40px; box-sizing: border-box; }
.page-title { font-size: 19px; font-weight: var(--fw-xbold); margin: 0 0 12px; color: var(--text1); }
.balance-card { max-width: 520px; box-sizing: border-box; background: color-mix(in srgb, var(--brand-1) 10%, var(--card-bg)); border: 1px solid var(--border); border-radius: var(--r-xl); padding: 16px 18px; margin-bottom: 12px; box-shadow: var(--shadow-1); }
.balance-main { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.balance-num { font-size: 32px; font-weight: var(--fw-xbold); color: var(--brand-1); line-height: 1.1; }
.balance-label { font-size: 13.5px; color: var(--text2); }
.checkin-btn { flex-shrink: 0; white-space: nowrap; min-height: 40px; padding: 8px 20px; border: none; border-radius: 999px; background: var(--brand-1); color: #fff; font-weight: var(--fw-semi); cursor: pointer; font-family: inherit; }
.checkin-btn:disabled { background: color-mix(in srgb, var(--text2) 25%, transparent); color: var(--text2); cursor: not-allowed; }
.earn-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; }
.earn-go { min-height: 40px; padding: 6px 12px; cursor: pointer; font-family: inherit; }
.earn-title { font-size: 13px; font-weight: var(--fw-bold); color: var(--text1); }
.earn-chip { font-size: 12.5px; color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 4px 10px; background: var(--card-bg); max-width: 100%; box-sizing: border-box; white-space: normal; text-align: left; line-height: 1.45; }
.cat-bar { display: flex; gap: 8px; overflow-x: auto; padding-bottom: 6px; margin-bottom: 10px; scrollbar-width: none; }
.cat-bar::-webkit-scrollbar { display: none; }
.cat-chip { flex-shrink: 0; min-height: 40px; padding: 8px 16px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; font-family: inherit; font-size: 13.5px; }
.cat-chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; font-weight: var(--fw-semi); }
.section-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); margin: 18px 0 10px; color: var(--text1); display: flex; align-items: center; gap: 6px; }
.redeem-card { max-width: 520px; box-sizing: border-box; margin-top: 18px; padding: 14px; border-radius: 14px; border: 1px dashed var(--border); background: var(--btn-bg); }
.redeem-card .section-title { margin: 0 0 6px; }
.redeem-tip { color: var(--text2); font-size: 12.5px; margin: 0 0 var(--sp-3); }
.redeem-row { display: flex; gap: 10px; max-width: 460px; }
.redeem-input { flex: 1; min-height: 40px; box-sizing: border-box; padding: 8px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--bg); color: var(--text1); font-size: 14px; letter-spacing: 1px; text-transform: uppercase; outline: none; min-width: 0; }
/* 权重压过后面 .exchange-btn{width:100%}，不然兑换钮拉满把输入框挤成小方块（宽屏二走实测输入框只剩 30px） */
.redeem-row .redeem-btn { width: auto; flex: none; min-height: 40px; padding: 8px 24px; }
.goods-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
.goods-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--r-lg); overflow: hidden; text-align: center; transition: transform .25s, border-color .25s; }
.goods-card:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.goods-cover { width: 100%; border: none; border-bottom: 1px solid var(--border); padding: 0; cursor: pointer; font-family: inherit; height: 104px; display: flex; align-items: center; justify-content: center; background: color-mix(in srgb, var(--brand-1) 12%, var(--bg-soft)); border-bottom: 1px solid var(--border); overflow: hidden; }
.goods-cover img { width: 100%; height: 100%; object-fit: cover; }
/* 逐类广告图式封面：主题预览真实配色、装扮画框、权益各有场景色 */
.cover-theme-forest { background: linear-gradient(135deg, #1d2f23, #2e4a36); }
.cover-theme-sunset { background: linear-gradient(135deg, #f6d9ae, #e8a56b); }
.cover-theme-deepsea { background: linear-gradient(135deg, #142a45, #1f4a73); }
.cover-theme-generic { background: linear-gradient(135deg, var(--bg-soft), var(--btn-bg)); }
.cover-window { width: 62%; height: 72%; border-radius: 10px; padding: 12px 14px; box-sizing: border-box; display: flex; flex-direction: column; gap: 8px; background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.35); box-shadow: 0 10px 24px rgba(0,0,0,.22); }
.cover-theme-sunset .cover-window { background: rgba(255,251,243,.75); border-color: rgba(124,77,29,.25); }
.cw-bar { width: 34%; height: 9px; border-radius: 99px; background: currentColor; opacity: .9; }
.cw-line { height: 7px; border-radius: 99px; background: currentColor; opacity: .45; }
.cw-line.w70 { width: 70%; } .cw-line.w45 { width: 45%; }
.cw-btn { width: 44%; height: 16px; border-radius: 99px; background: currentColor; opacity: .85; margin-top: auto; }
.cover-theme-forest .cover-window { color: #e9f2e4; }
.cover-theme-deepsea .cover-window { color: #cfe6ff; }
.cover-theme-sunset .cover-window { color: #7c4d1d; }
.cover-ring { box-sizing: border-box; width: 62px; height: 62px; flex-shrink: 0; border-radius: 50%; border: 5px solid var(--brand-1); outline: 2px dashed color-mix(in srgb, var(--brand-1) 55%, transparent); outline-offset: 5px; display: flex; align-items: center; justify-content: center; background: var(--card-bg); }
.cf-head { width: 26px; height: 26px; border-radius: 50%; background: color-mix(in srgb, var(--brand-1) 35%, var(--card-bg)); }
.cover-scene { width: 72px; height: 72px; border-radius: 22px; display: flex; align-items: center; justify-content: center; background: var(--card-bg); border: 1px solid var(--border); box-shadow: var(--shadow-1); color: var(--brand-1); }
.cover-scene .app-ic { width: 34px; height: 34px; }
.goods-cover.cover-frame-bronze, .goods-cover.cover-frame-gold { background: color-mix(in srgb, var(--brand-1) 8%, var(--bg-soft)); }
.cover-ring.cf-bronze { border-color: #b0763c; outline-color: color-mix(in srgb, #b0763c 55%, transparent); }
.cover-ring.cf-gold { border-color: #c9962e; outline: 2px solid color-mix(in srgb, #c9962e 75%, transparent); box-shadow: inset 0 0 0 3px var(--card-bg), inset 0 0 0 5px #e9c46a; }
.goods-cover.cover-badge { background: color-mix(in srgb, #c9962e 16%, var(--bg-soft)); }
.cover-medal { position: relative; width: 72px; height: 78px; display: block; }
.cm-disc { position: absolute; left: 50%; top: 0; transform: translateX(-50%); width: 52px; height: 52px; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: linear-gradient(145deg, #e9c46a, #c9962e); border: 2px solid color-mix(in srgb, #c9962e 70%, #fff); box-shadow: 0 8px 18px rgba(0,0,0,.18); color: #5c430f; }
.cm-disc .app-ic { width: 26px; height: 26px; }
.cm-ribbon { position: absolute; top: 40px; width: 16px; height: 34px; background: #b3402e; clip-path: polygon(0 0, 100% 0, 100% 100%, 50% 78%, 0 100%); }
.cm-ribbon.left { left: 16px; transform: rotate(10deg); }
.cm-ribbon.right { right: 16px; transform: rotate(-10deg); }
.earn-go { cursor: pointer; font-family: inherit; }
.earn-go:hover { border-color: var(--brand-1); color: var(--brand-1); }
.goods-cover[class*="cover-nav-"] { background: color-mix(in srgb, var(--brand-1) 8%, var(--bg-soft)); }
.cover-nav { position: relative; width: 72%; height: 34px; box-sizing: border-box; display: flex; align-items: center; justify-content: space-around; padding: 0 10px; background: var(--card-bg); border: 1px solid var(--border); }
.cn-dot { width: 9px; height: 9px; border-radius: 50%; background: color-mix(in srgb, var(--text2) 45%, transparent); flex-shrink: 0; }
.cn-on { width: 11px; height: 11px; border-radius: 50%; background: var(--brand-1); flex-shrink: 0; }
.cn-floating_island { border-radius: 999px; box-shadow: 0 10px 22px rgba(0,0,0,.18); transform: translateY(6px); }
.cn-floating_island .cn-on { width: 30px; height: 18px; border-radius: 999px; }
.cn-ink_link { border-radius: 12px; }
.cn-ink_link::before { content: ''; position: absolute; left: 18%; right: 18%; top: 50%; height: 5px; transform: translateY(-50%); border-radius: 99px; background: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.cn-ink_link .cn-dot, .cn-ink_link .cn-on { position: relative; }
.cn-stretch_label { border-radius: 12px; }
.cn-stretch_label .cn-on { width: 38px; height: 20px; border-radius: 999px; }
.cn-spotlight { border-radius: 12px; background: #17181a; border-color: #17181a; }
.cn-spotlight::before { content: ''; position: absolute; left: 50%; top: 0; transform: translateX(-50%); border-left: 16px solid transparent; border-right: 16px solid transparent; border-top: 30px solid rgba(255,214,120,.35); }
.cn-spotlight .cn-on { position: relative; background: #ffd678; box-shadow: 0 0 14px rgba(255,214,120,.9); }
.cover-quota { background: color-mix(in srgb, #7c5cd6 14%, var(--bg-soft)); }
.cover-pin { background: color-mix(in srgb, #c65b4e 14%, var(--bg-soft)); }
.cover-storage { background: color-mix(in srgb, #3e7cb1 14%, var(--bg-soft)); }
.cover-pet { background: color-mix(in srgb, #4e9a6b 14%, var(--bg-soft)); }
.goods-body { padding: 12px 14px 14px; }
.goods-card h4 { margin: 0 0 6px; font-size: var(--fs-base); color: var(--text1); }
.goods-name { border: none; background: transparent; padding: 0; font: inherit; font-weight: inherit; color: inherit; cursor: pointer; }
.detail-price { font-size: 13.5px; color: var(--text1); margin: 0 0 6px; }
.goods-card p { margin: 0 0 10px; font-size: 12.5px; color: var(--text2); line-height: 1.5; min-height: 32px; }
.exchange-btn { width: 100%; min-height: 40px; padding: 8px 0; border: none; border-radius: 999px; background: var(--brand-1); color: #fff; font-size: var(--fs-md); font-weight: var(--fw-semi); cursor: pointer; font-family: inherit; }
.exchange-btn:disabled { background: color-mix(in srgb, var(--text2) 25%, transparent); color: var(--text2); cursor: not-allowed; }
.log-list { display: flex; flex-direction: column; gap: var(--sp-2); }
.log-row { display: flex; align-items: center; gap: var(--sp-3); background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--r-md); padding: 8px var(--sp-4); font-size: 13.5px; }
.log-reason { flex: 1; color: var(--text1); }
.ex-status { color: var(--brand-1); font-size: var(--fs-sm); font-weight: var(--fw-semi); }
.log-time { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; }
.log-delta { font-weight: var(--fw-bold); color: var(--brand-1); }
.center { text-align: center; color: var(--text2); padding: 28px 0; }
.modal-mask { position: fixed; inset: 0; z-index: 200; background: var(--overlay-bg); display: flex; align-items: center; justify-content: center; }
.modal { width: 420px; max-width: 92vw; max-height: 70vh; background: var(--bg-soft); border: 1px solid var(--border); border-radius: 18px; padding: 18px; display: flex; flex-direction: column; }
.modal h3 { margin: 0 0 6px; color: var(--text1); }
.modal-tip { font-size: 12.5px; color: var(--text2); margin: 0 0 14px; }
.pet-shelf-tip { color: var(--text2); font-size: 13px; margin: 0 0 14px; }
.item-btn { flex-shrink: 0; min-height: 40px; padding: 8px 16px; border-radius: 999px; border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1); font-weight: var(--fw-semi); font-size: 13px; cursor: pointer; font-family: inherit; }
.item-btn.on { background: var(--brand-1); color: #fff; }
.item-btn:disabled { opacity: .55; cursor: wait; }
.pin-back { border: none; background: transparent; color: var(--text2); font-size: 14px; cursor: pointer; min-height: 40px; padding: 0 4px 8px 0; font-family: inherit; }
.pin-tip { color: var(--text2); font-size: 13.5px; line-height: 1.55; margin: -4px 0 12px; }
.pin-search { width: 100%; max-width: 460px; box-sizing: border-box; min-height: 40px; padding: 9px 16px; border-radius: 999px; border: 1px solid var(--border); background: var(--card-bg); color: var(--text1); font-size: 14px; outline: none; font-family: inherit; margin-bottom: 12px; }
.pin-search:focus { border-color: var(--brand-1); }
.pin-error { max-width: 560px; padding: 11px 16px; border-radius: var(--r-md); border: 1px solid color-mix(in srgb, #c65b4e 45%, transparent); color: #c65b4e; background: color-mix(in srgb, #c65b4e 8%, var(--card-bg)); font-size: 13.5px; margin-bottom: 16px; }
.pin-list { display: flex; flex-direction: column; gap: var(--sp-2); max-width: 640px; }
.pin-row { display: flex; align-items: center; gap: 12px; text-align: left; min-height: 48px; padding: 10px 14px; border-radius: var(--r-md); border: 1px solid var(--border); background: var(--card-bg); cursor: pointer; font-family: inherit; }
.pin-row:hover { border-color: color-mix(in srgb, var(--brand-1) 50%, transparent); }
.pin-row.on { border-color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 7%, var(--card-bg)); }
.pin-radio { flex-shrink: 0; width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--border); box-sizing: border-box; }
.pin-row.on .pin-radio { border-color: var(--brand-1); background: radial-gradient(circle, var(--brand-1) 0 5px, transparent 6px); }
.pin-title { flex: 1; min-width: 0; font-size: 14px; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pin-on { flex-shrink: 0; color: var(--brand-1); font-size: 12.5px; font-weight: var(--fw-bold); }
.pin-foot { position: sticky; bottom: 0; display: flex; align-items: center; gap: 16px; flex-wrap: wrap; max-width: 640px; margin-top: 16px; padding: 10px 0; }
.pin-foot-tip { flex: 1; min-width: 180px; color: var(--text2); font-size: 13px; }
.pin-submit { width: auto; min-height: 40px; padding: 9px 26px; }
.balance-guest { font-size: 17px; font-weight: var(--fw-bold); color: var(--text1); margin-top: 4px; }
.shelf-tools { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.shelf-search { flex: 1; min-width: 180px; max-width: 360px; box-sizing: border-box; min-height: 40px; padding: 9px 16px; border-radius: 999px; border: 1px solid var(--border); background: var(--card-bg); color: var(--text1); font-size: 14px; outline: none; font-family: inherit; }
.shelf-search:focus { border-color: var(--brand-1); }
.shelf-sort { min-height: 40px; padding: 9px 14px; border-radius: 999px; border: 1px solid var(--border); background: var(--card-bg); color: var(--text1); font-size: 13.5px; font-family: inherit; cursor: pointer; }
.goods-price { font-size: 15px; font-weight: var(--fw-xbold); color: var(--brand-1); margin: -6px 0 10px; }
.more-btn { align-self: center; margin-top: 6px; min-height: 40px; padding: 9px 26px; border-radius: 999px; border: 1px solid var(--border); background: var(--card-bg); color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi); cursor: pointer; font-family: inherit; }
.more-btn:disabled { opacity: .55; cursor: wait; }
.bills-error { color: #c65b4e; font-size: 13px; margin: 4px 0 0; }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 12px; }
.modal-buy { width: auto; min-height: 40px; padding: 8px 24px; }
.cancel { min-height: 40px; padding: var(--sp-2) 18px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; font-family: inherit; }
@media (max-width: 640px) {
  .mall-page { padding: var(--page-pad-top) 16px 40px; }
  /* 极窄/大字号：签到钮换到下一行，不被裁出余额卡 */
  .balance-card { padding: 14px; }
  .balance-main { flex-wrap: wrap; }
  .checkin-btn { padding: 10px 16px; }
  .balance-num { font-size: 28px; }
  .goods-grid { grid-template-columns: repeat(2, 1fr); gap: 10px; }
  .goods-cover { height: 88px; }
  .log-row { flex-wrap: wrap; }
}
@media (hover: none) and (pointer: coarse) { .exchange-btn, .cancel, .checkin-btn, .cat-chip { min-height: 44px; } }

/* mobile390-touch：商城搜索/排序手机上够高 */
@media (max-width: 768px) {
  .shelf-search, .shelf-sort { min-height: 44px; }
}

.cover-pet-fig{width:72px;height:72px;display:block;margin:0 auto}
</style>

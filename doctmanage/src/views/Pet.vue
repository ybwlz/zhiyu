<!-- 宠物（网页版对照 App）：喂食/专注/睡眠/聊天五项（主页即本页）、
     心情/亲密度/成长真实值、领养/解锁/换养、改名、性格预设+自定义、
     喂养记录。气泡贴着宠物同容器，不脱离；失败不装空、不假成功。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="box-title">{{ $t('宠物') }}</h1>
      <span v-if="pet" class="box-count">{{ pet.coins }} {{ $t('知屿币') }}</span>
    </div>
    <div v-if="loading && !pet" class="box-tip">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="loadError && !pet" icon="smile" :title="$t('宠物没加载出来')" :text="loadError" :cta-text="$t('重试')" @cta="load" />
    <template v-else-if="pet">
      <div v-if="pet.adopted" class="pet-main">
        <div class="pet-stage">
          <button type="button" class="pet-face" :disabled="busy" :aria-label="$t('双击摸摸{p1}', { p1: $st(pet, 'name') })" @dblclick="interact('tap')">
            <span class="pet-fig"><PetFigure :species="pet.species" :state="petState" :label="$st(pet, 'name')" :tempo="petTempo(pet.species, pet.personality?.preset)" /></span>
          </button>
          <p v-if="bubble" class="pet-bubble" role="status">{{ bubble }}</p>
        </div>
        <div class="pet-info">
          <b class="pet-name">{{ $st(pet, 'name') }}</b>
          <span class="pet-meta">{{ $t('{stage}期 · 成长值 {growth}，{line}', { stage: petStageLabel(pet.stage), growth: pet.growth, line: growthLine(pet) }) }}</span>
          <span class="pet-meta">{{ $t('亲密度 {n} · Lv.{lv}，{line}', { n: pet.intimacy, lv: pet.intimacy_level, line: intimacyLine(pet) }) }}</span>
          <span class="pet-meta">{{ $t('心情：{label}（{value}）', { label: $st(pet.mood, 'label'), value: pet.mood?.value }) }}</span>
          <div class="pet-acts">
            <button type="button" class="primary" :disabled="busy || pet.checked_in_today" @click="checkin">{{ pet.checked_in_today ? $t('已喂食') : $t('喂食') }}</button>
            <button type="button" :disabled="busy" @click="interact('focus')">{{ $t('专注') }}</button>
            <button type="button" :disabled="busy" @click="interact('sleep')">{{ $t('睡眠') }}</button>
            <button type="button" :disabled="busy" @click="$router.push('/zhiyu/ai')">{{ $t('聊天') }}</button>
          </div>
          <p class="hint">{{ $t('双击它的头像是摸摸它（单击不打扰它）；专注陪伴后去') }}<a href="/zhiyu/focus" @click.prevent="$router.push('/zhiyu/focus')">{{ $t('专注页') }}</a>{{ $t('开始计时，喂养会自动记上。') }}</p>
        </div>
      </div>
      <EmptyState v-else icon="smile" :title="$t('还没有伙伴')" :text="$t('第一只免费领养，选哪只都行')" />

      <h2 class="sec-title">{{ pet.adopted ? $t('伙伴们') : $t('选一只伙伴') }}</h2>
      <p v-if="pet.adopted" class="hint">{{ $t('新伙伴也可以去') }}<a href="/zhiyu/mall" @click.prevent="$router.push('/zhiyu/mall')">{{ $t('商城') }}</a>{{ $t('领养和解锁，知屿币不够时商城签到能赚。') }}</p>
      <div class="grid">
        <div v-for="c in pet.catalog" :key="c.species" class="card" :class="{ current: c.current }">
          <span class="card-face"><PetFigure :species="c.species" :label="$st(c, 'default_name')" /></span>
          <b>{{ $st(c, 'default_name') }}</b>
          <span class="card-kind">{{ $st(c, 'kind') }}</span>
          <button v-if="c.current" type="button" disabled>{{ $t('正在陪你') }}</button>
          <template v-else-if="c.locked">
            <button v-if="unlockShortfall(c, pet.coins) > 0" type="button" disabled>{{ $t('还差') }} {{ unlockShortfall(c, pet.coins) }} {{ $t('币') }}</button>
            <button v-else type="button" :disabled="busy" @click="unlock(c)">{{ c.unlock_coins }} {{ $t('币解锁') }}</button>
            <span class="card-kind">{{ $t('解锁价') }} {{ c.unlock_coins }} {{ $t('知屿币，你现在有') }} {{ pet.coins }} {{ $t('枚') }}</span>
          </template>
          <button v-else type="button" :disabled="busy" @click="adopt(c)">{{ pet.adopted ? $t('换它陪你') : $t('领养它') }}</button>
        </div>
      </div>

      <template v-if="pet.adopted">
        <h2 class="sec-title">{{ $t('改名字') }}</h2>
        <div class="row-form">
          <input v-model="newName" maxlength="12" :placeholder="$st(pet, 'name')" @keyup.enter="rename" />
          <button type="button" :disabled="busy || !newName.trim() || newName.trim() === pet.name" @click="rename">{{ $t('保存') }}</button>
        </div>
        <h2 class="sec-title">{{ $t('性格') }}</h2>
        <div class="seg wrap">
          <button type="button" :disabled="busy" :class="{ on: !pet.personality?.preset }" @click="setPreset('')">{{ $t('跟随本性') }}</button>
          <button v-for="p in pet.personality?.presets || []" :key="p.id" type="button" :disabled="busy"
            :class="{ on: pet.personality?.preset === p.id }" @click="setPreset(p.id)">{{ $st(p, 'label') }}</button>
          <button type="button" :disabled="busy" :class="{ on: pet.personality?.preset === 'custom' }" @click="showCustom = true">{{ $t('自己写') }}</button>
        </div>
        <p v-if="presetDesc" class="hint">{{ presetDesc }}</p>
        <div v-if="showCustom || pet.personality?.preset === 'custom'" class="custom-box">
          <textarea v-model="customText" rows="4" maxlength="500" :aria-label="$t('写一句它说话的样子，比如：温柔耐心，爱用读书打比方')" :placeholder="$t('写一句它说话的样子，比如：温柔耐心，爱用读书打比方')"></textarea>
          <div class="custom-acts">
            <span class="hint">{{ customText.trim().length }} {{ $t('/ 500 字，保存后它在 AI 对话里就按这个性格说话') }}</span>
            <button type="button" :disabled="busy || customUnchanged" @click="saveCustom">{{ customUnchanged && customText.trim() ? $t('已是这个性格') : $t('保存性格') }}</button>
          </div>
        </div>
        <h2 class="sec-title">{{ $t('喂养记录') }}</h2>
        <template v-if="pet.logs?.length">
          <div v-for="(l, i) in pet.logs" :key="i" class="log-row">
            <span>{{ $st(l, 'label') }}</span><span class="log-meta">+{{ l.amount }} · {{ String(l.created_at || '').slice(0, 16) }}</span>
          </div>
          <p v-if="pet.logs.length >= 30" class="hint">{{ $t('只显示最近 30 条。') }}</p>
        </template>
        <p v-else class="hint">{{ $t('还没有喂养记录，喂食、完成专注或计划都会记在这里。') }}</p>
      </template>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { t as tr, serverText as st } from '@/i18n/index.js'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { petStageLabel } from '@/utils/webSync2.js'
import { unlockShortfall, checkinMsg, interactMsg, personalityError, intimacyLine, growthLine, petTempo } from '@/utils/webPet.js'
import EmptyState from '@/components/EmptyState.vue'
import PetFigure from '@/components/PetFigure.vue'
import { netErrorText, isUncertainResult, onNetRecovered } from '@/utils/netState.js'
import { useAuthStore } from '@/stores/auth.js'

const auth = useAuthStore()
const pet = ref(null)
const loading = ref(true)
const loadError = ref('')
const busy = ref(false)
const bubble = ref('')
const newName = ref('')
const showCustom = ref(false)
const customText = ref('')
const errMsg = (e, d) => netErrorText(e, d)
const petState = ref('idle') // idle|feed|focus|sleep：形态随刚做的事变，气泡贴在同一容器
const customUnchanged = computed(() => !customText.value.trim() || (pet.value?.personality?.preset === 'custom' && customText.value.trim() === (pet.value?.personality?.custom || '').trim()))
const presetDesc = computed(() => st((pet.value?.personality?.presets || []).find(p => p.id === pet.value?.personality?.preset), 'desc'))

// 自己写的性格没保存前是草稿：刷新/回前台重拉不许冲掉正在写的字
let customDirty = false
watch(customText, (v) => { customDirty = v.trim() !== (pet.value?.personality?.custom || '').trim() })
// 气泡若是心情说明就跟心情刷新；互动台词不被刷新盖掉
let bubbleIsMood = false
function applyPet(p) {
  pet.value = p
  window.dispatchEvent(new CustomEvent('zhiyu:pet-changed'))
  if (p?.personality?.preset === 'custom' && !customDirty) customText.value = p.personality.custom || ''
  if (p?.adopted && (!bubble.value || bubbleIsMood)) { bubble.value = st(p.mood, 'desc'); bubbleIsMood = true }
}
let loadSeq = 0
async function load() {
  const seq = ++loadSeq
  if (!pet.value) loading.value = true // 已有宠物时静默刷新，不塌成加载中
  try {
    const r = await api.get('/pet')
    if (seq !== loadSeq) return
    applyPet(r.data.pet); loadError.value = ''
  } catch (e) { if (seq === loadSeq) loadError.value = errMsg(e, tr('宠物加载失败，检查一下网络再重试')) }
  if (seq === loadSeq) loading.value = false
}
// 统一动作：防连点、失败不假成功；成功回 true 并把响应交给回调说话。
async function act(fn, onOk) {
  if (busy.value) return false
  busy.value = true
  try {
    const r = await fn()
    if (r.data.pet) applyPet(r.data.pet)
    if (onOk) onOk(r.data)
    return true
  } catch (e) {
    if (isUncertainResult(e)) {
      // 超时/断线：喂食/解锁可能已经生效，先重拉对账再说话，不假报失败
      toast.error(tr('结果没确认成，可能已经生效了，正在刷新核对'))
      load()
    } else toast.error(errMsg(e, tr('操作失败')))
    return false
  }
  finally { busy.value = false }
}
const checkin = () => act(() => api.post('/pet/checkin'), (d) => { petState.value = 'feed'; bubble.value = checkinMsg(d.fed); bubbleIsMood = false; toast.success(checkinMsg(d.fed)) })
const interact = (kind) => act(() => api.post('/pet/interact', { kind }), (d) => { petState.value = kind === 'sleep' ? 'sleep' : kind === 'focus' ? 'focus' : 'idle'; bubble.value = interactMsg(kind, d.fed); bubbleIsMood = false; if (kind === 'sleep') window.dispatchEvent(new CustomEvent('zhiyu:pet-sleep')) })
const adopt = (c) => act(() => api.post('/pet/adopt', { species: c.species }), () => toast.success(tr('{p1} 来陪你了', { p1: st(c, 'default_name') })))
async function unlock(c) {
  if (busy.value) return
  const short = unlockShortfall(c, pet.value.coins)
  if (short > 0) { toast.error(tr('知屿币不够，还差 {p1} 枚', { p1: short })); return }
  try { await confirmDialog(tr('花 {p1} 枚知屿币解锁{p2}？你现在有 {p3} 枚，解锁后剩 {p4} 枚。', { p1: c.unlock_coins, p2: st(c, 'default_name'), p3: pet.value.coins, p4: pet.value.coins - c.unlock_coins }), tr('解锁伙伴'), { confirmButtonText: tr('解锁'), cancelButtonText: tr('取消') }) }
  catch { return }
  await act(() => api.post('/pet/unlock', { species: c.species }), () => toast.success(tr('{p1} 解锁了，点「换它陪你」就能换', { p1: st(c, 'default_name') })))
}
async function rename() {
  const name = newName.value.trim()
  if (!name) { toast.error(tr('先写个新名字')); return }
  if (await act(() => api.post('/pet/rename', { name }), () => toast.success(tr('名字改好了')))) newName.value = ''
}
const setPreset = (id) => { showCustom.value = false; if ((pet.value?.personality?.preset || '') === id) return; return act(() => api.post('/pet/personality', { preset: id }), () => toast.success(tr('性格已更新'))) }
async function saveCustom() {
  const err = personalityError(customText.value)
  if (err) { toast.error(err); return }
  if (await act(() => api.post('/pet/personality', { preset: 'custom', custom: customText.value.trim() }), () => toast.success(tr('性格改好啦，它说话会按这个来')))) customDirty = false
}
// 换账号：旧账号的宠物/气泡/草稿不留给新会话，清掉重拉
watch(() => auth.user?.id, () => {
  pet.value = null; bubble.value = ''; bubbleIsMood = false
  newName.value = ''; customText.value = ''; customDirty = false
  showCustom.value = false; loadError.value = ''
  load()
})
onMounted(load)
let offNet = null
onMounted(() => { offNet = onNetRecovered(() => load()) })
onUnmounted(() => { if (offNet) offNet() })
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 24px 40px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-3); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; min-width: 40px; min-height: 40px; padding: 2px var(--sp-1); }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.pet-main { display: flex; gap: 16px; align-items: flex-start; padding: 12px 0; border-bottom: 1px solid var(--border); }
.pet-stage { display: flex; flex-direction: column; align-items: center; gap: 8px; flex-shrink: 0; width: 148px; }
.pet-face { width: 76px; height: 76px; border-radius: 50%; background: var(--bg-soft); border: 1px solid var(--border); display: flex; align-items: center; justify-content: center; color: var(--brand-1); cursor: pointer; font-family: inherit; }
.pet-fig { width: 60px; height: 60px; display: block; }
.pet-bubble { margin: 0; position: relative; background: var(--bg-soft); border: 1px solid var(--border); color: var(--text1); border-radius: 12px; padding: 8px 12px; font-size: var(--fs-sm); line-height: 1.55; text-align: center; }
.pet-info { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.pet-name { font-family: var(--font-display); font-size: 19px; color: var(--text1); }
.pet-meta { font-size: var(--fs-sm); color: var(--text2); line-height: 1.5; }
.pet-acts { display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; }
.pet-acts button, .card button, .row-form button, .custom-acts button { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; min-height: 40px; padding: 8px 16px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pet-acts button.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; font-weight: var(--fw-bold); }
/* 玄黑 brand 是浅金，白字看不清，成对换深字 */
:global(html[data-theme="black"] .pet-acts button.primary) { color: #1a1405; }
:global(html[data-theme="black"] .seg button.on) { color: #1a1405; }
/* 已喂食禁用态：底/字成对换成软底+次级字，四套主题都可读，不黑底黑字 */
.pet-acts button.primary:disabled { background: var(--bg-soft); border-color: var(--border); color: var(--text2); opacity: 1; }
.pet-acts button:disabled, .card button:disabled, .row-form button:disabled, .seg button:disabled { opacity: .55; cursor: default; }
.sec-title { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: 18px 0 var(--sp-2); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; }
.card { display: flex; flex-direction: column; align-items: center; gap: 5px; padding: 14px 10px; border: 1px solid var(--border); border-radius: 14px; color: var(--text1); text-align: center; }
.card.current { border-color: var(--brand-1); }
.card-face { width: 48px; height: 48px; display: block; }
.card-kind { font-size: var(--fs-xs); color: var(--text2); margin-bottom: 6px; line-height: 1.5; }
.row-form { display: flex; gap: 8px; flex-wrap: wrap; }
.row-form input { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; min-height: 40px; box-sizing: border-box; padding: 8px 14px; font-size: var(--fs-sm); font-family: inherit; }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; }
.seg.wrap { flex-wrap: wrap; border-radius: 18px; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; min-height: 40px; padding: 8px 14px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; font-weight: var(--fw-bold); }
.hint { font-size: var(--fs-xs); color: var(--text2); line-height: 1.6; }
.hint a { color: var(--brand-1); }
.custom-box { margin-top: 10px; max-width: 560px; }
.custom-box textarea { width: 100%; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; font-size: var(--fs-sm); font-family: inherit; line-height: 1.6; resize: vertical; }
.custom-acts { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 8px; flex-wrap: wrap; }
.log-row { display: flex; justify-content: space-between; gap: 12px; padding: 7px var(--sp-1); border-bottom: 1px solid var(--border); color: var(--text1); font-size: var(--fs-sm); }
.log-meta { color: var(--text2); white-space: nowrap; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } }
@media (max-width: 560px) {
  .pet-main { flex-direction: column; align-items: stretch; }
  .pet-stage { width: auto; }
}

/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>

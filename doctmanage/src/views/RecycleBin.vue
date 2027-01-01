<!-- 回收站（网站版对齐 App，2026-12-12；走查第四组 2026-12-26 补：
     加载失败不装空、防连点、批量恢复/彻底删、搜索、报错说人话、回前台刷新） -->
<template>
  <div class="box-page" :class="{ batching: batch }">
    <div class="box-head">
      <button class="box-back" type="button" :aria-label="$t('返回')" @click="$router.back()">←</button>
      <h1 class="box-title">{{ $t('回收站') }}</h1>
      <span class="box-count">{{ $t('{a} 篇 · 保留 30 天', { a: items.length }) }}</span>
      <button v-if="items.length" class="box-act" type="button" :disabled="locked" @click="toggleBatch">{{batch ? $t('取消批量') : $t('批量整理')}}</button>
      <button v-if="items.length && !batch" class="box-clear" type="button" :disabled="locked" @click="clearAll">{{ $t('清空') }}</button>
    </div>
    <p v-if="refreshError" class="box-refresh-err" role="alert">{{ refreshError }}
      <button type="button" @click="load()">{{ $t('重新加载') }}</button></p>
    <input v-if="items.length > 5 || q" v-model.trim="q" class="box-search" type="search"
      :placeholder="$t('按标题找')" :aria-label="$t('按标题找回收站里的笔记')" />
    <div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="loadError" icon="trash" :title="$t('回收站没加载出来')"
      :text="$t('不是空的，是这次没拉到，里面的笔记还在')" :cta-text="$t('重新加载')" @cta="load(true)" />
    <EmptyState v-else-if="!items.length" icon="trash" :title="$t('回收站是空的')"
      :text="$t('删掉的笔记会先放这里 30 天，期间能恢复')" :cta-text="$t('回书房')" @cta="$router.push('/zhiyu/admin')" />
    <p v-else-if="!shown.length" class="box-tip">{{ $t('没找到「{a}」，换个词试试', { a: q }) }}<br />
      <button class="box-clear-q" type="button" @click="q = ''">{{ $t('清空搜索') }}</button></p>
    <template v-else>
      <div v-for="d in shown" :key="d.id" class="box-item" :class="{ picked: picked.has(d.id) }"
        :tabindex="batch ? 0 : -1" :role="batch ? 'checkbox' : undefined" :aria-checked="batch ? picked.has(d.id) : undefined"
        :aria-label="batch ? $t('勾选《{a}》', { a: d.title || $t('未命名') }) : undefined"
        @click="batch && togglePick(d)" @keydown.enter.prevent.self="batch && togglePick(d)" @keydown.space.prevent.self="batch && togglePick(d)">
        <input v-if="batch" type="checkbox" class="box-check" :checked="picked.has(d.id)"
          :aria-label="$t('勾选：{a}', { a: d.title || $t('未命名') })" @click.stop="togglePick(d)" />
        <span class="box-main">
          <b class="box-name">{{d.title || $t('未命名')}}</b>
          <span class="box-meta">{{ $t('删除于 {a} · {b}', { a: fmt(d.deleted_at), b: leftText(d.days_left) }) }}</span>
        </span>
        <span v-if="!batch" class="box-acts">
          <button type="button" :disabled="locked" :aria-label="$t('恢复《{a}》', { a: d.title || $t('未命名') })" @click="restore(d)">{{busyId === d.id ? $t('处理中…') : $t('恢复')}}</button>
          <button type="button" class="danger" :disabled="locked" :aria-label="$t('彻底删除《{a}》', { a: d.title || $t('未命名') })" @click="purge(d)">{{ $t('彻底删除') }}</button>
        </span>
      </div>
    </template>
    <div v-if="batch" class="box-bar">
      <span class="box-bar-count">{{batchProgress || ($t('已勾 {a} 篇', { a: picked.size }))}}</span>
      <button type="button" :disabled="locked || !shown.length" @click="pickAllSeen">{{seenAllPicked ? $t('取消全选看到的') : $t('全选看到的')}}</button>
      <button type="button" :disabled="!picked.size || busy" @click="batchRestore">{{ $t('批量恢复') }}</button>
      <button type="button" class="danger" :disabled="!picked.size || busy" @click="batchPurge">{{ $t('批量彻底删') }}</button>
    </div>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'
import { humanError } from '@/utils/humanError.js'

const items = ref([])
const loading = ref(true)
const loadError = ref(false)
const refreshError = ref('')
const batchProgress = ref('')
const busy = ref(false)
const busyId = ref(null)
const locked = computed(() => busy.value || !!busyId.value)
const batch = ref(false)
const picked = ref(new Set())
const q = ref('')
const shown = computed(() => q.value
  ? items.value.filter(d => (d.title || tr('未命名')).toLowerCase().includes(q.value.toLowerCase())) : items.value)
const fmt = (s) => {
  const str = String(s || '')
  return str.length >= 16
    ? (str.slice(0, 4) === String(new Date().getFullYear()) ? str.slice(5, 16) : str.slice(0, 16))
    : str
}
const leftText = (d) => {
  const n = Number(d)
  if (!Number.isFinite(n)) return tr('30 天后自动彻底删除')
  if (n <= 0) return tr('今天就会自动彻底删除，想留赶紧恢复')
  if (n === 1) return tr('还剩 1 天，赶紧恢复')
  return tr('还剩 {a} 天', { a: n })
}

let loadSeq = 0
async function load(reset = false) {
  const seq = ++loadSeq
  if (reset) { loading.value = true; loadError.value = false }
  try {
    const r = await api.get('/recycle-bin')
    if (seq !== loadSeq) return
    items.value = r.data.items || []
    loadError.value = false; refreshError.value = ''
    // 勾选里已被别处处理掉的清掉，免得批量对着空气操作
    if (picked.value.size) picked.value = new Set([...picked.value].filter(id => items.value.some(x => x.id === id)))
  } catch (e) {
    if (seq !== loadSeq) return
    // 已有列表时刷新失败不吞列表：留着旧内容 + 明说可重试
    loadError.value = !items.value.length
    refreshError.value = items.value.length ? tr('没刷新成，下面还是之前的内容，里面的笔记还在。') : ''
  }
  if (seq === loadSeq) loading.value = false
}
async function restore(d) {
  if (busyId.value || busy.value) return
  busyId.value = d.id
  try {
    await api.post(`/recycle-bin/${d.id}/restore`)
    items.value = items.value.filter(x => x.id !== d.id)
    toast.success(tr('已恢复到书房'))
  } catch (e) { toast.error(humanError(e, tr('恢复没成功，可以重试'))); load() }
  busyId.value = null
}
async function confirmBox(msg, title, ok) {
  try {
    await confirmDialog(msg, title, { confirmButtonText: ok, cancelButtonText: tr('再想想'), type: 'warning' })
    return true
  } catch { return false }
}
async function purge(d) {
  if (busyId.value || busy.value) return
  if (!await confirmBox(tr('彻底删除「{a}」？这回真找不回来了。', { a: d.title || tr('未命名') }), tr('彻底删除'), tr('彻底删除'))) return
  busyId.value = d.id
  try {
    await api.delete(`/recycle-bin/${d.id}`)
    items.value = items.value.filter(x => x.id !== d.id)
    toast.success(tr('已彻底删除'))
  } catch (e) { toast.error(humanError(e, tr('删除没成功，可以重试'))); load() }
  busyId.value = null
}
async function clearAll() {
  if (locked.value) return
  if (!await confirmBox(tr('清空回收站里全部 {a} 篇？{b}全部彻底删除，找不回来。', { a: items.value.length, b: q.value ? tr('（搜索只筛显示，清空会删全部，不只是看到的）') : '' }), tr('清空回收站'), tr('清空'))) return
  busy.value = true
  try {
    await api.delete('/recycle-bin')
    items.value = []
    toast.success(tr('回收站已清空'))
  } catch (e) { toast.error(humanError(e, tr('清空没成功，可以重试'))); load() }
  busy.value = false
}
function toggleBatch() { if (locked.value) return; batch.value = !batch.value; picked.value = new Set() }
function togglePick(d) {
  if (locked.value) return
  const s = new Set(picked.value)
  s.has(d.id) ? s.delete(d.id) : s.add(d.id)
  picked.value = s
}
// 全选看到的只增不减（2026-12-30 三走）：搜一批勾一批，换词再勾
// 不许把前一批勾选冲掉；看到的全勾上时再点只取消看到的这一批
const seenAllPicked = computed(() =>
  shown.value.length > 0 && shown.value.every(x => picked.value.has(x.id)))
function pickAllSeen() {
  if (locked.value) return
  const s = new Set(picked.value)
  if (seenAllPicked.value) shown.value.forEach(x => s.delete(x.id))
  else shown.value.forEach(x => s.add(x.id))
  picked.value = s
}
// 批量逐篇走单篇接口；部分失败只留没成的勾着，可只重试没成的
async function runBatch(kind) {
  const ids = [...picked.value]
  if (!ids.length || locked.value) return
  if (kind === 'purge' &&
      !await confirmBox(tr('彻底删除勾选的 {a} 篇？没勾的不会动，删了找不回来。', { a: ids.length }), tr('批量彻底删'), tr('彻底删除'))) return
  busy.value = true
  const failed = []
  let done = 0
  for (const id of ids) {
    batchProgress.value = tr('正在处理第 {a}/{b} 篇…', { a: ++done, b: ids.length })
    try {
      if (kind === 'restore') await api.post(`/recycle-bin/${id}/restore`)
      else await api.delete(`/recycle-bin/${id}`)
      items.value = items.value.filter(x => x.id !== id)
    } catch (e) { if (e?.response?.status !== 404) failed.push(id) } // 404=已不存在/已过期，不留幽灵勾选
  }
  busy.value = false; batchProgress.value = ''
  if (failed.length) {
    picked.value = new Set(failed)
    toast.error(tr('{a} 篇成了，{b} 篇没成，已勾好可以只重试没成的', { a: ids.length - failed.length, b: failed.length }))
  } else {
    toast.success(kind === 'restore' ? tr('已恢复 {a} 篇到书房', { a: ids.length }) : tr('已彻底删除 {a} 篇', { a: ids.length }))
    toggleBatch()
  }
}
const batchRestore = () => runBatch('restore')
const batchPurge = () => runBatch('purge')
const onVis = () => { if (!document.hidden && !batch.value && !busy.value && !busyId.value) load() }
onMounted(() => { load(true); document.addEventListener('visibilitychange', onVis); window.addEventListener('zhiyu:net-recovered', onVis) })
onBeforeUnmount(() => { document.removeEventListener('visibilitychange', onVis); window.removeEventListener('zhiyu:net-recovered', onVis) })
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: var(--sp-3); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
.box-count { font-size: var(--fs-sm); color: var(--text2); margin-right: auto; }
.box-act, .box-clear { min-height: 40px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 5px 14px; cursor: pointer; font-size: var(--fs-sm); }
.box-clear { color: #cf3a3a; }
.box-act:disabled, .box-clear:disabled { opacity: .5; cursor: default; }
.box-search { width: 100%; box-sizing: border-box; min-height: 40px; border: 1px solid var(--border); border-radius: 999px; background: transparent; color: var(--text1); padding: 8px 16px; font-size: var(--fs-sm); margin-bottom: var(--sp-2); }
.box-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.box-item { display: flex; align-items: center; gap: 10px; padding: 9px var(--sp-1); border-bottom: 1px solid var(--border); box-sizing: border-box; }
.box-item.picked { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.box-check { width: 18px; height: 18px; accent-color: var(--brand-1); flex: none; }
.box-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.box-name { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1); overflow-wrap: anywhere; }
.box-meta { font-size: var(--fs-xs); color: var(--text2); }
.box-acts { display: flex; gap: 6px; flex: none; }
.box-acts button { min-height: 40px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 4px 12px; cursor: pointer; font-size: var(--fs-sm); }
.box-acts button.danger { color: #cf3a3a; }
.box-acts button:disabled { opacity: .5; cursor: default; }
.box-bar { position: fixed; left: 50%; transform: translateX(-50%); bottom: 18px; z-index: 40; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: center; max-width: calc(100vw - 24px); background: var(--bg-soft, var(--bg)); border: 1px solid var(--border); border-radius: 999px; padding: 8px 14px; box-shadow: 0 8px 28px rgba(0,0,0,.18); box-sizing: border-box; }
.box-bar-count { font-size: var(--fs-sm); color: var(--text1); font-weight: var(--fw-bold); }
.box-page.batching { padding-bottom: 96px; }
.box-bar button { min-height: 40px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 6px 16px; cursor: pointer; font-size: var(--fs-sm); }
.box-bar button.danger { color: #cf3a3a; }
.box-bar button:disabled { opacity: .45; cursor: default; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-item { flex-wrap: wrap; } .box-acts { margin-left: auto; } }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }

.box-refresh-err { color: var(--danger, #cf3a3a); font-size: var(--fs-sm); line-height: 1.6; margin: 0 0 var(--sp-2); }
.box-refresh-err button, .box-clear-q { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 3px 12px; cursor: pointer; font-size: var(--fs-sm); margin-top: 6px; }
.box-act:disabled { opacity: .5; cursor: default; }

@media (max-width: 900px) {
  .box-bar { bottom: calc(72px + var(--sab, 0px)); border-radius: 18px; width: calc(100vw - 24px); }
  .box-bar button { padding: 6px 12px; }
  .box-page.batching { padding-bottom: calc(190px + var(--sab, 0px)); }
}
</style>

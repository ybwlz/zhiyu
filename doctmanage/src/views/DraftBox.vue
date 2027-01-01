<!-- 草稿箱（网站版对齐 App，2026-12-12；走查第四组 2026-12-26 补：
     加载失败不装空、防连点（完成连点不重复转正）、批量删除/丢弃、搜索、
     报错说人话、回前台刷新。新建草稿可「完成」转正；删除只删草稿不动正式笔记。 -->
<template>
  <div class="box-page" :class="{ batching: batch }">
    <div class="box-head">
      <button class="box-back" type="button" :aria-label="$t('返回')" @click="$router.back()">←</button>
      <h1 class="box-title">{{ $t('草稿箱') }}</h1>
      <span class="box-count">{{ $t('{a} 篇', { a: drafts.length + docDrafts.length }) }}</span>
      <button v-if="drafts.length + docDrafts.length" class="box-act" type="button" :disabled="locked" @click="toggleBatch">{{batch ? $t('取消批量') : $t('批量整理')}}</button>
      <button v-if="drafts.length && !batch" class="box-clear" type="button" :disabled="locked" @click="clearAll">{{ $t('清空新建草稿') }}</button>
    </div>
    <input v-if="drafts.length + docDrafts.length > 5 || q" v-model.trim="q" class="box-search" type="search"
      :placeholder="$t('按标题找')" :aria-label="$t('按标题找草稿')" />
    <p v-if="refreshError" class="box-refresh-err" role="alert">{{ refreshError }}
      <button type="button" @click="load()">{{ $t('重新加载') }}</button></p>
    <div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
    <EmptyState v-else-if="loadError" icon="pen" :title="$t('草稿箱没加载出来')"
      :text="$t('不是空的，是这次没拉到，草稿都还在')" :cta-text="$t('重新加载')" @cta="load(true)" />
    <EmptyState v-else-if="!drafts.length && !docDrafts.length" icon="pen" :title="$t('草稿箱是空的')"
      :text="$t('新建笔记会先存在这里，点「完成」才进书房')" :cta-text="$t('写一篇')" @cta="$router.push('/zhiyu/edit')" />
    <p v-else-if="!shownDrafts.length && !shownDocDrafts.length" class="box-tip">{{ $t('没找到「{a}」，换个词试试', { a: q }) }}<br /><button class="box-clear-q" type="button" @click="q = ''">{{ $t('清空搜索') }}</button></p>
    <template v-else>
      <div v-for="d in shownDrafts" :key="'n' + d.id" class="box-item" :class="{ picked: picked.has('n' + d.id) }"
           role="button" tabindex="0" @click="onItem('n' + d.id, () => openDraft(d))" @keyup.enter="onItem('n' + d.id, () => openDraft(d))" @keydown.space.prevent.self="onItem('n' + d.id, () => openDraft(d))">
        <input v-if="batch" type="checkbox" class="box-check" :checked="picked.has('n' + d.id)"
          :aria-label="$t('勾选：{a}', { a: d.title || $t('未命名草稿') })" @click.stop="togglePick('n' + d.id)" />
        <span class="box-main">
          <span class="box-tag">{{ $t('新建草稿') }}</span>
          <b class="box-name">{{d.title || $t('未命名草稿')}}</b>
          <span v-if="firstLine(d.excerpt || d.content)" class="box-excerpt">{{ firstLine(d.excerpt || d.content) }}</span>
          <span class="box-meta">{{ $t('{a} 字', { a: d.word_count || 0 }) }}<span class="box-date">{{ fmt(d.updated_at) }}</span></span>
        </span>
        <span v-if="!batch" class="box-acts" @click.stop>
          <button type="button" class="primary" :disabled="locked" @click="publish(d)">{{busyId === 'n' + d.id ? $t('处理中…') : $t('完成')}}</button>
          <button type="button" :disabled="locked" @click.stop="toggleMore(d, $event)">{{ $t('更多') }}</button>
        </span>
      </div>
      <div v-for="d in shownDocDrafts" :key="'d' + d.doc_id" class="box-item" :class="{ picked: picked.has('d' + d.doc_id) }"
           role="button" tabindex="0" @click="onItem('d' + d.doc_id, () => openDocDraft(d))" @keyup.enter="onItem('d' + d.doc_id, () => openDocDraft(d))" @keydown.space.prevent.self="onItem('d' + d.doc_id, () => openDocDraft(d))">
        <input v-if="batch" type="checkbox" class="box-check" :checked="picked.has('d' + d.doc_id)"
          :aria-label="$t('勾选：{a}', { a: d.title || $t('未命名') })" @click.stop="togglePick('d' + d.doc_id)" />
        <span class="box-main">
          <span class="box-tag alt">{{ $t('修改稿 · 未发布') }}</span>
          <b class="box-name">{{d.title || $t('未命名')}}</b>
          <span v-if="firstLine(d.excerpt)" class="box-excerpt">{{ firstLine(d.excerpt) }}</span>
          <span class="box-meta">{{ $t('{a} 字 · 线上版还没变', { a: d.word_count || 0 }) }}<span class="box-date">{{ fmt(d.updated_at) }}</span></span>
        </span>
        <span v-if="!batch" class="box-acts" @click.stop>
          <button type="button" class="danger" :disabled="locked" @click="discardDocDraft(d)">{{ $t('丢弃修改稿') }}</button>
        </span>
      </div>
    </template>
    <!-- 草稿行「更多」菜单：出题/闪卡/删除收纳，主动作只留完成 -->
    <div v-if="moreKey" class="box-more-menu" role="menu" :aria-label="$t('草稿更多操作')" v-trap.menu="closeMore" :style="{ left: morePos.x + 'px', top: morePos.y + 'px' }" @click.stop>
      <button type="button" :disabled="!!pipelineBusy" @click="closeMore(); startPipeline(moreDraft, 'questions')">{{ $t('出题') }}</button>
      <button type="button" :disabled="!!pipelineBusy" @click="closeMore(); startPipeline(moreDraft, 'flashcards')">{{ $t('生成闪卡') }}</button>
      <button type="button" class="danger" @click="closeMore(); removeDraft(moreDraft)">{{ $t('删除草稿') }}</button>
    </div>
    <div v-if="batch" class="box-bar">
      <span class="box-bar-count">{{ $t('已勾 {a} 篇', { a: picked.size }) }}</span>
      <button type="button" :disabled="locked || (!shownDrafts.length && !shownDocDrafts.length)" @click="pickAllSeen">{{seenAllPicked ? $t('取消全选看到的') : $t('全选看到的')}}</button>
      <button type="button" class="danger" :disabled="!picked.size || busy" @click="batchRemove">{{ $t('批量删除/丢弃') }}</button>
    </div>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'
import { aiTaskTitle, registerAiTask } from '@/utils/webPipeline.js'
import { humanError } from '@/utils/humanError.js'

const router = useRouter()
const drafts = ref([])
const docDrafts = ref([])
const loading = ref(true)
const loadError = ref(false)
const refreshError = ref('')
const busy = ref(false)
const busyId = ref(null)
const pipelineBusy = ref('')
const locked = computed(() => busy.value || !!busyId.value || !!pipelineBusy.value) // 批量/单篇/流水线同一把锁
const batch = ref(false)
const picked = ref(new Set())
const q = ref('')
const shownDrafts = computed(() => q.value
  ? drafts.value.filter(d => (d.title || tr('未命名草稿')).toLowerCase().includes(q.value.toLowerCase())) : drafts.value)
const shownDocDrafts = computed(() => q.value
  ? docDrafts.value.filter(d => (d.title || tr('未命名')).toLowerCase().includes(q.value.toLowerCase())) : docDrafts.value)

const firstLine = (s) => {
  for (const line of String(s || '').split('\n')) {
    const t = line.replace(/[#>*`~|]/g, '').trim()
    if (t) return t.length > 60 ? t.slice(0, 60) + '…' : t
  }
  return ''
}
const fmt = (s) => {
  const str = String(s || '')
  return str.length >= 16
    ? (str.slice(0, 4) === String(new Date().getFullYear()) ? str.slice(5, 16) : str.slice(0, 16))
    : str
}
const openDraft = (d) => router.push('/zhiyu/edit?draft=' + d.id)
const openDocDraft = (d) => router.push('/zhiyu/edit/' + d.doc_id)
function onItem(key, open) { if (locked.value) return; if (batch.value) togglePick(key); else open() }

let loadSeq = 0
async function load(reset = false) {
  const seq = ++loadSeq
  if (reset) { loading.value = true; loadError.value = false }
  try {
    const r = await api.get('/drafts')
    if (seq !== loadSeq) return
    drafts.value = r.data.drafts || []
    docDrafts.value = r.data.doc_drafts || []
    // 剪掉已被别处处理掉的幽灵勾选
    if (picked.value.size) {
      const alive = new Set([...drafts.value.map(d => 'n' + d.id), ...docDrafts.value.map(d => 'd' + d.doc_id)])
      picked.value = new Set([...picked.value].filter(k => alive.has(k)))
    }
    loadError.value = false; refreshError.value = ''
  } catch (e) {
    if (seq !== loadSeq) return
    // 已有列表时刷新失败不吞列表：留旧内容 + 明说可重试（与回收站同口径）
    const has = drafts.value.length + docDrafts.value.length > 0
    loadError.value = !has
    refreshError.value = has ? tr('没刷新成，下面还是之前的内容，草稿都还在。') : ''
  }
  if (seq === loadSeq) loading.value = false
}
// AI 流水线：从草稿出题/生成闪卡，明确点才建任务，产物待确认进任务中心
async function startPipeline(d, target) {
  if (pipelineBusy.value || busyId.value) return
  pipelineBusy.value = d.id + ':' + target
  try {
    const payload = { kind: 'pipeline', target, draft_id: d.id }
    const r = await api.post('/ai/tasks', payload)
    const taskId = r.data?.data?.task_id
    if (!taskId) throw new Error(tr('任务没建起来'))
    registerAiTask({
      taskId, kind: 'pipeline', target,
      title: aiTaskTitle('pipeline', target, d.title || tr('未命名草稿')),
      status: r.data.data.status || 'pending',
      params: payload, savedItems: [],
      at: new Date().toLocaleString('zh-CN', { hour12: false }),
    })
    toast.success(tr('已开始，去任务中心看进度'))
    router.push('/zhiyu/tasks')
  } catch (e) {
    toast.error(humanError(e, tr('没建起来，稍后再试')))
  }
  pipelineBusy.value = ''
}
async function publish(d) {
  if (locked.value) return
  busyId.value = 'n' + d.id
  try {
    const r = await api.post(`/drafts/${d.id}/publish`, {})
    toast.success(tr('已完成，进书房了'))
    router.push('/zhiyu/edit/' + r.data.id)
  } catch (e) {
    toast.error(humanError(e, tr('完成没成功，可以重试')))
    busyId.value = null
    load() // 可能已在别处发布，残留行对账清掉
  }
}
async function confirmBox(msg, title, ok) {
  try {
    await confirmDialog(msg, title, { confirmButtonText: ok, cancelButtonText: tr('再想想'), type: 'warning' })
    return true
  } catch { return false }
}
async function removeDraft(d) {
  if (locked.value) return
  if (!await confirmBox(tr('删除草稿「{a}」？删了找不回来。', { a: d.title || tr('未命名草稿') }), tr('删除草稿'), tr('删除'))) return
  busyId.value = 'n' + d.id
  try {
    await api.delete(`/drafts/${d.id}`)
    drafts.value = drafts.value.filter(x => x.id !== d.id)
    toast.success(tr('草稿已删除'))
  } catch (e) { toast.error(humanError(e, tr('删除没成功，可以重试'))); load() }
  busyId.value = null
}
async function discardDocDraft(d) {
  if (locked.value) return
  if (!await confirmBox(tr('丢弃「{a}」的修改稿？线上版保持原样。', { a: d.title || tr('未命名') }), tr('丢弃修改稿'), tr('丢弃'))) return
  busyId.value = 'd' + d.doc_id
  try {
    await api.delete(`/docs/${d.doc_id}/draft`)
    docDrafts.value = docDrafts.value.filter(x => x.doc_id !== d.doc_id)
    toast.success(tr('修改稿已丢弃'))
  } catch (e) { toast.error(humanError(e, tr('丢弃没成功，可以重试'))); load() }
  busyId.value = null
}
async function clearAll() {
  if (locked.value) return
  const keep = docDrafts.value.length
  if (!await confirmBox(
    tr('清空全部 {a} 篇新建草稿？删了找不回来。', { a: drafts.value.length }) +
    (keep ? tr('{a} 篇修改稿不受影响。', { a: keep }) : ''), tr('清空草稿箱'), tr('清空'))) return
  busy.value = true
  try {
    await api.delete('/drafts')
    drafts.value = []
    toast.success(tr('新建草稿已清空'))
  } catch (e) { toast.error(humanError(e, tr('清空没成功，可以重试'))); load() }
  busy.value = false
}
function toggleBatch() { if (locked.value) return; batch.value = !batch.value; picked.value = new Set() }
function togglePick(key) {
  if (locked.value) return
  const s = new Set(picked.value)
  s.has(key) ? s.delete(key) : s.add(key)
  picked.value = s
}
// 全选看到的只增不减（2026-12-30 三走）：搜一批勾一批，换词再勾
// 不许把前一批勾选冲掉；看到的全勾上时再点只取消看到的这一批
const seenKeys = () => [
  ...shownDrafts.value.map(d => 'n' + d.id),
  ...shownDocDrafts.value.map(d => 'd' + d.doc_id),
]
const seenAllPicked = computed(() => {
  const keys = seenKeys()
  return keys.length > 0 && keys.every(k => picked.value.has(k))
})
function pickAllSeen() {
  if (locked.value) return
  const s = new Set(picked.value)
  if (seenAllPicked.value) seenKeys().forEach(k => s.delete(k))
  else seenKeys().forEach(k => s.add(k))
  picked.value = s
}
// 批量：新建草稿删除 + 修改稿丢弃混勾，逐篇走单篇接口；
// 部分失败只留没成的勾着，可只重试没成的。正式笔记/线上版不动。
async function batchRemove() {
  const keys = [...picked.value]
  if (!keys.length || locked.value) return
  const nNew = keys.filter(k => k[0] === 'n').length
  const nDoc = keys.length - nNew
  const parts = []
  if (nNew) parts.push(tr('{a} 篇新建草稿删掉', { a: nNew }))
  if (nDoc) parts.push(tr('{a} 篇修改稿丢弃（线上版保持原样）', { a: nDoc }))
  if (!await confirmBox(tr('{a}？没勾的不会动。', { a: parts.join(tr('，')) }), tr('批量整理草稿'), tr('就这样'))) return
  busy.value = true
  const failed = []
  for (const key of keys) {
    try {
      if (key[0] === 'n') {
        await api.delete('/drafts/' + key.slice(1))
        drafts.value = drafts.value.filter(x => 'n' + x.id !== key)
      } else {
        await api.delete(`/docs/${key.slice(1)}/draft`)
        docDrafts.value = docDrafts.value.filter(x => 'd' + x.doc_id !== key)
      }
    } catch (e) { if (e?.response?.status !== 404) failed.push(key) } // 404=已不存在，不留幽灵勾选重试
  }
  busy.value = false
  if (failed.length) {
    picked.value = new Set(failed)
    toast.error(tr('{a} 篇成了，{b} 篇没成，已勾好可以只重试没成的', { a: keys.length - failed.length, b: failed.length }))
  } else {
    toast.success(tr('已处理 {a} 篇草稿', { a: keys.length }))
    toggleBatch()
  }
}
// 行内更多菜单（固定定位不被裁）：点别处/Esc/滚动关
const moreKey = ref(null)
const moreDraft = ref(null)
const morePos = ref({ x: 0, y: 0 })
function toggleMore(d, ev) {
  if (moreKey.value === d.id) { closeMore(); return }
  const r = ev.currentTarget.getBoundingClientRect()
  morePos.value = {
    x: Math.max(8, Math.min(r.left, window.innerWidth - 190)),
    y: r.bottom + 6 + 150 > window.innerHeight ? Math.max(8, r.top - 150) : r.bottom + 6,
  }
  moreDraft.value = d
  moreKey.value = d.id
}
function closeMore() { moreKey.value = null; moreDraft.value = null }
const onEsc = (e) => { if (e.key === 'Escape') closeMore() }
const onVis = () => { if (!document.hidden && !batch.value && !busy.value && !busyId.value) load() }
onMounted(() => {
  load(true)
  document.addEventListener('visibilitychange', onVis)
  window.addEventListener('zhiyu:net-recovered', onVis)
  document.addEventListener('click', closeMore)
  document.addEventListener('keydown', onEsc)
  window.addEventListener('scroll', closeMore, true)
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', onVis)
  window.removeEventListener('zhiyu:net-recovered', onVis)
  document.removeEventListener('click', closeMore)
  document.removeEventListener('keydown', onEsc)
  window.removeEventListener('scroll', closeMore, true)
})
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: var(--sp-3); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
.box-count { font-size: var(--fs-sm); color: var(--text2); margin-right: auto; }
.box-act, .box-clear { box-sizing: border-box; line-height: 1.25; min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 14px; cursor: pointer; font-size: var(--fs-sm); }
.box-act { color: var(--text1); }
.box-act:disabled, .box-clear:disabled { opacity: .5; cursor: default; }
.box-search { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 999px; background: transparent; color: var(--text1); min-height: 40px; padding: 7px 14px; font-size: var(--fs-sm); margin-bottom: var(--sp-2); }
.box-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.box-item { display: flex; align-items: flex-start; gap: 10px; padding: 9px var(--sp-1); border-bottom: 1px solid var(--border); cursor: pointer; box-sizing: border-box; }
.box-item:hover { background: color-mix(in srgb, var(--brand-1) 4%, transparent); }
.box-item.picked { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.box-check { width: 18px; height: 18px; margin-top: 3px; accent-color: var(--brand-1); flex: none; }
.box-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.box-tag { align-self: flex-start; font-size: 10.5px; font-weight: var(--fw-bold); color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 11%, transparent); border-radius: 999px; padding: 3px 9px; }
.box-tag.alt { color: #b26a1b; background: rgba(178, 106, 27, .12); }
.box-name { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1); overflow-wrap: anywhere; }
.box-excerpt { font-size: var(--fs-md); color: var(--text2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.box-meta { font-size: var(--fs-xs); color: var(--text2); display: flex; }
.box-date { margin-left: auto; }
.box-acts { display: flex; gap: 6px; flex: none; flex-wrap: wrap; justify-content: flex-end; }
.box-acts button { box-sizing: border-box; line-height: 1.25; min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 4px 12px; cursor: pointer; font-size: var(--fs-sm); }
.box-acts button.danger { color: #cf3a3a; }
.box-acts button.primary { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); color: var(--brand-1); font-weight: var(--fw-bold); }
.box-more-menu { position: fixed; z-index: 60; min-width: 168px; display: flex; flex-direction: column; padding: 6px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg); box-shadow: 0 12px 36px rgba(0,0,0,.28); }
.box-more-menu button { box-sizing: border-box; line-height: 1.25; min-height: 40px; border: none; background: transparent; color: var(--text1); text-align: left; padding: 9px 12px; border-radius: 8px; font-size: var(--fs-sm); cursor: pointer; }
.box-more-menu button:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.box-more-menu button.danger { color: #cf3a3a; }
.box-more-menu button:disabled { opacity: .5; cursor: default; }
.box-acts button:disabled { opacity: .5; cursor: default; }
.box-bar { position: fixed; left: 50%; transform: translateX(-50%); bottom: 18px; z-index: 40; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: center; max-width: calc(100vw - 24px); background: var(--bg-soft, var(--bg)); border: 1px solid var(--border); border-radius: 999px; padding: 8px 14px; box-shadow: 0 8px 28px rgba(0,0,0,.18); box-sizing: border-box; }
.box-bar-count { font-size: var(--fs-sm); color: var(--text1); font-weight: var(--fw-bold); }
.box-page.batching { padding-bottom: 96px; }
.box-bar button { box-sizing: border-box; line-height: 1.25; min-height: 40px; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 6px 16px; cursor: pointer; font-size: var(--fs-sm); }
.box-bar button.danger { color: #cf3a3a; }
.box-bar button:disabled { opacity: .45; cursor: default; }
@media (max-width: 900px) {
  .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); }
  .box-item { flex-wrap: wrap; }
  .box-acts { justify-content: flex-end; }
  .box-bar { bottom: calc(72px + var(--sab, 0px)); border-radius: 18px; width: calc(100vw - 24px); }
  .box-bar button { padding: 6px 12px; }
  .box-page.batching { padding-bottom: calc(190px + var(--sab, 0px)); }
}
.box-refresh-err { color: var(--danger, #cf3a3a); font-size: var(--fs-sm); line-height: 1.6; margin: 0 0 var(--sp-2); }
.box-refresh-err button, .box-clear-q { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; min-height: 40px; padding: 3px 12px; cursor: pointer; font-size: var(--fs-sm); margin-top: 6px; }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>

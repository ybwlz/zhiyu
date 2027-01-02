<!-- 学习计划（网页补页，与 App 同接口）：列表/新建/标完成/归档。
     加载失败明说可重试不装空；操作失败留原地不假成功。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="box-title">{{ $t('学习计划') }}</h1>
      <span class="box-count">{{ $t('专注完成会自动推进计划进度') }}</span>
    </div>
    <div class="chips">
      <button v-for="s in filters" :key="s.key" type="button" class="chip"
        :class="{ on: status === s.key }" @click="pick(s.key)">{{ $t(s.label) }}</button>
      <button type="button" class="chip" :class="{ on: showForm }" @click="showForm = !showForm">{{ $t('新建计划') }}</button>
    </div>

    <form v-if="showForm" class="form-col" @submit.prevent="create">
      <label>{{ $t('计划名') }}<input v-model="form.title" maxlength="100" :aria-label="$t('如 两周刷完高数上')" :placeholder="$t('如 两周刷完高数上')" /></label>
      <label>{{ $t('目标类型') }} <select v-model="form.target_type">
          <option value="minutes">{{ $t('专注分钟数') }}</option>
          <option value="review">{{ $t('复习篇数') }}</option>
          <option value="read">{{ $t('阅读进度（%）') }}</option>
        </select>
      </label>
      <label>{{ $t('目标值') }}<input v-model.number="form.target_value" type="number" min="1" :max="form.target_type === 'read' ? 100 : undefined" /></label>
      <label>{{ $t('截止日（可空）') }}<input v-model="form.deadline" type="date" /></label>
      <p v-if="!form.title.trim() || !(form.target_value > 0) || (form.target_type === 'read' && form.target_value > 100)" class="hint">{{ $t('计划名和大于 0 的目标值都填了才能建{a}', { a: form.target_type === 'read' ? $t('；阅读进度目标最多 100') : '' }) }}</p>
      <button type="submit" class="pill primary submit"
        :disabled="busy || !form.title.trim() || !(form.target_value > 0) || (form.target_type === 'read' && form.target_value > 100)">
        {{busy ? $t('建计划中…') : $t('建好这个计划')}}</button>
    </form>

    <div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="done">
      <p>{{ $t('{a}，没加载出来，不代表没有计划。', { a: loadError }) }}</p>
      <button type="button" class="pill primary" @click="load">{{ $t('重试') }}</button>
    </div>
    <template v-else>
      <EmptyState v-if="!plans.length" icon="calendar" :title="$t('这里还没有计划')"
        :text="status ? $t('换个状态看看，或新建一个计划') : $t('新建一个计划，专注完成会自动推进进度')"
        :cta-text="$t('新建计划')" @cta="showForm = true" />
      <div v-for="p in plans" :key="p.id" class="plan">
        <div class="plan-top">
          <b>{{ p.title }}</b>
          <span class="tag">{{ statusLabel(p.status) }}</span>
          <span v-if="p.overdue && p.status === 'active'" class="tag bad">{{ $t('已逾期 {a} 天', { a: -p.days_left }) }}</span>
          <span v-else-if="p.days_left != null && p.status === 'active'" class="tag">{{ $t('还剩 {a} 天', { a: p.days_left }) }}</span>
        </div>
        <p class="meta">{{ typeLabel(p.target_type) }} {{ p.current_value }} / {{ p.target_value }}<span v-if="p.deadline"> {{ $t('· 截止 {a}', { a: p.deadline }) }}</span></p>
        <p v-if="p.docs?.length" class="meta">{{ $t('关联笔记：{a}', { a: p.docs.map(d => d.available === false ? $t('笔记已不可见') : d.title).join($t('、')) }) }}</p>
        <p v-if="p.review_note" class="meta">{{ p.review_note }}</p>
        <div class="bar"><div class="bar-fill" :style="{ width: Math.round((p.progress || 0) * 100) + '%' }"></div></div>
        <div v-if="p.status !== 'active'" class="row-acts">
          <button type="button" class="pill small primary" :disabled="busyId === p.id" @click="restore(p)">{{ $t('恢复进行中') }}</button>
          <button type="button" class="pill small" @click="toggleEdit(p)">{{editId === p.id ? $t('收起编辑') : $t('编辑')}}</button>
          <button type="button" class="pill small" @click="toggleDocs(p)">{{docsOpenId === p.id ? $t('收起关联') : $t('关联笔记')}}</button>
          <button type="button" class="pill small danger" :disabled="busyId === p.id" @click="del(p)">{{ $t('删除计划') }}</button>
        </div>
        <div v-if="p.status === 'active'" class="row-acts">
          <button type="button" class="pill small primary" :disabled="busyId === p.id" @click="act(p, 'done')">{{ $t('标为完成') }}</button>
          <button type="button" class="pill small" :disabled="busyId === p.id" @click="act(p, 'archive')">{{ $t('归档') }}</button>
          <button type="button" class="pill small" @click="$router.push({ path: '/zhiyu/focus', query: { plan_id: p.id, plan_title: p.title } })">{{ $t('去专注') }}</button>
          <button type="button" class="pill small" @click="toggleEdit(p)">{{editId === p.id ? $t('收起编辑') : $t('编辑')}}</button>
          <button type="button" class="pill small" @click="toggleDocs(p)">{{docsOpenId === p.id ? $t('收起关联') : $t('关联笔记')}}</button>
          <button type="button" class="pill small danger" :disabled="busyId === p.id" @click="del(p)">{{ $t('删除计划') }}</button>
        </div>
        <form v-if="editId === p.id" class="form-col edit-form" @submit.prevent="saveEdit(p)">
          <label>{{ $t('计划名') }}<input v-model="editForm.title" maxlength="100" :aria-label="$t('计划名')" /></label>
          <label>{{ $t('目标类型') }} <select v-model="editForm.target_type">
              <option value="minutes">{{ $t('专注分钟数') }}</option>
              <option value="review">{{ $t('复习篇数') }}</option>
              <option value="read">{{ $t('阅读进度（%）') }}</option>
            </select>
          </label>
          <label>{{ $t('目标值') }}<input v-model.number="editForm.target_value" type="number" min="1" :max="editForm.target_type === 'read' ? 100 : undefined" /></label>
          <label>{{ $t('截止日（可空）') }}<input v-model="editForm.deadline" type="date" /></label>
          <p v-if="!editForm.title.trim() || !(editForm.target_value > 0) || (editForm.target_type === 'read' && editForm.target_value > 100)" class="hint">{{ $t('计划名和大于 0 的目标值都填了才能保存{a}', { a: editForm.target_type === 'read' ? $t('；阅读进度目标最多 100') : '' }) }}</p>
          <div class="row-acts">
            <button type="submit" class="pill small primary"
              :disabled="editBusy || !editForm.title.trim() || !(editForm.target_value > 0) || (editForm.target_type === 'read' && editForm.target_value > 100)">
              {{editBusy ? $t('保存中…') : $t('保存修改')}}</button>
            <button type="button" class="pill small" :disabled="editBusy" @click="editId = null">{{ $t('取消') }}</button>
          </div>
        </form>
        <div v-if="docsOpenId === p.id" class="docs-box">
          <p v-if="docsLoading" class="meta">{{ $t('正在加载你的笔记…') }}</p>
          <template v-else>
            <p v-if="docsError" class="meta">{{ docsError }} <button type="button" class="pill small" @click="loadMyNotes">{{ $t('重试') }}</button></p>
            <input v-model="docsQuery" class="docs-search" :placeholder="$t('搜你的笔记标题')" :aria-label="$t('搜你的笔记标题')" />
            <p v-for="d in (p.docs || []).filter(x => x.available === false)" :key="'gone' + d.id" class="meta"> {{ $t('有一篇关联的笔记已不可见（被删或转成私密），保存后会清掉这条关联。') }}</p>
            <label v-for="n in filteredNotes" :key="n.id" class="docs-row">
              <input type="checkbox" :checked="pickedIds.includes(n.id)" @change="togglePick(n.id)" />
              <span>{{n.title || $t('无标题')}}</span>
            </label>
            <p v-if="!filteredNotes.length" class="meta">{{myNotes.length ? $t('没有标题对得上的笔记') : $t('你还没有笔记，先去写一篇再来关联')}}</p>
            <div class="row-acts">
              <button type="button" class="pill small primary" :disabled="docsSaving" @click="saveDocs(p)">
                {{docsSaving ? $t('保存中…') : $t('保存关联（已选 {a} 篇）', { a: pickedIds.length })}}</button>
              <button type="button" class="pill small" :disabled="docsSaving" @click="docsOpenId = null">{{ $t('取消') }}</button>
            </div>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'

const filters = [
  { key: '', label: '全部' }, { key: 'active', label: '进行中' },
  { key: 'done', label: '已完成' }, { key: 'archived', label: '已归档' },
]
const status = ref('')
const plans = ref([])
const loading = ref(true)
const loadedOnce = ref(false)
const loadError = ref('')
const showForm = ref(false)
const busy = ref(false)
const busyId = ref(null)
const form = ref({ title: '', target_type: 'minutes', target_value: 300, deadline: '' })
const docsOpenId = ref(null)
const myNotes = ref([])
const docsLoading = ref(false)
const docsError = ref('')
const docsQuery = ref('')
const pickedIds = ref([])
const docsSaving = ref(false)
const editId = ref(null)
const editBusy = ref(false)
const editForm = ref({ title: '', target_type: 'minutes', target_value: 300, deadline: '' })
const filteredNotes = computed(() => {
  const q = docsQuery.value.trim()
  return myNotes.value.filter(n => !q || (n.title || '').includes(q)).slice(0, 50)
})
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d
const statusLabel = s => ({ active: tr('进行中'), done: tr('已完成'), archived: tr('已归档') }[s] || s)
const typeLabel = t => ({ minutes: tr('专注分钟'), review: tr('复习篇数'), read: tr('阅读进度%') }[t] || t)

let loadSeq = 0 // 切筛选/操作后重拉竞态：旧响应不盖新列表
async function load(quiet = false) {
  const seq = ++loadSeq
  // 已有数据时静默重拉（回前台/断网恢复/操作后），不整页闪成加载中；
  // 静默失败留旧数据，不装空。切筛选仍走整页加载。
  if (!quiet || !loadedOnce.value) loading.value = true
  try {
    const r = await api.get('/plans', { params: status.value ? { status: status.value } : {} })
    if (seq !== loadSeq) return
    plans.value = r.data.plans || []
    loadedOnce.value = true; loadError.value = ''
  } catch (e) { if (seq === loadSeq && !loadedOnce.value) loadError.value = errMsg(e, tr('学习计划加载失败')) }
  if (seq === loadSeq) loading.value = false
}
function pick(s) { status.value = s; load() }
async function create() {
  if (busy.value) return
  busy.value = true
  try {
    await api.post('/plans', {
      title: form.value.title.trim(), target_type: form.value.target_type,
      target_value: form.value.target_value,
      deadline: form.value.deadline || undefined,
    })
    form.value = { title: '', target_type: 'minutes', target_value: 300, deadline: '' }
    showForm.value = false
    toast.success(tr('计划建好了'))
    status.value = ''
    load(true)
  } catch (e) { toast.error(errMsg(e, tr('建计划失败，填的内容还在，改好重试'))) }
  busy.value = false
}
async function act(p, kind) {
  if (kind === 'archive') {
    try {
      await confirmDialog(tr('归档计划「{a}」？归档后不再推进进度。', { a: p.title }), tr('确认归档'),
        { confirmButtonText: tr('归档'), cancelButtonText: tr('再想想'), type: 'warning' })
    } catch { return }
  }
  busyId.value = p.id
  try {
    await api.post(`/plans/${p.id}/${kind}`)
    toast.success(kind === 'done' ? tr('计划完成了') : tr('已归档'))
    load(true)
  } catch (e) { toast.error(errMsg(e, tr('没成功，计划状态没变，点一次重试'))) }
  busyId.value = null
}
function toggleEdit(p) {
  if (editId.value === p.id) { editId.value = null; return }
  editId.value = p.id
  editForm.value = {
    title: p.title || '', target_type: p.target_type,
    target_value: p.target_value,
    deadline: p.deadline ? String(p.deadline).slice(0, 10) : '',
  }
}
async function saveEdit(p) {
  if (editBusy.value) return
  editBusy.value = true
  try {
    await api.put(`/plans/${p.id}`, {
      title: editForm.value.title.trim(),
      target_type: editForm.value.target_type,
      target_value: editForm.value.target_value,
      deadline: editForm.value.deadline || null,
    })
    if (editId.value === p.id) editId.value = null
    toast.success(tr('计划改好了'))
    load(true)
  } catch (e) { toast.error(errMsg(e, tr('没保存上，填的内容还在，改好重试'))) }
  editBusy.value = false
}
async function del(p) {
  try {
    await confirmDialog(tr('删除计划「{a}」？关联笔记会解绑，已有的专注记录保留。删了找不回来。', { a: p.title }), tr('确认删除计划'),
      { confirmButtonText: tr('删除计划'), cancelButtonText: tr('再想想'), type: 'warning' })
  } catch { return }
  busyId.value = p.id
  try {
    await api.delete(`/plans/${p.id}`)
    if (editId.value === p.id) editId.value = null
    if (docsOpenId.value === p.id) docsOpenId.value = null
    toast.success(tr('计划删掉了'))
    load(true)
  } catch (e) { toast.error(errMsg(e, tr('没删掉，计划还在，点一次重试'))) }
  busyId.value = null
}
async function restore(p) {
  busyId.value = p.id
  try {
    await api.post(`/plans/${p.id}/restore`)
    toast.success(tr('已恢复进行中，进度还在'))
    load(true)
  } catch (e) { toast.error(errMsg(e, tr('没恢复上，计划状态没变，点一次重试'))) }
  busyId.value = null
}
async function loadMyNotes() {
  docsLoading.value = true; docsError.value = ''
  try {
    const r = await api.get('/docs', { params: { scope: 'mine' } })
    myNotes.value = Array.isArray(r.data) ? r.data : []
  } catch (e) { docsError.value = errMsg(e, tr('你的笔记没加载出来，不代表没有笔记')) }
  docsLoading.value = false
}
function toggleDocs(p) {
  if (docsOpenId.value === p.id) { docsOpenId.value = null; return }
  docsOpenId.value = p.id
  docsQuery.value = ''
  pickedIds.value = (p.docs || []).filter(d => d.available !== false).map(d => d.id)
  if (!myNotes.value.length) loadMyNotes()
}
function togglePick(id) {
  pickedIds.value = pickedIds.value.includes(id)
    ? pickedIds.value.filter(x => x !== id) : [...pickedIds.value, id]
}
async function saveDocs(p) {
  if (docsSaving.value) return
  docsSaving.value = true
  const pickedCount = pickedIds.value.length
  try {
    const r = await api.put(`/plans/${p.id}/docs`, { doc_ids: [...pickedIds.value] })
    p.docs = r.data.docs || []
    toast.success(pickedCount ? tr('关联好了') : tr('关联已清空'))
    if (docsOpenId.value === p.id) docsOpenId.value = null
  } catch (e) { toast.error(errMsg(e, tr('没保存上，勾选还在，点一次重试'))) }
  docsSaving.value = false
}
const onVis = () => { if (!document.hidden) load(true) }
const onNet = () => load(true)
onMounted(() => { load(); window.addEventListener('zhiyu:net-recovered', onNet); document.addEventListener('visibilitychange', onVis) })
onUnmounted(() => { window.removeEventListener('zhiyu:net-recovered', onNet); document.removeEventListener('visibilitychange', onVis) })
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-height: 44px; }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 24px 0; color: var(--text2); }
.chips { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.chip { border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 14px; min-height: 40px; cursor: pointer; font-family: inherit; font-size: var(--fs-sm); }
.chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.plan { border-bottom: 1px solid var(--border); padding: 11px var(--sp-1); color: var(--text1); }
.plan-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 9px; }
.tag.bad { color: #cf3a3a; border-color: #cf3a3a; }
.meta { font-size: var(--fs-sm); color: var(--text2); margin: 4px 0 0; overflow-wrap: anywhere; }
.bar { height: 6px; border-radius: 999px; background: color-mix(in srgb, var(--border) 70%, transparent); overflow: hidden; margin: 8px 0; }
.bar-fill { height: 100%; background: var(--brand-1); border-radius: 999px; }
.row-acts { display: flex; gap: 8px; flex-wrap: wrap; }
.pill { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pill.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.pill.small { padding: 3px 12px; min-height: 40px; }
.pill:disabled { opacity: .55; cursor: default; }
.done { text-align: center; padding: 20px 0; color: var(--text1); }
.form-col { display: flex; flex-direction: column; gap: 10px; max-width: 560px; color: var(--text1); margin-bottom: 12px; }
.form-col label { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-sm); }
.form-col input, .form-col select { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; font-size: var(--fs-base); font-family: inherit; }
.hint { color: var(--text2); font-size: var(--fs-sm); margin: 0; }
.docs-box { border: 1px solid var(--border); border-radius: 14px; padding: 10px 12px; margin-top: 8px; display: flex; flex-direction: column; gap: 8px; }
.docs-search { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 8px 14px; min-height: 40px; font-size: var(--fs-sm); font-family: inherit; }
.docs-row { display: flex; align-items: center; gap: 8px; min-height: 40px; font-size: var(--fs-sm); color: var(--text1); cursor: pointer; overflow-wrap: anywhere; }
.submit { align-self: flex-start; }
.pill.danger { color: #c0392b; border-color: color-mix(in srgb, #c0392b 45%, transparent); }
.edit-form { margin-top: 12px; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>

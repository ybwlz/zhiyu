<!-- 书房批量整理整页（2026-12-26 对齐 App）：勾多篇一次移入文件夹或一起移入回收站。
     逐篇调现有真接口（/docs/:id/move、DELETE /docs/:id），不假装批量接口。
     本就在目标文件夹的跳过并明说篇数；部分失败留本页、勾选只剩没成的、只重试没成的；
     处理中显第几篇并锁定勾选与返回。确认只用小居中一句话弹窗。 -->
<template>
  <div class="sb-page">
    <div class="sb-head">
      <button class="sb-back" type="button" :disabled="busy" :aria-label="$t('回书房')" @click="goBack">←</button>
      <h1 class="sb-title">{{ $t('批量整理') }}</h1>
      <span class="sb-count">{{ $t('已勾 {n} 篇', { n: selected.size }) }}</span>
    </div>
    <p class="sb-tip">{{ $t('勾选多篇，一次移到同一个文件夹，或一起移入回收站（保留 30 天，期间能恢复）。') }}</p>

    <div class="sb-tools">
      <label class="sb-search"><AppIcon name="search" /><input v-model="query" type="search" :aria-label="$t('搜标题')" :placeholder="$t('搜标题…')" :disabled="busy" /></label>
      <button class="sb-btn" type="button" :disabled="busy || !visible.length" @click="selectAllVisible">{{ $t('全选看到的') }}</button>
      <button class="sb-btn" type="button" :disabled="busy || !selected.size" @click="clearAll">{{ $t('清空') }}</button>
    </div>

    <div v-if="loading" class="sb-empty">{{ $t('加载中…') }}</div>
    <div v-else-if="loadFailed" class="sb-empty">
      {{ $t('笔记加载失败，整理先用不了。') }}<br />
      <button class="sb-btn primary" type="button" @click="load">{{ $t('再试一次') }}</button>
      <button class="sb-btn" type="button" @click="goBack">{{ $t('回书房') }}</button>
    </div>
    <div v-else-if="!docs.length" class="sb-empty">
      {{ $t('还没有笔记，没什么可整理的。') }}<br />
      <button class="sb-btn primary" type="button" @click="$router.push('/zhiyu/edit')">{{ $t('写第一篇') }}</button>
      <button class="sb-btn" type="button" @click="goBack">{{ $t('回书房') }}</button>
    </div>
    <div v-else-if="!visible.length" class="sb-empty">
      {{ $t('没有找到「{q}」相关的笔记。', { q: query.trim() }) }}<br />
      <button class="sb-btn" type="button" @click="query = ''">{{ $t('清空搜索') }}</button>
    </div>
    <div v-else class="sb-list">
      <label v-for="d in visible" :key="d.id" class="sb-row" :class="{ on: selected.has(d.id), failed: failedIds.includes(d.id) }">
        <input type="checkbox" :checked="selected.has(d.id)" :disabled="busy" @change="toggle(d.id)" />
        <span class="sb-row-main">
          <span class="sb-row-title">{{ d.title || $t('未命名笔记') }}</span>
          <span class="sb-row-meta">{{ folderName(d.folder_id) }} · {{ d.type || $t('笔记') }}</span>
        </span>
        <span v-if="failedIds.includes(d.id)" class="sb-fail-tag">{{ $t('没成') }}</span>
      </label>
    </div>

    <p v-if="result" class="sb-result">{{ result }}</p>
    <div v-if="failedDocs.length" class="sb-failed">
      <p>{{ $t('下面 {n} 篇没成，还留在这页勾着，点下面的按钮只重试没成的，已成的不重复动：', { n: failedDocs.length }) }}</p>
      <ul><li v-for="d in failedDocs" :key="d.id">《{{ d.title || $t('未命名笔记') }}》</li></ul>
    </div>
    <p v-if="busy" class="sb-progress">{{ $t('正在处理第 {a} / {b} 篇，先别离开…', { a: progressAt, b: progressTotal }) }}</p>

    <div class="sb-actions">
      <label class="sb-target">
        <span>{{ $t('移到') }}</span>
        <select v-model="targetKey" :disabled="busy || foldersFailed">
          <option value="" disabled>{{ $t('选文件夹') }}</option>
          <option v-for="f in folderOptions" :key="f.key" :value="f.key">{{ f.label }}</option>
        </select>
      </label>
      <button class="sb-btn primary" type="button" :disabled="busy || !selected.size || !targetChosen || foldersFailed" @click="askMove">
        {{ failedAction === 'move' && failedDocs.length ? $t('只重试没成的（移动）') : $t('移入文件夹') }}
      </button>
      <button class="sb-btn danger" type="button" :disabled="busy || !selected.size" @click="askTrash">
        {{ failedAction === 'trash' && failedDocs.length ? $t('只重试没成的（回收站）') : $t('移入回收站') }}
      </button>
    </div>
    <p class="sb-hint">
      <template v-if="!selected.size">{{ $t('先勾选要整理的笔记，才能移动或移入回收站。') }}</template>
      <template v-else-if="foldersFailed">{{ $t('文件夹没拉到，移动先不能用；移入回收站还能用。') }}<button class="sb-btn" type="button" @click="loadFoldersOnly">{{ $t('重试拉文件夹') }}</button></template>
      <template v-else-if="!targetChosen">{{ $t('移动前先在左边选一个目标文件夹。') }}</template>
      <template v-else>{{ skipCount ? $t('已勾 {n} 篇，其中 {m} 篇本就在「{name}」，会跳过不动。', { n: selected.size, m: skipCount, name: targetName }) : $t('已勾 {n} 篇。', { n: selected.size }) }}</template>
    </p>

    <!-- 小居中一句话确认 -->
    <div v-if="confirm.show" class="sb-mask" @click.self="confirm.show = false">
      <div class="sb-confirm" role="alertdialog" aria-modal="true" :aria-label="$t('请确认')" v-trap="() => confirm.show = false">
        <p>{{ confirm.msg }}</p>
        <div class="sb-confirm-acts">
          <button class="sb-btn" type="button" @click="confirm.show = false">{{ $t('再想想') }}</button>
          <button class="sb-btn" :class="confirm.danger ? 'danger' : 'primary'" type="button" @click="doConfirm">{{ confirm.ok }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { toast } from '@/utils/toast.js'
import AppIcon from '@/design/AppIcon.vue'
import { t } from '@/i18n/index.js'
import { humanError } from '@/utils/humanError.js'
import { planMove, remainingSelection, selectVisible, clearSelection } from '@/utils/studyBatch.js'

const router = useRouter()
const docs = ref([])
const folders = ref([])
const loading = ref(true)
const loadFailed = ref(false)
const foldersFailed = ref(false)
const query = ref('')
const selected = ref(new Set())
const targetKey = ref('')
const busy = ref(false)
const progressAt = ref(0)
const progressTotal = ref(0)
const result = ref('')
const failedIds = ref([])
const failedAction = ref('')
const confirm = ref({ show: false, msg: '', ok: '', danger: false, run: null })

const flatFolders = computed(() => {
  const out = []
  const walk = (nodes, depth) => { for (const n of nodes || []) { out.push({ id: n.id, name: n.name, depth }); walk(n.children, depth + 1) } }
  walk(folders.value, 0)
  return out
})
const folderOptions = computed(() => [
  ...flatFolders.value.map(f => ({ key: 'f' + f.id, id: f.id, label: '　'.repeat(f.depth) + f.name })),
  { key: 'root', id: null, label: t('未分类') },
])
const targetChosen = computed(() => targetKey.value !== '')
const targetId = computed(() => {
  const o = folderOptions.value.find(f => f.key === targetKey.value)
  return o ? o.id : null
})
const targetName = computed(() => targetId.value == null ? t('未分类') : (flatFolders.value.find(f => f.id === targetId.value)?.name || t('未分类')))
const visible = computed(() => {
  const q = query.value.trim().toLowerCase()
  return q ? docs.value.filter(d => (d.title || '').toLowerCase().includes(q)) : docs.value
})
const failedDocs = computed(() => docs.value.filter(d => failedIds.value.includes(d.id)))
const skipCount = computed(() => targetChosen.value ? planMove(docs.value, [...selected.value], targetId.value).skip.length : 0)

function folderName(id) {
  if (!id) return t('未分类')
  return flatFolders.value.find(f => f.id === id)?.name || t('某个文件夹')
}
function toggle(id) {
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  selected.value = next
}
function selectAllVisible() { selected.value = selectVisible(selected.value, visible.value) }
function clearAll() { selected.value = clearSelection(); failedIds.value = []; failedAction.value = '' }
function goBack() { if (!busy.value) router.push('/zhiyu/admin') }

async function load() {
  loading.value = true
  loadFailed.value = false
  try {
    const r = await api.get('/docs', { params: { scope: 'mine', t: Date.now() } })
    docs.value = Array.isArray(r.data) ? r.data : []
  } catch (e) {
    loadFailed.value = true
    loading.value = false
    return
  }
  loading.value = false
  await loadFoldersOnly()
}
async function loadFoldersOnly() {
  try {
    const r = await api.get('/folders')
    folders.value = Array.isArray(r.data) ? r.data : []
    foldersFailed.value = false
    // 目标文件夹已被别处删掉：清掉失效目标，别拿它反复重试必失败
    if (targetKey.value && targetKey.value !== 'root' &&
        !flatFolders.value.some(f => 'f' + f.id === targetKey.value)) targetKey.value = ''
  } catch (e) { foldersFailed.value = true }
}
function onVisible() {
  if (document.hidden || busy.value) return
  load()
}

function askMove() {
  const { move, skip } = planMove(docs.value, [...selected.value], targetId.value)
  if (!move.length) { toast.warning(t('勾的 {n} 篇本就在「{name}」，不用动', { n: skip.length, name: targetName.value })); return }
  confirm.value = {
    show: true, danger: false, ok: t('确认移动'),
    msg: skip.length ? t('把 {n} 篇移到「{name}」？另有 {m} 篇本就在那儿，会跳过。', { n: move.length, name: targetName.value, m: skip.length }) : t('把 {n} 篇移到「{name}」？', { n: move.length, name: targetName.value }),
    run: () => runMove(move, skip.length),
  }
}
function askTrash() {
  const list = docs.value.filter(d => selected.value.has(d.id))
  confirm.value = {
    show: true, danger: true, ok: t('移入回收站'),
    msg: t('把 {n} 篇移入回收站？保留 30 天，期间能恢复。', { n: list.length }),
    run: () => runTrash(list),
  }
}
function doConfirm() { const run = confirm.value.run; confirm.value.show = false; if (run) run() }

async function runMove(move, skipN) {
  const tid = targetId.value
  const tname = targetName.value
  busy.value = true; result.value = ''; failedIds.value = []; failedAction.value = ''
  progressTotal.value = move.length
  const failed = []
  let firstError = ''
  for (let i = 0; i < move.length; i++) {
    progressAt.value = i + 1
    try {
      await api.post('/docs/' + move[i].id + '/move', { folder_id: tid })
      const d = docs.value.find(x => x.id === move[i].id)
      if (d) d.folder_id = tid
    } catch (e) { failed.push(move[i].id); if (!firstError) firstError = humanError(e, t('移动没成功')) }
  }
  busy.value = false
  const ok = move.length - failed.length
  result.value = t('已移动 {n} 篇到「{name}」', { n: ok, name: tname }) + (skipN ? t('，{n} 篇本就在那儿跳过', { n: skipN }) : '') + (failed.length ? t('，{n} 篇没成', { n: failed.length }) : '') + t('。')
  if (failed.length) {
    result.value += t('没成的原因：{msg}。', { msg: firstError })
    failedIds.value = failed; failedAction.value = 'move'
    selected.value = new Set(remainingSelection([...selected.value], failed))
  } else {
    selected.value = clearSelection()
    toast.success(result.value)
  }
}
async function runTrash(list) {
  busy.value = true; result.value = ''; failedIds.value = []; failedAction.value = ''
  progressTotal.value = list.length
  const failed = []
  let firstError = ''
  for (let i = 0; i < list.length; i++) {
    progressAt.value = i + 1
    try { await api.delete('/docs/' + list[i].id) } catch (e) { failed.push(list[i].id); if (!firstError) firstError = humanError(e, t('移入回收站没成功')) }
  }
  busy.value = false
  const okIds = new Set(list.filter(d => !failed.includes(d.id)).map(d => d.id))
  docs.value = docs.value.filter(d => !okIds.has(d.id))
  result.value = t('已把 {n} 篇移入回收站，30 天内能恢复', { n: okIds.size }) + (failed.length ? t('，{n} 篇没成', { n: failed.length }) : '') + t('。')
  if (failed.length) {
    result.value += t('没成的原因：{msg}。', { msg: firstError })
    failedIds.value = failed; failedAction.value = 'trash'
    selected.value = new Set(remainingSelection([...selected.value], failed))
  } else {
    selected.value = clearSelection()
    toast.success(result.value)
  }
}
onMounted(() => { load(); document.addEventListener('visibilitychange', onVisible) })
onUnmounted(() => document.removeEventListener('visibilitychange', onVisible))
</script>

<style scoped>
.sb-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; color: var(--text1); }
.sb-head { display: flex; align-items: center; gap: 10px; }
.sb-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.sb-back:disabled { opacity: .4; cursor: not-allowed; }
.sb-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); flex: 1; font-family: var(--font-display); }
.sb-count { font-size: var(--fs-sm); color: var(--text2); }
.sb-tip { color: var(--text2); font-size: 13.5px; line-height: 1.7; margin: 8px 0 16px; }
.sb-tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.sb-search { display: flex; align-items: center; gap: 6px; border: 1px solid var(--border); border-radius: 999px; background: var(--btn-bg); padding: 6px var(--sp-3); }
.sb-search .app-ic { width: 14px; height: 14px; color: var(--text2); }
.sb-search input { border: none; outline: none; background: transparent; font-size: var(--fs-md); color: var(--text1); width: 150px; }
.sb-btn { min-height: 40px; box-sizing: border-box; padding: 8px 18px; border-radius: 999px; cursor: pointer; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; white-space: nowrap; }
.sb-btn:hover:not(:disabled) { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.sb-btn:disabled { opacity: .45; cursor: not-allowed; }
.sb-btn.primary { background: var(--brand-1); border-color: transparent; color: #fff; font-weight: var(--fw-bold); }
.sb-btn.danger { background: var(--danger, #e45); border-color: transparent; color: #fff; font-weight: var(--fw-bold); }
.sb-empty { padding: 28px 0; text-align: center; color: var(--text2); line-height: 2.2; font-size: var(--fs-md); }
.sb-empty .sb-btn { margin: 0 4px; }
.sb-list { border-top: 1px solid var(--border); }
.sb-row { display: flex; align-items: center; gap: 12px; padding: 10px 8px; min-height: 40px; box-sizing: border-box; border-bottom: 1px solid var(--border); cursor: pointer; }
.sb-row:hover { background: color-mix(in srgb, var(--brand-1) 6%, transparent); }
.sb-row.on { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.sb-row input { width: 18px; height: 18px; accent-color: var(--brand-1); flex-shrink: 0; }
.sb-row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.sb-row-title { font-weight: var(--fw-bold); font-size: 14.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sb-row-meta { font-size: 12px; color: var(--text2); }
.sb-fail-tag { font-size: 11.5px; font-weight: var(--fw-bold); color: var(--danger, #e45); border: 1px solid currentColor; border-radius: 999px; padding: 1px 8px; }
.sb-result { margin: 16px 0 0; font-size: 13.5px; color: var(--text1); }
.sb-failed { margin-top: 10px; padding: 12px 16px; border: 1px solid color-mix(in srgb, var(--danger, #e45) 40%, transparent); border-radius: var(--r-md); font-size: 13.5px; line-height: 1.7; }
.sb-failed p { margin: 0; } .sb-failed ul { margin: 6px 0 0; padding-left: 18px; }
.sb-progress { margin: 14px 0 0; font-size: 13.5px; color: var(--brand-1); font-weight: var(--fw-semi); }
.sb-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 16px; }
.sb-target { display: flex; align-items: center; gap: 8px; font-size: 13.5px; color: var(--text2); }
.sb-target select { padding: 8px 12px; border-radius: 999px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 13.5px; max-width: 220px; }
.sb-hint { margin: 10px 0 0; font-size: 12.5px; color: var(--text2); }
.sb-mask { position: fixed; inset: 0; background: rgba(0,0,0,.45); z-index: 200; display: flex; align-items: center; justify-content: center; }
.sb-confirm { width: 340px; max-width: calc(100vw - 32px); margin: 0 16px; box-sizing: border-box; background: var(--bg-soft); border: 1px solid var(--border); border-radius: var(--r-lg); padding: 20px 22px; color: var(--text1); }
.sb-confirm p { margin: 0 0 16px; font-size: 14px; line-height: 1.7; }
.sb-confirm-acts { display: flex; justify-content: flex-end; gap: 10px; }
@media (max-width: 860px) {
  .sb-page { padding-left: var(--sp-4); padding-right: var(--sp-4); }
  .sb-search input { width: 110px; }
  .sb-actions .sb-btn { flex: 0 1 auto; }
}
</style>

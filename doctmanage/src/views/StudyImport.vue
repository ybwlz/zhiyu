<!-- 书房导入/上传/AI构建整页（2026-12-26 由弹窗改整页，填东西用页面不用弹窗）。
     三种模式共用一页：?mode=import 导入成笔记 / ?mode=upload 上传原文件 / ?mode=ai AI 构建。
     科目默认不填、记住上次填的（不再写死「数学」）；失败留本页只重试没成的；成功去处明说。 -->
<template>
  <div class="si-page">
    <div class="si-head">
      <button class="si-back" type="button" :disabled="busy" :aria-label="$t('回书房')" @click="$router.push('/zhiyu/admin')">←</button>
      <h1 class="si-title">{{ $t(title) }}</h1>
    </div>
    <nav class="si-tabs">
      <button v-for="t in tabs" :key="t.mode" type="button" class="si-tab" :class="{ on: mode === t.mode }" :disabled="busy" @click="switchMode(t.mode)">{{ $t(t.label) }}</button>
    </nav>

    <!-- 导入成笔记 -->
    <template v-if="mode === 'import'">
      <p class="si-tip">{{ $t('选好文件直接进书房（私密笔记，只有自己能看），不用先选科目和文件夹，之后在书房里再整理。Word / PPT / Excel / Markdown / 文本 / 网页导成可编辑的文字笔记，文档里的图片会跟随进来；手写 PDF（享做/云记导出）自动识别成可编辑手写笔记；扫描件自动识别文字；图片导成图片笔记。单个文件不超过 20MB，可以一次选多个。原文件保留，导入后还能在每行后面转为手写或转为文字（原件不动）。') }}</p>
      <p class="si-tip">{{ $t('整包导入：选一个 .zip（不超过 50MB、一包最多 200 个文件）或选整个文件夹，包里相对引用的图片会跟随导入（每张不超过 2MB）；逐篇出结果，单篇失败只重试那篇，同内容不重复导入。去处二选一：进书房（私密笔记），或导入成合集（私密合集，章节公开后才上广场）。') }}</p>
      <div class="si-row"><label>{{ $t('文件') }}</label><label class="si-folder-btn">{{ $t('选文件') }}<input type="file" multiple accept=".docx,.pptx,.xlsx,.pdf,.md,.markdown,.txt,.html,.htm,.png,.jpg,.jpeg,.gif,.webp" :disabled="busy" hidden @change="pickImport" /></label></div>
      <div class="si-row"><label>{{ $t('整包') }}</label>
        <label class="si-folder-btn">{{ $t('选 zip 压缩包') }}<input type="file" accept=".zip" :disabled="busy" hidden @change="pickZip" /></label>
        <label class="si-folder-btn">{{ $t('选文件夹') }}<input type="file" webkitdirectory multiple :disabled="busy" hidden @change="pickFolder" /></label>
      </div>
      <div v-if="pack" class="si-row"><label>{{ $t('去处') }}</label>
        <select v-model="packDest" class="si-input" :disabled="busy">
          <option value="study">{{ $t('进书房（私密笔记）') }}</option>
          <option value="series">{{ $t('导入成合集（私密，章节公开后才上广场）') }}</option>
        </select>
      </div>
      <div v-if="pack && packDest === 'series'" class="si-row"><label>{{ $t('合集名') }}</label>
        <input v-model="packSeriesTitle" class="si-input" :aria-label="$t('留空则用压缩包/文件夹名')" :placeholder="$t('留空则用压缩包/文件夹名')" :disabled="busy" /></div>
      <p v-if="pack" class="si-result">{{ pack.kind === 'zip' ? $t('已选压缩包：{name}（包内文件）', { name: pack.label }) : $t('已选文件夹：{name}（{n} 个文件）', { name: pack.label, n: pack.count }) }}</p>
      <ul v-if="packResults.length" class="si-files">
        <li v-for="r in packResults" :key="r.name">
          <span class="si-file-name">{{ r.name }}</span>
          <span class="si-file-state" :class="r.status === 'ok' ? 'ok' : r.status === 'failed' ? 'failed' : ''">{{ packStateText(r) }}</span>
          <router-link v-if="r.status === 'ok' && r.doc_id" class="si-file-go" :to="'/zhiyu/edit/' + r.doc_id + '?from=import'">{{ $t('继续编辑') }} →</router-link>
          <button v-if="r.status === 'failed'" type="button" class="si-btn" :disabled="busy" @click="retryPackEntry(r)">{{ $t('只重试这篇') }}</button>
        </li>
      </ul>
      <p v-if="packProgress != null" class="si-progress">{{ $t('正在上传整包 {n}%，先别离开…', { n: packProgress }) }}</p>
      <p v-if="packResult" class="si-result">{{ packResult }}</p>
      <div v-if="pack" class="si-actions">
        <button class="si-btn primary" type="button" :disabled="busy" @click="runPack">
          {{ busy ? $t('正在导入整包…') : $t('开始整包导入') }}</button>
        <button v-if="packSeriesId" class="si-btn" type="button" @click="$router.push('/zhiyu/series/' + packSeriesId)">{{ $t('去看这本合集') }}</button>
        <button v-else-if="packDone" class="si-btn" type="button" @click="$router.push('/zhiyu/admin')">{{ $t('去书房看看') }}</button>
      </div>
      <div v-if="importItems.length === 1" class="si-row"><label>{{ $t('标题') }}</label><input v-model="importTitle" class="si-input" :aria-label="$t('留空则用文件名')" :placeholder="$t('留空则用文件名')" :disabled="busy" /></div>
      <div class="si-row"><label>{{ $t('科目') }}</label><input v-model="subject" class="si-input" :aria-label="$t('如：高等数学（可留空）')" :placeholder="$t('如：高等数学（可留空）')" :disabled="busy" /></div>
      <div class="si-row"><label>{{ $t('文件夹') }}</label><select v-model="folderId" class="si-input" :disabled="busy"><option :value="null">{{ $t('未分类（书房根目录）') }}</option><option v-for="f in flatFolders" :key="f.id" :value="f.id">{{ '　'.repeat(f.depth) + f.name }}</option></select></div>
      <ul v-if="importItems.length" class="si-files">
        <li v-for="it in importItems" :key="it.key">
          <span class="si-file-name">{{ it.file.name }}（{{ fmtSize(it.file.size) }}）</span>
          <span class="si-file-state" :class="it.state">{{ stateText(it) }}</span>
          <select v-if="it.classify && it.state !== 'ok'" v-model="it.mode" class="si-mode" :disabled="busy" :aria-label="$t('导入方式：{name}', { name: it.file.name })">
            <option v-for="m in IMPORT_MODES" :key="m.value" :value="m.value">{{ $t(m.label) }}</option>
          </select>
          <router-link v-if="it.state === 'ok' && it.docId" class="si-file-go" :to="'/zhiyu/edit/' + it.docId + '?from=import'">{{ $t('继续编辑') }} →</router-link>
          <button v-if="it.state === 'ok' && it.docId && it.kind !== 'handwriting'" type="button" class="si-btn" :disabled="busy || it.converting" @click="convertItem(it, 'handwriting')">{{ it.converting ? $t('转换中…') : $t('转为手写') }}</button>
          <button v-if="it.state === 'ok' && it.docId && it.kind === 'handwriting'" type="button" class="si-btn" :disabled="busy || it.converting" @click="convertItem(it, 'text')">{{ it.converting ? $t('转换中…') : $t('转为文字') }}</button>
          <router-link v-if="it.convertedId" class="si-file-go" :to="'/zhiyu/edit/' + it.convertedId + '?from=import'">{{ $t('看转换好的') }} →</router-link>
        </li>
      </ul>
      <p v-if="busy" class="si-progress">{{ $t('正在导入第 {a} / {b} 个，切走也没关系，进度在任务中心能看到…', { a: progressAt, b: progressTotal }) }}</p>
      <p v-if="importResult" class="si-result">{{ importResult }}</p>
      <div class="si-actions">
        <button class="si-btn primary" type="button" :disabled="busy || !importItems.length" @click="runImport(false)">
          {{ busy ? $t('正在解析…') : (failedImport.some(i => !localCheck(i.file)) ? $t('只重试没成的') : $t('开始导入')) }}
        </button>
        <button v-if="importDone" class="si-btn" type="button" @click="$router.push('/zhiyu/admin')">{{ $t('去书房看看') }}</button>
      </div>
      <p v-if="!importItems.length" class="si-hint">{{ $t('先选文件，才能开始导入。') }}</p>
    </template>

    <!-- 上传原文件 -->
    <template v-else-if="mode === 'upload'">
      <p class="si-tip">{{ $t('上传原文件：Markdown 会解析成笔记草稿、图片会嵌进草稿，其他文件作为附件各建一篇。图片不超过 2MB、附件不超过 5MB。可以一次选多个，逐个上传。') }}</p>
      <div class="si-row"><label>{{ $t('文件') }}</label><label class="si-folder-btn">{{ $t('选文件') }}<input type="file" multiple :disabled="busy" hidden @change="pickUpload" /></label></div>
      <div class="si-row"><label>{{ $t('科目') }}</label><input v-model="subject" class="si-input" :aria-label="$t('如：高等数学（可留空）')" :placeholder="$t('如：高等数学（可留空）')" :disabled="busy" /></div>
      <div class="si-row"><label>{{ $t('公开') }}</label><VisibilitySelect v-model="uploadVis" :options="visOptions" /></div>
      <div class="si-row">
        <label>{{ $t('下载') }}</label>
        <label class="si-check"><input type="checkbox" v-model="uploadDL" :disabled="busy" /> {{ $t('开放下载（别人能下载这篇；私密笔记只有自己能下）') }}</label>
      </div>
      <div class="si-row"><label>{{ $t('文件夹') }}</label><select v-model="folderId" class="si-input" :disabled="busy"><option :value="null">{{ $t('未分类（书房根目录）') }}</option><option v-for="f in flatFolders" :key="f.id" :value="f.id">{{ '　'.repeat(f.depth) + f.name }}</option></select></div>
      <ul v-if="uploadItems.length" class="si-files">
        <li v-for="it in uploadItems" :key="it.key">
          <span class="si-file-name">{{ it.file.name }}（{{ fmtSize(it.file.size) }}）</span>
          <span class="si-file-state" :class="it.state">{{ stateText(it) }}</span>
        </li>
      </ul>
      <p v-if="busy" class="si-progress">{{ $t('正在上传第 {a} / {b} 个，先别离开…', { a: progressAt, b: progressTotal }) }}</p>
      <p v-if="uploadResult" class="si-result">{{ uploadResult }}</p>
      <div class="si-actions">
        <button class="si-btn primary" type="button" :disabled="busy || !uploadItems.length" @click="runUpload">
          {{ busy ? $t('上传中…') : (failedUpload.length ? $t('只重试没成的') : $t('确认上传')) }}
        </button>
        <button v-if="draftReady" class="si-btn primary" type="button" @click="$router.push('/zhiyu/edit?from=upload')">{{ $t('继续编辑草稿') }} →</button>
        <button v-if="uploadDone" class="si-btn" type="button" @click="$router.push('/zhiyu/admin')">{{ $t('去书房看看') }}</button>
      </div>
      <p v-if="!uploadItems.length" class="si-hint">{{ $t('先选文件，才能上传。') }}</p>
    </template>

    <!-- AI 构建 -->
    <template v-else>
      <p class="si-tip">{{ $t('输入主题，AI 基于你的知识库生成一份 Markdown 笔记草稿，预览确认后加入书房。') }}</p>
      <div class="si-row"><label>{{ $t('主题') }}</label><input v-model="aiTopic" class="si-input" :aria-label="$t('如：二重积分的换序方法')" :placeholder="$t('如：二重积分的换序方法')" :disabled="busy" @keyup.enter="aiGenerate" /></div>
      <div class="si-row"><label>{{ $t('标题') }}</label><input v-model="aiTitle" class="si-input" :aria-label="$t('留空则用主题')" :placeholder="$t('留空则用主题')" :disabled="busy" /></div>
      <div class="si-row"><label>{{ $t('科目') }}</label><input v-model="subject" class="si-input" :aria-label="$t('如：高等数学（可留空）')" :placeholder="$t('如：高等数学（可留空）')" :disabled="busy" /></div>
      <div class="si-row"><label>{{ $t('公开') }}</label><VisibilitySelect v-model="aiVis" :options="visOptions" /></div>
      <div v-if="aiGen" class="si-preview"><pre>{{ aiGen }}</pre></div>
      <p v-if="aiErr" class="si-err">{{ aiErr }}</p>
      <p v-if="aiResult" class="si-result">{{ aiResult }}</p>
      <div class="si-actions">
        <button class="si-btn primary" type="button" :disabled="busy || !aiTopic.trim()" @click="aiGenerate">{{ busy && aiPhase === 'gen' ? $t('生成中…') : (aiGen ? $t('重新生成') : $t('生成草稿')) }}</button>
        <button v-if="aiGen && !aiDocId" class="si-btn primary" type="button" :disabled="busy" @click="aiConfirm">{{ busy && aiPhase === 'save' ? $t('加入中…') : $t('确认加入书房') }}</button>
        <button v-if="aiDocId" class="si-btn primary" type="button" @click="$router.push('/zhiyu/edit/' + aiDocId + '?from=study')">{{ $t('继续编辑') }} →</button>
        <button v-if="aiDocId" class="si-btn" type="button" @click="$router.push('/zhiyu/admin')">{{ $t('去书房看看') }}</button>
      </div>
      <p v-if="!aiTopic.trim()" class="si-hint">{{ $t('先填主题，才能生成。') }}</p>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { importFileCheck, uploadFileCheck, mergePickedFiles, archiveFileCheck } from '@/utils/webExportSeries.js'
import { humanError } from '@/utils/humanError.js'
import { IMPORT_MODES, isImportImage, classifyDefaultMode, classifyKindLabel, importTaskLabel, importCharsSuffix, convertEndpoint, pollImportTask } from '@/utils/webImportTasks.js'
import { useAuthStore } from '@/stores/auth.js'
import { flattenFolders } from '@/utils/webMcpScope.js'
import { useRoute, useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { toast } from '@/utils/toast.js'
import VisibilitySelect from '@/components/VisibilitySelect.vue'
import { t } from '@/i18n/index.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const tabs = [
  { mode: 'import', label: '导入成笔记' },
  { mode: 'upload', label: '上传原文件' },
  { mode: 'ai', label: 'AI 构建' },
]
const mode = ref(['import', 'upload', 'ai'].includes(route.query.mode) ? route.query.mode : 'import')
const title = computed(() => tabs.find(t => t.mode === mode.value)?.label || '导入成笔记')
function switchMode(m) { mode.value = m; router.replace({ path: '/zhiyu/admin/import', query: { mode: m } }) }
watch(() => route.query.mode, m => { if (['import', 'upload', 'ai'].includes(m)) mode.value = m })

// 科目：默认不填，记住上次填的，不替用户乱填
const subject = ref(localStorage.getItem('zhiyu_last_subject') || '')
watch(subject, v => { if (v.trim()) localStorage.setItem('zhiyu_last_subject', v.trim()) })
const subjectOrDefault = () => subject.value.trim() || '笔记'

const busy = ref(false)
const folderId = ref(null)
const flatFolders = ref([])
onMounted(async () => {
  if (!auth.isLogin) {
    toast.warning(t('登录后就能导入文件了'))
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  try { const r = await api.get('/folders'); flatFolders.value = flattenFolders(Array.isArray(r.data) ? r.data : r.data?.folders || []) } catch (e) { flatFolders.value = [] }
  window.addEventListener('beforeunload', onBeforeUnload)
})
onUnmounted(() => window.removeEventListener('beforeunload', onBeforeUnload))
function onBeforeUnload(e) { if (busy.value) { e.preventDefault(); e.returnValue = '' } }
onBeforeRouteLeave(() => {
  if (busy.value && !window.confirm(t('还在导入/上传中，离开会中断没传完的，确定离开吗？'))) return false
})
const progressAt = ref(0)
const progressTotal = ref(0)
const visOptions = computed(() => [{ value: 'private', label: t('私密（仅自己）') }, { value: 'public', label: t('公开（上笔记广场）') }])
const fmtSize = n => n >= 1024 * 1024 ? (n / 1024 / 1024).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'
function stateText(it) {
  if (it.state === 'ok') return it.note || t('已完成')
  if (it.state === 'failed') return t('没成：{e}', { e: it.error || t('失败，请重试') })
  if (it.state === 'doing') return it.note || t('处理中…')
  return it.note || t('待处理')
}
const errText = e => humanError(e, t('网络异常，请重试'))
// 本地校验唯一口径：图片含 20MB 上限，选文件/按钮文案/执行 todo 三处共用，
// 免得超限图片标了没成却还被真上传、超限文档点了没反应
const localCheck = (file) => isImportImage(file.name)
  ? (file.size > 20 * 1024 * 1024 ? t('文件超过 20MB') : '')
  : importFileCheck(file)

// ── 导入 ──
const importItems = ref([])
const importTitle = ref('')
const importResult = ref('')
const failedImport = computed(() => importItems.value.filter(i => i.state === 'failed'))
const importDone = computed(() => importItems.value.some(i => i.state === 'ok'))
function pickImport(e) {
  const files = Array.from(e.target.files || [])
  const merged = mergePickedFiles(importItems.value, files)
  for (const it of merged.added) {
    it.mode = 'auto'; it.kind = ''; it.classify = null
    const bad = localCheck(it.file)
    if (bad) { it.state = 'failed'; it.error = bad }
    else if (/\.pdf$/i.test(it.file.name)) it.needClassify = true
  }
  importItems.value = merged.items
  for (const it of importItems.value) if (it.needClassify) { it.needClassify = false; classifyPdf(it) }
  if (merged.dup) toast.warning(t('有 {n} 个文件已经选过了，不重复导入', { n: merged.dup }))
  importTitle.value = importItems.value.length === 1 ? importItems.value[0].file.name.replace(/\.[^.]+$/, '').slice(0, 100) : ''
  importResult.value = ''
  e.target.value = ''
}
async function classifyPdf(it) {
  try {
    const fd = new FormData(); fd.append('file', it.file)
    const r = await api.post('/import/classify', fd, { timeout: 60000 })
    it.classify = r.data
    it.mode = classifyDefaultMode(r.data)
    it.note = classifyKindLabel(r.data)
  } catch (e) { /* 预检失败不拦导入，后端 auto 还会再判 */ }
}
async function convertItem(it, kind) {
  if (it.converting) return
  it.converting = true
  try {
    const res = await api.post(convertEndpoint(it.docId, kind))
    const task = await pollImportTask(
      async id => (await api.get('/import/tasks/' + id)).data, res.data.task_id,
      t => { it.note = importTaskLabel(t) })
    if (task.status === 'failed') throw new Error(task.error || t('转换失败，请重试'))
    it.convertedId = task.doc_id
    it.note = (kind === 'handwriting' ? t('已转成手写笔记（原件还在）') : t('已转成文字笔记（原件还在）')) + importCharsSuffix(task, kind === 'handwriting')
    toast.success(it.note)
  } catch (e) { toast.error(e?.response ? errText(e) : (e.message || t('转换失败，请重试'))) }
  it.converting = false
}
async function runImport() {
  const todo = importItems.value.filter(i => i.state !== 'ok' && !localCheck(i.file))
  if (busy.value) return
  if (!todo.length) { toast.warning(t('选的文件都超限或不支持，换一个试试')); return }
  busy.value = true; importResult.value = ''
  progressTotal.value = todo.length
  for (let i = 0; i < todo.length; i++) {
    const it = todo[i]
    progressAt.value = i + 1
    it.state = 'doing'; it.error = ''
    try {
      const fd = new FormData()
      fd.append('file', it.file)
      const fallback = it.file.name.replace(/\.[^.]+$/, '')
      fd.append('title', (importItems.value.length === 1 && importTitle.value.trim()) || fallback)
      fd.append('type', subjectOrDefault())
      if (folderId.value) fd.append('folder_id', folderId.value)
      if (isImportImage(it.file.name)) {
        const res = await api.post('/ink-import', fd, { timeout: 300000 })
        it.state = 'ok'; it.docId = res.data.id ?? res.data.data?.id; it.kind = 'handwriting'
        it.note = t('已导入成图片笔记，进书房了') + importCharsSuffix(res.data, true)
      } else {
        fd.append('mode', it.mode || 'auto')
        const res = await api.post('/import/async', fd, { timeout: 120000 })
        const task = await pollImportTask(
          async id => (await api.get('/import/tasks/' + id)).data,
          res.data.task_id,
          t => { it.note = importTaskLabel(t) })
        if (task.status === 'failed') throw new Error(task.error || t('导入失败，请重试'))
        it.state = 'ok'; it.docId = task.doc_id; it.kind = task.kind || 'text'
        it.note = importTaskLabel(task)
      }
    } catch (e) { it.state = 'failed'; it.error = e?.response ? errText(e) : (e.message || t('导入失败，请重试')) }
  }
  busy.value = false
  const ok = importItems.value.filter(i => i.state === 'ok').length
  const bad = failedImport.value.length
  importResult.value = bad
    ? t('成了 {ok} 个，{bad} 个没成还留在这页，点「只重试没成的」只重传没成的。', { ok, bad })
    : t('全部导入完成，已作为私密笔记存进书房；点每行后面的「继续编辑」接着改，或去书房看看。')
  if (!bad) toast.success(t('已导入 {n} 篇到书房', { n: ok }))
}

// ── 整包导入（zip / 文件夹）──
const pack = ref(null)
const packDest = ref('study')
const packSeriesTitle = ref('')
const packResults = ref([])
const packResult = ref('')
const packProgress = ref(null)
const packSeriesId = ref(null)
const packDone = computed(() => packResults.value.some(r => r.status === 'ok' && r.doc_id))
function packStateText(r) {
  if (r.status === 'ok') return r.note || (t('已导入') + importCharsSuffix(r, r.kind === 'handwriting'))
  if (r.status === 'skipped') return t('跳过：{e}', { e: r.error ? t(r.error) : '' })
  return t('没成：{e}', { e: r.error ? t(r.error) : t('失败，可只重试这篇') })
}
function pickZip(e) {
  const f = (e.target.files || [])[0]
  e.target.value = ''
  if (!f) return
  const bad = archiveFileCheck(f)
  if (bad) { toast.error(bad); return }
  pack.value = { kind: 'zip', file: f, label: f.name, count: null }
  packResults.value = []; packResult.value = ''; packSeriesId.value = null
  packSeriesTitle.value = f.name.replace(/\.zip$/i, '')
}
function pickFolder(e) {
  const files = Array.from(e.target.files || [])
  e.target.value = ''
  if (!files.length) return
  if (files.length > 200) { toast.error(t('一次最多导入 200 个文件，这个文件夹有 {n} 个', { n: files.length })); return }
  const total = files.reduce((a, f) => a + f.size, 0)
  if (total > 100 * 1024 * 1024) { toast.error(t('选的文件加起来超过 100MB')); return }
  const items = files.map(f => ({ file: f, path: f.webkitRelativePath || f.name }))
  pack.value = { kind: 'folder', items, label: items[0].path.split('/')[0], count: items.length }
  packResults.value = []; packResult.value = ''; packSeriesId.value = null
  packSeriesTitle.value = items[0].path.split('/')[0]
}
async function sendPack(onlyName) {
  const fd = new FormData()
  fd.append('destination', packDest.value)
  fd.append('type', subjectOrDefault())
  if (packDest.value === 'series' && packSeriesTitle.value.trim()) fd.append('series_title', packSeriesTitle.value.trim())
  // 重试补进原合集，不新建第二本同名合集
  if (packDest.value === 'series' && packSeriesId.value) fd.append('series_id', packSeriesId.value)
  if (packDest.value === 'study' && folderId.value) fd.append('folder_id', folderId.value)
  if (pack.value.kind === 'zip') {
    fd.append('file', pack.value.file)
    if (onlyName) fd.append('only', JSON.stringify([onlyName]))
  } else {
    const items = onlyName
      ? pack.value.items.filter(i => i.path === onlyName || /\.(png|jpe?g|gif|webp)$/i.test(i.path))
      : pack.value.items
    for (const i of items) fd.append('files', i.file)
    fd.append('paths', JSON.stringify(items.map(i => i.path)))
  }
  return api.post('/import/archive', fd, {
    timeout: 300000,
    onUploadProgress: e => { if (e.total) packProgress.value = Math.round(e.loaded / e.total * 100) },
  })
}
async function runPack() {
  if (!pack.value || busy.value) return
  busy.value = true; packResult.value = ''; packProgress.value = 0
  try {
    const res = await sendPack(null)
    packResults.value = res.data.results || []
    packSeriesId.value = res.data.series_id || null
    packResult.value = packSeriesId.value
      ? t('整包导入完成：{n} 篇已成合集（私密），点「去看这本合集」。', { n: res.data.ok_count })
      : t('整包导入完成：{n} 篇已进书房（私密）', { n: res.data.ok_count }) +
        (res.data.fail_count ? t('，{n} 篇没成，逐篇点「只重试这篇」。', { n: res.data.fail_count }) : t('。'))
    if (res.data.ok_count) toast.success(t('已导入 {n} 篇', { n: res.data.ok_count }))
  } catch (e) {
    if (e?.response?.status === 401) {
      toast.warning(t('登录状态过期了，重新登录后回来接着导入'))
      router.push({ path: '/login', query: { redirect: route.fullPath } })
    } else {
      packResults.value = e?.response?.data?.results || packResults.value
      packResult.value = errText(e)
    }
  }
  busy.value = false; packProgress.value = null
}
async function retryPackEntry(r) {
  if (!pack.value || busy.value) return
  busy.value = true; packProgress.value = 0
  try {
    const res = await sendPack(r.name)
    const fresh = (res.data.results || []).find(x => x.name === r.name)
    if (fresh) Object.assign(r, fresh)
    if (res.data.series_id) packSeriesId.value = res.data.series_id
    packResult.value = fresh && fresh.status === 'ok' ? t('这篇导入好了。') : packResult.value
  } catch (e) {
    const fresh = (e?.response?.data?.results || []).find(x => x.name === r.name)
    if (fresh) Object.assign(r, fresh)
    else r.error = errText(e)
  }
  busy.value = false; packProgress.value = null
}

// ── 上传 ──
const uploadItems = ref([])
const uploadVis = ref('private')
const uploadDL = ref(true)
const uploadResult = ref('')
const draftReady = ref(false)
const failedUpload = computed(() => uploadItems.value.filter(i => i.state === 'failed'))
const uploadDone = computed(() => uploadItems.value.some(i => i.state === 'ok'))
const isImage = f => /\.(png|jpe?g|gif|webp)$/i.test(f.name || '')
const isMd = f => /\.(md|markdown|txt)$/i.test(f.name || '')
function pickUpload(e) {
  const files = Array.from(e.target.files || [])
  const merged = mergePickedFiles(uploadItems.value, files)
  for (const it of merged.added) {
    it.kind = isImage(it.file) ? 'image' : (isMd(it.file) ? 'md' : 'attach')
    it.url = ''; it.content = ''
    const bad = uploadFileCheck(it.file)
    if (bad) { it.state = 'failed'; it.error = bad }
  }
  uploadItems.value = merged.items
  if (merged.dup) toast.warning(t('有 {n} 个文件已经选过了，不重复上传', { n: merged.dup }))
  // 多篇 md：第一篇作正文，其余按附件各建一篇（与原弹窗口径一致）
  let mdSeen = false
  for (const it of uploadItems.value) {
    if (it.kind === 'md') { if (mdSeen) it.kind = 'attach'; else mdSeen = true }
  }
  uploadResult.value = ''
  e.target.value = ''
}
const readText = f => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result || '')); r.onerror = rej; r.readAsText(f) })
async function runUpload() {
  const todo = uploadItems.value.filter(i => i.state !== 'ok' && !uploadFileCheck(i.file))
  if (!todo.length || busy.value) return
  busy.value = true; uploadResult.value = ''
  progressTotal.value = todo.length
  for (let i = 0; i < todo.length; i++) {
    const it = todo[i]
    progressAt.value = i + 1
    it.state = 'doing'; it.error = ''
    try {
      if (it.kind === 'image') {
        const fd = new FormData(); fd.append('file', it.file)
        const r = await api.post('/upload/image', fd)
        it.url = r.data.url; it.note = t('图片已上传')
      } else if (it.kind === 'md') {
        it.content = await readText(it.file); it.note = t('已读入草稿')
      } else {
        const fd = new FormData()
        fd.append('file', it.file)
        fd.append('type', subjectOrDefault())
        fd.append('title', it.file.name.replace(/\.[^.]+$/, ''))
        fd.append('visibility', uploadVis.value)
        fd.append('downloadable', uploadDL.value ? '1' : '0')
        if (folderId.value) fd.append('folder_id', folderId.value)
        await api.post('/docs', fd)
        it.note = t('已存进书房')
      }
      it.state = 'ok'
    } catch (e) { it.state = 'failed'; it.error = errText(e) }
  }
  // md + 图片组装成一篇草稿（只用已成的；没成的留页重试后会重新组装）
  const md = uploadItems.value.find(i => i.kind === 'md' && i.state === 'ok')
  const imgs = uploadItems.value.filter(i => i.kind === 'image' && i.state === 'ok')
  if (md || imgs.length) {
    let body = md ? md.content.trim() : ''
    for (const im of imgs) body += (body ? '\n\n' : '') + `![${im.url.split('/').pop()}](${im.url})`
    try {
      sessionStorage.setItem('zhiyu_upload_new', JSON.stringify({
        title: md ? md.file.name.replace(/\.[^.]+$/, '') : (imgs[0].url.split('/').pop() || '未命名'),
        type: subjectOrDefault(), visibility: uploadVis.value, content: body,
      }))
      draftReady.value = true
    } catch (e) {
      draftReady.value = false
      if (md) { md.state = 'failed'; md.error = t('正文太长，草稿没存下，改走「导入成笔记」试试') }
    }
  }
  busy.value = false
  const ok = uploadItems.value.filter(i => i.state === 'ok').length
  const bad = failedUpload.value.length
  uploadResult.value = bad
    ? t('成了 {ok} 个，{bad} 个没成还留在这页，点「只重试没成的」只重传没成的。', { ok, bad })
    : (draftReady.value ? t('上传完成：正文和图片已组装成草稿，点「继续编辑草稿」确认后存进书房；附件已直接存进书房。') : t('上传完成，已存进书房，去书房看看。'))
  if (!bad) toast.success(t('上传完成'))
}

// ── AI 构建 ──
const aiTopic = ref('')
const aiTitle = ref('')
const aiVis = ref('private')
const aiGen = ref('')
const aiErr = ref('')
const aiResult = ref('')
const aiDocId = ref(null)
const aiPhase = ref('')
async function aiGenerate() {
  const topic = aiTopic.value.trim()
  if (!topic || busy.value) return
  busy.value = true; aiPhase.value = 'gen'; aiGen.value = ''; aiErr.value = ''; aiResult.value = ''; aiDocId.value = null
  if (!aiTitle.value.trim()) aiTitle.value = topic
  try {
    const token = localStorage.getItem('kb_token') || ''
    const resp = await fetch('/api/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
      body: JSON.stringify({ question: t('请为「{topic}」写一篇结构清晰的 Markdown 学习笔记：包含标题、概述、重点内容（分点）、公式（LaTeX）与小结。直接输出 Markdown 正文。', { topic }), stream: true }),
    })
    if (!resp.ok) { aiErr.value = t('生成失败，请重试') }
    else {
      const reader = resp.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let buf = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const parts = buf.split('\n\n'); buf = parts.pop()
        for (const part of parts) {
          const line = part.split('\n').find(l => l.startsWith('data:'))
          if (!line) continue
          try {
            const obj = JSON.parse(line.slice(5).trim())
            if (obj.delta) aiGen.value += obj.delta
            else if (obj.error) aiErr.value = obj.error
          } catch (e) { /* 忽略 */ }
        }
      }
      if (!aiGen.value.trim() && !aiErr.value) aiErr.value = t('没生成出内容，请重试')
    }
  } catch (e) { aiErr.value = t('网络异常：{e}', { e: e.message }) }
  busy.value = false; aiPhase.value = ''
}
async function aiConfirm() {
  if (!aiGen.value.trim() || busy.value) return
  busy.value = true; aiPhase.value = 'save'; aiErr.value = ''
  try {
    const res = await api.post('/docs', {
      type: subjectOrDefault(), title: aiTitle.value.trim() || aiTopic.value.trim(),
      content: aiGen.value, visibility: aiVis.value,
      downloadable: 1, price: 0, preview_only: 0,
    })
    aiDocId.value = res.data.id
    aiResult.value = t('已加入书房，点「继续编辑」接着改，或去书房看看。')
    toast.success(t('已加入书房'))
  } catch (e) { aiErr.value = t('加入书房失败：{e}（草稿还在这页，可重试）', { e: errText(e) }) }
  busy.value = false; aiPhase.value = ''
}
</script>

<style scoped>
.si-page { padding: var(--page-pad-top) 32px 40px; max-width: 760px; margin: 0 auto; box-sizing: border-box; color: var(--text1); }
.si-head { display: flex; align-items: center; gap: 10px; }
.si-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.si-back:disabled { opacity: .4; cursor: not-allowed; }
.si-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); font-family: var(--font-display); }
.si-tabs { display: flex; gap: 8px; margin: 16px 0 4px; flex-wrap: wrap; }
.si-tab { min-height: 40px; box-sizing: border-box; padding: 7px 16px; border-radius: 999px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; cursor: pointer; }
.si-tab.on { background: var(--brand-1); border-color: transparent; color: #fff; font-weight: var(--fw-bold); }
.si-tip { color: var(--text2); font-size: 13.5px; line-height: 1.7; margin: 10px 0 14px; }
.si-row { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.si-row > label:first-child { width: 52px; flex-shrink: 0; font-size: 13.5px; color: var(--text2); }
.si-input { flex: 1; min-width: 180px; max-width: 420px; padding: 9px 12px; border-radius: 10px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 13.5px; box-sizing: border-box; }
.si-input.narrow { flex: none; width: 110px; min-width: 0; }
.si-row :deep(.vs-wrap) { flex: 1; min-width: 180px; max-width: 420px; }
.si-check { display: inline-flex; align-items: center; gap: 6px; font-size: 13.5px; color: var(--text2); }
.si-check input { accent-color: var(--brand-1); width: 16px; height: 16px; }
.si-files { list-style: none; margin: 6px 0 14px; padding: 0; border-top: 1px solid var(--border); }
.si-files li { display: flex; align-items: center; gap: 12px; padding: 10px 4px; border-bottom: 1px solid var(--border); flex-wrap: wrap; }
.si-file-name { flex: 1; min-width: 160px; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.si-file-state { font-size: 12.5px; color: var(--text2); }
.si-file-state.ok { color: var(--brand-1); font-weight: var(--fw-semi); }
.si-file-state.failed { color: var(--danger, #e45); font-weight: var(--fw-semi); }
.si-mode { min-height: 40px; border-radius: 999px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 12.5px; padding: 4px 8px; }
.si-file-go { font-size: 12.5px; color: var(--brand-1); text-decoration: none; font-weight: var(--fw-semi); white-space: nowrap; }
.si-progress { font-size: 13.5px; color: var(--brand-1); font-weight: var(--fw-semi); }
.si-result { font-size: 13.5px; line-height: 1.7; }
.si-err { font-size: 13px; color: var(--danger, #e45); font-weight: var(--fw-semi); }
.si-actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 18px; }
.si-btn { min-height: 40px; box-sizing: border-box; padding: 9px 22px; border-radius: 999px; cursor: pointer; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; white-space: nowrap; }
.si-btn:hover:not(:disabled) { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.si-btn:disabled { opacity: .45; cursor: not-allowed; }
.si-btn.primary { background: var(--brand-1); border-color: transparent; color: #fff; font-weight: var(--fw-bold); }
.si-hint { margin: 10px 0 0; font-size: 12.5px; color: var(--text2); }
.si-hint-inline { font-size: 12px; color: var(--text2); }
.si-folder-btn { min-height: 40px; box-sizing: border-box; padding: 8px 18px; border-radius: 999px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 13.5px; cursor: pointer; white-space: nowrap; }
.si-folder-btn { display: inline-flex; align-items: center; }
.si-preview { border: 1px solid var(--border); border-radius: var(--r-md); padding: 12px; max-height: min(52dvh, 520px); overflow-y: auto; background: var(--btn-bg); margin: 6px 0 14px; }
.si-preview pre { margin: 0; white-space: pre-wrap; font-size: 12.5px; line-height: 1.7; color: var(--text1); font-family: inherit; }
@media (max-width: 860px) {
  .si-page { padding-left: var(--sp-4); padding-right: var(--sp-4); }
  .si-input { max-width: none; }
}
</style>

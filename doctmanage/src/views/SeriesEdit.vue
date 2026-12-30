<!-- 合集作者侧（网页补齐，对照 App series_edit_page / series_batch_upload_page）：
     新建两种方式——整套多文件上传成一本 / 从自己公开文章里编；
     编辑——名/简介/封面、章节排序移出改名、添加文章、补章节、删合集。
     填东西用页面不用弹窗；单篇失败只重试该篇回原位。 -->
<template>
  <div class="se-page">
    <div class="se-head">
      <button class="se-back" type="button" @click="goBack" aria-label="返回">←</button>
      <h1 class="se-title">{{ isNew ? '新建合集' : '编辑合集' }}</h1>
    </div>

    <div v-if="loading" class="se-tip">加载中…</div>
    <EmptyState v-else-if="loadError" icon="refresh" title="合集没打开" :text="loadError" cta-text="重新加载" @cta="load" />
    <template v-else>
      <div v-if="isNew" class="seg" role="tablist">
        <button type="button" :class="{ on: mode === 'upload' }" @click="mode = 'upload'">整套上传成一本</button>
        <button type="button" :class="{ on: mode === 'pick' }" @click="mode = 'pick'">从公开文章编</button>
      </div>

      <!-- 基本信息 -->
      <section class="se-card">
        <div class="se-basic">
          <div class="se-cover">
            <BookCover :doc="{ title: title || '合集名', cover, type: '合集' }" size="lg" />
            <div class="se-cover-acts">
              <label class="se-btn small">{{ coverBusy ? '上传中…' : cover ? '换封面' : '上传封面' }}
                <input type="file" accept="image/*" hidden :disabled="coverBusy" @change="onCoverPick" /></label>
              <button v-if="cover" type="button" class="se-btn small ghost" @click="cover = ''">清除封面</button>
            </div>
            <p class="se-hint">不传封面就用彩色封面印合集名</p>
          </div>
          <div class="se-fields">
            <label class="se-label">合集名字</label>
            <input v-model="title" class="se-input" maxlength="120" aria-label="合集名字" placeholder="合集名字" />
            <label class="se-label">简介</label>
            <textarea v-model="description" class="se-input area" maxlength="2000" rows="3"
              aria-label="这个合集讲什么，按什么顺序读" placeholder="这个合集讲什么，按什么顺序读"></textarea>
          </div>
        </div>
      </section>

      <!-- 整套上传（新建）/ 补章节（编辑） -->
      <section v-if="isNew ? mode === 'upload' : true" class="se-card">
        <h2 class="se-h2">{{ isNew ? '整套文件' : '补章节' }}</h2>
        <p class="se-hint">{{ isNew
          ? '一次多选整套文件（md / docx / pdf / txt 等），按下面的顺序成一本，传好就是公开章节。'
          : '多选文件补进这个合集，排在现有目录后面；传好就是公开章节。' }}</p>
        <label class="se-btn" :class="{ disabled: uploading }">
          {{ entries.length ? '再选文件' : '选择文件（可多选）' }}
          <input type="file" multiple hidden :disabled="uploading"
            accept=".docx,.pptx,.xlsx,.pdf,.md,.markdown,.txt,.html,.htm" @change="onPickFiles" /></label>
        <p v-if="dedupeNote" class="se-hint warn">{{ dedupeNote }}</p>

        <div v-if="entries.length" class="se-list">
          <div v-for="(e, i) in entries" :key="e.uploadKey" class="se-row" :class="e.status">
            <span class="se-no">{{ (isNew ? 0 : chapterCount) + i + 1 }}</span>
            <div class="se-row-main">
              <input v-model="e.title" class="se-row-title" :disabled="uploading || e.status === 'created' || e.status === 'existing'"
                aria-label="章节名" placeholder="章节名" />
              <span class="se-row-sub">{{ e.filename }}
                <template v-if="e.status === 'created' || e.status === 'existing'"> · 已传好</template>
                <template v-else-if="e.status === 'failed'" class="err"> · 没传好：{{ e.error }}</template>
              </span>
            </div>
            <div class="se-row-acts">
              <button type="button" :disabled="uploading || i === 0" @click="moveEntry(i, -1)" aria-label="上移">↑</button>
              <button type="button" :disabled="uploading || i === entries.length - 1" @click="moveEntry(i, 1)" aria-label="下移">↓</button>
              <button v-if="e.status !== 'created' && e.status !== 'existing'" type="button" :disabled="uploading"
                @click="entries.splice(i, 1)">移出</button>
            </div>
          </div>
        </div>

        <div v-if="uploading" class="se-progress">
          <div class="se-bar"><i :style="{ width: uploadPct + '%' }"></i></div>
          <p class="se-hint">正在上传并逐篇导入（{{ uploadPct }}%），文件多时要等一会儿，别关页面。</p>
        </div>
        <p v-if="batchNote" class="se-hint" :class="{ warn: failedCount }">{{ batchNote }}</p>
        <div class="se-acts">
          <button v-if="failedCount && createdSeriesId" type="button" class="se-btn" :disabled="uploading" @click="retryFailed">
            重试没传好的（{{ failedCount }} 篇）</button>
          <button v-if="!isNew && entries.length && !failedCount" type="button" class="se-btn primary"
            :disabled="uploading || !pendingCount" @click="appendChapters">
            {{ uploading ? '上传中…' : '补进合集（' + pendingCount + ' 篇）' }}</button>
        </div>
      </section>

      <!-- 从公开文章编（新建选文 / 编辑添加） -->
      <section v-if="isNew ? mode === 'pick' : true" class="se-card">
        <h2 class="se-h2">{{ isNew ? '选文章' : '添加文章' }}</h2>
        <p class="se-hint">只能编自己已公开的文章<template v-if="privateCount">；你还有 {{ privateCount }} 篇未公开，先公开才能编进来</template>。</p>
        <input v-model="pickQuery" class="se-input" aria-label="搜自己的文章" placeholder="搜自己的文章" />
        <div v-if="pickLoading" class="se-tip">加载中…</div>
        <EmptyState v-else-if="pickError" icon="refresh" title="文章没加载出来" :text="pickError" cta-text="重新加载" @cta="loadMyDocs" />
        <EmptyState v-else-if="!pickable.length" icon="book" title="没有可编的公开文章"
          text="先把文章设为公开，再回来编进合集" />
        <div v-else class="se-list">
          <label v-for="d in pickableShown" :key="d.id" class="se-row pick">
            <input type="checkbox" :checked="pickedIds.includes(d.id)" @change="togglePick(d.id)" />
            <span class="se-row-main"><span class="se-pick-title">{{ d.title || '未命名' }}</span>
              <span class="se-row-sub">{{ d.type || '笔记' }}</span></span>
            <span v-if="pickedIds.includes(d.id)" class="se-picked-no">第 {{ pickedIds.indexOf(d.id) + 1 }} 章</span>
          </label>
          <button v-if="pickable.length > pickableShown.length" type="button" class="se-btn ghost"
            @click="pickShown += 30">查看更多（共 {{ pickable.length }} 篇，已显示 {{ pickableShown.length }} 篇）</button>
        </div>
        <div v-if="!isNew && pickedIds.length" class="se-acts">
          <button type="button" class="se-btn primary" :disabled="saving" @click="addPicked">
            {{ saving ? '添加中…' : '把选中的 ' + pickedIds.length + ' 篇加进合集' }}</button>
        </div>
      </section>

      <!-- 现有章节（编辑） -->
      <section v-if="!isNew" class="se-card">
        <h2 class="se-h2">目录（{{ chapters.length }} 章）</h2>
        <EmptyState v-if="!chapters.length" icon="book-open" title="还没有章节"
          text="在上面添加公开文章，或补章节整套上传" />
        <div v-else class="se-list">
          <div v-for="(c, i) in chapters" :key="c.doc_id" class="se-row">
            <span class="se-no">{{ i + 1 }}</span>
            <div class="se-row-main">
              <template v-if="renamingId === c.doc_id">
                <input v-model="renameText" class="se-row-title" maxlength="255" @keyup.enter="saveRename(c)" />
              </template>
              <span v-else class="se-pick-title">{{ c.title || '未命名' }}
                <span v-if="c.visibility !== 'public'" class="se-tag">未公开</span></span>
            </div>
            <div class="se-row-acts">
              <template v-if="renamingId === c.doc_id">
                <button type="button" :disabled="saving" @click="saveRename(c)">保存</button>
                <button type="button" @click="renamingId = null">取消</button>
              </template>
              <template v-else>
                <button type="button" :disabled="saving || i === 0" @click="moveChapterAt(i, -1)" aria-label="上移">↑</button>
                <button type="button" :disabled="saving || i === chapters.length - 1" @click="moveChapterAt(i, 1)" aria-label="下移">↓</button>
                <button type="button" :disabled="saving" @click="startRename(c)">改名</button>
                <button type="button" :disabled="saving" @click="removeChapter(c)">移出</button>
              </template>
            </div>
          </div>
        </div>
        <p class="se-hint">移出只是不在这个合集里，文章本身还在。顺序改完自动保存。</p>
      </section>

      <!-- 底部动作 -->
      <div class="se-foot">
        <button v-if="isNew" type="button" class="se-btn primary big" :disabled="saving || uploading" @click="createSeries">
          {{ uploading ? '上传中…' : saving ? '创建中…' : mode === 'upload' ? '发布合集' : '创建合集' }}</button>
        <template v-else>
          <button type="button" class="se-btn primary big" :disabled="saving || uploading" @click="saveBasic">
            {{ saving ? '保存中…' : '保存名字/简介/封面' }}</button>
          <button type="button" class="se-btn big" @click="$router.push('/zhiyu/series/' + seriesId)">看合集页</button>
        </template>
      </div>

      <!-- 删除合集（编辑，页内一句话确认） -->
      <section v-if="!isNew" class="se-card danger">
        <template v-if="!confirmDelete">
          <button type="button" class="se-btn ghost danger-text" @click="confirmDelete = true">删除这个合集</button>
        </template>
        <template v-else>
          <p class="se-hint">删除「{{ title }}」？文章本身不会被删，只是这个合集和目录没了。</p>
          <div class="se-acts">
            <button type="button" class="se-btn danger-btn" :disabled="saving" @click="deleteSeries">删除</button>
            <button type="button" class="se-btn ghost" @click="confirmDelete = false">取消</button>
          </div>
        </template>
      </section>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import EmptyState from '@/components/EmptyState.vue'
import BookCover from '@/components/BookCover.vue'
import {
  dedupeUploadFiles, chapterTitleFromFilename, moveChapter,
  pickableDocs, mergeBatchResults, failedEntries,
} from '@/utils/webSeriesAuthor.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const isNew = computed(() => !route.params.id)
const seriesId = computed(() => route.params.id)
const mode = ref('upload') // upload 整套上传 | pick 从公开文章编
const loading = ref(false)
const loadError = ref('')
const saving = ref(false)
const title = ref('')
const description = ref('')
const cover = ref('')
const coverBusy = ref(false)
const chapters = ref([])
const chapterCount = computed(() => chapters.value.length)
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d

function goBack() {
  if (window.history.length > 1) router.back()
  else router.push(isNew.value ? '/zhiyu/series' : '/zhiyu/series/' + seriesId.value)
}

async function load() {
  if (!auth.isLogin) {
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  loadMyDocs()
  if (isNew.value) return
  loading.value = true
  loadError.value = ''
  try {
    const r = await api.get('/series/' + seriesId.value)
    const d = r.data.data || {}
    if (!d.is_mine) { loadError.value = '这不是你的合集，不能在这里编辑。'; loading.value = false; return }
    title.value = d.title || ''
    description.value = d.description || ''
    cover.value = d.cover || ''
    chapters.value = d.chapters || []
  } catch (e) {
    loadError.value = e?.response?.status === 404
      ? '这个合集不存在，可能已被删除。'
      : '可能是网络不通，合集还在，重新加载看看。'
  }
  loading.value = false
}

// ── 封面 ──
async function onCoverPick(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  coverBusy.value = true
  const fd = new FormData()
  fd.append('file', file)
  try {
    const r = await api.post('/upload/image', fd)
    if (r.data?.url) { cover.value = r.data.url; toast.success('封面已上传，保存后生效') }
    else toast.error('封面没传上去，再试一次')
  } catch (err) { toast.error(errMsg(err, '封面上传失败，再试一次')) }
  coverBusy.value = false
}

// ── 整套上传 / 补章节 ──
const entries = ref([]) // {file, filename, title, uploadKey, position, status, error}
const uploading = ref(false)
const uploadPct = ref(0)
const dedupeNote = ref('')
const batchNote = ref('')
const createdSeriesId = ref(null) // 新建整套上传后已建成的合集 id（失败重试走 append）
const failedCount = computed(() => failedEntries(entries.value).length)
const pendingCount = computed(() => entries.value.filter(e => e.status === 'pending').length)
let keySeq = 0
const newKey = () => 'web-' + Date.now().toString(36) + '-' + (++keySeq) + '-' + Math.random().toString(36).slice(2, 8)

function onPickFiles(e) {
  const files = [...(e.target.files || [])]
  e.target.value = ''
  if (!files.length) return
  const { kept, skipped } = dedupeUploadFiles([...entries.value.map(x => x.file), ...files])
  const fresh = kept.slice(entries.value.length)
  dedupeNote.value = skipped ? `有 ${skipped} 份和已选的同名同大小，跳过了，没重复加。` : ''
  if (entries.value.length + fresh.length > 50) {
    toast.warning('一次最多传 50 个文件，多出来的没加进来')
  }
  for (const f of fresh.slice(0, 50 - entries.value.length)) {
    entries.value.push({
      file: f, filename: f.name, title: chapterTitleFromFilename(f.name),
      uploadKey: newKey(), position: entries.value.length, status: 'pending', error: '',
    })
  }
}
function moveEntry(i, delta) {
  entries.value = moveChapter(entries.value, i, delta)
  // 失败篇也要重编：重试按 position 回原位，只编 pending 会让
  // 拖动后的失败篇仍插回旧位置
  entries.value.forEach((e, idx) => {
    e.position = idx
    if (e.absPos != null) e.absPos = appendBase.value + idx
  })
}

const appendBase = ref(0) // 补章时现有目录章数，失败篇绝对位置的基准
function batchForm(list, extra = {}, useAbs = false) {
  const fd = new FormData()
  for (const [k, v] of Object.entries(extra)) if (v != null && v !== '') fd.append(k, v)
  for (const e of list) {
    fd.append('files', e.file)
    fd.append('titles', e.title || '')
    fd.append('upload_keys', e.uploadKey)
    fd.append('positions', String(useAbs ? (e.absPos ?? e.position) : e.position))
  }
  return fd
}
const uploadCfg = {
  timeout: 0, // 整套逐篇导入可能很久，不能被默认 30 秒掐断
  onUploadProgress: (ev) => {
    if (ev.total) uploadPct.value = Math.min(99, Math.round(ev.loaded / ev.total * 100))
  },
}
function applyResults(data) {
  entries.value = mergeBatchResults(entries.value, data?.results || [])
  const ok = entries.value.filter(e => e.status === 'created' || e.status === 'existing').length
  batchNote.value = failedCount.value
    ? `已传好 ${ok} 篇，${failedCount.value} 篇没传好（原因在每篇下面）。只重试没传好的就行，已传好的不会重复。`
    : `全部 ${ok} 篇都传好了。`
  if (data?.series?.chapters) chapters.value = data.series.chapters
}

// 上传中途离开：拦一下明说，已传好的不会丢、失败篇回来能补
function onBeforeUnload(ev) {
  if (!uploading.value) return
  ev.preventDefault()
  ev.returnValue = ''
}
onBeforeRouteLeave(() => {
  if (!uploading.value) return true
  return window.confirm('还在上传。离开的话，已传好的章节不会丢，没传好的之后回来补就行。确定离开？')
})

// ── 选文 ──
const myDocs = ref([])
const pickLoading = ref(false)
const pickError = ref('')
const pickQuery = ref('')
const pickedIds = ref([])
const pickShown = ref(30)
async function loadMyDocs() {
  pickLoading.value = true
  pickError.value = ''
  try {
    const r = await api.get('/docs', { params: { scope: 'mine' } })
    myDocs.value = Array.isArray(r.data) ? r.data : []
  } catch (e) {
    if (e?.response?.status !== 401) pickError.value = '可能是网络不通，你的文章还在，重新加载看看。'
  }
  pickLoading.value = false
}
const pickableAll = computed(() => pickableDocs(myDocs.value, chapters.value.map(c => c.doc_id)))
const privateCount = computed(() => pickableAll.value.privateCount)
const pickable = computed(() => {
  const q = pickQuery.value.trim()
  return pickableAll.value.pickable.filter(d => !q || (d.title || '').includes(q))
})
const pickableShown = computed(() => pickable.value.slice(0, pickShown.value))
function togglePick(id) {
  pickedIds.value = pickedIds.value.includes(id)
    ? pickedIds.value.filter(x => x !== id)
    : [...pickedIds.value, id]
}

// ── 新建 ──
async function createSeries() {
  if (!title.value.trim()) { toast.warning('先给合集起个名字'); return }
  if (mode.value === 'upload') {
    if (!entries.value.length) { toast.warning('先选择整套文件'); return }
    if (createdSeriesId.value) { await retryFailed(); return }
    uploading.value = true
    uploadPct.value = 0
    batchNote.value = ''
    try {
      const fd = batchForm(entries.value, {
        title: title.value.trim(), description: description.value, cover: cover.value,
      })
      const r = await api.post('/series/batch-upload', fd, uploadCfg)
      const data = r.data.data || {}
      createdSeriesId.value = data.series?.id ?? null
      applyResults(data)
      if (!failedCount.value && createdSeriesId.value) {
        toast.success('合集发布好了')
        router.push('/zhiyu/series/' + createdSeriesId.value)
      }
    } catch (e) {
      batchNote.value = errMsg(e, '没传上去，可能是网络断了。文件都还在列表里，重新点发布就行。')
    }
    uploading.value = false
    return
  }
  // 从公开文章编：先建合集再编目，编目失败明说合集已建好
  saving.value = true
  try {
    const r = await api.post('/series', {
      title: title.value.trim(), description: description.value || null, cover: cover.value || null,
    })
    const id = r.data.data?.id
    if (pickedIds.value.length) {
      try {
        await api.put(`/series/${id}/items`, { doc_ids: pickedIds.value })
      } catch (e) {
        toast.error('合集建好了，但文章没编进去：' + errMsg(e, '稍后到编辑页再加'))
        router.push('/zhiyu/series/' + id + '/edit')
        saving.value = false
        return
      }
    }
    toast.success('合集创建好了')
    router.push('/zhiyu/series/' + id)
  } catch (e) { toast.error(errMsg(e, '创建失败，再试一次')) }
  saving.value = false
}

// ── 编辑：基本信息 / 目录 / 添加 / 补章 / 改名 / 删除 ──
async function saveBasic() {
  if (!title.value.trim()) { toast.warning('合集名字不能为空'); return }
  saving.value = true
  try {
    await api.put('/series/' + seriesId.value, {
      title: title.value.trim(), description: description.value, cover: cover.value || null,
    })
    toast.success('已保存')
  } catch (e) { toast.error(errMsg(e, '没保存上，再试一次')) }
  saving.value = false
}
async function saveItems(nextChapters, okText) {
  saving.value = true
  try {
    const r = await api.put(`/series/${seriesId.value}/items`,
      { doc_ids: nextChapters.map(c => c.doc_id) })
    chapters.value = r.data.data?.chapters || nextChapters
    if (okText) toast.success(okText)
    return true
  } catch (e) {
    toast.error(errMsg(e, '没保存上，目录还是原来的，再试一次'))
    return false
  } finally { saving.value = false }
}
async function moveChapterAt(i, delta) {
  const next = moveChapter(chapters.value, i, delta)
  if (next === chapters.value || next[i] === chapters.value[i]) return
  const prev = chapters.value
  chapters.value = next
  if (!await saveItems(next)) chapters.value = prev
}
async function removeChapter(c) {
  const prev = chapters.value
  const next = chapters.value.filter(x => x.doc_id !== c.doc_id)
  chapters.value = next
  if (!await saveItems(next, '已移出合集，文章本身还在')) chapters.value = prev
}
async function addPicked() {
  const byId = new Map(myDocs.value.map(d => [d.id, d]))
  const next = [...chapters.value,
    ...pickedIds.value.map(id => ({ doc_id: id, title: byId.get(id)?.title, visibility: 'public' }))]
  if (await saveItems(next, '已加进合集')) pickedIds.value = []
}
const renamingId = ref(null)
const renameText = ref('')
function startRename(c) { renamingId.value = c.doc_id; renameText.value = c.title || '' }
async function saveRename(c) {
  if (!renameText.value.trim()) { toast.warning('章节名不能为空'); return }
  saving.value = true
  try {
    const r = await api.put(`/series/${seriesId.value}/items/${c.doc_id}`, { title: renameText.value.trim() })
    chapters.value = r.data.data?.chapters || chapters.value
    renamingId.value = null
    toast.success('章节名改好了')
  } catch (e) { toast.error(errMsg(e, '没改上，再试一次')) }
  saving.value = false
}
async function appendChapters() {
  const list = entries.value.filter(e => e.status === 'pending')
  if (!list.length) return
  // position 是相对追加顺序（后端 base+position）；absPos 是目录
  // 绝对位置，失败后重试 insert_at_positions 靠它回原位——此前
  // 重试拿相对位置插队，补的章会跑到目录最前面
  appendBase.value = chapters.value.length
  list.forEach((e, i) => { e.position = i; e.absPos = appendBase.value + entries.value.indexOf(e) })
  uploading.value = true
  uploadPct.value = 0
  batchNote.value = ''
  try {
    const r = await api.post(`/series/${seriesId.value}/batch-upload`, batchForm(list), uploadCfg)
    applyResults(r.data.data || {})
    if (!failedCount.value) entries.value = []
  } catch (e) {
    batchNote.value = errMsg(e, '没传上去，可能是网络断了。文件都还在列表里，重新点补进合集就行。')
  }
  uploading.value = false
}
async function retryFailed() {
  const sid = isNew.value ? createdSeriesId.value : seriesId.value
  const list = failedEntries(entries.value)
  if (!sid || !list.length) return
  uploading.value = true
  uploadPct.value = 0
  try {
    // insert_at_positions=1：失败篇带原 position 回目录原位，同 upload_key 幂等
    const fd = batchForm(list, { insert_at_positions: '1' }, !isNew.value)
    const r = await api.post(`/series/${sid}/batch-upload`, fd, uploadCfg)
    applyResults(r.data.data || {})
    if (!failedCount.value) {
      toast.success('都传好了')
      if (isNew.value) router.push('/zhiyu/series/' + sid)
      else entries.value = []
    }
  } catch (e) {
    batchNote.value = errMsg(e, '重试没传上去，可能是网络断了，再点一次重试就行。')
  }
  uploading.value = false
}
const confirmDelete = ref(false)
async function deleteSeries() {
  saving.value = true
  try {
    await api.delete('/series/' + seriesId.value)
    toast.success('合集已删除，文章本身还在')
    router.push('/zhiyu/series')
  } catch (e) { toast.error(errMsg(e, '没删掉，再试一次')) }
  saving.value = false
}

onMounted(() => { load(); window.addEventListener('beforeunload', onBeforeUnload) })
onUnmounted(() => window.removeEventListener('beforeunload', onBeforeUnload))
</script>

<style scoped>
.se-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.se-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.se-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.se-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); font-family: var(--font-display); }
.se-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; margin-bottom: var(--sp-4); flex-wrap: wrap; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.se-card { border: 1px solid var(--border); border-radius: 16px; padding: 14px; margin-bottom: var(--sp-4); background: var(--surface, transparent); }
.se-card.danger { border-color: color-mix(in srgb, var(--danger, #b3402e) 40%, transparent); }
.se-h2 { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: 0 0 6px; }
.se-hint { color: var(--text2); font-size: var(--fs-sm); line-height: 1.6; margin: 6px 0 10px; }
.se-hint.warn { color: var(--danger, #b3402e); }
.se-basic { display: flex; gap: 20px; }
.se-cover { width: 120px; flex-shrink: 0; }
.se-cover :deep(.book-cover) { box-sizing: border-box; width: 120px; aspect-ratio: 3 / 4; height: auto; }
.se-cover-acts { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
.se-fields { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.se-label { font-size: var(--fs-sm); color: var(--text2); margin-top: 6px; }
.se-input { border: 1px solid var(--border); border-radius: 10px; padding: 9px 12px; background: transparent; color: var(--text1); font-size: var(--fs-base); font-family: inherit; box-sizing: border-box; width: 100%; }
.se-input.area { resize: vertical; line-height: 1.6; }
.se-btn { display: inline-flex; align-items: center; min-height: 40px; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.se-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.se-btn.ghost { border-color: transparent; color: var(--text2); }
.se-btn.small { padding: 4px 12px; font-size: var(--fs-xs); }
.se-btn.big { padding: 10px 28px; font-size: var(--fs-base); }
.se-btn:disabled, .se-btn.disabled { opacity: .55; cursor: default; pointer-events: none; }
.se-btn.danger-btn { background: var(--danger, #b3402e); border-color: var(--danger, #b3402e); color: #fff; }
.danger-text { color: var(--danger, #b3402e); }
.se-list { display: flex; flex-direction: column; margin-top: 10px; }
.se-row { display: flex; align-items: center; gap: 10px; padding: 8px 4px; min-height: 40px; box-sizing: border-box; border-bottom: 1px solid var(--border); }
.se-row.failed { background: color-mix(in srgb, var(--danger, #b3402e) 6%, transparent); }
.se-row.pick { cursor: pointer; }
.se-no { color: var(--text2); font-size: var(--fs-sm); width: 28px; text-align: right; flex-shrink: 0; }
.se-row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.se-row-title { border: 1px solid transparent; border-radius: 8px; padding: 4px 8px; background: transparent; color: var(--text1); font-size: var(--fs-base); font-family: inherit; width: 100%; box-sizing: border-box; }
.se-row-title:focus { border-color: var(--border); outline: none; }
.se-row-title:disabled { color: var(--text2); }
.se-pick-title { color: var(--text1); font-size: var(--fs-base); overflow-wrap: anywhere; }
.se-row-sub { color: var(--text2); font-size: var(--fs-xs); overflow-wrap: anywhere; }
.se-row.failed .se-row-sub { color: var(--danger, #b3402e); }
.se-tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 8px; margin-left: 6px; }
.se-picked-no { color: var(--brand-1); font-size: var(--fs-xs); flex-shrink: 0; }
.se-row-acts { display: flex; gap: 2px; flex-shrink: 0; }
.se-row-acts button { border: none; background: transparent; color: var(--text2); cursor: pointer; font-size: var(--fs-sm); font-family: inherit; padding: 4px 7px; border-radius: 8px; }
.se-row-acts button:hover:not(:disabled) { color: var(--text1); background: color-mix(in srgb, var(--text1) 6%, transparent); }
.se-row-acts button:disabled { opacity: .35; cursor: default; }
.se-progress { margin-top: 12px; }
.se-bar { height: 6px; border-radius: 999px; background: color-mix(in srgb, var(--text1) 10%, transparent); overflow: hidden; }
.se-bar i { display: block; height: 100%; background: var(--brand-1); border-radius: 999px; transition: width .2s; }
.se-acts { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
.se-foot { display: flex; gap: 10px; flex-wrap: wrap; margin: var(--sp-4) 0; }
@media (max-width: 640px) {
  .se-page { padding-left: var(--sp-3); padding-right: var(--sp-3); }
  .se-basic { flex-direction: column; }
  .se-cover { width: 96px; }
  .se-cover :deep(.book-cover) { box-sizing: border-box; width: 96px; }
  .se-foot .se-btn.big { flex: 1; justify-content: center; }
}
</style>

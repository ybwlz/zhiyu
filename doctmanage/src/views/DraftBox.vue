<!-- 草稿箱（网站版对齐 App，2026-12-12）：新建未完成的草稿 + 已发布笔记的修改稿。
     点开继续写；新建草稿可直接「完成」转正进书房；删除只删草稿不动正式笔记。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()">←</button>
      <h1 class="box-title">草稿箱</h1>
      <span class="box-count">{{ drafts.length + docDrafts.length }} 篇</span>
      <button v-if="drafts.length" class="box-clear" type="button" @click="clearAll">清空新建草稿</button>
    </div>
    <div v-if="loading" class="box-tip">加载中…</div>
    <EmptyState v-else-if="!drafts.length && !docDrafts.length" icon="pen" title="草稿箱是空的"
      text="新建笔记会先存在这里，点「完成」才进书房" cta-text="写一篇" @cta="$router.push('/zhiyu/edit')" />
    <template v-else>
      <div v-for="d in drafts" :key="'n' + d.id" class="box-item" role="button" tabindex="0"
           @click="openDraft(d)" @keyup.enter="openDraft(d)">
        <span class="box-tag">新建草稿</span>
        <b class="box-name">{{ d.title || '未命名草稿' }}</b>
        <span v-if="firstLine(d.excerpt)" class="box-excerpt">{{ firstLine(d.excerpt) }}</span>
        <span class="box-meta">{{ d.word_count || 0 }} 字<span class="box-date">{{ fmt(d.updated_at) }}</span></span>
        <span class="box-acts" @click.stop>
          <button type="button" :disabled="!!pipelineBusy" @click="startPipeline(d, 'questions')">出题</button>
          <button type="button" :disabled="!!pipelineBusy" @click="startPipeline(d, 'flashcards')">生成闪卡</button>
          <button type="button" @click="publish(d)">完成</button>
          <button type="button" class="danger" @click="removeDraft(d)">删除</button>
        </span>
      </div>
      <div v-for="d in docDrafts" :key="'d' + d.doc_id" class="box-item" role="button" tabindex="0"
           @click="openDocDraft(d)" @keyup.enter="openDocDraft(d)">
        <span class="box-tag alt">修改稿 · 未发布</span>
        <b class="box-name">{{ d.title || '未命名' }}</b>
        <span v-if="firstLine(d.excerpt)" class="box-excerpt">{{ firstLine(d.excerpt) }}</span>
        <span class="box-meta">{{ d.word_count || 0 }} 字 · 线上版还没变<span class="box-date">{{ fmt(d.updated_at) }}</span></span>
        <span class="box-acts" @click.stop>
          <button type="button" class="danger" @click="discardDocDraft(d)">丢弃修改稿</button>
        </span>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'
import { aiTaskTitle, registerAiTask } from '@/utils/webPipeline.js'

const router = useRouter()
const drafts = ref([])
const docDrafts = ref([])
const loading = ref(true)

const firstLine = (s) => {
  for (const line of String(s || '').split('\n')) {
    const t = line.replace(/[#>*`~|]/g, '').trim()
    if (t) return t.length > 60 ? t.slice(0, 60) + '…' : t
  }
  return ''
}
const fmt = (s) => String(s || '').slice(0, 16)
const openDraft = (d) => router.push('/zhiyu/edit?draft=' + d.id)
const openDocDraft = (d) => router.push('/zhiyu/edit/' + d.doc_id)

async function load() {
  loading.value = true
  try {
    const r = await api.get('/drafts')
    drafts.value = r.data.drafts || []
    docDrafts.value = r.data.doc_drafts || []
  } catch (e) { toast.error(e?.response?.data?.error || '草稿箱加载失败') }
  loading.value = false
}
// AI 流水线：从草稿出题/生成闪卡，明确点才建任务，产物待确认进任务中心
const pipelineBusy = ref('')
async function startPipeline(d, target) {
  if (pipelineBusy.value) return
  pipelineBusy.value = d.id + ':' + target
  try {
    const payload = { kind: 'pipeline', target, draft_id: d.id }
    const r = await api.post('/ai/tasks', payload)
    const taskId = r.data?.data?.task_id
    if (!taskId) throw new Error('任务没建起来')
    registerAiTask({
      taskId, kind: 'pipeline', target,
      title: aiTaskTitle('pipeline', target, d.title || '未命名草稿'),
      status: r.data.data.status || 'pending',
      params: payload, savedItems: [],
      at: new Date().toLocaleString('zh-CN', { hour12: false }),
    })
    toast.success('已开始，去任务中心看进度')
    router.push('/zhiyu/tasks')
  } catch (e) {
    toast.error(e?.response?.data?.error?.message || e?.response?.data?.error || '没建起来，稍后再试')
  }
  pipelineBusy.value = ''
}
async function publish(d) {
  try {
    const r = await api.post(`/drafts/${d.id}/publish`, {})
    toast.success('已完成，进书房了')
    router.push('/zhiyu/edit/' + r.data.id)
  } catch (e) { toast.error(e?.response?.data?.error || '完成失败') }
}
async function confirmBox(msg, title, ok) {
  try {
    await ElMessageBox.confirm(msg, title, { confirmButtonText: ok, cancelButtonText: '再想想', type: 'warning' })
    return true
  } catch { return false }
}
async function removeDraft(d) {
  if (!await confirmBox(`删除草稿「${d.title || '未命名草稿'}」？删了找不回来。`, '删除草稿', '删除')) return
  try { await api.delete(`/drafts/${d.id}`); drafts.value = drafts.value.filter(x => x.id !== d.id); toast.success('草稿已删除') }
  catch (e) { toast.error(e?.response?.data?.error || '删除失败') }
}
async function discardDocDraft(d) {
  if (!await confirmBox(`丢弃「${d.title || '未命名'}」的修改稿？线上版保持原样。`, '丢弃修改稿', '丢弃')) return
  try { await api.delete(`/docs/${d.doc_id}/draft`); docDrafts.value = docDrafts.value.filter(x => x.doc_id !== d.doc_id); toast.success('修改稿已丢弃') }
  catch (e) { toast.error(e?.response?.data?.error || '丢弃失败') }
}
async function clearAll() {
  if (!await confirmBox(`清空全部 ${drafts.value.length} 篇新建草稿？删了找不回来。`, '清空草稿箱', '清空')) return
  try { await api.delete('/drafts'); drafts.value = []; toast.success('已清空') }
  catch (e) { toast.error(e?.response?.data?.error || '清空失败') }
}
onMounted(load)
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 76px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.box-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); flex: 1; }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-clear { border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 14px; cursor: pointer; font-size: var(--fs-sm); }
.box-tip { text-align: center; padding: 44px 0; color: var(--text2); }
.box-item { position: relative; display: flex; flex-direction: column; gap: 3px; padding: 11px var(--sp-1); border-bottom: 1px solid var(--border); cursor: pointer; box-sizing: border-box; }
.box-item:hover { background: rgba(154, 106, 53, .04); }
.box-tag { align-self: flex-start; font-size: 10.5px; font-weight: 700; color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 11%, transparent); border-radius: 999px; padding: 3px 9px; }
.box-tag.alt { color: #b26a1b; background: rgba(178, 106, 27, .12); }
.box-name { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: 700; color: var(--text1); padding-right: 150px; }
.box-excerpt { font-size: var(--fs-md); color: var(--text2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding-right: 150px; }
.box-meta { font-size: var(--fs-xs); color: var(--text2); display: flex; }
.box-date { margin-left: auto; }
.box-acts { position: absolute; top: 10px; right: 4px; display: flex; gap: 6px; }
.box-acts button { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 4px 12px; cursor: pointer; font-size: var(--fs-sm); }
.box-acts button.danger { color: #cf3a3a; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-name, .box-excerpt { padding-right: 0; } .box-acts { position: static; margin-top: 4px; } }
</style>

<!-- 回收站（网站版对齐 App，2026-12-12）：删笔记先软删保留 30 天，
     这里能恢复、彻底删、清空。彻底删才真没了。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()">←</button>
      <h1 class="box-title">回收站</h1>
      <span class="box-count">{{ items.length }} 篇 · 保留 30 天</span>
      <button v-if="items.length" class="box-clear" type="button" @click="clearAll">清空</button>
    </div>
    <div v-if="loading" class="box-tip">加载中…</div>
    <EmptyState v-else-if="!items.length" icon="trash" title="回收站是空的"
      text="删掉的笔记会先放这里 30 天，期间能恢复" />
    <div v-for="d in items" :key="d.id" class="box-item">
      <b class="box-name">{{ d.title || '未命名' }}</b>
      <span class="box-meta">删除于 {{ fmt(d.deleted_at) }} · 还剩 {{ d.days_left }} 天自动彻底删除</span>
      <span class="box-acts">
        <button type="button" @click="restore(d)">恢复</button>
        <button type="button" class="danger" @click="purge(d)">彻底删除</button>
      </span>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessageBox } from 'element-plus'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'

const items = ref([])
const loading = ref(true)
const fmt = (s) => String(s || '').slice(0, 16)

async function load() {
  loading.value = true
  try { const r = await api.get('/recycle-bin'); items.value = r.data.items || [] }
  catch (e) { toast.error(e?.response?.data?.error || '回收站加载失败') }
  loading.value = false
}
async function restore(d) {
  try { await api.post(`/recycle-bin/${d.id}/restore`); items.value = items.value.filter(x => x.id !== d.id); toast.success('已恢复到书房') }
  catch (e) { toast.error(e?.response?.data?.error || '恢复失败') }
}
async function confirmBox(msg, title, ok) {
  try {
    await ElMessageBox.confirm(msg, title, { confirmButtonText: ok, cancelButtonText: '再想想', type: 'warning' })
    return true
  } catch { return false }
}
async function purge(d) {
  if (!await confirmBox(`彻底删除「${d.title || '未命名'}」？这回真找不回来了。`, '彻底删除', '彻底删除')) return
  try { await api.delete(`/recycle-bin/${d.id}`); items.value = items.value.filter(x => x.id !== d.id); toast.success('已彻底删除') }
  catch (e) { toast.error(e?.response?.data?.error || '删除失败') }
}
async function clearAll() {
  if (!await confirmBox(`清空回收站里全部 ${items.value.length} 篇？全部彻底删除，找不回来。`, '清空回收站', '清空')) return
  try { await api.delete('/recycle-bin'); items.value = []; toast.success('回收站已清空') }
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
.box-clear { border: 1px solid var(--border); background: transparent; color: #cf3a3a; border-radius: 999px; padding: 5px 14px; cursor: pointer; font-size: var(--fs-sm); }
.box-tip { text-align: center; padding: 44px 0; color: var(--text2); }
.box-item { position: relative; display: flex; flex-direction: column; gap: 3px; padding: 11px var(--sp-1); border-bottom: 1px solid var(--border); box-sizing: border-box; }
.box-name { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: 700; color: var(--text1); padding-right: 190px; }
.box-meta { font-size: var(--fs-xs); color: var(--text2); }
.box-acts { position: absolute; top: 10px; right: 4px; display: flex; gap: 6px; }
.box-acts button { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 4px 12px; cursor: pointer; font-size: var(--fs-sm); }
.box-acts button.danger { color: #cf3a3a; }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-name { padding-right: 0; } .box-acts { position: static; margin-top: 4px; } }
</style>

<!-- 书签列表（阅读器内左侧滑出抽屉）：读 localStorage 的 zhiyu_bookmarks，
     点一条跳到对应位置（本篇直接定位，别篇跳过去再按 ?jump= 定位）。
     书签只存本地，没有后端接口；新书签创建时已带 title/key，
     老条目缺 title/key 的按 id 查 GET /docs/<id> 补一次并回写。 -->
<template>
  <Transition name="bm-fade">
    <div v-if="open" class="bm-mask" @click="$emit('close')"></div>
  </Transition>
  <Transition name="bm-drawer">
    <aside v-if="open" class="bm-panel" role="dialog" :aria-label="$t('书签')" v-trap="() => $emit('close')">
      <div class="bm-head">
        <span class="bm-title">{{ $t('书签') }}</span>
        <span class="bm-count">{{ $t('{n} 条', { n: items.length }) }}</span>
        <button class="bm-x" type="button" :aria-label="$t('关闭书签')" @click="$emit('close')">✕</button>
      </div>
      <div class="bm-current">
        <AppIcon name="pin" class="bm-pin" />
        <span class="bm-cur-title">{{ docTitle || $t('当前文章') }}</span>
        <button class="bm-toggle" type="button" @click="onToggle">{{ bookmarked ? $t('已书签') : $t('加入书签') }}</button>
      </div>
      <div class="bm-list">
        <div v-for="it in items" :key="it.id" class="bm-item" tabindex="0" role="button" @click="$emit('jump', it)" @keydown.enter.prevent="$emit('jump', it)" @keydown.space.prevent="$emit('jump', it)">
          <div class="bm-item-main">
            <div class="bm-item-title">{{ it.title || it.heading || $t('未命名笔记') }}</div>
            <div class="bm-item-meta">
              <span v-if="it.heading">{{ it.heading }}</span>
              <span>{{ $t('已读 {n}%', { n: Math.round(it.pct || 0) }) }}</span>
              <span>{{ fmtDate(it.ts) }}</span>
            </div>
          </div>
          <button class="bm-del" type="button" :title="$t('删除书签')" :aria-label="$t('删除书签《{title}》', { title: it.title || it.heading || $t('未命名笔记') })"" @click.stop="removeItem(it.id)"><AppIcon name="trash" /></button>
        </div>
        <div v-if="items.length === 0" class="bm-empty">{{ $t('还没有书签') }}<br />{{ $t('在阅读器点「书签」加入当前文章') }}</div>
      </div>
    </aside>
  </Transition>
</template>

<script setup>
import { ref, watch } from 'vue'
import AppIcon from '@/design/AppIcon.vue'
import api from '@/utils/api.js'

const props = defineProps({
  open: { type: Boolean, default: false },
  docId: { type: [Number, String], default: null },
  docTitle: { type: String, default: '' },
  docKey: { type: String, default: '' },
  docHeading: { type: String, default: '' },
  docPct: { type: Number, default: 0 },
  bookmarked: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'toggle', 'jump'])

const items = ref([])

const readMap = () => {
  try { return JSON.parse(localStorage.getItem('zhiyu_bookmarks') || '{}') } catch (e) { return {} }
}
const writeMap = (m) => {
  try { localStorage.setItem('zhiyu_bookmarks', JSON.stringify(m)) } catch (e) {}
}
const fmtDate = (ts) => {
  if (!ts) return ''
  const d = new Date(ts)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
// 老条目没有 title/key：按 id 查一次并回写（查不到就留空，跳转时提示）
const resolveLegacy = async (list) => {
  const map = readMap()
  let changed = false
  for (const it of list) {
    if ((!it.title || !it.key) && it.id) {
      try {
        const r = await api.get('/docs/' + it.id)
        if (r.data) {
          if (!it.title && r.data.title) { it.title = r.data.title; changed = true }
          if (!it.key && r.data.public_id) { it.key = r.data.public_id; changed = true }
        }
      } catch (e) { /* 查不到就留空 */ }
    }
  }
  if (changed) {
    for (const it of list) {
      if (map[it.id]) {
        map[it.id].title = it.title || map[it.id].title || ''
        map[it.id].key = it.key || map[it.id].key || ''
      }
    }
    writeMap(map)
  }
}
const loadItems = async () => {
  const map = readMap()
  const list = Object.entries(map).map(([id, v]) => ({
    id, heading: v.heading || '', pct: v.pct || 0, ts: v.ts || 0,
    title: v.title || '', key: v.key || '',
  }))
  list.sort((a, b) => (b.ts || 0) - (a.ts || 0))
  items.value = list
  await resolveLegacy(list)
}
const removeItem = (id) => {
  const map = readMap()
  delete map[id]
  writeMap(map)
  items.value = items.value.filter(x => String(x.id) !== String(id))
}
const onToggle = () => {
  emit('toggle')
  // 父组件的 toggleBookmark 是同步写 localStorage，下一帧重读即可
  setTimeout(loadItems, 0)
}
watch(() => props.open, (v) => { if (v) loadItems() })
</script>

<style scoped>
.bm-mask {
  position: fixed; inset: 0; z-index: 130;
  background: var(--overlay-bg);
}
.bm-panel {
  position: fixed; top: 0; left: 0; bottom: 0; z-index: 131;
  width: min(78vw, 320px);
  background: var(--bg-soft);
  border-right: 1px solid var(--hairline, var(--border));
  display: flex; flex-direction: column;
  padding: 18px 0 var(--sp-6);
}
.bm-head {
  display: flex; align-items: center; gap: 10px;
  padding: 0 20px var(--sp-3);
}
.bm-title { font-size: var(--fs-sm); font-weight: var(--fw-bold); letter-spacing: .28em; color: var(--brand-1); font-family: var(--font-display); }
.bm-count { font-size: var(--fs-sm); color: var(--text2); }
.bm-x { margin-left: auto; border: none; background: transparent; color: var(--text2); font-size: 14px; cursor: pointer; padding: var(--sp-1) var(--sp-2); }
.bm-x:hover { color: var(--brand-1); }
.bm-current {
  display: flex; align-items: center; gap: var(--sp-2);
  padding: 0 20px 14px; margin-bottom: var(--sp-2);
  border-bottom: 1px solid var(--hairline, var(--border));
}
.bm-pin { width: 15px; height: 15px; color: var(--brand-1); flex-shrink: 0; }
.bm-cur-title {
  flex: 1; min-width: 0; font-size: 13.5px; font-weight: var(--fw-semi); color: var(--text1);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.bm-toggle {
  flex-shrink: 0; padding: 5px var(--sp-3); border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  color: var(--brand-1); font-size: var(--fs-sm);
}
.bm-list { overflow-y: auto; display: flex; flex-direction: column; gap: 2px; padding: 0 10px; }
.bm-item {
  display: flex; align-items: center; gap: var(--sp-2);
  padding: 10px; border-radius: 10px; cursor: pointer;
}
.bm-item:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.bm-item-main { flex: 1; min-width: 0; }
.bm-item-title {
  font-size: 13.5px; font-weight: var(--fw-semi); color: var(--text1); font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.bm-item-meta { display: flex; gap: 10px; margin-top: 3px; font-size: var(--fs-sm); color: var(--text2); }
.bm-item-meta span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bm-del {
  flex-shrink: 0; border: none; background: transparent; color: var(--text2);
  cursor: pointer; padding: 6px; border-radius: var(--r-sm);
}
.bm-del .app-ic { width: 15px; height: 15px; }
.bm-del:hover { color: #ef4444; }
.bm-empty { padding: 28px var(--sp-2); text-align: center; color: var(--text2); font-size: 12.5px; line-height: 1.9; }
.bm-drawer-enter-active, .bm-drawer-leave-active { transition: transform .25s ease; }
.bm-drawer-enter-from, .bm-drawer-leave-to { transform: translateX(-100%); }
.bm-fade-enter-active, .bm-fade-leave-active { transition: opacity .2s ease; }
.bm-fade-enter-from, .bm-fade-leave-to { opacity: 0; }
</style>

<!-- 标签管理（2026-12-26 遗留组二）：网页此前没有标签管理入口，
     改名只能去 App 逐篇搬。改名走后端原子接口一次完成（含回收站
     里的笔记），改成已有名字就是合并；失败明说、旧名原样保留。 -->
<template>
  <div class="tg-page">
    <div class="tg-head">
      <button class="tg-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="tg-title">{{ $t('标签管理') }}</h1>
    </div>
    <p v-if="auth.isLogin" class="tg-sub">{{ $t('标签帮你给笔记归类，改名会一次换掉贴着它的笔记。') }}</p>

    <div v-if="!auth.isLogin" class="tg-tip"> {{ $t('登录后能管理你的标签。') }} <button class="tg-btn" type="button" @click="$router.push({ path: '/login', query: { redirect: '/zhiyu/tags' } })">{{ $t('去登录') }}</button>
    </div>
    <template v-else>
      <div class="tg-create">
        <input v-model="newName" class="tg-input" maxlength="20" :aria-label="$t('新建标签，比如：错题')" :placeholder="$t('新建标签，比如：错题')"
               @keyup.enter="create" />
        <button class="tg-btn primary" type="button" :disabled="!newName.trim() || busy" @click="create">
          {{busy === 'create' ? $t('正在建…') : $t('新建标签')}}
        </button>
      </div>
      <p v-if="createError" class="tg-error">{{ createError }}</p>

      <div v-if="loading" class="tg-tip">{{ $t('加载中…') }}</div>
      <div v-else-if="loadError" class="tg-tip"> {{ $t('标签没加载出来，你的标签还在。') }} <button class="tg-btn" type="button" @click="load">{{ $t('重新加载') }}</button>
      </div>
      <div v-else-if="!tags.length" class="tg-tip">{{ $t('还没有标签，在上面建一个，或在编辑笔记时贴标签。') }}</div>
      <div v-for="t in tags" :key="t.id" class="tg-item">
        <div class="tg-row">
          <span class="tg-name">{{ t.name }}</span>
          <span class="tg-count">{{ $t('贴在 {a} 篇笔记上', { a: t.count }) }}</span>
          <span class="tg-acts">
            <button class="tg-btn small" type="button" :disabled="!!busy" @click="startRename(t)">{{ $t('改名') }}</button>
            <button v-if="confirmDeleteId !== t.id" class="tg-btn small danger" type="button"
                    :disabled="!!busy" @click="confirmDeleteId = t.id">{{ $t('删除') }}</button>
            <template v-else>
              <button class="tg-btn small danger" type="button" :disabled="!!busy" @click="remove(t)">
                {{busy === 'del' + t.id ? $t('正在删…') : $t('确认删除（只摘标签，笔记不删）')}}</button>
              <button class="tg-btn small" type="button" :disabled="!!busy" @click="confirmDeleteId = null">{{ $t('取消') }}</button>
            </template>
          </span>
        </div>
        <div v-if="renameId === t.id" class="tg-rename">
          <input v-model="renameName" class="tg-input" maxlength="20" :aria-label="$t('新名字')" :placeholder="$t('新名字')"
                 @keyup.enter="saveRename(t)" />
          <button class="tg-btn primary" type="button" :disabled="renameInvalid(t) || !!busy" @click="saveRename(t)">
            {{busy === 'rename' + t.id ? $t('正在改…') : (merging(t) ? $t('合并到这个标签') : $t('改成这个名字'))}}
          </button>
          <button class="tg-btn" type="button" :disabled="!!busy" @click="cancelRename">{{ $t('取消') }}</button>
          <p class="tg-hint">{{ renameHint(t) }}</p>
          <p v-if="renameError" class="tg-error">{{ renameError }}</p>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, onMounted } from 'vue'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'

const auth = useAuthStore()
const tags = ref([])
const loading = ref(false)
const loadError = ref(false)
const busy = ref('')  // 正在做的动作，防连点；空 = 没在忙
const newName = ref('')
const createError = ref('')
const renameId = ref(null)
const renameName = ref('')
const renameError = ref('')
const confirmDeleteId = ref(null)

async function load() {
  loading.value = true
  loadError.value = false
  try {
    const r = await api.get('/tags')
    tags.value = r.data.tags || []
  } catch (e) {
    loadError.value = true  // 失败不装空，已显示的留着
  }
  loading.value = false
}

async function create() {
  const name = newName.value.trim()
  if (!name || busy.value) return
  busy.value = 'create'
  createError.value = ''
  try {
    await api.post('/tags', { name })
    newName.value = ''
    await load()
    toast.success(tr('标签「{a}」建好了', { a: name }))
  } catch (e) {
    createError.value = tr('没建上：{a}。输入还在，可以再试一次。', { a: e.response?.data?.error || tr('可能是网络不通') })
  }
  busy.value = ''
}

function startRename(t) {
  renameId.value = t.id
  renameName.value = t.name
  renameError.value = ''
  confirmDeleteId.value = null
}
function cancelRename() { renameId.value = null; renameError.value = '' }
function merging(t) {
  const name = renameName.value.trim()
  return !!name && name !== t.name && tags.value.some(x => x.id !== t.id && x.name === name)
}
function renameInvalid(t) {
  const name = renameName.value.trim()
  return !name || name === t.name
}
function renameHint(t) {
  const name = renameName.value.trim()
  if (!name) return tr('不能改成空的：不要这个标签了，点上面的删除。')
  if (name === t.name) return tr('还没改：换个新名字，或者改成已有标签的名字就是合并。')
  if (merging(t)) return tr('已经有「{a}」了：这样就是合并——「{b}」的 {c} 篇笔记会搬到「{d}」下，旧标签随后删掉。', { a: name, b: t.name, c: t.count, d: name })
  return tr('{a} 篇笔记会换成「{b}」，其他标签原样保留。', { a: t.count, b: name })
}

async function saveRename(t) {
  const name = renameName.value.trim()
  if (renameInvalid(t) || busy.value) return
  busy.value = 'rename' + t.id
  renameError.value = ''
  try {
    // 原子改名接口：一次完成，不逐篇搬，失败旧名原样
    const r = await api.post(`/tags/${t.id}/rename`, { name })
    const d = r.data || {}
    renameId.value = null
    await load()
    toast.success(d.merged
      ? tr('已合并到「{a}」，{b} 篇笔记搬过去了', { a: name, b: d.moved_count ?? t.count })
      : tr('已改成「{a}」，{b} 篇笔记跟着换了', { a: name, b: d.moved_count ?? t.count }))
  } catch (e) {
    renameError.value = tr('没改成：{a}。旧名字「{b}」还在，笔记没动，可以再试一次。', { a: e.response?.data?.error || tr('可能是网络不通'), b: t.name })
  }
  busy.value = ''
}

async function remove(t) {
  if (busy.value) return
  busy.value = 'del' + t.id
  try {
    await api.delete(`/tags/${t.id}`)
    confirmDeleteId.value = null
    await load()
    toast.success(tr('标签「{a}」删了，笔记还在', { a: t.name }))
  } catch (e) {
    toast.error(tr('没删掉：{a}，标签还在', { a: e.response?.data?.error || tr('可能是网络不通') }))
  }
  busy.value = ''
}

onMounted(() => { if (auth.isLogin) load() })
</script>

<style scoped>
.tg-page { padding: var(--page-pad-top) 32px 40px; max-width: 760px; margin: 0 auto; box-sizing: border-box; }
.tg-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-2); }
.tg-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.tg-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); font-family: var(--font-display); }
.tg-sub { color: var(--text2); font-size: var(--fs-sm); line-height: 1.7; margin: 0 0 var(--sp-4); }
.tg-create { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: var(--sp-4); }
.tg-input { flex: 1; min-width: 200px; box-sizing: border-box; border: 1px solid var(--border); border-radius: 999px;
  background: transparent; color: var(--text1); padding: 9px 16px; font-size: var(--fs-base); font-family: inherit; }
.tg-btn { border: 1px solid var(--border); background: transparent; color: var(--text1);
  border-radius: 999px; padding: 9px 24px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.tg-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.tg-btn.small { padding: 6px 16px; }
.tg-btn.danger { color: var(--danger, #c0392b); }
.tg-btn:disabled { opacity: .55; cursor: default; }
.tg-tip { color: var(--text2); font-size: var(--fs-md); padding: 18px 0; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.tg-item { padding: 10px 4px; border-bottom: 1px solid var(--border); }
.tg-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.tg-name { font-weight: var(--fw-bold); color: var(--text1); font-size: var(--fs-base); }
.tg-count { color: var(--text2); font-size: var(--fs-xs); }
.tg-acts { margin-left: auto; display: flex; gap: 8px; flex-wrap: wrap; }
.tg-rename { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: var(--sp-3); }
.tg-hint { flex-basis: 100%; margin: 0; color: var(--text2); font-size: var(--fs-xs); line-height: 1.6; }
.tg-error { flex-basis: 100%; margin: 0 0 var(--sp-3); color: var(--danger, #c0392b); font-size: var(--fs-sm); line-height: 1.6; }
@media (max-width: 900px) { .tg-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .tg-acts { margin-left: 0; } }
</style>

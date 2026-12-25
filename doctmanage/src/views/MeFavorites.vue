<!-- 我的收藏（移动端「我的」下钻页） -->
<template>
  <div class="fav-page">
    <div class="fav-head">
      <button class="fav-back" type="button" @click="$router.back()">←</button>
      <h1 class="fav-title">我的收藏</h1>
      <span class="fav-count">{{ list.length }} 篇</span>
    </div>

    <div v-if="loading" class="fav-tip">加载中…</div>
    <EmptyState v-else-if="!auth.isLogin" icon="star" title="登录后查看收藏" text="收藏的笔记都在这里，登录后就能看到" cta-text="去登录" @cta="$router.push({ path: '/login', query: { redirect: '/zhiyu/user/favorites' } })" />
    <EmptyState v-else-if="loadError" icon="refresh" title="收藏没加载出来" :text="loadError" cta-text="重新加载" @cta="load" />
    <EmptyState v-else-if="!list.length" icon="star" title="还没有收藏" text="在笔记页点「收藏」，这里就会出现" cta-text="去广场看看" @cta="$router.push('/zhiyu/notes')" />

    <div v-for="d in list" :key="d.id" class="fav-item" role="button" tabindex="0" @click="open(d)" @keyup.enter="open(d)">
      <button class="fav-unfav" type="button" aria-label="取消收藏" @click.stop="confirmUnfav(d)">✕</button>
      <span class="fav-type">{{ d.type || '未分类' }}</span>
      <b class="fav-name">{{ d.title }}</b>
      <span v-if="firstLine(d)" class="fav-excerpt">{{ firstLine(d) }}</span>
      <span class="fav-meta"><AppIcon name="heart" :filled="true" /> {{ d.likes_count || 0 }} · <AppIcon name="star" :filled="true" /> {{ d.favorites_count || 0 }}<span class="fav-date">{{ fmtDate(d.updated_at || d.created_at) }}</span></span>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
const auth = useAuthStore()
const list = ref([])
const loading = ref(true)
const loadError = ref('')

function open(d) {
  router.push('/zhiyu/notes/' + (d.public_id || d.id))
}

// 取消收藏：先弹确认（误删一次就没了），确认后调 DELETE /notes/:id/favorite 并从列表里去掉
async function confirmUnfav(d) {
  try {
    await ElMessageBox.confirm(`确定取消收藏「${d.title}」吗？`, '取消收藏', {
      confirmButtonText: '确定取消',
      cancelButtonText: '再想想',
      type: 'warning',
    })
  } catch (e) { return }
  try {
    await api.delete(`/notes/${d.id}/favorite`)
    list.value = list.value.filter((x) => x.id !== d.id)
    toast.success('已取消收藏')
  } catch (e) {
    toast.error(e?.response?.data?.error || '取消失败')
  }
}

// 摘要：正文首行（去 markdown 符号），空的就不显示
// 收藏接口只回 excerpt（前 200 字），不回全文
function firstLine(d) {
  const raw = (d.excerpt || d.content || '').replace(/\r/g, '')
  for (const line of raw.split('\n')) {
    const t = line.replace(/[#>*`~|\-]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim()
    if (t) return t.length > 60 ? t.slice(0, 60) + '…' : t
  }
  return ''
}

function fmtDate(s) {
  if (!s) return ''
  const d = String(s).slice(0, 10)
  const now = new Date()
  const y = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0')
  if (d === y) return '今天'
  const md = d.slice(5).replace('-', '月') + '日'
  return d.slice(0, 4) === y.slice(0, 4) ? md : d.slice(0, 4) + '年' + md
}

async function load() {
  loading.value = true
  loadError.value = ''
  const uid = auth.user?.id
  if (uid) {
    try {
      const r = await api.get(`/users/${uid}/favorites`)
      list.value = Array.isArray(r.data) ? r.data : []
    } catch (e) {
      // 以前静默吞掉：接口挂了也显示「还没有收藏」，人会以为收藏全没了
      loadError.value = '可能是网络不通，你的收藏还在，重新加载看看。'
    }
  }
  loading.value = false
}
onMounted(load)
</script>

<style scoped>
/* 批次12：去白卡片——内容直接铺暖纸底，行与行之间细分隔线；
   容器与 Profile 页对齐：1060 → 1400（≥1440px）→ 1640（≥1760px） */
.fav-page { padding: var(--page-pad-top) 32px 76px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
@media (min-width: 1440px) { .fav-page { max-width: 1400px; } }
@media (min-width: 1760px) { .fav-page { max-width: 1640px; } }
.fav-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: var(--sp-4);
}
.fav-back {
  border: none; background: transparent;
  font-size: 18px; color: var(--text1); cursor: pointer;
  padding: 2px var(--sp-1);
}
.fav-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); flex: 1; }
.fav-count { font-size: var(--fs-sm); color: var(--text2); }

.fav-tip { text-align: center; padding: 44px 0; color: var(--text2); font-size: var(--fs-md); line-height: 1.9; }
.fav-tip span { font-size: 11.5px; opacity: .8; }

.fav-item {
  width: 100%;
  box-sizing: border-box; /* 全站无全局 border-box：width:100% + padding 会横向溢出（390px 下曾溢出 14px） */
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 11px var(--sp-1);
  margin-bottom: 0;
  border: none;
  border-bottom: 1px solid var(--border);
  border-radius: 0;
  background: transparent;
  cursor: pointer;
  text-align: left;
}
.fav-item:hover { background: rgba(154, 106, 53, .04); }
.fav-item:active { transform: scale(.99); }
.fav-unfav {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 24px;
  height: 24px;
  border: none;
  border-radius: 50%;
  background: color-mix(in srgb, var(--text2) 10%, transparent);
  color: var(--text2);
  font-size: var(--fs-xs);
  line-height: 1;
  cursor: pointer;
}
.fav-unfav:active { transform: scale(.92); }
.fav-type {
  align-self: flex-start;
  font-size: 10.5px;
  font-weight: 700;
  color: var(--brand-1, #3b82f6);
  background: color-mix(in srgb, var(--brand-1, #3b82f6) 11%, transparent);
  border-radius: 999px;
  padding: 3px 9px;
}
.fav-name { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: 700; color: var(--text1); line-height: 1.45; padding-right: 30px; }
.fav-excerpt { font-size: var(--fs-md); color: var(--text2); line-height: 1.5; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding-right: 30px; }
.fav-meta { font-size: var(--fs-xs); color: var(--text2); display: flex; align-items: center; gap: 3px; }
.fav-date { margin-left: auto; font-size: var(--fs-xs); color: var(--text2); }
.fav-meta .app-ic { width: 12px; height: 12px; }

/* ── P1-2：基础断点 ── */
@media (max-width: 900px) {
  .fav-page { padding-left: var(--sp-3); padding-right: var(--sp-3); }
}
@media (max-width: 480px) {
  .fav-item { padding: 10px 2px; }
  .fav-name { font-size: var(--fs-base); }
}
/* 触屏：返回键与取消收藏键的点按区垫到 44px（视觉图标不变） */
@media (hover: none) and (pointer: coarse) {
  .fav-back { min-width: 44px; min-height: 44px; }
  .fav-unfav { width: 44px; height: 44px; }
}
</style>

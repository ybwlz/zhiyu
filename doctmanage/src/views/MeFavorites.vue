<!-- 我的收藏（移动端「我的」下钻页） -->
<template>
  <div class="fav-page">
    <div class="fav-head">
      <button class="fav-back" type="button" @click="$router.back()">←</button>
      <h1 class="fav-title">我的收藏</h1>
      <span class="fav-count">{{ list.length }} 篇</span>
    </div>

    <div v-if="loading" class="fav-tip">加载中…</div>
    <div v-else-if="!list.length" class="fav-tip">
      还没有收藏<br /><span>在笔记页点「收藏」，这里就会出现</span>
    </div>

    <button v-for="d in list" :key="d.id" class="fav-item" type="button" @click="open(d)">
      <span class="fav-type">{{ d.type || '未分类' }}</span>
      <b class="fav-name">{{ d.title }}</b>
      <span class="fav-meta"><AppIcon name="heart" :filled="true" /> {{ d.likes_count || 0 }} · <AppIcon name="star" :filled="true" /> {{ d.favorites_count || 0 }}</span>
    </button>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()
const list = ref([])
const loading = ref(true)

function open(d) {
  router.push('/zhiyu/notes/' + (d.public_id || d.id))
}

onMounted(async () => {
  const uid = auth.user?.id
  if (uid) {
    try {
      const r = await api.get(`/users/${uid}/favorites`)
      list.value = Array.isArray(r.data) ? r.data : []
    } catch (e) { /* 忽略 */ }
  }
  loading.value = false
})
</script>

<style scoped>
.fav-page { padding: 64px 14px 76px; max-width: 720px; margin: 0 auto; }
.fav-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
}
.fav-back {
  border: none; background: transparent;
  font-size: 18px; color: var(--text1); cursor: pointer;
  padding: 2px 4px;
}
.fav-title { margin: 0; font-size: 19px; font-weight: 800; color: var(--text1); flex: 1; }
.fav-count { font-size: 12px; color: var(--text2); }

.fav-tip { text-align: center; padding: 44px 0; color: var(--text2); font-size: 13px; line-height: 1.9; }
.fav-tip span { font-size: 11.5px; opacity: .8; }

.fav-item {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 13px 14px;
  margin-bottom: 9px;
  border: 1px solid var(--border);
  border-radius: 15px;
  background: var(--bg-soft, #fff);
  cursor: pointer;
  text-align: left;
}
.fav-item:active { transform: scale(.99); }
.fav-type {
  align-self: flex-start;
  font-size: 10.5px;
  font-weight: 700;
  color: var(--brand-1, #3b82f6);
  background: color-mix(in srgb, var(--brand-1, #3b82f6) 11%, transparent);
  border-radius: 999px;
  padding: 3px 9px;
}
.fav-name { font-size: 14.5px; font-weight: 700; color: var(--text1); line-height: 1.5; }
.fav-meta { font-size: 11px; color: var(--text2); display: inline-flex; align-items: center; gap: 3px; }
.fav-meta .app-ic { width: 12px; height: 12px; }
</style>

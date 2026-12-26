<template>
  <div class="friends-page">
    <h2 class="page-title">关注 · 粉丝</h2>

    <div class="f-tabs">
      <button class="f-tab" :class="{ on: tab === 'following' }" @click="switchTab('following')">我的关注<template v-if="listsLoaded"> ({{ following.length }})</template></button>
      <button class="f-tab" :class="{ on: tab === 'followers' }" @click="switchTab('followers')">我的粉丝<template v-if="listsLoaded"> ({{ followers.length }})</template></button>
      <button class="f-tab" :class="{ on: tab === 'discover' }" @click="switchTab('discover')">发现用户</button>
    </div>

    <div v-if="listError && tab !== 'discover'" class="f-error">
      <p>关注和粉丝没加载出来，可能是网络问题</p>
      <button type="button" class="more-btn" @click="load">重新加载</button>
    </div>
    <!-- 我的关注 -->
    <div v-else-if="tab === 'following'" class="f-list">
      <EmptyState v-if="!following.length" icon="users" title="还没有关注任何人" text="去「发现用户」找找吧" cta-text="去发现用户" @cta="switchTab('discover')" />
      <div v-for="u in following" :key="u.id" class="f-row">
        <div class="f-avatar" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <img v-if="u.avatar" :src="u.avatar" alt="" />
          <span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
        </div>
        <div class="f-info" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <div class="f-name">{{ u.nickname || u.username }}</div>
          <div class="f-id">@{{ u.username }} · 知屿币 {{ u.points }}</div>
        </div>
        <div class="f-acts">
          <button class="msg-btn sm" data-tip="消息" @click="openChat(u.other_public_id || u.public_id || u.other_id || u.id)"><AppIcon name="mail" /></button>
          <button class="follow-btn sm on" :disabled="toggling.has(u.id)" @click="toggle(u)">已关注</button>
        </div>
      </div>
    </div>

    <!-- 我的粉丝 -->
    <div v-else-if="tab === 'followers'" class="f-list">
      <EmptyState v-if="!followers.length" icon="users" title="还没有粉丝" />
      <div v-for="u in followers" :key="u.id" class="f-row">
        <div class="f-avatar" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <img v-if="u.avatar" :src="u.avatar" alt="" />
          <span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
        </div>
        <div class="f-info" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <div class="f-name">{{ u.nickname || u.username }}</div>
          <div class="f-id">@{{ u.username }} · 知屿币 {{ u.points }}</div>
        </div>
        <div class="f-acts">
          <button class="msg-btn sm" data-tip="消息" @click="openChat(u.other_public_id || u.public_id || u.other_id || u.id)"><AppIcon name="mail" /></button>
          <button v-if="!u.is_me" class="follow-btn sm" :class="{ on: u.is_following }" :disabled="toggling.has(u.id)" @click="toggle(u)">{{ u.is_following ? '已关注' : '回关' }}</button>
        </div>
      </div>
    </div>

    <!-- 发现用户 -->
    <div v-else class="f-search">
      <div class="search-row">
        <input v-model="q" class="search-input" placeholder="输入 ID（@用户名）或昵称搜索用户" @keyup.enter="search" />
        <button class="search-btn" :disabled="searching" @click="search">{{ searching ? '正在找…' : '搜索' }}</button>
      </div>
      <div v-if="searchError" class="f-error">
        <p>搜索没成功，可能是网络问题</p>
        <button type="button" class="more-btn" @click="search">重新搜索</button>
      </div>
      <div v-else-if="searched" class="f-list">
        <p v-if="results.length" class="f-total">共 {{ searchTotal }} 人</p>
        <EmptyState v-if="!results.length" icon="search" title="没有找到相关用户" text="换个 ID 或昵称再试试" />
        <div v-for="u in results" :key="u.id" class="f-row">
          <div class="f-avatar" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
            <img v-if="u.avatar" :src="u.avatar" alt="" />
            <span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
          </div>
          <div class="f-info" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
            <div class="f-name">{{ u.nickname || u.username }}</div>
            <div class="f-id">@{{ u.username }} · 知屿币 {{ u.points }}</div>
          </div>
          <div class="f-acts">
            <button class="msg-btn sm" data-tip="消息" @click="openChat(u.other_public_id || u.public_id || u.other_id || u.id)"><AppIcon name="mail" /></button>
            <button v-if="!u.is_me" class="follow-btn sm" :class="{ on: u.is_following }" :disabled="toggling.has(u.id)" @click="toggle(u)">{{ u.is_following ? '已关注' : '+ 关注' }}</button>
          </div>
        </div>
        <div v-if="moreError" class="f-error">
          <p>后面的人没加载出来，上面这些还在</p>
          <button type="button" class="more-btn" @click="loadMore">再试一次</button>
        </div>
        <button v-else-if="hasMore" type="button" class="more-btn" :disabled="loadingMore" @click="loadMore">{{ loadingMore ? '正在加载…' : '加载更多' }}</button>
        <p v-else-if="results.length > PAGE" class="f-total">已经到底了</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import toast from '@/utils/toast.js'
import { useRouter } from 'vue-router'

import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
const auth = useAuthStore()
const tab = ref('following')
const following = ref([])
const followers = ref([])
const q = ref('')
const results = ref([])
const searched = ref(false)
const listsLoaded = ref(false)
const listError = ref(false)
const searching = ref(false)
const searchError = ref(false)
const searchTotal = ref(0)
const hasMore = ref(false)
const loadingMore = ref(false)
const moreError = ref(false)
const toggling = ref(new Set())
const PAGE = 20
let searchKw = ''
let searchSeq = 0

const meId = () => auth.user?.id

const load = async () => {
  if (!auth.isLogin) { router.push('/login'); return }
  try {
    const [f1, f2] = await Promise.all([
      api.get('/users/' + meId() + '/following'),
      api.get('/users/' + meId() + '/followers'),
    ])
    following.value = f1.data
    followers.value = f2.data
    listsLoaded.value = true
    listError.value = false
  } catch (e) { listError.value = true }
}

const switchTab = (t) => { tab.value = t; if (t !== 'discover') load() }

const search = async () => {
  const kw = q.value.trim()
  if (!kw) { toast.warning('请输入关键词'); return }
  const seq = ++searchSeq
  searching.value = true
  searchError.value = false
  moreError.value = false
  try {
    const res = await api.get('/users/search?q=' + encodeURIComponent(kw) + '&offset=0&limit=' + PAGE)
    if (seq !== searchSeq) return
    searchKw = kw
    results.value = res.data.items || []
    searchTotal.value = res.data.total ?? results.value.length
    hasMore.value = !!res.data.has_more
    searched.value = true
  } catch (e) {
    if (seq !== searchSeq) return
    // 失败明说，不装成「没有找到」
    searchError.value = true
    searched.value = false
  } finally { if (seq === searchSeq) searching.value = false }
}

const loadMore = async () => {
  if (loadingMore.value || !hasMore.value) return
  loadingMore.value = true
  moreError.value = false
  try {
    const res = await api.get('/users/search?q=' + encodeURIComponent(searchKw)
      + '&offset=' + results.value.length + '&limit=' + PAGE)
    const seen = new Set(results.value.map(u => u.id))
    results.value = results.value.concat((res.data.items || []).filter(u => !seen.has(u.id)))
    searchTotal.value = res.data.total ?? searchTotal.value
    hasMore.value = !!res.data.has_more
  } catch (e) { moreError.value = true } // 旧结果留着，可重试
  finally { loadingMore.value = false }
}

const toggle = async (u) => {
  if (toggling.value.has(u.id)) return // 防连点把关注来回切
  toggling.value = new Set(toggling.value).add(u.id)
  const before = u.is_following
  try {
    const res = await api.post('/follows/toggle', { user_id: u.id })
    u.is_following = res.data.following
    if (!u.is_following && tab.value === 'following') {
      following.value = following.value.filter(x => x.id !== u.id)
    }
  } catch (e) {
    u.is_following = before // 失败回滚，不假装切了
    toast.error(e.response?.data?.error || '操作失败')
  } finally {
    const next = new Set(toggling.value); next.delete(u.id); toggling.value = next
  }
}

const goUser = (id) => { router.push('/zhiyu/user/' + id) }
const openChat = (id) => { router.push('/zhiyu/messages?with=' + id) }

onMounted(load)
</script>

<style scoped>
.friends-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 18px 60px; }
.page-title { font-size: var(--title-lg); font-weight: 800; color: var(--text1); margin: 0 0 18px; }
.f-tabs { display: flex; gap: var(--sp-2); margin-bottom: var(--sp-4); }
.f-tab {
  padding: var(--sp-2) 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: var(--fs-md); transition: all .18s;
}
.f-tab.on {
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; border-color: transparent; font-weight: 600;
}
.f-list { display: flex; flex-direction: column; gap: 10px; }
.f-total { margin: 0; font-size: var(--fs-sm); color: var(--text2); text-align: center; }
.f-error { text-align: center; padding: 28px 0; color: var(--text2); font-size: 14px; }
.f-error p { margin: 0 0 12px; }
.more-btn {
  align-self: center; padding: 9px 26px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1);
  font-size: 13.5px; font-weight: 600;
}
.more-btn:disabled { opacity: .55; cursor: default; }
.follow-btn:disabled, .search-btn:disabled { opacity: .55; cursor: default; }
.f-acts { display: flex; align-items: center; gap: var(--sp-2); flex-shrink: 0; }
.msg-btn {
  padding: 6px var(--sp-3); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: var(--fs-md); transition: all .18s; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
}
.msg-btn .app-ic { width: 15px; height: 15px; }
.msg-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.f-row {
  display: flex; align-items: center; gap: 14px; padding: var(--sp-3) 14px;
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 14px; transition: border-color .18s;
}
.f-row:hover { border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.f-avatar {
  width: 42px; height: 42px; border-radius: 50%; flex-shrink: 0; cursor: pointer;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 17px;
  display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.f-avatar img { width: 100%; height: 100%; object-fit: cover; }
.f-info { flex: 1; min-width: 0; cursor: pointer; }
.f-name { font-size: 14px; font-weight: 700; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.f-id { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; }
.follow-btn {
  padding: 6px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1);
  font-size: 12.5px; font-weight: 600; transition: all .18s; flex-shrink: 0;
}
.follow-btn:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.follow-btn.on {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 42%, transparent);
}
.f-search .search-row { display: flex; gap: 10px; margin-bottom: var(--sp-4); }
.search-input {
  flex: 1; padding: 10px var(--sp-4); border-radius: var(--r-md);
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; outline: none; transition: border-color .18s;
}
.search-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.search-btn {
  padding: 10px 22px; border-radius: var(--r-md); cursor: pointer;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 13.5px; font-weight: 600; border: none; transition: opacity .18s;
}
.search-btn:hover { opacity: .88; }

/* ── P1-2：基础断点 ── */
@media (max-width: 900px) {
  .friends-page { padding-left: 14px; padding-right: 14px; }
  .f-tabs { flex-wrap: wrap; }
  .f-row { gap: 10px; padding: var(--sp-3); }
}
@media (max-width: 480px) {
  .f-id { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .f-acts { gap: 6px; }
  .follow-btn { padding: 6px 14px; }
  .search-row { gap: var(--sp-2); }
  .search-btn { padding: 10px var(--sp-4); }
}
/* 触屏：点按区垫到 44px（P1-27 同款做法，只放大透明 padding，视觉图标不变） */
@media (hover: none) and (pointer: coarse) {
  .f-tab, .follow-btn, .msg-btn, .search-btn, .more-btn { min-height: 44px; }
}
</style>

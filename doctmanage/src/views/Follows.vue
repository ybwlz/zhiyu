<!-- 关注与粉丝（独立列表页，小红书式）：头像 + 名字 + 简介 + 关注按钮；
     tab：关注 / 粉丝 / 推荐。?user=<key> 看某人的列表（默认自己），?tab= 初始 tab -->
<template>
  <div class="follows-page">
    <div class="fw-head">
      <button class="fw-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="fw-title">{{ownerName ? $t('{a}的关注与粉丝', { a: ownerName }) : $t('关注与粉丝')}}</h1>
    </div>

    <div class="fw-tabs" role="tablist">
      <button type="button" class="fw-tab" :class="{ on: tab === 'following' }" @click="switchTab('following')">{{ $t('关注 {a}', { a: followingTotal }) }}</button>
      <button type="button" class="fw-tab" :class="{ on: tab === 'followers' }" @click="switchTab('followers')">{{ $t('粉丝 {a}', { a: followersTotal }) }}</button>
      <button type="button" class="fw-tab" :class="{ on: tab === 'recommended' }" @click="switchTab('recommended')">{{ $t('推荐') }}</button>
    </div>

    <div v-if="tab !== 'recommended'" class="fw-search">
      <AppIcon name="search" />
      <input v-model="q" type="search" :aria-label="$t('搜索昵称或用户名')" :placeholder="$t('搜索昵称或用户名…')" />
      <button v-if="q" class="fw-clear" type="button" @click="q = ''" :aria-label="$t('清空搜索')">×</button>
    </div>
    <p v-else class="fw-rec-hint">{{ $t('根据公开笔记与粉丝数，为你推荐值得关注的人') }}</p>
    <p v-if="tab !== 'recommended' && q.trim() && hasMore" class="fw-rec-hint">{{ $t('先在已加载的 {a} 人里找，还有 {b} 人没加载，加载更多后找得更全', { a: current.length, b: remaining }) }}</p>

    <div v-if="loading" class="center">{{ $t('加载中…') }}</div>
    <template v-else>
      <EmptyState v-if="loadError && tab !== 'recommended'" icon="refresh" :title="$t('列表没加载出来')" :text="loadError" :cta-text="$t('重新加载')" @cta="loadLists" />
      <EmptyState v-else-if="tab !== 'recommended' && q.trim() && !filtered.length" icon="search" :title="$t('没有找到「{a}」', { a: q.trim() })" :text="!isOwner ? $t('这个列表里没有这个名字，换个关键词或清除搜索看看全部') : (tab === 'following' ? $t('你关注的人里没有这个名字，换个关键词或清除搜索看看全部') : $t('你的粉丝里没有这个名字，换个关键词或清除搜索看看全部'))" :cta-text="$t('清除搜索')" @cta="q = ''" />
      <EmptyState v-else-if="tab === 'following' && !filtered.length" icon="users" :title="isOwner ? $t('还没有关注任何人') : $t('TA 还没有关注任何人')" :text="isOwner ? $t('去「推荐」里找找感兴趣的人吧') : ''" :cta-text="isOwner ? $t('看看推荐') : ''" @cta="switchTab('recommended')" />
      <EmptyState v-else-if="tab === 'followers' && !filtered.length" icon="users" :title="isOwner ? $t('还没有粉丝') : $t('TA 还没有粉丝')" :text="isOwner ? $t('多发笔记，慢慢会有人关注你') : ''" />
      <EmptyState v-else-if="tab === 'recommended' && recError" icon="refresh" :title="$t('推荐没加载出来')" :text="recError" :cta-text="$t('重新加载')" @cta="loadRecommended" />
      <EmptyState v-else-if="tab === 'recommended' && !recommended.length" icon="users" :title="$t('暂无推荐')" :text="$t('等你多读多写，推荐会慢慢出现')" />
      <div v-else class="fw-list">
        <div v-for="u in filtered" :key="u.id" class="fw-row" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u)" @keydown.space.prevent.self="goUser(u)" @click="goUser(u)">
          <span class="fw-avatar"><img loading="lazy" decoding="async" v-if="u.avatar" :src="u.avatar" alt="" /><span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span></span>
          <span class="fw-info">
            <span class="fw-name">{{ u.nickname || u.username }}</span>
            <span class="fw-bio">{{u.bio || ('@' + u.username + (u.points ? $t('· 知屿币 {a}', { a: u.points }): ''))}}</span>
          </span>
          <button v-if="!u.is_me" type="button" class="fw-follow" :class="{ on: u.is_following }" :disabled="followBusy === u.id" :aria-label="(u.is_following ? $t('取消关注') : $t('关注')) + (u.nickname || u.username)" @click.stop="toggleFollow(u)">
            {{tab === 'followers' ? (u.is_following ? $t('已关注') : $t('回关')) : (u.is_following ? $t('已关注') : $t('+ 关注'))}}
          </button>
        </div>
      </div>
      <div v-if="tab !== 'recommended' && hasMore" class="fw-more-wrap">
        <button type="button" class="fw-more" :disabled="moreLoading" @click="loadMore">{{ moreLoading ? $t('加载中…') : $t('加载更多（还剩 {a} 人）', { a: remaining }) }}</button>
      </div>
      <p v-if="moreError" class="fw-more-err">{{ $t('下一页没加载出来') }} <button type="button" @click="loadMore">{{ $t('重试') }}</button></p>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const tab = ref(['following', 'followers', 'recommended'].includes(route.query.tab) ? route.query.tab : 'following')
const ownerId = ref(null)
const ownerName = ref('')
const following = ref([])
const followers = ref([])
const recommended = ref([])
const recLoaded = ref(false)
const q = ref('')
const loading = ref(true)
const loadError = ref('')
const recError = ref('')
const followBusy = ref(null)
const confirming = ref(new Set()) // 确认框期间锁行防双击叠确认
const followingTotal = ref(0) // 真总数（服务端 X-Total-Count）
const followersTotal = ref(0)
const PAGE_SIZE = 100
const nextOffset = ref({ following: 0, followers: 0 }) // 下一页起点（删行时同步回退，翻页不跳人）
const moreLoading = ref(false)
const moreError = ref(false)
const currentTotal = computed(() => (tab.value === 'following' ? followingTotal.value : followersTotal.value))
const hasMore = computed(() => tab.value !== 'recommended' && current.value.length < currentTotal.value)
const remaining = computed(() => Math.max(0, currentTotal.value - current.value.length))
const isOwner = computed(() => !!auth.user?.id && ownerId.value === auth.user.id)

const current = computed(() => (tab.value === 'following' ? following.value : tab.value === 'followers' ? followers.value : recommended.value))
const filtered = computed(() => {
  const query = q.value.trim().toLowerCase()
  if (!query) return current.value
  return current.value.filter((u) => ((u.nickname || '') + ' ' + (u.username || '')).toLowerCase().includes(query))
})

const resolveOwner = async () => {
  const key = route.query.user
  if (!key) {
    if (!auth.isLogin) { router.push('/login'); return false }
    ownerId.value = auth.user.id
    ownerName.value = ''
    return true
  }
  try {
    const r = await api.get('/users/by-key/' + encodeURIComponent(key))
    ownerId.value = r.data.id
    ownerName.value = r.data.nickname || r.data.username || ''
    return true
  } catch (e) {
    toast.error(tr('用户不存在'))
    router.push('/zhiyu/learn')
    return false
  }
}

const loadLists = async () => {
  loading.value = true
  loadError.value = ''
  try {
    const [f1, f2] = await Promise.all([
      api.get('/users/' + ownerId.value + '/following?limit=' + PAGE_SIZE + '&offset=0'),
      api.get('/users/' + ownerId.value + '/followers?limit=' + PAGE_SIZE + '&offset=0'),
    ])
    following.value = f1.data
    followers.value = f2.data
    nextOffset.value = { following: f1.data.length, followers: f2.data.length }
    moreError.value = false
    followingTotal.value = Number(f1.headers?.['x-total-count'] ?? f1.data.length)
    followersTotal.value = Number(f2.headers?.['x-total-count'] ?? f2.data.length)
  } catch (e) {
    // 以前失败就清空列表：看着像「还没有关注任何人」，其实是没加载出来
    loadError.value = tr('可能是网络不通，你的关注和粉丝都在，重新加载看看。')
  }
  loading.value = false
}

// 超过一页的人续拉下一页（此前列表硬顶 200 人，200 名之后的人
// 永远看不到也搜不到）；按 id 去重，翻页期间有人新关注也不重行
const loadMore = async () => {
  if (moreLoading.value || !hasMore.value) return
  const which = tab.value
  moreLoading.value = true
  moreError.value = false
  try {
    const r = await api.get('/users/' + ownerId.value + '/' + which +
      '?limit=' + PAGE_SIZE + '&offset=' + nextOffset.value[which])
    const list = which === 'following' ? following : followers
    const seen = new Set(list.value.map((x) => x.id))
    list.value = list.value.concat((r.data || []).filter((x) => !seen.has(x.id)))
    nextOffset.value[which] += (r.data || []).length
    const total = Number(r.headers?.['x-total-count'])
    if (Number.isFinite(total)) {
      if (which === 'following') followingTotal.value = total
      else followersTotal.value = total
    }
    if (!(r.data || []).length) { // 服务端说没有了：总数对齐已加载，不留假「还剩」
      if (which === 'following') followingTotal.value = list.value.length
      else followersTotal.value = list.value.length
    }
  } catch (e) { moreError.value = true }
  moreLoading.value = false
}

const loadRecommended = async () => {
  if (recLoaded.value) return
  recError.value = ''
  try {
    const r = await api.get('/users/recommended')
    recommended.value = r.data
    recLoaded.value = true
  } catch (e) { recError.value = tr('可能是网络不通，重新加载看看。') }
}

const switchTab = (t) => {
  tab.value = t
  q.value = ''
  if (route.query.tab !== t) router.replace({ query: { ...route.query, tab: t } })
  if (t === 'recommended') loadRecommended()
}

// 关注状态跨 tab 同步：三份列表独立对象，只改被点行会在别的 tab
// 显示反状态，再点就是反向操作
const syncFollowState = (uid, state) => {
  for (const list of [following, followers, recommended]) {
    const row = list.value.find((x) => x.id === uid)
    if (row) row.is_following = state
  }
}

const toggleFollow = async (u) => {
  if (!auth.isLogin) { toast.warning(tr('登录后就能关注了')); router.push({ path: '/login', query: { redirect: route.fullPath } }); return }
  if (followBusy.value || confirming.value.has(u.id)) return // 开关式接口：连点两次等于没关注，处理中锁住
  if (u.is_following) {
    confirming.value = new Set(confirming.value).add(u.id)
    try {
      await confirmDialog(tr('确定取消关注「{a}」吗？', { a: (u.nickname || u.username) }), tr('取消关注'),
        { confirmButtonText: tr('取消关注'), cancelButtonText: tr('再想想'), type: 'warning' })
    } catch (e) { return } finally {
      const n = new Set(confirming.value); n.delete(u.id); confirming.value = n
    }
  }
  followBusy.value = u.id
  try {
    const res = await api.post('/follows/toggle', { user_id: u.id })
    u.is_following = res.data.following
    syncFollowState(u.id, u.is_following)
    toast.success(u.is_following ? tr('已关注') : tr('已取消关注'))
    // 只有看自己的关注列表时取关才删行；看别人的列表，行代表对方的关注，不动
    if (!u.is_following && tab.value === 'following' && isOwner.value) {
      following.value = following.value.filter((x) => x.id !== u.id)
      followingTotal.value = Math.max(0, followingTotal.value - 1)
      nextOffset.value.following = Math.max(0, nextOffset.value.following - 1)
    }
  } catch (e) { toast.error(e.response?.data?.error || tr('操作失败')) }
  followBusy.value = null
}

const goUser = (u) => {
  const k = u.public_id || u.id
  if (k) router.push('/zhiyu/user/' + k)
}

watch(() => route.query.tab, (t) => { if (['following', 'followers', 'recommended'].includes(t)) switchTab(t) })

onMounted(async () => {
  if (!(await resolveOwner())) return
  await loadLists()
  if (tab.value === 'recommended') loadRecommended()
})
</script>

<style scoped>
.follows-page { max-width: var(--content-wide); margin: 0 auto; padding: var(--page-pad-top) 18px 40px; box-sizing: border-box; }
.fw-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.fw-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.fw-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); }
/* tab：单行不换行（横向可滑），选中只变底色/文字色，尺寸与未选中完全一致 */
.fw-tabs { display: flex; gap: var(--sp-2); flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-bottom: 14px; }
.fw-tabs::-webkit-scrollbar { display: none; }
/* 切换条：暖纸扁平——未选中透明无边框，选中只变铜棕底色/文字色（仿主页 .tab，不做白卡片） */
.fw-tab {
  flex: 0 0 auto; padding: var(--sp-2) 18px; border-radius: 999px; cursor: pointer;
  border: none; background: transparent;
  color: var(--text2); font-size: 13.5px; font-weight: var(--fw-semi); white-space: nowrap; transition: background .18s, color .18s;
}
.fw-tab.on { background: color-mix(in srgb, var(--brand-1) 14%, transparent); color: var(--brand-1); }
/* 搜索框：暖纸扁平——透明底 + 细边框，不做白卡片 */
.fw-search {
  display: flex; align-items: center; gap: var(--sp-2);
  padding: var(--sp-2) var(--sp-3); border-radius: 10px; border: 1px solid var(--border);
  background: transparent; margin-bottom: var(--sp-3); transition: border-color .18s;
}
.fw-search:focus-within { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.fw-search .app-ic { width: 14px; height: 14px; color: var(--text2); flex-shrink: 0; }
.fw-search input { flex: 1; min-width: 0; border: none; background: none; outline: none; font-size: var(--fs-md); color: var(--text1); }
.fw-search input::placeholder { color: var(--text2); }
.fw-clear { border: none; background: none; color: var(--text2); cursor: pointer; font-size: var(--fs-base); line-height: 1; padding: 2px var(--sp-1); }
.fw-rec-hint { margin: 0 2px var(--sp-3); font-size: var(--fs-sm); color: var(--text2); }
/* 列表行铺平（批次12-12）：不做白卡片墙，行直接铺暖纸底、行间细分隔线；行距收紧 */
.fw-list { display: flex; flex-direction: column; }
.fw-row {
  display: flex; align-items: center; gap: 10px; padding: 10px 2px;
  border-bottom: 1px solid var(--hairline, var(--border));
  cursor: pointer; transition: background .15s;
}
.fw-row:hover { background: color-mix(in srgb, var(--brand-1) 5%, transparent); }
.fw-avatar {
  width: 42px; height: 42px; border-radius: 50%; flex-shrink: 0;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 18px;
  display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.fw-avatar img { width: 100%; height: 100%; object-fit: cover; }
.fw-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.fw-name { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.fw-bio { font-size: 12.5px; color: var(--text2); line-height: 1.45; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.fw-follow {
  flex-shrink: 0; padding: 6px var(--sp-4); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1);
  font-size: 12.5px; font-weight: var(--fw-semi); transition: background .18s; white-space: nowrap;
}
.fw-follow:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.fw-follow.on {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 42%, transparent);
}
.center { text-align: center; color: var(--text2); padding: 28px 0; }
.fw-more-wrap { display: flex; justify-content: center; padding: 14px 0 4px; }
.fw-more {
  min-height: 40px; padding: 8px 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px;
}
.fw-more:hover:not(:disabled) { border-color: var(--brand-1); color: var(--brand-1); }
.fw-more:disabled { opacity: .6; cursor: default; }
.fw-more-err { text-align: center; color: var(--text2); font-size: 13px; margin: 8px 0 0; }
.fw-more-err button { border: none; background: none; color: var(--brand-1); font-weight: var(--fw-semi); cursor: pointer; padding: 4px 2px; }
@media (max-width: 480px) {
  .follows-page { padding-left: 14px; padding-right: 14px; }
  .fw-row { gap: 10px; padding: 10px 2px; }
  .fw-avatar { width: 40px; height: 40px; }
  .fw-follow { padding: 6px 14px; }
}
@media (hover: none) and (pointer: coarse) {
  .fw-back, .fw-tab, .fw-follow { min-height: 44px; }
  .fw-back { min-width: 44px; }
}
/* ── 宽屏放宽（批次12-12，与主页断点对齐）：≥1440px 放宽一档并双列、≥1760px 再放宽一档。
     容器与每日简报同节奏（--content-wide 880px）。
     注意：这段必须放在样式最后——.fw-list 基样式在文件前半段，同权重的媒体查询放前面会被基样式盖掉 ── */
@media (min-width: 1440px) {
  .follows-page { max-width: 1120px; }
  .fw-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--sp-8); }
}
@media (min-width: 1760px) {
  .follows-page { max-width: 1360px; }
}
</style>

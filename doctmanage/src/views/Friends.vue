<template>
  <div class="friends-page">
    <h2 class="page-title">{{ $t('好友 · 关注') }}</h2>

    <div class="f-tabs" ref="tabsEl">
      <button class="f-tab" :class="{ on: tab === 'friends' }" @click="switchTab('friends')">{{ $t('好友') }}<template v-if="friendsLoaded"> ({{ acceptedFriends.length }})</template><span v-if="incoming.length" class="f-badge">{{ incoming.length }}</span></button>
      <button class="f-tab" :class="{ on: tab === 'following' }" @click="switchTab('following')">{{ $t('我的关注') }}<template v-if="listsLoaded"> ({{ followingTotal }})</template></button>
      <button class="f-tab" :class="{ on: tab === 'followers' }" @click="switchTab('followers')">{{ $t('我的粉丝') }}<template v-if="listsLoaded"> ({{ followersTotal }})</template></button>
      <button class="f-tab" :class="{ on: tab === 'discover' }" @click="switchTab('discover')">{{ $t('发现用户') }}</button>
    </div>


    <div v-if="listWarn" class="f-warn">{{ $t('刷新没成功，下面还是上次的列表') }} <button type="button" @click="refreshCurrent">{{ $t('重试') }}</button></div>

    <!-- 好友与好友请求 -->
    <div v-if="tab === 'friends'" class="f-list">
      <div v-if="friendError && !friendsLoaded" class="f-error">
        <p>{{ $t('好友没加载出来，可能是网络问题') }}</p>
        <button type="button" class="more-btn" @click="loadFriends">{{ $t('重新加载') }}</button>
      </div>
      <template v-else>
        <h3 class="f-sec">{{ $t('好友请求') }}<template v-if="incoming.length">（{{ incoming.length }}）</template></h3>
        <p v-if="!incoming.length" class="f-none">{{ $t('没有新的好友请求') }}</p>
        <div v-for="u in incoming" :key="'in-' + u.id" class="f-row">
          <div class="f-avatar" aria-hidden="true" @click="goUser(u.other_public_id || u.other_id)"><img loading="lazy" decoding="async" v-if="u.avatar && !brokenAvatars.has(u.username)" :src="u.avatar" @error="brokenAvatars.add(u.username)" alt="" /><span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span></div>
          <div class="f-info" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u.other_public_id || u.other_id)" @keydown.space.prevent.self="goUser(u.other_public_id || u.other_id)" @click="goUser(u.other_public_id || u.other_id)">
            <div class="f-name">{{ u.nickname || u.username }}</div>
            <div v-if="u.username" class="f-id">{{ $t('@{a} 想加你为好友', { a: u.username }) }}</div>
          </div>
          <div class="f-acts">
            <button class="follow-btn sm" :disabled="responding.has(u.id)" @click="respond(u, 'reject')">{{ $t('拒绝') }}</button>
            <button class="follow-btn sm on" :disabled="responding.has(u.id)" @click="respond(u, 'accept')">{{responding.has(u.id) ? $t('处理中…') : $t('同意')}}</button>
          </div>
        </div>
        <h3 class="f-sec">{{ $t('我的好友') }}<template v-if="friendsLoaded">（{{ acceptedFriends.length }}）</template></h3>
        <EmptyState v-if="friendsLoaded && !acceptedFriends.length" icon="users" :title="$t('还没有好友')" :text="$t('去「发现用户」找找吧')" :cta-text="$t('去发现用户')" @cta="switchTab('discover')" />
        <div v-for="u in acceptedFriends" :key="'fr-' + u.id" class="f-row">
          <div class="f-avatar" aria-hidden="true" @click="goUser(u.other_public_id || u.other_id)"><img loading="lazy" decoding="async" v-if="u.avatar && !brokenAvatars.has(u.username)" :src="u.avatar" @error="brokenAvatars.add(u.username)" alt="" /><span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span></div>
          <div class="f-info" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u.other_public_id || u.other_id)" @keydown.space.prevent.self="goUser(u.other_public_id || u.other_id)" @click="goUser(u.other_public_id || u.other_id)">
            <div class="f-name">{{ u.remark || u.nickname || u.username }}</div>
            <div v-if="u.username" class="f-id"><template v-if="u.remark">{{ u.nickname || u.username }} · </template>@{{ u.username }}</div>
          </div>
          <div class="f-acts">
            <button class="msg-btn sm" :data-tip="$t('消息')" :aria-label="$t('给{a}发消息', { a: (u.remark || u.nickname || u.username) })" @click="openChat(u.other_public_id || u.other_id)"><AppIcon name="mail" /></button>
            <button class="follow-btn sm" @click="router.push('/zhiyu/friends/remark/' + u.id)">{{u.remark ? $t('改备注') : $t('备注')}}</button>
            <button class="follow-btn sm danger" :disabled="removing.has(u.id)" @click="removeFriend(u)">{{ $t('删好友') }}</button>
          </div>
        </div>
        <template v-if="outgoing.length">
          <h3 class="f-sec">{{ $t('我发出的申请（{a}）', { a: outgoing.length }) }}</h3>
          <div v-for="u in outgoing" :key="'out-' + u.id" class="f-row">
            <div class="f-avatar" aria-hidden="true" @click="goUser(u.other_public_id || u.other_id)"><img loading="lazy" decoding="async" v-if="u.avatar && !brokenAvatars.has(u.username)" :src="u.avatar" @error="brokenAvatars.add(u.username)" alt="" /><span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span></div>
            <div class="f-info" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u.other_public_id || u.other_id)" @keydown.space.prevent.self="goUser(u.other_public_id || u.other_id)" @click="goUser(u.other_public_id || u.other_id)">
              <div class="f-name">{{ u.nickname || u.username }}</div>
              <div v-if="u.username" class="f-id">{{ $t('@{a} · 申请中，等对方同意', { a: u.username }) }}</div>
            </div>
            <div class="f-acts">
              <button class="follow-btn sm" :disabled="removing.has(u.id)" @click="withdrawRequest(u)">{{ $t('撤回申请') }}</button>
            </div>
          </div>
        </template>
      </template>
    </div>

    <div v-else-if="listError && tab !== 'discover' && tab !== 'friends'" class="f-error">
      <p>{{ $t('关注和粉丝没加载出来，可能是网络问题') }}</p>
      <button type="button" class="more-btn" @click="load">{{ $t('重新加载') }}</button>
    </div>
    <!-- 我的关注 -->
    <div v-else-if="tab === 'following'" class="f-list">
      <EmptyState v-if="!following.length" icon="users" :title="$t('还没有关注任何人')" :text="$t('去「发现用户」找找吧')" :cta-text="$t('去发现用户')" @cta="switchTab('discover')" />
      <div v-for="u in following" :key="u.id" class="f-row">
        <div class="f-avatar" aria-hidden="true" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <img loading="lazy" decoding="async" v-if="u.avatar && !brokenAvatars.has(u.username)" :src="u.avatar" @error="brokenAvatars.add(u.username)" alt="" />
          <span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
        </div>
        <div class="f-info" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u.other_public_id || u.public_id || u.other_id || u.id)" @keydown.space.prevent.self="goUser(u.other_public_id || u.public_id || u.other_id || u.id)" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <div class="f-name">{{ u.nickname || u.username }}</div>
          <div class="f-id">{{ $t('@{a} · 知屿币 {b}', { a: u.username, b: u.points ?? 0 }) }}</div>
        </div>
        <div class="f-acts">
          <button class="msg-btn sm" :data-tip="$t('消息')" :aria-label="$t('给{a}发消息', { a: (u.nickname || u.username) })" @click="openChat(u.other_public_id || u.public_id || u.other_id || u.id)"><AppIcon name="mail" /></button>
          <button class="follow-btn sm on" :disabled="toggling.has(u.id)" @click="toggle(u)">{{ $t('已关注') }}</button>
        </div>
      </div>
      <button v-if="following.length < followingTotal" type="button" class="more-btn" :disabled="followMoreLoading" @click="loadMoreFollow('following')">{{ followMoreLoading ? $t('正在加载…') : $t('加载更多（还剩 {a} 人）', { a: followingTotal - following.length }) }}</button>
    </div>

    <!-- 我的粉丝 -->
    <div v-else-if="tab === 'followers'" class="f-list">
      <EmptyState v-if="!followers.length" icon="users" :title="$t('还没有粉丝')" />
      <div v-for="u in followers" :key="u.id" class="f-row">
        <div class="f-avatar" aria-hidden="true" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <img loading="lazy" decoding="async" v-if="u.avatar && !brokenAvatars.has(u.username)" :src="u.avatar" @error="brokenAvatars.add(u.username)" alt="" />
          <span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
        </div>
        <div class="f-info" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u.other_public_id || u.public_id || u.other_id || u.id)" @keydown.space.prevent.self="goUser(u.other_public_id || u.public_id || u.other_id || u.id)" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
          <div class="f-name">{{ u.nickname || u.username }}</div>
          <div class="f-id">{{ $t('@{a} · 知屿币 {b}', { a: u.username, b: u.points ?? 0 }) }}</div>
        </div>
        <div class="f-acts">
          <button class="msg-btn sm" :data-tip="$t('消息')" :aria-label="$t('给{a}发消息', { a: (u.nickname || u.username) })" @click="openChat(u.other_public_id || u.public_id || u.other_id || u.id)"><AppIcon name="mail" /></button>
          <button v-if="!u.is_me" class="follow-btn sm" :class="{ on: u.is_following }" :disabled="toggling.has(u.id)" @click="toggle(u)">{{u.is_following ? $t('已关注') : $t('回关')}}</button>
        </div>
      </div>
      <button v-if="followers.length < followersTotal" type="button" class="more-btn" :disabled="followMoreLoading" @click="loadMoreFollow('followers')">{{ followMoreLoading ? $t('正在加载…') : $t('加载更多（还剩 {a} 人）', { a: followersTotal - followers.length }) }}</button>
    </div>

    <!-- 发现用户 -->
    <div v-else class="f-search">
      <div class="search-row">
        <input v-model="q" class="search-input" :aria-label="$t('输入 ID（@用户名）或昵称搜索用户')" :placeholder="$t('输入 ID（@用户名）或昵称搜索用户')" @keydown="onSearchKey" @input="onSearchInput" />
        <button class="search-btn" :disabled="searching" @click="search">{{searching ? $t('正在找…') : $t('搜索')}}</button>
      </div>
      <div v-if="searchError && !searched" class="f-error">
        <p>{{searchErrorMsg || $t('搜索没成功，可能是网络问题')}}</p>
        <button type="button" class="more-btn" @click="search">{{ $t('重新搜索') }}</button>
      </div>
      <div v-if="searchWarn" class="f-warn">{{ $t('这次搜索没成功，下面还是上次的结果') }} <button type="button" @click="search">{{ $t('重试') }}</button></div>
      <div v-if="searched" class="f-list">
        <p v-if="results.length" class="f-total">{{ $t('共 {a} 人', { a: searchTotal }) }}</p>
        <EmptyState v-if="!results.length" icon="search" :title="$t('没有找到相关用户')" :text="$t('换个 ID 或昵称再试试')" />
        <div v-for="u in results" :key="u.id" class="f-row">
          <div class="f-avatar" aria-hidden="true" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
            <img loading="lazy" decoding="async" v-if="u.avatar && !brokenAvatars.has(u.username)" :src="u.avatar" @error="brokenAvatars.add(u.username)" alt="" />
            <span v-else>{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
          </div>
          <div class="f-info" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: (u.nickname || u.username) })" @keydown.enter.prevent.self="goUser(u.other_public_id || u.public_id || u.other_id || u.id)" @keydown.space.prevent.self="goUser(u.other_public_id || u.public_id || u.other_id || u.id)" @click="goUser(u.other_public_id || u.public_id || u.other_id || u.id)">
            <div class="f-name">{{ u.nickname || u.username }}</div>
            <div class="f-id">{{ $t('@{a} · 知屿币 {b}', { a: u.username, b: u.points ?? 0 }) }}</div>
          </div>
          <div class="f-acts">
            <button class="msg-btn sm" :data-tip="$t('消息')" :aria-label="$t('给{a}发消息', { a: (u.nickname || u.username) })" @click="openChat(u.other_public_id || u.public_id || u.other_id || u.id)"><AppIcon name="mail" /></button>
            <button v-if="!u.is_me && friendStateOf(u) === 'accepted'" class="follow-btn sm on" disabled>{{ $t('已是好友') }}</button>
            <button v-else-if="!u.is_me && friendStateOf(u) === 'outgoing'" class="follow-btn sm" disabled>{{ $t('申请中') }}</button>
            <button v-else-if="!u.is_me && friendStateOf(u) === 'incoming'" class="follow-btn sm on" @click="switchTab('friends')">{{ $t('待你处理') }}</button>
            <button v-else-if="!u.is_me" class="follow-btn sm" :disabled="requesting.has(u.id)" @click="requestFriend(u)">{{requesting.has(u.id) ? $t('发送中…') : $t('+ 加好友')}}</button>
            <button v-if="!u.is_me" class="follow-btn sm" :class="{ on: u.is_following }" :disabled="toggling.has(u.id)" @click="toggle(u)">{{u.is_following ? $t('已关注') : $t('+ 关注')}}</button>
          </div>
        </div>
        <div v-if="moreError" class="f-error">
          <p>{{ $t('后面的人没加载出来，上面这些还在') }}</p>
          <button type="button" class="more-btn" @click="loadMore">{{ $t('再试一次') }}</button>
        </div>
        <button v-else-if="hasMore" type="button" class="more-btn" :disabled="loadingMore" @click="loadMore">{{loadingMore ? $t('正在加载…') : $t('加载更多')}}</button>
        <p v-else-if="results.length > PAGE" class="f-total">{{ $t('已经到底了') }}</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, computed, onMounted, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { confirmDialog } from '@/utils/confirm.js'
import toast from '@/utils/toast.js'
import { useRouter } from 'vue-router'

import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const TABS = ['friends', 'following', 'followers', 'discover']
const tab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'following')
const following = ref([])
const followers = ref([])
const followingTotal = ref(0) // 真总数（列表本身最多回 200 人，tab 不拿上限冒充）
const followersTotal = ref(0)
const q = ref('')
const results = ref([])
const searched = ref(false)
const listsLoaded = ref(false)
const listError = ref(false)
const searching = ref(false)
const searchError = ref(false)
const searchErrorMsg = ref('') // 后端原话（关键词太长等），不一律报网络问题
const searchWarn = ref(false) // 重搜失败留旧结果明说
const searchTotal = ref(0)
const hasMore = ref(false)
const loadingMore = ref(false)
const moreError = ref(false)
const toggling = ref(new Set())
const confirming = ref(new Set()) // 确认框打开期间锁行，防双击叠两个确认执行两次
const friendList = ref([])
const incoming = ref([])
const friendsLoaded = ref(false)
const friendError = ref(false)
const listWarn = ref(false)
const responding = ref(new Set())
const removing = ref(new Set())
const requesting = ref(new Set())
const brokenAvatars = ref(new Set())
const tabsEl = ref(null)
const acceptedFriends = computed(() => friendList.value.filter(f => f.status === 'accepted'))
const outgoing = computed(() => friendList.value.filter(f => f.status === 'pending' && f.direction === 'outgoing'))
const friendStateOf = (u) => {
  const f = friendList.value.find(x => x.other_id === u.id)
  if (!f) return ''
  return f.status === 'accepted' ? 'accepted' : (f.status === 'pending' ? (f.direction || '') : '')
}
const PAGE = 20
let searchKw = ''
let searchSeq = 0
// 列表请求序号：慢请求回来不许盖掉刚做完的删好友/取关/发申请
//（本地操作会推进序号，在途的旧响应回来直接丢弃）
let listSeq = 0
let friendsSeq = 0
const FOLLOW_PAGE = 100
const followNextOffset = ref({ following: 0, followers: 0 })
const followMoreLoading = ref(false)

const meId = () => auth.user?.id

const load = async () => {
  if (!auth.isLogin) { router.push('/login'); return }
  const seq = ++listSeq
  try {
    const [f1, f2] = await Promise.all([
      api.get('/users/' + meId() + '/following?limit=' + FOLLOW_PAGE + '&offset=0'),
      api.get('/users/' + meId() + '/followers?limit=' + FOLLOW_PAGE + '&offset=0'),
    ])
    if (seq !== listSeq) return
    following.value = f1.data
    followers.value = f2.data
    followNextOffset.value = { following: f1.data.length, followers: f2.data.length }
    followingTotal.value = Number(f1.headers?.['x-total-count'] ?? f1.data.length)
    followersTotal.value = Number(f2.headers?.['x-total-count'] ?? f2.data.length)
    listsLoaded.value = true
    listError.value = false
    listWarn.value = false
  } catch (e) {
    if (seq !== listSeq) return
    // 刷新失败留旧列表明说，不整页变报错把人赶走
    if (listsLoaded.value) listWarn.value = true
    else listError.value = true
  }
}

// 关注/粉丝超过一页续拉（此前硬顶 200 人，之后的人看不到）
const loadMoreFollow = async (which) => {
  if (followMoreLoading.value) return
  const seq = listSeq
  followMoreLoading.value = true
  try {
    const r = await api.get('/users/' + meId() + '/' + which +
      '?limit=' + FOLLOW_PAGE + '&offset=' + followNextOffset.value[which])
    if (seq !== listSeq) return
    const list = which === 'following' ? following : followers
    const seen = new Set(list.value.map((x) => x.id))
    list.value = list.value.concat((r.data || []).filter((x) => !seen.has(x.id)))
    followNextOffset.value[which] += (r.data || []).length
    const total = Number(r.headers?.['x-total-count'])
    if (Number.isFinite(total)) {
      if (which === 'following') followingTotal.value = total
      else followersTotal.value = total
    }
    if (!(r.data || []).length) {
      if (which === 'following') followingTotal.value = list.value.length
      else followersTotal.value = list.value.length
    }
  } catch (e) { toast.error(tr('下一页没加载出来')) }
  finally { followMoreLoading.value = false }
}

// 窄屏 tab 单行横滑：当前 tab 滚进视野，别让「发现用户」藏在屏外看不见自己在哪
const scrollTabIntoView = () => nextTick(() => {
  tabsEl.value?.querySelector('.f-tab.on')?.scrollIntoView({ inline: 'nearest', block: 'nearest' })
})
const switchTab = (t) => {
  tab.value = t
  scrollTabIntoView()
  // tab 进 URL：刷新/回退/分享深链都落在同一 tab
  if (route.query.tab !== t) router.replace({ query: { ...route.query, tab: t } })
  if (t === 'friends' || t === 'discover') loadFriends(); else load()
}
const refreshCurrent = () => { listWarn.value = false; if (tab.value === 'friends') loadFriends(); else load() }

const loadFriends = async () => {
  if (!auth.isLogin) { router.push('/login'); return }
  const seq = ++friendsSeq
  try {
    const res = await api.get('/friends')
    if (seq !== friendsSeq) return
    friendList.value = res.data.list || []
    incoming.value = res.data.incoming || []
    friendsLoaded.value = true
    friendError.value = false
    listWarn.value = false
  } catch (e) {
    if (seq !== friendsSeq) return
    if (friendsLoaded.value) listWarn.value = true
    else friendError.value = true
  }
}

const respond = async (u, action) => {
  if (responding.value.has(u.id)) return
  responding.value = new Set(responding.value).add(u.id)
  try {
    await api.post('/friends/' + u.id, { action })
    friendsSeq++
    incoming.value = incoming.value.filter(x => x.id !== u.id)
    // 先本地记成好友：刷新失败时好友列表也不装没这个人（六走）
    if (action === 'accept' && !friendList.value.some(x => x.id === u.id)) {
      friendList.value = [...friendList.value, { ...u, status: 'accepted', direction: 'accepted', remark: '' }]
    }
    toast.success(action === 'accept' ? tr('已成为好友') : tr('已拒绝这条申请'))
    loadFriends()
  } catch (e) {
    // 失败留行可重试，不假装处理了；已处理过的刷新对齐
    toast.error(e.response?.data?.error || tr('没处理成功，请重试'))
    if (e.response?.status === 409 || e.response?.status === 404) loadFriends()
  } finally {
    const next = new Set(responding.value); next.delete(u.id); responding.value = next
  }
}

const removeFriend = async (u) => {
  if (removing.value.has(u.id) || confirming.value.has(u.id)) return
  confirming.value = new Set(confirming.value).add(u.id)
  try {
    await confirmDialog(tr('确定删除好友「{a}」吗？', { a: (u.remark || u.nickname || u.username) }), tr('删好友'), { confirmButtonText: tr('删除'), cancelButtonText: tr('取消'), type: 'warning' })
  } catch (e) { return } finally {
    const n = new Set(confirming.value); n.delete(u.id); confirming.value = n
  }
  removing.value = new Set(removing.value).add(u.id)
  try {
    await api.delete('/friends/' + u.id)
    friendsSeq++
    friendList.value = friendList.value.filter(x => x.id !== u.id)
    toast.success(tr('已删除好友'))
  } catch (e) { toast.error(e.response?.data?.error || tr('没删掉，请重试')) }
  finally {
    const next = new Set(removing.value); next.delete(u.id); removing.value = next
  }
}

const withdrawRequest = async (u) => {
  if (removing.value.has(u.id) || confirming.value.has(u.id)) return
  confirming.value = new Set(confirming.value).add(u.id)
  try {
    await confirmDialog(tr('确定撤回发给「{a}」的好友申请吗？', { a: (u.nickname || u.username) }), tr('撤回申请'), { confirmButtonText: tr('撤回申请'), cancelButtonText: tr('再想想'), type: 'warning' })
  } catch (e) { return } finally {
    const n = new Set(confirming.value); n.delete(u.id); confirming.value = n
  }
  removing.value = new Set(removing.value).add(u.id)
  try {
    await api.delete('/friends/' + u.id)
    friendsSeq++
    friendList.value = friendList.value.filter(x => x.id !== u.id)
    toast.success(tr('申请已撤回'))
  } catch (e) {
    toast.error(e.response?.data?.error || tr('没撤回成功，请重试'))
    if (e.response?.status === 404) loadFriends()
  } finally {
    const next = new Set(removing.value); next.delete(u.id); removing.value = next
  }
}

const requestFriend = async (u) => {
  if (requesting.value.has(u.id)) return
  requesting.value = new Set(requesting.value).add(u.id)
  try {
    // 传数字 id：纯数字用户名传过去会被后端当 id，申请发给另一个人
    const res = await api.post('/friends/request', { user_id: u.id })
    friendsSeq++
    toast.success(res.data?.auto_accepted ? tr('对方也申请了你，已成为好友') : tr('好友申请已发送'))
    // 本地先记一笔：按钮立刻变「申请中/已是好友」，不等列表刷新回来才防重复点
    if (!friendList.value.some(x => x.other_id === u.id)) {
      friendList.value = [...friendList.value, {
        id: 'tmp-' + u.id, other_id: u.id,
        status: res.data?.auto_accepted ? 'accepted' : 'pending', direction: 'outgoing',
      }]
    }
    loadFriends()
  } catch (e) {
    toast.error(e.response?.data?.error || tr('申请没发出去，请重试'))
    if (e.response?.status === 409) loadFriends()
  } finally {
    const next = new Set(requesting.value); next.delete(u.id); requesting.value = next
  }
}

// 输入法选词的回车不算搜索；改了词旧结果立刻撤下，
// 不让旧词的结果冒充新词搜到的（六走）
const onSearchKey = (e) => {
  if (e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter') search()
}
const onSearchInput = () => {
  if (searched.value && q.value.trim() !== searchKw) {
    searched.value = false
    results.value = []
    hasMore.value = false
    searchTotal.value = 0
    moreError.value = false
  }
}

const search = async () => {
  const kw = q.value.trim()
  if (!kw) { toast.warning(tr('请输入关键词')); return }
  const seq = ++searchSeq
  searching.value = true
  searchError.value = false
  searchErrorMsg.value = ''
  searchWarn.value = false
  moreError.value = false
  try {
    const res = await api.get('/users/search?q=' + encodeURIComponent(kw) + '&offset=0&limit=' + PAGE)
    if (seq !== searchSeq) return
    searchKw = kw
    results.value = res.data.items || []
    searchTotal.value = res.data.total ?? results.value.length
    hasMore.value = !!res.data.has_more
    searched.value = true
    loadFriends() // 对方已同意/拒绝时按钮状态立刻对齐，不卡「申请中」
  } catch (e) {
    if (seq !== searchSeq) return
    // 失败明说，不装成「没有找到」；已有旧结果留着，不整页抹掉。
    // 后端给了原话（如关键词太长）就说原话，不误报网络问题
    searchErrorMsg.value = e.response?.data?.error || ''
    if (searched.value && !searchErrorMsg.value) searchWarn.value = true
    else if (searched.value) toast.warning(searchErrorMsg.value)
    else searchError.value = true
  } finally { if (seq === searchSeq) searching.value = false }
}

const loadMore = async () => {
  // 新搜索进行中不许续旧词的页：旧结果会串进新列表
  if (loadingMore.value || searching.value || !hasMore.value) return
  const seq = searchSeq // 换词后旧页回来不许串进新结果
  loadingMore.value = true
  moreError.value = false
  try {
    const res = await api.get('/users/search?q=' + encodeURIComponent(searchKw)
      + '&offset=' + results.value.length + '&limit=' + PAGE)
    if (seq !== searchSeq) return
    const seen = new Set(results.value.map(u => u.id))
    results.value = results.value.concat((res.data.items || []).filter(u => !seen.has(u.id)))
    searchTotal.value = res.data.total ?? searchTotal.value
    hasMore.value = !!res.data.has_more
  } catch (e) { if (seq === searchSeq) moreError.value = true } // 旧结果留着，可重试
  finally { loadingMore.value = false }
}

// 关注状态跨 tab 同步：三份列表是独立对象，只改被点行会在别的 tab
// 显示反状态，再点就是反向操作（toggle 语义）
const syncFollowState = (uid, state) => {
  for (const list of [following, followers, results]) {
    const row = list.value.find((x) => x.id === uid)
    if (row) row.is_following = state
  }
}

const toggle = async (u) => {
  const tabAt = tab.value
  if (toggling.value.has(u.id) || confirming.value.has(u.id)) return // 防连点把关注来回切
  // 取关先确认并点名：「已关注」一碰就取关删行，误点找不回来。
  // 关注 tab 里的行默认就是已关注（is_following 可能没回），一并认。
  const wasFollowing = u.is_following || tabAt === 'following'
  if (wasFollowing) {
    confirming.value = new Set(confirming.value).add(u.id)
    try {
      await confirmDialog(tr('确定取消关注「{a}」吗？', { a: (u.remark || u.nickname || u.username) }), tr('取消关注'),
        { confirmButtonText: tr('取消关注'), cancelButtonText: tr('再想想'), type: 'warning' })
    } catch (e) { return } finally {
      const n = new Set(confirming.value); n.delete(u.id); confirming.value = n
    }
  }
  toggling.value = new Set(toggling.value).add(u.id)
  const before = u.is_following
  try {
    // 带期望状态：弱网重试不把刚关注的又取关（六走）
    const res = await api.post('/follows/toggle', { user_id: u.id, following: !wasFollowing })
    listSeq++
    u.is_following = res.data.following
    syncFollowState(u.id, u.is_following)
    if (!u.is_following && tabAt === 'following') {
      following.value = following.value.filter(x => x.id !== u.id)
      followingTotal.value = Math.max(0, followingTotal.value - 1)
      followNextOffset.value.following = Math.max(0, followNextOffset.value.following - 1)
    } else if (u.is_following && tabAt !== 'following' && listsLoaded.value
      && !following.value.some(x => x.id === u.id)) {
      followingTotal.value += 1 // 回关/新关注后 tab 数字立刻对，不等切 tab 刷新
    }
  } catch (e) {
    u.is_following = before // 失败回滚，不假装切了
    toast.error(e.response?.data?.error || tr('操作失败'))
  } finally {
    const next = new Set(toggling.value); next.delete(u.id); toggling.value = next
  }
}

const goUser = (id) => { router.push('/zhiyu/user/' + id) }
const openChat = (id) => { router.push('/zhiyu/messages?with=' + id) }

onMounted(() => { load(); loadFriends(); scrollTabIntoView() })
</script>

<style scoped>
.friends-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 18px 48px; }
.page-title { font-size: 20px; font-weight: var(--fw-xbold); color: var(--text1); margin: 0 0 12px; }
.f-tabs { display: flex; gap: var(--sp-2); margin-bottom: 12px; }
.f-tab {
  min-height: 40px; padding: var(--sp-2) 16px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: var(--fs-md); transition: all .18s;
}
.f-tab.on {
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; border-color: transparent; font-weight: var(--fw-semi);
}
.f-list { display: flex; flex-direction: column; gap: 8px; }
.f-sec { margin: 10px 0 2px; font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); }
.f-sec:first-child { margin-top: 0; }
.f-none { margin: 0; font-size: 13px; color: var(--text2); }
.f-badge { display: inline-flex; align-items: center; justify-content: center; min-width: 18px; height: 18px; padding: 0 5px; margin-left: 6px; border-radius: 999px; background: var(--danger, #e5484d); color: #fff; font-size: 11px; font-weight: var(--fw-bold); vertical-align: 1px; }
.f-warn { display: flex; align-items: center; justify-content: center; gap: 10px; margin-bottom: var(--sp-3); padding: 8px 12px; border-radius: var(--r-md); background: color-mix(in srgb, var(--brand-1) 10%, transparent); color: var(--text2); font-size: 13px; }
.f-warn button { border: none; background: none; color: var(--brand-1); font-weight: var(--fw-semi); cursor: pointer; padding: 4px 2px; }
.follow-btn.danger { border-color: color-mix(in srgb, var(--danger, #e5484d) 55%, transparent); color: var(--danger, #e5484d); }
.f-tabs { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
.f-tabs::-webkit-scrollbar { display: none; }
.f-tab { flex-shrink: 0; white-space: nowrap; }
.f-total { margin: 0; font-size: var(--fs-sm); color: var(--text2); text-align: center; }
.f-error { text-align: center; padding: 20px 0; color: var(--text2); font-size: 14px; }
.f-error p { margin: 0 0 12px; }
.more-btn {
  align-self: center; min-height: 40px; padding: 8px 22px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1);
  font-size: 13.5px; font-weight: var(--fw-semi);
}
.more-btn:disabled { opacity: .55; cursor: default; }
.follow-btn:disabled, .search-btn:disabled { opacity: .55; cursor: default; }
.f-acts { display: flex; align-items: center; gap: var(--sp-2); flex-shrink: 0; }
.msg-btn {
  min-height: 40px; min-width: 40px; padding: 6px var(--sp-3); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: var(--fs-md); transition: all .18s; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
}
.msg-btn .app-ic { width: 15px; height: 15px; }
.msg-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.f-row {
  display: flex; align-items: center; gap: 12px; padding: 10px 12px;
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 14px; transition: border-color .18s;
}
.f-row:hover { border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
.f-avatar {
  width: 40px; height: 40px; border-radius: 50%; flex-shrink: 0; cursor: pointer;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 17px;
  display: flex; align-items: center; justify-content: center; overflow: hidden;
}
.f-avatar img { width: 100%; height: 100%; object-fit: cover; }
.f-info { flex: 1; min-width: 0; cursor: pointer; }
.f-name { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.f-id { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.follow-btn {
  min-height: 40px; padding: 6px 16px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--brand-1); background: transparent; color: var(--brand-1);
  font-size: 12.5px; font-weight: var(--fw-semi); transition: all .18s; flex-shrink: 0;
}
.follow-btn:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.follow-btn.on {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  color: var(--brand-1);
  border-color: color-mix(in srgb, var(--brand-1) 42%, transparent);
}
.f-search .search-row { display: flex; gap: 8px; margin-bottom: 12px; }
.search-input {
  flex: 1; min-width: 0; min-height: 40px; padding: 9px 14px; border-radius: var(--r-md); box-sizing: border-box;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; outline: none; transition: border-color .18s;
}
.search-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.search-btn {
  min-height: 40px; padding: 9px 20px; border-radius: var(--r-md); cursor: pointer;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 13.5px; font-weight: var(--fw-semi); border: none; transition: opacity .18s;
}
.search-btn:hover { opacity: .88; }

/* ── P1-2：基础断点 ── */
@media (max-width: 900px) {
  .friends-page { padding-left: 14px; padding-right: 14px; }
  .f-row { gap: 10px; padding: var(--sp-3); }
}
@media (max-width: 480px) {
  .f-id { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  /* 390 下三按钮与名字同行会把名字挤成省略号：按钮换第二行右对齐，名字整行可读 */
  .f-row { flex-wrap: wrap; }
  .f-info { flex: 1 1 calc(100% - 56px); }
  .f-acts { order: 3; width: 100%; justify-content: flex-end; gap: 6px; }
  .follow-btn { padding: 6px 14px; }
  .search-row { gap: var(--sp-2); }
  .search-btn { padding: 10px var(--sp-4); }
}
/* 触屏：点按区垫到 44px（P1-27 同款做法，只放大透明 padding，视觉图标不变） */
@media (hover: none) and (pointer: coarse) {
  .f-tab, .follow-btn, .msg-btn, .search-btn, .more-btn { min-height: 44px; }
}
</style>

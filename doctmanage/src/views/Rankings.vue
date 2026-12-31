<!-- 排行榜：公开笔记按累计互动排名（总榜）
     三个榜同一页三个文字 tab：热度榜 / 点赞榜 / 收藏榜，默认热度榜。
     行＝排名数字＋标题/作者·时间＋右侧数字，60 高，无封面，无卡片墙。
     数据：GET /api/rankings?type=likes|favorites|heat&period=total&limit=20（公开接口，不用登录）。
     每个榜一份内存缓存，切回来不重复请求；加载 5 行骨架；失败是失败态（带重试），绝不画成空态。 -->
<template>
  <div class="rankings-page">
    <header class="rk-head">
      <h1 class="rk-title">{{ $t('排行榜') }}</h1>
      <p class="rk-sub">{{ $t('全站公开笔记 · 按累计互动排名') }}</p>
    </header>

    <div class="rk-tabs" role="tablist">
      <button
        v-for="t in tabs"
        :key="t.key"
        type="button"
        class="rk-tab"
        :class="{ on: tab === t.key }"
        role="tab"
        @click="setTab(t.key)"
      >{{ $t(t.label) }}</button>
    </div>

    <!-- 加载骨架：5 行，和行同高同宽 -->
    <div v-if="loading" class="rk-list" aria-hidden="true">
      <div v-for="i in 5" :key="i" class="rk-row rk-skel">
        <span class="sk sk-no"></span>
        <div class="rk-main">
          <span class="sk sk-title"></span>
          <span class="sk sk-meta"></span>
        </div>
        <span class="sk sk-num"></span>
      </div>
    </div>

    <!-- 失败态：绝不能画成“没有笔记” -->
    <div v-else-if="loadError" class="rk-state">
      <span class="rk-state-icon"><AppIcon name="refresh" /></span>
      <p class="rk-state-title">{{ $t('榜单加载失败') }}</p>
      <p class="rk-state-desc">{{ $t('网络出了点问题，榜单没拉下来。') }}</p>
      <div class="rk-state-actions">
        <button type="button" class="rk-btn primary" @click="reload">{{ $t('重试') }}</button>
        <button type="button" class="rk-btn" @click="goSquare">{{ $t('去广场看看') }}</button>
      </div>
    </div>

    <!-- 空态：某榜 0 行 -->
    <div v-else-if="rows.length === 0" class="rk-state">
      <span class="rk-state-icon"><AppIcon name="flame" /></span>
      <p class="rk-state-title">{{ emptyCopy }}</p>
      <p class="rk-state-desc">{{ $t('多给好笔记点个赞，榜单就热闹起来了。') }}</p>
      <div class="rk-state-actions">
        <button type="button" class="rk-btn primary" @click="goSquare">{{ $t('去广场看看') }}</button>
      </div>
    </div>

    <!-- 榜单列表 -->
    <div v-else class="rk-list">
      <div v-if="staleNote && staleTab === tab" class="rk-stale">{{ staleNote }}
        <button type="button" class="rk-short-link" @click="reload">{{ $t('重试') }}</button></div>
      <div v-for="n in rows" :key="n.doc_id" class="rk-row" tabindex="0" role="button" :aria-label="$t('打开《{a}》', { a: n.title })" @keydown.enter.prevent.self="openNote(n.public_id || n.doc_id)" @keydown.space.prevent.self="openNote(n.public_id || n.doc_id)" @click="openNote(n.public_id || n.doc_id)">
        <span class="rk-no" :class="{ top: n.rank <= 3 }">{{ n.rank }}</span>
        <div class="rk-main">
          <div class="rk-row-title">{{ n.title }}</div>
          <div class="rk-row-meta">
            <template v-if="n.author_nickname">
              <span class="rk-author" tabindex="0" role="button" :aria-label="$t('查看{a}的主页', { a: n.author_nickname })" @keydown.enter.prevent.self="goUser(n.author_id)" @keydown.space.prevent.self="goUser(n.author_id)" @click.stop="goUser(n.author_id)">{{ n.author_nickname }}</span>
              <span> · {{ timeAgo(n.updated_at) }}</span>
            </template>
            <template v-else>{{ timeAgo(n.updated_at) }}</template>
          </div>
        </div>
        <span class="rk-num"><AppIcon :name="numIcon" /> {{ formatHeat(numValue(n)) }}</span>
        <i class="rk-div"></i>
      </div>
      <!-- 榜单短：不足 20 行时留一行提示 -->
      <div v-if="rows.length < 20" class="rk-short"> {{ $t('站内互动还不多——多给好笔记点个赞，榜单就热闹起来了') }} <button type="button" class="rk-short-link" @click="goSquare">{{ $t('去广场看看 ›') }}</button>
      </div>
    </div>
  </div>
</template>

<script>
import { t as tr } from '@/i18n/index.js'
import api from '@/utils/api.js'
import AppIcon from '@/design/AppIcon.vue'

export default {
  name: 'Rankings',
  components: { AppIcon },
  data() {
    return {
      tab: 'heat',
      tabs: [
        { key: 'heat', label: '热度榜' },
        { key: 'likes', label: '点赞榜' },
        { key: 'favorites', label: '收藏榜' },
      ],
      // 每个榜一份内存缓存：切回来直接显示，不闪骨架、不重复请求
      cache: { heat: null, likes: null, favorites: null },
      loading: true,
      loadError: false,
      staleNote: '', staleTab: '', // 旧榜提示属于哪个榜，切榜不串
    }
  },
  computed: {
    rows() { return this.cache[this.tab] || [] },
    numIcon() {
      return this.tab === 'likes' ? 'heart' : this.tab === 'favorites' ? 'star' : 'flame'
    },
    emptyCopy() {
      return this.tab === 'likes'
        ? tr('还没有人点过赞')
        : this.tab === 'favorites'
          ? tr('还没有人收藏过笔记')
          : tr('还没有产生热度')
    },
  },
  methods: {
    setTab(key) {
      if (key === this.tab) return
      this.tab = key
      // 切榜同步 URL：刷新/分享/回退落在同一个榜（挂载已读 ?type=）
      if (this.$route.query.type !== key) {
        this.$router.replace({ query: { ...this.$route.query, type: key } })
      }
      // 切回已缓存的榜也静默刷新：缓存只免骨架，不许永远停在第一次的旧榜
      this.load()
    },
    async load() {
      const key = this.tab // 先捕获：快速切榜时响应写回请求时的榜，不串榜
      if (!this.cache[key]) this.loading = true // 已有榜单时静默刷新，不塌成骨架
      if (key === this.tab) this.loadError = false
      try {
        const { data } = await api.get('/rankings', {
          params: { type: key, period: 'total', limit: 20 },
        })
        if (data && data.success && Array.isArray(data.rankings)) {
          this.cache[key] = data.rankings
          if (this.staleTab === key) { this.staleNote = ''; this.staleTab = '' }
        } else {
          throw new Error('bad response')
        }
      } catch (e) {
        if (!this.cache[key]) { if (key === this.tab) this.loadError = true }
        else { this.staleNote = tr('刚才没刷新成功，下面还是之前的榜单。'); this.staleTab = key }
      } finally {
        if (key === this.tab) this.loading = false
      }
    },
    reload() { this.load() },
    numValue(n) {
      if (this.tab === 'likes') return n.likes_count || 0
      if (this.tab === 'favorites') return n.favorites_count || 0
      return n.heat || 0
    },
    // 热度数格式：＜1000 原数，1000～9999 一位小数 k，≥10000 一位小数万（和 Flutter 端 formatHeat 同一套）
    formatHeat(n) {
      const v = Number(n) || 0
      if (v < 1000) return String(v)
      const one = (x) => {
        const s = x.toFixed(1)
        return s.endsWith('.0') ? s.slice(0, -2) : s
      }
      if (v < 10000) return one(v / 1000) + 'k'
      return tr('{a}万', { a: one(v / 10000) })
    },
    openNote(id) { this.$router.push('/zhiyu/notes/' + id + '?from=notes') },
    goUser(uid) { if (uid) this.$router.push('/zhiyu/user/' + uid) },
    goSquare() { this.$router.push('/zhiyu/notes') },
    timeAgo(s) {
      if (!s) return ''
      const d = new Date(String(s).replace(' ', 'T'))
      if (Number.isNaN(d.getTime())) return ''
      const diff = (Date.now() - d.getTime()) / 1000
      if (diff < 3600) { const m = Math.max(1, Math.floor(diff / 60)); return m === 1 ? tr('1 分钟前') : tr('{a} 分钟前', { a: m }) }
      if (diff < 86400) { const h = Math.floor(diff / 3600); return h === 1 ? tr('1 小时前') : tr('{a} 小时前', { a: h }) }
      if (diff < 86400 * 30) { const dd = Math.floor(diff / 86400); return dd === 1 ? tr('1 天前') : tr('{a} 天前', { a: dd }) }
      return tr('{a}月{b}日', { a: d.getMonth() + 1, b: d.getDate() })
    },
  },
  mounted() {
    // 支持从广场带 ?type=likes|favorites 进来（默认热度榜）
    const t = this.$route.query.type
    if (t === 'likes' || t === 'favorites' || t === 'heat') this.tab = t
    this.load()
    this._onNetBack = () => { if (!document.hidden) this.load() }
    window.addEventListener('zhiyu:net-recovered', this._onNetBack)
    document.addEventListener('visibilitychange', this._onNetBack)
  },
  beforeUnmount() {
    window.removeEventListener('zhiyu:net-recovered', this._onNetBack)
    document.removeEventListener('visibilitychange', this._onNetBack)
  },
}
</script>

<style scoped>
.rankings-page {
  max-width: 720px;
  margin: 0 auto;
  /* 顶部留白同其他应用页：让开固定顶栏，别把标题压到栏下 */
  padding: var(--page-pad-top) var(--sp-4) 40px;
}
.rk-head { margin-bottom: var(--sp-4); }
.rk-title {
  font-family: var(--font-display);
  font-size: 17px; font-weight: var(--fw-bold); color: var(--text1);
  margin: 0 0 var(--sp-1);
}
.rk-sub { font-size: var(--fs-sm); color: var(--text2); margin: 0; }

/* tab 行：文字 tab，选中铜棕＋18×2 下划线，未选中透明下划线占位（切换不跳行） */
.rk-tabs {
  display: flex; gap: 20px;
  border-bottom: 0.5px solid var(--hairline, var(--border));
  margin-bottom: var(--sp-1);
}
.rk-tab {
  background: none; border: none; cursor: pointer;
  font-size: var(--fs-base); color: var(--text2);
  padding: var(--sp-2) 0 10px;
  border-bottom: 2px solid transparent;
  margin-bottom: -0.5px;
}
.rk-tab.on { color: var(--brand-1); font-weight: var(--fw-bold); }
.rk-tab.on::after {
  content: ''; display: block; width: 18px; height: 2px;
  background: var(--brand-1); border-radius: 1px; margin: 3px auto 0;
}

/* 榜单行：60 高，排名＋标题/作者·时间＋右侧数字 */
.rk-row {
  position: relative;
  display: flex; align-items: flex-start;
  padding: 10px 0;
  min-height: 52px;
  cursor: pointer;
}
.rk-row:last-child .rk-div { display: none; }
.rk-div {
  position: absolute; left: 48px; right: 0; bottom: 0;
  height: 0.5px; background: var(--hairline, var(--border));
}
.rk-no {
  width: 28px; flex-shrink: 0;
  font-family: var(--font-display);
  font-size: var(--fs-base); font-weight: 500; color: var(--text2);
  line-height: 1.35; padding-top: 1px;
}
.rk-no.top { font-size: 17px; font-weight: var(--fw-bold); color: var(--danger, #e5484d); }
.rk-stale { font-size: var(--fs-sm); color: var(--danger, #e5484d); padding: 6px 0; }
.rk-main { flex: 1; min-width: 0; margin-left: var(--sp-1); }
.rk-row-title {
  font-family: var(--font-display);
  font-size: var(--fs-lg); font-weight: var(--fw-semi); color: var(--text1);
  line-height: 1.35;
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
}
.rk-row-meta { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; line-height: 1.4; }
.rk-author { cursor: pointer; }
.rk-author:hover { color: var(--brand-1); }
.rk-num {
  flex-shrink: 0; margin-left: var(--sp-2);
  display: inline-flex; align-items: center; gap: 2px;
  font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--brand-1);
  line-height: 1.35; padding-top: 1px;
}
.rk-num .app-ic { width: 13px; height: 13px; }

/* 榜单短提示：就是一行字，不是卡片 */
.rk-short {
  text-align: center; font-size: var(--fs-sm); color: var(--text2);
  padding: 20px 0 var(--sp-2); line-height: 1.8;
}
.rk-short-link {
  background: none; border: none; cursor: pointer;
  font-size: var(--fs-sm); color: var(--brand-1); padding: 0;
}

/* 空态 / 失败态：平铺在暖纸底上，不要白卡片 */
.rk-state { text-align: center; padding: 28px var(--sp-4); }
.rk-state-icon { display: inline-flex; margin-bottom: var(--sp-3); }
.rk-state-icon .app-ic { width: 32px; height: 32px; color: var(--text2); }
.rk-state-title { font-size: var(--fs-base); font-weight: var(--fw-semi); color: var(--text1); margin: 0 0 6px; }
.rk-state-desc { font-size: var(--fs-md); color: var(--text2); margin: 0 0 18px; }
.rk-state-actions { display: flex; gap: var(--sp-3); justify-content: center; }
.rk-btn {
  background: none; border: 1px solid var(--border); border-radius: 999px;
  padding: var(--sp-2) 18px; font-size: var(--fs-md); color: var(--text1); cursor: pointer;
}
.rk-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }

/* 骨架：5 行，和行同高同宽，微光扫过 */
.rk-skel { cursor: default; }
.sk {
  display: block; border-radius: var(--r-xs);
  background: linear-gradient(90deg, var(--btn-bg) 25%, var(--card-bg) 50%, var(--btn-bg) 75%);
  background-size: 200% 100%;
  animation: rk-shimmer 1.4s infinite linear;
}
.sk-no { width: 20px; height: 18px; margin-top: 2px; }
.sk-title { width: 62%; height: 15px; margin-bottom: 7px; }
.sk-meta { width: 38%; height: 12px; }
.sk-num { width: 44px; height: 14px; margin-left: var(--sp-2); margin-top: 2px; }
@keyframes rk-shimmer {
  from { background-position: 200% 0; }
  to { background-position: -200% 0; }
}

@media (max-width: 767px) {
  .rankings-page { padding: var(--page-pad-top) var(--sp-4) 40px; }
  .rk-title { font-size: 17px; }
}
</style>

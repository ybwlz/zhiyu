<template>
  <div class="square-page">
    <!-- 搜索浮层：历史 + 热门 -->
    <div v-if="searchOpen" class="search-sheet-mask" @click.self="cancelSearch">
      <div class="search-sheet" role="dialog" aria-modal="true" :aria-label="$t('搜索')" v-trap="cancelSearch">
        <div class="ss-bar">
          <input
            ref="searchInputRef"
            v-model="searchDraft"
            class="ss-input"
            :aria-label="$t('搜索笔记')"
            :placeholder="$t('搜索笔记、合集、用户或标签…')"
            maxlength="100"
            @input="searchPick = -1"
            @keydown.enter.prevent="submitSearch"
            @keydown.down.prevent="moveSearchPick(1)"
            @keydown.up.prevent="moveSearchPick(-1)"
            @keydown.esc.prevent="cancelSearch"
            :aria-activedescendant="searchPick >= 0 ? 'ss-pick-' + searchPick : undefined"
          />
          <button v-if="searchDraft" class="ss-clear-input" type="button" :aria-label="$t('清空输入')" @click="searchDraft = ''">✕</button>
          <button class="ss-go" type="button" @click="submitSearch">{{ $t('搜索') }}</button>
          <button class="ss-close" type="button" @click="cancelSearch">{{ $t('取消') }}</button>
        </div>
        <div v-if="!searchDraft && searchHistory.length" class="ss-block">
          <div class="ss-head">
            <span>{{ $t('历史搜索') }}</span>
            <button type="button" class="ss-clear" @click="clearHistory">{{ $t('清空') }}</button>
          </div>
          <div class="ss-tags">
            <button v-for="(h, i) in searchHistory" :key="h" :id="'ss-pick-' + i" type="button" class="ss-tag" :title="h" :class="{ on: searchPick === i }" :aria-current="searchPick === i || undefined" @click="applySearch(h)">{{ h }}</button>
          </div>
        </div>
        <div v-if="!searchDraft && hotSearches.length" class="ss-block">
          <div class="ss-head"><span>{{ $t('热门搜索') }}</span></div>
          <div class="ss-tags">
            <button v-for="(h, i) in hotSearches" :key="'hs-' + h" :id="'ss-pick-' + (searchHistory.length + i)" type="button" class="ss-tag hot" :title="h" :class="{ on: searchPick === searchHistory.length + i }" :aria-current="searchPick === searchHistory.length + i || undefined" @click="applySearch(h)">{{ h }}</button>
          </div>
        </div>
      </div>
    </div>

    <h1 class="sr-only">{{ $t('笔记广场') }}</h1>
    <div class="square-layout">
      <div class="sq-main">
    <!-- ── 顶部 Tab + 右上搜索（App 定案：广场右上只留搜索；桌面是搜索框，手机收成图标） ── -->
    <div class="sq-tabrow">
      <nav class="sq-tabs">
        <button
          v-for="t in tabs"
          :key="t.key"
          type="button"
          class="sq-tab"
          :class="{ on: tab === t.key }"
          :aria-pressed="tab === t.key"
          @click="setTab(t.key)"
        >{{ $t(t.label) }}</button>
      </nav>
      <button type="button" class="sq-search" :aria-label="$t('搜索')" @click="openSearch">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>
        </svg>
        <span class="sq-search-txt">{{ $t('搜索笔记、合集、用户或标签…') }}</span>
      </button>
    </div>

    <!-- ── 合集横幅轮播（App 定案：大横屏横幅，手机中间一张两边露头，桌面同卡宽多张并排不拉宽；
         整本只占一个入口，章节不散列进信息流）── -->
    <section v-if="tab === 'recommend' && !search && seriesItems.length" class="series-banner">
      <div class="banner-head">
        <h2 class="banner-title">{{ $t('合集') }}</h2>
        <span class="banner-nav">
          <button type="button" class="banner-arrow" :aria-label="$t('上一组合集')" @click="scrollBanner(-1)">‹</button>
          <button type="button" class="banner-arrow" :aria-label="$t('下一组合集')" @click="scrollBanner(1)">›</button>
          <button type="button" class="panel-more" @click="setTab('series')">{{ $t('查看全部 ›') }}</button>
        </span>
      </div>
      <div ref="bannerScroll" class="banner-scroll">
        <button
          v-for="(s, i) in seriesItems.slice(0, 8)" :key="s.id" type="button"
          class="banner-card" :class="'banner-tone-' + (i % 4)"
          @click="$router.push('/zhiyu/series/' + s.id)"
        >
          <img loading="lazy" decoding="async" v-if="s.cover" :src="thumbUrl(s.cover, 640)" alt="" class="banner-img" @error="onCoverError" />
          <span class="banner-body">
            <span class="banner-name">{{ s.title }}</span>
            <span v-if="s.description" class="banner-desc">{{ s.description }}</span>
            <span class="banner-meta">{{ seriesMeta(s) }}</span>
          </span>
        </button>
      </div>
    </section>

    <!-- ── 合集栏：同一主题的一批文章像一本书，只占一个入口（章节不散列进信息流）── -->
    <section v-if="tab === 'series'" class="sq-series">
      <div v-if="seriesStale && seriesItems.length" class="search-series-note"><span>{{ seriesStale }}</span>
        <button type="button" class="search-clear" @click="refreshSeries">{{ $t('重试') }}</button></div>
      <div v-if="seriesLoading && !seriesItems.length" class="empty">{{ $t('加载中…') }}</div>
      <div v-else-if="seriesError && !seriesItems.length" class="empty">{{ seriesError }}
        <button type="button" class="search-clear" @click="loadSeries()">{{ $t('重新加载') }}</button></div>
      <div v-else-if="!seriesItems.length" class="empty">{{ $t('还没有合集') }}</div>
      <div v-else class="series-grid">
        <button
          v-for="(s, i) in seriesItems" :key="s.id" type="button"
          class="banner-card series-wide" :class="'banner-tone-' + (i % 4)"
          @click="$router.push('/zhiyu/series/' + s.id)"
        >
          <img loading="lazy" decoding="async" v-if="s.cover" :src="thumbUrl(s.cover, 640)" alt="" class="banner-img" @error="onCoverError" />
          <span class="banner-body">
            <span class="banner-name">{{ s.title }}</span>
            <span v-if="s.description" class="banner-desc">{{ s.description }}</span>
            <span class="banner-meta">{{ seriesMeta(s) }}</span>
          </span>
        </button>
      </div>
      <div v-if="seriesItems.length && seriesMoreError" class="search-series-note"><span>{{ seriesMoreError }}</span>
        <button type="button" class="search-clear" :disabled="seriesMoreLoading" @click="loadMoreSeries">{{ $t('重试') }}</button></div>
      <div v-else-if="seriesItems.length && seriesHasMore" class="search-series-more">
        <button type="button" class="search-clear" :disabled="seriesMoreLoading" @click="loadMoreSeries">
          {{ seriesMoreLoading ? $t('正在加载…') : $t('查看更多合集（共 {total} 本，已显示 {shown} 本）', { total: seriesTotal, shown: seriesItems.length }) }}</button>
      </div>
      <div v-else-if="seriesItems.length" class="feed-end">{{ $t('共 {n} 本，已经到底啦', { n: seriesTotal || seriesItems.length }) }}</div>
    </section>

    <!-- ── 话题过滤：取自真实笔记的 type ── -->
    <div v-if="tab !== 'series'" class="sq-topics">
      <button type="button" class="topic-chip" :class="{ on: !typeFilter }" :aria-pressed="!typeFilter" @click="setTopic('')">{{ $t('全部') }}</button>
      <button
        v-for="t in topicChips"
        :key="t"
        type="button"
        class="topic-chip"
        :class="{ on: typeFilter === t }"
        :aria-pressed="typeFilter === t"
        @click="setTopic(t)"
      >#{{ t }}</button>
    </div>

    <!-- ── 发布框（仅登录用户；未登录只看不写，点发布不再拿 401 报错）── -->
    <section v-if="me && tab === 'recommend' && !search" class="composer">
      <button type="button" class="composer-top" :aria-label="$t('写点什么')" @click="expandComposer">
        <span v-if="avatarOk(meAvatar)" class="composer-avatar"><img loading="lazy" decoding="async" :src="thumbUrl(meAvatar, 96)" alt="" @error="markAvatarBroken(meAvatar)" /></span>
        <span v-else class="composer-avatar composer-avatar-ph">{{ (meName || '?').slice(0, 1) }}</span>
        <span class="composer-fake">{{ $t('写点什么…') }}</span>
        <AppIcon name="pen" />
      </button>
      <div v-if="composerOpen" class="composer-body">
        <input v-model="draftTitle" class="composer-title" :aria-label="$t('标题（必填）')" :placeholder="$t('标题（必填）')" maxlength="80" />
        <textarea
          v-model="draftContent"
          class="composer-content"
          :aria-label="$t('把想法写下来…支持 Markdown')" :placeholder="$t('把想法写下来…支持 Markdown')"
          rows="4"
        ></textarea>
        <div v-if="draftImages.length || uploadingImg" class="composer-imgs">
          <span v-for="(u, i) in draftImages" :key="u" class="composer-img">
            <img loading="lazy" decoding="async" :src="u" alt="" />
            <button type="button" class="composer-img-x" @click="removeDraftImage(i)" :aria-label="$t('删除图片')">×</button>
          </span>
          <span v-if="uploadingImg" class="composer-img uploading">{{ $t('上传中…') }}</span>
        </div>
        <div class="composer-foot">
          <label class="composer-field">
            <span>{{ $t('科目') }}</span>
            <select v-model="draftType" class="composer-select">
              <option v-for="t in draftTypes" :key="t" :value="t">{{ t === '随笔' ? $t('随笔') : t }}</option>
            </select>
          </label>
          <label class="composer-field">
            <span>{{ $t('可见') }}</span>
            <select v-model="draftVisibility" class="composer-select">
              <option value="public">{{ $t('公开') }}</option>
              <option value="private">{{ $t('仅自己') }}</option>
            </select>
          </label>
          <button type="button" class="composer-tool" :disabled="uploadingImg || draftImages.length >= 5" @click="pickImages">
            <AppIcon name="image" /> {{ $t('图片') }}<span v-if="draftImages.length"> {{ draftImages.length }}/5</span>
          </button>
          <input ref="imgInputRef" type="file" accept="image/*" multiple class="composer-file" @change="onImagesPicked" />
          <span class="composer-spacer"></span>
          <button type="button" class="composer-link" @click="composerOpen = false">{{ $t('收起') }}</button>
          <button type="button" class="composer-link" @click="goEditor">{{ $t('去编辑器写长文') }}</button>
          <button type="button" class="composer-publish" :disabled="publishing || uploadingImg" @click="publishDraft">
            {{ publishing ? $t('发布中…') : uploadingImg ? $t('图片上传中…') : $t('发布笔记') }}
          </button>
        </div>
      </div>
    </section>
    <!-- 游客直达信息流：不摆登录框占首屏（登录入口在顶栏） -->

    <!-- ── 搜索结果：合集整本排在单篇前面（App 定案），点开进目录逐篇读 ── -->
    <div v-if="search && tab !== 'series'" class="search-bar">
      <span>{{ $t('「{q}」的搜索结果', { q: search }) }}<template v-if="searchTotal"> · {{ $t('共 {n} 篇笔记', { n: searchTotal }) }}</template></span>
      <button type="button" class="search-clear" @click="clearSearch">{{ $t('清除搜索') }}</button>
    </div>
    <section v-if="search && tab !== 'series' && (searchSeries.length || searchSeriesLoading || searchSeriesError)" class="search-series">
      <div class="banner-head"><span class="banner-title">{{ $t('合集') }}</span></div>
      <div v-if="searchSeriesLoading" class="search-series-note">{{ $t('正在找合集…') }}</div>
      <div v-else-if="searchSeriesError" class="search-series-note">
        <span>{{ searchSeriesError }}</span>
        <button type="button" class="search-clear" @click="loadSearchSeries">{{ $t('重试') }}</button>
      </div>
      <div class="series-grid">
        <button
          v-for="(s, i) in searchSeries" :key="s.id" type="button"
          class="banner-card series-wide" :class="'banner-tone-' + (i % 4)"
          @click="$router.push('/zhiyu/series/' + s.id)"
        >
          <img loading="lazy" decoding="async" v-if="s.cover" :src="thumbUrl(s.cover, 640)" alt="" class="banner-img" @error="onCoverError" />
          <span class="banner-body">
            <span class="banner-name">{{ s.title }}</span>
            <span v-if="s.description" class="banner-desc">{{ s.description }}</span>
            <span class="banner-meta">{{ seriesMeta(s) }}</span>
          </span>
        </button>
      </div>
      <div v-if="searchSeriesMoreError" class="search-series-note">
        <span>{{ searchSeriesMoreError }}</span>
        <button type="button" class="search-clear" :disabled="searchSeriesMoreLoading" @click="loadMoreSearchSeries">{{ $t('重试') }}</button>
      </div>
      <div v-else-if="searchSeriesHasMore" class="search-series-more">
        <button type="button" class="search-clear" :disabled="searchSeriesMoreLoading"
          @click="loadMoreSearchSeries">
          {{ searchSeriesMoreLoading ? $t('正在加载…') : $t('查看更多合集（共 {total} 本，已显示 {shown} 本）', { total: searchSeriesTotal, shown: searchSeries.length }) }}
        </button>
      </div>
    </section>
    <!-- ── 用户区：搜人真能搜到人（登录后；游客明说去处不装没有） ── -->
    <section v-if="search && tab !== 'series' && (searchUsers.length || searchUsersLoading || searchUsersError || !me)" class="search-series">
      <div class="banner-head"><span class="banner-title">{{ $t('用户') }}</span></div>
      <div v-if="!me" class="search-series-note"><span>{{ $t('登录后还能按名字搜人、关注作者') }}</span>
        <button type="button" class="search-clear" @click="requireLogin('搜人')">{{ $t('去登录') }}</button></div>
      <div v-else-if="searchUsersLoading" class="search-series-note">{{ $t('正在找用户…') }}</div>
      <div v-else-if="searchUsersError && !searchUsers.length" class="search-series-note">
        <span>{{ searchUsersError }}</span>
        <button type="button" class="search-clear" @click="loadSearchUsers">{{ $t('重试') }}</button>
      </div>
      <div v-for="u in searchUsers" :key="'su-' + u.id" class="search-user-row">
        <button type="button" class="search-user-main" @click="goUser(u.public_id || u.id)">
          <img loading="lazy" decoding="async" v-if="avatarOk(u.avatar)" class="row-avatar" :src="thumbUrl(u.avatar, 96)" alt="" @error="markAvatarBroken(u.avatar)" />
          <span v-else class="row-avatar row-avatar-ph">{{ (u.nickname || u.username || '?').slice(0, 1) }}</span>
          <span class="search-user-text">
            <b>{{ u.nickname || u.username }}</b>
            <span>@{{ u.username }}{{ u.is_me ? $t(' · 这是你') : '' }}</span>
          </span>
        </button>
        <button v-if="me && !u.is_me" type="button" class="follow-btn"
          :class="{ on: followingIds.has(u.id) }" :disabled="followBusy[u.id]"
          @click="toggleFollow(u.id, u.nickname || u.username)">{{ followingIds.has(u.id) ? $t('已关注') : $t('+ 关注') }}</button>
      </div>
      <div v-if="searchUsersMoreError" class="search-series-note">
        <span>{{ searchUsersMoreError }}</span>
        <button type="button" class="search-clear" :disabled="searchUsersMoreLoading" @click="loadMoreSearchUsers">{{ $t('重试') }}</button>
      </div>
      <div v-else-if="searchUsersHasMore" class="search-series-more">
        <button type="button" class="search-clear" :disabled="searchUsersMoreLoading" @click="loadMoreSearchUsers">
          {{ searchUsersMoreLoading ? $t('正在加载…') : $t('查看更多用户（共 {total} 人，已显示 {shown} 人）', { total: searchUsersTotal, shown: searchUsers.length }) }}
        </button>
      </div>
    </section>
    <!-- ── 标签区：点标签按标签搜笔记（后端命中含标签名） ── -->
    <section v-if="search && tab !== 'series' && (searchTags.length || searchTagsLoading || searchTagsError)" class="search-series">
      <div class="banner-head"><span class="banner-title">{{ $t('标签') }}</span></div>
      <div v-if="searchTagsLoading" class="search-series-note">{{ $t('正在找标签…') }}</div>
      <div v-else-if="searchTagsError && !searchTags.length" class="search-series-note">
        <span>{{ searchTagsError }}</span>
        <button type="button" class="search-clear" @click="loadSearchTags">{{ $t('重试') }}</button>
      </div>
      <div v-if="searchTags.length" class="search-tag-row">
        <button v-for="t in searchTags" :key="'st-' + t.name" type="button" class="search-tag-chip" :title="'#' + t.name"
          @click="applySearch(t.name)">#{{ t.name }}<span>{{ $t('{n} 篇', { n: t.count }) }}</span></button>
      </div>
      <div v-if="searchTagsMoreError" class="search-series-note">
        <span>{{ searchTagsMoreError }}</span>
        <button type="button" class="search-clear" :disabled="searchTagsMoreLoading" @click="loadMoreSearchTags">{{ $t('重试') }}</button>
      </div>
      <div v-else-if="searchTagsHasMore" class="search-series-more">
        <button type="button" class="search-clear" :disabled="searchTagsMoreLoading" @click="loadMoreSearchTags">
          {{ searchTagsMoreLoading ? $t('正在加载…') : $t('查看更多标签（共 {total} 个，已显示 {shown} 个）', { total: searchTagsTotal, shown: searchTags.length }) }}
        </button>
      </div>
    </section>
    <div v-if="search && tab !== 'series' && feedError && feedItems.length" class="search-series-note"><span>{{ feedError }}</span><button type="button" class="search-clear" @click="load">{{ $t('重试') }}</button></div>
    <div v-if="search && tab !== 'series' && feedItems.length && (searchSeries.length || searchUsers.length || searchTags.length)" class="banner-head search-notes-head"><span class="banner-title">{{ $t('笔记') }}</span></div>

    <!-- ── 信息流：加载中是骨架屏（像牛客/力扣那样先占位再出字），不是一句“加载中…” -->
    <div v-if="feedError && feedItems.length && tab !== 'series'" class="search-series-note">
      <span>{{ feedError }}</span>
      <button type="button" class="search-clear" @click="load()">{{ $t('重试') }}</button>
    </div>
    <div v-if="loading && !notes.length && tab !== 'series'" class="feed" aria-hidden="true">
      <article v-for="i in 3" :key="'skel-' + i" class="feed-row skel-row">
        <span class="skel skel-avatar"></span>
        <div class="row-body">
          <div class="skel skel-name"></div>
          <div class="skel skel-title"></div>
          <div class="skel skel-line"></div>
          <div class="skel skel-line short"></div>
          <div class="skel skel-actions"></div>
        </div>
      </article>
    </div>
    <div v-else-if="tab !== 'series' && feedError && feedItems.length === 0 && !searchSeries.length && !searchUsers.length && !searchTags.length" class="empty">
      {{ feedError }}
      <div class="empty-act"><button type="button" class="empty-btn" @click="load">{{ $t('重试') }}</button></div>
    </div>
    <div v-else-if="tab !== 'series' && feedItems.length === 0 && !searchSeries.length && !searchSeriesLoading && !searchUsers.length && !searchUsersLoading && !searchTags.length && !searchTagsLoading" class="empty">
      <template v-if="search && (searchSeriesError || searchUsersError || searchTagsError)">{{ $t('没有找到「{q}」相关的公开笔记；有部分没搜成，点上面重试', { q: search }) }}</template>
      <template v-else-if="search && !me">{{ $t('没有找到「{q}」相关的合集、标签或公开笔记；搜人需要登录，登录后还能按名字找人', { q: search }) }}</template>
      <template v-else-if="search">{{ $t('没有找到「{q}」相关的合集、用户、标签或公开笔记', { q: search }) }}</template>
      <template v-else-if="tab === 'following' && !me">{{ $t('登录后，才能看到你关注的人的动态') }}</template>
      <template v-else-if="tab === 'following' && followingError">{{ followingError }}</template>
      <template v-else-if="tab === 'following' && followingLoaded && followingIds.size === 0">{{ $t('你还没有关注任何人，去推荐里看看，或者搜个名字找人') }}</template>
      <template v-else-if="tab === 'following' && followingIds.size > 0">{{ $t('你关注的人还没有公开笔记，去推荐看看，或者看看最新收录') }}</template>
      <template v-else-if="typeFilter">{{ $t('「{type}」下还没有公开笔记', { type: typeFilter }) }}</template>
      <template v-else>{{ $t('还没有公开笔记，去书房发布第一篇吧') }}</template>
      <div v-if="search" class="empty-act">
        <button type="button" class="empty-btn" @click="clearSearch">{{ $t('清除搜索') }}</button>
        <button type="button" class="empty-btn ghost" @click="clearSearch(); setTab('recommend')">{{ $t('去推荐看看') }}</button>
      </div>
      <div v-else-if="tab === 'following' && followingError" class="empty-act">
        <button type="button" class="empty-btn" @click="loadFollowing(); load()">{{ $t('重试') }}</button>
        <button type="button" class="empty-btn ghost" @click="setTab('recommend')">{{ $t('去推荐看看') }}</button>
      </div>
      <div v-else-if="tab === 'following' && !search" class="empty-act">
        <button v-if="!me" type="button" class="empty-btn" @click="requireLogin('看关注动态')">{{ $t('去登录') }}</button>
        <template v-else>
          <button type="button" class="empty-btn" @click="setTab('recommend')">{{ $t('去推荐看看') }}</button>
          <button v-if="followingLoaded && followingIds.size === 0" type="button" class="empty-btn ghost" @click="openSearch">{{ $t('搜人') }}</button>
          <button v-else type="button" class="empty-btn ghost" @click="setTab('latest')">{{ $t('看看最新') }}</button>
        </template>
      </div>
    </div>

    <div v-else-if="tab !== 'series'" class="feed">
      <template v-for="item in feedItems" :key="item.key">
        <!-- 动态卡片 -->
        <article class="feed-row">
          <div class="row-avatar-wrap" aria-hidden="true" @click="goUser(item.n.author_public_id || item.n.user_id)">
            <img loading="lazy" decoding="async" v-if="avatarOk(item.n.author_avatar)" class="row-avatar" :src="thumbUrl(item.n.author_avatar, 96)" alt="" @error="markAvatarBroken(item.n.author_avatar)" />
            <span v-else class="row-avatar row-avatar-ph">{{ (item.n.author_nickname || item.n.author_username || '?').slice(0, 1) }}</span>
          </div>
          <div class="row-body">
            <div class="row-author">
              <span class="row-author-left">
                <button type="button" class="row-author-name" @click="goUser(item.n.author_public_id || item.n.user_id)">{{ item.n.author_nickname || item.n.author_username || $t('系统') }}</button>
                <span v-if="item.n.author_level" class="lv-badge sm" :data-tip="$t(item.n.author_level_title || '')">LV.{{ item.n.author_level }}</span>
                <span v-if="item.n.type" class="type-badge">#{{ item.n.type }}</span>
                <span v-if="item.n.pinned_until && new Date(item.n.pinned_until) > new Date()" class="pin-badge"><AppIcon name="pin" /> {{ $t('置顶') }}</span>
                <span class="row-time">{{ timeAgo(item.n.updated_at) }}</span>
              </span>
              <button
                v-if="me && item.n.user_id && item.n.user_id !== me.id"
                type="button"
                class="follow-btn"
                :class="{ on: followingIds.has(item.n.user_id) }"
                :disabled="followBusy[item.n.user_id]"
                @click="toggleFollow(item.n.user_id, item.n.author_nickname || item.n.author_username)"
              >{{ followingIds.has(item.n.user_id) ? $t('已关注') : $t('+ 关注') }}</button>
            </div>
            <h3 class="row-title"><button type="button" class="row-title-btn" @click="openNote(item.n.public_id || item.n.id)">{{ item.n.title }}</button></h3>
            <p class="row-preview" :class="{ expanded: isExpanded(item.n.id) }" @click="openNote(item.n.public_id || item.n.id)" v-html="previewHtml(item.n)"></p>
            <button v-if="hasLongPreview(item.n)" type="button" class="preview-more" @click.stop="toggleExpand(item.n.id)">{{ isExpanded(item.n.id) ? $t('收起') : $t('展开') }}</button>
            <div v-if="imagesOf(item.n).length" class="row-imgs" :class="{ single: imagesOf(item.n).length === 1 }" @click="openNote(item.n.public_id || item.n.id)">
              <img loading="lazy" decoding="async" v-for="(img, i) in imagesOf(item.n)" :key="i" :src="thumbUrl(img, 320)" alt="" @error="onImgError" />
              <span v-if="imageTotal(item.n) > 1" class="imgs-count">{{ $t('共 {n} 张', { n: imageTotal(item.n) }) }}</span>
            </div>
            <div class="row-actions">
              <button class="fa-btn" :class="{ on: liked[item.n.id] }" :disabled="busyActions['like' + item.n.id]" :aria-label="$t('点赞')" @click="toggleLike(item.n)">
                <AppIcon name="heart" :filled="liked[item.n.id]" /> {{ item.n.likes_count || 0 }}
              </button>
              <button class="fa-btn" :class="{ on: faved[item.n.id] }" :disabled="busyActions['fav' + item.n.id]" :aria-label="$t('收藏')" @click="toggleFav(item.n)">
                <AppIcon name="star" :filled="faved[item.n.id]" /> {{ item.n.favorites_count || 0 }}
              </button>
              <button class="fa-btn" :aria-label="$t('评论')" @click="openNoteComment(item.n.public_id || item.n.id)"><AppIcon name="chat" /> {{ item.n.comments_count || 0 }}</button>
              <button class="fa-btn" :class="{ on: shared[item.n.id] }" :disabled="busyActions['share' + item.n.id]" :aria-label="$t('分享')" @click="shareNote(item.n)">
                <AppIcon name="megaphone" /> {{ item.n.shares_count || 0 }}
              </button>
            </div>
          </div>
        </article>
      </template>
    </div>

    <div v-if="!search && tab !== 'series' && feedHasMore" ref="moreSentinel" class="more-sentinel" aria-hidden="true"></div>
    <template v-if="tab !== 'series' && feedItems.length">
      <button v-if="tab === 'hot' && !search" type="button" class="rankings-entry" @click="goRankings"><AppIcon name="flame" /> {{ $t('查看完整榜单 ›') }}</button>
      <div v-if="search && searchMoreError" class="search-series-note search-more-note">
        <span>{{ searchMoreError }}</span>
        <button type="button" class="search-clear" @click="loadMoreSearchNotes">{{ $t('重试') }}</button>
      </div>
      <div v-else-if="search && searchHasMore" class="search-series-more">
        <button type="button" class="search-clear" :disabled="searchMoreLoading"
          @click="loadMoreSearchNotes">
          {{ searchMoreLoading ? $t('正在加载…') : searchMoreLabel(searchTotal, filteredNotes.length) }}
        </button>
      </div>
      <div v-else-if="!search && feedMoreError" class="search-series-note search-more-note">
        <span>{{ feedMoreError }}</span>
        <button type="button" class="search-clear" @click="loadMoreFeed">{{ $t('重试') }}</button>
      </div>
      <div v-else-if="!search && feedHasMore" class="search-series-more">
        <button type="button" class="search-clear" :disabled="feedMoreLoading" @click="loadMoreFeed">
          {{ feedMoreLoading ? $t('正在加载…') : $t('加载更多（共 {total} 篇，已显示 {shown} 篇）', { total: feedTotal, shown: filteredNotes.length }) }}
        </button>
      </div>
      <div v-else class="feed-end">{{ $t('已经到底啦') }}{{ !search && feedTotal ? $t(' · 共 {n} 篇', { n: feedTotal }) : '' }}</div>
    </template>
      </div>

    </div>

  </div>
</template>

<script>
import api from '@/utils/api.js'
import { thumbUrl } from '@/utils/thumb.js'
import toast from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'
import { cleanText, escapeHtml } from '@/utils/mdText.js'
import AppIcon from '@/design/AppIcon.vue'
import { seriesMeta, matchSeries } from '@/utils/webSync2.js'
import { mergeNotePage, searchMoreLabel } from '@/utils/searchPaging.js'
import { t } from '@/i18n/index.js'

export default {
  name: 'NotesSquareFeed',
  components: { AppIcon },
  data() {
    return {
      notes: [], loading: true,
      search: '', // 已生效的搜索词（点搜索/历史/热门才变）
      searchDraft: '', // 搜索框草稿词：取消就丢弃，不改已生效结果
      feedError: '',
      searchOpen: false,
      searchHistory: [],
      searchPick: -1, // 浮层上下键选中的历史/热门下标，-1=没选（回车搜输入框）
      hotTerms: [], // 热门搜索词：服务端全量统计（/search/hot），没数据就不显示这一块
      typeFilter: '',
      tab: 'recommend', // recommend | following | latest | hot | series
      tabs: [
        { key: 'recommend', label: '推荐' },
        { key: 'following', label: '关注' },
        { key: 'latest', label: '最新' },
        { key: 'hot', label: '热门' },
        { key: 'series', label: '合集' },
      ],
      // 信息流服务端排序分页（2026-12-27）：一页 20，滑到底/点加载更多续拉，
      // 不再全量拉回本地排（大流量下慢且顺序靠前端算）
      FEED_PAGE: 20, feedPage: 1, feedTotal: 0, feedHasMore: false,
      feedMoreLoading: false, feedMoreError: '',
      allTypes: [],
      liked: {}, faved: {}, shared: {},
      followingIds: new Set(), followingLoaded: false, followingError: '',
      busyActions: {}, followBusy: {}, // 点赞/收藏/分享/关注防连点
      expandedIds: new Set(), // 已展开全文的笔记 id
      brokenAvatars: new Set(), // 加载失败的头像 URL：失败即改显示首字，不留破图
      me: null,
      // 发布框
      composerOpen: false,
      draftTitle: '', draftContent: '', draftType: '', draftVisibility: 'public',
      draftImages: [], // 本次要随帖子发的图片 URL（复用编辑器封面的 /api/upload/image）
      uploadingImg: false,
      publishing: false,
      seriesItems: [], seriesLoading: false, seriesLoaded: false,
      seriesError: '', seriesStale: '', seriesPage: 1, seriesHasMore: false, seriesTotal: 0,
      seriesMoreLoading: false, seriesMoreError: '', seriesRefreshing: false,
      // 合集真搜索（后端 /series?q=，含章节标题/正文）；失败回退前端匹配并明说
      seriesSearchResults: [], searchSeriesLoading: false, searchSeriesError: '',
      // 合集搜索分页：后端 /series?q= 有 total/has_more，一页 20 本
      searchSeriesPage: 1, searchSeriesHasMore: false, searchSeriesTotal: 0,
      searchSeriesMoreLoading: false, searchSeriesMoreError: '',
      // 笔记搜索分页（后端 /api/search offset，一页 20 篇；超 50 篇也能翻到）
      SEARCH_PAGE: 20,
      searchTotal: 0, searchHasMore: false, searchNextOffset: 0,
      searchMoreLoading: false, searchMoreError: '',
      // 用户/标签搜索区（2026-12-29 复走：此前只有合集+笔记，
      // 「搜人」点进来根本搜不到人）：各自独立分页、失败明说留旧
      searchUsers: [], searchUsersLoading: false, searchUsersError: '',
      searchUsersTotal: 0, searchUsersHasMore: false, searchUsersNextOffset: 0,
      searchUsersMoreLoading: false, searchUsersMoreError: '',
      searchTags: [], searchTagsLoading: false, searchTagsError: '',
      searchTagsTotal: 0, searchTagsHasMore: false, searchTagsNextOffset: 0,
      searchTagsMoreLoading: false, searchTagsMoreError: '',
    }
  },
  computed: {
    meName() { return this.me?.nickname || this.me?.username || '' },
    meAvatar() { return this.me?.avatar || '' },
    // 话题 chips：服务端 /docs/types 已按篇数排好（信息流只拉一页，
    // 本地数不全）；接口没回来时先用当前页的分类兜底
    topicChips() {
      if (this.allTypes.length) return this.allTypes.slice(0, 10)
      return [...new Set(this.notes.map((n) => n.type).filter(Boolean))].slice(0, 10)
    },
    draftTypes() {
      const list = this.allTypes.length ? this.allTypes : [...new Set(this.notes.map((n) => n.type).filter(Boolean))]
      return list.length ? list : ['随笔']
    },
    // 排序/关注/话题/搜索全由服务端过滤排序，本地只按返回顺序显示
    // （本地重排已加载页会把分页顺序打乱）；搜索只把置顶提到前面
    filteredNotes() {
      const list = [...this.notes]
      if (this.search) return this.pinnedFirst(list)
      return list
    },
    visibleNotes() { return this.filteredNotes },
    // 热门搜索：服务端按公开笔记全量统计科目+标签（与信息流同口径），
    // 不再拿当前页拼——信息流服务端分页后当前页只是第一页，口径是假的
    hotSearches() { return this.hotTerms },
    // 上下键可选的词：与浮层显示一致（有草稿时历史/热门不显示，也不可选）
    searchPicks() { return this.searchDraft ? [] : [...this.searchHistory, ...this.hotSearches] },
    // 搜索合集优先：后端真搜索命中的整本，排在单篇前面
    searchSeries() { return this.search ? this.seriesSearchResults : [] },
    feedItems() {
      const items = []
      this.visibleNotes.forEach((n, i) => {
        items.push({ kind: 'note', key: 'n-' + n.id, n })
      })
      return items
    },
  },
  methods: {
    // 合集封面坏图：藏掉破图图标，渐变底色还在，卡片照样能点
    onCoverError(e) { e.target.style.display = 'none' },
    // 轮播左右翻：一张卡宽一步，桌面藏了滚动条也有明确入口
    scrollBanner(dir) {
      const el = this.$refs.bannerScroll
      if (!el) return
      const card = el.querySelector('.banner-card')
      const step = card ? card.offsetWidth + 12 : 320
      el.scrollBy({ left: dir * step, behavior: 'smooth' })
    },
    onImgError(e) {
      e.target.style.display = 'none'
      // 该条笔记的图片全挂了就把整个图片区藏掉，不留一个孤零零的“共 N 张”
      const wrap = e.target.closest('.row-imgs')
      if (wrap && ![...wrap.querySelectorAll('img')].some((img) => img.style.display !== 'none')) {
        wrap.style.display = 'none'
      }
    },
    // 置顶优先：pinned_until 未过期的笔记排最前（次级排序保持原序）
    pinnedFirst(list) {
      const now = Date.now()
      const isPinned = (n) => n.pinned_until && new Date(n.pinned_until).getTime() > now
      return [...list].sort((a, b) => (isPinned(b) ? 1 : 0) - (isPinned(a) ? 1 : 0))
    },
    avatarOk(url) { return !!url && !this.brokenAvatars.has(url) },
    markAvatarBroken(url) { if (url) this.brokenAvatars.add(url) },
    // 切 tab/换词/刷新都会让在途的「加载更多」序号失效早退，
    // 它的 loading 必须有人复位，否则按钮永久卡在「正在加载…」
    resetMoreLoading() {
      this.feedMoreLoading = false
      this.searchMoreLoading = false
      this.searchSeriesMoreLoading = false
      this.searchUsersMoreLoading = false
      this.searchTagsMoreLoading = false
      this.seriesMoreLoading = false
    },
    async load(silent = false) {
      const seq = (this._feedSeq = (this._feedSeq || 0) + 1)
      this.resetMoreLoading()
      if (!silent) this.loading = true
      this.feedError = ''
      if (this.search) {
        // 换关键词/分类一律从第一页重来，旧分页状态清掉
        this.searchTotal = 0
        this.searchHasMore = false
        this.searchNextOffset = 0
        this.searchMoreLoading = false
        this.searchMoreError = ''
      }
      try {
        let rows
        if (this.search) {
          // 笔记搜索走后端 /api/search（offset 分页 + total/has_more），
          // 超过一页能加载更多，不再静默截在前 50 篇
          const params = { q: this.search, scope: 'public', limit: this.SEARCH_PAGE, offset: 0 }
          if (this.typeFilter) params.type = this.typeFilter
          const res = await api.get('/search', { params })
          if (seq !== this._feedSeq) return
          rows = res.data?.results || []
          this.searchTotal = res.data?.total ?? rows.length
          this.searchHasMore = !!res.data?.has_more
          this.searchNextOffset = this.SEARCH_PAGE
        } else {
          // 信息流：服务端排序+分页，只拉第一页；总数/还有没有走响应头。
          // 回前台静默刷新按已翻页数整段重拉（上限 100），不把人弹回第一页
          const keep = silent && this.notes.length ? Math.min(100, this.feedPage * this.FEED_PAGE) : this.FEED_PAGE
          const res = await api.get('/docs', { params: this.feedParams(1, keep) })
          if (seq !== this._feedSeq) return // 旧请求后回来不许盖新结果
          rows = res.data || []
          this.feedPage = Math.max(1, Math.ceil(rows.length / this.FEED_PAGE))
          this.feedTotal = Number(res.headers?.['x-total-count'] ?? rows.length)
          this.feedHasMore = res.headers?.['x-has-more'] === '1'
          this.feedMoreError = ''
        }
        this.notes = rows
        this.syncFollowed(rows)
        this.liked = {}; this.faved = {}
        for (const n of this.notes) {
          if (n.liked_by_me) this.liked[n.id] = true
          if (n.faved_by_me) this.faved[n.id] = true
        }
      } catch (e) {
        if (seq !== this._feedSeq) return
        // 以前静默吞掉：搜挂了显示「没有找到相关合集或公开笔记」，像真没有；
        // 有旧内容时留旧并明说下面还是之前的，不装成新结果
        this.feedError = this.notes.length
          ? t('没刷新成，下面还是之前的内容，可以重试。')
          : (this.search
            ? t('笔记这部分没搜成，可能是网络不通，可以重试。')
            : t('笔记没加载出来，可能是网络不通，可以重试。'))
      }
      if (seq !== this._feedSeq) return
      this.loading = false
      this.setupObserver()
    },
    // tab → 服务端排序参数；关注流服务端过滤（following: 1）
    feedParams(page, limit) {
      const sort = { recommend: 'recommend', hot: 'hot' }[this.tab] || 'latest'
      const params = { scope: 'public', sort: sort, page: page, limit: limit || this.FEED_PAGE }
      if (this.typeFilter) params.type = this.typeFilter
      if (this.tab === 'following') params.following = 1
      return params
    },
    // 话题分类与篇数（服务端数全量，信息流一页数不全）；失败保留旧 chips
    async loadTypes() {
      try {
        const res = await api.get('/docs/types')
        const types = (res.data || []).map((x) => x.type).filter(Boolean)
        if (types.length) this.allTypes = types
      } catch { /* chips 是辅助入口，拉不到用当前页分类兜底，不挡信息流 */ }
    },
    // 信息流加载更多：接服务端下一页去重追加；失败明说、保留已显示、
    // 可重试同一页；连点只发一次；切 tab/换话题后旧请求不许盖新结果
    async loadMoreFeed() {
      if (this.feedMoreLoading || !this.feedHasMore || this.search || this.tab === 'series') return
      const seq = this._feedSeq
      const nextPage = this.feedPage + 1
      this.feedMoreLoading = true
      this.feedMoreError = ''
      try {
        const res = await api.get('/docs', { params: this.feedParams(nextPage) })
        if (seq !== this._feedSeq) return
        const rows = res.data || []
        this.syncFollowed(rows)
        this.notes = mergeNotePage(this.notes, rows)
        for (const n of rows) {
          if (n.liked_by_me) this.liked[n.id] = true
          if (n.faved_by_me) this.faved[n.id] = true
        }
        this.feedPage = nextPage
        this.feedTotal = Number(res.headers?.['x-total-count'] ?? this.feedTotal)
        this.feedHasMore = res.headers?.['x-has-more'] === '1'
      } catch (e) {
        if (seq !== this._feedSeq) return
        this.feedMoreError = t('更多笔记没加载出来，已显示的还在，可以重试')
      }
      if (seq === this._feedSeq) this.feedMoreLoading = false
      this.setupObserver()
    },
    searchMoreLabel,
    // 加载更多笔记：接后端 offset 追加下一页；失败明说、保留已显示的、
    // 可重试同一页；连点只发一次；换词后旧请求回来不许盖新结果
    async loadMoreSearchNotes() {
      if (this.searchMoreLoading || !this.searchHasMore || !this.search) return
      const seq = this._feedSeq
      const offset = this.searchNextOffset
      this.searchMoreLoading = true
      this.searchMoreError = ''
      try {
        const params = { q: this.search, scope: 'public', limit: this.SEARCH_PAGE, offset }
        if (this.typeFilter) params.type = this.typeFilter
        const res = await api.get('/search', { params })
        if (seq !== this._feedSeq) return
        const rows = res.data?.results || []
        this.syncFollowed(rows)
        this.notes = mergeNotePage(this.notes, rows)
        for (const n of rows) {
          if (n.liked_by_me) this.liked[n.id] = true
          if (n.faved_by_me) this.faved[n.id] = true
        }
        this.searchTotal = res.data?.total ?? this.searchTotal
        this.searchHasMore = !!res.data?.has_more
        this.searchNextOffset = offset + this.SEARCH_PAGE
      } catch (e) {
        if (seq !== this._feedSeq) return
        this.searchMoreError = t('更多笔记没加载出来，已显示的还在，可以重试')
      }
      if (seq === this._feedSeq) this.searchMoreLoading = false
    },
    loadMe() {
      try { this.me = JSON.parse(localStorage.getItem('kb_user') || 'null') } catch { this.me = null }
    },
    async loadFollowing() {
      if (!this.me?.id) return
      try {
        const res = await api.get('/users/' + this.me.id + '/following?limit=200&offset=0')
        // 并集不整集覆盖：关注列表只回前 200 人，逐行 author_followed_by_me
        // 同步进来的第 201+ 位作者不能被这次回来抹掉（会谎报「+ 关注」，
        // 点下去无确认取关）。本会话里明确取关的人已从同步集删掉，不复活。
        this.followingIds = new Set([...(res.data || []).map((u) => u.id),
          ...(this._syncedFollowed || [])])
        this.followingLoaded = true
        this.followingError = ''
      } catch (e) {
        // 拉不到不下「没关注任何人」的结论，明说可重试
        if (!this.followingLoaded) this.followingError = t('关注列表没加载出来，可能是网络不通，可以重试。')
      }
    },
    async toggleFollow(uid, name) {
      if (this.followBusy[uid]) return
      // 取关先确认并点名：已关注按钮一碰就取关，误点找不回来
      if (this.followingIds.has(uid)) {
        try {
          await confirmDialog(t('确定取消关注「{a}」吗？', { a: name || '' }), t('取消关注'),
            { confirmButtonText: t('取消关注'), cancelButtonText: t('再想想'), type: 'warning' })
        } catch (e) { return }
      }
      this.followBusy = { ...this.followBusy, [uid]: true }
      try {
        const res = await api.post('/follows/toggle', { user_id: uid })
        const s = new Set(this.followingIds)
        if (!this._syncedFollowed) this._syncedFollowed = new Set()
        if (res.data?.following) { s.add(uid); this._syncedFollowed.add(uid) }
        else { s.delete(uid); this._syncedFollowed.delete(uid) }
        this.followingIds = s
        // 关注流里取关后，该作者的笔记立刻离开列表；再整段静默重拉
        // 补位——只本地删行会让服务端分页整体前移，下一页跳过被顶进
        // 已翻区间的笔记永远翻不到，总数也只扣了已显示的几篇
        if (!res.data?.following && this.tab === 'following' && !this.search) {
          this.notes = this.notes.filter((n) => n.user_id !== uid)
          this.load(true)
        }
      } catch (e) {
        if (e.response?.status === 401) { this.requireLogin('关注作者'); return }
        toast.error(e.response?.data?.error || t('没操作成，可能是网络不通，可以重试'))
      } finally {
        const b = { ...this.followBusy }; delete b[uid]; this.followBusy = b
      }
    },
    // 游客点需要账号的动作：明说并去登录，登录后回广场（不点了没反应）
    requireLogin(what) {
      // 整句作 key：英文语序与中文不同，拼 what 会出病句
      const msgs = {
        '搜人': '登录后才能搜人',
        '看关注动态': '登录后才能看关注动态',
        '关注作者': '登录后才能关注作者',
        '发布笔记': '登录后才能发布笔记',
        '点赞': '登录后才能点赞',
        '收藏': '登录后才能收藏',
        '分享': '登录后才能分享',
      }
      toast.warning(t(msgs[what] || '登录后才能这样做'))
      this.$router.push({ path: '/login', query: { redirect: '/zhiyu/notes' } })
    },
    // 回前台静默刷新信息流（定案）：不闪骨架、不丢已滑到的位置；搜索中不打断
    onVisible() {
      if (document.hidden || this.search) return
      if (this.tab !== 'series') {
        this.load(true)
        this.loadFollowing()
      }
      this.refreshSeries()
    },
    // 合集横幅/合集栏回前台也刷新（此前 loadSeries 一次性守卫，
    // 新合集/新章节要整页重进才看得到）；保留已翻本数，失败留旧明说
    async refreshSeries() {
      if (this.seriesLoading || this.seriesMoreLoading || this.seriesRefreshing) return
      if (!this.seriesLoaded) { this.loadSeries(true); return }
      const keep = this.seriesItems.length
      if (keep > 100 || (this.seriesHasMore && keep % 50)) return
      // 序号作废在途翻页、刷新标志挡住新翻页：不许翻页追加后被刷新整表吞掉
      const seq = (this._seriesSeq = (this._seriesSeq || 0) + 1)
      this.seriesRefreshing = true
      try {
        const r = await api.get('/series', { params: { limit: Math.max(50, keep), page: 1 } })
        if (seq !== this._seriesSeq) return
        const d = r.data.data || {}
        this.seriesItems = d.items || []
        this.seriesPage = Math.max(1, Math.ceil(this.seriesItems.length / 50))
        this.seriesTotal = d.total ?? this.seriesItems.length
        this.seriesHasMore = this.seriesItems.length < this.seriesTotal
        this.seriesStale = ''
      } catch (e) {
        if (seq !== this._seriesSeq) return
        if (this.seriesItems.length) this.seriesStale = t('合集刚才没刷新成功，下面还是之前的内容。')
      } finally {
        if (seq === this._seriesSeq) this.seriesRefreshing = false
      }
    },
    seriesMeta,
    async loadSeries(silent = false) {
      if (this.seriesLoaded || this.seriesLoading) return
      const seq = (this._seriesSeq = (this._seriesSeq || 0) + 1)
      this.seriesLoading = true
      this.seriesError = ''
      try {
        const r = await api.get('/series', { params: { limit: 50, page: 1 } })
        if (seq !== this._seriesSeq) return
        const d = r.data.data || {}
        this.seriesItems = d.items || []
        this.seriesPage = 1
        this.seriesTotal = d.total ?? this.seriesItems.length
        this.seriesHasMore = !!d.has_more
        this.seriesLoaded = true
      } catch (e) {
        if (seq !== this._seriesSeq) return
        // 静默预拉失败也记错误：用户切到合集 tab 时看到的是明说+重试，
        // 不是「还没有合集」假空态
        this.seriesError = t('合集没加载出来，可能是网络不通，重新加载看看。')
      } finally {
        if (seq === this._seriesSeq) this.seriesLoading = false
      }
    },
    // 合集 tab 查看更多：接后端分页追加，失败保留已显示、可重试同一页
    async loadMoreSeries() {
      if (this.seriesMoreLoading || this.seriesRefreshing || !this.seriesHasMore) return
      const seq = this._seriesSeq
      const nextPage = this.seriesPage + 1
      this.seriesMoreLoading = true
      this.seriesMoreError = ''
      try {
        const r = await api.get('/series', { params: { limit: 50, page: nextPage } })
        if (seq !== this._seriesSeq) return
        const d = r.data.data || {}
        const seen = new Set(this.seriesItems.map(x => x.id))
        this.seriesItems = this.seriesItems.concat((d.items || []).filter(x => !seen.has(x.id)))
        this.seriesPage = nextPage
        this.seriesTotal = d.total ?? this.seriesTotal
        this.seriesHasMore = !!d.has_more
      } catch (e) {
        if (seq !== this._seriesSeq) return
        this.seriesMoreError = t('更多合集没加载出来，已显示的还在，可以重试')
      } finally {
        this.seriesMoreLoading = false
      }
    },
    // 服务端逐行带 author_followed_by_me：并入关注集。关注列表只回
    // 前 200 人，关注超 200 时靠它才不把已关注作者谎报成「+ 关注」
    // （点下去会无确认地取关）。
    syncFollowed(rows) {
      const hit = (rows || []).filter((n) => n.author_followed_by_me && n.user_id)
      if (!hit.length) return
      if (!this._syncedFollowed) this._syncedFollowed = new Set()
      const s = new Set(this.followingIds)
      hit.forEach((n) => { s.add(n.user_id); this._syncedFollowed.add(n.user_id) })
      this.followingIds = s
    },
    setTab(key) {
      // 搜索中切 tab = 退出搜索去那个 tab：此前只换高亮、内容还是
      // 搜索结果，合集 tab 下连清除入口都藏了（2026-12-30 二走）
      if (this.search) this.clearSearchState()
      this.tab = key
      // tab 进 URL：刷新/点进笔记再回退，落在同一个 tab（与好友/动态同口径）
      if (this.$route.query.tab !== key) {
        this.$router.replace({ query: { ...this.$route.query, tab: key } })
      }
      if (key === 'following') this.loadFollowing()
      if (key === 'series') {
        if (!this.seriesLoaded) this.loadSeries()
      } else if (!this.search) {
        // 每个 tab 排序不同：向服务端要该排序的第一页，不本地重排
        this.load()
      }
      this.setupObserver()
    },
    setTopic(t) {
      this.typeFilter = t
      this.load()
      if (this.search) this.loadSearchSeries()
    },
    // 合集真搜索：走后端 /series?q=（标题/简介/作者/章节标题/正文，
    // 不再只拿最近 50 本前端匹配）。接口失败不静默装没事：回退到
    // 已拉到的最近合集里匹配，并明说只搜了最近的、给重试。
    async loadSearchSeries() {
      const q = String(this.search || '').trim()
      // 搜词/分类变化一律从第一页重来，旧分页状态清掉
      this.searchSeriesPage = 1
      this.searchSeriesHasMore = false
      this.searchSeriesTotal = 0
      this.searchSeriesMoreError = ''
      if (!q) { this.seriesSearchResults = []; this.searchSeriesError = ''; return }
      const seq = (this._seriesSearchSeq = (this._seriesSearchSeq || 0) + 1)
      this.searchSeriesLoading = true
      this.searchSeriesError = ''
      try {
        const params = { q, limit: 6, page: 1 }
        if (this.typeFilter) params.type = this.typeFilter
        const r = await api.get('/series', { params })
        if (seq !== this._seriesSearchSeq) return
        const d = r.data.data || {}
        this.seriesSearchResults = d.items || []
        this.searchSeriesHasMore = !!d.has_more
        this.searchSeriesTotal = d.total || this.seriesSearchResults.length
      } catch (e) {
        if (seq !== this._seriesSearchSeq) return
        await this.loadSeries(true)
        if (seq !== this._seriesSearchSeq) return
        this.seriesSearchResults = matchSeries(this.seriesItems, q)
        this.searchSeriesHasMore = false
        this.searchSeriesError = t('合集搜索没连上，下面只是在最近的合集里找的，可能不全')
      }
      if (seq === this._seriesSearchSeq) this.searchSeriesLoading = false
    },
    // 查看更多：接后端分页追加下一页；失败明说、保留已加载的、可重试同一页
    async loadMoreSearchSeries() {
      if (this.searchSeriesMoreLoading || !this.searchSeriesHasMore) return
      const q = String(this.search || '').trim()
      if (!q) return
      const seq = this._seriesSearchSeq
      const nextPage = this.searchSeriesPage + 1
      this.searchSeriesMoreLoading = true
      this.searchSeriesMoreError = ''
      try {
        const params = { q, limit: 6, page: nextPage }
        if (this.typeFilter) params.type = this.typeFilter
        const r = await api.get('/series', { params })
        if (seq !== this._seriesSearchSeq) return
        const d = r.data.data || {}
        const seen = new Set(this.seriesSearchResults.map(x => x.id))
        this.seriesSearchResults = this.seriesSearchResults.concat(
          (d.items || []).filter(x => !seen.has(x.id)))
        this.searchSeriesPage = nextPage
        this.searchSeriesHasMore = !!d.has_more
        this.searchSeriesTotal = d.total || this.searchSeriesTotal
      } catch (e) {
        if (seq !== this._seriesSearchSeq) return
        this.searchSeriesMoreError = t('更多合集没加载出来，已显示的还在，可以重试')
      }
      if (seq === this._seriesSearchSeq) this.searchSeriesMoreLoading = false
    },
    // 用户搜索：后端 /users/search 分页（登录才有；游客区里明说去登录）。
    // 失败明说「用户这部分没搜成」不装没有；换词旧请求不串。
    async loadSearchUsers() {
      const q = String(this.search || '').trim()
      this.searchUsers = []; this.searchUsersTotal = 0; this.searchUsersNextOffset = 0
      this.searchUsersHasMore = false; this.searchUsersMoreError = ''
      if (!q || !this.me) { this.searchUsersError = ''; this.searchUsersLoading = false; return }
      const seq = (this._searchUsersSeq = (this._searchUsersSeq || 0) + 1)
      this.searchUsersLoading = true
      this.searchUsersError = ''
      try {
        const r = await api.get('/users/search', { params: { q, offset: 0, limit: 5 } })
        if (seq !== this._searchUsersSeq) return
        this.searchUsers = r.data?.items || []
        // 后端给了 is_following，同步进关注集，按钮不谎报「+ 关注」
        const fs = new Set(this.followingIds)
        for (const u of this.searchUsers) { if (u.is_following) fs.add(u.id) }
        this.followingIds = fs
        this.searchUsersTotal = r.data?.total ?? this.searchUsers.length
        this.searchUsersHasMore = !!r.data?.has_more
        this.searchUsersNextOffset = 5
      } catch (e) {
        if (seq !== this._searchUsersSeq) return
        this.searchUsersError = t('用户这部分没搜成，可能是网络不通，可以重试')
      }
      if (seq === this._searchUsersSeq) this.searchUsersLoading = false
    },
    async loadMoreSearchUsers() {
      if (this.searchUsersMoreLoading || !this.searchUsersHasMore) return
      const q = String(this.search || '').trim()
      if (!q) return
      const seq = this._searchUsersSeq
      this.searchUsersMoreLoading = true
      this.searchUsersMoreError = ''
      try {
        const offset = this.searchUsersNextOffset
        const r = await api.get('/users/search', { params: { q, offset, limit: 5 } })
        if (seq !== this._searchUsersSeq) return
        const seen = new Set(this.searchUsers.map(x => x.id))
        const moreUsers = (r.data?.items || []).filter(x => !seen.has(x.id))
        const fs2 = new Set(this.followingIds)
        for (const u of moreUsers) { if (u.is_following) fs2.add(u.id) }
        this.followingIds = fs2
        this.searchUsers = this.searchUsers.concat(moreUsers)
        this.searchUsersTotal = r.data?.total ?? this.searchUsersTotal
        this.searchUsersHasMore = !!r.data?.has_more
        this.searchUsersNextOffset = offset + 5
      } catch (e) {
        if (seq !== this._searchUsersSeq) return
        this.searchUsersMoreError = t('更多用户没加载出来，已显示的还在，可以重试')
      }
      if (seq === this._searchUsersSeq) this.searchUsersMoreLoading = false
    },
    // 标签搜索：后端 /search/tags 只数公开篇；点标签按标签名搜笔记
    async loadSearchTags() {
      const q = String(this.search || '').trim()
      this.searchTags = []; this.searchTagsTotal = 0; this.searchTagsNextOffset = 0
      this.searchTagsHasMore = false; this.searchTagsMoreError = ''
      if (!q) { this.searchTagsError = ''; this.searchTagsLoading = false; return }
      const seq = (this._searchTagsSeq = (this._searchTagsSeq || 0) + 1)
      this.searchTagsLoading = true
      this.searchTagsError = ''
      try {
        const r = await api.get('/search/tags', { params: { q, offset: 0, limit: 10 } })
        if (seq !== this._searchTagsSeq) return
        this.searchTags = r.data?.items || []
        this.searchTagsTotal = r.data?.total ?? this.searchTags.length
        this.searchTagsHasMore = !!r.data?.has_more
        this.searchTagsNextOffset = 10
      } catch (e) {
        if (seq !== this._searchTagsSeq) return
        this.searchTagsError = t('标签这部分没搜成，可能是网络不通，可以重试')
      }
      if (seq === this._searchTagsSeq) this.searchTagsLoading = false
    },
    async loadMoreSearchTags() {
      if (this.searchTagsMoreLoading || !this.searchTagsHasMore) return
      const q = String(this.search || '').trim()
      if (!q) return
      const seq = this._searchTagsSeq
      this.searchTagsMoreLoading = true
      this.searchTagsMoreError = ''
      try {
        const offset = this.searchTagsNextOffset
        const r = await api.get('/search/tags', { params: { q, offset, limit: 10 } })
        if (seq !== this._searchTagsSeq) return
        const seen = new Set(this.searchTags.map(x => x.name))
        this.searchTags = this.searchTags.concat((r.data?.items || []).filter(x => !seen.has(x.name)))
        this.searchTagsTotal = r.data?.total ?? this.searchTagsTotal
        this.searchTagsHasMore = !!r.data?.has_more
        this.searchTagsNextOffset = offset + 10
      } catch (e) {
        if (seq !== this._searchTagsSeq) return
        this.searchTagsMoreError = t('更多标签没加载出来，已显示的还在，可以重试')
      }
      if (seq === this._searchTagsSeq) this.searchTagsMoreLoading = false
    },
    // 上下键在历史/热门里选（绕回头尾）；选中后回车搜选中的词
    moveSearchPick(dir) {
      const n = this.searchPicks.length
      if (!n) return
      this.searchPick = this.searchPick < 0
        ? (dir > 0 ? 0 : n - 1)
        : (this.searchPick + dir + n) % n
      // 选中项滚进视野：历史+热门一多，选中在屏外等于没选
      this.$nextTick(() => {
        document.getElementById('ss-pick-' + this.searchPick)
          ?.scrollIntoView({ block: 'nearest' })
      })
    },
    submitSearch() {
      const picked = this.searchPick >= 0 ? this.searchPicks[this.searchPick] : ''
      if (picked) this.searchDraft = picked
      this.searchPick = -1
      this.search = this.searchDraft.trim()
      this.pushHistory(this.search)
      this.searchOpen = false
      if (this.tab === 'series') this.tab = 'recommend'
      this.loadSearchSeries()
      this.loadSearchUsers()
      this.loadSearchTags()
      this.load()
    },
    cancelSearch() {
      this.searchDraft = this.search // 取消：草稿丢弃，已生效结果原样保留
      this.searchOpen = false
    },
    // 清搜索状态本体（不拉数据）：切 tab 退出搜索与点「清除搜索」共用一份
    clearSearchState() {
      this.resetMoreLoading()
      this.search = ''
      this.searchDraft = ''
      this.seriesSearchResults = []
      this.searchSeriesError = ''
      this.searchSeriesPage = 1
      this.searchSeriesHasMore = false
      this.searchSeriesTotal = 0
      this.searchSeriesMoreError = ''
      this.searchTotal = 0
      this.searchHasMore = false
      this.searchNextOffset = 0
      this.searchMoreLoading = false
      this.searchMoreError = ''
      this._seriesSearchSeq = (this._seriesSearchSeq || 0) + 1
      this.searchSeriesLoading = false
      this._searchUsersSeq = (this._searchUsersSeq || 0) + 1
      this._searchTagsSeq = (this._searchTagsSeq || 0) + 1
      this.searchUsers = []; this.searchUsersError = ''; this.searchUsersLoading = false
      this.searchUsersTotal = 0; this.searchUsersHasMore = false; this.searchUsersMoreError = ''; this.searchUsersNextOffset = 0
      this.searchTags = []; this.searchTagsError = ''; this.searchTagsLoading = false
      this.searchTagsTotal = 0; this.searchTagsHasMore = false; this.searchTagsMoreError = ''; this.searchTagsNextOffset = 0
    },
    clearSearch() {
      this.clearSearchState()
      this.load()
    },
    openSearch() {
      this.searchPick = -1
      this.searchDraft = this.search
      this.searchOpen = true
      this.loadHistory()
      this.loadHotSearches()
      this.$nextTick(() => { this.$refs.searchInputRef?.focus() })
    },
    async loadHotSearches() {
      try {
        const r = await api.get('/search/hot', { params: { limit: 10 } })
        const items = Array.isArray(r.data?.items) ? r.data.items : []
        this.hotTerms = items.map((x) => x.term).filter(Boolean)
      } catch { /* 拉不到就留旧的；一次都没拉到则整块不显示，不编假词 */ }
    },
    // 历史按账号分开：此前全局一份，换账号/游客能看到上一人搜过
    // 什么；旧全局 key 不再读（读了就又漏给当前账号），游客单独一份
    searchHistKey() {
      this.loadMe()
      return 'kb-search-hist:' + (this.me?.id || 'guest')
    },
    loadHistory() {
      try {
        const raw = JSON.parse(localStorage.getItem(this.searchHistKey()) || '[]')
        // 坏数据（非数组/混非字符串）只认字符串，去重截 10，不崩浮层
        this.searchHistory = Array.isArray(raw)
          ? [...new Set(raw.filter((x) => typeof x === 'string' && x.trim()))].slice(0, 10)
          : []
      } catch { this.searchHistory = [] }
    },
    pushHistory(q) {
      const k = String(q || '').trim()
      if (!k) return
      this.loadHistory() // 按当前账号重读，换号后旧列表不串进新账号
      const list = [k, ...this.searchHistory.filter((x) => x !== k)].slice(0, 10)
      this.searchHistory = list
      try { localStorage.setItem(this.searchHistKey(), JSON.stringify(list)) } catch { /* 忽略 */ }
    },
    clearHistory() {
      this.searchHistory = []
      try { localStorage.removeItem(this.searchHistKey()) } catch { /* 忽略 */ }
    },
    applySearch(q) {
      this.searchDraft = q
      this.submitSearch()
    },
    expandComposer() { this.composerOpen = true; if (!this.draftType) this.draftType = this.draftTypes[0] || '' },
    goEditor() { this.$router.push('/zhiyu/edit') },
    pickImages() { this.$refs.imgInputRef?.click() },
    // 发布框配图：复用编辑器封面的 /api/upload/image（file 字段，2MB 上限），最多 5 张
    async onImagesPicked(e) {
      const files = [...(e.target.files || [])]
      e.target.value = ''
      if (!files.length) return
      const room = 5 - this.draftImages.length
      if (room <= 0) { toast.warning(t('最多 5 张图')); return }
      const picked = files.slice(0, room)
      if (files.length > room) toast.warning(t('最多 5 张图，只取了前 {n} 张', { n: room }))
      this.uploadingImg = true
      for (const f of picked) {
        if (!/^image\//.test(f.type)) { toast.warning(t('只能上传图片')); continue }
        const fd = new FormData()
        fd.append('file', f)
        try {
          const r = await api.post('/upload/image', fd)
          if (r.data?.url) this.draftImages.push(r.data.url)
        } catch (err) {
          toast.error(err.response?.data?.error || t('图片上传失败'))
        }
      }
      this.uploadingImg = false
    },
    removeDraftImage(i) { this.draftImages.splice(i, 1) },
    async publishDraft() {
      if (this.uploadingImg) { toast.warning(t('图片还在上传，等传完再发布')); return }
      // 未登录不调接口：直接提示并去登录页，不再让后端 401 的 "unauthorized" 原样弹出来
      if (!this.me) { this.requireLogin('发布笔记'); return }
      const title = this.draftTitle.trim()
      if (!title) { toast.warning(t('先写个标题')); return }
      const type = this.draftType || this.draftTypes[0]
      this.publishing = true
      // 配图缀正文末尾，信息流直接出图
      const content = this.draftContent + this.draftImages.map((u) => '\n![](' + u + ')').join('')
      try {
        const res = await api.post('/docs', {
          title,
          content,
          type,
          visibility: this.draftVisibility,
        })
        const isPublic = this.draftVisibility === 'public'
        // 分类下发异类不串列
        const inCurrentFilter = !this.typeFilter || type === this.typeFilter
        if (isPublic && res.data && inCurrentFilter) {
          const now = new Date().toISOString().slice(0, 19).replace('T', ' ')
          this.notes.unshift({
            id: res.data.id, public_id: res.data.public_id, slug: res.data.slug,
            title, content, type,
            user_id: this.me?.id, author_nickname: this.meName, author_username: this.me?.username,
            author_avatar: this.meAvatar, author_public_id: this.me?.public_id,
            likes_count: 0, favorites_count: 0, comments_count: 0, downloads_count: 0,
            updated_at: now, created_at: now, preview_imgs: [...this.draftImages],
          })
          if (!this.allTypes.includes(type)) this.allTypes.push(type)
          if (!this.search) this.feedTotal += 1
          toast.success(t('已发布到广场'))
        } else if (isPublic && res.data) {
          if (!this.allTypes.includes(type)) this.allTypes.push(type)
          toast.success(t('已发布，切到「全部」能看到'))
        } else {
          toast.success(t('已保存为私密笔记'))
        }
        this.draftTitle = ''; this.draftContent = ''; this.draftImages = []
        this.composerOpen = false
      } catch (e) {
        // 401（登录过期）不说 "unauthorized"，只说请先登录
        if (e.response?.status === 401) { this.requireLogin('发布笔记'); return }
        toast.error(e.response?.data?.error || t('发布失败'))
      } finally {
        // 401 早退也不能把按钮永久卡在「发布中…」
        this.publishing = false
      }
    },
    async toggleLike(n) {
      if (!this.me) { this.requireLogin('点赞'); return }
      const key = 'like' + n.id
      if (this.busyActions[key]) return
      this.busyActions = { ...this.busyActions, [key]: true }
      // 即时反馈：先翻转状态和数字，失败回滚（与动态页同口径）
      const wasLiked = !!this.liked[n.id]
      const prevCount = n.likes_count
      this.liked[n.id] = !wasLiked
      if (typeof n.likes_count === 'number') n.likes_count = Math.max(0, n.likes_count + (wasLiked ? -1 : 1))
      try {
        if (wasLiked) {
          await api.delete('/notes/' + n.id + '/like')
        } else {
          const res = await api.post('/notes/' + n.id + '/like')
          if (res.data && typeof res.data.likes_count === 'number') n.likes_count = res.data.likes_count
        }
      } catch (e) {
        if (e.response?.data?.error === 'already_liked') {
          this.liked[n.id] = true // 别处已赞：已达成，不回滚不弹英文码
        } else {
          this.liked[n.id] = wasLiked // 回滚
          n.likes_count = prevCount
          if (e.response?.status === 401) { this.requireLogin('点赞'); return }
          toast.error(t('点赞没成，可能是网络不通，可以重试'))
        }
      } finally {
        const b = { ...this.busyActions }; delete b[key]; this.busyActions = b
      }
    },
    async toggleFav(n) {
      if (!this.me) { this.requireLogin('收藏'); return }
      const key = 'fav' + n.id
      if (this.busyActions[key]) return
      this.busyActions = { ...this.busyActions, [key]: true }
      const wasFaved = !!this.faved[n.id]
      const prevCount = n.favorites_count
      this.faved[n.id] = !wasFaved
      if (typeof n.favorites_count === 'number') n.favorites_count = Math.max(0, n.favorites_count + (wasFaved ? -1 : 1))
      try {
        if (wasFaved) await api.delete('/notes/' + n.id + '/favorite')
        else await api.post('/notes/' + n.id + '/favorite')
      } catch (e) {
        if (e.response?.data?.error === 'already_favorited') {
          this.faved[n.id] = true // 别处已藏：已达成，不回滚不弹英文码
        } else {
          this.faved[n.id] = wasFaved // 回滚
          n.favorites_count = prevCount
          if (e.response?.status === 401) { this.requireLogin('收藏'); return }
          toast.error(t('收藏没成，可能是网络不通，可以重试'))
        }
      } finally {
        const b = { ...this.busyActions }; delete b[key]; this.busyActions = b
      }
    },
    async shareNote(n) {
      if (!this.me) { this.requireLogin('分享'); return }
      const key = 'share' + n.id
      if (this.busyActions[key]) return
      this.busyActions = { ...this.busyActions, [key]: true }
      try {
        await api.post('/notes/' + n.id + '/share')
        this.shared[n.id] = true
        if (typeof n.shares_count === 'number') n.shares_count += 1
        toast.success(t('已分享'))
      } catch (e) {
        if (e.response && e.response.status === 409) {
          this.shared[n.id] = true
          toast.info(t('你已经分享过这篇笔记'))
        } else if (e.response?.status === 401) {
          this.requireLogin('分享')
        } else {
          toast.error(e.response?.data?.error || t('分享没成，可能是网络不通，可以重试'))
        }
      } finally {
        const b = { ...this.busyActions }; delete b[key]; this.busyActions = b
      }
    },
    openNote(id) { this.$router.push('/zhiyu/notes/' + id + '?from=notes') },
    openNoteComment(id) { this.$router.push('/zhiyu/notes/' + id + '?from=notes&focus=comment') },
    goUser(uid) { if (uid) this.$router.push('/zhiyu/user/' + uid) },
    goRankings() { this.$router.push('/zhiyu/rankings') },
    showMore() { this.loadMoreFeed() },
    // 无限滚动：滑到底自动向服务端续拉下一页（也有手动加载更多按钮兜底）
    setupObserver() {
      // 分页刚失败：不重新观察哨兵。哨兵还在视口里，重新观察会立刻
      // 再触发加载、失败、再观察……变成每秒几十次的自动重试环，
      // 错误提示也永远闪没。等用户点「重试」（loadMoreFeed 清掉
      // feedMoreError 并在成功后重新 setupObserver）或切 tab/分类
      // 重新 load 后，才恢复自动续拉。
      if (this.feedMoreError) return
      if (this._io) { this._io.disconnect(); this._io = null }
      this.$nextTick(() => {
        const el = this.$refs.moreSentinel
        if (!el || typeof IntersectionObserver === 'undefined') return
        this._io = new IntersectionObserver((entries) => {
          if (entries.some((en) => en.isIntersecting)) this.showMore()
        }, { rootMargin: '240px 0px' })
        this._io.observe(el)
      })
    },
    previewText(n) {
      const s = cleanText(n.content)
      if (this.expandedIds.has(n.id)) return s
      if (s.length > 120) return s.slice(0, 120) + '…'
      return s
    },
    // 搜索摘要优先（P2-24：服务端已给带 <mark> 高亮的 excerpt，转义过可直接 v-html）；
    // 非搜索行用纯文本预览（转义后插，避免正文里的 < 被当标签解析）
    previewHtml(n) {
      if (n.excerpt) return n.excerpt
      return escapeHtml(this.previewText(n))
    },
    hasLongPreview(n) { if (n.excerpt) return false; return cleanText(n.content).length > 120 },
    isExpanded(id) { return this.expandedIds.has(id) },
    toggleExpand(id) {
      const s = new Set(this.expandedIds)
      if (s.has(id)) s.delete(id)
      else s.add(id)
      this.expandedIds = s
    },
    // 正文里的图片（优先用后端提取的 preview_imgs），最多 3 张
    thumbUrl,
    imagesOf(n) {
      if (n.preview_imgs && n.preview_imgs.length) return n.preview_imgs.slice(0, 3)
      const urls = []
      const re = /!\[[^\]]*\]\(([^)\s]+)(?:\s+["'][^"']*["'])?\)/g
      let m
      const c = n.content || ''
      while ((m = re.exec(c)) && urls.length < 3) {
        const u = m[1]
        if (/^\/uploads\//.test(u) || /\.(?:png|jpe?g|gif|webp)(?:[?#]|$)/i.test(u)) urls.push(u)
      }
      return urls
    },
    // 图片总数（后端最多提取 5 张）：用于“共 N 张”提示
    imageTotal(n) {
      if (n.preview_imgs && n.preview_imgs.length) return n.preview_imgs.length
      const re = /!\[[^\]]*\]\(([^)\s]+)(?:\s+["'][^"']*["'])?\)/g
      const c = n.content || ''
      let count = 0
      let m
      while ((m = re.exec(c))) {
        const u = m[1]
        if (/^\/uploads\//.test(u) || /\.(?:png|jpe?g|gif|webp)(?:[?#]|$)/i.test(u)) count++
      }
      return count
    },
    timeAgo(s) {
      if (!s) return ''
      const d = new Date(String(s).replace(' ', 'T'))
      if (Number.isNaN(d.getTime())) return ''
      const diff = (Date.now() - d.getTime()) / 1000
      if (diff < 3600) { const m = Math.max(1, Math.floor(diff / 60)); return m === 1 ? t('1 分钟前') : t('{n} 分钟前', { n: m }) }
      if (diff < 86400) { const h = Math.floor(diff / 3600); return h === 1 ? t('1 小时前') : t('{n} 小时前', { n: h }) }
      if (diff < 86400 * 30) { const dd = Math.floor(diff / 86400); return dd === 1 ? t('1 天前') : t('{n} 天前', { n: dd }) }
      return t('{m}月{d}日', { m: d.getMonth() + 1, d: d.getDate() })
    },
  },
  watch: {
    // 浏览器前进/后退改了 ?tab= 时界面跟上（setTab 自己 replace 的同值不触发）
    '$route.query.tab'(v) {
      if (v && v !== this.tab && this.tabs.some((x) => x.key === v)) this.setTab(v)
    },
  },
  mounted() {
    this.loadMe()
    this.loadHistory()
    // 支持从首页科目图谱带 ?type= / ?search= 进来
    const tp = this.$route.query.type
    if (tp) this.typeFilter = String(tp)
    const tb = this.$route.query.tab
    if (this.tabs.some((x) => x.key === tb)) this.tab = tb
    const sq = this.$route.query.search
    if (sq) { this.search = String(sq) }
    if (this.tab === 'series') this.loadSeries()
    else { this.load(); this.loadSeries(true) }
    this.loadTypes()
    this.loadFollowing()
    if (this.search) { this.loadSearchSeries(); this.loadSearchUsers(); this.loadSearchTags() }
    document.addEventListener('visibilitychange', this.onVisible)
    window.addEventListener('zhiyu:net-recovered', this.onVisible)
  },
  beforeUnmount() {
    if (this._io) { this._io.disconnect(); this._io = null }
    document.removeEventListener('visibilitychange', this.onVisible)
    window.removeEventListener('zhiyu:net-recovered', this.onVisible)
  },
}
</script>

<style scoped>
.square-page {
  max-width: var(--content-full);
  margin: 0 auto;
  padding: var(--page-pad-top) 20px 80px;
  min-height: 100vh;
  box-sizing: border-box;
  position: relative;
}

/* ── 单栏信息流居中：原右栏与推荐/最新流重复、汇总数口径不真，整栏删除 ── */
.square-layout { display: flex; justify-content: center; }
.sq-main { flex: 0 1 760px; min-width: 0; width: 100%; }
/* 桌面宽屏放宽一档（2026-12-29）：760 信息流在 1920（扣侧栏 1680）只占不到半屏 */
@media (min-width: 1440px) {
  .sq-main { flex-basis: 960px; }
}
@media (min-width: 1760px) {
  .square-page { max-width: 1680px; }
  .sq-main { flex-basis: 1120px; }
}

/* ── 顶栏：搜索入口（微博式：顶栏常驻，替代悬浮按钮） ── */
.sq-tabrow { display: flex; align-items: center; gap: var(--sp-3); border-bottom: 1px solid var(--hairline, var(--border)); margin-bottom: 10px; }
.sq-tabrow .sq-tabs { flex: 1; min-width: 0; border-bottom: none; margin-bottom: 0; }
.sq-search {
  display: flex; align-items: center; gap: var(--sp-2); min-height: 40px; box-sizing: border-box;
  flex: 0 1 300px; box-sizing: border-box;
  padding: 8px 14px; border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--btn-bg);
  color: var(--text2); font-size: 13px; cursor: pointer; text-align: left;
  white-space: nowrap; overflow: hidden;
}
@media (max-width: 640px) {
  .sq-search { flex: 0 0 40px; width: 40px; height: 40px; padding: 0; justify-content: center; }
  .sq-search-txt { display: none; }
}
/* 合集横幅轮播：卡宽固定不拉宽，横向滚动露头 */
.series-banner { margin-bottom: 12px; }
.banner-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.banner-nav { display: inline-flex; align-items: center; gap: 6px; }
.banner-arrow { width: 28px; height: 28px; border-radius: 50%; border: 1px solid var(--border); background: var(--card-bg); color: var(--text2); font-size: 16px; line-height: 1; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }
.banner-arrow:hover { color: var(--brand-1); border-color: var(--brand-1); }
.banner-title { margin: 0; font-family: var(--font-display); font-size: 15px; font-weight: var(--fw-bold); color: var(--text1); }
.banner-scroll {
  display: flex; gap: 12px; overflow-x: auto; padding-bottom: 6px;
  scroll-snap-type: x mandatory; scrollbar-width: none;
}
.banner-scroll::-webkit-scrollbar { display: none; }
.banner-card {
  position: relative; flex: 0 0 min(78vw, 400px); height: 168px;
  border: none; border-radius: 18px; overflow: hidden; cursor: pointer;
  text-align: left; font-family: inherit; padding: 0; scroll-snap-align: start;
  color: #fff; display: block;
}
.banner-tone-0 { background: linear-gradient(120deg, #274156, #3e7cb1); }
.banner-tone-1 { background: linear-gradient(120deg, #4a3721, #9a6a35); }
.banner-tone-2 { background: linear-gradient(120deg, #1d2f23, #4e7a5a); }
.banner-tone-3 { background: linear-gradient(120deg, #3d2c4e, #7c5cd6); }
.banner-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.banner-body {
  position: absolute; inset: auto 0 0 0; padding: 40px 18px 16px;
  display: flex; flex-direction: column; gap: 4px;
  background: linear-gradient(transparent, rgba(0,0,0,.55));
}
.banner-name { font-family: var(--font-display); font-size: 19px; font-weight: var(--fw-bold); line-height: 1.3;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;  overflow-wrap: anywhere; }
.banner-desc { font-size: 12.5px; opacity: .88; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.banner-meta { font-size: 12px; opacity: .8; }
.sq-search:hover { color: var(--brand-1); border-color: var(--brand-1); }
.sq-search svg { flex-shrink: 0; }
.search-sheet-mask {
  position: fixed; inset: 0; z-index: 3000;
  background: rgba(0,0,0,.28);
  display: flex; align-items: flex-start; justify-content: center;
  padding: 12vh var(--sp-4) var(--sp-4);
}
.search-sheet {
  width: min(560px, 100%);
  border-radius: 18px;
  background: var(--card-bg);
  border: 1px solid var(--border);
  box-shadow: 0 18px 48px rgba(0,0,0,.12);
  padding: 14px;
}
.ss-bar { display: flex; gap: var(--sp-2); align-items: center; }
.ss-clear-input { border: none; background: transparent; color: var(--text2); cursor: pointer; font-size: 14px; padding: 6px; flex-shrink: 0; }
.ss-input {
  flex: 1; min-width: 0;
  padding: 10px 14px; border-radius: var(--r-md);
  border: 1px solid var(--border);
  background: var(--btn-bg);
  color: var(--text1); font-size: 14px; outline: none;
}
.ss-input::placeholder { color: var(--text2); }
.ss-go, .ss-close {
  border-radius: 999px; padding: var(--sp-2) 14px; font-size: var(--fs-md); cursor: pointer;
  border: 1px solid var(--border);
  background: var(--btn-bg);
  color: var(--text2);
}
.ss-go { border: none; color: #fff; font-weight: var(--fw-semi); background: var(--brand-1); }
.ss-block { margin-top: 14px; }
.ss-head {
  display: flex; justify-content: space-between; align-items: center;
  font-size: var(--fs-sm); color: var(--text2); margin-bottom: var(--sp-2);
}
.ss-clear { border: none; background: none; color: var(--text2); cursor: pointer; font-size: var(--fs-sm); }
.ss-tags { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
.ss-tag {
  max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  padding: 6px var(--sp-3); border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--btn-bg);
  color: var(--text2); font-size: 12.5px; cursor: pointer;
}
.ss-tag:hover { color: var(--brand-1); border-color: var(--brand-1); }
.ss-tag.hot { color: var(--brand-1); }
.ss-tag.on { color: var(--brand-1); border-color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 12%, transparent); font-weight: var(--fw-semi); }

/* ── 页头 ── */
.sq-head { margin-bottom: 18px; }
.sq-title {
  font-family: var(--font-display);
  font-size: var(--title-lg);
  font-weight: var(--fw-bold);
  color: var(--text1);
  margin: 0 0 var(--sp-1);
  letter-spacing: .02em;
}
.sq-sub { margin: 0 0 14px; font-size: var(--fs-md); color: var(--text2); }

/* ── Tab：推荐 / 关注 / 最新 ── */
.sq-tabs {
  display: flex;
  gap: var(--sp-1);
  border-bottom: 1px solid var(--hairline, var(--border));
  margin-bottom: 14px;
  /* 牛客式单行标签栏：不换行，超了横向滚 */
  flex-wrap: nowrap;
  overflow-x: auto;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}
/* 骨架屏：暖纸灰块 + 呼吸，不用渐变（暖纸方向不允许渐变） */
.skel-row { pointer-events: none; }
.skel { display: block; border-radius: 6px; background: color-mix(in srgb, var(--text2) 16%, transparent); animation: skel-pulse 1.4s ease-in-out infinite; }
.skel-avatar { width: 40px; height: 40px; border-radius: 50%; flex-shrink: 0; }
.skel-name { width: 32%; height: 12px; margin: var(--sp-1) 0 var(--sp-3); }
.skel-title { width: 78%; height: 16px; margin-bottom: 10px; }
.skel-line { width: 100%; height: 12px; margin-bottom: var(--sp-2); }
.skel-line.short { width: 62%; }
.skel-actions { width: 55%; height: 14px; margin-top: var(--sp-3); border-radius: 999px; }
@keyframes skel-pulse { 0%, 100% { opacity: .55; } 50% { opacity: 1; } }
.sq-tabs::-webkit-scrollbar { display: none; }
.sq-tab {
  min-height: 40px;
  flex-shrink: 0;
  border: none;
  background: none;
  padding: 8px 12px;
  font-size: var(--fs-base);
  color: var(--text2);
  cursor: pointer;
  position: relative;
}
.sq-tab.on { color: var(--text1); font-weight: var(--fw-bold); }
.sq-tab.on::after {
  content: '';
  position: absolute;
  left: 14px;
  right: 14px;
  bottom: -1px;
  height: 2px;
  background: var(--brand-1);
}

/* ── 话题 chips ── */
/* 话题：单行横向滚动，不换行占三排（像真社交 App 的话题栏） */
.sq-topics {
  display: flex;
  flex-wrap: nowrap;
  gap: var(--sp-2);
  margin-bottom: 10px;
  overflow-x: auto;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}
.sq-topics::-webkit-scrollbar { display: none; }
.topic-chip {
  flex-shrink: 0;
  padding: 5px var(--sp-3);
  border-radius: 999px;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text2);
  font-size: var(--fs-md);
  cursor: pointer;
}
.topic-chip:hover { color: var(--brand-1); border-color: var(--brand-1); }
.topic-chip.on {
  background: var(--brand-1);
  border-color: var(--brand-1);
  color: #fff;
  font-weight: var(--fw-semi);
}

/* ── 发布框 ── */
.composer {
  border: 1px solid var(--border);
  border-radius: var(--r-lg);
  background: var(--card-bg);
  margin-bottom: var(--sp-2);
}
.composer-top {
  width: 100%; border: none; background: none; font: inherit; text-align: left; box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  cursor: pointer;
  color: var(--text2);
}
.composer-top .app-ic { width: 16px; height: 16px; margin-left: auto; color: var(--brand-1); }
.composer-avatar {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  overflow: hidden;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--brand-1);
  color: #fff;
  font-size: var(--fs-base);
  font-weight: var(--fw-bold);
}
.composer-avatar img { width: 100%; height: 100%; object-fit: cover; display: block; }
.composer-fake { font-size: 14px; }
.composer-body {
  border-top: 1px solid var(--hairline, var(--border));
  padding: var(--sp-3) 14px 14px;
}
.composer-title,
.composer-content {
  width: 100%;
  box-sizing: border-box;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text1);
  font: inherit;
  resize: vertical;
}
.composer-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); font-family: var(--font-display); margin-bottom: 6px; }
.composer-content { font-size: 14px; line-height: 1.7; }
.composer-title::placeholder,
.composer-content::placeholder { color: var(--text2); }
.composer-tool {
  display: inline-flex; align-items: center; gap: var(--sp-1);
  border: 1px solid var(--border); border-radius: 999px;
  background: transparent; color: var(--text2);
  font-size: 12.5px; padding: 5px 10px; cursor: pointer;
}
.composer-tool:hover { color: var(--brand-1); border-color: var(--brand-1); }
.composer-tool:disabled { opacity: .5; cursor: default; }
.composer-tool .app-ic { width: 14px; height: 14px; }
.composer-file { display: none; }
.composer-imgs { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: 10px; }
.composer-img {
  position: relative; width: 84px; height: 84px; border-radius: 10px;
  overflow: hidden; background: var(--btn-bg); flex-shrink: 0;
}
.composer-img img { width: 100%; height: 100%; object-fit: cover; display: block; }
.composer-img-x {
  position: absolute; top: 4px; right: 4px; width: 20px; height: 20px;
  border-radius: 50%; border: none; background: rgba(0,0,0,.55); color: #fff;
  font-size: var(--fs-md); line-height: 1; cursor: pointer;
  display: flex; align-items: center; justify-content: center;
}
.composer-img.uploading {
  display: flex; align-items: center; justify-content: center;
  font-size: var(--fs-sm); color: var(--text2);
}
.composer-foot {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
  margin-top: 10px;
}
.composer-field { display: flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--text2); }
.composer-select {
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--card-bg);
  color: var(--text1);
  font-size: 12.5px;
  padding: 5px var(--sp-2);
  outline: none;
}
.composer-spacer { flex: 1; }
.composer-link {
  border: none;
  background: none;
  color: var(--text2);
  font-size: 12.5px;
  cursor: pointer;
  padding: 6px var(--sp-1);
}
.composer-link:hover { color: var(--brand-1); }
.composer-publish {
  border: none;
  background: var(--brand-1);
  color: #fff;
  font-size: var(--fs-md);
  font-weight: var(--fw-semi);
  padding: var(--sp-2) 18px;
  border-radius: 999px;
  cursor: pointer;
}
.composer-publish:disabled { opacity: .6; cursor: default; }

/* ── 信息流 ── */
.loading, .empty { text-align: center; color: var(--text2); padding: 32px 0; line-height: 1.7; overflow-wrap: anywhere; }
.empty-act { margin-top: 14px; }
.empty-btn {
  padding: var(--sp-2) 22px;
  border-radius: 999px;
  cursor: pointer;
  border: 1px solid var(--brand-1);
  background: transparent;
  color: var(--brand-1);
  font-size: var(--fs-md);
}
.feed { display: flex; flex-direction: column; }
.feed-row {
  display: flex;
  gap: 12px;
  padding: 13px var(--sp-1);
  border-bottom: 1px solid var(--hairline, var(--border));
}
.feed-row:last-child { border-bottom: none; }
.row-avatar-wrap { flex-shrink: 0; cursor: pointer; align-self: flex-start; }
.row-avatar {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  object-fit: cover;
  display: block;
}
.row-avatar-ph {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--fs-lg);
  font-weight: var(--fw-bold);
  color: #fff;
  background: var(--brand-1);
}
.row-body { flex: 1; min-width: 0; }
/* 作者行：左半边可换行，关注按钮固定在行尾不掉行 */
.row-author { display: flex; align-items: flex-start; gap: 6px; flex-wrap: nowrap; margin-bottom: 4px; }
.row-author-left { flex: 1; min-width: 0; display: flex; align-items: center; flex-wrap: nowrap; gap: 6px; overflow: hidden; }
.row-author-name { border: none; background: none; padding: 0; font: inherit; font-size: 14.5px; font-weight: var(--fw-bold); color: var(--text1); cursor: pointer; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;  min-height: 40px; display: inline-flex; align-items: center; }
.row-author-name:hover { color: var(--brand-1); }
.type-badge { color: var(--brand-1); font-size: var(--fs-sm); flex-shrink: 0; white-space: nowrap; }
.row-author-left .lv-badge, .row-author-left .pin-badge { flex-shrink: 0; }
.pin-badge {
  color: var(--brand-1);
  border: 1px solid var(--brand-1);
  border-radius: 999px;
  padding: 0 6px;
  font-size: 10.5px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
}
.pin-badge .app-ic { width: 11px; height: 11px; }
.row-time { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; flex-shrink: 0; }
.follow-btn {
  margin-left: auto;
  flex-shrink: 0;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text2);
  font-size: var(--fs-sm);
  padding: var(--sp-1) 10px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
}
.follow-btn:hover { color: var(--brand-1); border-color: var(--brand-1); }
.follow-btn.on { color: var(--text2); }
.row-title-btn { border: none; background: none; padding: 0; font: inherit; color: inherit; text-align: left; cursor: pointer; }
.row-title {
  overflow-wrap: anywhere;
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: var(--fw-bold);
  color: var(--text1);
  margin: 0 0 4px;
  cursor: pointer;
  line-height: 1.4;
}
.row-title:hover { color: var(--brand-1); }
.row-preview {
  font-size: 13.5px;
  color: var(--text2);
  margin: 0 0 6px;
  line-height: 1.6;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  cursor: pointer;
}
.row-preview.expanded { display: block; -webkit-line-clamp: unset; overflow: visible; }
/* 搜索命中高亮：铜棕淡底，不用浏览器默认黄底 */
.row-preview :deep(mark) { background: color-mix(in srgb, var(--brand-1) 24%, transparent); color: inherit; border-radius: 2px; padding: 0 1px; }
.preview-more {
  border: none; background: none; color: var(--brand-1);
  font-size: 12.5px; cursor: pointer; padding: 0 0 6px; text-align: left;
}
/* 图片：按原比例显示，不固定裁切；单图通栏，多图三列等分 */
.row-imgs { display: flex; gap: var(--sp-2); margin: 2px 0 var(--sp-3); cursor: pointer; position: relative; }
.row-imgs img {
  border-radius: var(--r-sm);
  display: block;
  background: var(--btn-bg);
}
.row-imgs.single img { width: 100%; max-width: 460px; height: auto; max-height: 380px; object-fit: contain; }
.row-imgs:not(.single) img { flex: 1 1 0; min-width: 0; width: 0; height: 180px; object-fit: contain; }
.imgs-count {
  position: absolute; right: 8px; bottom: 8px;
  background: rgba(0,0,0,.55); color: #fff;
  font-size: var(--fs-xs); padding: 2px var(--sp-2); border-radius: 999px;
  pointer-events: none;
}
.row-actions { display: flex; align-items: center; gap: var(--sp-1); flex-wrap: wrap; }
.fa-btn {
  border: none;
  background: none;
  color: var(--text2);
  font-size: 12.5px;
  padding: 6px 10px;
  border-radius: 999px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: var(--sp-1);
}
.fa-btn .app-ic { width: 15px; height: 15px; }
.fa-btn:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); color: var(--brand-1); }
.fa-btn.on { color: var(--brand-1); font-weight: var(--fw-semi); }

.more-sentinel { height: 1px; }
.feed-end { text-align: center; color: var(--text2); font-size: var(--fs-sm); padding: var(--sp-4) 0 var(--sp-2); }

/* 合集横幅「查看全部」 */
.panel-more {
  margin-left: auto; background: none; border: none; cursor: pointer;
  font-size: var(--fs-sm); color: var(--text2); padding: 0; flex-shrink: 0;
}
.panel-more:hover { color: var(--brand-1); }
/* 热门 feed 底部完整榜单入口 */
.rankings-entry {
  width: 100%; border: none; background: none; font: inherit;
  display: flex; align-items: center; justify-content: center; gap: var(--sp-1);
  height: 44px; color: var(--brand-1); font-size: var(--fs-md); cursor: pointer;
}
.rankings-entry .app-ic { width: 14px; height: 14px; }
/* 搜索结果条 + 合集优先区 */
.search-bar {
  display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3);
  padding: 8px 0; font-size: var(--fs-md); color: var(--text2);
}
.search-bar > span { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.search-bar .search-clear { flex-shrink: 0; }
.search-clear {
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2);
  border-radius: 999px; padding: 5px 14px; font-size: var(--fs-sm); cursor: pointer; flex-shrink: 0;
}
.search-clear:hover { color: var(--brand-1); border-color: var(--brand-1); }
.search-series { margin-bottom: 8px; }
.search-series-more { display: flex; justify-content: center; padding: 10px 0 4px; }
.search-series-note {
  display: flex; align-items: center; gap: var(--sp-3); flex-wrap: wrap;
  padding: 8px 0; font-size: var(--fs-sm); color: var(--text2);
}
.search-notes-head { margin-top: 18px; }
.search-user-row { display: flex; align-items: center; gap: var(--sp-3); padding: 8px 0; border-bottom: 1px solid var(--hairline, var(--border)); }
.search-user-row:last-of-type { border-bottom: none; }
.search-user-main { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--sp-3); background: none; border: none; cursor: pointer; text-align: left; padding: 0; font-family: inherit; }
.search-user-text { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.search-user-text b { color: var(--text1); font-size: var(--fs-md); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.search-user-text span { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.search-tag-row { display: flex; flex-wrap: wrap; gap: var(--sp-2); padding: 2px 0 6px; }
.search-tag-chip { max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 6px 14px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.search-tag-chip span { color: var(--text2); margin-left: 6px; font-size: var(--fs-xs); }
.search-tag-chip:hover { color: var(--brand-1); border-color: var(--brand-1); }
.search-more-note { justify-content: center; }
.empty-btn.ghost { background: var(--btn-bg); color: var(--text1); border: 1px solid var(--border); margin-left: 10px; }

/* ── 手机端（≤767px，与 isPhone 断点一致） ── */
@media (max-width: 767px) {
  .square-page { padding: var(--sp-3) 14px 80px; /* 顶栏已撤：不再让 52px 固定栏 */ }
  /* 搜索 + Tab 双行吸顶：搜索贴视口顶边，Tab 贴在搜索下方（顶栏已撤） */
  .sq-tabrow { position: sticky; top: var(--sat); z-index: 21; background: var(--bg); margin-left: -14px; margin-right: -14px; padding: var(--sp-2) 14px 0; }
  .sq-title { font-size: var(--title-md); }
  .feed-row { padding: 12px 2px; gap: 10px; }
  .row-avatar { width: 38px; height: 38px; }
  .row-title { font-size: 17px; }
  .row-imgs.single img { max-height: 300px; }
  .row-imgs:not(.single) img { height: 120px; }
}

/* 合集栏书架 */
.sq-series { padding: 12px 0 8px; }
.series-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 14px; }
.series-wide { flex: none; width: 100%; height: 168px; }
@media (max-width: 640px) { .series-grid { grid-template-columns: 1fr; } }

/* mobile390-touch：手机上点赞/关注/话题/搜索等触控目标不小于 40px，查看全部不贴边切字 */
@media (max-width: 768px) {
  .fa-btn { min-height: 40px; padding: 8px 10px; }
  .follow-btn { min-height: 40px; padding: 8px 14px; }
  .topic-chip { min-height: 40px; }
  .preview-more { min-height: 40px; min-width: 48px; }
  .panel-more { min-height: 40px; padding: 8px 4px 8px 12px; flex-shrink: 0; }
  .sq-search { flex: 0 0 44px; width: 44px; height: 44px; }
  .ss-input { min-height: 44px; }
  .ss-go, .ss-close { min-height: 44px; padding: 8px 16px; }
  .ss-clear-input { min-width: 40px; min-height: 40px; }
}

</style>

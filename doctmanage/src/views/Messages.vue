<template>
  <div class="msg-page" :class="{ chatting: !!active || !!activeGroup || !!activeNotices }">
    <div class="msg-list">
      <div class="msg-list-head">
        <div class="head-row">
          <span class="head-left">
            <!-- 批次 12 任务 7：桌面端回应用的返回按钮（消息页全屏后应用壳没了） -->
            <button class="head-back" type="button" :data-tip="$t('返回每日简报')" :aria-label="$t('返回')" @click="backToApp">←</button>
            <h1 class="head-title"><AppIcon name="chat" /> {{ $t('消息') }}</h1>
          </span>
          <span class="head-acts">
            <button class="head-btn msg-menu-btn" type="button" :aria-label="$t('消息菜单')" aria-haspopup="menu" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen"><AppIcon name="menu" /></button>
          </span>
        </div>
        <div v-if="menuOpen" class="msg-menu" role="menu" v-trap.menu="() => menuOpen = false">
          <button type="button" @click="menuOpen = false; openGroupCreate()"><AppIcon name="users" /> {{ $t('新建群聊') }}</button>
          <button type="button" :disabled="readAllBusy" @click="menuOpen = false; readAllMessages()"><AppIcon name="check" /> {{ readAllBusy ? $t('正在标已读…') : (totalUnread ? $t('全部已读（{n}）', { n: totalUnread }) : $t('全部已读')) }}</button>
          <button type="button" @click="menuOpen = false; $router.push('/zhiyu/settings/privacy')"><AppIcon name="settings" /> {{ $t('消息与隐私设置') }}</button>
        </div>
        <div class="msg-search">
          <AppIcon name="search" />
          <input v-model="q" type="search" :aria-label="$t('搜索会话')" :placeholder="$t('搜索会话、群聊或最近消息')" />
          <button v-if="q" class="msg-search-clear" type="button" :data-tip="$t('清空搜索')" :aria-label="$t('清空搜索')" @click="q = ''"><AppIcon name="x" /></button>
        </div>
      </div>

      <div v-if="listLoading && !convs.length && !groups.length && !aiInfo" class="center empty">{{ $t('正在加载会话…') }}</div>
      <div v-else-if="listError && !convs.length && !groups.length && !aiInfo" class="center empty">
        {{ $t('会话没加载出来') }}<br /><span class="sub">{{ $t('不是没有会话，是这次没拉到') }}</span>
        <button class="empty-go" type="button" @click="loadAll">{{ $t('重新加载') }}</button>
      </div>
      <div v-else-if="listError" class="list-warn">{{ $t('刷新没成功，下面还是上次的会话') }}
        <button type="button" @click="loadAll">{{ $t('重试') }}</button></div>

      <!-- AI 助手（官方账号，默认置顶会话） -->
      <div v-if="aiInfo && showAi" class="msg-item ai" tabindex="0" role="button" :aria-current="!activeGroup && active === (aiInfo.public_id || aiInfo.id) ? 'true' : undefined" :class="{ on: !activeGroup && active === (aiInfo.public_id || aiInfo.id) }" @click="openConv(aiInfo.public_id || aiInfo.id)" @keydown.enter.prevent="openConv(aiInfo.public_id || aiInfo.id)" @keydown.space.prevent="openConv(aiInfo.public_id || aiInfo.id)">
        <div class="m-avatar ai-avatar"><AiAvatar /></div>
        <div class="m-info">
          <div class="m-top"><span class="m-name">{{ aiInfo.nickname || $t('AI 助手') }}</span><span class="m-type">{{ $t('官方账号') }}</span></div>
          <div class="m-last">{{ $t('随时问我问题，对话会一直保留') }}</div>
        </div>
      </div>

      <!-- 系统通知（置顶会话，批次 12 任务 17：管理后台发的通知，用户侧入口） -->
      <div v-if="showNotices" class="msg-item sys" tabindex="0" role="button" :class="{ on: activeNotices }" @click="openNotices" @keydown.enter.prevent="openNotices" @keydown.space.prevent="openNotices">
        <div class="m-avatar sys-avatar"><AppIcon name="megaphone" />
          <span v-if="noticesUnread" class="m-badge">{{ noticesUnread > 99 ? '99+' : noticesUnread }}</span>
        </div>
        <div class="m-info">
          <div class="m-top"><span class="m-name">{{ $t('系统通知') }}</span><span class="m-type">{{ $t('系统') }}</span><span v-if="latestNotice" class="m-time">{{ fmtTime(latestNotice.created_at) }}</span></div>
          <div class="m-last" :class="{ unread: noticesUnread }">{{ latestNotice ? latestNotice.title : $t('站长发来的通知会出现在这里') }}</div>
        </div>
      </div>

      <!-- 群聊 -->
      <template v-if="filteredGroups.length">
        <div class="list-divider">{{ $t('群聊') }} · {{ filteredGroups.length }}</div>
        <div v-for="g in filteredGroups" :key="g.id" class="msg-item" tabindex="0" role="button" :class="{ on: activeGroup === g.id, pinned: g.pinned }" @click="onConvRowClick(() => openGroup(g.id))" @contextmenu.prevent="openConvMenu($event, 'group', g)" @pointerdown="startLongPress($event, 'group', g)" @pointermove="onConvPointerMove" @pointerup="cancelLongPress" @pointerleave="cancelLongPress" @pointercancel="cancelLongPress" @keydown.enter.prevent="openGroup(g.id)" @keydown.space.prevent="openGroup(g.id)" @keydown="openConvMenuKey($event, 'group', g)">
          <div class="m-avatar group-avatar">
            <img loading="lazy" decoding="async" v-if="g.avatar" :src="thumbUrl(g.avatar, 96)" alt="" />
            <span v-else-if="groupPreview(g).length" class="group-collage" :class="'n' + groupPreview(g).length">
              <span v-for="m in groupPreview(g)" :key="m.id" class="group-tile">
                <img loading="lazy" decoding="async" v-if="m.avatar" :src="thumbUrl(m.avatar, 96)" alt="" />
                <span v-else>{{ (m.nickname || m.username || '?').slice(0, 1) }}</span>
              </span>
            </span>
            <AppIcon v-else name="users" />
            <span v-if="g.unread_count" class="m-badge" :class="{ muted: g.muted }">{{ g.unread_count > 99 ? '99+' : g.unread_count }}</span>
          </div>
          <div class="m-info">
            <div class="m-top"><span class="m-name">{{ g.name }}</span><span v-if="g.pinned" class="m-type pin-tag">{{ $t('置顶') }}</span><span v-if="g.muted" class="m-type mute-tag">{{ $t('免打扰') }}</span><span class="m-type">{{ $t('群聊 · {n} 人', { n: g.member_count }) }}</span><span class="m-time">{{ fmtTime(g.last_at) }}</span></div>
            <div class="m-last" :class="{ unread: g.unread_count }">{{ groupPreviewText(g) }}</div>
          </div>
        </div>
      </template>

      <!-- 私聊 -->
      <template v-if="filteredConvs.length">
        <div class="list-divider">{{ $t('私聊') }} · {{ filteredConvs.length }}</div>
        <div v-for="c in filteredConvs" :key="c.peer.id" class="msg-item" tabindex="0" role="button" :class="{ on: !activeGroup && active === (c.peer.public_id || c.peer.id), pinned: c.pinned }" @click="onConvRowClick(() => openConv(c.peer.public_id || c.peer.id))" @contextmenu.prevent="openConvMenu($event, 'direct', c)" @pointerdown="startLongPress($event, 'direct', c)" @pointermove="onConvPointerMove" @pointerup="cancelLongPress" @pointerleave="cancelLongPress" @pointercancel="cancelLongPress" @keydown.enter.prevent="openConv(c.peer.public_id || c.peer.id)" @keydown.space.prevent="openConv(c.peer.public_id || c.peer.id)" @keydown="openConvMenuKey($event, 'direct', c)">
          <div class="m-avatar">
            <img loading="lazy" decoding="async" v-if="c.peer.avatar" :src="thumbUrl(c.peer.avatar, 96)" alt="" />
            <span v-else>{{ (c.peer.remark || c.peer.nickname || c.peer.username || '?').slice(0, 1) }}</span>
            <span v-if="c.unread" class="m-badge" :class="{ muted: c.muted }">{{ c.unread > 99 ? '99+' : c.unread }}</span>
            <span v-if="c.online" class="online-dot" :title="$t('在线')"></span>
          </div>
          <div class="m-info">
            <div class="m-top">
              <span class="m-name">{{ c.peer.remark || c.peer.nickname || c.peer.username || $t('未知用户') }}</span>
              <span v-if="c.pinned" class="m-type pin-tag">{{ $t('置顶') }}</span><span v-if="c.muted" class="m-type mute-tag">{{ $t('免打扰') }}</span>
              <span class="m-type">{{ $t('单聊') }}</span>
              <span class="m-time">{{ fmtTime(c.last_at) }}</span>
            </div>
            <div class="m-last" :class="{ unread: c.unread }">{{ (c.mine ? $t('我：') : '') + previewOf(c.last, c.last_kind) }}</div>
          </div>
        </div>
      </template>

      <div v-if="q && !filteredConvs.length && !filteredGroups.length && !showAi && !showNotices" class="search-empty">
        {{ $t('没有找到相关会话') }}<br /><span class="sub">{{ $t('换个关键词试试') }}</span>
      </div>

      <div v-if="!q && !listLoading && !listError && !convs.length && !groups.length" class="center empty">
        <div class="empty-emoji"><AppIcon name="mail" /></div>
        {{ $t('还没有私聊或群聊') }}<br /><span class="sub">{{ $t('在别人主页点「消息」即可开聊，AI 助手和系统通知在上面') }}</span>
        <button class="empty-go" type="button" @click="$router.push('/zhiyu/notes')">{{ $t('去广场看看') }}</button>
      </div>
    </div>

    <!-- 会话菜单：右键/长按开（置顶/免打扰，失败回滚明说） -->
    <div v-if="convMenu" class="conv-menu-mask" @click="convMenu = null" @contextmenu.prevent="convMenu = null" @keydown.esc="convMenu = null">
      <div class="conv-menu" role="menu" :style="{ left: convMenu.x + 'px', top: convMenu.y + 'px' }" @click.stop>
        <div class="conv-menu-name">{{ convMenu.name }}</div>
        <button type="button" role="menuitem" :disabled="convMenu.busy" @click="toggleConvPref('pinned')">{{ convMenu.pinned ? $t('取消置顶') : $t('置顶会话') }}</button>
        <button type="button" role="menuitem" :disabled="convMenu.busy" @click="toggleConvPref('muted')">{{ convMenu.muted ? $t('取消免打扰') : $t('消息免打扰') }}</button>
        <p class="conv-menu-note">{{ convMenu.scope === 'group' ? $t('免打扰后普通消息不弹通知，@你仍会提醒；未读照常显示。') : $t('免打扰后未读照常显示，只是不再弹通知。') }}</p>
      </div>
    </div>

    <!-- 列表与对话区之间的分隔线（仅桌面端） -->
    <div class="msg-divider" aria-hidden="true"></div>

    <div class="msg-chat">
      <!-- 系统通知 -->
      <template v-if="activeNotices">
        <div class="chat-head notice-head">
          <button class="chat-back" :data-tip="$t('返回列表')" :aria-label="$t('返回列表')" @click="backToList">←</button>
          <div class="ch-user">
            <span class="ch-avatar sys-avatar"><AppIcon name="megaphone" /></span>
            <div class="ch-txt">
              <div class="ch-name">{{ $t('系统通知') }}</div>
              <div class="ch-id">{{ $t('站长发来的通知') }}</div>
            </div>
          </div>
        </div>
        <div class="chat-body notice-body">
          <div v-if="listError && !notices.length" class="center empty">{{ $t('系统通知没加载出来') }}<br /><span class="sub">{{ $t('不是没有通知，是这次没拉到') }}</span>
            <button class="empty-go" type="button" @click="loadNotices">{{ $t('重新加载') }}</button></div>
          <div v-else-if="!notices.length" class="center empty"><div class="empty-emoji"><AppIcon name="megaphone" /></div>{{ $t('暂无系统通知') }}</div>
          <div v-for="n in notices" :key="n.id" class="notice-row" :class="{ unread: !n.is_read }">
            <div class="notice-title">{{ n.title }}</div>
            <div class="notice-content">{{ n.content }}</div>
            <div class="notice-time">{{ fmtTime(n.created_at) }}</div>
          </div>
          <div v-if="notices.length < noticesTotal" class="earlier-bar">
            <button v-if="noticesMoreError" type="button" class="earlier-btn err" :disabled="noticesLoadingMore" @click="loadMoreNotices">{{ noticesLoadingMore ? $t('正在加载…') : $t('更早的通知没加载出来，点此重试') }}</button>
            <button v-else type="button" class="earlier-btn" :disabled="noticesLoadingMore" @click="loadMoreNotices">{{ noticesLoadingMore ? $t('正在加载…') : $t('查看更早的通知') }}</button>
          </div>
        </div>
      </template>

      <!-- 群聊会话 -->
      <template v-else-if="activeGroup">
        <div class="chat-head">
          <button class="chat-back" :data-tip="$t('返回列表')" :aria-label="$t('返回列表')" @click="backToList">←</button>
          <div class="ch-user">
            <span class="ch-avatar group-avatar">
              <img loading="lazy" decoding="async" v-if="activeGroupRow && activeGroupRow.avatar" :src="thumbUrl(activeGroupRow.avatar, 96)" alt="" />
              <span v-else-if="activeGroupRow && groupPreview(activeGroupRow).length" class="group-collage" :class="'n' + groupPreview(activeGroupRow).length">
                <span v-for="m in groupPreview(activeGroupRow)" :key="m.id" class="group-tile">
                  <img loading="lazy" decoding="async" v-if="m.avatar" :src="thumbUrl(m.avatar, 96)" alt="" />
                  <span v-else>{{ (m.nickname || m.username || '?').slice(0, 1) }}</span>
                </span>
              </span>
              <AppIcon v-else name="users" />
            </span>
            <div class="ch-txt">
              <div class="ch-name">{{ gName }}</div>
              <div class="ch-id">{{ $t('{n} 位成员', { n: gMembers.length || (activeGroupRow && activeGroupRow.member_count) || 0 }) }}</div>
            </div>
          </div>
          <button class="ch-manage" :data-tip="$t('搜索聊天记录')" :aria-label="$t('搜索群聊天记录')" @click="openGroupSearch"><AppIcon name="search" /></button>
          <button class="ch-manage" :data-tip="$t('群管理')" :aria-label="$t('群管理')" @click="openGroupSettings"><AppIcon name="settings" /></button>
        </div>
        <div v-if="gAnnouncement" class="g-ann-bar"><AppIcon name="megaphone" /><span>{{ $t('群公告：') }}{{ gAnnouncement }}</span></div>
        <div class="chat-body" :class="{ selecting: selectMode }" ref="gBody" @scroll="onChatScroll('group', $event)">
          <div v-if="gMsgs.length" class="earlier-bar">
            <button v-if="gEarlierError" type="button" class="earlier-btn err" :disabled="gEarlierLoading" @click="loadEarlier('group')">{{ gEarlierLoading ? $t('正在加载…') : $t('更早的消息没加载出来，点此重试') }}</button>
            <button v-else-if="gHasMore" type="button" class="earlier-btn" :disabled="gEarlierLoading" @click="loadEarlier('group')">{{ gEarlierLoading ? $t('正在加载更早的消息…') : $t('加载更早的消息') }}</button>
            <span v-else class="earlier-end">{{ $t('没有更早的消息了') }}</span>
          </div>
          <div v-if="gGone && !gMsgs.length" class="center empty">{{ gGone }}<br /><span class="sub">{{ $t('这条提醒对应的群聊已经进不去了') }}</span>
            <button class="empty-go" type="button" @click="activeGroup = null; gGone = ''">{{ $t('回会话列表') }}</button></div>
          <div v-else-if="chatError && !gMsgs.length" class="center empty">{{ $t('群消息没加载出来') }}<br /><span class="sub">{{ $t('不是没有消息，是这次没拉到') }}</span>
            <button class="empty-go" type="button" @click="loadGMsgs">{{ $t('重新加载') }}</button></div>
          <div v-else-if="chatLoading && !gMsgs.length" class="center empty">{{ $t('正在加载群消息…') }}</div>
          <div v-else-if="!gMsgs.length" class="center empty"><div class="empty-emoji"><AppIcon name="smile" /></div>{{ $t('群聊刚建立，说句话吧') }}</div>
          <template v-for="(m, i) in gMsgs" :key="m.id">
            <div v-if="i === 0 || dateKey(m.created_at) !== dateKey(gMsgs[i - 1].created_at)" class="chat-date">{{ fmtDay(m.created_at) }}</div>
            <div v-if="m.kind === 'recalled'" class="recall-row" :data-gmsg-id="m.id" :class="{ 'gmsg-highlight': highlightGMsg === m.id }">{{ $t(m.content) }}</div>
            <div v-else class="chat-row" :data-gmsg-id="m.id" :class="{ mine: m.sender_id === meId, 'gmsg-highlight': highlightGMsg === m.id, selected: selectMode && selectedIds.includes(m.id) }"
              :tabindex="selectMode && selectScope === 'group' && canSelectMsg(m) ? 0 : -1"
              :role="selectMode && selectScope === 'group' ? 'checkbox' : undefined"
              :aria-checked="selectMode && selectScope === 'group' ? selectedIds.includes(m.id) : undefined"
              :aria-label="selectMode && selectScope === 'group' ? $t('选择这条消息') : undefined"
              @keydown.enter.prevent.self="onMsgRowKey($event, m, 'group')" @keydown.space.self="onMsgRowKey($event, m, 'group')"
              @contextmenu.prevent="openMsgMenu($event, m, 'group')"
              @pointerdown="startMsgLongPress($event, m, 'group')" @pointermove="onMsgPointerMove"
              @pointerup="cancelMsgLongPress" @pointerleave="cancelMsgLongPress" @pointercancel="cancelMsgLongPress"
              @click.capture="onMsgRowClick($event, m, 'group')">
              <span v-if="selectMode" class="sel-check" :class="{ on: selectedIds.includes(m.id), off: !canSelectMsg(m) }" aria-hidden="true">{{ selectedIds.includes(m.id) ? '✓' : '' }}</span>
              <div class="bubble" :class="{ 'img-only': isImageMsg(m.content), 'file-only': m.kind === 'file', 'voice-only': m.kind === 'voice' }">
                <span v-if="m.sender_id !== meId" class="bubble-name">{{ m.nickname || m.username }}</span>
                <button v-if="m.kind === 'voice' && m.attachment" class="voice-bubble" type="button"
                  :style="{ width: voiceBubbleWidth(m.attachment.duration) + 'px' }"
                  :aria-label="$t(voicePlayingId === m.id ? $t('暂停语音') : (voicePausedId === m.id ? $t('继续播放语音') : $t('播放语音'))) + (m.attachment.duration ? $t('，{n}秒', { n: m.attachment.duration }) : '')"
                  @click="toggleVoicePlay(m)">
                  <AppIcon :name="voicePlayingId === m.id ? 'pause' : 'play'" class="voice-ic" />
                  <span class="voice-bars" aria-hidden="true"><i v-for="(h, bi) in voiceBars" :key="bi" :style="{ height: h + 'px' }" :class="{ on: (voiceProgress[m.id] || 0) >= (bi + 1) / voiceBars.length }"></i></span>
                  <span class="voice-dur">{{ fmtVoiceDuration(m.attachment.duration) }}</span>
                  <span class="voice-progress" aria-hidden="true"><i :style="{ width: ((voiceProgress[m.id] || 0) * 100) + '%' }"></i></span>
                </button>
                <span v-if="m.kind === 'voice' && voiceErrorId === m.id" class="voice-err">{{ $t('播放失败，点气泡重试') }}</span>
                <a v-else-if="m.kind === 'file' && m.attachment" class="file-card" :href="m.attachment.url" target="_blank" download @click="onFileCardClick($event, m, 'group')">
                  <span class="file-ic"><AppIcon :name="isImageFile(m.attachment) ? 'image' : 'doc'" /></span>
                  <span class="file-meta"><span class="file-name">{{ m.attachment.name }}</span><span class="file-size">{{ fmtSize(m.attachment.size) }} · {{ fileCardHint(m) }}</span></span>
                  <AppIcon name="download" class="file-dl" />
                </a>
                <img loading="lazy" decoding="async" v-else-if="isImageMsg(m.content)" class="bubble-img" :src="thumbUrl(m.content, 640)" :alt="$t('图片')" tabindex="0" role="button" :aria-label="$t('查看大图')" @keydown.enter.prevent.self="openImage(m.content)" @keydown.space.prevent.self="openImage(m.content)" @click="openImage(m.content)" />
                <template v-else-if="!(m.kind === 'voice' && m.attachment)">{{ m.content }}</template>
              </div>
              <button v-if="m._failed" class="send-fail" type="button" :disabled="m._retrying" @click="retrySend(m)">{{ m._retrying ? $t('重发中…') : $t('没发出去 · 点此重发') }}</button>
              <div class="chat-time">{{ String(m.created_at || '').slice(11, 16) }}<span v-if="m.sender_id === meId && i === lastOwnGIdx && !m._tmp && m.read_count > 0" class="read-mark"> · {{ $t('已读 {a}/{b}', { a: m.read_count, b: Math.max(gMemberCount - 1, 1) }) }}</span><button v-if="canRecall(m, 'group')" class="recall-btn" type="button" :disabled="recallBusy === m.id" @click="recallMsg(m, 'group')">{{ recallBusy === m.id ? $t('撤回中…') : $t('撤回') }}</button><button v-if="!selectMode && !m._tmp" class="msg-more" type="button" :aria-label="$t('消息操作')" @click.stop="openMsgMenu($event, m, 'group')">⋯</button></div>
            </div>
          </template>
        </div>
        <div v-if="gTypingText" class="typing-ind">{{ gTypingText }}</div>
        <!-- 群已解散/不在群里：不给输入框，免得打了半天发不出去 -->
        <div v-if="!gGone" class="chat-input-area">
          <div class="chat-tools">
            <button class="tool-btn" type="button" :data-tip="$t('发送图片')" :aria-label="$t('发送图片')" :disabled="uploading" @click="pickImage"><AppIcon name="image" /></button>
            <button class="tool-btn" type="button" :data-tip="$t('发送文件')" :aria-label="$t('发送文件')" :disabled="uploading" @click="pickFile"><AppIcon name="paperclip" /></button>
            <button class="tool-btn" type="button" :data-tip="$t('表情')" :aria-label="$t('表情')" @click="emojiOpen = !emojiOpen"><AppIcon name="smile" /></button>
            <button class="tool-btn" type="button" :data-tip="$t('发送语音（最长 60 秒）')" :aria-label="$t('发送语音')" :disabled="uploading || voiceRecording" @click="startVoiceRecord"><AppIcon name="mic" /></button>
            <button class="tool-btn mention-btn" type="button" :data-tip="$t('@群员提醒他')" :aria-label="$t('@群员')" @click="openMentionPicker">@</button>
            <span v-if="uploading" class="tool-tip">{{ $t('上传中…') }}</span>
          </div>
          <div v-if="mentionOpen" ref="mentionPanel" class="mention-panel" role="listbox" :aria-label="$t('选择要提醒的群员')">
            <div v-if="!gMembers.length" class="mention-empty">{{ $t('群成员没加载出来，先重新打开这个群再 @') }}</div>
            <div v-else-if="!mentionCandidates.length" class="mention-empty">{{ $t('没有匹配的群员') }}</div>
            <button v-for="(m, mi) in mentionCandidates" :key="m.id" type="button" class="mention-row" :class="{ active: mi === mentionIndex }" role="option" :aria-selected="mi === mentionIndex" @mouseenter="mentionIndex = mi" @click="pickMention(m)">
              <span class="mention-ava"><img loading="lazy" decoding="async" v-if="m.avatar" :src="thumbUrl(m.avatar, 64)" alt="" /><span v-else>{{ (m.nickname || m.username || '?').slice(0, 1) }}</span></span>
              <span class="mention-name">{{ m.remark || m.nickname || m.username }}</span>
              <span class="mention-uname">@{{ m.username }}</span>
            </button>
          </div>
          <div v-if="emojiOpen" class="emoji-panel" role="dialog" :aria-label="$t('选择表情')" v-trap.menu="() => emojiOpen = false">
            <button v-for="e in emojiList" :key="e" class="emoji-cell" type="button" @click="insertEmoji(e)">{{ e }}</button>
          </div>
          <div v-if="voiceRecording" class="voice-rec-bar" role="status">
            <span class="voice-rec-dot" aria-hidden="true"></span>
            <span class="voice-rec-txt">{{ $t('正在录音') }} {{ voiceSeconds }}″ / {{ VOICE_MAX_SECONDS }}″</span>
            <button type="button" class="voice-rec-cancel" @click="cancelVoiceRecord">{{ $t('取消') }}</button>
            <button type="button" class="voice-rec-send" @click="finishVoiceRecord">{{ $t('完成发送') }}</button>
          </div>
          <div v-else-if="voiceErr" class="voice-rec-bar err" role="alert">
            <span class="voice-rec-txt">{{ voiceErr }}</span>
            <button type="button" class="voice-rec-send" @click="startVoiceRecord">{{ $t('重试') }}</button>
            <button type="button" class="voice-rec-cancel" :aria-label="$t('关闭录音提示')" @click="voiceErr = ''">✕</button>
          </div>
          <div class="chat-input-row">
            <textarea ref="chatInput" v-model="draft" class="chat-input" rows="1" :aria-label="$t('发送到群聊')" :placeholder="$t('发送到群聊…（@昵称或@用户名 可以提醒群员）')" :title="$t('Enter 发送，Shift+Enter 换行')" @keydown="onEnterKey" @input="onDraftInput"></textarea>
            <button class="send-btn" :disabled="sending || !draft.trim()" @click="send">{{ sending ? $t('发送中…') : $t('发送') }}</button>
          </div>
        </div>
      </template>

      <!-- 私聊会话 -->
      <template v-else>
        <div v-if="chatLoading && !peer" class="center empty big">{{ $t('正在加载会话…') }}</div>
        <div v-else-if="chatError && !peer" class="center empty big">{{ $t('会话没加载出来') }}<br /><span class="sub">{{ $t('不是没有消息，是这次没拉到') }}</span>
          <button class="empty-go" type="button" @click="loadMsgs">{{ $t('重新加载') }}</button></div>
        <div v-else-if="!peer" class="center empty big">
          <div class="empty-emoji"><AppIcon name="chat" /></div>
          {{ $t('选择左侧会话开始聊天') }}
        </div>
        <template v-else>
          <div class="chat-head">
            <button class="chat-back" :data-tip="$t('返回列表')" :aria-label="$t('返回列表')" @click="backToList">←</button>
            <div class="ch-user" tabindex="0" role="button" :aria-label="$t('查看{name}的主页', { name: peer.remark || peer.nickname || peer.username })" @keydown.enter.prevent.self="goUser(peer.public_id || peer.id)" @keydown.space.prevent.self="goUser(peer.public_id || peer.id)" @click="goUser(peer.public_id || peer.id)">
              <span class="ch-avatar" :class="{ 'ai-avatar': peer.username === 'ai' }">
                <img loading="lazy" decoding="async" v-if="peer.avatar" :src="thumbUrl(peer.avatar, 96)" alt="" />
                <AiAvatar v-else-if="peer.username === 'ai'" />
                <span v-else>{{ (peer.remark || peer.nickname || peer.username || '?').slice(0, 1) }}</span>
                <span v-if="peerOnline" class="online-dot" :title="$t('在线')"></span>
              </span>
              <div class="ch-txt">
                <div class="ch-name">{{ peer.remark || peer.nickname || peer.username }}</div>
                <div class="ch-id"><template v-if="peer.remark">{{ peer.nickname || peer.username }} · </template><template v-if="peer.username">@{{ peer.username }} · </template>{{ peerOnline ? $t('在线') : $t('离线') }}</div>
              </div>
            </div>
            <!-- 批次 12 任务 13：AI 会话导出为 Markdown（仅 AI 助手会话显示） -->
            <button class="ch-manage" :data-tip="$t('搜索聊天记录')" :aria-label="$t('搜索聊天记录')" @click="openDmSearch"><AppIcon name="search" /></button>
            <button v-if="peer.username === 'ai' && msgs.length" class="ch-export" :data-tip="$t('导出对话为 Markdown')" :aria-label="$t('导出对话为 Markdown')" @click="exportAiChat"><AppIcon name="download" />{{ $t('导出') }}</button>
            <button class="ch-clear" :data-tip="$t('清空聊天记录')" :aria-label="$t('清空聊天记录')" @click="clearOpen = true"><AppIcon name="trash" /></button>
          </div>
          <div class="chat-body" :class="{ selecting: selectMode }" ref="chatBody" @scroll="onChatScroll('direct', $event)">
            <div v-if="msgs.length" class="earlier-bar">
              <button v-if="earlierError" type="button" class="earlier-btn err" :disabled="earlierLoading" @click="loadEarlier('direct')">{{ earlierLoading ? $t('正在加载…') : $t('更早的消息没加载出来，点此重试') }}</button>
              <button v-else-if="hasMore" type="button" class="earlier-btn" :disabled="earlierLoading" @click="loadEarlier('direct')">{{ earlierLoading ? $t('正在加载更早的消息…') : $t('加载更早的消息') }}</button>
              <span v-else class="earlier-end">{{ $t('没有更早的消息了') }}</span>
            </div>
            <div v-if="chatError && !msgs.length" class="center empty">{{ $t('消息没加载出来') }}<br /><span class="sub">{{ $t('不是没有消息，是这次没拉到') }}</span>
              <button class="empty-go" type="button" @click="loadMsgs">{{ $t('重新加载') }}</button></div>
            <div v-else-if="chatLoading && !msgs.length" class="center empty">{{ $t('正在加载消息…') }}</div>
            <div v-else-if="!msgs.length" class="center empty"><div class="empty-emoji"><AppIcon name="smile" /></div>{{ $t('还没有消息，打个招呼吧') }}</div>
            <template v-for="(m, i) in msgs" :key="m.id">
              <div v-if="i === 0 || dateKey(m.created_at) !== dateKey(msgs[i - 1].created_at)" class="chat-date">{{ fmtDay(m.created_at) }}</div>
              <div v-if="m.kind === 'recalled'" class="recall-row" :data-dmsg-id="m.id" :class="{ 'gmsg-highlight': highlightDmMsg === m.id }">{{ $t(m.content) }}</div>
              <div v-else class="chat-row" :data-dmsg-id="m.id" :class="{ mine: m.mine, 'gmsg-highlight': highlightDmMsg === m.id, selected: selectMode && selectedIds.includes(m.id) }"
                :tabindex="selectMode && selectScope === 'direct' && canSelectMsg(m) ? 0 : -1"
                :role="selectMode && selectScope === 'direct' ? 'checkbox' : undefined"
                :aria-checked="selectMode && selectScope === 'direct' ? selectedIds.includes(m.id) : undefined"
                :aria-label="selectMode && selectScope === 'direct' ? $t('选择这条消息') : undefined"
                @keydown.enter.prevent.self="onMsgRowKey($event, m, 'direct')" @keydown.space.self="onMsgRowKey($event, m, 'direct')"
                @contextmenu.prevent="openMsgMenu($event, m, 'direct')"
                @pointerdown="startMsgLongPress($event, m, 'direct')" @pointermove="onMsgPointerMove"
                @pointerup="cancelMsgLongPress" @pointerleave="cancelMsgLongPress" @pointercancel="cancelMsgLongPress"
                @click.capture="onMsgRowClick($event, m, 'direct')">
                <span v-if="selectMode" class="sel-check" :class="{ on: selectedIds.includes(m.id), off: !canSelectMsg(m) }" aria-hidden="true">{{ selectedIds.includes(m.id) ? '✓' : '' }}</span>
                <div class="bubble" :class="{ 'img-only': isImageMsg(m.content) || isLocalImage(m.content), 'file-only': m.kind === 'file', 'voice-only': m.kind === 'voice' }">
                  <button v-if="m.kind === 'voice' && m.attachment" class="voice-bubble" type="button"
                    :style="{ width: voiceBubbleWidth(m.attachment.duration) + 'px' }"
                    :aria-label="$t(voicePlayingId === m.id ? $t('暂停语音') : (voicePausedId === m.id ? $t('继续播放语音') : $t('播放语音'))) + (m.attachment.duration ? $t('，{n}秒', { n: m.attachment.duration }) : '')"
                    @click="toggleVoicePlay(m)">
                      <AppIcon :name="voicePlayingId === m.id ? 'pause' : 'play'" class="voice-ic" />
                      <span class="voice-bars" aria-hidden="true"><i v-for="(h, bi) in voiceBars" :key="bi" :style="{ height: h + 'px' }" :class="{ on: (voiceProgress[m.id] || 0) >= (bi + 1) / voiceBars.length }"></i></span>
                      <span class="voice-dur">{{ fmtVoiceDuration(m.attachment.duration) }}</span>
                      <span class="voice-progress" aria-hidden="true"><i :style="{ width: ((voiceProgress[m.id] || 0) * 100) + '%' }"></i></span>
                    </button>
                    <span v-if="m.kind === 'voice' && voiceErrorId === m.id" class="voice-err">{{ $t('播放失败，点气泡重试') }}</span>
                  <a v-else-if="m.kind === 'file' && m.attachment" class="file-card" :href="m.attachment.url" target="_blank" download @click="onFileCardClick($event, m, 'direct')">
                    <span class="file-ic"><AppIcon :name="isImageFile(m.attachment) ? 'image' : 'doc'" /></span>
                    <span class="file-meta"><span class="file-name">{{ m.attachment.name }}</span><span class="file-size">{{ fmtSize(m.attachment.size) }} · {{ fileCardHint(m) }}</span></span>
                    <AppIcon name="download" class="file-dl" />
                  </a>
                  <img loading="lazy" decoding="async" v-else-if="isImageMsg(m.content)" class="bubble-img" :src="thumbUrl(m.content, 640)" :alt="$t('图片')" tabindex="0" role="button" :aria-label="$t('查看大图')" @keydown.enter.prevent.self="openImage(m.content)" @keydown.space.prevent.self="openImage(m.content)" @click="openImage(m.content)" />
                  <!-- AI 会话图片回合（批次12-任务5）：本轮只活在内存里，图片以 dataURL 直接放气泡，不走 /messages -->
                  <img loading="lazy" decoding="async" v-else-if="isLocalImage(m.content)" class="bubble-img" :src="thumbUrl(m.content, 640)" :alt="$t('图片')" />
                  <template v-else-if="!(m.kind === 'voice' && m.attachment)">{{ m.content }}</template>
                </div>
                <button v-if="m._failed" class="send-fail" type="button" :disabled="m._retrying" @click="retrySend(m)">{{ m._retrying ? $t('重发中…') : $t('没发出去 · 点此重发') }}</button>
                <div class="chat-time">{{ String(m.created_at || '').slice(11, 16) }}<span v-if="m.mine && i === lastOwnIdx && !m._tmp" class="read-mark"> · {{ m.read_at ? $t('已读') : $t('未读') }}</span><button v-if="canRecall(m, 'direct')" class="recall-btn" type="button" :disabled="recallBusy === m.id" @click="recallMsg(m, 'direct')">{{ recallBusy === m.id ? $t('撤回中…') : $t('撤回') }}</button><button v-if="!selectMode && !m._tmp" class="msg-more" type="button" :aria-label="$t('消息操作')" @click.stop="openMsgMenu($event, m, 'direct')">⋯</button></div>
              </div>
            </template>
          </div>
          <div v-if="peerTyping" class="typing-ind">{{ $t('对方正在输入…') }}</div>
          <div class="chat-input-area">
            <div class="chat-tools">
              <button class="tool-btn" type="button" :data-tip="$t('发送图片')" :aria-label="$t('发送图片')" :disabled="uploading" @click="pickImage"><AppIcon name="image" /></button>
              <button class="tool-btn" type="button" :data-tip="$t('发送文件')" :aria-label="$t('发送文件')" :disabled="uploading" @click="pickFile"><AppIcon name="paperclip" /></button>
              <button class="tool-btn" type="button" :data-tip="$t('表情')" :aria-label="$t('表情')" @click="emojiOpen = !emojiOpen"><AppIcon name="smile" /></button>
              <button v-if="!isAiPeer" class="tool-btn" type="button" :data-tip="$t('发送语音（最长 60 秒，只能发给好友）')" :aria-label="$t('发送语音')" :disabled="uploading || voiceRecording" @click="startVoiceRecord"><AppIcon name="mic" /></button>
              <span v-if="uploading" class="tool-tip">{{ $t('上传中…') }}</span>
            </div>
            <!-- AI 会话待发送图片预览（批次12-任务5）：仅 AI 助手会话显示，缩略图可逐张移除 -->
            <div v-if="isAiPeer && aiPendingImages.length" class="ai-pending-imgs">
              <span v-for="(p, i) in aiPendingImages" :key="i" class="ai-pending-thumb">
                <img loading="lazy" decoding="async" :src="p.dataUrl" :alt="$t('图片')" />
                <button type="button" class="ai-pending-x" :aria-label="$t('移除图片')" @click="removeAiPendingImage(i)">✕</button>
              </span>
              <span class="ai-pending-hint">{{ $t('{n}/3 张 · 随文字一起发给 AI 识别', { n: aiPendingImages.length }) }}</span>
            </div>
            <div v-if="emojiOpen" class="emoji-panel" role="dialog" :aria-label="$t('选择表情')" v-trap.menu="() => emojiOpen = false">
              <button v-for="e in emojiList" :key="e" class="emoji-cell" type="button" @click="insertEmoji(e)">{{ e }}</button>
            </div>
          <div v-if="voiceRecording" class="voice-rec-bar" role="status">
              <span class="voice-rec-dot" aria-hidden="true"></span>
              <span class="voice-rec-txt">{{ $t('正在录音') }} {{ voiceSeconds }}″ / {{ VOICE_MAX_SECONDS }}″</span>
              <button type="button" class="voice-rec-cancel" @click="cancelVoiceRecord">{{ $t('取消') }}</button>
              <button type="button" class="voice-rec-send" @click="finishVoiceRecord">{{ $t('完成发送') }}</button>
            </div>
            <div v-else-if="voiceErr" class="voice-rec-bar err" role="alert">
              <span class="voice-rec-txt">{{ voiceErr }}</span>
              <button type="button" class="voice-rec-send" @click="startVoiceRecord">{{ $t('重试') }}</button>
              <button type="button" class="voice-rec-cancel" :aria-label="$t('关闭录音提示')" @click="voiceErr = ''">✕</button>
            </div>
            <div class="chat-input-row">
              <textarea ref="chatInput" v-model="draft" class="chat-input" rows="1" :aria-label="$t('输入消息')" :placeholder="$t('输入消息…')" :title="$t('Enter 发送，Shift+Enter 换行')" @keydown="onEnterKey" @input="onDraftInput"></textarea>
              <button class="send-btn" :disabled="sendBtnDisabled" @click="send">{{ sending ? $t('发送中…') : $t('发送') }}</button>
            </div>
          </div>
        </template>
      </template>
      <!-- 多选条：选完转发或取消，不占输入框 -->
      <div v-if="selectMode" class="select-bar" role="toolbar" :aria-label="$t('多选消息')">
        <span class="select-count">{{ $t('已选 {n} 条', { n: selectedIds.length }) }}</span>
        <button type="button" class="select-btn" @click="exitSelect">{{ $t('取消多选') }}</button>
        <button type="button" class="select-btn primary" :disabled="!selectedIds.length" @click="openForward(selectedMsgs())">{{ $t('转发') }}</button>
      </div>
    </div>

    <!-- 消息菜单：长按/右键/更多按钮，锚定小菜单不冲屏 -->
    <div v-if="msgMenu" class="conv-menu-mask" @click="msgMenu = null" @contextmenu.prevent="msgMenu = null">
      <div class="conv-menu msg-menu" role="menu" :style="{ left: msgMenu.x + 'px', top: msgMenu.y + 'px' }" @click.stop>
        <button v-if="msgMenu.m.kind !== 'file' && msgMenu.m.kind !== 'voice' && !isImageMsg(msgMenu.m.content)" type="button" role="menuitem" @click="copyMsgText(msgMenu.m)">{{ $t('复制') }}</button>
        <button v-if="canSelectMsg(msgMenu.m)" type="button" role="menuitem" @click="openForward([msgMenu.m])">{{ $t('转发') }}</button>
        <p v-else-if="msgMenu.m.kind === 'voice'" class="conv-menu-note">{{ $t('别人的语音不能转发，只能转自己录的。') }}</p>
        <button type="button" role="menuitem" @click="startSelect(msgMenu.m, msgMenu.scope)">{{ $t('多选消息') }}</button>
        <button v-if="canRecall(msgMenu.m, msgMenu.scope)" type="button" role="menuitem" :disabled="recallBusy === msgMenu.m.id" @click="recallFromMenu">{{ $t('撤回') }}</button>
      </div>
    </div>

    <!-- 转发选会话：整页（已有会话与群聊，AI 助手不在列） -->
    <div v-if="forwardOpen" class="g-page" role="dialog" aria-modal="true" :aria-label="$t('转发到')">
      <div class="g-page-inner">
        <div class="g-page-head">
          <button class="chat-back" type="button" :aria-label="$t('返回')" :disabled="forwardBusy" @click="forwardOpen = false">←</button>
          <h3>{{ $t('转发到') }}</h3>
          <span class="sub">{{ $t('已选 {n} 条', { n: forwardMsgs.length }) }}</span>
        </div>
        <input v-model="forwardQ" class="g-input g-search" type="search" :aria-label="$t('搜索会话')" :placeholder="$t('搜索会话、群聊')" />
        <div v-if="!forwardTargets.length" class="center empty">{{ forwardQ ? $t('没有匹配的会话，换个词试试') : $t('还没有可以转发的会话，先和好友聊一句或建个群') }}</div>
        <div v-else class="g-pick g-pick-page">
          <button v-for="r in forwardTargets" :key="r.key" type="button" class="g-user fwd-row" :disabled="forwardBusy" @click="doForward(r)">
            <span class="g-avatar">{{ (r.name || '?').slice(0, 1) }}</span>
            <span class="g-uname">{{ r.name }}<span class="g-uid">{{ r.sub }}</span></span>
            <span v-if="forwardBusy" class="sub">{{ $t('转发中…') }}</span>
          </button>
        </div>
      </div>
    </div>

    <!-- 图片选择（隐藏 input，工具栏图片按钮触发；AI 会话支持多选待发送，见 onImagePick） -->
    <input ref="imgInput" type="file" accept="image/*" multiple hidden @change="onImagePick" />
    <!-- 文件选择（隐藏 input，工具栏回形针触发） -->
    <input ref="fileInput" type="file" accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.md,.zip,.png,.jpg,.jpeg,.gif,.webp" multiple hidden @change="onFilePick" />

    <!-- 群内搜聊天记录：整页（后端只回本群未撤回消息；点结果定位高亮） -->
    <div v-if="gSearchOpen" class="g-page" role="dialog" aria-modal="true" :aria-label="$t('搜索群聊天记录')">
      <div class="g-page-inner">
        <div class="g-page-head">
          <button class="chat-back" type="button" :aria-label="$t('返回群聊')" @click="closeGroupSearch">←</button>
          <h3>{{ $t('搜索「{name}」的聊天记录', { name: gName }) }}</h3>
        </div>
        <div class="gsearch-row">
          <input ref="gSearchInput" v-model="gSearchQ" class="g-input gsearch-input" type="search" maxlength="100"
            :aria-label="$t('要找的词')" :placeholder="$t('输入要找的词，也能搜文件名')" @keydown="onSearchKey($event, 'group')" @input="onSearchInput('group')" />
          <button class="g-create" type="button" :disabled="gSearchLoading" @click="runGroupSearch">{{ gSearchLoading ? $t('正在找…') : $t('搜索') }}</button>
        </div>
        <p v-if="gSearchError" class="gsearch-err" role="alert">{{ gSearchError }}
          <button class="empty-go" type="button" :disabled="gSearchLoading" @click="runGroupSearch">{{ $t('重试') }}</button></p>
        <div v-else-if="gSearchLoading" class="center empty">{{ $t('正在这个群里找…') }}</div>
        <div v-else-if="gSearchDone && !gSearchResults.length" class="center empty">{{ $t('没找到「{q}」', { q: gSearchDoneQ }) }}<br />
          <span class="sub">{{ $t('这个群里没有带这个词的消息，撤回的也搜不到，换个词试试') }}</span></div>
        <template v-else-if="gSearchResults.length">
          <p class="g-note">{{ $t('共找到 {n} 条', { n: gSearchTotal }) }}{{ gSearchTotal > gSearchResults.length ? $t('，只显示最新 {n} 条，换更具体的词能缩小范围', { n: gSearchResults.length }) : '' }}{{ $t('。点一条跳到它在群里的位置。') }}</p>
          <button v-for="m in gSearchResults" :key="m.id" type="button" class="gsearch-item" @click="pickGroupSearchResult(m)">
            <span class="gsearch-meta">{{ m.nickname || m.username }} · {{ fmtSearchTime(m.created_at) }}</span>
            <span class="gsearch-text"><template v-for="(seg, si) in highlightSegments(groupMsgSummary(m), gSearchDoneQ)" :key="si"><mark v-if="seg.hit" class="gsearch-hit">{{ seg.text }}</mark><template v-else>{{ seg.text }}</template></template></span>
          </button>
        </template>
        <p v-else class="g-note">{{ $t('只搜这个群的聊天记录，最新在前；语音按「语音」和秒数搜，图片按「图片」搜，文件按文件名或「文件」搜。') }}</p>
      </div>
    </div>

    <!-- 单聊搜聊天记录：整页（后端只回自己参与的这段会话、撤回不回；点结果定位高亮） -->
    <div v-if="dmSearchOpen" class="g-page" role="dialog" aria-modal="true" :aria-label="$t('搜索聊天记录')">
      <div class="g-page-inner">
        <div class="g-page-head">
          <button class="chat-back" type="button" :aria-label="$t('返回会话')" @click="closeDmSearch">←</button>
          <h3>{{ $t('搜索与「{name}」的聊天记录', { name: peer ? (peer.remark || peer.nickname || peer.username) : '' }) }}</h3>
        </div>
        <div class="gsearch-row">
          <input ref="dmSearchInput" v-model="dmSearchQ" class="g-input gsearch-input" type="search" maxlength="100"
            :aria-label="$t('要找的词')" :placeholder="$t('输入要找的词，也能搜文件名')" @keydown="onSearchKey($event, 'direct')" @input="onSearchInput('direct')" />
          <button class="g-create" type="button" :disabled="dmSearchLoading" @click="runDmSearch">{{ dmSearchLoading ? $t('正在找…') : $t('搜索') }}</button>
        </div>
        <p v-if="dmSearchError" class="gsearch-err" role="alert">{{ dmSearchError }}
          <button class="empty-go" type="button" :disabled="dmSearchLoading" @click="runDmSearch">{{ $t('重试') }}</button></p>
        <div v-else-if="dmSearchLoading" class="center empty">{{ $t('正在这段对话里找…') }}</div>
        <div v-else-if="dmSearchDone && !dmSearchResults.length" class="center empty">{{ $t('没找到「{q}」', { q: dmSearchDoneQ }) }}<br />
          <span class="sub">{{ $t('这段对话里没有带这个词的消息，撤回的也搜不到，换个词试试') }}</span></div>
        <template v-else-if="dmSearchResults.length">
          <p class="g-note">{{ $t('共找到 {n} 条', { n: dmSearchTotal }) }}{{ dmSearchTotal > dmSearchResults.length ? $t('，只显示最新 {n} 条，换更具体的词能缩小范围', { n: dmSearchResults.length }) : '' }}{{ $t('。点一条跳到它在这段对话里的位置。') }}</p>
          <button v-for="m in dmSearchResults" :key="m.id" type="button" class="gsearch-item" @click="pickDmSearchResult(m)">
            <span class="gsearch-meta">{{ m.mine ? $t('我') : (m.nickname || m.username) }} · {{ fmtSearchTime(m.created_at) }}</span>
            <span class="gsearch-text"><template v-for="(seg, si) in highlightSegments(groupMsgSummary(m), dmSearchDoneQ)" :key="si"><mark v-if="seg.hit" class="gsearch-hit">{{ seg.text }}</mark><template v-else>{{ seg.text }}</template></template></span>
          </button>
        </template>
        <p v-else class="g-note">{{ $t('只搜你和对方的这段对话，最新在前；语音按「语音」和秒数搜，图片按「图片」搜，文件按文件名或「文件」搜。') }}</p>
      </div>
    </div>

    <!-- 建群 / 群管理：整页（填东西用页面不用弹窗，对照 App 建群页/群设置页） -->
    <div v-if="groupPage" class="g-page">
      <div class="g-page-inner">
        <div class="g-page-head">
          <button class="chat-back" type="button" :aria-label="$t('返回')" @click="closeGroupPage">←</button>
          <h3>{{ groupPage === 'create' ? $t('新建群聊') : $t('群管理') }}</h3>
        </div>

        <template v-if="groupPage === 'create'">
          <div class="g-label">{{ $t('群名称') }}</div>
          <input v-model="groupName" class="g-input" maxlength="30" :aria-label="$t('群名称（必填，最多 30 字）')" :placeholder="$t('群名称（必填，最多 30 字）')" />
          <div class="g-label">{{ $t('选择好友（已选 {n} 人）', { n: groupPick.length }) }}</div>
          <input v-model="groupPickQuery" class="g-input g-search" type="search" :aria-label="$t('搜索好友')" :placeholder="$t('搜索好友')" />
          <div class="g-pick g-pick-page">
            <div v-if="groupFriendsLoading" class="center empty">{{ $t('正在加载好友…') }}</div>
            <div v-else-if="groupFriendsError" class="center empty">{{ $t('好友没加载出来，不是没有好友') }}<br /><button class="empty-go" type="button" @click="loadGroupFriends">{{ $t('重新加载') }}</button></div>
            <div v-else-if="!groupFriends.length" class="center empty">{{ $t('还没有好友，先添加好友再建群') }}<br /><button class="empty-go" type="button" @click="$router.push('/zhiyu/friends?tab=friends')">{{ $t('去添加好友') }}</button></div>
            <div v-else-if="!visibleGroupFriends.length" class="center empty">{{ $t('没有符合的好友，换个关键词试试') }}</div>
            <div v-for="f in visibleGroupFriends" :key="f.other_id" class="g-user" :class="{ on: groupPick.includes(f.other_id) }" tabindex="0" role="checkbox" :aria-label="$t('选择{name}', { name: f.remark || f.nickname || f.username })" :aria-checked="groupPick.includes(f.other_id)" @keydown.enter.prevent.self="togglePick(f.other_id)" @keydown.space.prevent.self="togglePick(f.other_id)" @click="togglePick(f.other_id)">
              <span class="g-avatar"><img loading="lazy" decoding="async" v-if="f.avatar" :src="thumbUrl(f.avatar, 96)" alt="" /><span v-else>{{ (f.remark || f.nickname || f.username || '?').slice(0, 1) }}</span></span>
              <span class="g-uname">{{ f.remark || f.nickname || f.username }}<span v-if="f.remark && f.nickname" class="g-uid">{{ f.nickname }}</span><span class="g-uid">@{{ f.username }}</span></span>
              <span class="g-check">✓</span>
            </div>
          </div>
          <div class="g-foot">
            <button class="g-cancel" @click="closeGroupPage">{{ $t('取消') }}</button>
            <button class="g-create" :disabled="gBusy || !groupName.trim() || !groupPick.length" @click="createGroup">{{ gBusy ? $t('创建中…') : $t('创建群聊') }}</button>
          </div>
        </template>

        <template v-else>
          <div class="g-label">{{ $t('群头像') }}</div>
          <div class="g-avatar-row">
            <span class="ch-avatar group-avatar g-big-avatar">
              <img loading="lazy" decoding="async" v-if="activeGroupRow && activeGroupRow.avatar" :src="thumbUrl(activeGroupRow.avatar, 96)" alt="" />
              <span v-else-if="activeGroupRow && groupPreview(activeGroupRow).length" class="group-collage" :class="'n' + groupPreview(activeGroupRow).length">
                <span v-for="m in groupPreview(activeGroupRow)" :key="m.id" class="group-tile">
                  <img loading="lazy" decoding="async" v-if="m.avatar" :src="thumbUrl(m.avatar, 96)" alt="" />
                  <span v-else>{{ (m.nickname || m.username || '?').slice(0, 1) }}</span>
                </span>
              </span>
              <AppIcon v-else name="users" />
            </span>
            <span class="g-avatar-acts" v-if="isGroupOwner">
              <button class="g-create" type="button" :disabled="gAvatarBusy" @click="pickGroupAvatar">{{ gAvatarBusy ? $t('上传中…') : $t('更换群头像') }}</button>
              <button v-if="activeGroupRow && activeGroupRow.avatar" class="g-cancel" type="button" :disabled="gAvatarBusy" @click="clearGroupAvatar">{{ $t('恢复成员拼贴') }}</button>
            </span>
            <span v-else class="g-note">{{ $t('只有群主能改群头像，普通成员只能查看。') }}</span>
          </div>
          <input ref="gAvatarInput" type="file" accept="image/*" hidden @change="onGroupAvatarPick" />
          <div class="g-label">{{ $t('群名称') }}</div>
          <div class="g-rename-row">
            <input v-model="gNewName" class="g-input" maxlength="30" :aria-label="$t('群名称')" :placeholder="$t('群名称')" :disabled="!isGroupOwner" />
            <button class="g-create" :disabled="!isGroupOwner || !!gActBusy || !gNewName.trim() || gNewName.trim() === gName" @click="saveGroupName">{{ gActBusy === 'name' ? $t('保存中…') : $t('保存') }}</button>
          </div>
          <div class="g-label">{{ $t('群公告') }}</div>
          <textarea v-model="gAnnDraft" class="g-input g-ann-input" maxlength="500" rows="3" :aria-label="$t('还没有群公告')" :placeholder="$t('还没有群公告')" :disabled="!isGroupOwner"></textarea>
          <div v-if="isGroupOwner" class="g-foot g-foot-left">
            <button class="g-create" :disabled="!!gActBusy || gAnnDraft.trim() === gAnnouncement" @click="saveAnnouncement">{{ gActBusy === 'ann' ? $t('保存中…') : $t('保存公告') }}</button>
          </div>
          <p v-else class="g-note">{{ $t('只有群主能改群名和群公告，你可以查看成员、退群。') }}</p>
          <div class="g-label">{{ $t('成员（{n}）', { n: gMembers.length }) }}</div>
          <input v-if="gMembers.length > 8" v-model="gMemberQuery" class="g-input g-search" type="search" :aria-label="$t('搜索成员')" :placeholder="$t('搜索成员（备注、昵称或用户名）')" />
          <div v-if="gDetailError" class="center empty">{{ $t('成员没加载出来') }}<br /><button class="empty-go" type="button" @click="loadGroupDetail(activeGroup)">{{ $t('重新加载') }}</button></div>
          <div class="g-pick g-pick-page">
            <div v-if="gMembers.length && !visibleMembers.length" class="center empty">{{ $t('没有符合的成员，换个关键词试试') }}</div>
            <div v-for="m in visibleMembers" :key="m.id" class="g-user">
              <span class="g-avatar"><img loading="lazy" decoding="async" v-if="m.avatar" :src="thumbUrl(m.avatar, 96)" alt="" /><span v-else>{{ (m.nickname || m.username || '?').slice(0, 1) }}</span></span>
              <span class="g-uname">{{ m.remark || m.nickname || m.username }}<span v-if="m.remark && m.nickname" class="g-uid">{{ m.nickname }}</span><span v-if="m.id === groupOwnerId" class="g-owner-tag">{{ $t('群主') }}</span><span class="g-uid">@{{ m.username }}</span></span>
              <span class="g-online" :class="{ on: m.online }">{{ m.online ? $t('在线') : $t('离线') }}</span>
              <button v-if="isGroupOwner && m.id !== meId" class="g-remove" type="button" :data-tip="$t('移出')" :aria-label="$t('把{name}移出群聊', { name: m.remark || m.nickname || m.username })" :disabled="!!gActBusy" @click="removeGroupMember(m)"><AppIcon name="x" /></button>
            </div>
          </div>
          <template v-if="isGroupOwner">
            <div class="g-label">{{ $t('添加成员（只能拉好友）') }}</div>
            <input v-model="groupPickQuery" class="g-input g-search" type="search" :aria-label="$t('搜索好友')" :placeholder="$t('搜索好友')" />
            <div class="g-pick g-pick-page">
              <div v-if="groupFriendsLoading" class="center empty">{{ $t('正在加载好友…') }}</div>
              <div v-else-if="groupFriendsError" class="center empty">{{ $t('好友没加载出来，不是没有好友') }}<br /><button class="empty-go" type="button" @click="loadGroupFriends">{{ $t('重新加载') }}</button></div>
              <div v-else-if="!addableFriends.length" class="center empty">{{ $t('没有可添加的好友') }}</div>
              <div v-else-if="!visibleAddableFriends.length" class="center empty">{{ $t('没有符合的好友，换个关键词试试') }}</div>
              <div v-for="f in visibleAddableFriends" :key="f.other_id" class="g-user" :class="{ on: gAddPick.includes(f.other_id) }" tabindex="0" role="checkbox" :aria-label="$t('选择{name}', { name: f.remark || f.nickname || f.username })" :aria-checked="gAddPick.includes(f.other_id)" @keydown.enter.prevent.self="toggleAddPick(f.other_id)" @keydown.space.prevent.self="toggleAddPick(f.other_id)" @click="toggleAddPick(f.other_id)">
                <span class="g-avatar"><img loading="lazy" decoding="async" v-if="f.avatar" :src="thumbUrl(f.avatar, 96)" alt="" /><span v-else>{{ (f.remark || f.nickname || f.username || '?').slice(0, 1) }}</span></span>
                <span class="g-uname">{{ f.remark || f.nickname || f.username }}<span v-if="f.remark && f.nickname" class="g-uid">{{ f.nickname }}</span><span class="g-uid">@{{ f.username }}</span></span>
                <span class="g-check">✓</span>
              </div>
            </div>
            <div v-if="gAddPick.length" class="g-foot g-foot-left">
              <button class="g-create" :disabled="!!gActBusy" @click="addGroupMembers">{{ gActBusy === 'add' ? $t('添加中…') : $t('添加 {n} 人', { n: gAddPick.length }) }}</button>
            </div>
          </template>
          <div class="g-danger-zone">
            <button class="g-create danger" :disabled="!!gActBusy" @click="leaveGroup">{{ gActBusy === 'leave' ? $t('退出中…') : $t('退群') }}</button>
            <button v-if="isGroupOwner" class="g-create danger" :disabled="!!gActBusy" @click="dissolveGroup">{{ gActBusy === 'dissolve' ? $t('解散中…') : $t('解散群聊') }}</button>
          </div>
          <p v-if="isGroupOwner" class="g-note">{{ $t('退群后群主会自动转给最早入群的成员；解散会删掉全部群消息，所有人都看不到这个群了。') }}</p>
        </template>
      </div>
    </div>

    <!-- Office 消息文件：后端转码预览（复用 PdfPreview；失败明说+下载回退） -->
    <PdfPreview v-if="officePreview" :preview-path="officePreview.path"
      :title="officePreview.name" :download-url="officePreview.url"
      @close="officePreview = null" />
    <!-- 文件预览（复用附件口径 attachmentInfo；签名链接原样用，不拼改） -->
    <div v-if="filePreview" class="fp-mask" @click.self="closeFilePreview">
      <div class="fp-dialog" role="dialog" aria-modal="true" :aria-label="$t('文件预览')" v-trap="() => closeFilePreview()">
        <header class="fp-head">
          <span class="fp-name">{{ filePreview.name }}</span>
          <a class="fp-dl" :href="filePreview.url" target="_blank" download><AppIcon name="download" />{{ $t('下载') }}</a>
          <button type="button" class="fp-x" :title="$t('关闭')" :aria-label="$t('关闭预览')" @click="closeFilePreview"><AppIcon name="x" /></button>
        </header>
        <div class="fp-body">
          <img loading="lazy" decoding="async" v-if="filePreview.kind === 'image'" class="fp-img" :src="filePreview.url" :alt="$t('图片预览')" />
          <iframe v-else-if="filePreview.kind === 'pdf'" class="fp-frame" :src="filePreview.url" :title="$t('PDF 预览')"></iframe>
          <video v-else-if="filePreview.kind === 'video'" class="fp-media" :src="filePreview.url" controls></video>
          <audio v-else-if="filePreview.kind === 'audio'" class="fp-audio" :src="filePreview.url" controls></audio>
          <p v-else-if="filePreview.loading" class="fp-state">{{ $t('正在加载文本预览…') }}</p>
          <p v-else-if="filePreview.error" class="fp-state">{{ filePreview.error }}</p>
          <template v-else-if="filePreview.kind === 'text'">
            <pre class="fp-text">{{ filePreview.text }}</pre>
            <p v-if="filePreview.truncated" class="fp-state">{{ $t('内容较长，只预览了前一部分，完整内容请下载文件') }}</p>
          </template>
        </div>
      </div>
    </div>

    <!-- 清空聊天记录弹窗 -->
    <div v-if="clearOpen" class="g-modal" @click.self="clearOpen = false">
      <div class="g-dialog g-clear-dialog" role="alertdialog" aria-modal="true" :aria-label="$t('清空聊天记录')" v-trap="() => clearOpen = false">
        <h3><AppIcon name="trash" /> {{ $t('清空聊天记录') }}</h3>
        <p class="g-clear-tip">{{ $t('确定清空与「{name}」的聊天记录吗？对方那边也会一起删掉，此操作不可恢复。', { name: (peer && (peer.remark || peer.nickname || peer.username)) || $t('对方') }) }}</p>
        <div class="g-foot">
          <button class="g-cancel" @click="clearOpen = false">{{ $t('取消') }}</button>
          <button class="g-create danger" :disabled="gBusy" @click="doClear">{{ gBusy ? $t('清空中…') : $t('清空') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import api from '@/utils/api.js'
import { t } from '@/i18n/index.js'
import { thumbUrl } from '@/utils/thumb.js'
import toast from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import AiAvatar from '@/components/AiAvatar.vue'
import PdfPreview from '@/components/PdfPreview.vue'
import { openExternal } from '@/utils/openExternal.js'
import { attachmentInfo } from '@/utils/attachmentPreview.js'
import { applyRecalled } from '@/utils/webRecall.js'
import {
  mentionQueryAtEnd, filterMentionCandidates, moveMentionIndex, applyMentionPickAt,
} from '@/utils/mentionPicker.js'
import {
  VOICE_MAX_SECONDS, VOICE_MAX_BYTES, fmtVoiceDuration, voiceBubbleWidth,
  pickRecorderMime, voiceFileName, recorderErrorText,
} from '@/utils/webVoice.js'
import { groupMsgSummary, highlightSegments, searchKeywordError } from '@/utils/webGroupSearch.js'
import { newClientMsgId, isForwardable, forwardPayload, toggleSelected } from '@/utils/webForward.js'

export default {
  name: 'Messages',
  components: { AppIcon, AiAvatar, PdfPreview },
  data() {
    return {
      convs: [],
      groups: [],
      aiInfo: null,
      filePreview: null, // {kind,name,url,text?,loading?,error?,truncated?}
      _filePreviewSeq: 0,
      officePreview: null, // {path,name,url} Office 转码预览
      active: null,
      activeGroup: null,
      peer: null,
      msgs: [],
      gMsgs: [],
      gMembers: [],
      draft: '',
      sending: false,
      uploading: false,
      emojiOpen: false,
      mentionOpen: false, // 群聊 @选人面板
      mentionQuery: '',
      mentionIndex: 0, // @ 面板键盘选中项（上下键移动，回车/Tab 确认）
      mentionCursor: null, // @ 触发时光标位置（中间打 @ 也能选）
      q: '',
      emojiList: ['😀', '😄', '😂', '🤣', '😊', '😍', '😘', '😜', '😎', '🤔', '😅', '😢', '😭', '😡', '😴', '🥰', '😇', '🤗', '👍', '👏', '🙏', '🎉', '❤️', '🔥'],
      timer: null,
      groupPage: null, // 'create' | 'settings' 整页，不用弹窗
      menuOpen: false,
      readAllBusy: false,
      clearOpen: false,
      groupName: '',
      groupFriends: [],
      groupPick: [],
      // P2-28：typing / 在线 / 已读 / 文件 / 群管理
      peerTyping: false,
      peerOnline: false,
      // 批次 12 任务 17：系统通知（用户侧入口）
      notices: [],
      noticesUnread: 0,
      noticesTotal: 0, // 系统通知总数（翻更早用，此前只拉第一页 20 条）
      noticesPage: 1,
      noticesLoadingMore: false,
      noticesMoreError: false,
      activeNotices: false,
      gTyping: [],
      gMemberCount: 0,
      lastTypingAt: 0,
      gAnnouncement: '',
      gAnnDraft: '',
      gDetailName: '', // 群详情里的群名（列表没拉到时群头兜底，不装「群聊」）
      gMemberQuery: '', // 群管理成员搜索（认备注/昵称/用户名）
      gDetailError: false,
      gActBusy: '',
      groupFriendsLoading: false,
      groupFriendsError: false,
      groupPickQuery: '',
      gNewName: '',
      gAddPick: [],
      groupOwnerId: 0,
      // 批次 12 任务 5：AI 会话图片回合（只活在内存里，不走 /messages，见 sendAiImageTurn）
      aiPendingImages: [], // [{ dataUrl, name }] 待发送图片
      aiLocalMsgs: [], // 本轮图片问答的本地消息（用户图 + AI 回答），每次 loadMsgs 后拼回 msgs 末尾
      // 二轮深走：加载/失败态不装空、草稿按会话隔离、切会话竞态守卫
      listLoading: true,
      listError: false,
      _listErr: {},
      chatError: false,
      gGone: '', // 群已解散/已不在群里的明说文案，非空时停轮询
      chatLoading: false,
      drafts: {},
      loadSeq: 0,
      gLoadSeq: 0,
      // 历史分页：初次拉最新 50 条，before 游标往前翻；轮询只合并最新页
      hasMore: false, nextBefore: null, earlierLoading: false, earlierError: false,
      gHasMore: false, gNextBefore: null, gEarlierLoading: false, gEarlierError: false,
      // @定位窗口与最新页之间的缺口：往下滚逐段补齐（around before=0）
      gHasMoreAfter: false, gNextAfter: null, gLaterLoading: false,
      highlightGMsg: null, // @通知定位到的群消息高亮，几秒后自动消
      // 群内搜聊天记录整页
      gSearchOpen: false, gSearchQ: '', gSearchDoneQ: '', gSearchResults: [],
      gSearchTotal: 0, gSearchLoading: false, gSearchError: '', gSearchDone: false, _gSearchSeq: 0,
      // 单聊搜聊天记录整页 + 定位窗口缺口（与群聊同口径）
      dmSearchOpen: false, dmSearchQ: '', dmSearchDoneQ: '', dmSearchResults: [],
      dmSearchTotal: 0, dmSearchLoading: false, dmSearchError: '', dmSearchDone: false, _dmSearchSeq: 0,
      highlightDmMsg: null,
      dmHasMoreAfter: false, dmNextAfter: null, dmLaterLoading: false,
      gBusy: false,
      convMenu: null, // {scope, targetId, name, pinned, muted, x, y, busy, row}
      recallBusy: null,
      recalledSince: {}, // 会话key -> 上次 server_time 水位（撤回增量）
      gAvatarBusy: false,
      // 语音消息：录音态/播放态（音频对象本体不进 data，挂 this._voice*）
      VOICE_MAX_SECONDS,
      voiceRecording: false,
      voiceSeconds: 0,
      voiceErr: '',
      voicePlayingId: null,
      voicePausedId: null, // 暂停中的语音（再点续播，不从头）
      voiceProgress: {},
      voiceErrorId: null,
      voiceBars: [7, 12, 17, 11, 19, 14, 8, 16, 20, 12, 9, 15],
      _serverOffsetMs: 0, // 服务端时间与本机时钟差（撤回入口按服务端算）
      _listSeq: {}, // 会话列表三路请求序号（旧响应不盖新徽标）
      _lpTimer: null,
      _lpFiredAt: 0,
      // 消息菜单/多选转发（五走）：长按/右键/更多按钮开菜单，
      // 多选后整页选会话转发（填东西用页面不用弹窗）
      msgMenu: null, // {m, scope, x, y}
      selectMode: false,
      selectScope: '',
      selectedIds: [],
      forwardOpen: false,
      forwardQ: '',
      forwardBusy: false,
      forwardMsgs: [],
      _msgLpTimer: null,
      _msgLpFiredAt: 0,
    }
  },
  computed: {
    meId() { return useAuthStore().user?.id },
    // 转发目标：已有会话+群聊（AI 助手不算，转发过去会逐条触发回复）
    forwardTargets() {
      const q = this.normSearch(this.forwardQ.trim())
      const rows = []
      for (const g of this.groups) {
        rows.push({ key: 'g' + g.id, scope: 'group', to: g.id, name: g.name,
          sub: t('群聊') })
      }
      for (const c of this.convs) {
        if (!c.peer || c.peer.username === 'ai') continue
        rows.push({ key: 'd' + c.peer.id, scope: 'direct',
          to: c.peer.public_id || c.peer.id,
          name: c.peer.remark || c.peer.nickname || c.peer.username,
          sub: '@' + c.peer.username })
      }
      if (!q) return rows
      return rows.filter(r => this.normSearch(r.name + ' ' + r.sub).includes(q))
    },
    // 当前打开的是不是 AI 助手官方账号会话
    isAiPeer() { return !!this.peer && this.peer.username === 'ai' },
    // 发送按钮：AI 会话有待发图片时，没写字也能发
    sendBtnDisabled() {
      if (this.sending) return true
      if (!this.draft.trim() && this.isAiPeer && this.aiPendingImages.length) return false
      return !this.draft.trim()
    },
    gName() { const g = this.groups.find(x => x.id === this.activeGroup); return g ? g.name : (this.gDetailName || t('群聊')) },
    activeGroupRow() { return this.groups.find(x => x.id === this.activeGroup) || null },
    isGroupOwner() { return !!this.groupOwnerId && this.groupOwnerId === this.meId },
    addableFriends() {
      const inGroup = new Set(this.gMembers.map(m => m.id))
      return this.groupFriends.filter(f => !inGroup.has(f.other_id))
    },
    visibleGroupFriends() { return this.filterFriends(this.groupFriends) },
    visibleAddableFriends() { return this.filterFriends(this.addableFriends) },
    // 群管理成员搜索：认备注/昵称/用户名，人多不用干滚找人
    visibleMembers() {
      const q = this.normSearch(this.gMemberQuery.trim())
      if (!q) return this.gMembers
      return this.gMembers.filter(m => this.normSearch(
        (m.remark || '') + ' ' + (m.nickname || '') + ' ' + (m.username || '')).includes(q))
    },
    gTypingText() {
      if (!this.gTyping.length) return ''
      const names = this.gTyping.map(t => t.nickname || t.username).filter(Boolean)
      if (!names.length) return ''
      return t('{name} 正在输入…', { name: names.length === 1 ? names[0] : names.join(t('、')) })
    },
    // @选人候选：群成员排除自己，按已输入的 @后文字过滤昵称/用户名
    mentionCandidates() {
      return filterMentionCandidates(this.gMembers, this.mentionQuery, this.meId)
    },
    // 最后一条自己发的消息下标（已读回执只标在这一条上，避免满屏）
    lastOwnIdx() {
      for (let i = this.msgs.length - 1; i >= 0; i--) if (this.msgs[i].mine) return i
      return -1
    },
    lastOwnGIdx() {
      for (let i = this.gMsgs.length - 1; i >= 0; i--) if (this.gMsgs[i].sender_id === this.meId) return i
      return -1
    },
    // 列表搜索：按对方备注/昵称/用户名/群名/最新一条过滤（纯前端，
    // 不请求后端）。预览显什么就搜什么：[图片]/[文件]/[语音]/撤回
    // 占位/群发送者都认（此前只搜原文，图片正文是 URL 搜不到）；
    // 大小写与全角归一（ＡＬＩＣＥ 能搜到 alice）。
    filteredConvs() {
      const q = this.normSearch(this.q.trim())
      if (!q) return this.convs
      return this.convs.filter(c => this.normSearch(
        (c.peer.remark || '') + ' ' + (c.peer.nickname || '') + ' '
        + (c.peer.username || '') + ' ' + (c.last || '') + ' '
        + this.previewOf(c.last, c.last_kind)).includes(q))
    },
    filteredGroups() {
      const q = this.normSearch(this.q.trim())
      if (!q) return this.groups
      return this.groups.filter(g => this.normSearch(
        (g.name || '') + ' ' + (g.last_content || '') + ' '
        + (g.last_sender_name || '') + ' '
        + this.groupPreviewText(g)).includes(q))
    },
    showAi() {
      const q = this.normSearch(this.q.trim())
      if (!q) return true
      return this.normSearch('ai 助手 ai助手 ' + ((this.aiInfo && this.aiInfo.nickname) || '')
        + ' ' + t('官方账号') + ' ' + t('随时问我问题，对话会一直保留')
        + ' ' + t('AI 助手')).includes(q)
    },
    // 系统通知入口：无搜索时常驻置顶；搜索时标题/最新一条标题
    // 内容相关就出现（此前搜通知标题搜不到入口）
    showNotices() {
      const q = this.normSearch(this.q.trim())
      if (!q) return true
      const latest = this.latestNotice
      return this.normSearch(t('系统通知') + ' 通知 站长 '
        + (latest ? latest.title + ' ' + latest.content : '')).includes(q)
    },
    latestNotice() { return this.notices.length ? this.notices[0] : null },
    // 列表全部未读（单聊+群聊+系统通知），全部已读入口据此显数/禁用
    totalUnread() {
      return this.convs.reduce((n, c) => n + (c.unread || 0), 0)
        + this.groups.reduce((n, g) => n + (g.unread_count || 0), 0)
        + (this.noticesUnread || 0)
    },
  },
  mounted() {
    const withKey = this.$route.query.with
    const groupKey = this.$route.query.group
    this.loadAll()
    if (withKey) this.openConv(withKey)
    else if (groupKey && Number(groupKey)) this.openGroup(Number(groupKey), Number(this.$route.query.msg) || null)
    // 轻量轮询：有新消息时自动刷新（6s）；正在发送/上传时跳过，
    // 否则轮询的 loadMsgs 会把乐观更新的临时消息冲掉（发出去又闪没，等重载才回来）
    // P2-28：每次轮询顺带发一次在线心跳（30 秒无心跳即离线）
    this.timer = setInterval(() => {
      // 页签藏起来就别发在线心跳装在线（六走）
      if (document.hidden) return
      api.post('/messages/presence').catch(() => {})
      if (this.sending || this.uploading) return
      this.refreshLists()
      if (this.activeGroup && !this.gGone) this.loadGMsgs()
      else if (this.activeNotices) this.loadNotices()
      else if (this.active) this.loadMsgs()
    }, 6000)
    document.addEventListener('keydown', this.onGlobalKey)
    document.addEventListener('click', this.onDocClickMenu)
    document.addEventListener('visibilitychange', this.onVisible)
    window.addEventListener('zhiyu:net-recovered', this.onVisible)
  },
  beforeUnmount() {
    if (this.timer) clearInterval(this.timer)
    document.removeEventListener('keydown', this.onGlobalKey)
    document.removeEventListener('click', this.onDocClickMenu)
    document.removeEventListener('visibilitychange', this.onVisible)
    window.removeEventListener('zhiyu:net-recovered', this.onVisible)
    document.body.classList.remove('chatting')
    this.cancelVoiceRecord()
    this.stopVoicePlayback()
  },
  watch: {
    // 已在消息页时点小面板的群 @ 通知：路由只变 query 不重挂，手动接住定位
    '$route.query'(q, old) {
      if (q?.group && Number(q.group) && (q.group !== old?.group || q.msg !== old?.msg)) {
        if (Number(q.group) === this.activeGroup && q.msg) this.locateGroupMsg(Number(q.msg))
        else this.openGroup(Number(q.group), Number(q.msg) || null)
      } else if (q?.with && q.with !== old?.with && String(q.with) !== String(this.active)) {
        // 已在消息页点私信通知/好友消息：只变 query 不重挂，
        // 不接住就停在旧会话装没点（六走）
        this.openConv(q.with)
      }
    },
    active() { this.syncChatting() },
    activeGroup() { this.syncChatting() },
    activeNotices() { this.syncChatting() },
  },
  methods: {
    // 三横线下拉锚定浮起：点菜单/按钮外面就关，不盖着会话列表
    onDocClickMenu(e) {
      if (this.menuOpen && !e.target.closest('.msg-menu, .msg-menu-btn')) this.menuOpen = false
    },
    thumbUrl,
    // 搜索归一：全角转半角 + 小写，备注/用户名大小写全角都认
    normSearch(s) { return String(s || '').normalize('NFKC').toLowerCase() },
    tmpId() { return 'tmp-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8) },
    // 发送中切走、回来前失败：失败气泡按会话暂存，进原会话时
    // 拼回列表（此前切走即丢，toast 说能重发却找不到气泡）
    stashFailed(scope, to, tmp) {
      if (!this._failedStash) this._failedStash = {}
      const k = scope + ':' + to
      if (!this._failedStash[k]) this._failedStash[k] = []
      if (!this._failedStash[k].includes(tmp)) this._failedStash[k].push(tmp)
    },
    takeStashed(scope, to) {
      const k = scope + ':' + to
      const list = (this._failedStash && this._failedStash[k]) || []
      if (this._failedStash) delete this._failedStash[k]
      return list
    },
    inTarget(target) {
      return target.scope === 'group'
        ? this.activeGroup === target.to : this.active === target.to
    },
    // 进入具体聊天（移动端）：隐藏顶部导航栏，聊天页全屏
    syncChatting() {
      document.body.classList.toggle('chatting', !!this.active || !!this.activeGroup || !!this.activeNotices)
    },
    // 批次 12 任务 7：消息页全屏后没有应用壳，桌面端点此回每日简报
    backToApp() {
      this.$router.push('/zhiyu/learn')
    },
    // 列表自动刷新：新会话/未读不用手动刷（定案）；群最后消息并行取，不逐个等
    refreshLists() { this.loadConvs(); this.loadGroups(); if (!this.activeNotices) this.loadNotices() },
    onVisible() {
      if (document.hidden) return
      this.refreshLists()
      if (this.activeGroup && !this.gGone) this.loadGMsgs()
      else if (this.activeNotices) this.loadNotices()
      else if (this.active) this.loadMsgs()
    },
    // 草稿按会话隔离：切走先存、切回恢复，话不带到别人那儿误发
    draftKey() {
      if (this.activeGroup) return 'g:' + this.activeGroup
      if (this.active) return 'd:' + this.active
      return ''
    },
    stashDraft() {
      const k = this.draftKey()
      if (k) this.drafts[k] = this.draft
    },
    restoreDraft() {
      const k = this.draftKey()
      this.draft = k ? (this.drafts[k] || '') : ''
      this.$nextTick(() => this.autoGrow())
    },
    // 中文输入法选词的回车不发送（isComposing / 229）；Shift+Enter 换行照旧
    onEnterKey(e) {
      if (e.isComposing || e.keyCode === 229) return
      // @ 面板开着：上下选、回车/Tab 确认选中、Esc 关闭；
      // 这时回车是选人不是发送，别把没打完的 @ 发出去
      if (this.mentionOpen && this.activeGroup) {
        if (e.key === 'Escape') { e.preventDefault(); this.mentionOpen = false; return }
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          e.preventDefault()
          this.mentionIndex = moveMentionIndex(
            this.mentionIndex, e.key === 'ArrowDown' ? 1 : -1,
            this.mentionCandidates.length)
          this.$nextTick(() => {
            const el = this.$refs.mentionPanel?.querySelector('.mention-row.active')
            if (el) el.scrollIntoView({ block: 'nearest' })
          })
          return
        }
        if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') {
          const m = this.mentionCandidates[this.mentionIndex]
          e.preventDefault()
          if (m) this.pickMention(m)
          // 没匹配的群员：回车别把没打完的 @ 发出去，Tab 别跳走
          // 焦点；面板留着明说没有匹配，按 Esc 关掉后回车照常发送
          return
        }
      }
      if (e.key !== 'Enter' || e.shiftKey) return
      e.preventDefault()
      this.send()
    },
    onDraftInput(e) {
      this.onTypeInput(); this.autoGrow()
      // 群聊输入 @ 后弹出选人面板（后端按 @用户名精确提醒，
      // 手打昵称打错/重名会静默不提醒，所以给选的、不靠记）；
      // 光标在中间打 @ 也弹（此前只认草稿末尾，中间 @ 没反应）
      if (!this.activeGroup) { this.mentionOpen = false; return }
      const cursor = e && e.target && e.target.selectionStart != null
        ? e.target.selectionStart : this.draft.length
      const q = mentionQueryAtEnd(this.draft, cursor)
      if (q !== null) {
        this.mentionQuery = q; this.mentionOpen = true
        this.mentionIndex = 0; this.mentionCursor = cursor
      } else this.mentionOpen = false
    },
    // 点选人：把末尾 @已输入 换成 @用户名 + 空格（后端精确命中口径）
    pickMention(m) {
      const r = applyMentionPickAt(this.draft, m.username, this.mentionCursor)
      this.draft = r.text
      this.mentionOpen = false
      this.mentionCursor = r.cursor
      this.$nextTick(() => {
        const ta = this.$refs.chatInput
        if (ta) { ta.focus(); ta.setSelectionRange(r.cursor, r.cursor) }
        this.autoGrow()
      })
    },
    // 工具栏 @ 按钮：没打 @ 也能选人
    openMentionPicker() {
      if (!/(?:^|\s)@[^\s@]*$/.test(this.draft)) {
        this.draft += (this.draft && !this.draft.endsWith(' ') ? ' @' : '@')
      }
      this.onDraftInput()
      this.$nextTick(() => { const ta = this.$refs.chatInput; if (ta) ta.focus() })
    },
    autoGrow() {
      const ta = this.$refs.chatInput
      if (!ta) return
      ta.style.height = 'auto'
      ta.style.height = Math.min(ta.scrollHeight, 120) + 'px'
    },
    markListPart(name, ok) {
      if (ok) delete this._listErr[name]
      else this._listErr[name] = 1
      this.listError = Object.keys(this._listErr).length > 0
    },
    // 只有贴着底部（或刚打开）才自动滚到底，翻看旧消息时不被轮询拽走
    nearBottom(el) { return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 120 },
    async loadAll() {
      if (!this.convs.length && !this.groups.length && !this.aiInfo) this.listLoading = true
      await Promise.all([this.loadConvs(), this.loadGroups(), this.loadNotices()])
      this.listLoading = false
    },
    // 全部已读：走后端一次清三路未读；失败明说、徽标原样留着可重试，
    // 成功才清本地徽标并刷新列表（不假清）
    async readAllMessages() {
      if (this.readAllBusy) return // 未读数未知时也让清（列表拉失败的恢复路）
      this.readAllBusy = true
      try {
        await api.post('/messages/read-all')
        this.convs.forEach(c => { c.unread = 0 })
        this.groups.forEach(g => { g.unread_count = 0 })
        this.noticesUnread = 0
        this.notices.forEach(n => { n.is_read = true })
        toast.success(t('全部已读'))
        this.refreshLists()
      } catch (e) {
        toast.error(t('全部已读没成功，未读还在，可以再试一次'))
      }
      this.readAllBusy = false
    },
    // ── 系统通知（批次 12 任务 17） ──
    async loadNotices() {
      const seq = (this._listSeq.notices = (this._listSeq.notices || 0) + 1)
      try {
        const res = await api.get('/notices?page=1&size=20')
        if (seq !== this._listSeq.notices) return true // 有更新的一路在飞，旧响应不盖
        const first = res.data.items || []
        // 已翻出的更早通知保留在尾部：轮询只刷新第一页，
        // 不把人刚翻到的旧通知冲掉
        const seen = new Set(first.map(n => n.id))
        const older = this.notices.filter(n => !seen.has(n.id)
          && (!first.length || n.id < first[first.length - 1].id))
        this.notices = first.concat(older)
        this.noticesTotal = res.data.total ?? this.notices.length
        this.noticesUnread = res.data.unread || 0
        this.markListPart('notices', true)
        return true
      } catch (e) {
        if (seq === this._listSeq.notices) this.markListPart('notices', false)
        return false
      }
    },
    // 系统通知翻更早：后端分页，此前只拉第一页 20 条，
    // 第 21 条起在消息页永远看不到
    async loadMoreNotices() {
      if (this.noticesLoadingMore || this.notices.length >= this.noticesTotal) return
      this.noticesLoadingMore = true
      this.noticesMoreError = false
      const seq = this._listSeq.notices || 0
      const nextPage = Math.floor(this.notices.length / 20) + 1
      try {
        const res = await api.get('/notices?page=' + nextPage + '&size=20')
        // 期间刷新过第一页（新通知进来页码已移位）：旧页追加会
        // 跳过中间几条，丢弃这次、按钮还在可再点（六走）
        if (seq !== (this._listSeq.notices || 0)) {
          this.noticesLoadingMore = false
          return
        }
        const seen = new Set(this.notices.map(n => n.id))
        this.notices = this.notices.concat(
          (res.data.items || []).filter(n => !seen.has(n.id)))
        this.noticesTotal = res.data.total ?? this.notices.length
        this.noticesPage = nextPage
      } catch (e) { this.noticesMoreError = true }
      this.noticesLoadingMore = false
    },
    async openNotices() {
      this.exitSelect()
      this.resetDmSearch()
      this.stashDraft()
      this.emojiOpen = false
      this.activeNotices = true
      this.activeGroup = null
      this.active = null
      this.peer = null
      const ok = await this.loadNotices()
      // 点开即视为已读，但只标这次真看到的几条（ids）：标已读
      // 期间新到的不顺手标掉；请求成功才清未读，失败明说可
      // 再点一次系统通知重试，不假装已读（六走）
      if (ok && this.noticesUnread) {
        const ids = this.notices.filter(n => !n.is_read).map(n => n.id)
        if (ids.length) {
          try {
            await api.post('/notices/read', { ids })
            const idSet = new Set(ids)
            this.notices.forEach(n => { if (idSet.has(n.id)) n.is_read = true })
            this.noticesUnread = Math.max(0, this.noticesUnread - ids.length)
          } catch (e) {
            toast.error(t('系统通知标已读没成功，未读还在，可以再点一次系统通知重试'))
          }
        }
      }
    },
    async loadConvs() {
      const seq = (this._listSeq.convs = (this._listSeq.convs || 0) + 1)
      try {
        const res = await api.get('/messages/conversations')
        if (seq !== this._listSeq.convs) return
        this.convs = res.data.list || []
        this.aiInfo = res.data.ai || null
        this.markListPart('convs', true)
      } catch (e) { if (seq === this._listSeq.convs) this.markListPart('convs', false) }
    },
    // 群头像拼贴取前 4 位成员（后端群列表随行 member_preview 最多 9 位，
    // 零额外请求；旧后端没这字段时退回群图标，不逐群补拉详情）
    groupPreview(g) {
      return Array.isArray(g && g.member_preview) ? g.member_preview.slice(0, 4) : []
    },
    async loadGroups() {
      const seq = (this._listSeq.groups = (this._listSeq.groups || 0) + 1)
      try {
        const res = await api.get('/groups')
        if (seq !== this._listSeq.groups) return
        // 群列表接口已带 last_at/last_content/unread_count/member_preview：
        // 按最近消息排，不再每轮逐群拉全量历史只为拿最后一条（群多时又慢又费流量）
        this.groups = (res.data || []).slice().sort((a, b) =>
          (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) ||
          String(b.last_at || b.created_at || '').localeCompare(String(a.last_at || a.created_at || '')))
        this.markListPart('groups', true)
      } catch (e) { if (seq === this._listSeq.groups) this.markListPart('groups', false) }
    },
    // ── 群聊 ──
    async openGroup(gid, locateMsgId = null) {
      this.exitSelect()
      this.cancelVoiceRecord()
      this.stopVoicePlayback()
      this.mentionOpen = false
      this.stashDraft()
      this.emojiOpen = false
      this.activeNotices = false
      this.activeGroup = gid
      this.resetDmSearch()
      this.gSearchOpen = false; this.gSearchResults = []; this.gSearchDone = false; this.gSearchError = ''; this._gSearchSeq++
      this.active = null
      this.peer = null
      this.chatError = false
      this.gGone = ''
      this.gHasMore = false; this.gNextBefore = null; this.gEarlierError = false; this.gEarlierLoading = false
      this.gHasMoreAfter = false; this.gNextAfter = null; this.gLaterLoading = false
      this.gMsgs = []
      // 上一个群的成员/公告/群主不许串到这个群（详情拉失败时
      // 旧成员还挂着会认错人、@错人）
      this.gMembers = []; this.groupOwnerId = 0
      this.gAnnouncement = ''; this.gDetailName = ''; this.gDetailError = false
      this.chatLoading = true
      this.restoreDraft()
      await Promise.all([this.loadGMsgs(), this.loadGroupDetail(gid)])
      if (gid === this.activeGroup) this.gMsgs = this.gMsgs.concat(this.takeStashed('group', gid))
      if (locateMsgId && gid === this.activeGroup) this.locateGroupMsg(locateMsgId)
    },
    // @通知定位：不在最新页就走后端 around 窗口一次取到（旧实现往前
    // 翻页上限 2000 条，超老的 @ 定位不到）。找到滚过去高亮；消息
    // 不在/不在群/群解散/加载失败分别明说，不静默停在最新页装没事。
    // 窗口与最新页之间的缺口记游标，往下滚时逐段补齐不留断层。
    async locateGroupMsg(msgId, from = 'mention') {
      const gid = this.activeGroup
      if (this._locatingG === msgId) return true // 连点同一条不重复定位
      this._locatingG = msgId
      try { return await this._locateGroupMsg(msgId, from, gid) }
      finally { if (this._locatingG === msgId) this._locatingG = null }
    },
    async _locateGroupMsg(msgId, from, gid) {
      if (!this.gMsgs.some(m => m.id === msgId)) {
        try {
          const res = await api.get('/groups/' + gid + '/messages/around?message_id=' + msgId + '&before=25&after=25')
          if (gid !== this.activeGroup) return false // 切走了
          const win = res.data.messages || []
          const knownIds = new Set(this.gMsgs.filter(m => !m._tmp && !m._failed).map(m => m.id))
          const failed = this.gMsgs.filter(m => m._failed)
          this.gMsgs = this.mergeLatest(this.gMsgs.filter(m => !m._failed), win).concat(failed)
          // 更早游标以窗口最旧为准（窗口比最新页旧）；往下缺口记 after 游标，
          // 窗口已接上最新页（after 段里有原本已加载的）就不留缺口
          if (res.data.has_more_before) { this.gHasMore = true; this.gNextBefore = res.data.next_before }
          const bridged = win.some(m => m.id > msgId && knownIds.has(m.id))
          this.gHasMoreAfter = !!res.data.has_more_after && !bridged
          this.gNextAfter = this.gHasMoreAfter ? res.data.next_after : null
        } catch (e) {
          if (gid !== this.activeGroup) return
          const st = e.response?.status
          const err = e.response?.data?.error || ''
          const what = from === 'search' ? t('刚才搜到的那条消息') : t('@你的那条消息')
          if (st === 403) toast.warning(t('你已不在这个群里了，看不到{what}', { what }))
          else if (st === 404 && err.includes('解散')) toast.warning(t('这个群已经解散了，看不到{what}', { what }))
          else if (st === 404) toast.warning(t('没找到{what}，可能已被清掉了，下面是这个群的最新消息', { what }))
          else toast.warning(t('定位{what}时没加载出来，可以往上翻或稍后再试一次', { what }))
          return false
        }
      }
      if (gid !== this.activeGroup) return false
      if (!this.gMsgs.some(m => m.id === msgId)) {
        toast.warning(from === 'search' ? t('没找到刚才搜到的那条消息，可能已被清掉了，下面是这个群的最新消息') : t('没找到 @你的那条消息，可能已被清掉了，下面是这个群的最新消息'))
        return false
      }
      this.highlightGMsg = msgId
      clearTimeout(this._gmsgHlTimer)
      this._gmsgHlTimer = setTimeout(() => { this.highlightGMsg = null }, 5000)
      this.$nextTick(() => {
        const el = this.$refs.gBody?.querySelector(`[data-gmsg-id="${msgId}"]`)
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
      })
      return true
    },
    groupMsgSummary, highlightSegments,
    fmtSearchTime(ts) {
      const s = String(ts || '')
      return s.length >= 16 ? s.slice(0, 16) : s
    },
    openGroupSearch() {
      if (!this.activeGroup || this.gGone) return
      this.gSearchOpen = true
      this.$nextTick(() => this.$refs.gSearchInput?.focus())
    },
    closeGroupSearch() { this.gSearchOpen = false; this._gSearchSeq++; this.gSearchLoading = false },
    // 搜索框键盘：中文输入法选词的回车不算搜索（此前 keyup.enter
    // 在选词时就把半个词搜了）；Esc 关搜索页回会话
    onSearchKey(e, scope) {
      if (e.isComposing || e.keyCode === 229) return
      if (e.key === 'Escape') {
        e.preventDefault()
        if (scope === 'group') this.closeGroupSearch(); else this.closeDmSearch()
      } else if (e.key === 'Enter') {
        e.preventDefault()
        if (scope === 'group') this.runGroupSearch(); else this.runDmSearch()
      }
    },
    // 改了词旧结果立刻撤下：不然旧词的结果挂着像新词搜到的
    onSearchInput(scope) {
      if (scope === 'group') {
        this.gSearchError = ''
        if (this.gSearchDone && this.gSearchQ.trim() !== this.gSearchDoneQ) {
          this.gSearchResults = []; this.gSearchTotal = 0; this.gSearchDone = false
        }
      } else {
        this.dmSearchError = ''
        if (this.dmSearchDone && this.dmSearchQ.trim() !== this.dmSearchDoneQ) {
          this.dmSearchResults = []; this.dmSearchTotal = 0; this.dmSearchDone = false
        }
      }
    },
    async runGroupSearch() {
      const gid = this.activeGroup
      if (!gid || this.gSearchLoading) return
      const kwErr = searchKeywordError(this.gSearchQ)
      if (kwErr) { this.gSearchError = kwErr; this.gSearchDone = false; return }
      const q = this.gSearchQ.trim()
      const seq = ++this._gSearchSeq
      this.gSearchLoading = true; this.gSearchError = ''
      try {
        const res = await api.get('/groups/' + gid + '/messages/search?q=' + encodeURIComponent(q) + '&limit=50')
        if (seq !== this._gSearchSeq || gid !== this.activeGroup) return
        this.gSearchResults = res.data.messages || []
        this.gSearchTotal = Number(res.data.total ?? this.gSearchResults.length)
        this.gSearchDoneQ = q; this.gSearchDone = true
      } catch (e) {
        if (seq !== this._gSearchSeq || gid !== this.activeGroup) return
        const st = e.response?.status
        this.gSearchResults = []; this.gSearchDone = false
        this.gSearchError = st === 403 ? t('你已不在这个群里了，搜不到这个群的记录')
          : (e.response?.data?.error || t('没搜成，可能是网络不通，可以重试'))
      } finally {
        if (seq === this._gSearchSeq) this.gSearchLoading = false
      }
    },
    async pickGroupSearchResult(m) {
      this.gSearchOpen = false
      const ok = await this.locateGroupMsg(m.id, 'search')
      // 定位失败别把人晾在最新页：回搜索页，结果还在可换一条
      if (!ok && this.activeGroup) this.gSearchOpen = true
    },
    // ── 单聊搜聊天记录（与群搜索同口径：整页、摘要、高亮、定位）──
    resetDmSearch() {
      this._dmSearchSeq++
      this.dmSearchOpen = false; this.dmSearchQ = ''; this.dmSearchDoneQ = ''
      this.dmSearchResults = []; this.dmSearchTotal = 0
      this.dmSearchLoading = false; this.dmSearchError = ''; this.dmSearchDone = false
      this.highlightDmMsg = null
    },
    openDmSearch() {
      if (!this.active || !this.peer) return
      this.dmSearchOpen = true
      this.$nextTick(() => this.$refs.dmSearchInput?.focus())
    },
    closeDmSearch() { this.dmSearchOpen = false; this._dmSearchSeq++; this.dmSearchLoading = false },
    async runDmSearch() {
      const pid = this.active
      if (!pid || this.dmSearchLoading) return
      const kwErr = searchKeywordError(this.dmSearchQ)
      if (kwErr) { this.dmSearchError = kwErr; this.dmSearchDone = false; return }
      const q = this.dmSearchQ.trim()
      const seq = ++this._dmSearchSeq
      this.dmSearchLoading = true; this.dmSearchError = ''
      try {
        const res = await api.get('/messages/search?with=' + pid + '&q=' + encodeURIComponent(q) + '&limit=50')
        if (seq !== this._dmSearchSeq || pid !== this.active) return
        this.dmSearchResults = res.data.messages || []
        this.dmSearchTotal = Number(res.data.total ?? this.dmSearchResults.length)
        this.dmSearchDoneQ = q; this.dmSearchDone = true
      } catch (e) {
        if (seq !== this._dmSearchSeq || pid !== this.active) return
        this.dmSearchResults = []; this.dmSearchDone = false
        this.dmSearchError = e.response?.data?.error || t('没搜成，可能是网络不通，可以重试')
      } finally {
        if (seq === this._dmSearchSeq) this.dmSearchLoading = false
      }
    },
    async pickDmSearchResult(m) {
      this.dmSearchOpen = false
      const ok = await this.locateDmMsg(m.id)
      if (!ok && this.active) this.dmSearchOpen = true
    },
    // 点搜索结果定位：不在已加载里就走后端 around 窗口一次取到，
    // 缺口记游标往下滚补齐；找不到/失败明说，不静默停在最新页。
    async locateDmMsg(msgId) {
      const pid = this.active
      if (this._locatingDm === msgId) return true
      this._locatingDm = msgId
      try { return await this._locateDmMsg(msgId, pid) }
      finally { if (this._locatingDm === msgId) this._locatingDm = null }
    },
    async _locateDmMsg(msgId, pid) {
      if (!this.msgs.some(m => m.id === msgId)) {
        try {
          const res = await api.get('/messages/around?with=' + pid + '&message_id=' + msgId + '&before=25&after=25')
          if (pid !== this.active) return false
          const win = res.data.messages || []
          const knownIds = new Set(this.msgs.filter(m => !m._tmp && !m._failed && !m._local).map(m => m.id))
          const failed = this.msgs.filter(m => m._failed)
          const local = this.msgs.filter(m => m._local)
          this.msgs = this.mergeLatest(this.msgs.filter(m => !m._failed && !m._local), win).concat(failed, local)
          if (res.data.has_more_before) { this.hasMore = true; this.nextBefore = res.data.next_before }
          const bridged = win.some(m => m.id > msgId && knownIds.has(m.id))
          this.dmHasMoreAfter = !!res.data.has_more_after && !bridged
          this.dmNextAfter = this.dmHasMoreAfter ? res.data.next_after : null
        } catch (e) {
          if (pid !== this.active) return false
          if (e.response?.status === 404) toast.warning(t('没找到刚才搜到的那条消息，可能已被清掉了，下面是这段对话的最新消息'))
          else toast.warning(t('定位刚才搜到的那条消息时没加载出来，可以往上翻或稍后再试一次'))
          return false
        }
      }
      if (pid !== this.active) return false
      if (!this.msgs.some(m => m.id === msgId)) {
        toast.warning(t('没找到刚才搜到的那条消息，可能已被清掉了，下面是这段对话的最新消息'))
        return false
      }
      this.highlightDmMsg = msgId
      clearTimeout(this._dmsgHlTimer)
      this._dmsgHlTimer = setTimeout(() => { this.highlightDmMsg = null }, 5000)
      this.$nextTick(() => {
        const el = this.$refs.chatBody?.querySelector(`[data-dmsg-id="${msgId}"]`)
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
      })
      return true
    },
    async loadLaterDm() {
      if (!this.active || !this.dmHasMoreAfter || !this.dmNextAfter || this.dmLaterLoading) return
      const pid = this.active
      const cursor = this.dmNextAfter
      this.dmLaterLoading = true
      try {
        const res = await api.get('/messages/around?with=' + pid + '&message_id=' + cursor + '&before=0&after=50')
        if (pid !== this.active) return
        const chunk = res.data.messages || []
        const knownIds = new Set(this.msgs.filter(m => !m._tmp && !m._failed && !m._local).map(m => m.id))
        const bridged = chunk.some(m => m.id > cursor && knownIds.has(m.id))
        const failed = this.msgs.filter(m => m._failed)
        const local = this.msgs.filter(m => m._local)
        this.msgs = this.mergeLatest(this.msgs.filter(m => !m._failed && !m._local), chunk).concat(failed, local)
        this.dmHasMoreAfter = !!res.data.has_more_after && !bridged
        this.dmNextAfter = this.dmHasMoreAfter ? res.data.next_after : null
      } catch (e) {
        // 补缺口失败不打扰：缺口还在，下次滚到底再试
      } finally {
        if (pid === this.active) this.dmLaterLoading = false
      }
    },
    // 定位窗口与最新页之间的缺口：往下滚到底附近逐段补（around
    // before=0&after=50 从游标往后取），补到与已加载重叠即接通。
    async loadLaterGroup() {
      if (!this.activeGroup || !this.gHasMoreAfter || !this.gNextAfter || this.gLaterLoading) return
      const gid = this.activeGroup
      const cursor = this.gNextAfter
      this.gLaterLoading = true
      try {
        const res = await api.get('/groups/' + gid + '/messages/around?message_id=' + cursor + '&before=0&after=50')
        if (gid !== this.activeGroup) return
        const chunk = res.data.messages || []
        const knownIds = new Set(this.gMsgs.filter(m => !m._tmp && !m._failed).map(m => m.id))
        const bridged = chunk.some(m => m.id > cursor && knownIds.has(m.id))
        const failed = this.gMsgs.filter(m => m._failed)
        this.gMsgs = this.mergeLatest(this.gMsgs.filter(m => !m._failed), chunk).concat(failed)
        this.gHasMoreAfter = !!res.data.has_more_after && !bridged
        this.gNextAfter = this.gHasMoreAfter ? res.data.next_after : null
      } catch (e) {
        // 补缺口失败不打扰：缺口还在，下次滚到底再试
      } finally {
        if (gid === this.activeGroup) this.gLaterLoading = false
      }
    },
    // 未读徽标在消息真拉到（后端已标已读）后才清，拉失败不清
    clearGroupUnread(gid) {
      const g = this.groups.find(x => x.id === gid)
      if (g) g.unread_count = 0
    },
    filterFriends(list) {
      const q = this.normSearch(this.groupPickQuery.trim())
      if (!q) return list
      // 认好友备注（后端 /friends 带 remark，此前只搜昵称/用户名，
      // 备注了「同桌」建群时搜同桌搜不到人）
      return list.filter(f => this.normSearch(
        (f.remark || '') + ' ' + (f.nickname || '') + ' ' + (f.username || '')).includes(q))
    },
    // 最新页合并进已加载列表：同 id 以最新页为准（已读数等），更早的保留在前
    mergeLatest(oldList, latest) {
      const byId = new Map()
      for (const m of oldList) if (!m._tmp && !m._failed) byId.set(m.id, m)
      for (const m of latest) byId.set(m.id, m)
      return [...byId.values()].sort((a, b) => a.id - b.id)
    },
    // 上滑到顶自动加载更早（按钮是兜底入口）；群聊定位缺口往下滚补齐
    onChatScroll(scope, e) {
      const el = e.target
      if (scope === 'direct' && this.dmHasMoreAfter && this.dmNextAfter) {
        const tail = el.querySelector(`[data-dmsg-id="${this.dmNextAfter}"]`)
        if (tail && tail.offsetTop - el.scrollTop < el.clientHeight + 240) this.loadLaterDm()
      }
      if (scope === 'group' && this.gHasMoreAfter && this.gNextAfter) {
        // 滚到定位窗口末尾附近就补缺口，别等撞上断层跳到最新页
        const tail = el.querySelector(`[data-gmsg-id="${this.gNextAfter}"]`)
        if (tail && tail.offsetTop - el.scrollTop < el.clientHeight + 240) this.loadLaterGroup()
      }
      if (el.scrollTop > 60) return
      this.loadEarlier(scope)
    },
    async loadEarlier(scope) {
      const isGroup = scope === 'group'
      const hasMore = isGroup ? this.gHasMore : this.hasMore
      const before = isGroup ? this.gNextBefore : this.nextBefore
      const loading = isGroup ? this.gEarlierLoading : this.earlierLoading
      if (!hasMore || !before || loading) return
      const el = isGroup ? this.$refs.gBody : this.$refs.chatBody
      const prevHeight = el ? el.scrollHeight : 0
      const prevTop = el ? el.scrollTop : 0
      if (isGroup) { this.gEarlierLoading = true; this.gEarlierError = false }
      else { this.earlierLoading = true; this.earlierError = false }
      const gid = this.activeGroup
      const pid = this.active
      try {
        const url = isGroup
          ? '/groups/' + gid + '/messages?limit=50&before=' + before
          : '/messages?with=' + pid + '&limit=50&before=' + before
        const res = await api.get(url)
        if (isGroup ? gid !== this.activeGroup : pid !== this.active) return
        const older = res.data.messages || []
        if (isGroup) {
          const failed = this.gMsgs.filter(m => m._failed)
          this.gMsgs = this.mergeLatest(this.gMsgs.filter(m => !m._failed), older).concat(failed)
          this.gHasMore = !!res.data.has_more; this.gNextBefore = res.data.next_before || null
        } else {
          const failed = this.msgs.filter(m => m._failed)
          const local = this.msgs.filter(m => m._local)
          this.msgs = this.mergeLatest(this.msgs.filter(m => !m._failed && !m._local), older).concat(failed, local)
          this.hasMore = !!res.data.has_more; this.nextBefore = res.data.next_before || null
        }
        // 前插后按高度差补偿，眼睛盯着的那条不跳走
        this.$nextTick(() => { if (el) el.scrollTop = prevTop + (el.scrollHeight - prevHeight) })
      } catch (e) {
        if (isGroup ? gid === this.activeGroup : pid === this.active) {
          if (isGroup) this.gEarlierError = true; else this.earlierError = true
        }
      } finally {
        if (isGroup) this.gEarlierLoading = false; else this.earlierLoading = false
      }
    },
    async loadGMsgs() {
      if (!this.activeGroup) return
      const gid = this.activeGroup
      const seq = ++this.gLoadSeq
      const stick = this.nearBottom(this.$refs.gBody)
      try {
        const gSince = this.recalledSince['g:' + gid]
        const res = await api.get('/groups/' + gid + '/messages?limit=50'
          + (gSince ? '&recalled_since=' + encodeURIComponent(gSince) : ''))
        if (gid !== this.activeGroup || seq !== this.gLoadSeq) return // 切走了，旧响应不覆盖
        const failed = this.gMsgs.filter(m => m._failed && m._retry && m._retry.to === gid)
        const latest = res.data.messages || res.data || []
        // 已翻出的更早消息保留：最新页与旧列表按 id 合并去重，轮询不冲掉历史
        const merged = this.mergeLatest(this.gMsgs, latest)
        // 已翻旧消息被撤回：增量原地变占位，不重排不跳位
        applyRecalled(merged, res.data.recalled)
        if (this.voicePlayingId) {
          const cur = merged.find(x => x.id === this.voicePlayingId)
          if (cur && cur.kind === 'recalled') this.stopVoiceIf(cur.id)
        }
        if (res.data.server_time) {
          this.recalledSince['g:' + gid] = res.data.server_time
          this.noteServerTime(res.data.server_time)
        }
        if (!this.gMsgs.some(m => !m._tmp && !m._failed)) {
          this.gHasMore = !!res.data.has_more; this.gNextBefore = res.data.next_before || null
        }
        this.gMsgs = merged.concat(failed)
        this.gMemberCount = res.data.member_count || this.gMembers.length || 0
        this.gTyping = res.data.typing || []
        this.clearGroupUnread(gid)
        this.chatError = false
        this.chatLoading = false
        if (stick) this.$nextTick(() => { const el = this.$refs.gBody; if (el) el.scrollTop = el.scrollHeight })
      } catch (e) {
        if (gid === this.activeGroup && seq === this.gLoadSeq) {
          this.chatLoading = false
          // 点 @ 通知进来群已解散/被移出：明说，不误报没加载出来，
          // 也不再每 6 秒轮询一个进不去的群
          if (e.response?.status === 404) this.gGone = t('这个群已经解散了')
          else if (e.response?.status === 403) this.gGone = t('你已不在这个群里了')
          else this.chatError = true
        }
      }
    },
    async loadGroupDetail(gid) {
      try {
        const res = await api.get('/groups/' + gid)
        if (gid !== this.activeGroup) return
        this.gMembers = res.data.members || []
        this.groupOwnerId = (res.data.group && res.data.group.owner_id) || 0
        this.gAnnouncement = (res.data.group && res.data.group.announcement) || ''
        this.gDetailName = (res.data.group && res.data.group.name) || ''
        this.gDetailError = false
      } catch (e) {
        // 旧群的失败不许串到已切过去的群头上装成员没加载出来
        if (gid === this.activeGroup) this.gDetailError = true
      }
    },
    async sendGroup() {
      const text = this.draft.trim()
      if (!text || this.sending) return
      // 超长先明说、草稿留输入框（此前清空输入留一个永远
      // 重发不出去的失败气泡，后端上限 2000 字）
      if (text.length > 2000) {
        toast.warning(t('一次最多发 2000 字，这条有 {n} 字，请分开发', { n: text.length }))
        return
      }
      this.sending = true
      this.draft = ''
      this.drafts[this.draftKey()] = ''
      this.$nextTick(() => this.autoGrow())
      const gid = this.activeGroup
      const now = new Date().toISOString().slice(0, 19).replace('T', ' ')
      const tmp = { id: this.tmpId(), _tmp: true, sender_id: this.meId, content: text, created_at: now,
        _retry: { scope: 'group', to: gid, content: text, clientMsgId: newClientMsgId() } }
      this.gMsgs.push(tmp)
      this.$nextTick(() => { const el = this.$refs.gBody; if (el) el.scrollTop = el.scrollHeight })
      try {
        await api.post('/groups/' + gid + '/messages', { content: text, client_msg_id: tmp._retry.clientMsgId })
      } catch (e) {
        tmp._failed = true
        if (this.activeGroup !== gid) this.stashFailed('group', gid, tmp)
        toast.error((e.response?.data?.error || t('发送失败')) + t('，消息还在下面，可以点重发'))
        this.sending = false
        return
      }
      this.gMsgs = this.gMsgs.filter(m => m !== tmp)
      await this.loadGMsgs()
      this.loadGroups()
      this.sending = false
    },
    // 发送失败重发：原气泡原地重试，防连点；成功才换成真消息
    async retrySend(m) {
      if (!m._retry || m._retrying) return
      if (this._failedStash) {
        for (const k of Object.keys(this._failedStash)) {
          this._failedStash[k] = this._failedStash[k].filter(x => x !== m)
        }
      }
      m._retrying = true
      const r = m._retry
      if (!r.clientMsgId) r.clientMsgId = newClientMsgId()
      try {
        if (r.kind === 'voice' && !r.attachment) {
          // 上传那步就失败了：拿原录音重新上传再发，不用重录
          r.attachment = await this.uploadVoice(r.blob, r.duration)
        }
        if (r.kind === 'file' && !r.attachment) {
          const fd = new FormData()
          fd.append('file', r.file)
          const up = await api.post('/messages/upload', fd)
          if (!up.data || !up.data.url) throw new Error(t('上传失败'))
          r.attachment = up.data
        }
        if (r.kind === 'image' && !r.content) {
          const fd = new FormData()
          fd.append('file', r.file)
          const up = await api.post('/upload/image', fd)
          if (!up.data || !up.data.url) throw new Error(t('上传失败'))
          r.content = up.data.url
        }
        if (r.scope === 'group') {
          await api.post('/groups/' + r.to + '/messages', (r.kind === 'file' || r.kind === 'voice') ? { kind: r.kind, attachment: r.attachment, client_msg_id: r.clientMsgId } : { content: r.content, client_msg_id: r.clientMsgId })
          this.gMsgs = this.gMsgs.filter(x => x !== m)
          if (this.activeGroup === r.to) await this.loadGMsgs()
          this.loadGroups()
        } else {
          await api.post('/messages', (r.kind === 'file' || r.kind === 'voice')
            ? { to_user_id: r.to, kind: r.kind, attachment: r.attachment, client_msg_id: r.clientMsgId }
            : { to_user_id: r.to, content: r.content, client_msg_id: r.clientMsgId })
          this.msgs = this.msgs.filter(x => x !== m)
          if (this.active === r.to) await this.loadMsgs()
          this.loadConvs()
        }
      } catch (e) {
        // 重发期间切走了：气泡不在眼前列表里，放回暂存，
        // 回原会话还能找到它重发（六走；此前摘了暂存不再放回）
        const inView = r.scope === 'group'
          ? this.activeGroup === r.to : this.active === r.to
        if (!inView) this.stashFailed(r.scope, r.to, m)
        toast.error((e.response?.data?.error || t('还是没发出去')) + t('，可以再点重发'))
      }
      m._retrying = false
    },
    // ── 建群（整页） ──
    async loadGroupFriends() {
      this.groupFriendsLoading = true
      this.groupFriendsError = false
      try {
        const res = await api.get('/friends')
        this.groupFriends = (res.data.list || []).filter(f => f.status === 'accepted')
      } catch (e) { this.groupFriendsError = true /* 拉不到明说，不装还没有好友 */ }
      this.groupFriendsLoading = false
    },
    openGroupCreate() {
      this.groupName = ''
      this.groupPick = []
      this.groupPickQuery = ''
      this.groupPage = 'create'
      this.loadGroupFriends()
    },
    closeGroupPage() { this.groupPage = null },
    togglePick(id) {
      const i = this.groupPick.indexOf(id)
      if (i >= 0) this.groupPick.splice(i, 1)
      else this.groupPick.push(id)
    },
    async createGroup() {
      if (this.gBusy || !this.groupName.trim() || !this.groupPick.length) return
      const name = this.groupName.trim()
      const pick = this.groupPick.slice()
      this.gBusy = true
      try {
        const res = await api.post('/groups', { name, member_ids: pick })
        this.groupPage = null
        await this.loadGroups()
        toast.success(t('群聊已创建'))
        if (res.data.id) this.openGroup(res.data.id)
      } catch (e) { toast.error((e.response?.data?.error || t('创建失败')) + t('，选的人还在，可以改完再试')) }
      this.gBusy = false
    },
    // ── 私聊 ──
    async openConv(pid) {
      this.exitSelect()
      this.cancelVoiceRecord()
      this.stopVoicePlayback()
      this.mentionOpen = false
      this.stashDraft()
      this.emojiOpen = false
      this.activeNotices = false
      this.resetDmSearch()
      this.dmHasMoreAfter = false; this.dmNextAfter = null; this.dmLaterLoading = false
      this.active = pid
      this.activeGroup = null
      this.chatError = false
      this.hasMore = false; this.nextBefore = null; this.earlierError = false; this.earlierLoading = false
      this.msgs = []
      this.peer = null
      this.chatLoading = true
      this.restoreDraft()
      await this.loadMsgs()
      if (pid === this.active) this.msgs = this.msgs.concat(this.takeStashed('direct', pid))
    },
    // 移动端 QQ 式：从聊天返回会话列表
    backToList() {
      this.exitSelect()
      this.cancelVoiceRecord()
      this.stopVoicePlayback()
      this.mentionOpen = false
      this.stashDraft()
      this.emojiOpen = false
      this.activeNotices = false
      this.resetDmSearch()
      this.active = null
      this.activeGroup = null
      this.peer = null
    },
    // ── 批次 12 任务 13：把当前 AI 对话导出成 .md 文件下载 ──
    exportAiChat() {
      if (!this.msgs.length) return
      const aiName = (this.peer && (this.peer.nickname || this.peer.username)) || t('AI 助手')
      const now = new Date()
      const ds = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0')
      const lines = ['# ' + t('知屿AI对话'), '', t('导出时间：') + ds + ' ' + String(now.getHours()).padStart(2, '0') + ':' + String(now.getMinutes()).padStart(2, '0'), '']
      for (const m of this.msgs) {
        const who = m.mine ? t('我') : aiName
        const ts = String(m.created_at || '').slice(0, 16)
        let c = m.content || ''
        // 本地图片回合的 dataURL 绝不原样进导出文件（几 MB 的 base64），只留一个 [图片] 占位
        if (typeof c === 'string' && c.startsWith('data:image/')) c = t('[图片]')
        else if (this.isImageMsg(c)) c = t('[图片]') + '(' + c.trim() + ')'
        else if (m.kind === 'file') c = t('[文件：{name}]', { name: (m.attachment && m.attachment.name) || c })
        else if (m.kind === 'voice') c = t('[语音] {n}秒', { n: (m.attachment && m.attachment.duration) || '' })
        lines.push('## ' + who + (ts ? ' ' + ts : ''), '', c, '')
      }
      const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = t('知屿AI对话') + '-' + ds + '.md'
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      toast.success(t('对话已导出为 Markdown'))
    },
    clearChat() {
      this.clearOpen = true
    },
    async doClear() {
      if (this.gBusy) return
      const pid = this.active
      this.gBusy = true
      try {
        await api.post('/messages/clear', { to_user_id: pid })
        // 等待期间切了会话：只清目标会话，别把眼前新会话的
        // 消息列表也抹掉（六走）
        if (this.active !== pid) { this.loadConvs(); this.gBusy = false; return }
        this.msgs = []
        this.aiLocalMsgs = [] // AI 会话图片回合只活在内存里，清空时一并清掉
        // 分页游标一并重置，免得「加载更早」把已清的又拉回来；
        // 会话列表刷新，预览不再留着已清掉的最后一条
        this.hasMore = false; this.nextBefore = null
        this.dmHasMoreAfter = false; this.dmNextAfter = null
        this.clearOpen = false
        this.loadConvs()
        toast.success(t('聊天记录已清空'))
      } catch (e) { toast.error(e.response?.data?.error || t('清空失败')) }
      this.gBusy = false
    },
    async loadMsgs() {
      if (!this.active) return
      const pid = this.active
      const seq = ++this.loadSeq
      const stick = this.nearBottom(this.$refs.chatBody)
      try {
        const since = this.recalledSince['d:' + pid]
        const res = await api.get('/messages?with=' + pid + '&limit=50'
          + (since ? '&recalled_since=' + encodeURIComponent(since) : ''))
        if (pid !== this.active || seq !== this.loadSeq) return // 切走了，旧响应不覆盖
        this.peer = res.data.peer
        const failed = this.msgs.filter(m => m._failed && m._retry && m._retry.to === pid)
        const latest = res.data.messages || []
        const hadReal = this.msgs.some(m => !m._tmp && !m._failed && !m._local)
        const mergedMsgs = this.mergeLatest(this.msgs.filter(m => !m._local), latest)
        applyRecalled(mergedMsgs, res.data.recalled)
        if (this.voicePlayingId) {
          const cur = mergedMsgs.find(x => x.id === this.voicePlayingId)
          if (cur && cur.kind === 'recalled') this.stopVoiceIf(cur.id)
        }
        if (res.data.server_time) {
          this.recalledSince['d:' + pid] = res.data.server_time
          this.noteServerTime(res.data.server_time)
        }
        this.msgs = mergedMsgs.concat(failed)
        if (!hadReal) {
          this.hasMore = !!res.data.has_more; this.nextBefore = res.data.next_before || null
        }
        // AI 会话的图片回合只活在内存里：每次重载后把本地回合拼回末尾（刷新页面后消失，见 sendAiImageTurn）
        if (this.isAiPeer && this.aiLocalMsgs.length) this.msgs = this.msgs.concat(this.aiLocalMsgs)
        this.peerTyping = !!res.data.typing
        this.peerOnline = !!res.data.peer_online
        this.chatError = false
        this.chatLoading = false
        const conv = this.convs.find(c => (c.peer.public_id || c.peer.id) === pid)
        if (conv) conv.unread = 0
        if (stick) this.$nextTick(() => {
          const el = this.$refs.chatBody
          if (el) el.scrollTop = el.scrollHeight
        })
      } catch (e) {
        if (pid === this.active && seq === this.loadSeq) { this.chatError = true; this.chatLoading = false }
      }
    },
    async send() {
      if (this.activeGroup) return this.sendGroup()
      // AI 会话有待发图片 → 走图片回合（/api/ai/chat），不走 POST /messages（见 sendAiImageTurn）
      if (this.isAiPeer && this.aiPendingImages.length) return this.sendAiImageTurn()
      const text = this.draft.trim()
      if (!text || this.sending) return
      if (text.length > 2000) {
        toast.warning(t('一次最多发 2000 字，这条有 {n} 字，请分开发', { n: text.length }))
        return
      }
      this.sending = true
      this.draft = ''
      this.drafts[this.draftKey()] = ''
      this.$nextTick(() => this.autoGrow())
      const pid = this.active
      const now = new Date().toISOString().slice(0, 19).replace('T', ' ')
      const tmp = { id: this.tmpId(), _tmp: true, mine: true, content: text, created_at: now,
        _retry: { scope: 'direct', to: pid, content: text, clientMsgId: newClientMsgId() } }
      this.msgs.push(tmp)
      this.$nextTick(() => { const el = this.$refs.chatBody; if (el) el.scrollTop = el.scrollHeight })
      try {
        await api.post('/messages', { to_user_id: pid, content: text, client_msg_id: tmp._retry.clientMsgId })
      } catch (e) {
        tmp._failed = true
        if (this.active !== pid) this.stashFailed('direct', pid, tmp)
        toast.error((e.response?.data?.error || t('发送失败')) + t('，消息还在下面，可以点重发'))
        this.sending = false
        return
      }
      this.msgs = this.msgs.filter(m => m !== tmp)
      await this.loadMsgs()
      this.loadConvs()
      this.sending = false
    },
    // ── AI 会话图片回合（批次12-任务5） ──
    // 为什么不走 POST /messages：后端 _ai_reply(user_id, content) 只收纯文本、调的也是纯文本模型，
    // 且任何 POST /messages 发给 AI 都会立刻触发一次不看图的自动回复——把图硬塞进去只会多一条答非所问的
    // 回复，还白扣一次额度。所以图片回合改走 /api/ai/chat（与悬浮球面板同一路，非流式，一次拿全回答），
    // 问答只显示在当前会话里（aiLocalMsgs，内存态，刷新页面后消失）；普通文字消息仍走原链路不动。
    // 后端约定：JSON 的 image（1 张）/ images（多张）字段传 base64 dataURL，最多 3 张，单张上限 8MB 字符。
    isLocalImage(c) {
      return typeof c === 'string' && c.startsWith('data:image/')
    },
    removeAiPendingImage(i) {
      this.aiPendingImages.splice(i, 1)
    },
    readAiImageAsDataURL(file) {
      return new Promise((resolve, reject) => {
        const r = new FileReader()
        r.onload = () => resolve(r.result)
        r.onerror = () => reject(new Error(t('读取图片失败')))
        r.readAsDataURL(file)
      })
    },
    async addAiPendingImages(files) {
      for (const file of files) {
        if (this.aiPendingImages.length >= 3) { toast.warning(t('一次最多发 3 张图片')); break }
        if (!file.type.startsWith('image/')) { toast.error(t('请选择图片文件')); continue }
        try {
          const dataUrl = await this.readAiImageAsDataURL(file)
          if (typeof dataUrl !== 'string' || dataUrl.length > 8 * 1024 * 1024) {
            toast.error(t('图片「{name}」太大了（单张上限约 6MB），请压缩后重试', { name: file.name }))
            continue
          }
          this.aiPendingImages.push({ dataUrl, name: file.name })
        } catch (e) { toast.error(t('读取图片失败：{name}', { name: file.name })) }
      }
    },
    mergeAiLocalMsgs() {
      // 去掉旧的本地回合再拼回（避免 loadMsgs/轮询重复追加）
      this.msgs = this.msgs.filter((m) => !m._local).concat(this.aiLocalMsgs)
    },
    scrollChatBottom() {
      this.$nextTick(() => { const el = this.$refs.chatBody; if (el) el.scrollTop = el.scrollHeight })
    },
    nowStr() { return new Date().toISOString().slice(0, 19).replace('T', ' ') },
    async sendAiImageTurn() {
      if (this.sending) return
      const text = this.draft.trim()
      const imgs = this.aiPendingImages.map((p) => p.dataUrl)
      const question = text || '请描述这张图片的内容'
      const now = this.nowStr()
      this.sending = true
      this.peerTyping = true
      this.draft = ''
      this.aiPendingImages = []
      // 乐观显示：文字（若有）+ 图片气泡先行，回答随后补上
      if (text) this.aiLocalMsgs.push({ id: 'local-' + Date.now() + '-t', _local: true, mine: true, content: text, created_at: now })
      imgs.forEach((u, i) => this.aiLocalMsgs.push({ id: 'local-' + Date.now() + '-img' + i, _local: true, mine: true, content: u, created_at: now }))
      this.mergeAiLocalMsgs()
      this.scrollChatBottom()
      try {
        const token = localStorage.getItem('kb_token') || ''
        const history = this.msgs
          .filter((m) => !m._local && m.content && !this.isLocalImage(m.content))
          .slice(-8)
          .map((m) => ({ role: m.mine ? 'user' : 'assistant', content: String(m.content).slice(0, 1000) }))
        const resp = await fetch('/api/ai/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
          body: JSON.stringify({
            question,
            stream: false,
            history,
            ...(imgs.length === 1 ? { image: imgs[0] } : { images: imgs }),
          }),
        })
        const data = await resp.json().catch(() => ({}))
        if (!resp.ok) {
          // 明确提示，不静默失败：503 是本地没配 DeepSeek key，402 是额度用完
          const msg = resp.status === 503
            ? t('AI 服务未配置：本地没有配置 DeepSeek key，图片识别暂不可用，请稍后再试。')
            : resp.status === 402
              ? t('AI 额度已用完，可去知屿币商城兑换额度后继续使用')
              : resp.status === 401
                ? t('请先登录后使用 AI 助手。')
                : t('AI 服务暂时不可用：{err}', { err: data.error || t('网络异常') })
          this.aiLocalMsgs.push({ id: 'local-' + Date.now() + '-err', _local: true, mine: false, content: msg, created_at: this.nowStr() })
          toast.error(msg)
        } else {
          const answer = String(data.answer || '').trim()
          this.aiLocalMsgs.push({ id: 'local-' + Date.now() + '-ans', _local: true, mine: false, content: answer || t('AI 没有返回内容，请重试。'), created_at: this.nowStr() })
        }
      } catch (e) {
        const msg = t('网络异常，图片未能发送：{err}', { err: e.message || t('请检查网络后重试') })
        this.aiLocalMsgs.push({ id: 'local-' + Date.now() + '-net', _local: true, mine: false, content: msg, created_at: this.nowStr() })
        toast.error(msg)
      }
      this.mergeAiLocalMsgs()
      this.scrollChatBottom()
      this.sending = false
      this.peerTyping = false
    },
    // ── 图片 / 表情 ──
    // 图片消息 = 内容本身就是图片 URL（/uploads/images/...），走现有 /api/upload/image
    // 上传后把 URL 当正文发出去；气泡里按 URL 渲染成图，列表预览显示「[图片]」
    isImageMsg(c) {
      // 后端回消息时给正文里的图片地址加签名（?exp=&sig=），
      // 判定要认带签名的形态，否则图片气泡显一串签名 URL 原文
      return typeof c === 'string'
        && /^\/uploads\/images\/[^\s?]+\.(png|jpe?g|gif|webp)(\?[^\s]*)?$/i.test(c.trim())
    },
    previewOf(c, kind) {
      if (!c) return ''
      if (kind === 'file') return t('[文件] {name}', { name: c })
      if (kind === 'voice') { // 后端 content 已是 [语音] X秒，占位符按界面语言显示
        const vm = /^\[语音\]\s*(\d+)秒$/.exec(String(c).trim())
        return vm ? t('[语音] {n}秒', { n: vm[1] }) : String(c).replace('[语音]', t('[语音]'))
      }
      if (kind === 'recalled') return t(c) // 撤回占位是系统文案，精确命中才译
      return this.isImageMsg(c) ? t('[图片]') : c
    },
    // 群预览显谁发的（撤回占位已含谁撤的，不再叠前缀）
    groupPreviewText(g) {
      const body = this.previewOf(g.last_content, g.last_kind)
      if (!body) return t('群聊已创建')
      if (g.last_recalled) return body
      if (g.last_sender_id && g.last_sender_id === this.meId) return t('我：') + body
      if (g.last_sender_name) return g.last_sender_name + t('：') + body
      return body
    },
    openImage(url) { openExternal(url) },
    pickImage() {
      if (this.uploading) return
      const el = this.$refs.imgInput
      if (el) el.click()
    },
    async onImagePick(e) {
      const files = [...(e.target.files || [])]
      e.target.value = ''
      if (!files.length) return
      // AI 会话：图片先进入待发送预览（可多选、最多 3 张），随文字一起走 /api/ai/chat，不立即上传发送
      if (this.isAiPeer && !this.activeGroup) { await this.addAiPendingImages(files); return }
      // 多选逐张发（此前只发第一张、其余静默丢弃）；单张失败留
      // 重发气泡（原文件还在），不挡后面的图。目标会话在选文件
      // 时锁定：上传中切到别的会话，图仍发回选图时的会话，
      // 不串进切过去的会话（隐私事故）
      const target = { scope: this.activeGroup ? 'group' : 'direct', to: this.activeGroup || this.active }
      for (const file of files) {
        if (!file.type.startsWith('image/')) { toast.error(t('「{name}」不是图片，已跳过', { name: file.name })); continue }
        if (file.size > 2 * 1024 * 1024) { toast.error(t('图片「{name}」超过 2MB，已跳过', { name: file.name })); continue }
        this.uploading = true
        try {
          const fd = new FormData()
          fd.append('file', file)
          const r = await api.post('/upload/image', fd)
          const url = r.data && r.data.url
          if (!url) throw new Error(t('上传失败'))
          await this.sendImage(url, target)
        } catch (err) {
          this.pushUploadFailed(file, 'image', target)
          toast.error((err.response?.data?.error || t('图片上传失败')) + t('，气泡还在下面，可以点重发'))
        } finally {
          this.uploading = false
        }
      }
    },
    async sendImage(url, target) {
      // 不看 this.sending：文字发送中选的图此前被静默丢弃
      const now = new Date().toISOString().slice(0, 19).replace('T', ' ')
      const isGroup = target.scope === 'group'
      const to = target.to
      if (!to) return
      const tmp = { id: this.tmpId(), _tmp: true, mine: true, sender_id: this.meId,
        content: url, created_at: now, _retry: { scope: isGroup ? 'group' : 'direct', to, content: url, clientMsgId: newClientMsgId() } }
      if (this.inTarget(target)) {
        ;(isGroup ? this.gMsgs : this.msgs).push(tmp)
        this.$nextTick(() => { const el = isGroup ? this.$refs.gBody : this.$refs.chatBody; if (el) el.scrollTop = el.scrollHeight })
      }
      try {
        if (isGroup) await api.post('/groups/' + to + '/messages', { content: url, client_msg_id: tmp._retry.clientMsgId })
        else await api.post('/messages', { to_user_id: to, content: url, client_msg_id: tmp._retry.clientMsgId })
      } catch (err) {
        tmp._failed = true
        if (!this.inTarget(target)) this.stashFailed(target.scope, to, tmp)
        toast.error((err.response?.data?.error || t('图片没发出去')) + t('，可以点气泡下面的重发'))
        return
      }
      this.gMsgs = this.gMsgs.filter(m => m !== tmp)
      this.msgs = this.msgs.filter(m => m !== tmp)
      if (this.inTarget(target)) {
        if (isGroup) await this.loadGMsgs(); else await this.loadMsgs()
      }
      if (isGroup) this.loadGroups(); else this.loadConvs()
    },
    insertEmoji(e) {
      const ta = this.$refs.chatInput
      const at = ta && ta.selectionStart != null ? ta.selectionStart : this.draft.length
      const end = ta && ta.selectionEnd != null ? ta.selectionEnd : at
      this.draft = this.draft.slice(0, at) + e + this.draft.slice(end)
      this.emojiOpen = false
      this.$nextTick(() => {
        const el = this.$refs.chatInput
        if (el) { el.focus(); el.setSelectionRange(at + e.length, at + e.length) }
        this.autoGrow()
      })
    },
    // ── typing / 文件 / 群管理（P2-28）──
    onTypeInput() {
      // 输入时发 typing 心跳，3 秒节流（后端 5 秒过期）
      const now = Date.now()
      if (now - this.lastTypingAt < 3000) return
      this.lastTypingAt = now
      if (this.activeGroup) api.post('/messages/typing', { scope: 'group', group_id: this.activeGroup }).catch(() => {})
      else if (this.active) api.post('/messages/typing', { scope: 'direct', peer_id: this.active }).catch(() => {})
    },
    isImageFile(att) {
      const name = (att && att.name) || ''
      return /\.(png|jpe?g|gif|webp)$/i.test(name)
    },
    fmtSize(n) {
      n = Number(n) || 0
      if (n < 1024) return n + ' B'
      if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB'
      return (n / 1024 / 1024).toFixed(1) + ' MB'
    },
    // 文件卡预览口径与阅读页附件一致（attachmentInfo）：图片/PDF/文本/音视频
    // 浏览器原生预览；Office（doc/docx/xls/xlsx/ppt/pptx）走后端
    // /preview/chat/<scope>/<msg_id> 转码预览（只有会话成员能看）；
    // 压缩包等明说不支持在线预览、点击直接下载。
    // 签名链接 att.url 原样使用，不拼 /uploads 前缀、不改 query。
    fileInfo(att) { return attachmentInfo(att && att.url, att && att.name) },
    isOfficeFile(att) {
      const info = this.fileInfo(att)
      return !!info && info.kind === 'document' && info.ext !== 'pdf'
    },
    filePreviewable(m) {
      const att = m && m.attachment
      const info = this.fileInfo(att)
      if (!info) return false
      // Office 要真实消息 id 调后端接口；临时消息（_tmp）还没落库，先给下载
      if (this.isOfficeFile(att)) return !m._tmp && !!m.id
      return info.previewable
    },
    fileCardHint(m) {
      return this.filePreviewable(m) ? t('点击预览') : t('不支持在线预览 · 点击下载')
    },
    closeFilePreview() {
      this._filePreviewSeq++
      this.filePreview = null
    },
    async onFileCardClick(e, m, scope) {
      const att = m && m.attachment
      if (!this.filePreviewable(m)) return // 不可预览：走原下载链接
      e.preventDefault()
      const info = this.fileInfo(att)
      if (this.isOfficeFile(att)) {
        this.officePreview = {
          path: '/preview/chat/' + scope + '/' + m.id,
          name: att.name || t('文件'), url: info.url,
        }
        return
      }
      const kind = info.kind === 'document' ? 'pdf' : info.kind
      this.filePreview = { kind, name: att.name || t('文件'), url: info.url }
      if (kind !== 'text') return
      this.filePreview = { ...this.filePreview, loading: true, text: '' }
      const seq = ++this._filePreviewSeq
      try {
        const r = await fetch(info.url)
        if (!r.ok) throw new Error('http ' + r.status)
        const buf = await r.arrayBuffer()
        // 已关掉/已点开别的文件：迟到响应不许把预览弹回来（六走）
        if (seq !== this._filePreviewSeq) return
        const slice = buf.slice(0, 256 * 1024)
        this.filePreview = {
          kind, name: att.name || t('文件'), url: info.url,
          text: new TextDecoder('utf-8', { fatal: false }).decode(slice),
          truncated: buf.byteLength > slice.byteLength,
        }
      } catch (err) {
        if (seq !== this._filePreviewSeq) return
        this.filePreview = { kind, name: att.name || t('文件'), url: info.url, error: t('文本预览加载失败，可以下载后查看') }
      }
    },
    // ── 语音消息（2026-12-28）：录音/发送/播放 ──
    fmtVoiceDuration,
    voiceBubbleWidth,
    async startVoiceRecord() {
      // 权限等待期连点/切会话（六走）：一路录音一个令牌，
      // 目标在点麦克风时锁定，切走后授权回来就取消不偷录
      if (this.voiceRecording || this.uploading || this._voiceStarting) return
      const target = { scope: this.activeGroup ? 'group' : 'direct',
        to: this.activeGroup || this.active }
      this._voiceStarting = true
      this.voiceErr = ''
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia
          || typeof MediaRecorder === 'undefined') {
        this._voiceStarting = false
        this.voiceErr = t('这个浏览器不支持录音，请换 Chrome/Edge/Safari 再试')
        return
      }
      let stream
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      } catch (e) {
        this._voiceStarting = false
        this.voiceErr = recorderErrorText(e)
        return
      }
      this._voiceStarting = false
      const nowTarget = this.activeGroup ? 'group:' + this.activeGroup
        : 'direct:' + this.active
      if (nowTarget !== target.scope + ':' + target.to) {
        stream.getTracks().forEach(tr => tr.stop())
        toast.warning(t('录音已取消，刚才切了会话'))
        return
      }
      const mime = pickRecorderMime(
        m => window.MediaRecorder && MediaRecorder.isTypeSupported(m))
      let rec
      try {
        rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
      } catch (e) {
        stream.getTracks().forEach(tr => tr.stop())
        this.voiceErr = t('这个浏览器不支持录音，请换 Chrome/Edge/Safari 再试')
        return
      }
      // 一次录音一个会话对象：完成/取消/onstop 都认这个对象，
      // 不认组件级共享字段——点「完成发送」后立刻切会话，
      // cancelVoiceRecord 不许把待发送的语音改成取消；旧录音的
      // onstop 迟到也不许掐掉新录音（2026-12-30 二走）
      const session = {
        rec, stream, chunks: [], action: '', duration: 0, timer: null,
        scope: target.scope,
        to: target.to,
        startedAt: Date.now(),
      }
      this._voiceSession = session
      rec.ondataavailable = e => {
        if (e.data && e.data.size) session.chunks.push(e.data)
      }
      rec.onstop = () => this.onVoiceStopped(session)
      rec.start()
      this.voiceRecording = true
      this.voiceSeconds = 0
      session.timer = setInterval(() => {
        if (this._voiceSession !== session) return
        this.voiceSeconds = Math.min(VOICE_MAX_SECONDS,
          Math.floor((Date.now() - session.startedAt) / 1000))
        if (this.voiceSeconds >= VOICE_MAX_SECONDS) this.finishVoiceRecord()
      }, 250)
    },
    stopVoiceTracks(session) {
      if (!session) return
      if (session.timer) { clearInterval(session.timer); session.timer = null }
      if (session.stream) {
        session.stream.getTracks().forEach(tr => tr.stop())
        session.stream = null
      }
      if (this._voiceSession === session) this.voiceRecording = false
    },
    finishVoiceRecord() {
      const session = this._voiceSession
      if (!this.voiceRecording || !session || session.action === 'send') return
      session.action = 'send'
      session.duration = Math.min(VOICE_MAX_SECONDS, Math.max(1,
        Math.round((Date.now() - session.startedAt) / 1000)))
      if (session.timer) { clearInterval(session.timer); session.timer = null }
      try { session.rec.stop() } catch (e) {
        this.stopVoiceTracks(session)
        if (this._voiceSession === session) this._voiceSession = null
        toast.error(t('语音没发出去，请重新录一条'))
      }
    },
    cancelVoiceRecord() {
      const session = this._voiceSession
      if (!session) return
      // 已点完成发送、正等 onstop 的语音不取消：切会话也要发回
      // 录音时的会话（sendVoice 认 session 锁定的目标）
      if (session.action === 'send') return
      session.action = 'cancel'
      try { session.rec.stop() } catch (e) { /* 已停 */ }
      this.stopVoiceTracks(session)
      if (this._voiceSession === session) this._voiceSession = null
    },
    onVoiceStopped(session) {
      const mime = (session.rec && session.rec.mimeType) || 'audio/webm'
      this.stopVoiceTracks(session)
      if (this._voiceSession === session) this._voiceSession = null
      if (session.action !== 'send') return
      const blob = new Blob(session.chunks, { type: mime })
      if (!blob.size) { toast.error(t('没录到声音，请重试')); return }
      if (blob.size > VOICE_MAX_BYTES) {
        toast.error(t('语音不能超过 5MB，请录短一点'))
        return
      }
      const duration = session.duration || Math.max(1, this.voiceSeconds)
      this.sendVoice(blob, duration, session.scope, session.to)
    },
    async uploadVoice(blob, duration) {
      const fd = new FormData()
      fd.append('file', blob, voiceFileName(blob.type))
      fd.append('kind', 'voice')
      fd.append('duration', String(duration))
      const r = await api.post('/messages/upload', fd)
      const att = r.data
      if (!att || !att.url) throw new Error(t('上传失败'))
      return att
    },
    async sendVoice(blob, duration, scope, to) {
      if (!to) return
      // 不看 this.sending：文字发送中录完的语音此前被静默丢弃
      this.uploading = true
      const isGroup = scope === 'group'
      const target = { scope, to }
      const now = new Date().toISOString().slice(0, 19).replace('T', ' ')
      const localUrl = URL.createObjectURL(blob)
      const tmp = { id: this.tmpId(), _tmp: true, mine: true,
        sender_id: this.meId, content: '[语音] ' + duration + '秒',
        kind: 'voice',
        attachment: { url: localUrl, name: voiceFileName(blob.type),
          size: blob.size, mime: blob.type, duration },
        created_at: now,
        _retry: { scope, to, kind: 'voice', blob, duration, clientMsgId: newClientMsgId() } }
      if (this.inTarget(target)) {
        ;(isGroup ? this.gMsgs : this.msgs).push(tmp)
        this.$nextTick(() => {
          const el = isGroup ? this.$refs.gBody : this.$refs.chatBody
          if (el) el.scrollTop = el.scrollHeight
        })
      }
      try {
        const att = await this.uploadVoice(blob, duration)
        tmp._retry.attachment = att // 发送步失败重发不用再上传
        if (isGroup) {
          await api.post('/groups/' + to + '/messages',
            { kind: 'voice', attachment: att, client_msg_id: tmp._retry.clientMsgId })
        } else {
          await api.post('/messages',
            { to_user_id: to, kind: 'voice', attachment: att, client_msg_id: tmp._retry.clientMsgId })
        }
      } catch (err) {
        tmp._failed = true
        if (!this.inTarget(target)) this.stashFailed(scope, to, tmp)
        toast.error((err.response?.data?.error || t('语音没发出去'))
          + t('，可以点气泡下面的重发'))
        this.uploading = false
        return
      }
      URL.revokeObjectURL(localUrl)
      this.gMsgs = this.gMsgs.filter(m => m !== tmp)
      this.msgs = this.msgs.filter(m => m !== tmp)
      if (this.inTarget(target)) {
        if (isGroup) await this.loadGMsgs(); else await this.loadMsgs()
      }
      if (isGroup) this.loadGroups(); else this.loadConvs()
      this.uploading = false
    },
    // 停播并清掉播放/暂停态（切会话、撤回、卸载都走这里）
    stopVoicePlayback() {
      if (this._voiceAudio) { this._voiceAudio.pause(); this._voiceAudio = null }
      this.voicePlayingId = null
      this.voicePausedId = null
    },
    stopVoiceIf(id) {
      if (id == null) return
      if (this.voicePlayingId === id || this.voicePausedId === id) {
        this.stopVoicePlayback()
        this.voiceProgress = { ...this.voiceProgress, [id]: 0 }
      }
    },
    async toggleVoicePlay(m) {
      if (!m.attachment || !m.attachment.url) return
      // 正在播：暂停并留住音频，再点从暂停处续播（此前从头播）
      if (this.voicePlayingId === m.id && this._voiceAudio) {
        this._voiceAudio.pause()
        this.voicePlayingId = null
        this.voicePausedId = m.id
        return
      }
      if (this.voicePausedId === m.id && this._voiceAudio) {
        this.voiceErrorId = null
        this.voicePlayingId = m.id
        this.voicePausedId = null
        try { await this._voiceAudio.play() } catch (e) {
          this.stopVoicePlayback()
          this.voiceErrorId = m.id
        }
        return
      }
      this.stopVoicePlayback()
      this.voiceErrorId = null
      await this.playVoice(m, true)
    },
    async playVoice(m, allowResign) {
      const audio = new Audio(m.attachment.url)
      this._voiceAudio = audio
      this.voicePlayingId = m.id
      this.voicePausedId = null
      const total = Number(m.attachment.duration) || 0
      audio.ontimeupdate = () => {
        const dur = (isFinite(audio.duration) && audio.duration > 0)
          ? audio.duration : total
        if (dur > 0) {
          this.voiceProgress = { ...this.voiceProgress,
            [m.id]: Math.min(1, audio.currentTime / dur) }
        }
      }
      audio.onended = () => {
        this.voiceProgress = { ...this.voiceProgress, [m.id]: 0 }
        if (this.voicePlayingId === m.id) this.voicePlayingId = null
        if (this.voicePausedId === m.id) this.voicePausedId = null
        if (this._voiceAudio === audio) this._voiceAudio = null
      }
      audio.onerror = () => this.onVoicePlayError(m, allowResign, audio)
      try {
        await audio.play()
      } catch (e) {
        this.onVoicePlayError(m, allowResign, audio)
      }
    },
    async onVoicePlayError(m, allowResign, audio) {
      // 连点两条语音：旧音频被暂停触发的报错不许掐掉正在播的
      // 新音频、更不许换签后又把旧的播回来叠在一起（六走）
      if (audio && this._voiceAudio !== audio) return
      if (this.voicePlayingId === m.id) this.voicePlayingId = null
      if (this.voicePausedId === m.id) this.voicePausedId = null
      if (this._voiceAudio === audio) this._voiceAudio = null
      // 签名过期是最常见原因：换一次新签自动重试，还不行才明说
      if (allowResign && m.attachment && m.attachment.url
          && !m.attachment.url.startsWith('blob:')) {
        try {
          const bare = m.attachment.url.split('?')[0]
          const r = await api.post('/uploads/sign', { urls: [bare] })
          const signed = r.data && r.data.signed && r.data.signed[bare]
          if (signed) {
            m.attachment = { ...m.attachment, url: signed }
            await this.playVoice(m, false)
            return
          }
        } catch (e) { /* 落到失败态 */ }
      }
      this.voiceErrorId = m.id
    },
    pickFile() {
      if (this.uploading) return
      const el = this.$refs.fileInput
      if (el) el.click()
    },
    async onFilePick(e) {
      const files = [...(e.target.files || [])]
      e.target.value = ''
      if (!files.length) return
      // 多选逐个发（此前只发第一个、其余静默丢弃，与图片多选同口径）；
      // 单个失败留重发气泡不挡后面的，超限的点名跳过。目标会话
      // 选文件时锁定，上传中切会话不串发（与图片同口径）
      const target = { scope: this.activeGroup ? 'group' : 'direct', to: this.activeGroup || this.active }
      for (const file of files) {
        if (file.size > 20 * 1024 * 1024) { toast.error(t('文件「{name}」超过 20MB，已跳过', { name: file.name })); continue }
        this.uploading = true
        try {
          const fd = new FormData()
          fd.append('file', file)
          const r = await api.post('/messages/upload', fd)
          const att = r.data
          if (!att || !att.url) throw new Error(t('上传失败'))
          await this.sendFile(att, target)
        } catch (err) {
          this.pushUploadFailed(file, 'file', target)
          toast.error((err.response?.data?.error || t('文件上传失败')) + t('，气泡还在下面，可以点重发'))
        } finally {
          this.uploading = false
        }
      }
    },
    // 上传步就失败：留一个失败气泡带原文件，点重发从上传重来
    // （与文字/语音失败同一口径，不假装发了、不用重新选文件）
    pushUploadFailed(file, kind, target) {
      const isGroup = target.scope === 'group'
      const to = target.to
      if (!to) return
      const tmp = { id: this.tmpId(),
        _tmp: true, _failed: true, mine: true, sender_id: this.meId,
        content: file.name, created_at: this.nowStr(),
        _retry: { scope: target.scope, to, kind, file, clientMsgId: newClientMsgId() } }
      if (this.inTarget(target)) (isGroup ? this.gMsgs : this.msgs).push(tmp)
      else this.stashFailed(target.scope, to, tmp)
    },
    async sendFile(att, target) {
      const now = new Date().toISOString().slice(0, 19).replace('T', ' ')
      const isGroup = target.scope === 'group'
      const to = target.to
      if (!to) return
      const tmp = { id: this.tmpId(), _tmp: true, mine: true, sender_id: this.meId,
        content: att.name, kind: 'file', attachment: att, created_at: now,
        _retry: { scope: target.scope, to, kind: 'file', attachment: att, clientMsgId: newClientMsgId() } }
      if (this.inTarget(target)) {
        ;(isGroup ? this.gMsgs : this.msgs).push(tmp)
        this.$nextTick(() => { const el = isGroup ? this.$refs.gBody : this.$refs.chatBody; if (el) el.scrollTop = el.scrollHeight })
      }
      try {
        if (isGroup) await api.post('/groups/' + to + '/messages', { kind: 'file', attachment: att, client_msg_id: tmp._retry.clientMsgId })
        else await api.post('/messages', { to_user_id: to, kind: 'file', attachment: att, client_msg_id: tmp._retry.clientMsgId })
      } catch (err) {
        tmp._failed = true
        if (!this.inTarget(target)) this.stashFailed(target.scope, to, tmp)
        toast.error((err.response?.data?.error || t('文件没发出去')) + t('，可以点气泡下面的重发'))
        return
      }
      this.gMsgs = this.gMsgs.filter(m => m !== tmp)
      this.msgs = this.msgs.filter(m => m !== tmp)
      if (this.inTarget(target)) {
        if (isGroup) await this.loadGMsgs(); else await this.loadMsgs()
      }
      if (isGroup) this.loadGroups(); else this.loadConvs()
    },
    // ── 群管理（整页） ──
    async openGroupSettings() {
      const gid = this.activeGroup
      this.gNewName = this.gName
      this.gAddPick = []
      this.groupPickQuery = ''
      this.gMemberQuery = ''
      this.groupPage = 'settings'
      await this.loadGroupDetail(gid)
      // 等待期间切了群/关了页：旧群的公告草稿不许盖到新群上
      if (gid !== this.activeGroup || this.groupPage !== 'settings') return
      this.gAnnDraft = this.gAnnouncement
      this.gNewName = this.gName
      this.loadGroupFriends()
    },
    async saveGroupName() {
      const gid = this.activeGroup
      const name = this.gNewName.trim()
      if (!name || name === this.gName || this.gActBusy) return
      this.gActBusy = 'name'
      try {
        await api.patch('/groups/' + gid, { name })
        await this.loadGroups()
        toast.success(t('群名已修改'))
      } catch (e) { toast.error((e.response?.data?.error || t('修改失败')) + t('，群名没改动')) }
      this.gActBusy = ''
    },
    async saveAnnouncement() {
      const gid = this.activeGroup
      if (this.gActBusy) return
      const ann = this.gAnnDraft.trim()
      this.gActBusy = 'ann'
      try {
        await api.patch('/groups/' + gid, { announcement: ann })
        if (this.activeGroup === gid) this.gAnnouncement = ann
        toast.success(this.gAnnouncement ? t('群公告已保存') : t('群公告已清空'))
      } catch (e) { toast.error((e.response?.data?.error || t('保存失败')) + t('，公告没改动')) }
      this.gActBusy = ''
    },
    toggleAddPick(id) {
      const i = this.gAddPick.indexOf(id)
      if (i >= 0) this.gAddPick.splice(i, 1)
      else this.gAddPick.push(id)
    },
    async addGroupMembers() {
      const gid = this.activeGroup
      if (!this.gAddPick.length || this.gActBusy) return
      const pick = this.gAddPick.slice()
      this.gActBusy = 'add'
      try {
        await api.post('/groups/' + gid + '/members', { user_ids: pick })
        // 只摘掉这次加的，等待期间新勾的留着（六走）
        this.gAddPick = this.gAddPick.filter(id => !pick.includes(id))
        await this.loadGroupDetail(gid)
        await this.loadGroups()
        toast.success(t('已添加成员'))
      } catch (e) { toast.error((e.response?.data?.error || t('添加失败')) + t('，选的人还在')) }
      this.gActBusy = ''
    },
    async removeGroupMember(m) {
      const gid = this.activeGroup
      if (this.gActBusy) return
      try {
        await confirmDialog(t('确定把「{name}」移出群聊吗？', { name: m.remark || m.nickname || m.username }), t('移出成员'), { confirmButtonText: t('移出'), cancelButtonText: t('取消'), type: 'warning' })
      } catch (e) { return }
      this.gActBusy = 'remove'
      try {
        await api.delete('/groups/' + gid + '/members/' + m.id)
        await this.loadGroupDetail(gid)
        await this.loadGroups()
        toast.success(t('已移出成员'))
      } catch (e) { toast.error(e.response?.data?.error || t('移出失败')) }
      this.gActBusy = ''
    },
    async leaveGroup() {
      const gid = this.activeGroup
      if (this.gActBusy) return
      try {
        await confirmDialog(t('确定退出这个群聊吗？退出后将不再收到群消息。'), t('退群'), { confirmButtonText: t('退出'), cancelButtonText: t('取消'), type: 'warning' })
      } catch (e) { return }
      this.gActBusy = 'leave'
      try {
        await api.post('/groups/' + gid + '/leave')
        // 等待期间切到别的群：别把人从新群里踢回列表（六走）
        if (this.activeGroup === gid) { this.groupPage = null; this.activeGroup = null }
        await this.loadGroups()
        toast.success(t('已退出群聊'))
      } catch (e) { toast.error((e.response?.data?.error || t('退群失败')) + t('，你还在群里')) }
      this.gActBusy = ''
    },
    async dissolveGroup() {
      const gid = this.activeGroup
      if (this.gActBusy) return
      try {
        await confirmDialog(t('确定解散这个群聊吗？全部群消息会被删掉，所有人都看不到这个群了，不能恢复。'), t('解散群聊'), { confirmButtonText: t('解散'), cancelButtonText: t('取消'), type: 'warning' })
      } catch (e) { return }
      this.gActBusy = 'dissolve'
      try {
        await api.post('/groups/' + gid + '/dissolve')
        if (this.activeGroup === gid) { this.groupPage = null; this.activeGroup = null }
        await this.loadGroups()
        toast.success(t('群聊已解散'))
      } catch (e) { toast.error((e.response?.data?.error || t('解散失败')) + t('，群还在')) }
      this.gActBusy = ''
    },
    // ── 会话置顶/免打扰（右键/长按/键盘菜单） ──
    onGlobalKey(e) {
      if (e.key !== 'Escape') return
      if (this.gSearchOpen) { this.closeGroupSearch(); return }
      if (this.dmSearchOpen) { this.closeDmSearch(); return }
      if (this.forwardOpen && !this.forwardBusy) { this.forwardOpen = false; return }
      if (this.msgMenu) { this.msgMenu = null; return }
      if (this.selectMode) { this.exitSelect(); return }
      if (this.convMenu) { this.convMenu = null; return }
      if (this.mentionOpen) this.mentionOpen = false
    },
    // 键盘开菜单：Shift+F10 / Menu 键，锚在会话行上（此前键盘用户开不了置顶静音）
    openConvMenuKey(e, scope, row) {
      if (!(e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10'))) return
      e.preventDefault()
      const r = e.currentTarget.getBoundingClientRect()
      this.openConvMenu({ clientX: r.left + 24, clientY: r.bottom }, scope, row)
      this.$nextTick(() => {
        const btn = document.querySelector('.conv-menu button')
        if (btn) btn.focus()
      })
    },
    openConvMenu(e, scope, row) {
      const name = scope === 'group' ? row.name : (row.peer.remark || row.peer.nickname || row.peer.username || t('会话'))
      const targetId = scope === 'group' ? row.id : row.peer.id
      // 钳位不冲屏：窄屏（200% 缩放等效 195）旧算法算出负坐标；
      // 英文长说明时菜单比估算高，渲染后再按实测尺寸收回屏内
      const x = Math.max(8, Math.min(e.clientX || 16, window.innerWidth - 220))
      const y = Math.max(8, Math.min(e.clientY || 16, window.innerHeight - 230))
      this.convMenu = { scope, targetId, name, pinned: !!row.pinned, muted: !!row.muted, x, y, busy: false, row }
      this.$nextTick(() => {
        const el = document.querySelector('.conv-menu')
        if (!el || !this.convMenu) return
        const r = el.getBoundingClientRect()
        if (r.right > window.innerWidth - 8) {
          this.convMenu.x = Math.max(8, window.innerWidth - r.width - 8)
        }
        if (r.bottom > window.innerHeight - 8) {
          this.convMenu.y = Math.max(8, window.innerHeight - r.height - 8)
        }
      })
    },
    startLongPress(e, scope, row) {
      if (e.pointerType === 'mouse') return // 桌面走右键，长按只给触屏
      this.cancelLongPress()
      this._lpStart = { x: e.clientX, y: e.clientY }
      this._lpTimer = setTimeout(() => {
        this._lpFiredAt = Date.now()
        this.openConvMenu(e, scope, row)
      }, 550)
    },
    // 按住滑动列表不是长按：移动超过一点就取消，免得滚到一半
    // 菜单自己弹出来
    onConvPointerMove(e) {
      if (!this._lpTimer || !this._lpStart) return
      if (Math.abs(e.clientX - this._lpStart.x) > 10
        || Math.abs(e.clientY - this._lpStart.y) > 10) this.cancelLongPress()
    },
    cancelLongPress() {
      if (this._lpTimer) { clearTimeout(this._lpTimer); this._lpTimer = null }
    },
    onConvRowClick(open) {
      if (Date.now() - this._lpFiredAt < 600) return // 长按刚开菜单，别顺手进会话
      open()
    },
    sortConvs() {
      this.convs = this.convs.slice().sort((a, b) =>
        (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || (b.last_id || 0) - (a.last_id || 0))
    },
    sortGroups() {
      this.groups = this.groups.slice().sort((a, b) =>
        (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) ||
        String(b.last_at || b.created_at || '').localeCompare(String(a.last_at || a.created_at || '')))
    },
    // 把置顶/免打扰落到当前列表里那一条：轮询会把 convs/groups
    // 换成新行对象，写打开菜单时的旧行等于没写（改动闪没、
    // 失败回滚也回不到眼前这条）。找不到就跳过，不动别的会话。
    applyConvPref(scope, targetId, field, value) {
      const row = scope === 'group'
        ? this.groups.find(g => g.id === targetId)
        : this.convs.find(c => c.peer && c.peer.id === targetId)
      if (row) row[field] = value
      if (scope === 'group') this.sortGroups(); else this.sortConvs()
      return row
    },
    async toggleConvPref(field) {
      const menu = this.convMenu
      if (!menu || menu.busy) return
      const before = !!menu[field]
      const next = !before
      menu.busy = true
      menu[field] = next
      this.applyConvPref(menu.scope, menu.targetId, field, next) // 先乐观更新，失败回滚
      try {
        const res = await api.put('/messages/conversation-pref',
          { scope: menu.scope, target_id: menu.targetId, [field]: next })
        this.applyConvPref(menu.scope, menu.targetId, 'pinned', !!res.data.pinned)
        this.applyConvPref(menu.scope, menu.targetId, 'muted', !!res.data.muted)
        if (this.convMenu === menu) this.convMenu = null
        toast.success(field === 'pinned' ? (next ? t('已置顶') : t('已取消置顶'))
          : (next ? t('已开启免打扰，未读照常显示') : t('已取消免打扰')))
      } catch (e) {
        menu[field] = before
        this.applyConvPref(menu.scope, menu.targetId, field, before) // 只回滚该条
        toast.error((e.response?.data?.error || t('没改成')) + t('，已恢复原样'))
        menu.busy = false
      }
    },
    // 服务端时钟与本机差：created_at 是服务端时间，撤回 2 分钟
    // 窗口按服务端算，本机时区不同/时钟不准也不误判入口
    noteServerTime(serverTime) {
      const t = new Date(String(serverTime || '').replace(' ', 'T')).getTime()
      if (!isNaN(t)) this._serverOffsetMs = t - Date.now()
    },
    // ── 消息菜单/多选/转发（五走） ──
    canSelectMsg(m) { return isForwardable(m, this.meId) },
    openMsgMenu(e, m, scope) {
      if (this.selectMode) return
      const x = Math.max(8, Math.min(e.clientX || 16, window.innerWidth - 208))
      const y = Math.max(8, Math.min(e.clientY || 16, window.innerHeight - 220))
      this.msgMenu = { m, scope, x, y }
      this.$nextTick(() => {
        const el = document.querySelector('.msg-menu')
        if (!el || !this.msgMenu) return
        const r = el.getBoundingClientRect()
        if (r.right > window.innerWidth - 8) this.msgMenu.x = Math.max(8, window.innerWidth - r.width - 8)
        if (r.bottom > window.innerHeight - 8) this.msgMenu.y = Math.max(8, window.innerHeight - r.height - 8)
        const btn = el.querySelector('button')
        if (btn) btn.focus()
      })
    },
    startMsgLongPress(e, m, scope) {
      if (e.pointerType === 'mouse' || this.selectMode) return
      this.cancelMsgLongPress()
      this._msgLpStart = { x: e.clientX, y: e.clientY }
      this._msgLpTimer = setTimeout(() => {
        this._msgLpFiredAt = Date.now()
        this.openMsgMenu(e, m, scope)
      }, 550)
    },
    onMsgPointerMove(e) {
      if (!this._msgLpTimer || !this._msgLpStart) return
      if (Math.abs(e.clientX - this._msgLpStart.x) > 10
        || Math.abs(e.clientY - this._msgLpStart.y) > 10) this.cancelMsgLongPress()
    },
    cancelMsgLongPress() {
      if (this._msgLpTimer) { clearTimeout(this._msgLpTimer); this._msgLpTimer = null }
    },
    async copyMsgText(m) {
      this.msgMenu = null
      try {
        await navigator.clipboard.writeText(String(m.content || ''))
        toast.success(t('已复制'))
      } catch (e) { toast.error(t('复制没成功，可以长按选中文字手动复制')) }
    },
    recallFromMenu() {
      const menu = this.msgMenu
      this.msgMenu = null
      if (menu) this.recallMsg(menu.m, menu.scope)
    },
    startSelect(m, scope) {
      this.msgMenu = null
      this.selectMode = true
      this.selectScope = scope
      this.selectedIds = this.canSelectMsg(m) ? [m.id] : []
    },
    exitSelect() {
      this.selectMode = false
      this.selectScope = ''
      this.selectedIds = []
      this.msgMenu = null
    },
    selectedMsgs() {
      const list = this.selectScope === 'group' ? this.gMsgs : this.msgs
      return list.filter(m => this.selectedIds.includes(m.id))
    },
    onMsgRowClick(e, m, scope) {
      if (Date.now() - this._msgLpFiredAt < 600) {
        e.preventDefault(); e.stopPropagation(); return
      }
      if (!this.selectMode) return
      e.preventDefault(); e.stopPropagation()
      if (scope !== this.selectScope || !this.canSelectMsg(m)) return
      this.selectedIds = toggleSelected(this.selectedIds, m.id)
    },
    // 多选模式键盘等价路径：行聚焦后 Enter/空格勾选（.self 保证不抢气泡内按钮的键）
    onMsgRowKey(e, m, scope) {
      if (!this.selectMode || scope !== this.selectScope || !this.canSelectMsg(m)) return
      e.preventDefault()
      this.selectedIds = toggleSelected(this.selectedIds, m.id)
    },
    openForward(msgs) {
      const list = (msgs || []).filter(m => this.canSelectMsg(m))
      this.msgMenu = null
      if (!list.length) { toast.warning(t('这条消息不能转发')); return }
      this.forwardMsgs = list.slice()
      this.forwardQ = ''
      this.forwardOpen = true
      this.loadConvs(); this.loadGroups()
    },
    async doForward(target) {
      if (this.forwardBusy || !this.forwardMsgs.length) return
      this.forwardBusy = true
      let ok = 0
      const failed = []
      for (const m of this.forwardMsgs) {
        try {
          // 幂等键按消息+目标稳定（六走）：弱网响应丢了点重试
          // 同一目标后端认重不重复；换目标是新键，不会被认成
          // 已转过而假成功
          if (!m._fwdKeys) m._fwdKeys = {}
          const fk = target.scope + ':' + target.to
          if (!m._fwdKeys[fk]) m._fwdKeys[fk] = newClientMsgId()
          const payload = { ...forwardPayload(m), client_msg_id: m._fwdKeys[fk] }
          if (target.scope === 'group') {
            await api.post('/groups/' + target.to + '/messages', payload)
          } else {
            await api.post('/messages', { to_user_id: target.to, ...payload })
          }
          ok++
        } catch (e) { failed.push(m) }
      }
      this.forwardBusy = false
      if (!failed.length) {
        this.forwardOpen = false
        this.exitSelect()
        toast.success(t('已转发 {n} 条到「{name}」', { n: ok, name: target.name }))
      } else {
        // 失败的留着可换个会话再试，不假装全转了
        this.forwardMsgs = failed
        toast.error(t('转发了 {ok} 条，还有 {n} 条没发出去，可以再点一次', { ok, n: failed.length }))
      }
      this.loadConvs(); this.loadGroups()
      if (target.scope === 'group' && this.activeGroup === target.to) this.loadGMsgs()
      if (target.scope === 'direct' && this.active === target.to) this.loadMsgs()
    },
    // ── 撤回（仅自己、2 分钟内；后端是准绳，超时明说） ──
    canRecall(m, scope) {
      if (!m || m._tmp || m._failed || m._local || m.kind === 'recalled') return false
      const mine = scope === 'group' ? m.sender_id === this.meId : m.mine
      if (!mine || !m.id) return false
      const t = new Date(String(m.created_at || '').replace(' ', 'T')).getTime()
      if (isNaN(t)) return false
      const age = Date.now() + (this._serverOffsetMs || 0) - t
      return age > -5 * 60 * 1000 && age < 120 * 1000 // 2 分钟内才给入口
    },
    async recallMsg(m, scope) {
      const gid = this.activeGroup
      if (this.recallBusy) return
      try {
        await confirmDialog(t('撤回这条消息？对方会看到「你撤回了一条消息」。'), t('撤回消息'),
          { confirmButtonText: t('撤回'), cancelButtonText: t('取消'), type: 'warning' })
      } catch (e) { return }
      this.recallBusy = m.id
      try {
        const url = scope === 'group'
          ? '/groups/' + gid + '/messages/' + m.id + '/recall'
          : '/messages/' + m.id + '/recall'
        await api.post(url)
        this.stopVoiceIf(m.id)
        m.kind = 'recalled'
        m.content = '你撤回了一条消息'
        m.attachment = null
        if (scope === 'group') this.loadGroups(); else this.loadConvs()
        toast.success(t('已撤回'))
      } catch (e) {
        // 超时/已被撤回等后端原话明说，消息原样不动
        toast.error(e.response?.data?.error || t('撤回失败，消息还在'))
      }
      this.recallBusy = null
    },
    // ── 群头像（仅群主入口；上传走 /upload/image 魔数校验） ──
    pickGroupAvatar() {
      if (this.gAvatarBusy) return
      const el = this.$refs.gAvatarInput
      if (el) el.click()
    },
    async onGroupAvatarPick(e) {
      const gid = this.activeGroup
      const file = e.target.files && e.target.files[0]
      e.target.value = ''
      if (!file) return
      if (!file.type.startsWith('image/')) { toast.error(t('请选择图片文件')); return }
      if (file.size > 2 * 1024 * 1024) { toast.error(t('群头像不能超过 2MB')); return }
      this.gAvatarBusy = true
      try {
        const fd = new FormData()
        fd.append('file', file)
        const r = await api.post('/upload/image', fd)
        const url = r.data && r.data.url
        if (!url) throw new Error(t('上传失败'))
        await api.patch('/groups/' + gid, { avatar: url })
        await this.loadGroups()
        toast.success(t('群头像已更换'))
      } catch (err) {
        toast.error((err.response?.data?.error || t('群头像没换成')) + t('，头像没改动'))
      }
      this.gAvatarBusy = false
    },
    async clearGroupAvatar() {
      const gid = this.activeGroup
      if (this.gAvatarBusy) return
      this.gAvatarBusy = true
      try {
        await api.patch('/groups/' + gid, { avatar: '' })
        await this.loadGroups()
        toast.success(t('已恢复成员拼贴头像'))
      } catch (err) {
        toast.error((err.response?.data?.error || t('没恢复成')) + t('，头像没改动'))
      }
      this.gAvatarBusy = false
    },
    goUser(id) { this.$router.push('/zhiyu/user/' + id) },
    fmtTime(ts) {
      if (!ts) return ''
      // 会话列表接口返回的 last_at 是 Flask 的 RFC 1123 串（如 Sat, 29 Nov 2026 20:24:01 GMT），
      // 直接 new Date 能解析；CHAR 格式（2026-11-29 08:00:00）走替换 T 的老路
      let d = new Date(ts)
      if (isNaN(d)) d = new Date(String(ts).replace(' ', 'T'))
      if (isNaN(d)) return String(ts).slice(5, 16)
      const now = new Date()
      const hm = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0')
      if (d.toDateString() === now.toDateString()) return hm
      const yest = new Date(now); yest.setDate(now.getDate() - 1)
      if (d.toDateString() === yest.toDateString()) return t('昨天')
      return (d.getMonth() + 1) + '/' + d.getDate()
    },
    dateKey(ts) { return ts ? String(ts).slice(0, 10) : '' },
    fmtDay(ts) {
      // 按本地日判今天/昨天：UTC 日期凌晨会把今天说成昨天
      const key = (d) => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
      const today = new Date()
      const k = this.dateKey(ts)
      if (k === key(today)) return t('今天')
      const yest = new Date(today); yest.setDate(today.getDate() - 1)
      if (k === key(yest)) return t('昨天')
      const dp = k.split('-')
      return dp.length === 3 ? t('{y}年{m}月{d}日', { y: dp[0], m: Number(dp[1]), d: Number(dp[2]) }) : k
    },
  },
}
</script>

<style scoped>
.msg-page {
  height: calc(100vh - 64px);
  padding: var(--page-pad-top) 16px 16px;
  box-sizing: border-box;
  max-width: var(--content-full); margin: 0 auto;
  display: grid; grid-template-columns: 300px 1px minmax(0, 1fr);
  gap: 0 14px;
}
/* 桌面端全屏（App.vue 已把消息页移出应用壳）：不留侧栏与顶栏，会话列表 + 对话区铺满整屏 */
@media (min-width: 901px) {
  .msg-page { max-width: none; height: 100vh; padding: var(--sp-4); grid-template-columns: 320px 1px minmax(0, 1fr); }
}
/* 宽屏：会话列表放宽一档，对话气泡封顶免得一行拉满 1500px 难读（2026-12-29） */
@media (min-width: 1760px) {
  .msg-page { grid-template-columns: 360px 1px minmax(0, 1fr); }
}
/* 列表与对话区之间的分隔线 */
.msg-divider { width: 1px; background: var(--border); margin: 10px 0; }
.msg-list {
  background: color-mix(in srgb, var(--card-bg) 80%, transparent);
  border: 1px solid var(--border); border-radius: var(--r-lg);
  overflow-y: auto; display: flex; flex-direction: column;
  backdrop-filter: blur(10px); box-shadow: var(--shadow-1);
}
.msg-list-head {
  position: sticky; top: 0; z-index: 2;
  padding: 10px 14px 8px;
  background: color-mix(in srgb, var(--card-bg) 88%, transparent);
  backdrop-filter: blur(10px);
}
.head-row { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.head-left { display: inline-flex; align-items: center; gap: var(--sp-2); min-width: 0; }
/* 批次 12 任务 7：桌面端回应用的返回按钮（仅桌面端显示，手机端仍用聊天页内的 ← 回列表） */
.head-back {
  min-width: 40px; min-height: 40px; justify-content: center;
  padding: var(--sp-1) 10px; border-radius: 999px; cursor: pointer; font-size: 12.5px; font-weight: var(--fw-bold);
  border: 1px solid var(--border); background: transparent; color: var(--text1);
  display: inline-flex; align-items: center; flex-shrink: 0; transition: background .18s, color .18s;
}
.head-back:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 35%, transparent); }
.head-title { margin: 0; font-family: var(--font-display); font-size: var(--fs-lg); font-weight: var(--fw-xbold); color: var(--text1); display: inline-flex; align-items: center; gap: 6px; }
/* 列表顶部搜索（微信式：会话搜索归列表，不归对话区） */
.msg-search {
  display: flex; align-items: center; gap: var(--sp-2);
  padding: 7px var(--sp-3); border-radius: 999px;
  background: var(--btn-bg); border: 1px solid var(--border);
}
.msg-search:focus-within { outline: 2px solid var(--brand-1); outline-offset: 2px; }
.msg-search:focus-within { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.msg-search .app-ic { width: 15px; height: 15px; color: var(--text2); flex-shrink: 0; }
.msg-search input {
  flex: 1; min-width: 0; border: none; outline: none; background: transparent;
  color: var(--text1); font-size: var(--fs-md); font-family: inherit; padding: 0;
}
.msg-search input::placeholder { color: var(--text2); }
.msg-search input::-webkit-search-cancel-button { display: none; }
.msg-search-clear {
  border: none; background: transparent; color: var(--text2); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center; padding: 0; flex-shrink: 0;
}
.msg-search-clear .app-ic { width: 13px; height: 13px; }
.list-warn { margin: 10px 14px 0; padding: 9px 12px; border-radius: 10px; font-size: var(--fs-sm); color: var(--text1);
  background: color-mix(in srgb, #cf3a3a 10%, transparent); border: 1px solid color-mix(in srgb, #cf3a3a 30%, transparent); }
.list-warn button { border: none; background: transparent; color: var(--brand-1); font-weight: var(--fw-bold); cursor: pointer; padding: 0 2px; }
.send-fail { align-self: flex-end; border: none; background: transparent; color: #cf3a3a; font-size: 12px; font-weight: var(--fw-bold);
  cursor: pointer; padding: 3px 4px 0; }
.send-fail:disabled { opacity: .55; cursor: default; }
.search-empty { text-align: center; color: var(--text2); font-size: var(--fs-md); padding: 24px var(--sp-4); line-height: 1.7; }
.search-empty .sub { font-size: var(--fs-sm); opacity: .75; }
.head-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.head-acts { display: flex; align-items: center; gap: 10px; }
.head-sub { font-size: 11.5px; font-weight: 500; color: var(--text2); }
.head-btn {
  padding: var(--sp-1) var(--sp-3); border-radius: 999px; cursor: pointer; font-size: var(--fs-sm);
  border: none; background: transparent; color: var(--brand-1); transition: background .18s;
}
.msg-menu-btn { display: inline-flex; align-items: center; justify-content: center; min-width: 40px; min-height: 40px; padding: 6px; color: var(--text1); }
.msg-menu-btn .app-ic { width: 20px; height: 20px; }
.head-btn:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.msg-menu { position: absolute; right: 14px; top: 50px; z-index: 6; min-width: 196px; display: flex; flex-direction: column; gap: 2px; padding: 6px; border: 1px solid var(--border); border-radius: 12px; background: var(--card-bg); box-shadow: var(--shadow-1); }
.msg-menu button { display: flex; align-items: center; gap: 8px; min-height: 40px; padding: 8px 12px; border: none; border-radius: 8px; background: transparent; color: var(--text1); font-size: var(--fs-md); cursor: pointer; text-align: left; }
.msg-menu button:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.list-divider {
  padding: 6px var(--sp-4) 2px; font-size: var(--fs-xs); color: var(--text2); font-weight: var(--fw-semi);
  background: color-mix(in srgb, var(--btn-bg) 50%, transparent);
}
.msg-item {
  display: flex; gap: 10px; padding: 10px 14px; cursor: pointer;
  position: relative; transition: background .15s;
  border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent);
}
.msg-item:hover { background: color-mix(in srgb, var(--brand-1) 6%, transparent); }
.msg-item.on { background: color-mix(in srgb, var(--brand-1) 13%, transparent); }
.msg-item.on::before {
  content: ''; position: absolute; left: 0; top: 12px; bottom: 12px; width: 3px;
  border-radius: 3px; background: var(--brand-1);
}
.m-avatar {
  position: relative; width: 40px; height: 40px; border-radius: 50%; flex-shrink: 0;
  background: color-mix(in srgb, var(--brand-1) 65%, transparent);
  color: var(--text1); font-size: var(--fs-lg); font-weight: var(--fw-bold);
  display: flex; align-items: center; justify-content: center;
}
.m-avatar img { width: 100%; height: 100%; object-fit: cover; border-radius: 50%; }
.ai-avatar { background: var(--brand-1); color: #fff; font-size: var(--fs-xl); }
/* 批次 12 任务 17：系统通知头像——铜棕底线条喇叭，不用 emoji */
.sys-avatar { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); }
.sys-avatar .app-ic { width: 20px; height: 20px; }
.group-avatar .app-ic { width: 20px; height: 20px; }
.group-avatar { background: var(--brand-1); color: #fff; font-size: 18px; }
/* 群成员头像拼贴（随行 member_preview 前 4 位）：1 整圆、2 左右、3 上一下二、4 田字；
   圆裁切只加在拼贴自身，群头像容器不能 overflow:hidden（会裁掉未读徽标） */
.group-collage { width: 100%; height: 100%; flex: 1 1 100%; align-self: stretch; border-radius: 50%; overflow: hidden; display: grid; grid-template-columns: 1fr 1fr; grid-auto-rows: 1fr; }
.group-collage.n1 { grid-template-columns: 1fr; }
.group-collage.n3 .group-tile:first-child { grid-column: 1 / -1; }
.group-tile { display: flex; align-items: center; justify-content: center; overflow: hidden; font-size: 11px; font-weight: var(--fw-bold); color: #fff; background: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.group-tile:nth-child(2) { background: color-mix(in srgb, var(--brand-2, var(--brand-1)) 55%, transparent); }
.group-tile:nth-child(3) { background: color-mix(in srgb, var(--brand-1) 75%, transparent); }
.group-tile:nth-child(4) { background: color-mix(in srgb, var(--brand-2, var(--brand-1)) 75%, transparent); }
.group-tile img { width: 100%; height: 100%; object-fit: cover; border-radius: 0; }
.m-badge {
  position: absolute; top: -3px; right: -3px; min-width: 18px; height: 18px; padding: 0 5px;
  border-radius: 999px; background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 10.5px; font-weight: var(--fw-bold);
  display: flex; align-items: center; justify-content: center; box-shadow: 0 1px 4px rgba(0,0,0,.25);
}
.m-info { flex: 1; min-width: 0; }
.m-top { display: flex; align-items: center; gap: 6px; }
.m-top .m-time { margin-left: auto; }
.m-name { font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1); min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
/* 会话类型标签：单聊 / 群聊·N 人 / 官方账号 */
.m-type {
  font-size: 10.5px; font-weight: var(--fw-semi); color: var(--brand-1); white-space: nowrap; flex-shrink: 0;
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
  padding: 1px 6px; border-radius: 999px;
}
.m-time { font-size: var(--fs-xs); color: var(--text2); flex-shrink: 0; }
.m-last { font-size: var(--fs-sm); color: var(--text2); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.m-last.unread { color: var(--text1); font-weight: var(--fw-semi); }
/* 置顶/免打扰：置顶行底色微提，静音徽标降噪成灰（未读数照显） */
.msg-item.pinned { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.m-badge.muted { background: var(--text2); box-shadow: none; }
.pin-tag { color: var(--brand-1); }
.mute-tag { color: var(--text2); background: color-mix(in srgb, var(--text2) 12%, transparent); border-color: color-mix(in srgb, var(--text2) 30%, transparent); }
.conv-menu-mask { position: fixed; inset: 0; z-index: 1300; }
.conv-menu {
  position: fixed; width: 200px; padding: 6px; border-radius: 12px;
  background: var(--card-bg); border: 1px solid var(--border); box-shadow: var(--shadow-1);
  display: flex; flex-direction: column; gap: 2px;
}
.conv-menu-name { font-size: var(--fs-sm); font-weight: var(--fw-bold); color: var(--text1); padding: 6px 10px 2px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.conv-menu button {
  text-align: left; border: none; background: transparent; color: var(--text1);
  font-size: var(--fs-md); padding: 9px 10px; border-radius: 8px; cursor: pointer; min-height: 40px;
}
.conv-menu button:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.conv-menu button:disabled { opacity: .5; cursor: default; }
.conv-menu-note { margin: 2px 10px 6px; font-size: 11.5px; color: var(--text2); line-height: 1.5; }
/* 撤回占位：居中灰字，不占气泡 */
.recall-row {
  align-self: center; font-size: var(--fs-sm); color: var(--text2);
  background: color-mix(in srgb, var(--btn-bg) 85%, transparent);
  padding: 3px var(--sp-3); border-radius: 999px; margin: 8px 0 4px;
}
.recall-btn {
  border: none; background: transparent; color: var(--brand-1); font-size: 11px;
  font-weight: var(--fw-semi); cursor: pointer; padding: 2px 4px; margin-left: 6px;
}
.recall-btn:disabled { opacity: .5; cursor: default; }
/* 群头像设置行 */
.g-avatar-row { display: flex; align-items: center; gap: 14px; }
.g-big-avatar { width: 56px; height: 56px; font-size: 22px; flex-shrink: 0; }
.g-avatar-acts { display: flex; gap: 10px; flex-wrap: wrap; }

.msg-chat {
  background: color-mix(in srgb, var(--card-bg) 80%, transparent);
  border: 1px solid var(--border); border-radius: var(--r-lg);
  display: flex; flex-direction: column; overflow: hidden;
  backdrop-filter: blur(10px); box-shadow: var(--shadow-1);
}
.chat-head {
  padding: 10px 14px; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  background: linear-gradient(180deg, color-mix(in srgb, var(--brand-1) 7%, transparent), transparent);
}
/* 头像+名字块：PC 靠左；移动端居中（返回在左、清空在右） */
.chat-head .ch-user { flex: 1; justify-content: flex-start; }
.ch-user { display: flex; align-items: center; gap: 11px; cursor: pointer; }
@media (max-width: 720px) {
  .chat-head .ch-user { justify-content: center; }
}
.ch-avatar {
  width: 40px; height: 40px; border-radius: 50%; overflow: hidden;
  background: color-mix(in srgb, var(--brand-1) 65%, transparent);
  color: var(--text1); font-size: var(--fs-lg); font-weight: var(--fw-bold);
  display: flex; align-items: center; justify-content: center;
}
.ch-avatar img { width: 100%; height: 100%; object-fit: cover; }
/* AI 会话头：同款小屿 svg（与列表行、悬浮球、AI 面板一致，不用机器人图标） */
.ch-avatar.ai-avatar { background: var(--brand-1); color: #fff; }
.ch-txt { line-height: 1.3; min-width: 0; flex: 1; }
.ch-name { font-size: 14.5px; font-weight: var(--fw-xbold); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.ch-id { font-size: 11.5px; color: var(--text2); }
.ch-go {
  padding: 6px var(--sp-4); border-radius: 999px; cursor: pointer;
  border: none;
  background: transparent; color: var(--brand-1); font-size: 12.5px; transition: background .18s;
}
.ch-go:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.ch-clear {
  padding: 6px 10px; border-radius: 999px; cursor: pointer;
  border: none; background: transparent; color: var(--text2); font-size: var(--fs-base); transition: background .18s;
  display: inline-flex; align-items: center; justify-content: center;
}
.ch-clear .app-ic { width: 15px; height: 15px; }
.ch-clear:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); }
/* 批次 12 任务 13：AI 对话导出按钮——暖纸幽灵按钮，不用 Element 默认按钮 */
.ch-export {
  padding: 6px var(--sp-3); border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text2);
  font-size: 12.5px; font-weight: var(--fw-semi);
  display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0;
  transition: background .18s, color .18s, border-color .18s;
}
.ch-export:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 35%, transparent); }
.ch-export .app-ic { width: 14px; height: 14px; }
/* 批次 12 任务 17：系统通知列表——内容直接铺暖纸底，细分隔线，不要白卡片 */
.notice-head .ch-user { cursor: default; }
.notice-body { gap: 0; }
.notice-row { padding: 10px var(--sp-1); border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent); }
.notice-row:last-child { border-bottom: none; }
.notice-title { font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1); }
.notice-row.unread .notice-title::before {
  content: ''; display: inline-block; width: 7px; height: 7px; border-radius: 50%;
  background: var(--brand-1); margin-right: 7px; vertical-align: 1px;
}
.notice-content { font-size: var(--fs-md); line-height: 1.6; color: var(--text1); margin-top: 4px; white-space: pre-wrap; word-break: break-word; }
.notice-time { font-size: var(--fs-xs); color: var(--text2); margin-top: 6px; }
/* 清空聊天记录弹窗 */
.g-clear-dialog { max-width: 340px; }
.g-clear-tip { color: var(--text2); font-size: 13.5px; line-height: 1.7; margin: 6px 0 0; }
.g-create.danger { background: linear-gradient(120deg, #ef4444, #dc2626); box-shadow: 0 8px 20px rgba(239, 68, 68, .25); }

.earlier-bar { display: flex; justify-content: center; padding: 6px 0 2px; }
.earlier-btn { min-height: 40px; padding: 6px 16px; border: 1px solid var(--border); border-radius: 999px; background: var(--surface, transparent); color: var(--text-2, inherit); font-size: 13px; cursor: pointer; }
.earlier-btn:disabled { opacity: .6; cursor: default; }
.earlier-btn.err { color: var(--danger, #c0392b); border-color: currentColor; }
.earlier-end { font-size: 12px; color: var(--text-3, #999); padding: 8px 0 2px; }
.chat-body {
  flex: 1; overflow-y: auto; padding: 12px 16px;
  display: flex; flex-direction: column; gap: var(--sp-1);
}
.chat-date {
  align-self: center; font-size: var(--fs-xs); color: var(--text2);
  background: color-mix(in srgb, var(--btn-bg) 85%, transparent);
  padding: 3px var(--sp-3); border-radius: 999px; margin: 8px 0 4px;
}
.chat-row { display: flex; flex-direction: column; max-width: min(74%, 820px); margin-top: 2px; align-self: flex-start; }
.chat-row.mine { align-self: flex-end; align-items: flex-end; }
/* @通知定位高亮：主题色混底，玄黑下也看得清，5 秒后自动消 */
.chat-row.gmsg-highlight .bubble, .recall-row.gmsg-highlight {
  background: color-mix(in srgb, var(--brand-1) 26%, transparent);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--brand-1) 55%, transparent);
  border-radius: 12px;
}
.bubble {
  padding: 8px 12px; border-radius: 14px; font-size: 13.5px; line-height: 1.5;
  background: var(--btn-bg); color: var(--text1); border: 1px solid var(--border);
  white-space: pre-wrap; word-break: break-word;
}
.chat-row.mine .bubble {
  background: linear-gradient(120deg, color-mix(in srgb, var(--brand-1) 22%, transparent), color-mix(in srgb, var(--brand-2) 20%, transparent));
  border-color: color-mix(in srgb, var(--brand-1) 36%, transparent);
  color: var(--text1); border-bottom-right-radius: 4px;
}
.chat-row:not(.mine) .bubble { border-bottom-left-radius: 4px; }
/* 图片消息：气泡里直接放图，点开新标签页看原图 */
.bubble.img-only { padding: 6px; }
.bubble-img { display: block; max-width: 220px; width: 100%; border-radius: 10px; cursor: zoom-in; }
.ai-bubble { background: color-mix(in srgb, var(--brand-1) 10%, var(--btn-bg)); border-color: color-mix(in srgb, var(--brand-1) 30%, var(--border)); }
.bubble-name { display: block; font-size: 11.5px; color: var(--brand-1); font-weight: var(--fw-semi); margin-bottom: 3px; }
.chat-time { font-size: 10px; color: var(--text2); margin: 3px var(--sp-1) var(--sp-2); }
/* P2-28：在线绿点 / typing 提示 / 已读回执 / 文件气泡 / 群管理 */
.online-dot {
  position: absolute; right: 0; bottom: 1px; width: 11px; height: 11px; border-radius: 50%;
  background: #3fa66a; border: 2px solid var(--card-bg); z-index: 2;
}
.ch-avatar { position: relative; }
.typing-ind {
  flex-shrink: 0; padding: 6px 18px 0; font-size: var(--fs-sm); color: var(--brand-1);
  background: color-mix(in srgb, var(--card-bg) 70%, transparent);
}
.read-mark { color: var(--brand-1); font-weight: var(--fw-semi); }
.bubble.file-only { padding: var(--sp-2); max-width: 100%; }
/* 语音气泡：播放钮+声波条+时长+进度，颜色走主题变量（玄黑可读） */
.bubble.voice-only { padding: var(--sp-2) var(--sp-3); max-width: 100%; }
.voice-bubble {
  position: relative; display: flex; align-items: center; gap: 8px;
  max-width: 100%; min-height: 34px; padding: 2px 2px 7px;
  border: none; background: transparent; color: var(--text1);
  cursor: pointer; font: inherit; text-align: left;
}
.voice-ic { width: 17px; height: 17px; flex-shrink: 0; color: var(--brand-1); }
.voice-bars { flex: 1; min-width: 0; display: flex; align-items: center; gap: 2.5px; }
.voice-bars i {
  flex: 1; min-width: 2px; border-radius: 2px;
  background: color-mix(in srgb, var(--text2) 45%, transparent);
}
.voice-bars i.on { background: var(--brand-1); }
.voice-dur { flex-shrink: 0; font-size: var(--fs-sm); font-weight: var(--fw-semi); color: var(--text1); }
.voice-progress {
  position: absolute; left: 2px; right: 2px; bottom: 0; height: 3px;
  border-radius: 3px; overflow: hidden;
  background: color-mix(in srgb, var(--text2) 25%, transparent);
}
.voice-progress i { display: block; height: 100%; background: var(--brand-1); }
.voice-err { display: block; font-size: var(--fs-xs); color: #cf3a3a; margin-top: 2px; }
/* 录音条：红点脉冲+计时+取消/完成发送；权限被拒同条明说给去处 */
.voice-rec-bar {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  margin: 10px 14px 0; padding: 9px 12px; border-radius: 12px;
  background: color-mix(in srgb, #cf3a3a 8%, var(--card-bg));
  border: 1px solid color-mix(in srgb, #cf3a3a 32%, transparent);
  color: var(--text1); font-size: var(--fs-sm);
}
.voice-rec-bar.err {
  background: color-mix(in srgb, var(--brand-1) 8%, var(--card-bg));
  border-color: color-mix(in srgb, var(--brand-1) 35%, transparent);
}
.voice-rec-dot {
  width: 10px; height: 10px; border-radius: 50%; background: #cf3a3a;
  flex-shrink: 0; animation: voice-rec-pulse 1.1s ease-in-out infinite;
}
@keyframes voice-rec-pulse { 0%, 100% { opacity: 1; } 50% { opacity: .3; } }
@media (prefers-reduced-motion: reduce) { .voice-rec-dot { animation: none; } }
.voice-rec-txt { flex: 1; min-width: 120px; font-weight: var(--fw-semi); }
.voice-rec-cancel, .voice-rec-send {
  border-radius: 999px; padding: 6px 14px; cursor: pointer;
  font-size: var(--fs-sm); font-weight: var(--fw-bold); font-family: inherit;
}
.voice-rec-cancel {
  border: 1px solid var(--border); background: transparent; color: var(--text1);
}
.voice-rec-send {
  border: none; background: var(--brand-1);
  color: var(--btn-text-contrast, #fff);
}
.file-card {
  display: flex; align-items: center; gap: 10px; min-width: 0; max-width: 260px;
  color: var(--text1); text-decoration: none; cursor: pointer;
}
.file-ic {
  width: 36px; height: 36px; border-radius: 10px; flex-shrink: 0;
  background: color-mix(in srgb, var(--brand-1) 14%, transparent); color: var(--brand-1);
  display: flex; align-items: center; justify-content: center;
}
.file-ic .app-ic { width: 19px; height: 19px; }
.file-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.35; }
.file-name { font-size: var(--fs-md); font-weight: var(--fw-semi); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.file-size { font-size: var(--fs-xs); color: var(--text2); }
.file-dl { width: 16px; height: 16px; color: var(--text2); flex-shrink: 0; }
/* 文件预览层 */
.fp-mask { position: fixed; inset: 0; z-index: 320; background: var(--overlay-bg); display: flex; align-items: center; justify-content: center; padding: 18px; box-sizing: border-box; }
.fp-dialog { width: min(880px, 100%); max-height: 92vh; display: flex; flex-direction: column; background: var(--card-bg); border: 1px solid var(--border); border-radius: 18px; overflow: hidden; box-shadow: var(--shadow-1); }
.fp-head { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--border); }
.fp-name { flex: 1; min-width: 0; font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.fp-dl { display: inline-flex; align-items: center; gap: 4px; color: var(--brand-1); font-size: 13px; font-weight: var(--fw-semi); text-decoration: none; flex-shrink: 0; }
.fp-dl .app-ic { width: 14px; height: 14px; }
.fp-x { border: none; background: none; cursor: pointer; color: var(--text2); display: inline-flex; padding: 4px; flex-shrink: 0; }
.fp-x .app-ic { width: 16px; height: 16px; }
.fp-body { overflow: auto; min-height: 0; }
.fp-img { display: block; max-width: 100%; max-height: 78vh; margin: 0 auto; object-fit: contain; }
.fp-frame { display: block; width: 100%; height: 78vh; border: none; background: #fff; }
.fp-media { display: block; width: 100%; max-height: 78vh; }
.fp-audio { display: block; width: calc(100% - 32px); margin: 28px 16px; }
.fp-text { margin: 0; padding: 16px 18px; white-space: pre-wrap; word-break: break-word; font-size: 13.5px; line-height: 1.7; color: var(--text1); }
.fp-state { margin: 0; padding: 20px 18px; font-size: 13.5px; color: var(--text2); }
.ch-manage {
  padding: 6px 10px; border-radius: 999px; cursor: pointer;
  border: none; background: transparent; color: var(--text2);
  display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;
}
.ch-manage:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); }
.ch-manage .app-ic { width: 16px; height: 16px; }
.g-rename-row { display: flex; gap: var(--sp-2); }
.g-rename-row .g-input { flex: 1; min-width: 0; }
.g-owner-tag {
  font-size: 10px; color: var(--brand-1); font-weight: var(--fw-bold);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
  padding: 0 5px; border-radius: 999px; margin-left: 6px;
}
.g-online { font-size: var(--fs-xs); color: var(--text2); flex-shrink: 0; }
.g-online.on { color: #3fa66a; font-weight: var(--fw-semi); }
.g-remove {
  border: none; background: transparent; color: var(--text2); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center; padding: 2px; flex-shrink: 0;
}
.g-remove:hover { color: #dc2626; }
.g-remove .app-ic { width: 13px; height: 13px; }

/* 输入区：工具栏（图片/表情）+ 表情面板 + 输入行 */
.chat-input-area {
  position: relative; flex-shrink: 0;
  border-top: 1px solid var(--border);
  background: color-mix(in srgb, var(--card-bg) 70%, transparent);
}
.chat-tools { display: flex; align-items: center; gap: 2px; padding: var(--sp-2) 14px 0; }
.tool-btn {
  width: 34px; height: 34px; border-radius: 50%; border: none; cursor: pointer;
  background: transparent; color: var(--text2);
  display: inline-flex; align-items: center; justify-content: center; transition: background .15s, color .15s;
}
.tool-btn:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); }
.tool-btn:disabled { opacity: .45; cursor: not-allowed; }
.tool-btn .app-ic { width: 19px; height: 19px; }
.tool-tip { font-size: var(--fs-sm); color: var(--text2); margin-left: 6px; }
/* AI 会话待发送图片预览（批次12-任务5）：输入框上方一排小缩略图，可逐张移除 */
.ai-pending-imgs {
  display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-2);
  padding: 10px 14px 0;
}
.ai-pending-thumb { position: relative; display: inline-flex; }
.ai-pending-thumb img {
  width: 56px; height: 56px; object-fit: cover;
  border-radius: var(--r-sm); border: 1px solid var(--border);
  background: var(--bg-soft);
}
.ai-pending-x {
  position: absolute; top: -7px; right: -7px;
  width: 18px; height: 18px; border-radius: 50%;
  border: 1px solid var(--border); background: var(--bg);
  color: var(--text2); font-size: 10px; line-height: 1;
  cursor: pointer; display: inline-flex; align-items: center; justify-content: center;
  padding: 0;
}
.ai-pending-x:hover { color: #b4442c; border-color: #b4442c; }
.ai-pending-hint { font-size: 11.5px; color: var(--text2); }
/* @选人面板：贴输入区上方，主题变量走色（玄黑可读），窄窗不横滚 */
.mention-btn { font-size: 17px; font-weight: var(--fw-bold); color: var(--text2); }
.mention-panel {
  position: absolute; left: 14px; right: 14px; bottom: calc(100% + 6px); z-index: 5;
  background: var(--bg-soft); border: 1px solid var(--border); border-radius: 14px;
  padding: 6px; box-shadow: var(--shadow-1); max-height: 288px; overflow-y: auto;
  box-sizing: border-box;
}
.mention-empty { padding: 12px; font-size: var(--fs-sm); color: var(--text2); }
.mention-row {
  display: flex; align-items: center; gap: 10px; width: 100%; box-sizing: border-box;
  padding: 8px 10px; border: none; border-radius: 10px; background: transparent;
  color: var(--text1); cursor: pointer; text-align: left; font-family: inherit;
}
.mention-row:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.mention-row.active { background: color-mix(in srgb, var(--brand-1) 18%, transparent); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--brand-1) 45%, transparent); }
.mention-ava {
  width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0; overflow: hidden;
  background: color-mix(in srgb, var(--brand-1) 55%, transparent); color: #fff;
  display: flex; align-items: center; justify-content: center; font-weight: var(--fw-bold); font-size: 13px;
}
.mention-ava img { width: 100%; height: 100%; object-fit: cover; }
.mention-name { font-size: var(--fs-md); font-weight: var(--fw-semi); flex: 0 0 auto; max-width: 45%; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.mention-uname { font-size: var(--fs-sm); color: var(--text2); flex: 1 1 auto; min-width: 0; text-align: right; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.emoji-panel {
  position: absolute; left: 14px; right: 14px; bottom: calc(100% + 6px); z-index: 5;
  background: var(--bg-soft); border: 1px solid var(--border); border-radius: 14px;
  padding: 10px; display: grid; grid-template-columns: repeat(8, 1fr); gap: 2px;
  box-shadow: var(--shadow-1);
}
.emoji-cell {
  border: none; background: transparent; font-size: var(--fs-xl); line-height: 1;
  padding: 7px 0; cursor: pointer; border-radius: var(--r-sm);
}
.emoji-cell:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.chat-input-row {
  /* 右下 AI 球常驻盖角：输入行右侧留位，发送按钮不被球压住点不到 */
  display: flex; gap: 10px; padding: 10px 88px var(--sp-3) 14px; align-items: flex-end;
}
.chat-input {
  flex: 1; padding: 10px 14px; border-radius: 13px; resize: none; max-height: 120px; overflow-y: auto; line-height: 1.5;
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1);
  font-size: 13.5px; font-family: inherit; outline: none; transition: border-color .18s;
}
.chat-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.chat-input::placeholder { color: var(--text2); }
.send-btn {
  padding: 10px var(--sp-6); border-radius: 13px; border: none; cursor: pointer;
  background: linear-gradient(120deg, var(--brand-1), var(--brand-2));
  color: #fff; font-size: 13.5px; font-weight: var(--fw-bold); transition: all .18s;
}
.send-btn:hover { filter: brightness(1.08); }
.send-btn:disabled { opacity: .45; cursor: not-allowed; }

.center.empty { text-align: center; color: var(--text2); font-size: var(--fs-md); padding: 28px var(--sp-4); line-height: 1.7; }
.center.empty.big { font-size: 14px; padding: 80px var(--sp-4); }
.empty-emoji { font-size: 34px; margin-bottom: var(--sp-2); display: flex; justify-content: center; color: var(--text2); opacity: .7; }
.empty-emoji .app-ic { width: 34px; height: 34px; }
.center.empty .sub { font-size: var(--fs-sm); color: var(--text2); opacity: .75; }
.empty-go {
  min-height: 40px;
  display: block; width: fit-content; margin: 18px auto 0; padding: 9px 22px; border-radius: 999px;
  border: none; cursor: pointer; font-size: 13.5px; font-weight: var(--fw-bold);
  background: var(--brand-1); color: #fff;
}

/* 建群/群管理整页 */
.g-page { position: fixed; inset: 0; z-index: 1100; overflow-y: auto; background: var(--bg); padding: var(--page-pad-top, 20px) 16px calc(110px + var(--sab, 0px)); box-sizing: border-box; }
.g-page-inner { max-width: 680px; margin: 0 auto; }
.g-page-head { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; }
.g-page .chat-back { display: inline-flex !important; }
.g-page-head h3 { margin: 0; font-size: var(--fs-lg); color: var(--text1); }
/* 整页列表不限高：须压过下面 .g-pick 的 220px（同权重后写者赢，曾截出半行） */
.g-pick.g-pick-page { max-height: none; }
.g-search { margin-bottom: 10px; }
.g-ann-input { resize: vertical; font-family: inherit; }
.g-ann-bar { display: flex; align-items: center; gap: 7px; padding: 7px 18px; font-size: 12.5px; color: var(--text2); background: color-mix(in srgb, var(--brand-1) 8%, transparent); border-bottom: 1px solid var(--border); }
.g-ann-bar span { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.g-ann-bar .app-ic { width: 14px; height: 14px; flex-shrink: 0; color: var(--brand-1); }
.g-note { font-size: 12.5px; color: var(--text2); line-height: 1.6; margin: 8px 0 0; }
.g-uid { margin-left: 7px; font-size: 12px; color: var(--text2); font-weight: 400; }
.g-foot-left { justify-content: flex-start; }
.g-danger-zone { display: flex; gap: 10px; margin-top: 26px; padding-top: 18px; border-top: 1px solid var(--border); }
.g-modal { position: fixed; inset: 0; background: var(--overlay-bg); z-index: 1200; display: flex; align-items: center; justify-content: center; padding: 20px; }
.g-dialog { width: 420px; max-width: 100%; background: var(--bg-soft); border: 1px solid var(--border); border-radius: var(--r-lg); padding: 20px 22px; box-shadow: var(--shadow-1); box-sizing: border-box; }
.g-dialog h3 { margin: 0 0 14px; font-size: var(--fs-lg); }
.g-input { width: 100%; padding: 9px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--card-bg); color: var(--text1); font-size: 13.5px; box-sizing: border-box; outline: none; }
.g-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.g-label { font-size: 12.5px; color: var(--text2); margin: 14px 0 var(--sp-2); }
.g-pick { max-height: min(44dvh, 360px); overflow-y: auto; display: flex; flex-direction: column; gap: var(--sp-1); }
.g-user {
  display: flex; align-items: center; gap: 10px; padding: var(--sp-2) 10px; border-radius: 10px;
  cursor: pointer; border: 1px solid var(--border); transition: all .15s;
}
.g-user.on { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.g-avatar {
  width: 30px; height: 30px; border-radius: 50%; flex-shrink: 0; overflow: hidden;
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; font-size: var(--fs-md); font-weight: var(--fw-bold);
  display: flex; align-items: center; justify-content: center;
}
.g-avatar img { width: 100%; height: 100%; object-fit: cover; }
.g-uname { flex: 1; font-size: var(--fs-md); color: var(--text1); min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.g-check { color: var(--brand-1); font-weight: var(--fw-xbold); opacity: 0; }
.g-user.on .g-check { opacity: 1; }
.g-foot { display: flex; justify-content: flex-end; gap: 10px; margin-top: var(--sp-4); }
.g-cancel { padding: var(--sp-2) 18px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; }
.g-create { padding: var(--sp-2) 20px; border: none; border-radius: 999px; background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; cursor: pointer; font-weight: var(--fw-semi); }
.g-create:disabled { opacity: .45; cursor: not-allowed; }

/* 细滚动条 */
.msg-list::-webkit-scrollbar, .chat-body::-webkit-scrollbar, .g-pick::-webkit-scrollbar { width: 6px; }
.msg-list::-webkit-scrollbar-thumb, .chat-body::-webkit-scrollbar-thumb, .g-pick::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }

/* 返回列表按钮（仅移动端聊天页显示） */
.chat-back {
  display: none; align-items: center; justify-content: center;
  width: 30px; height: 30px; border-radius: 50%;
  border: none; background: transparent;
  color: var(--text2); cursor: pointer; font-size: var(--fs-base); flex-shrink: 0;
  transition: color .15s;
}
.chat-back:hover { color: var(--brand-1); }

/* 移动端 QQ 式：先会话列表，点入后才是聊天页 */
@media (max-width: 900px) {
  .msg-page {
    grid-template-columns: 1fr;
    height: calc(100vh - 60px);
    min-height: 0;
    max-width: 100%;
    padding: 0;
    gap: 0;
  }
  .msg-list { border-radius: 0; border: none; max-height: none; }
  .msg-divider { display: none; }
  /* 手机端列表用实底：fixed 顶栏同款道理，毛玻璃在安卓 WebView 滚动时抖 */
  .msg-list {
    background: var(--bg);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
    box-shadow: none;
  }
  /* 手机端会话行放大一号，像微信/小红书的消息列表 */
  .m-avatar { width: 44px; height: 44px; font-size: 17px; }
  .m-name { font-size: var(--fs-base); }
  .m-last { font-size: var(--fs-md); }
  .msg-chat { display: none; border-radius: 0; border: none; }
  .msg-page.chatting .msg-list { display: none; }
  .msg-page.chatting .msg-chat { display: flex; }
  /* 进入会话：顶栏已隐藏，但壳层底栏还在（56px+安全区），高度扣掉它，
     否则输入框被挤到屏外/底栏下面点不到 */
  .msg-page.chatting { padding-top: 0; height: calc(100vh - 56px - var(--sab)); height: calc(100dvh - 56px - var(--sab)); }
  .chat-input-row { padding-right: 14px; } /* 手机端 AI 球不在右下，不留位 */
  .chat-back { display: inline-flex; }
  /* 手机端列表头不放回应用按钮：手机端仍用聊天页内的 ← 回列表、系统返回回应用 */
  .head-back { display: none; }
}

/* mobile390-touch：菜单/返回/清空/工具钮手机上够大；chat-title-ellipsis 长昵称单行省略 */
@media (max-width: 768px) {
  .head-btn { min-height: 44px; padding: 8px 10px; }
  .chat-back { min-width: 44px; min-height: 44px; }
  .ch-clear { min-width: 40px; min-height: 40px; }
  .tool-btn { width: 44px; height: 44px; }
  .ch-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 220px; }
  .chat-head .ch-user { min-width: 0; }
  .ch-txt { min-width: 0; }
  .chat-back, .ch-clear { flex-shrink: 0; }
}


.gsearch-row { display: flex; gap: 8px; align-items: stretch; }
.gsearch-input { flex: 1; min-width: 0; }
.gsearch-err { color: var(--danger, #cf3a3a); font-size: 13.5px; line-height: 1.6; }
.gsearch-item { display: flex; flex-direction: column; gap: 3px; width: 100%; box-sizing: border-box; text-align: left; border: none; border-bottom: 1px solid var(--border); background: transparent; color: var(--text1); padding: 11px 4px; cursor: pointer; font: inherit; }
.gsearch-item:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.gsearch-meta { font-size: 12px; color: var(--text2); }
.gsearch-text { font-size: 14.5px; line-height: 1.55; overflow-wrap: anywhere; }
.gsearch-hit { background: rgba(255, 213, 79, .45); color: inherit; font-weight: var(--fw-bold); border-radius: 3px; padding: 0 1px; }

/* 消息菜单/多选转发（五走） */
.msg-more {
  border: none; background: transparent; color: var(--text2); font-size: 13px;
  cursor: pointer; padding: 2px 6px; margin-left: 4px; border-radius: 6px; line-height: 1;
}
.msg-more:hover { color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.chat-row { position: relative; }
.chat-body.selecting { padding-left: 46px; padding-right: 46px; }
.chat-row.selected .bubble { outline: 2px solid var(--brand-1); outline-offset: 1px; }
.chat-row:focus-visible { outline: 2px solid var(--brand-1); outline-offset: 2px; border-radius: 12px; }
.sel-check {
  position: absolute; top: 50%; transform: translateY(-50%);
  width: 22px; height: 22px; border-radius: 50%; flex-shrink: 0;
  border: 1.5px solid var(--text2); background: var(--card-bg); color: #fff;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 13px; font-weight: var(--fw-bold); z-index: 2;
}
.chat-row:not(.mine) .sel-check { left: -30px; }
.chat-row.mine .sel-check { right: -30px; }
.sel-check.on { background: var(--brand-1); border-color: var(--brand-1); }
.sel-check.off { opacity: .35; }
.select-bar {
  display: flex; align-items: center; gap: 10px; padding: 10px 14px;
  border-top: 1px solid var(--border);
  background: color-mix(in srgb, var(--brand-1) 7%, var(--card-bg));
}
.select-count { flex: 1; font-size: var(--fs-sm); color: var(--text1); font-weight: var(--fw-semi); }
.select-btn {
  min-height: 40px; padding: 8px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text1);
  font-size: var(--fs-md); font-weight: var(--fw-semi);
}
.select-btn.primary { border: none; background: linear-gradient(135deg, var(--brand-1), var(--brand-2)); color: #fff; }
.select-btn:disabled { opacity: .45; cursor: not-allowed; }
.fwd-row { width: 100%; text-align: left; font: inherit; background: transparent; }
.fwd-row:disabled { opacity: .55; cursor: default; }
@media (max-width: 768px) {
  .msg-more { min-width: 36px; min-height: 32px; }
  .chat-row:not(.mine) .sel-check { left: -26px; }
  .chat-row.mine .sel-check { right: -26px; }
}
</style>

<template>
  <div class="admin-panel">
    <aside class="ap-side">
      <div class="ap-brand"><AppIcon name="settings" /> {{ $t('知屿管理后台') }}</div>
      <nav class="ap-nav">
        <button v-for="m in visibleMenus" :key="m.id" class="ap-nav-item" :class="{ on: mod === m.id }" :aria-current="mod === m.id ? 'page' : undefined" @click="mod = m.id">
          <AppIcon :name="m.icon" /> {{ $t(m.label) }}
        </button>
      </nav>
      <div class="ap-foot">
        <button class="ap-back" @click="goBack">← {{ $t('返回应用') }}</button>
      </div>
    </aside>

    <div class="ap-main">
      <header class="ap-head">
        <div>
          <h1 class="ap-head-title"><AppIcon v-if="currentMenu" :name="currentMenu.icon" /> {{ $t(currentMenu?.label) }}</h1>
          <p class="ap-head-sub">{{ $t(moduleDesc) }}</p>
        </div>
        <button class="ap-btn sm ghost" :disabled="loading" @click="reloadCurrent">{{ loading ? $t('加载中…') : $t('刷新') }}</button>
      </header>
      <div v-if="loadError && loadErrorMod === mod" class="ap-error" role="alert">
        <span>{{ loadError }}</span>
        <button class="ap-btn sm" @click="reloadCurrent">{{ $t('重新加载') }}</button>
      </div>
      <!-- ── 仪表盘 ── -->
      <section v-if="mod === 'dash'">
        <div class="stat-grid">
          <div class="stat-card"><div class="sc-icon"><AppIcon name="users" /></div><b>{{ stats.users ?? '-' }}</b><span>{{ $t('用户总数') }}</span></div>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="doc" /></div><b>{{ stats.docs ?? '-' }}</b><span>{{ $t('笔记总数') }}</span></div>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="globe" /></div><b>{{ stats.docs_public ?? '-' }}</b><span>{{ $t('公开笔记') }}</span></div>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="bot" /></div><b>{{ stats.ai_usage ?? '-' }}</b><span>{{ $t('AI 使用次数') }}</span></div>
          <button type="button" class="stat-card warn" :class="{ 'no-link': !canSee('audits'), 'has-warn': (stats.audit_pending || 0) > 0 }" :disabled="!canSee('audits')" :aria-label="$t('去审核队列看待审笔记')" @click="mod = 'audits'"><div class="sc-icon"><AppIcon name="search" /></div><b>{{ stats.audit_pending ?? '-' }}</b><span>{{ $t('待审笔记') }}</span></button>
          <button type="button" class="stat-card warn" :class="{ 'has-warn': (stats.feedback_pending || 0) > 0 }" :aria-label="$t('去意见反馈看待处理反馈')" @click="jumpToFeedback()"><div class="sc-icon"><AppIcon name="chat" /></div><b>{{ stats.feedback_pending ?? '-' }}</b><span>{{ $t('待处理反馈') }}</span></button>
          <button type="button" class="stat-card warn" :class="{ 'no-link': !canSee('custompets'), 'has-warn': (stats.custom_pet_pending || 0) > 0 }" :disabled="!canSee('custompets')" :aria-label="$t('去自定义宠物审核')" @click="jumpToCustomPets()"><div class="sc-icon"><AppIcon name="heart" /></div><b>{{ stats.custom_pet_pending ?? '-' }}</b><span>{{ $t('待审自定义宠物') }}</span></button>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="lock" /></div><b>{{ stats.docs_private ?? '-' }}</b><span>{{ $t('私密笔记') }}</span></div>
          <button type="button" class="stat-card warn" :class="{ 'no-link': !canSee('users'), 'has-warn': (stats.banned_users || 0) > 0 }" :disabled="!canSee('users')" :aria-label="$t('去用户管理看已封禁用户')" @click="jumpToBanned()"><div class="sc-icon"><AppIcon name="ban" /></div><b>{{ stats.banned_users ?? '-' }}</b><span>{{ $t('已封禁用户') }}</span></button>
        </div>
        <!-- 近 7 天只留一张图：增长（用户/笔记/AI）与互动（评论/点赞/收藏）切换看。
             原来两张近 7 天图各占一排、再加一张数据分布饼图——饼图与上方统计卡
             完全重复（公开/待审/AI 次数卡上都有），且把笔记数与 AI 次数混在一个
             百分比里没有意义，故删饼图、两图合一，数据一条不丢。 -->
        <div class="chart-pair">
          <div class="trend-card wide">
            <div class="chart-head">
              <h3><AppIcon name="chart" /> {{ $t('近 7 天') }}</h3>
              <div class="filter-seg">
                <button :class="{ on: chartTab === 'growth' }" :aria-pressed="chartTab === 'growth'" @click="chartTab = 'growth'">{{ $t('增长') }}</button>
                <button :class="{ on: chartTab === 'interact' }" :aria-pressed="chartTab === 'interact'" @click="chartTab = 'interact'">{{ $t('互动') }}</button>
              </div>
            </div>
            <div ref="chartRef" class="echart-box tall"></div>
          </div>
          <div class="trend-card">
            <h3><AppIcon name="zap" /> {{ $t('快捷入口') }}</h3>
            <div class="quick-list">
              <button v-if="canSee('audits')" class="quick-item" @click="mod = 'audits'"><AppIcon name="search" /> {{ $t('待审队列（{n}）', { n: stats.audit_pending ?? '-' }) }}</button>
              <button v-if="canSee('users')" class="quick-item" @click="mod = 'users'"><AppIcon name="users" /> {{ $t('用户管理') }}</button>
              <button v-if="canSee('docs')" class="quick-item" @click="mod = 'docs'"><AppIcon name="doc" /> {{ $t('笔记管理') }}</button>
              <button v-if="canSee('codes')" class="quick-item" @click="mod = 'codes'"><AppIcon name="ticket" /> {{ $t('生成兑换码') }}</button>
              <button v-if="canSee('notices')" class="quick-item" @click="mod = 'notices'"><AppIcon name="megaphone" /> {{ $t('发通知') }}</button>
            </div>
          </div>
        </div>
        <div class="dash-bottom">
          <div class="trend-card">
            <h3><AppIcon name="user-plus" /> {{ $t('最新注册') }}</h3>
            <div v-if="!canSee('users')" class="empty-tip">{{ $t('你没有用户管理权限，看不到最新注册。') }}</div>
            <div v-else-if="!loading && !loadErrorHere && !userList.length" class="empty-tip">{{ $t('暂无注册用户') }}</div>
            <button type="button" v-for="u in userList.slice(0, 6)" :key="u.id" class="dash-row clickable" :title="$t('去用户管理里看他')" @click="jumpToUser(u)">
              <span class="dr-name">{{ u.nickname || u.username }}</span>
              <span class="dr-role" :class="u.role">{{ roleLabel(u.role) }}</span>
              <span class="ap-meta">{{ fmtTime(u.created_at) }}</span>
            </button>
          </div>
          <div class="trend-card">
            <h3><AppIcon name="doc" /> {{ $t('最新笔记') }}</h3>
            <div v-if="!canSee('docs')" class="empty-tip">{{ $t('你没有笔记管理权限，看不到最新笔记。') }}</div>
            <div v-else-if="!loading && !loadErrorHere && !docList.length" class="empty-tip">{{ $t('暂无笔记') }}</div>
            <button type="button" v-for="d in docList.slice(0, 6)" :key="d.id" class="dash-row clickable" :title="$t('去笔记管理里看这篇')" @click="jumpToDoc(d)">
              <span class="dr-name ellipsis" :title="d.title">{{ d.title }}</span>
              <span class="ap-meta">{{ d.nickname || d.username || $t('系统') }} · {{ fmtTime(d.updated_at) }}</span>
            </button>
          </div>
        </div>
      </section>

      <!-- ── 用户管理 ── -->
      <section v-else-if="mod === 'users'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="uQuery" class="ap-input" :aria-label="$t('搜索用户名/昵称/邮箱')" :placeholder="$t('搜索用户名/昵称/邮箱')" @keyup.enter="loadUsers(1)" /><button v-if="uQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('users')">✕</button></span>
          <div class="filter-seg">
            <button :class="{ on: uRole === '' }" :aria-pressed="uRole === ''" @click="uRole = ''; loadUsers(1)">{{ $t('全部角色') }}</button>
            <button :class="{ on: uRole === 'admin' }" :aria-pressed="uRole === 'admin'" @click="uRole = 'admin'; loadUsers(1)">{{ $t('站长') }}</button>
            <button :class="{ on: uRole === 'moderator' }" :aria-pressed="uRole === 'moderator'" @click="uRole = 'moderator'; loadUsers(1)">{{ $t('管理员') }}</button>
            <button :class="{ on: uRole === 'user' }" :aria-pressed="uRole === 'user'" @click="uRole = 'user'; loadUsers(1)">{{ $t('用户', { ctx: 'admin' }) }}</button>
          </div>
          <div class="filter-seg">
            <button :class="{ on: uBanned === '' }" :aria-pressed="uBanned === ''" @click="uBanned = ''; loadUsers(1)">{{ $t('全部状态') }}</button>
            <button :class="{ on: uBanned === '0' }" :aria-pressed="uBanned === '0'" @click="uBanned = '0'; loadUsers(1)">{{ $t('正常') }}</button>
            <button :class="{ on: uBanned === '1' }" :aria-pressed="uBanned === '1'" @click="uBanned = '1'; loadUsers(1)">{{ $t('已封禁') }}</button>
          </div>
          <button class="ap-btn" @click="loadUsers(1)">{{ $t('搜索') }}</button>
          <button v-if="uQuery || uRole || uBanned" class="ap-btn sm ghost" @click="clearFilters('users')">{{ $t('清除筛选') }}</button>
        </div>
        <button class="ap-btn sm ghost sel-all-mobile" v-if="!selUsers.count.value && selectableUsers.length" @click="selUsers.toggleAll(selectableUsers)">{{ $t('全选本页') }}</button>
        <div class="batch-bar" v-if="selUsers.count.value">
          <button class="ap-btn sm ghost" :disabled="batchBusy" @click="selUsers.toggleAll(selectableUsers)">{{ selectableUsers.length && selectableUsers.every(u => selUsers.has(u.id)) ? $t('取消全选') : $t('全选本页') }}</button>
          <span class="batch-count">{{ batchBusy && batchProgress ? $t('正在{label} {done}/{total}', { label: $t(batchProgress.label), done: batchProgress.done, total: batchProgress.total }) : $t('已选 {n} 项（翻页保留）', { n: selUsers.count.value }) }}</span>
          <button class="ap-btn sm" :disabled="batchBusy || !selUsers.count.value" @click="batchBanUsers">{{ $t('批量封禁') }}</button>
          <button class="ap-btn sm danger" :disabled="batchBusy || !selUsers.count.value" @click="batchDelUsers">{{ $t('批量删除') }}</button>
          <button class="ap-btn sm ghost" v-if="selUsers.count.value" :disabled="batchBusy" @click="selUsers.clear()">{{ $t('清除选择') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th class="sel-col"><input type="checkbox" :checked="selectableUsers.length > 0 && selectableUsers.every(u => selUsers.has(u.id))" @change="selUsers.toggleAll(selectableUsers)" :aria-label="$t('全选本页')" /></th><th>ID</th><th>{{ $t('用户', { ctx: 'admin' }) }}</th><th>{{ $t('邮箱') }}</th><th>{{ $t('角色') }}</th><th>{{ $t('知屿币') }}</th><th>{{ $t('状态') }}</th><th>{{ $t('注册时间') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-for="u in userList" :key="u.id">
              <td class="sel-cell" :data-label="$t('选择')"><input type="checkbox" :checked="selUsers.has(u.id)" :disabled="!canManageUser(u)" @change="selUsers.toggle(u.id, $event.target.checked, u)" :aria-label="$t('选择用户 {name}', { name: u.username || u.id })" /></td>
              <td data-label="ID">{{ u.id }}</td>
              <td :data-label="$t('用户', { ctx: 'admin' })" class="name-cell" :title="(u.nickname || u.username) + (u.nickname ? ' @' + u.username : '')"><span>{{ u.nickname || u.username }}<span v-if="u.nickname" class="ap-meta"> @{{ u.username }}</span></span></td>
              <td :data-label="$t('邮箱')" class="ellipsis" :title="u.email || ''">{{ u.email || '—' }}</td>
              <td :data-label="$t('角色')"><span class="role-tag" :class="u.role">{{ roleLabel(u.role) }}</span></td>
              <td :data-label="$t('知屿币')">{{ u.points }}</td>
              <td :data-label="$t('状态')"><span :class="u.banned ? 'st-bad' : 'st-ok'"><AppIcon :name="u.banned ? 'x' : 'check'" /> {{ u.banned ? $t('已封禁') : $t('正常') }}</span></td>
              <td :data-label="$t('注册时间')">{{ fmtTime(u.created_at) }}</td>
              <td class="ops">
                <button v-if="!u.banned && canManageUser(u)" class="ap-btn sm danger" :disabled="opsBusy.has('u' + u.id)" :aria-label="$t('封禁{name}', { name: u.nickname || u.username })" @click="banUser(u)">{{ $t('封禁') }}</button>
                <button v-if="u.banned && canManageUser(u)" class="ap-btn sm" :disabled="opsBusy.has('u' + u.id)" :aria-label="$t('解封{name}', { name: u.nickname || u.username })" @click="unbanUser(u)">{{ $t('解封') }}</button>
                <button v-if="u.role !== 'admin' && canSee('coins')" class="ap-btn sm" :aria-label="$t('给{name}发币', { name: u.nickname || u.username })" @click="openCoinFor(u)">{{ $t('发币') }}</button>
                <button v-if="u.role !== 'admin'" class="ap-btn sm" :aria-label="$t('更多操作：{name}', { name: u.nickname || u.username })" @click.stop="toggleMore(u, $event)">{{ $t('更多') }}</button>
                <span v-if="u.role === 'admin' && !u.banned" class="ap-meta">—</span>
              </td>
            </tr>
            <tr v-if="!loading && !loadErrorHere && !userList.length"><td colspan="9" class="empty-tip">{{ $t('没有符合条件的用户，换个关键词试试。') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="userTotal > 20">
          <button class="ap-btn sm" :disabled="loading || uPage <= 1" @click="loadUsers(uPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ uPage }} / {{ Math.ceil(userTotal / 20) }} · {{ $t('共 {n} 条', { n: userTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || uPage >= Math.ceil(userTotal / 20)" @click="loadUsers(uPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 笔记管理 ── -->
      <section v-else-if="mod === 'docs'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="dQuery" class="ap-input" :aria-label="$t('搜索标题/作者')" :placeholder="$t('搜索标题/作者')" @keyup.enter="loadDocs(1)" /><button v-if="dQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('docs')">✕</button></span>
          <div class="filter-seg">
            <button :class="{ on: dVis === '' }" :aria-pressed="dVis === ''" @click="dVis = ''; loadDocs(1)">{{ $t('全部') }}</button>
            <button :class="{ on: dVis === 'public' }" :aria-pressed="dVis === 'public'" @click="dVis = 'public'; loadDocs(1)">{{ $t('公开') }}</button>
            <button :class="{ on: dVis === 'private' }" :aria-pressed="dVis === 'private'" @click="dVis = 'private'; loadDocs(1)">{{ $t('私密') }}</button>
            <button :class="{ on: dVis === 'unlisted' }" :aria-pressed="dVis === 'unlisted'" @click="dVis = 'unlisted'; loadDocs(1)">{{ $t('链接可见') }}</button>
          </div>
          <div class="filter-seg">
            <button :class="{ on: dAudit === '' }" :aria-pressed="dAudit === ''" @click="dAudit = ''; loadDocs(1)">{{ $t('全部审核') }}</button>
            <button :class="{ on: dAudit === 'pending' }" :aria-pressed="dAudit === 'pending'" @click="dAudit = 'pending'; loadDocs(1)">{{ $t('待审') }}</button>
            <button :class="{ on: dAudit === 'approved' }" :aria-pressed="dAudit === 'approved'" @click="dAudit = 'approved'; loadDocs(1)">{{ $t('通过') }}</button>
            <button :class="{ on: dAudit === 'blocked' }" :aria-pressed="dAudit === 'blocked'" @click="dAudit = 'blocked'; loadDocs(1)">{{ $t('拒绝') }}</button>
          </div>
          <button class="ap-btn" @click="loadDocs(1)">{{ $t('搜索') }}</button>
          <button v-if="dQuery || dVis || dAudit" class="ap-btn sm ghost" @click="clearFilters('docs')">{{ $t('清除筛选') }}</button>
        </div>
        <button class="ap-btn sm ghost sel-all-mobile" v-if="!selDocs.count.value && docList.length" @click="selDocs.toggleAll(docList)">{{ $t('全选本页') }}</button>
        <div class="batch-bar" v-if="selDocs.count.value">
          <button class="ap-btn sm ghost" :disabled="batchBusy" @click="selDocs.toggleAll(docList)">{{ docList.length > 0 && docList.every(d => selDocs.has(d.id)) ? $t('取消全选') : $t('全选本页') }}</button>
          <span class="batch-count">{{ batchBusy && batchProgress ? $t('正在{label} {done}/{total}', { label: $t(batchProgress.label), done: batchProgress.done, total: batchProgress.total }) : $t('已选 {n} 项（翻页保留）', { n: selDocs.count.value }) }}</span>
          <button class="ap-btn sm" :disabled="batchBusy || !selDocs.count.value" @click="batchUnpublishDocs">{{ $t('批量下架') }}</button>
          <button class="ap-btn sm danger" :disabled="batchBusy || !selDocs.count.value" @click="batchDelDocs">{{ $t('批量删除') }}</button>
          <button class="ap-btn sm ghost" v-if="selDocs.count.value" :disabled="batchBusy" @click="selDocs.clear()">{{ $t('清除选择') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th class="sel-col"><input type="checkbox" :checked="docList.length > 0 && docList.every(d => selDocs.has(d.id))" @change="selDocs.toggleAll(docList)" :aria-label="$t('全选本页')" /></th><th>ID</th><th>{{ $t('标题') }}</th><th>{{ $t('作者') }}</th><th>{{ $t('可见性') }}</th><th>{{ $t('审核') }}</th><th>{{ $t('更新时间') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-for="d in docList" :key="d.id">
              <td class="sel-cell" :data-label="$t('选择')"><input type="checkbox" :checked="selDocs.has(d.id)" @change="selDocs.toggle(d.id, $event.target.checked, d)" :aria-label="$t('选择笔记 {title}', { title: d.title || d.id })" /></td>
              <td data-label="ID">{{ d.id }}</td>
              <td :data-label="$t('标题')" class="ellipsis" :title="d.title">{{ d.title }}</td>
              <td :data-label="$t('作者')" class="name-cell" :title="d.nickname || d.username || ''">{{ d.nickname || d.username || $t('系统') }}</td>
              <td :data-label="$t('可见性')">{{ visLabel(d.visibility) }}</td>
              <td :data-label="$t('审核')"><span class="audit-tag" :class="d.audit_status">{{ auditLabel(d.audit_status) }}</span></td>
              <td :data-label="$t('更新时间')">{{ fmtTime(d.updated_at) }}</td>
              <td class="ops">
                <button class="ap-btn sm" :aria-label="$t('预览《{title}》', { title: d.title })" @click="previewDoc(d)">{{ $t('预览') }}</button>
                <button v-if="d.visibility !== 'private'" class="ap-btn sm" :disabled="opsBusy.has('d' + d.id)" :aria-label="$t('下架《{title}》', { title: d.title })" @click="unpublishDoc(d)">{{ $t('下架') }}</button>
                <button class="ap-btn sm danger" :disabled="opsBusy.has('d' + d.id)" :aria-label="$t('删除《{title}》', { title: d.title })" @click="delDoc(d)">{{ $t('删除') }}</button>
              </td>
            </tr>
            <tr v-if="!loading && !loadErrorHere && !docList.length"><td colspan="8" class="empty-tip">{{ $t('没有符合条件的笔记，换个筛选试试。') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="docTotal > 20">
          <button class="ap-btn sm" :disabled="loading || dPage <= 1" @click="loadDocs(dPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ dPage }} / {{ Math.ceil(docTotal / 20) }} · {{ $t('共 {n} 条', { n: docTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || dPage >= Math.ceil(docTotal / 20)" @click="loadDocs(dPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 审核队列 ── -->
      <section v-else-if="mod === 'audits'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="aQuery" class="ap-input" :aria-label="$t('搜索标题/作者')" :placeholder="$t('搜索标题/作者')" @keyup.enter="loadAudits(1)" /><button v-if="aQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('audits')">✕</button></span>
          <button class="ap-btn" @click="loadAudits(1)">{{ $t('搜索') }}</button>
        </div>
        <button class="ap-btn sm ghost sel-all-mobile" v-if="!selAudits.count.value && auditList.length" @click="selAudits.toggleAll(auditList)">{{ $t('全选本页') }}</button>
        <div class="batch-bar" v-if="selAudits.count.value">
          <button class="ap-btn sm ghost" :disabled="batchBusy" @click="selAudits.toggleAll(auditList)">{{ auditList.length > 0 && auditList.every(a => selAudits.has(a.id)) ? $t('取消全选') : $t('全选本页') }}</button>
          <span class="batch-count">{{ batchBusy && batchProgress ? $t('正在{label} {done}/{total}', { label: $t(batchProgress.label), done: batchProgress.done, total: batchProgress.total }) : $t('已选 {n} 项（翻页保留）', { n: selAudits.count.value }) }}</span>
          <button class="ap-btn sm" :disabled="batchBusy || !selAudits.count.value" @click="batchApproveAudits">{{ $t('批量通过') }}</button>
          <button class="ap-btn sm danger" :disabled="batchBusy || !selAudits.count.value" @click="batchRejectAudits">{{ $t('批量拒绝') }}</button>
          <button class="ap-btn sm ghost" v-if="selAudits.count.value" :disabled="batchBusy" @click="selAudits.clear()">{{ $t('清除选择') }}</button>
        </div>
        <div v-if="rejectState?.kind === 'batch' && selAudits.count.value" class="reject-panel">
          <b>{{ $t('批量拒绝所选 {n} 篇', { n: selAudits.count.value }) }}</b>
          <p class="ap-meta">{{ $t('对象：{names}。拒绝后转为私密，理由会通知作者。', { names: batchNames(selAudits.items()) }) }}</p>
          <textarea v-model="rejectState.reason" class="ap-input w100" rows="2" maxlength="500" :aria-label="$t('拒绝原因（将记录并通知，应用于全部所选）')" :placeholder="$t('拒绝原因（将记录并通知，应用于全部所选）')"></textarea>
          <p v-if="rejectState.error" class="prompt-error" role="alert">{{ rejectState.error }}</p>
          <div class="audit-ops">
            <button class="ap-btn sm ghost" @click="rejectState = null">{{ $t('取消') }}</button>
            <button class="ap-btn sm danger" :disabled="batchBusy" @click="submitReject">{{ $t('确认批量拒绝') }}</button>
          </div>
        </div>
        <div v-if="!loading && !loadErrorHere && !auditList.length" class="empty-tip"><AppIcon name="check" /> {{ aQuery ? $t('没有符合条件的待审笔记，换个关键词试试。') : $t('暂无待审笔记') }}</div>
        <div v-for="a in auditList" :key="a.id" class="audit-card">
          <div class="audit-head">
            <input type="checkbox" class="card-check" :checked="selAudits.has(a.id)" @change="selAudits.toggle(a.id, $event.target.checked, a)" :aria-label="$t('选择待审笔记 {title}', { title: a.title || a.id })" />
            <b>{{ a.title }}</b>
            <span class="ap-meta">{{ a.nickname || a.username || $t('系统') }} · {{ fmtTime(a.updated_at) }}</span>
          </div>
          <p class="audit-content">{{ a.content }}</p>
          <div class="audit-ops">
            <button class="ap-btn sm" :disabled="opsBusy.has('a' + a.id)" :aria-label="$t('通过审核《{title}》', { title: a.title })" @click="approveAudit(a)"><AppIcon name="check" /> {{ $t('通过') }}</button>
            <button class="ap-btn sm ghost danger" :disabled="opsBusy.has('a' + a.id)" :aria-label="$t('拒绝审核《{title}》', { title: a.title })" @click="rejectAudit(a)"><AppIcon name="ban" /> {{ $t('拒绝') }}</button>
            <button class="ap-btn sm ghost" :aria-label="$t('预览全文《{title}》', { title: a.title })" @click="previewDoc(a)">{{ $t('预览全文') }}</button>
          </div>
          <div v-if="rejectState?.kind === 'audit' && rejectState.id === a.id" class="reject-panel">
            <b>{{ $t('拒绝「{title}」的原因', { title: a.title }) }}</b>
            <textarea v-model="rejectState.reason" class="ap-input w100" rows="2" maxlength="500" :aria-label="$t('拒绝原因（将记录并通知）')" :placeholder="$t('违规内容（将记录并通知）')"></textarea>
            <p v-if="rejectState.error" class="prompt-error" role="alert">{{ rejectState.error }}</p>
            <div class="audit-ops">
              <button class="ap-btn sm ghost" @click="rejectState = null">{{ $t('取消') }}</button>
              <button class="ap-btn sm danger" :disabled="opsBusy.has('a' + a.id)" @click="submitReject">{{ $t('确认拒绝') }}</button>
            </div>
          </div>
        </div>
        <div class="page-bar" v-if="auditTotal > 20">
          <button class="ap-btn sm" :disabled="loading || aPage <= 1" @click="loadAudits(aPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ aPage }} / {{ Math.ceil(auditTotal / 20) }} · {{ $t('共 {n} 条', { n: auditTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || aPage >= Math.ceil(auditTotal / 20)" @click="loadAudits(aPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── AI 每日摘要 ── -->
      <section v-else-if="mod === 'digests'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="dgQuery" class="ap-input" :aria-label="$t('搜索摘要内容或日期')" :placeholder="$t('搜索摘要内容或日期')" @keyup.enter="runLoad('digests', () => loadDigests(1))" /><button v-if="dgQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('digests')">✕</button></span>
          <button class="ap-btn" @click="runLoad('digests', () => loadDigests(1))">{{ $t('搜索') }}</button>
        </div>
        <div v-for="dg in digestList" :key="dg.id" class="digest-card">
          <div class="digest-head"><b><AppIcon name="calendar" /> {{ dg.digest_date }}</b><span class="ap-meta">{{ fmtTime(dg.created_at) }}</span></div>
          <p class="digest-body" :class="{ expanded: dgExpand === dg.id }">{{ dg.summary }}</p>
          <button v-if="(dg.summary || '').length > 220" class="ap-btn sm ghost" @click="dgExpand = dgExpand === dg.id ? null : dg.id">{{ dgExpand === dg.id ? $t('收起') : $t('展开全文') }}</button>
        </div>
        <div v-if="!loading && !loadErrorHere && !digestList.length" class="empty-tip">{{ dgQuery ? $t('没有符合条件的摘要，换个关键词试试。') : $t('暂无每日摘要，每天自动生成的站内摘要会到这里。') }}</div>
        <div class="page-bar" v-if="digestTotal > 20">
          <button class="ap-btn sm" :disabled="loading || dgPage <= 1" @click="loadDigests(dgPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ dgPage }} / {{ Math.ceil(digestTotal / 20) }} · {{ $t('共 {n} 条', { n: digestTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || dgPage >= Math.ceil(digestTotal / 20)" @click="loadDigests(dgPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 评论管理 ── -->
      <section v-else-if="mod === 'comments'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="cQuery" class="ap-input" :aria-label="$t('搜索评论内容/评论者')" :placeholder="$t('搜索评论内容/评论者')" @keyup.enter="loadComments(1)" /><button v-if="cQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('comments')">✕</button></span>
          <button class="ap-btn" @click="loadComments(1)">{{ $t('搜索') }}</button>
        </div>
        <button class="ap-btn sm ghost sel-all-mobile" v-if="!selComments.count.value && commentList.length" @click="selComments.toggleAll(commentList)">{{ $t('全选本页') }}</button>
        <div class="batch-bar" v-if="selComments.count.value">
          <button class="ap-btn sm ghost" :disabled="batchBusy" @click="selComments.toggleAll(commentList)">{{ commentList.length > 0 && commentList.every(c => selComments.has(c.id)) ? $t('取消全选') : $t('全选本页') }}</button>
          <span class="batch-count">{{ batchBusy && batchProgress ? $t('正在{label} {done}/{total}', { label: $t(batchProgress.label), done: batchProgress.done, total: batchProgress.total }) : $t('已选 {n} 项（翻页保留）', { n: selComments.count.value }) }}</span>
          <button class="ap-btn sm danger" :disabled="batchBusy || !selComments.count.value" @click="batchDelComments">{{ $t('批量删除') }}</button>
          <button class="ap-btn sm ghost" v-if="selComments.count.value" :disabled="batchBusy" @click="selComments.clear()">{{ $t('清除选择') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th class="sel-col"><input type="checkbox" :checked="commentList.length > 0 && commentList.every(c => selComments.has(c.id))" @change="selComments.toggleAll(commentList)" :aria-label="$t('全选本页')" /></th><th>ID</th><th>{{ $t('评论内容') }}</th><th>{{ $t('用户', { ctx: 'admin' }) }}</th><th>{{ $t('所属笔记') }}</th><th>{{ $t('时间') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-for="c in commentList" :key="c.id">
              <td class="sel-cell" :data-label="$t('选择')"><input type="checkbox" :checked="selComments.has(c.id)" @change="selComments.toggle(c.id, $event.target.checked, c)" :aria-label="$t('选择评论 {text}', { text: String(c.content || '').slice(0, 20) })" /></td>
              <td data-label="ID">{{ c.id }}</td>
              <td :data-label="$t('评论内容')" :class="cExpand === c.id ? 'notice-full' : 'ellipsis'" style="max-width:320px" tabindex="0" role="button" :aria-expanded="cExpand === c.id" :aria-label="(cExpand === c.id ? $t('收起评论全文') : $t('展开评论全文'))" :title="cExpand === c.id ? '' : $t('点一下看全文')" @click="cExpand = cExpand === c.id ? null : c.id" @keydown.enter.prevent.self="cExpand = cExpand === c.id ? null : c.id" @keydown.space.prevent.self="cExpand = cExpand === c.id ? null : c.id">{{ c.content }}</td>
              <td :data-label="$t('用户', { ctx: 'admin' })" class="name-cell" :title="c.nickname || c.username || ''">{{ c.nickname || c.username || '—' }}</td>
              <td :data-label="$t('所属笔记')" class="ellipsis">
                <span v-if="c.doc_gone" class="ap-meta">{{ c.doc_title || '—' }}{{ $t('（笔记已删除）') }}</span>
                <button v-else type="button" class="ap-link-btn" @click="previewDoc({ id: c.doc_id, title: c.doc_title, visibility: c.doc_visibility })">{{ c.doc_title || '—' }}<span v-if="c.doc_visibility === 'private'" class="role-tag user">{{ $t('私密笔记') }}</span><span v-else-if="c.doc_visibility === 'unlisted'" class="role-tag user">{{ $t('链接可见') }}</span></button>
              </td>
              <td :data-label="$t('时间')">{{ fmtTime(c.created_at) }}</td>
              <td class="ops"><button class="ap-btn sm danger" :disabled="opsBusy.has('c' + c.id)" :aria-label="$t('删除{name}的评论', { name: c.nickname || c.username || $t('用户', { ctx: 'admin' }) })" @click="delComment(c)">{{ $t('删除') }}</button></td>
            </tr>
            <tr v-if="!loading && !loadErrorHere && !commentList.length"><td colspan="7" class="empty-tip">{{ $t('没有符合条件的评论。') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="commentTotal > 20">
          <button class="ap-btn sm" :disabled="loading || cPage <= 1" @click="loadComments(cPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ cPage }} / {{ Math.ceil(commentTotal / 20) }} · {{ $t('共 {n} 条', { n: commentTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || cPage >= Math.ceil(commentTotal / 20)" @click="loadComments(cPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 知屿币 ── -->
      <section v-else-if="mod === 'coins'">
        <div class="form-card">
          <h3>{{ coinMode === 'deduct' ? $t('扣除用户知屿币') : $t('给用户发放知屿币') }}</h3>
          <div class="coin-mode" role="tablist" :aria-label="$t('发放或扣除')">
            <button type="button" class="ap-btn sm" :class="{ ghost: coinMode !== 'grant' }" :disabled="granting" @click="coinMode = 'grant'">{{ $t('发放') }}</button>
            <button type="button" class="ap-btn sm" :class="{ ghost: coinMode !== 'deduct' }" :disabled="granting" @click="coinMode = 'deduct'">{{ $t('扣除') }}</button>
          </div>
          <div class="form-row">
            <div class="ap-field coin-user-field"><span>{{ $t('选用户') }}</span><div class="user-pick">
              <input v-model="coinUserQ" class="ap-input" :aria-label="$t('搜索用户（用户名/昵称）')" :placeholder="$t('搜索用户（用户名/昵称）')" @input="onCoinQueryInput" @focus="userSelOpen.coin = true" @blur="closeCoinSelSoon" />
              <div v-if="userSelOpen.coin && coinUserQ.trim() && !coinSel" class="user-sel">
                <div v-for="u in coinUserResults" :key="u.id" class="user-sel-item" @mousedown.prevent="pickUser('coin', u)">{{ u.nickname || u.username }} · {{ u.username }}</div>
                <div v-if="coinSearchState === 'searching'" class="user-sel-item muted">{{ $t('正在找…') }}</div>
                <div v-else-if="coinSearchState === 'empty'" class="user-sel-item muted">{{ $t('没有找到这个用户，换个名字试试') }}</div>
                <div v-else-if="coinSearchState === 'error'" class="user-sel-item muted">{{ $t('搜索没成功，检查网络后再打一次') }}</div>
              </div>
            </div></div>
            <label class="ap-field"><span>{{ $t('数量') }}</span><input v-model.number="coinAmount" class="ap-input" type="number" min="1" max="100000" :aria-label="$t('数量（≥1）')" :placeholder="$t('数量（≥1）')" /></label>
            <label class="ap-field"><span>{{ $t('备注', { ctx: 'coin' }) }}</span><input v-model="coinNote" class="ap-input" :aria-label="coinMode === 'deduct' ? $t('备注（必填，会通知用户）') : $t('备注（可选，会通知用户）')" maxlength="200" :placeholder="coinMode === 'deduct' ? $t('备注必填：写清为什么扣，会通知用户') : $t('备注（可选，会通知用户，最多200字）')" /></label>
            <button class="ap-btn" :disabled="granting" @click="grantCoins">{{ granting ? (coinMode === 'deduct' ? $t('扣除中…') : $t('发放中…')) : (coinMode === 'deduct' ? $t('扣除') : $t('发放')) }}</button>
          </div>
          <p v-if="coinSel" class="ap-picked">{{ coinMode === 'deduct' ? $t('已选：{name}（改搜索框会取消选择，避免扣错人）', { name: coinSel.name }) : $t('已选：{name}（改搜索框会取消选择，避免发错人）', { name: coinSel.name }) }}</p>
        </div>
        <h3 class="ap-sec">{{ $t('全站知屿币流水') }}</h3>
        <div class="toolbar">
          <span class="ap-search"><input v-model="coinQuery" class="ap-input" :aria-label="$t('按用户搜知屿币流水')" :placeholder="$t('按用户搜流水（用户名/昵称）')" @keyup.enter="loadCoins(1)" /><button v-if="coinQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('coins')">✕</button></span>
          <div class="filter-seg" role="group" :aria-label="$t('按类型筛流水')">
            <button :class="{ on: coinReason === '' }" :aria-pressed="coinReason === ''" @click="coinReason = ''; loadCoins(1)">{{ $t('全部类型') }}</button>
            <button v-for="o in coinReasonOptions" :key="o.value" :class="{ on: coinReason === o.value }" :aria-pressed="coinReason === o.value" @click="coinReason = o.value; loadCoins(1)">{{ $t(o.label) }}</button>
          </div>
          <button class="ap-btn" @click="loadCoins(1)">{{ $t('搜索') }}</button>
          <button v-if="coinQuery || coinReason" class="ap-btn sm ghost" @click="clearFilters('coins')">{{ $t('清除筛选') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>{{ $t('用户', { ctx: 'admin' }) }}</th><th>{{ $t('类型') }}</th><th>{{ $t('数量') }}</th><th>{{ $t('时间') }}</th></tr></thead>
          <tbody>
            <tr v-if="!loading && !loadErrorHere && !coinLogs.length"><td colspan="5" class="empty-tip">{{ coinQuery || coinReason ? $t('没有符合条件的流水，换个用户或类型试试。') : $t('还没有知屿币流水。') }}</td></tr>
            <tr v-for="l in coinLogs" :key="l.id">
              <td data-label="ID">{{ l.id }}</td>
              <td :data-label="$t('用户', { ctx: 'admin' })" class="name-cell" :title="l.nickname || l.username || ''">{{ l.nickname || l.username || l.user_id }}</td>
              <td :data-label="$t('类型')">{{ $t(l.label || $t('知屿币变动')) }}</td>
              <td :data-label="$t('数量')" :class="l.delta >= 0 ? 'coin-plus' : 'coin-minus'">{{ l.delta >= 0 ? '+' : '' }}{{ l.delta }}</td>
              <td :data-label="$t('时间')">{{ fmtTime(l.created_at) }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="coinTotal > 20">
          <button class="ap-btn sm" :disabled="loading || coinPage <= 1" @click="loadCoins(coinPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ coinPage }} / {{ Math.ceil(coinTotal / 20) }} · {{ $t('共 {n} 条', { n: coinTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || coinPage >= Math.ceil(coinTotal / 20)" @click="loadCoins(coinPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 兑换码 ── -->
      <section v-else-if="mod === 'codes'">
        <div class="form-card">
          <h3>{{ $t('批量生成兑换码') }}</h3>
          <div class="form-row">
            <label class="ap-field"><span>{{ $t('面值（知屿币）') }}</span><input v-model.number="codeAmount" class="ap-input" type="number" min="1" max="100000" /></label>
            <label class="ap-field"><span>{{ $t('数量（1-200）') }}</span><input v-model.number="codeCount" class="ap-input" type="number" min="1" max="200" /></label>
            <label class="ap-field"><span>{{ $t('有效期天数（0=永久）') }}</span><input v-model.number="codeDays" class="ap-input" type="number" min="0" max="3650" /></label>
            <button class="ap-btn" :disabled="genning" @click="genCodes">{{ genning ? $t('生成中…') : $t('生成') }}</button>
          </div>
          <div v-if="newCodes.length" class="code-box">
            <div class="code-box-head">{{ $t('新生成的兑换码（用户可在商城页兑换）') }}</div>
            <div class="code-list">
              <button v-for="c in newCodes" :key="c" type="button" class="code-chip" :title="$t('点一下复制')" @click="copyCode(c)">{{ c }}</button>
            </div>
            <button class="ap-btn sm ghost" @click="copyAllCodes">{{ $t('复制全部') }}</button>
          </div>
        </div>
        <div class="toolbar">
          <span class="ap-search"><input v-model="codeQuery" class="ap-input" :aria-label="$t('搜索兑换码/使用者')" :placeholder="$t('搜索兑换码/使用者')" @keyup.enter="loadCodes(1)" /><button v-if="codeQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('codes')">✕</button></span>
          <div class="filter-seg">
            <button :class="{ on: codeStatusFilter === '' }" :aria-pressed="codeStatusFilter === ''" @click="codeStatusFilter = ''; loadCodes(1)">{{ $t('全部') }}</button>
            <button :class="{ on: codeStatusFilter === 'unused' }" :aria-pressed="codeStatusFilter === 'unused'" @click="codeStatusFilter = 'unused'; loadCodes(1)">{{ $t('待使用') }}</button>
            <button :class="{ on: codeStatusFilter === 'used' }" :aria-pressed="codeStatusFilter === 'used'" @click="codeStatusFilter = 'used'; loadCodes(1)">{{ $t('已使用') }}</button>
            <button :class="{ on: codeStatusFilter === 'expired' }" :aria-pressed="codeStatusFilter === 'expired'" @click="codeStatusFilter = 'expired'; loadCodes(1)">{{ $t('已过期') }}</button>
          </div>
          <button class="ap-btn" @click="loadCodes(1)">{{ $t('搜索') }}</button>
          <button v-if="codeQuery || codeStatusFilter" class="ap-btn sm ghost" @click="clearFilters('codes')">{{ $t('清除筛选') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>{{ $t('兑换码') }}</th><th>{{ $t('面值') }}</th><th>{{ $t('状态') }}</th><th>{{ $t('使用者') }}</th><th>{{ $t('有效期') }}</th><th>{{ $t('生成时间') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-if="!loading && !loadErrorHere && !codeList.length"><td colspan="8" class="empty-tip">{{ codeQuery || codeStatusFilter ? $t('没有符合条件的兑换码，换个筛选试试。') : $t('还没有兑换码，在上方批量生成。') }}</td></tr>
            <tr v-for="cd in codeList" :key="cd.id">
              <td data-label="ID">{{ cd.id }}</td>
              <td :data-label="$t('兑换码')" class="mono">{{ cd.code }}</td>
              <td :data-label="$t('面值')">{{ cd.amount }}</td>
              <td :data-label="$t('状态')"><span :class="codeStatus(cd).cls"><AppIcon v-if="cd.used_by" name="check" /> {{ $t(codeStatus(cd).label) }}</span></td>
              <td :data-label="$t('使用者')" class="name-cell" :title="cd.used_username || ''">{{ cd.used_username || '—' }}</td>
              <td :data-label="$t('有效期')">{{ cd.expires_at ? $t('{date} 前', { date: String(cd.expires_at).slice(0, 10) }) : $t('永久有效') }}</td>
              <td :data-label="$t('生成时间')">{{ fmtTime(cd.created_at) }}</td>
              <td class="ops"><button v-if="!cd.used_by && codeStatus(cd).label !== '已过期'" class="ap-btn sm danger" :disabled="opsBusy.has('code' + cd.id)" :aria-label="$t('作废兑换码 {code}', { code: cd.code })" @click="revokeCode(cd)">{{ $t('作废') }}</button><span v-else class="ap-meta">{{ cd.used_by ? $t('已兑换') : $t('已过期') }}</span></td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="codeTotal > 20">
          <button class="ap-btn sm" :disabled="loading || codePage <= 1" @click="loadCodes(codePage - 1)">{{ $t('上一页') }}</button>
          <span>{{ codePage }} / {{ Math.ceil(codeTotal / 20) }} · {{ $t('共 {n} 条', { n: codeTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || codePage >= Math.ceil(codeTotal / 20)" @click="loadCodes(codePage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 通知 ── -->
      <section v-else-if="mod === 'notices'">
        <div class="form-card">
          <div class="form-row">
            <VisibilitySelect v-model="noticeTarget" :options="noticeTargetOptions" class="ap-vis" />
            <div v-if="noticeTarget === 'one'" class="user-pick">
              <button class="ap-btn" :aria-expanded="userPickOpen" @click="openUserPick">{{ userPickOpen ? $t('收起选人') : $t('选择用户，可多选') }}{{ $t('（已选 {n}）', { n: noticeSelList.length }) }}</button>
              <div v-if="noticeSelList.length" class="user-picked-list">
                <span v-for="s in noticeSelList" :key="s.id" class="user-picked">{{ $t('已选：{name}', { name: s.name }) }}<button class="up-clear" type="button" :aria-label="$t('取消选择{name}', { name: s.name })" @click="noticeSelList = noticeSelList.filter(x => x.id !== s.id)">✕</button></span>
              </div>
            </div>
          </div>
          <div v-if="noticeTarget === 'one' && userPickOpen" class="pick-panel">
            <b>{{ $t('选择通知用户（可多选）') }}</b>
            <span class="ap-search w100"><input v-model="pickQ" class="ap-input w100" :aria-label="$t('搜索用户名/昵称（可选，不搜就翻列表）')" :placeholder="$t('搜索用户名/昵称（可选，不搜就翻列表）')" @input="loadPickUsers(1)" /><button v-if="pickQ" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('pick')">✕</button></span>
            <div class="pick-list">
              <label v-for="u in pickUsers" :key="u.id" class="pick-item">
                <input type="checkbox" :checked="noticeSelList.some(x => x.id === u.id)" @change="toggleNoticeUser(u, $event.target.checked)" />
                <span>{{ u.nickname || u.username }} · {{ u.username }}</span>
              </label>
              <div v-if="pickError" class="empty-tip">{{ pickError }} <button class="ap-btn sm" @click="loadPickUsers(pickPage)">{{ $t('重试') }}</button></div>
              <div v-else-if="!pickUsers.length" class="empty-tip">{{ pickQ ? $t('没有找到符合的用户，换个关键词试试。') : $t('暂无用户') }}</div>
            </div>
            <div class="page-bar">
              <button class="ap-btn sm" :disabled="pickPage <= 1" @click="loadPickUsers(pickPage - 1)">{{ $t('上一页') }}</button>
              <span>{{ pickPage }} / {{ Math.max(1, Math.ceil(pickTotal / 20)) }} · {{ $t('已选 {n}', { n: noticeSelList.length }) }}</span>
              <button class="ap-btn sm" :disabled="pickPage >= Math.max(1, Math.ceil(pickTotal / 20))" @click="loadPickUsers(pickPage + 1)">{{ $t('下一页') }}</button>
            </div>
          </div>
          <div class="form-row">
            <input v-model="noticeTitle" class="ap-input" maxlength="100" :aria-label="$t('标题（默认：系统通知，最多100字）')" :placeholder="$t('标题（默认：系统通知，最多100字）')" />
          </div>
          <div class="form-row">
            <textarea v-model="noticeContent" class="ap-input ta" maxlength="2000" :aria-label="$t('通知内容（最多2000字）')" :placeholder="$t('通知内容（最多2000字）')"></textarea>
          </div>
          <button class="ap-btn" :disabled="sendingNotice" @click="sendNotice">{{ sendingNotice ? $t('发送中…') : $t('发送通知') }}</button>
        </div>
        <h3 class="ap-sec"><AppIcon name="list" /> {{ $t('历史通知') }}</h3>
        <div class="toolbar">
          <span class="ap-search"><input v-model="noticeQuery" class="ap-input" :aria-label="$t('搜索历史通知标题/内容')" :placeholder="$t('搜索历史通知标题/内容')" @keyup.enter="loadNoticeHistory(1)" /><button v-if="noticeQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('notices')">✕</button></span>
          <button class="ap-btn" @click="loadNoticeHistory(1)">{{ $t('搜索') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>{{ $t('时间') }}</th><th>{{ $t('标题') }}</th><th>{{ $t('内容摘要') }}</th><th>{{ $t('发给') }}</th></tr></thead>
          <tbody>
            <tr v-for="h in noticeHistory" :key="h.id">
              <td :data-label="$t('时间')" class="nowrap">{{ fmtTime(h.created_at) }}</td>
              <td :data-label="$t('标题')" class="ellipsis" style="max-width:180px" :title="h.title">{{ h.title }}</td>
              <td :data-label="$t('内容摘要')" :class="noticeExpand === h.id ? 'notice-full' : 'ellipsis'" style="max-width:320px" tabindex="0" role="button" :aria-expanded="noticeExpand === h.id" :aria-label="noticeExpand === h.id ? $t('收起通知全文：{title}', { title: h.title }) : $t('展开通知全文：{title}', { title: h.title })" :title="noticeExpand === h.id ? '' : $t('点一下看全文')" @click="noticeExpand = noticeExpand === h.id ? null : h.id" @keydown.enter.prevent.self="noticeExpand = noticeExpand === h.id ? null : h.id" @keydown.space.prevent.self="noticeExpand = noticeExpand === h.id ? null : h.id">{{ h.content }}</td>
              <td :data-label="$t('发给')">{{ $t('{n} 位用户', { n: h.sent_count ?? 0 }) }}</td>
            </tr>
            <tr v-if="!loading && !loadErrorHere && !noticeHistory.length"><td colspan="4" class="empty-tip">{{ noticeQuery ? $t('没有符合条件的历史通知，换个关键词试试。') : $t('暂无历史通知') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="noticeTotal > 20">
          <button class="ap-btn sm" :disabled="loading || noticePage <= 1" @click="loadNoticeHistory(noticePage - 1)">{{ $t('上一页') }}</button>
          <span>{{ noticePage }} / {{ Math.ceil(noticeTotal / 20) }} · {{ $t('共 {n} 条', { n: noticeTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || noticePage >= Math.ceil(noticeTotal / 20)" @click="loadNoticeHistory(noticePage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 意见反馈 ── -->
      <section v-else-if="mod === 'feedback'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="fbQuery" class="ap-input" :aria-label="$t('搜索反馈内容/联系方式/用户')" :placeholder="$t('搜索反馈内容/联系方式/用户')" @keyup.enter="runLoad('feedback', () => loadFeedback(1))" /><button v-if="fbQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('feedback')">✕</button></span>
          <div class="filter-seg">
            <button :class="{ on: fbStatus === '' }" :aria-pressed="fbStatus === ''" @click="fbStatus = ''; runLoad('feedback', () => loadFeedback(1))">{{ $t('全部') }}</button>
            <button :class="{ on: fbStatus === 'new' }" :aria-pressed="fbStatus === 'new'" @click="fbStatus = 'new'; runLoad('feedback', () => loadFeedback(1))">{{ $t('待处理') }}</button>
            <button :class="{ on: fbStatus === 'read' }" :aria-pressed="fbStatus === 'read'" @click="fbStatus = 'read'; runLoad('feedback', () => loadFeedback(1))">{{ $t('已读') }}</button>
            <button :class="{ on: fbStatus === 'done' }" :aria-pressed="fbStatus === 'done'" @click="fbStatus = 'done'; runLoad('feedback', () => loadFeedback(1))">{{ $t('已处理') }}</button>
          </div>
          <button class="ap-btn" @click="runLoad('feedback', () => loadFeedback(1))">{{ $t('搜索') }}</button>
          <button v-if="fbQuery || fbStatus" class="ap-btn sm ghost" @click="clearFilters('feedback')">{{ $t('清除筛选') }}</button>
        </div>
        <div v-if="!loading && !loadErrorHere && !fbList.length" class="empty-tip">{{ fbQuery || fbStatus ? $t('没有符合条件的反馈，换个筛选试试。') : $t('暂无意见反馈，用户在帮助页提交的会到这里。') }}</div>
        <div v-for="f in fbList" :key="f.id" class="audit-card">
          <div class="audit-head">
            <span class="role-tag" :class="f.status === 'new' ? 'admin' : 'moderator'">{{ fbStatusLabel(f.status) }}</span>
            <b>{{ fbCatLabel(f.category) }}</b>
            <span class="ap-meta">{{ f.nickname || f.username || $t('游客') }} · {{ fmtTime(f.created_at) }}</span>
          </div>
          <p class="audit-content" :class="{ expanded: fbExpand[f.id] }">{{ f.content }}</p>
          <button v-if="(f.content || '').length > 180" class="ap-btn sm ghost fb-expand-btn" @click="fbExpand = { ...fbExpand, [f.id]: !fbExpand[f.id] }">{{ fbExpand[f.id] ? $t('收起') : $t('展开全文') }}</button>
          <p v-if="f.contact || f.device_info || f.app_version" class="ap-meta fb-meta">
            <span v-if="f.contact">{{ $t('联系方式：{v}', { v: f.contact }) }}</span>
            <span v-if="f.device_info">{{ $t('设备：{v}', { v: f.device_info }) }}</span>
            <span v-if="f.app_version">{{ $t('版本：{v}', { v: f.app_version }) }}</span>
          </p>
          <pre v-if="crashOpen[f.id]" class="fb-crash">{{ crashOpen[f.id] }}</pre>
          <div class="fb-reply">
            <textarea v-model="fbReply[f.id]" class="ap-input fb-reply-input" rows="2" maxlength="2000"
                      :aria-label="$t('回复用户（用户在「我的反馈」里能看到，游客提交的看不到）')" :placeholder="$t('回复用户（用户在「我的反馈」里能看到，游客提交的看不到）')"></textarea>
            <button class="ap-btn sm" :disabled="opsBusy.has('fbr' + f.id)" @click="replyFeedback(f)">{{ $t('保存回复并标已处理') }}</button>
          </div>
          <div class="audit-ops">
            <button v-if="f.status === 'new'" class="ap-btn sm ghost" :disabled="opsBusy.has('fb' + f.id)" @click="setFeedbackStatus(f, 'read')">{{ $t('标已读') }}</button>
            <button v-if="f.status !== 'done'" class="ap-btn sm ghost" :disabled="opsBusy.has('fb' + f.id)" @click="setFeedbackStatus(f, 'done')">{{ $t('标已处理') }}</button>
            <button v-if="f.status !== 'new'" class="ap-btn sm ghost" :disabled="opsBusy.has('fb' + f.id)" @click="setFeedbackStatus(f, 'new')">{{ $t('恢复待处理') }}</button>
            <button v-if="f.has_crash_log" class="ap-btn sm ghost" :disabled="opsBusy.has('fbc' + f.id)" @click="loadCrashLog(f)">{{ crashOpen[f.id] ? $t('收起崩溃日志') : $t('看崩溃日志') }}</button>
          </div>
        </div>
        <div class="page-bar" v-if="fbTotal > 20">
          <button class="ap-btn sm" :disabled="loading || fbPage <= 1" @click="loadFeedback(fbPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ fbPage }} / {{ Math.ceil(fbTotal / 20) }} · {{ $t('共 {n} 条', { n: fbTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || fbPage >= Math.ceil(fbTotal / 20)" @click="loadFeedback(fbPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 崩溃报告（仅站长） ── -->
      <section v-else-if="mod === 'crash'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="crQuery" class="ap-input" :aria-label="$t('搜索崩溃报告标题')" :placeholder="$t('搜索崩溃标题')" @keyup.enter="runLoad('crash', () => loadCrashReports(1))" /><button v-if="crQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('crash')">✕</button></span>
          <button class="ap-btn" @click="runLoad('crash', () => loadCrashReports(1))">{{ $t('搜索') }}</button>
        </div>
        <div v-if="!loading && !loadErrorHere && !crList.length" class="empty-tip">{{ crQuery ? $t('没有符合条件的崩溃报告，换个关键词试试。') : $t('暂无崩溃报告，客户端崩溃自动上报后会到这里。') }}</div>
        <div v-for="c in crList" :key="c.id" class="audit-card">
          <div class="audit-head">
            <b class="cr-title">{{ c.title || $t('（无标题）') }}</b>
            <span class="ap-meta">{{ c.nickname || c.username || $t('未登录上报') }} · {{ fmtTime(c.created_at) }} · {{ Math.max(1, Math.round((c.byte_size || 0) / 1024)) }} KB</span>
          </div>
          <p v-if="c.user_agent" class="ap-meta fb-meta"><span>{{ $t('设备：{v}', { v: c.user_agent }) }}</span></p>
          <pre v-if="crOpen[c.id]" class="fb-crash">{{ crOpen[c.id] }}</pre>
          <div class="audit-ops">
            <button class="ap-btn sm ghost" :disabled="opsBusy.has('cr' + c.id)" @click="loadCrashDetail(c)">{{ crOpen[c.id] ? $t('收起全文') : $t('看全文') }}</button>
            <button class="ap-btn sm ghost danger" :disabled="opsBusy.has('cr' + c.id)" :aria-label="$t('删除崩溃报告 {title}', { title: c.title || c.id })" @click="deleteCrashReport(c)">{{ $t('删除') }}</button>
          </div>
        </div>
        <div class="page-bar" v-if="crTotal > 20">
          <button class="ap-btn sm" :disabled="loading || crPage <= 1" @click="loadCrashReports(crPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ crPage }} / {{ Math.ceil(crTotal / 20) }} · {{ $t('共 {n} 条', { n: crTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || crPage >= Math.ceil(crTotal / 20)" @click="loadCrashReports(crPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 管理员管理 ── -->
      <section v-else-if="mod === 'admins'">
        <div class="audit-tip"><AppIcon name="shield" /> {{ $t('在「用户管理」里设置辅助管理员，这里调整权限/取消') }}</div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>{{ $t('用户名') }}</th><th>{{ $t('角色') }}</th><th>{{ $t('权限点') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-if="!loading && !loadErrorHere && !mgrList.length"><td colspan="5" class="empty-tip">{{ $t('暂无管理员，去「用户管理」里设置辅助管理员。') }} <button class="ap-btn sm" @click="mod = 'users'">{{ $t('去用户管理设置') }}</button></td></tr>
            <template v-for="m in mgrList" :key="m.id">
            <tr>
              <td data-label="ID">{{ m.id }}</td>
              <td :data-label="$t('用户名')" class="name-cell" :title="(m.nickname || m.username) + (m.nickname ? ' @' + m.username : '')"><span>{{ m.nickname || m.username }}<span v-if="m.nickname" class="ap-meta"> @{{ m.username }}</span><span v-if="m.banned" class="role-tag admin">{{ $t('已封禁') }}</span></span></td>
              <td :data-label="$t('角色')"><span class="role-tag" :class="m.role">{{ roleLabel(m.role) }}</span></td>
              <td :data-label="$t('权限点')">
                <template v-if="m.role === 'admin'"><span class="ap-meta">{{ $t('全部权限') }}</span></template>
                <template v-else>
                  <button v-if="m.id !== auth.user?.id" class="ap-btn sm ghost" :aria-expanded="permEdit?.id === m.id" :aria-label="$t('调整{name}的权限', { name: m.nickname || m.username })" @click="openPerm(m)">{{ permEdit?.id === m.id ? $t('收起') : $t('调整权限') }}</button><span v-else class="ap-meta">{{ $t('自己的权限请站长调整') }}</span>
                </template>
              </td>
              <td class="ops">
                <button v-if="m.role === 'moderator' && m.id !== auth.user?.id" class="ap-btn sm danger" :disabled="opsBusy.has('mgr' + m.id)" :aria-label="$t('取消{name}的管理员', { name: m.nickname || m.username })" @click="removeManager(m)">{{ $t('取消管理员') }}</button>
                <span v-else class="ap-meta">—</span>
              </td>
            </tr>
            <tr v-if="permEdit?.id === m.id" class="perm-expand-row"><td colspan="5" class="perm-expand">
              <b>{{ $t('{name} · 权限设置', { name: permEdit.nickname || permEdit.username }) }}</b>
              <div class="perm-grid">
                <label v-for="p in permKeys" :key="p" v-show="p !== 'admins' || auth.user?.role === 'admin'" class="perm-item big">
                  <input type="checkbox" :value="p" v-model="permEdit.perms" />
                  <span>{{ $t(permLabels[p]) }}</span>
                </label>
              </div>
              <div class="audit-ops">
                <button class="ap-btn sm ghost" @click="permEdit = null">{{ $t('取消') }}</button>
                <button class="ap-btn sm" :disabled="permSaving" @click="savePerm">{{ permSaving ? $t('保存中…') : $t('保存权限') }}</button>
              </div>
            </td></tr>
            </template>
          </tbody>
        </table></div>
      </section>

      <!-- ── 备案管理 ── -->
      <section v-else-if="mod === 'beian'">
        <div class="audit-tip"><AppIcon name="doc" /> {{ $t('填写网站备案信息（ICP/公安），保存后主页页脚自动展示。公安备案只需填「备案号」，官方图标与查询链接会自动带上。') }}</div>
        <div class="form-card">
          <div class="form-row">
            <label class="beian-label">{{ $t('ICP 备案号') }}</label>
            <input v-model="beian.icp_no" class="ap-input" @input="beianDirty = true" :aria-label="$t('如：粤ICP备2025000000号')" :placeholder="$t('如：粤ICP备2025000000号')" />
          </div>
          <div class="form-row">
            <label class="beian-label">{{ $t('ICP 链接') }}</label>
            <input v-model="beian.icp_link" class="ap-input" @input="beianDirty = true" :aria-label="$t('ICP 链接，留空用默认')" :placeholder="$t('留空用默认链接')" />
          </div>
          <div class="form-row">
            <label class="beian-label">{{ $t('公安备案号') }}</label>
            <input v-model="beian.gongan_no" class="ap-input" @input="beianDirty = true" :aria-label="$t('如：粤公网安备 44030000000000号')" :placeholder="$t('如：粤公网安备…号')" />
          </div>
          <div class="form-row">
            <label class="beian-label">{{ $t('公安链接') }}</label>
            <input v-model="beian.gongan_link" class="ap-input" @input="beianDirty = true" :aria-label="$t('公安链接，一般留空自动跳官方查询页')" :placeholder="$t('一般留空即可')" />
          </div>
          <div class="form-row">
            <label class="beian-label">{{ $t('页脚预览') }}</label>
            <div class="beian-preview">
              <a v-if="beian.icp_no" class="beian-preview-link" :href="beian.icp_link || 'https://beian.miit.gov.cn/'" target="_blank" rel="noopener">{{ beian.icp_no }}</a>
              <a v-if="beian.gongan_no" class="beian-preview-link" :href="adminGonganHref" target="_blank" rel="noopener">
                <img class="beian-icon" :src="gonganIcon" :alt="$t('公安备案')" />{{ beian.gongan_no }}
              </a>
              <span v-if="!beian.icp_no && !beian.gongan_no" class="beian-preview-hint">{{ $t('填上面任意一项后，这里显示页脚实际效果') }}</span>
            </div>
          </div>
          <p v-if="beianDirty" class="beian-dirty">{{ $t('有未保存的修改，保存后官网页脚才更新；切走再回来不会丢。') }}</p>
          <div v-if="beianError" class="beian-error" role="alert">{{ beianError }}</div>
          <button class="ap-btn" :disabled="savingBeian || !beianLoaded" @click="saveBeian">{{ savingBeian ? $t('保存中…') : (beianLoaded ? $t('保存备案信息') : $t('备案信息没加载出来，先重新加载')) }}</button>
        </div>
      </section>

      <!-- ── AI 日志 ── -->
      <section v-else-if="mod === 'ailogs'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="aiQuery" class="ap-input" :aria-label="$t('搜索用户/页面/问题（如编辑器）')" :placeholder="$t('搜索用户/页面/问题（如编辑器）')" @keyup.enter="runLoad('ailogs', () => loadAiLogs(1))" /><button v-if="aiQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('ailogs')">✕</button></span>
          <button class="ap-btn" @click="runLoad('ailogs', () => loadAiLogs(1))">{{ $t('搜索') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>{{ $t('用户', { ctx: 'admin' }) }}</th><th>{{ $t('页面') }}</th><th>{{ $t('问题') }}</th><th>{{ $t('时间') }}</th></tr></thead>
          <tbody>
            <tr v-if="!loading && !loadErrorHere && !aiLogs.length"><td colspan="5" class="empty-tip">{{ aiQuery ? $t('没有符合条件的 AI 记录，换个关键词试试。') : $t('暂无 AI 使用记录，用户用 AI 时的记录会到这里。') }}</td></tr>
            <template v-for="l in aiLogs" :key="l.id">
            <tr>
              <td data-label="ID"><button class="ap-link-btn" @click="aiExpand = aiExpand === l.id ? null : l.id">#{{ l.id }} {{ aiExpand === l.id ? '▾' : '▸' }}</button></td>
              <td :data-label="$t('用户', { ctx: 'admin' })" class="name-cell" :title="l.nickname || l.username || ''">{{ l.nickname || l.username || l.user_id }}</td>
              <td :data-label="$t('页面')">{{ aiPageLabel(l.page) }}</td>
              <td :data-label="$t('问题')" class="ellipsis" :title="l.question || ''">{{ l.question || '—' }}<span v-if="l.err" class="role-tag admin">{{ $t('出错') }}</span></td>
              <td :data-label="$t('时间')">{{ fmtTime(l.created_at) }}</td>
            </tr>
            <tr v-if="aiExpand === l.id"><td colspan="5" class="ai-detail">
              <p><b>{{ $t('问题：') }}</b>{{ l.question || $t('（无）') }}</p>
              <div class="ai-answer-md"><b>{{ $t('回答：') }}</b><div v-if="l.answer" v-html="md.render(l.answer)"></div><span v-else>{{ $t('（无）') }}</span></div>
              <p v-if="l.err" class="st-bad"><b>{{ $t('出错：') }}</b>{{ l.err }}</p>
              <p class="ap-meta">{{ l.elapsed_ms != null ? $t('耗时 {n} 秒', { n: (l.elapsed_ms / 1000).toFixed(1) }) : $t('耗时不明') }}<template v-if="l.tool_names"> · {{ $t('用了工具：{tools}', { tools: l.tool_names }) }}</template><template v-if="l.changed"> · {{ $t('改动了笔记') }}</template></p>
            </td></tr>
            </template>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="aiLogTotal > 20">
          <button class="ap-btn sm" :disabled="loading || aiPage <= 1" @click="loadAiLogs(aiPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ aiPage }} / {{ Math.ceil(aiLogTotal / 20) }} · {{ $t('共 {n} 条', { n: aiLogTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || aiPage >= Math.ceil(aiLogTotal / 20)" @click="loadAiLogs(aiPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 合集管理 ── -->
      <section v-else-if="mod === 'series'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="srQuery" class="ap-input" :aria-label="$t('搜索合集标题或作者')" :placeholder="$t('搜索合集标题或作者')" @keyup.enter="runLoad('series', () => loadSeries(1))" /><button v-if="srQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('series')">✕</button></span>
          <div class="filter-seg">
            <button :class="{ on: srHidden === '' }" :aria-pressed="srHidden === ''" @click="srHidden = ''; loadSeries(1)">{{ $t('全部') }}</button>
            <button :class="{ on: srHidden === '0' }" :aria-pressed="srHidden === '0'" @click="srHidden = '0'; loadSeries(1)">{{ $t('展示中') }}</button>
            <button :class="{ on: srHidden === '1' }" :aria-pressed="srHidden === '1'" @click="srHidden = '1'; loadSeries(1)">{{ $t('已隐藏') }}</button>
          </div>
          <button class="ap-btn" @click="runLoad('series', () => loadSeries(1))">{{ $t('搜索') }}</button>
          <button v-if="srQuery || srHidden" class="ap-btn sm ghost" @click="clearFilters('series')">{{ $t('清除筛选') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>{{ $t('合集') }}</th><th>{{ $t('作者') }}</th><th>{{ $t('章节') }}</th><th>{{ $t('状态') }}</th><th>{{ $t('创建时间') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-for="sr in seriesList" :key="sr.id">
              <td data-label="ID">{{ sr.id }}</td>
              <td :data-label="$t('合集')" class="ellipsis" :title="sr.title">{{ sr.title }}</td>
              <td :data-label="$t('作者')" class="name-cell" :title="sr.nickname || sr.username || ''">{{ sr.nickname || sr.username || '—' }}</td>
              <td :data-label="$t('章节')">{{ $t('{a} 公开 / {b} 共', { a: sr.public_count ?? 0, b: sr.chapter_count ?? 0 }) }}</td>
              <td :data-label="$t('状态')"><span class="role-tag" :class="sr.hidden ? 'admin' : 'moderator'">{{ sr.hidden ? $t('已隐藏') : $t('展示中') }}</span></td>
              <td :data-label="$t('创建时间')">{{ fmtTime(sr.created_at) }}</td>
              <td class="ops"><button class="ap-btn sm" :class="sr.hidden ? '' : 'danger'" :disabled="opsBusy.has('sr' + sr.id)" :aria-label="sr.hidden ? $t('恢复展示合集《{title}》', { title: sr.title }) : $t('隐藏合集《{title}》', { title: sr.title })" @click="hideSeries(sr)">{{ sr.hidden ? $t('恢复展示') : $t('隐藏') }}</button></td>
            </tr>
            <tr v-if="!loading && !loadErrorHere && !seriesList.length"><td colspan="7" class="empty-tip">{{ srQuery || srHidden ? $t('没有符合条件的合集，换个关键词试试。') : $t('暂无合集，用户在应用里建的合集会到这里。') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="seriesTotal > 20">
          <button class="ap-btn sm" :disabled="loading || srPage <= 1" @click="loadSeries(srPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ srPage }} / {{ Math.ceil(seriesTotal / 20) }} · {{ $t('共 {n} 条', { n: seriesTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || srPage >= Math.ceil(seriesTotal / 20)" @click="loadSeries(srPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 自定义宠物审核 ── -->
      <section v-else-if="mod === 'custompets'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="cpQuery" class="ap-input" :aria-label="$t('搜索宠物名/作者/id')" :placeholder="$t('搜索宠物名/作者/id')" @keyup.enter="runLoad('custompets', () => loadCustomPets(1))" /><button v-if="cpQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('custompets')">✕</button></span>
          <div class="filter-seg cp-seg">
            <button v-for="f in cpFilters" :key="f.value" :class="{ on: cpStatus === f.value }" :aria-pressed="cpStatus === f.value" @click="cpStatus = f.value; runLoad('custompets', () => loadCustomPets(1))">{{ $t(f.label) }}</button>
          </div>
          <button class="ap-btn" @click="runLoad('custompets', () => loadCustomPets(1))">{{ $t('搜索') }}</button>
          <button v-if="cpQuery || cpStatus !== 'pending_review'" class="ap-btn sm ghost" @click="clearFilters('custompets')">{{ $t('清除筛选') }}</button>
        </div>
        <div v-if="!loading && !loadErrorHere && !cpList.length" class="empty-tip">{{ cpQuery ? $t('没有符合条件的自定义宠物，换个关键词试试。') : $t('这里没有这个状态的自定义宠物。') }}</div>
        <div v-for="pet in cpList" :key="pet.id" class="audit-card">
          <div class="audit-head">
            <span class="role-tag" :class="cpPending(pet) ? 'admin' : 'moderator'">{{ cpStatusLabel(pet) }}</span>
            <b>{{ pet.default_name }}</b>
            <span class="ap-meta">{{ $t(pet.kind) }} · {{ $t('作者 {name}', { name: pet.author }) }}<template v-if="pet.author_username">（@{{ pet.author_username }}）</template> · v{{ pet.pending_version || pet.version }} · {{ $t('{n} 币', { n: pet.final_price || pet.suggested_price }) }} · {{ fmtTime(pet.updated_at) }}</span>
          </div>
          <p v-if="pet.description" class="audit-content">{{ pet.description }}</p>
          <p v-if="pet.reject_reason" class="ap-meta cp-reason">{{ $t('上次理由：{reason}', { reason: pet.reject_reason }) }}</p>
          <div v-if="cpDetail[pet.id]" class="cp-detail">
            <div v-if="cpActions(pet).length" class="cp-sprite-box">
              <img v-if="cpSprite(pet)" class="cp-sprite" :src="cpSprite(pet)" :alt="$t('宠物精灵图预览')" />
              <div v-else class="cp-sprite cp-sprite-empty">{{ $t('图没加载出来') }}</div>
              <div class="filter-seg cp-action-seg">
                <button v-for="a in cpActions(pet)" :key="a" :class="{ on: cpActionOf(pet) === a }" @click="cpAction[pet.id] = a">{{ cpActionLabel(a) }}</button>
              </div>
              <div v-if="cpStages(pet).length > 1" class="filter-seg cp-action-seg">
                <button v-for="st in cpStages(pet)" :key="st.key" :class="{ on: cpStageOf(pet) === st.key }" @click="cpStage[pet.id] = st.key">{{ $t(st.label) }}</button>
              </div>
              <span class="ap-meta">{{ cpFrameInfo(pet) }}</span>
            </div>
            <div class="cp-detail-text">
              <p v-if="cpManifest(pet).personality_display"><b>{{ $t('性格一句话：') }}</b>{{ cpManifest(pet).personality_display }}</p>
              <p v-if="cpManifest(pet).personality_prompt"><b>{{ $t('性格提示词：') }}</b>{{ cpManifest(pet).personality_prompt }}</p>
              <p v-for="(lines, cat) in (cpManifest(pet).lines || {})" :key="cat"><b>{{ $t('{label}：', { label: cpLineLabel(cat) }) }}</b>{{ (lines || []).join(' / ') }}</p>
            </div>
          </div>
          <div class="audit-ops">
            <button class="ap-btn sm ghost" :disabled="opsBusy.has('cpd' + pet.id)" @click="loadCustomPetDetail(pet)">{{ cpDetail[pet.id] ? $t('收起详情') : $t('看详情（性格/台词/图）') }}</button>
            <template v-if="cpPending(pet)">
              <label class="cp-price">{{ $t('定档') }}
                <select v-model.number="cpPrice[pet.id]" class="ap-input cp-price-sel" @change="markCpPriceDirty(pet)">
                  <option v-for="t in cpPriceTiers" :key="t" :value="t">{{ $t('{n} 币', { n: t }) }}</option>
                </select>
              </label>
              <button class="ap-btn sm" :disabled="opsBusy.has('cp' + pet.id)" :aria-label="$t('通过并上架宠物「{name}」', { name: pet.default_name })" @click="approveCustomPet(pet)">{{ $t('通过并上架') }}</button>
              <button class="ap-btn sm danger" :disabled="opsBusy.has('cp' + pet.id)" :aria-label="$t('驳回宠物「{name}」', { name: pet.default_name })" @click="rejectCustomPet(pet)">{{ $t('驳回') }}</button>
            </template>
            <button v-if="pet.status === 'approved' && !pet.pending_version" class="ap-btn sm" :disabled="opsBusy.has('cp' + pet.id)" :aria-label="$t('上架宠物「{name}」', { name: pet.default_name })" @click="listCustomPet(pet)">{{ $t('上架') }}</button>
            <button v-if="['approved', 'listed'].includes(pet.status) && !pet.pending_version" class="ap-btn sm danger" :disabled="opsBusy.has('cp' + pet.id)" :aria-label="$t('下架宠物「{name}」', { name: pet.default_name })" @click="takedownCustomPet(pet)">{{ $t('下架') }}</button>
          </div>
          <div v-if="rejectState?.kind === 'pet' && rejectState.id === pet.id" class="reject-panel">
            <b>{{ $t('驳回「{name}」的理由', { name: pet.default_name }) }}</b>
            <textarea v-model="rejectState.reason" class="ap-input w100" rows="2" maxlength="500" :aria-label="$t('驳回理由（作者能看到）')" :placeholder="$t('写清哪一项不行、怎么改（作者能看到）')"></textarea>
            <p v-if="rejectState.error" class="prompt-error" role="alert">{{ rejectState.error }}</p>
            <div class="audit-ops">
              <button class="ap-btn sm ghost" @click="rejectState = null">{{ $t('取消') }}</button>
              <button class="ap-btn sm danger" :disabled="opsBusy.has('cp' + pet.id)" @click="submitReject">{{ $t('确认驳回') }}</button>
            </div>
          </div>
        </div>
        <div class="page-bar" v-if="cpTotal > 20">
          <button class="ap-btn sm" :disabled="loading || cpPage <= 1" @click="loadCustomPets(cpPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ cpPage }} / {{ Math.ceil(cpTotal / 20) }} · {{ $t('共 {n} 条', { n: cpTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || cpPage >= Math.ceil(cpTotal / 20)" @click="loadCustomPets(cpPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 商城管理 ── -->
      <section v-else-if="mod === 'mall'">
        <h3 class="ap-h3">{{ $t('商品（可改价、上下架；下架后商城不再展示，已买用户的不受影响）') }}</h3>
        <div class="toolbar">
          <span class="ap-search"><input v-model="goodsQuery" class="ap-input" :aria-label="$t('搜索商品名')" :placeholder="$t('搜索商品名')" /><button v-if="goodsQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="goodsQuery = ''">✕</button></span>
        </div>
        <div v-if="goodsError" class="ap-error" role="alert"><span>{{ $t('商品加载失败：{err}。', { err: goodsError }) }}{{ goodsList.length ? $t('下面是上次加载的商品。') : '' }}</span><button class="ap-btn sm" @click="loadGoods()">{{ $t('重新加载商品') }}</button></div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>{{ $t('商品') }}</th><th>{{ $t('价格') }}</th><th>{{ $t('累计订单') }}</th><th>{{ $t('状态') }}</th><th class="ops-col">{{ $t('操作') }}</th></tr></thead>
          <tbody>
            <tr v-for="g in filteredGoods" :key="g.id">
              <td data-label="ID">{{ g.id }}</td>
              <td :data-label="$t('商品')" class="ellipsis" :title="$t(g.name) + (g.desc ? ' · ' + $t(g.desc) : '')"><span class="goods-cell">{{ $t(g.name) }}<span class="role-tag user">{{ goodsTypeLabel(g.type) }}</span><span class="ap-meta" style="margin-left:8px">{{ $t(g.desc) }}</span></span></td>
              <td :data-label="$t('价格')">
                <span v-if="priceEdit?.id === g.id" class="price-edit">
                  <input v-model.number="priceEdit.cost" class="ap-input price-input" type="number" min="1" max="100000" :aria-label="$t('新价格（知屿币）')" @keyup.enter="saveGoodsPrice(g)" />
                  <button class="ap-btn sm" :disabled="opsBusy.has('gp' + g.id)" @click="saveGoodsPrice(g)">{{ $t('保存') }}</button>
                  <button class="ap-btn sm ghost" @click="priceEdit = null">{{ $t('取消') }}</button>
                </span>
                <span v-else>{{ $t('{n} 币', { n: g.cost }) }}</span>
              </td>
              <td :data-label="$t('累计订单')">{{ g.order_count }}</td>
              <td :data-label="$t('状态')"><span class="role-tag" :class="g.active ? 'moderator' : 'user'">{{ g.active ? $t('上架中') : $t('已下架') }}</span></td>
              <td class="ops"><button class="ap-btn sm ghost" :aria-label="$t('改价「{name}」', { name: g.name })" @click="priceEdit = { id: g.id, cost: g.cost }">{{ $t('改价') }}</button><button class="ap-btn sm" :class="g.active ? 'danger' : ''" :disabled="opsBusy.has('g' + g.id)" :aria-label="g.active ? $t('下架商品「{name}」', { name: g.name }) : $t('上架商品「{name}」', { name: g.name })" @click="toggleGoods(g)">{{ g.active ? $t('下架') : $t('上架') }}</button></td>
            </tr>
            <tr v-if="!loading && !goodsError && !filteredGoods.length"><td colspan="6" class="empty-tip">{{ goodsQuery ? $t('没有符合条件的商品，换个关键词试试。') : $t('暂无商品，商品目录由系统维护，上架后会到这里。') }}</td></tr>
          </tbody>
        </table></div>
        <h3 class="ap-h3">{{ $t('订单（只读）') }}</h3>
        <div v-if="ordersError" class="ap-error" role="alert"><span>{{ $t('订单加载失败：{err}。', { err: ordersError }) }}{{ orderList.length ? $t('下面是上次加载的订单。') : '' }}</span><button class="ap-btn sm" @click="loadOrders(ordPage)">{{ $t('重新加载订单') }}</button></div>
        <div class="toolbar">
          <span class="ap-search"><input v-model="ordQuery" class="ap-input" :aria-label="$t('搜索商品名或用户')" :placeholder="$t('搜索商品名或用户')" @keyup.enter="runLoad('mall', () => loadOrders(1))" /><button v-if="ordQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('orders')">✕</button></span>
          <button class="ap-btn" @click="runLoad('mall', () => loadOrders(1))">{{ $t('搜索') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>{{ $t('订单') }}</th><th>{{ $t('商品') }}</th><th>{{ $t('用户', { ctx: 'admin' }) }}</th><th>{{ $t('花费') }}</th><th>{{ $t('时间') }}</th></tr></thead>
          <tbody>
            <template v-for="o in orderList" :key="o.id">
            <tr>
              <td :data-label="$t('订单')"><button class="ap-link-btn" @click="ordExpand = ordExpand === o.id ? null : o.id">#{{ o.id }} {{ ordExpand === o.id ? '▾' : '▸' }}</button></td>
              <td :data-label="$t('商品')" class="ellipsis">{{ o.goods_name ? $t(o.goods_name) : $t('（商品已不存在）') }}</td>
              <td :data-label="$t('用户', { ctx: 'admin' })" class="name-cell" :title="o.nickname || o.username || ''">{{ o.nickname || o.username || o.user_id }}</td>
              <td :data-label="$t('花费')">{{ $t('{n} 币', { n: o.cost }) }}</td>
              <td :data-label="$t('时间')">{{ fmtTime(o.created_at) }}</td>
            </tr>
            <tr v-if="ordExpand === o.id"><td colspan="5" class="ap-meta">{{ $t('订单 #{id} · 商品 {goods}（商品 id {goodsId}）· 用户 {user}（用户 id {userId}）· 花费 {cost} 知屿币 · {time}。订单只读，不能改也不能删。', { id: o.id, goods: o.goods_name ? $t(o.goods_name) : $t('（商品已不存在）'), goodsId: o.goods_id, user: o.nickname || o.username || '—', userId: o.user_id, cost: o.cost, time: fmtTime(o.created_at) }) }}</td></tr>
            </template>
            <tr v-if="!loading && !ordersError && !orderList.length"><td colspan="5" class="empty-tip">{{ ordQuery ? $t('没有符合条件的订单，换个关键词试试。') : $t('暂无订单。') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="orderTotal > 20">
          <button class="ap-btn sm" :disabled="loading || ordPage <= 1" @click="loadOrders(ordPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ ordPage }} / {{ Math.ceil(orderTotal / 20) }} · {{ $t('共 {n} 条', { n: orderTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || ordPage >= Math.ceil(orderTotal / 20)" @click="loadOrders(ordPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 操作日志 ── -->
      <section v-else-if="mod === 'adminlogs'">
        <div class="toolbar">
          <span class="ap-search"><input v-model="logQuery" class="ap-input" :aria-label="$t('搜索操作人/详情/对象编号')" :placeholder="$t('搜索操作人/详情/对象编号')" @keyup.enter="runLoad('adminlogs', () => loadAdminLogs(1))" /><button v-if="logQuery" type="button" class="ap-search-clear" :aria-label="$t('清除搜索')" @click="clearSearch('adminlogs')">✕</button></span>
          <div class="filter-seg log-seg">
            <button v-for="f in logActionFilters" :key="f.value" :class="{ on: logAction === f.value }" :aria-pressed="logAction === f.value" @click="logAction = f.value; loadAdminLogs(1)">{{ $t(f.label) }}</button>
          </div>
          <button class="ap-btn" @click="runLoad('adminlogs', () => loadAdminLogs(1))">{{ $t('搜索') }}</button>
          <button v-if="logQuery || logAction" class="ap-btn sm ghost" @click="clearFilters('adminlogs')">{{ $t('清除筛选') }}</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>{{ $t('时间') }}</th><th>{{ $t('操作人') }}</th><th>{{ $t('动作') }}</th><th>{{ $t('对象') }}</th><th>{{ $t('详情') }}</th></tr></thead>
          <tbody>
            <tr v-for="l in logList" :key="l.id">
              <td :data-label="$t('时间')" class="nowrap">{{ fmtTime(l.created_at) }}</td>
              <td :data-label="$t('操作人')" class="name-cell" :title="l.admin_nickname || l.admin_username || ''">{{ l.admin_nickname || l.admin_username || (l.admin_id ? '#' + l.admin_id : '—') }}</td>
              <td :data-label="$t('动作')"><span class="role-tag moderator">{{ logActionLabel(l.action) }}</span></td>
              <td :data-label="$t('对象')">{{ logTargetLabel(l) }}</td>
              <td :data-label="$t('详情')" :class="logExpand === l.id ? 'notice-full' : 'ellipsis'" tabindex="0" role="button" :aria-expanded="logExpand === l.id" :aria-label="logExpand === l.id ? $t('收起操作详情') : $t('展开操作详情')" :title="logExpand === l.id ? '' : $t('点一下看全文')" @click="logExpand = logExpand === l.id ? null : l.id" @keydown.enter.prevent.self="logExpand = logExpand === l.id ? null : l.id" @keydown.space.prevent.self="logExpand = logExpand === l.id ? null : l.id">{{ logDetailLabel(l) }}</td>
            </tr>
            <tr v-if="!loading && !loadErrorHere && !logList.length"><td colspan="5" class="empty-tip">{{ logQuery || logAction ? $t('没有符合条件的操作记录，换个筛选试试。') : $t('还没有操作记录，封禁/发币/改权限等操作会记在这里。') }}</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="logTotal > 20">
          <button class="ap-btn sm" :disabled="loading || logPage <= 1" @click="loadAdminLogs(logPage - 1)">{{ $t('上一页') }}</button>
          <span>{{ logPage }} / {{ Math.ceil(logTotal / 20) }} · {{ $t('共 {n} 条', { n: logTotal }) }}</span>
          <button class="ap-btn sm" :disabled="loading || logPage >= Math.ceil(logTotal / 20)" @click="loadAdminLogs(logPage + 1)">{{ $t('下一页') }}</button>
        </div>
      </section>

      <!-- ── 占位模块 ── -->
      <section v-else>
        <h2 class="ap-title"><AppIcon v-if="currentMenu" :name="currentMenu.icon" /> {{ $t(currentMenu?.label) }}</h2>
        <div class="empty-tip">{{ $t('该模块开发中，即将上线。') }}</div>
      </section>

      <!-- 预览弹窗 -->
      <div v-if="previewDocData" class="modal-mask" @click.self="previewDocData = null">
        <div class="modal" role="dialog" aria-modal="true" :aria-label="$t('预览《{title}》', { title: previewDocData.title })" v-trap="() => previewDocData = null">
          <div class="modal-head">
            <b>{{ previewDocData.title }}</b>
            <button class="modal-close" type="button" :aria-label="$t('关闭')" @click="previewDocData = null">✕</button>
          </div>
          <div class="modal-body markdown-body">
            <div v-html="previewHtml"></div>
          </div>
          <div class="modal-foot">
            <a v-if="previewDocData.visibility !== 'private'" class="ap-btn sm ghost" :href="'/zhiyu/notes/' + previewDocData.id" target="_blank" rel="noopener">{{ $t('打开阅读页') }}</a>
            <button class="ap-btn sm ghost" @click="previewDocData = null">{{ $t('关闭') }}</button>
          </div>
        </div>
      </div>

      <!-- 自研确认弹窗 -->
      <div v-if="confirmState" class="modal-mask top" @click.self="confirmCancel">
        <div class="modal small" role="alertdialog" aria-modal="true" :aria-label="confirmState.title" v-trap="confirmCancel">
          <div class="modal-head"><b>{{ confirmState.title }}</b><button class="modal-close" type="button" :aria-label="$t('关闭')" @click="confirmCancel">✕</button></div>
          <div class="modal-body">{{ confirmState.msg }}</div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="confirmCancel">{{ $t('取消') }}</button>
            <button class="ap-btn" :class="{ danger: confirmState.danger }" @click="confirmOk">{{ $t('确定') }}</button>
          </div>
        </div>
      </div>

      <!-- 用户行「更多」菜单：设管理员/调整权限/删除收纳，危险项不挨着发币 -->
      <div v-if="moreMenu" class="more-menu" role="menu" :aria-label="$t('更多操作：{name}', { name: moreMenu.user.nickname || moreMenu.user.username })" v-trap.menu="closeMore" :style="{ left: moreMenu.x + 'px', top: moreMenu.y + 'px' }" @click.stop>
        <button v-if="moreMenu.user.role === 'user' && !moreMenu.user.banned && canSee('admins')" @click="morePick(openManager)">{{ $t('设管理员') }}</button>
        <button v-if="moreMenu.user.role === 'moderator' && canSee('admins')" @click="closeMore(); mod = 'admins'">{{ $t('调整权限') }}</button>
        <button v-if="moreMenu.user.id !== auth.user?.id && canManageUser(moreMenu.user)" class="danger" @click="morePick(delUser)">{{ $t('删除用户') }}</button>
      </div>

      <!-- 主题 toast -->
      <div class="ap-toasts">
        <TransitionGroup name="toast">
          <button type="button" v-for="t in toasts" :key="t.id" class="ap-toast" :class="t.type" :title="$t('点一下关闭')" @click="dismissToast(t.id)">{{ t.msg }}</button>
        </TransitionGroup>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import MarkdownIt from 'markdown-it'
import { full as emoji } from 'markdown-it-emoji'
import mdImgSize from '@/utils/mdImgSize.js'
import * as echarts from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, GraphicComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import api from '@/utils/api.js'
import { humanError } from '@/utils/humanError.js'
import { useAuthStore } from '@/stores/auth.js'
import VisibilitySelect from '@/components/VisibilitySelect.vue'
import AppIcon from '@/design/AppIcon.vue'
import { themeState } from '@/design/theme.js'
import { t } from '@/i18n/index.js'

echarts.use([BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, GraphicComponent, CanvasRenderer])

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
// 预览用 markdown 渲染（与阅读页一致，图片走 /uploads 代理可显示）
const md = new MarkdownIt({ breaks: true, linkify: true, html: false }).use(emoji).use(mdImgSize)

const menus = [
  { id: 'dash', icon: 'chart', label: '仪表盘' },
  { id: 'users', icon: 'users', label: '用户管理', perm: 'users' },
  { id: 'docs', icon: 'doc', label: '笔记管理', perm: 'notes' },
  { id: 'audits', icon: 'search', label: '审核队列', perm: 'audit' },
  { id: 'custompets', icon: 'heart', label: '自定义宠物审核', perm: 'audit' },
  { id: 'comments', icon: 'chat', label: '评论管理', perm: 'comments' },
  { id: 'coins', icon: 'coin', label: '知屿币', perm: 'coins' },
  { id: 'codes', icon: 'ticket', label: '兑换码', perm: 'codes' },
  { id: 'notices', icon: 'megaphone', label: '通知', perm: 'notices' },
  { id: 'digests', icon: 'calendar', label: 'AI 摘要', perm: 'notes' },
  { id: 'ailogs', icon: 'bot', label: 'AI 日志', perm: 'notes' },
  { id: 'series', icon: 'book-open', label: '合集管理', perm: 'notes' },
  { id: 'mall', icon: 'bag', label: '商城管理', perm: 'coins' },
  { id: 'feedback', icon: 'chat', label: '意见反馈' },
  { id: 'crash', icon: 'alert-triangle', label: '崩溃报告', perm: '__admin__' },
  { id: 'beian', icon: 'doc', label: '备案管理', perm: '__admin__' },
  { id: 'admins', icon: 'shield', label: '管理员', perm: 'admins' },
  { id: 'adminlogs', icon: 'list', label: '操作日志', perm: 'admins' },
]
const mod = ref('dash')
const moduleDescs = {
  dash: '站内概况与近 7 天动静，待审笔记点卡片直达审核队列。',
  users: '搜索、封禁、发币、设辅助管理员；勾选后可批量操作。',
  docs: '全站笔记（含私密），可预览、下架、删除；勾选后可批量操作。',
  audits: 'AI 不可用时先上架的笔记，在这里人工复核。',
  custompets: '用户提交的自定义宠物包，通过定档上架、驳回须写理由，作者能看到状态与理由。',
  comments: '全站评论，违规的可直接删除；勾选后可批量删除。',
  coins: '给指定用户发放或扣除知屿币（扣除备注必填），下方是全站流水，可按用户和类型查。',
  codes: '批量生成兑换码，用户可在商城页兑换。',
  notices: '给全站或指定用户（可多选）发系统通知，下方是历史记录。',
  digests: '每日自动生成的站内摘要历史。',
  ailogs: 'AI 使用记录，按时间倒序。',
  series: '全站合集，违规的可隐藏（广场不再展示，章节笔记不动）。',
  mall: '商品上下架与订单记录，下架不影响已买用户。',
  beian: '填写备案信息，保存后官网页脚自动展示。',
  feedback: '用户在帮助页提交的意见反馈（含游客），处理完标已处理。',
  crash: '客户端自动上报的崩溃日志（已脱敏，只留最新 500 条），仅站长可见，看完可删。',
  admins: '辅助管理员的权限调整与取消（在用户管理里新增）。',
  adminlogs: '谁在什么时候封了人、删了笔记、发了币、改了权限，都记在这里可查。',
}
const moduleDesc = computed(() => moduleDescs[mod.value] || '')
// 加载/失败状态：以前每个 load 都静默 catch，接口挂了页面只剩空白和「-」，
// 看着像没数据。改成明说失败原因并给重新加载。
// loading 是计数不是开关：仪表盘并行拉统计+最新列表、搜索连点时，
// 先回来的不该把还在加载的状态清掉；翻页按钮靠它锁定防连点跳页。
const pendingLoads = ref(0)
const loading = computed(() => pendingLoads.value > 0)
const loadError = ref('')
// 失败横幅归属模块：以前全页共用一条，别的模块成功会清掉它、慢请求失败会挂到当前页上。
const loadErrorMod = ref('')
const loadErrorHere = computed(() => !!loadError.value && loadErrorMod.value === mod.value)
const LABEL_MOD = { '仪表盘': 'dash', '用户管理': 'users', '笔记管理': 'docs', '审核队列': 'audits', '评论管理': 'comments', '知屿币': 'coins', '知屿币流水': 'coins', '兑换码': 'codes', '通知': 'notices', '历史通知': 'notices', '意见反馈': 'feedback', '崩溃报告': 'crash', '管理员': 'admins', 'AI 摘要': 'digests', 'AI 日志': 'ailogs', '合集管理': 'series', '自定义宠物审核': 'custompets', '操作日志': 'adminlogs', '商城': 'mall', '备案管理': 'beian' }
function clearLoadError(key) { if (loadErrorMod.value === key) { loadError.value = ''; loadErrorMod.value = '' } }
// 后端英文错误码说人话（forbidden 以前原样弹给辅助管理员）
const ERR_TEXT = { forbidden: '你没有这个操作的权限', unauthorized: '登录已过期，请重新登录', session_revoked: '登录已被下线，请重新登录', not_found: '要找的内容不存在，可能已被删除' }
function errText(e, fallback = '操作失败') {
  const d = e?.response?.data || {}
  if (d.error && ERR_TEXT[d.error]) return t(ERR_TEXT[d.error])
  // 服务端中文人话走 humanError 查词典翻译（英文档不漏中文），
  // 以前原样返回，英文管理员一失败就满屏中文
  if (d.message && !/^[a-z][a-z0-9_]*$/.test(d.message)) return t(d.message)
  const msg = humanError(e, '')
  if (msg) return msg
  const fb = t(fallback)
  return e?.response?.status ? fb + t('（服务器返回 {n}）', { n: e.response.status }) : fb
}
const escapeHtml = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
let loadSeq = 0
// 每模块一条序号：搜索/筛选/翻页直调 loadX 以前不走 runLoad，失败静默
// （只剩旧列表像没点中），慢的旧响应还会盖掉新结果。现在每个 loadX
// 自带序号+失败明说留旧，入口怎么调都一样。
const loadSeqs = {}
function bumpLoadSeq(key) { pendingLoads.value++; return loadSeqs[key] = (loadSeqs[key] || 0) + 1 }
function isStaleLoad(key, seq) { return loadSeqs[key] !== seq }
function endLoad() { pendingLoads.value = Math.max(0, pendingLoads.value - 1) }
// 该模块手里有没有旧数据可看：首次进门就失败时下面空无一物，
// 横幅再说「下面是上次加载的数据」就是谎话（第四刀 390 截图实证）。
function hasStaleData(key) {
  const lists = {
    dash: () => stats.value.users != null || userList.value.length || docList.value.length,
    users: () => userList.value.length, docs: () => docList.value.length,
    audits: () => auditList.value.length, comments: () => commentList.value.length,
    coins: () => coinLogs.value.length, codes: () => codeList.value.length,
    notices: () => noticeHistory.value.length, feedback: () => fbList.value.length,
    crash: () => crList.value.length, admins: () => mgrList.value.length,
    digests: () => digestList.value.length, ailogs: () => aiLogs.value.length,
    series: () => seriesList.value.length, custompets: () => cpList.value.length,
    adminlogs: () => logList.value.length,
    mall: () => goodsList.value.length || orderList.value.length,
    beian: () => beianLoaded.value,
  }
  try { return !!(lists[key] && lists[key]()) } catch { return false }
}
function failLoad(label, e, modOverride) {
  // 仪表盘 clean 子加载（最新注册/最新笔记）失败要挂回 dash：
  // 以前挂 users/docs，仪表盘看不见横幅、还谎报「暂无注册用户」。
  loadErrorMod.value = modOverride || LABEL_MOD[label] || mod.value
  loadError.value = t('{label}加载失败：{err}。', { label: t(label), err: errText(e, '没加载出来') })
    + (hasStaleData(loadErrorMod.value) ? t('下面是上次加载的数据，可能不是最新的。') : t('暂时没有可显示的数据，点重新加载再试。'))
}
async function runLoad(label, fn) {
  const seq = ++loadSeq
  pendingLoads.value++
  clearLoadError(mod.value)
  try { await fn() } catch (e) {
    if (seq === loadSeq) failLoad(LABEL_MOD[label] ? label : (menus.find(m => m.id === label)?.label || label), e)
  } finally { endLoad() }
}
function reloadCurrent() { loadModule(mod.value) }
// 侧栏 17 项装不下：切模块时把选中项滚进视野（?mod= 直达尾部项也不藏在折叠下）
function scrollNavToActive() {
  // 只滚导航容器：scrollIntoView 会连带把整个页面拽下去，
  // 深链 ?mod=adminlogs 进门整页先跳一截（第四刀）。
  const nav = document.querySelector('.ap-nav')
  const on = nav?.querySelector('.ap-nav-item.on')
  if (!nav || !on) return
  const nr = nav.getBoundingClientRect(), or_ = on.getBoundingClientRect()
  if (or_.left < nr.left) nav.scrollLeft -= nr.left - or_.left + 8
  else if (or_.right > nr.right) nav.scrollLeft += or_.right - nr.right + 8
  if (or_.top < nr.top) nav.scrollTop -= nr.top - or_.top + 8
  else if (or_.bottom > nr.bottom) nav.scrollTop += or_.bottom - nr.bottom + 8
}
watch(mod, () => { nextTick(scrollNavToActive) }, { immediate: true })
// 搜索框清除：清掉关键词并立刻按无筛选重查第一页，不让人手动删字再点搜索
function clearSearch(which) {
  if (which === 'users') { uQuery.value = ''; loadUsers(1) }
  else if (which === 'docs') { dQuery.value = ''; loadDocs(1) }
  else if (which === 'comments') { cQuery.value = ''; loadComments(1) }
  else if (which === 'pick') { pickQ.value = ''; loadPickUsers(1) }
  else if (which === 'digests') { dgQuery.value = ''; loadDigests(1) }
  else if (which === 'ailogs') { aiQuery.value = ''; loadAiLogs(1) }
  else if (which === 'series') { srQuery.value = ''; loadSeries(1) }
  else if (which === 'orders') { ordQuery.value = ''; loadOrders(1) }
  else if (which === 'feedback') { fbQuery.value = ''; loadFeedback(1) }
  else if (which === 'crash') { crQuery.value = ''; loadCrashReports(1) }
  else if (which === 'custompets') { cpQuery.value = ''; loadCustomPets(1) }
  else if (which === 'audits') { aQuery.value = ''; loadAudits(1) }
  else if (which === 'coins') { coinQuery.value = ''; loadCoins(1) }
  else if (which === 'codes') { codeQuery.value = ''; loadCodes(1) }
  else if (which === 'notices') { noticeQuery.value = ''; loadNoticeHistory(1) }
  else if (which === 'adminlogs') { logQuery.value = ''; loadAdminLogs(1) }
}
// 一键清除筛选：搜索词与分段筛选一起清、回第一页。
// 以前 ✕ 只清搜索词，分段筛选留着，空态还说「换个筛选试试」却没一键去处。
function clearFilters(which) {
  if (which === 'users') { uQuery.value = ''; uRole.value = ''; uBanned.value = ''; loadUsers(1) }
  else if (which === 'docs') { dQuery.value = ''; dVis.value = ''; dAudit.value = ''; loadDocs(1) }
  else if (which === 'coins') { coinQuery.value = ''; coinReason.value = ''; loadCoins(1) }
  else if (which === 'codes') { codeQuery.value = ''; codeStatusFilter.value = ''; loadCodes(1) }
  else if (which === 'feedback') { fbQuery.value = ''; fbStatus.value = ''; loadFeedback(1) }
  else if (which === 'series') { srQuery.value = ''; srHidden.value = ''; loadSeries(1) }
  else if (which === 'custompets') { cpQuery.value = ''; cpStatus.value = 'pending_review'; loadCustomPets(1) }
  else if (which === 'adminlogs') { logQuery.value = ''; logAction.value = ''; loadAdminLogs(1) }
}
function loadModule(m) {
  if (m === 'dash') { runLoad('仪表盘', async () => { await loadStats(); const jobs = []; if (canSee('users')) jobs.push(loadUsers(1, { clean: true })); if (canSee('docs')) jobs.push(loadDocs(1, { clean: true })); await Promise.all(jobs) }); return }
  const map = { users: () => loadUsers(uPage.value), docs: () => loadDocs(dPage.value), audits: () => loadAudits(aPage.value),
    comments: () => loadComments(cPage.value), coins: () => loadCoins(coinPage.value), codes: () => loadCodes(codePage.value),
    notices: () => loadNoticeHistory(noticePage.value), digests: () => loadDigests(dgPage.value), ailogs: () => loadAiLogs(aiPage.value),
    beian: () => loadBeian(), admins: () => loadManagers(),
    series: () => loadSeries(srPage.value), mall: () => loadMall(), feedback: () => loadFeedback(fbPage.value), crash: () => loadCrashReports(crPage.value), custompets: () => loadCustomPets(cpPage.value),
    adminlogs: () => loadAdminLogs(logPage.value) }
  if (map[m]) runLoad(currentMenu.value?.label || '本页', map[m])
}
// 侧边栏按角色/权限过滤：admin 全显示；moderator 只显示勾选权限的模块（备案管理仅 admin）
const visibleMenus = computed(() => {
  const u = auth.user
  if (!u) return [menus[0]]
  if (u.role === 'admin') return menus
  if (u.role === 'moderator') {
    let perms = []
    try { perms = JSON.parse(u.admin_perms || '[]') } catch (e) { perms = [] }
    return menus.filter(m => !m.perm || perms.includes(m.perm))
  }
  return [menus[0]]
})
const currentMenu = computed(() => menus.find(m => m.id === mod.value))
// 当前账号能不能进某模块（与 visibleMenus 同口径）：仪表盘据此决定
// 要不要拉最新注册/最新笔记——以前无条件拉，moderator 没 users/notes
// 权限时接口 403，整个仪表盘误报「加载失败：无权限」，统计明明加载出来了。
const canSee = (id) => visibleMenus.value.some(m => m.id === id)
// URL 直达守卫：?mod=beian 这类无权限模块以前照样渲染表单/表格壳、只在加载时报 403，
// 看着像坏了。进不了的模块一律回仪表盘并明说。
const canEnter = (id) => menus.some(m => m.id === id) && canSee(id)
// AI 日志的「页面」存的是前端 kind 原始值（editor/note-reader…），说人话再显；
const AI_PAGE_LABELS = { editor: '编辑器', 'note-reader': '笔记阅读', 'docs-reader': '阅览室阅读', 'notes-square': '笔记广场', other: '其他页面' }
const aiPageLabel = (v) => AI_PAGE_LABELS[v] ? t(AI_PAGE_LABELS[v]) : (v ? t('其他页面') : '—')
// 切到管理员模块时刷新列表（在用户管理里设置后能看到）
watch(mod, (v) => {
  if (!canEnter(v)) { mod.value = 'dash'; return }
  // 模块写进 URL：刷新、收藏、把链接发给自己都回到同一模块；后退键也不再直接退出后台
  if (route.query.mod !== v) router.replace({ query: { ...route.query, mod: v } })
  if (v === 'dash') {
    // 切回仪表盘：图表容器可能被 v-if 重建，等 DOM 更新后重置实例并重新渲染
    nextTick(() => {
      if (chart) { chart.dispose(); chart = null }
      initCharts()
      renderCharts()
    })
  }
  loadModule(v)
  window.scrollTo(0, 0)
})
watch(() => route.query.mod, (qm) => {
  if (!qm || qm === mod.value) return
  if (canEnter(qm)) mod.value = qm
  else { toast(t('你没有这个模块的权限，已回到仪表盘'), 'err'); mod.value = 'dash' }
})

// ── 自研弹窗/提示（替换默认 alert/confirm/prompt） ──
const toasts = ref([])
let toastId = 0
const toast = (msg, type = 'ok') => {
  const id = ++toastId
  toasts.value.push({ id, msg, type })
  // 错误话（批量部分失败/失败原因）要看完再走，停留久一倍；点一下可关
  setTimeout(() => dismissToast(id), type === 'err' ? 5200 : 2600)
}
const dismissToast = (id) => { toasts.value = toasts.value.filter(t => t.id !== id) }
const confirmState = ref(null)
const confirmResolve = ref(null)
const askConfirm = ({ title, msg, danger = false }) => {
  // 连点两下叠开两个确认框时，第一个的 promise 永远不回、操作像没点中
  if (confirmState.value) return Promise.resolve(false)
  return new Promise(res => {
    confirmResolve.value = res
    confirmState.value = { title, msg, danger }
  })
}
const confirmOk = () => { const r = confirmResolve.value; confirmState.value = null; confirmResolve.value = null; r?.(true) }
const confirmCancel = () => { const r = confirmResolve.value; confirmState.value = null; confirmResolve.value = null; r?.(false) }
// 拒绝/驳回理由页内填写（填东西不用弹窗）：kind=audit/batch/pet
const rejectState = ref(null)
function openReject(kind, item) {
  rejectState.value = { kind, id: item?.id ?? null, item: item || null, reason: '', error: '' }
}
const goBack = () => router.push('/zhiyu/learn')

// 用户行「更多」菜单（固定定位，避开表格横滚裁剪）；点别处/Esc 关
const moreMenu = ref(null)
function toggleMore(user, ev) {
  if (moreMenu.value?.user.id === user.id) { moreMenu.value = null; return }
  const r = ev.currentTarget.getBoundingClientRect()
  const y = r.bottom + 6 + 150 > window.innerHeight ? Math.max(8, r.top - 150) : r.bottom + 6
  moreMenu.value = { user, x: Math.max(8, Math.min(r.left, window.innerWidth - 190)), y }
}
const closeMore = () => { moreMenu.value = null }
// 先把用户取出来再关菜单：closeMore 后 moreMenu 已是 null，
// 模板里先关菜单再读 moreMenu.user 必抛错、功能全死
function morePick(fn) { const u = moreMenu.value?.user; closeMore(); if (u) fn(u) }
// 仪表盘最新行直达：带上搜索词去对应模块，不用再手动搜一遍
function jumpToUser(u) { uQuery.value = u.username; uRole.value = ''; uBanned.value = ''; uPage.value = 1; mod.value = 'users' }
// 待处理卡直达：预置筛选，不然上次留的「已处理/已上架」筛选让卡上数字对不上列表
function jumpToFeedback() { fbQuery.value = ''; fbStatus.value = 'new'; fbPage.value = 1; mod.value = 'feedback' }
function jumpToCustomPets() { cpQuery.value = ''; cpStatus.value = 'pending_review'; cpPage.value = 1; mod.value = 'custompets' }
function jumpToBanned() { uQuery.value = ''; uRole.value = ''; uBanned.value = '1'; uPage.value = 1; mod.value = 'users' }
function jumpToDoc(d) { dQuery.value = d.title; dVis.value = ''; dAudit.value = ''; dPage.value = 1; mod.value = 'docs' }
// 单条/批量操作防连点：处理中同行按钮锁定，批量整栏锁定
const opsBusy = ref(new Set())
const batchBusy = ref(false)
const batchProgress = ref(null)
async function withOpsBusy(key, fn) {
  if (opsBusy.value.has(key)) return
  opsBusy.value = new Set([...opsBusy.value, key])
  try { await fn() } finally {
    const s2 = new Set(opsBusy.value); s2.delete(key); opsBusy.value = s2
  }
}
// 分页删空末页回上一页：删掉末页最后一条后停在空页、还报「没有符合条件」，
// 其实数据在上一页。空页且总数>0 且页码>1 时自动回退一页重查。
async function clampPage(page, items, total, reload) {
  if (page > 1 && !items.length && total > 0) { await reload(page - 1); return true }
  return false
}
// 翻页回顶：390 列表一页几千像素，点「下一页」在最底部，不回顶新一页
// 还是停在底部（实测 scrollY 5325 不动），要自己滑回顶才看得到新内容。
// 只在页码真变了才滚：同页刷新/操作后重查不许把人从当前行拽走。
function scrollTopIfPageChanged(prevPage, page) {
  if (page !== prevPage) window.scrollTo(0, 0)
}

// ── 仪表盘 ──
const stats = ref({})
const trendDays = computed(() => {
  const days = []
  for (let i = 6; i >= 0; i--) {
    const d = new Date(Date.now() - i * 86400000)
    const pad = (n) => String(n).padStart(2, '0')
    days.push(`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`)
  }
  return days
})
const dayCount = (arr, d) => (arr || []).find(x => String(x.date).startsWith(d))?.count || 0
// ECharts 图表：近 7 天一张图，增长/互动切换（原两图一饼去重，理由见模板注释）
const chartTab = ref('growth')
const chartRef = ref(null)
let chart = null
function initCharts() {
  if (!chartRef.value || chart) return
  chart = echarts.init(chartRef.value)
  window.addEventListener('resize', resizeCharts)
}
function resizeCharts() { chart?.resize() }
watch(chartTab, () => renderCharts())
function renderCharts() {
  if (!chart) return
  try {
    const days = trendDays.value.map(d => d.slice(5))
    // ECharts 跑在 canvas 里不解析 CSS 变量，所以渲染时用 getComputedStyle 把
    // 当前主题变量读成真实色值再喂给它；切主题由下方 watch(themeState) 重绘，
    // 图表颜色随主题走（此前写死暖纸色，玄黑下图例/轴线看不清）。
    const cs = getComputedStyle(document.documentElement)
    const cv = (name, fallback) => cs.getPropertyValue(name).trim() || fallback
    const axis = cv('--text2', '#5c5c60')
    const line = cv('--border', 'rgba(26, 26, 28, .14)')
    const brand = cv('--brand-1', '#26292e')
    const brand2 = cv('--brand-2', '#555b63')
    // 系列色取中间明度：浅底深底都看得清（原 #2f7d6d/#b4442c/#7a7a3a 在玄黑上发暗）
    const teal = '#3aa88f', rust = '#d96a4e', olive = '#a8a85a'
    const base = {
      tooltip: { trigger: 'axis', backgroundColor: cv('--card-bg', '#fff'), borderColor: line, textStyle: { color: cv('--text1', '#1a1a1c') } },
      grid: { left: 34, right: 12, top: 28, bottom: 4 },
      yAxis: { type: 'value', minInterval: 1, axisLabel: { color: axis }, splitLine: { lineStyle: { color: line } } },
    }
    if (chartTab.value === 'growth') {
      const has = trendDays.value.some(d => dayCount(stats.value.users_7, d) || dayCount(stats.value.docs_7, d) || dayCount(stats.value.ai_7_daily, d))
      chart.setOption({
        ...base,
        legend: { data: [t('新增用户'), t('新增笔记'), t('AI 使用次数')], textStyle: { color: axis }, top: 0 },
        graphic: has ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: t('近 7 天暂无新增数据'), fill: axis, fontSize: 13 } }],
        xAxis: { type: 'category', boundaryGap: false, data: days, axisLabel: { color: axis }, axisLine: { lineStyle: { color: line } } },
        series: [
          { name: t('新增用户'), type: 'line', symbol: 'circle', symbolSize: 6, data: trendDays.value.map(d => dayCount(stats.value.users_7, d)), itemStyle: { color: brand }, areaStyle: { opacity: .08, color: brand } },
          { name: t('新增笔记'), type: 'line', symbol: 'circle', symbolSize: 6, data: trendDays.value.map(d => dayCount(stats.value.docs_7, d)), itemStyle: { color: teal }, areaStyle: { opacity: .08, color: teal } },
          { name: t('AI 使用次数'), type: 'line', symbol: 'circle', symbolSize: 6, data: trendDays.value.map(d => dayCount(stats.value.ai_7_daily, d)), itemStyle: { color: rust }, areaStyle: { opacity: .08, color: rust } },
        ],
      }, true)
    } else {
      const has = trendDays.value.some(d => dayCount(stats.value.comments_7, d) || dayCount(stats.value.likes_7, d) || dayCount(stats.value.favorites_7, d))
      chart.setOption({
        ...base,
        legend: { data: [t('新增评论'), t('新增点赞'), t('新增收藏')], textStyle: { color: axis }, top: 0 },
        graphic: has ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: t('近 7 天暂无互动数据'), fill: axis, fontSize: 13 } }],
        xAxis: { type: 'category', data: days, axisLabel: { color: axis }, axisLine: { lineStyle: { color: line } } },
        series: [
          { name: t('新增评论'), type: 'bar', stack: 'total', data: trendDays.value.map(d => dayCount(stats.value.comments_7, d)), itemStyle: { color: brand2 }, barWidth: 22 },
          { name: t('新增点赞'), type: 'bar', stack: 'total', data: trendDays.value.map(d => dayCount(stats.value.likes_7, d)), itemStyle: { color: rust }, barWidth: 22 },
          { name: t('新增收藏'), type: 'bar', stack: 'total', data: trendDays.value.map(d => dayCount(stats.value.favorites_7, d)), itemStyle: { color: olive }, barWidth: 22 },
        ],
      }, true)
    }
  } catch (e) { console.error('图表渲染失败', e) }
}
watch(() => themeState.id, () => renderCharts())
// ── 用户 ──
const uQuery = ref('')
const uRole = ref('')
const uBanned = ref('')
const userList = ref([])
const userTotal = ref(0)
const uPage = ref(1)

// ── 笔记 ──
const dQuery = ref('')
const dVis = ref('')
const dAudit = ref('')
const docList = ref([])
const docTotal = ref(0)
const dPage = ref(1)
const previewDocData = ref(null)
const previewHtml = ref('')

// ── 审核 ──
const aQuery = ref('')
const auditList = ref([])
const auditTotal = ref(0)
const aPage = ref(1)

// 时间说人话：去掉秒（2026-12-27 08:35），原始时间戳带秒看着像日志
const fmtTime = v => v ? String(v).slice(0, 16) : '—'
const roleLabel = r => t({ admin: '站长', moderator: '管理员', user: '用户' }[r] || '—')
// 可见性三档说人话：链接可见以前在行里谎报「私密」，筛不出也下架不了
const visLabel = v => t({ public: '公开', unlisted: '链接可见', private: '私密' }[v] || '私密')
const auditLabel = s => t({ approved: '通过', pending: '待审', blocked: '拒绝' }[s] || '—')

// ── 批量操作 ──
// 后端没有批量接口：批量 = 前端多选 + 逐条调现有单条接口，最后汇总结果；不合规的行（站长/已封禁/
// 已是私密）在执行前过滤并计入“跳过”，不画点了没反应的假按钮。
// 批量选择跨页保留：存条目快照（不只 id），翻页/搜索/筛选都不清，
// 批量时取全部已选（含别页的）；以前 load 一律静默 clear，勾了半天
// 翻个页全没了还没提示。要清只能点「清除选择」。
function useSelection() {
  const picked = ref(new Map())
  const has = (id) => picked.value.has(id)
  const toggle = (id, checked, item) => {
    const m = new Map(picked.value)
    if (checked) m.set(id, item || { id }); else m.delete(id)
    picked.value = m
  }
  // 全选本页只动本页：已全选则取消本页，别页已选不动
  const toggleAll = (items) => {
    const list = items || []
    const all = list.length > 0 && list.every(i => picked.value.has(i.id))
    const m = new Map(picked.value)
    for (const i of list) { if (all) m.delete(i.id); else m.set(i.id, i) }
    picked.value = m
  }
  const clear = () => { picked.value = new Map() }
  const remove = (id) => { const m = new Map(picked.value); m.delete(id); picked.value = m }
  // 批量部分失败后只留失败项勾选，直接再点批量就是只重试失败的
  const keepOnly = (ids) => {
    const keep = new Set(ids)
    picked.value = new Map([...picked.value].filter(([id]) => keep.has(id)))
  }
  const items = () => [...picked.value.values()]
  const count = computed(() => picked.value.size)
  return { has, toggle, toggleAll, clear, remove, keepOnly, items, count }
}
const selUsers = useSelection()
// 能管的用户：站长谁都不能动；辅助管理员不能封禁/删除其他管理员
// （后端同口径 403，前端先藏按钮不让人点了才知道）；自己除外。
const canManageUser = (u) => u.role !== 'admin' && u.id !== auth.user?.id &&
  (auth.user?.role === 'admin' || u.role === 'user')
// 能批量勾选的用户与单行同口径
const selectableUsers = computed(() => userList.value.filter(canManageUser))
const selDocs = useSelection()
const selAudits = useSelection()
const selComments = useSelection()
// 批量条目名字：确认框列对象、失败明细点名都靠它（跨页勾选的对象不在眼前）
// 笔记/待审条目同时带作者昵称与标题：先标题，不然批量确认里
// 列的全是作者名、分不清是哪几篇（第八刀截图实证）
const batchItemLabel = (it) => it.title || it.nickname || it.username ||
  (it.content ? String(it.content).slice(0, 18) : '#' + it.id)
const batchNames = (list) => {
  const names = list.slice(0, 3).map(batchItemLabel).join(t('、'))
  return list.length > 3 ? t('{names} 等 {n} 项', { names, n: list.length }) : names
}
async function runBatch(items, label, fn, after) {
  if (batchBusy.value) return
  batchBusy.value = true
  batchProgress.value = { label, done: 0, total: items.length }
  const failed = []
  let ok = 0
  try {
    for (const it of items) {
      try { await fn(it); ok++ } catch (e) {
        // 已不存在（404，如评论已被别人删掉）：目标已达成，单独计数并
        // 移出勾选——以前留着勾选重试永远失败，失败项又不在本页看不见
        failed.push({ item: it, reason: errText(e, '操作失败'), gone: e?.response?.status === 404 })
      }
      batchProgress.value = { label, done: ok + failed.length, total: items.length }
    }
  } finally { batchBusy.value = false; batchProgress.value = null }
  const gone = failed.filter(f => f.gone)
  const retry = failed.filter(f => !f.gone)
  if (!failed.length) {
    toast(t('{label}已完成 {n} 项', { label: t(label), n: ok }))
  } else {
    let msg = t('{label}完成 {ok} 项', { label: t(label), ok })
    if (gone.length) msg += t('，{n} 项已不存在已跳过', { n: gone.length })
    if (retry.length) msg += t('，失败 {n} 项（失败的已保留勾选，可直接重试）', { n: retry.length })
    const detail = failed.slice(0, 3).map(f => batchItemLabel(f.item) + '（' + f.reason + '）').join(t('、'))
    msg += '。' + t('失败明细：{detail}', { detail }) + (failed.length > 3 ? t('等 {n} 项', { n: failed.length }) : '')
    toast(msg, retry.length ? 'err' : 'ok')
  }
  await after(retry.map(f => f.item))
}
async function batchBanUsers() {
  const list = selUsers.items().filter(u => canManageUser(u) && !u.banned)
  const skip = selUsers.count.value - list.length
  if (!list.length) { toast(skip ? t('所选用户均不可封禁（站长、已封禁或自己）') : t('请先勾选用户'), 'err'); return }
  if (!(await askConfirm({ title: t('批量封禁'), msg: t('确认封禁所选 {n} 位用户？{skip}对象：{names}。封禁后其公开笔记会隐藏。', { n: list.length, names: batchNames(list), skip: skip ? t('（{n} 位不可封禁，已跳过）', { n: skip }) : '' }), danger: true }))) return
  await runBatch(list, '批量封禁', u => api.post(`/admin/users/${u.id}/ban`), async (failed) => { await loadUsers(uPage.value); selUsers.keepOnly(failed.map(x => x.id)) })
}
async function batchDelUsers() {
  const list = selUsers.items().filter(canManageUser)
  const skip = selUsers.count.value - list.length
  if (!list.length) { toast(skip ? t('所选用户均为站长或自己，不可删除') : t('请先勾选用户'), 'err'); return }
  if (!(await askConfirm({ title: t('批量删除用户'), msg: t('确认删除所选 {n} 位用户？{skip}对象：{names}。其全部笔记/评论/个人数据将被清除，不可恢复！其建的群聊将转给剩余成员，已上架宠物/每日一题匿名保留。', { n: list.length, names: batchNames(list), skip: skip ? t('（{n} 位站长/自己，已跳过）', { n: skip }) : '' }), danger: true }))) return
  await runBatch(list, '批量删除用户', u => api.delete(`/admin/users/${u.id}`), async (failed) => { await loadUsers(uPage.value); selUsers.keepOnly(failed.map(x => x.id)) })
}
async function batchUnpublishDocs() {
  const list = selDocs.items().filter(d => d.visibility !== 'private')
  const skip = selDocs.count.value - list.length
  if (!list.length) { toast(skip ? t('所选笔记均已是私密，无需下架') : t('请先勾选笔记'), 'err'); return }
  if (!(await askConfirm({ title: t('批量下架'), msg: t('确认下架所选 {n} 篇笔记？{skip}对象：{names}。转为私密，公开与链接可见的都将看不到。', { n: list.length, names: batchNames(list), skip: skip ? t('（{n} 篇已是私密，已跳过）', { n: skip }) : '' }), danger: true }))) return
  await runBatch(list, '批量下架', d => api.post(`/admin/docs/${d.id}/unpublish`), async (failed) => { await loadDocs(dPage.value); selDocs.keepOnly(failed.map(x => x.id)) })
}
async function batchDelDocs() {
  const list = selDocs.items()
  if (!list.length) { toast(t('请先勾选笔记'), 'err'); return }
  if (!(await askConfirm({ title: t('批量删除笔记'), msg: t('确认删除所选 {n} 篇笔记？对象：{names}。不可恢复！', { n: list.length, names: batchNames(list) }), danger: true }))) return
  await runBatch(list, '批量删除笔记', d => api.delete(`/admin/docs/${d.id}`), async (failed) => { await loadDocs(dPage.value); selDocs.keepOnly(failed.map(x => x.id)) })
}
async function batchApproveAudits() {
  const list = selAudits.items()
  if (!list.length) { toast(t('请先勾选待审笔记'), 'err'); return }
  if (!(await askConfirm({ title: t('批量通过'), msg: t('确认通过所选 {n} 篇待审笔记？对象：{names}。', { n: list.length, names: batchNames(list) }) }))) return
  await runBatch(list, '批量通过', a => api.post(`/admin/audits/${a.id}/approve`), async (failed) => { await loadAudits(aPage.value); selAudits.keepOnly(failed.map(x => x.id)) })
}
function batchRejectAudits() {
  if (!selAudits.count.value) { toast(t('请先勾选待审笔记'), 'err'); return }
  openReject('batch', null)
}
async function submitReject() {
  const st = rejectState.value
  if (!st) return
  const reason = st.reason.trim()
  if (!reason) { st.error = st.kind === 'pet' ? t('驳回必须写理由，作者要照着改') : t('请填写拒绝原因，用户会看到这句'); return }
  if (st.kind === 'batch') {
    const list = selAudits.items()
    if (!list.length) { rejectState.value = null; toast(t('请先勾选待审笔记'), 'err'); return }
    rejectState.value = null
    await runBatch(list, '批量拒绝', a => api.post(`/admin/audits/${a.id}/reject`, { reason }), async (failed) => { await loadAudits(aPage.value); selAudits.keepOnly(failed.map(x => x.id)) })
  } else if (st.kind === 'audit') {
    const a = st.item
    rejectState.value = null
    await withOpsBusy('a' + a.id, async () => { try { await api.post(`/admin/audits/${a.id}/reject`, { reason }); toast(t('已拒绝并下架')); selAudits.remove(a.id); loadAudits(aPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } })
  } else if (st.kind === 'pet') {
    const pet = st.item
    rejectState.value = null
    await withOpsBusy('cp' + pet.id, async () => {
      try {
        await api.post(`/admin/custom-pets/${pet.id}/reject`, { reason })
        toast(t('已驳回，作者能看到理由'))
        loadCustomPets(cpPage.value)
      } catch (e) { toast(errText(e, '操作失败，可以重试'), 'err') }
    })
  }
}
async function batchDelComments() {
  const list = selComments.items()
  if (!list.length) { toast(t('请先勾选评论'), 'err'); return }
  if (!(await askConfirm({ title: t('批量删除评论'), msg: t('确认删除所选 {n} 条评论？对象：{names}。删除后不可恢复。', { n: list.length, names: batchNames(list) }), danger: true }))) return
  await runBatch(list, '批量删除评论', c => api.delete(`/admin/comments/${c.id}`), async (failed) => { await loadComments(cPage.value); selComments.keepOnly(failed.map(x => x.id)) })
}

async function loadStats() {
  const seq = bumpLoadSeq('stats')
  try {
    const d = (await api.get('/admin/stats')).data
    if (isStaleLoad('stats', seq)) return
    stats.value = d
    clearLoadError('dash')
  } catch (e) { if (!isStaleLoad('stats', seq)) failLoad('仪表盘', e) } finally { endLoad() }
}
// 数据就绪后初始化/渲染图表
watch(stats, (s) => {
  if (s && s.users !== undefined) {
    initCharts()
    renderCharts()
  }
})
async function loadUsers(page, opts = {}) {
  const seq = bumpLoadSeq('users')
  const prevPage = uPage.value
  try {
  // clean=仪表盘「最新注册」：不带模块旧筛选、不动模块页码/勾选
  if (!opts.clean) uPage.value = page || 1
    const r = (await api.get('/admin/users', { params: opts.clean ? { page: 1, size: 20 } : { q: uQuery.value, role: uRole.value, banned: uBanned.value, page: uPage.value, size: 20 } })).data
    if (isStaleLoad('users', seq)) return
    if (!opts.clean && await clampPage(uPage.value, r.items || [], r.total || 0, loadUsers)) return
    clearLoadError('users')
    userList.value = r.items || []
    userTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, uPage.value)
  } catch (e) { if (!isStaleLoad('users', seq)) { uPage.value = prevPage; failLoad('用户管理', e, opts.clean ? 'dash' : undefined) } } finally { endLoad() }
}
async function loadDocs(page, opts = {}) {
  const seq = bumpLoadSeq('docs')
  const prevPage = dPage.value
  try {
  if (!opts.clean) dPage.value = page || 1
    const r = (await api.get('/admin/docs', { params: opts.clean ? { page: 1, size: 20 } : { q: dQuery.value, vis: dVis.value, audit: dAudit.value, page: dPage.value, size: 20 } })).data
    if (isStaleLoad('docs', seq)) return
    if (!opts.clean && await clampPage(dPage.value, r.items || [], r.total || 0, loadDocs)) return
    clearLoadError('docs')
    docList.value = r.items || []
    docTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, dPage.value)
  } catch (e) { if (!isStaleLoad('docs', seq)) { dPage.value = prevPage; failLoad('笔记管理', e, opts.clean ? 'dash' : undefined) } } finally { endLoad() }
}
async function loadAudits(page) {
  const seq = bumpLoadSeq('audits')
  const prevPage = aPage.value
  try {
  aPage.value = page || 1
    const r = (await api.get('/admin/audits', { params: { q: aQuery.value, page: aPage.value, size: 20 } })).data
    if (isStaleLoad('audits', seq)) return
    if (await clampPage(aPage.value, r.items || [], r.total || 0, loadAudits)) return
    clearLoadError('audits')
    auditList.value = r.items || []
    auditTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, aPage.value)
  } catch (e) { if (!isStaleLoad('audits', seq)) { aPage.value = prevPage; failLoad('审核队列', e) } } finally { endLoad() }
}

let previewSeq = 0
async function previewDoc(d) {
  const seq = ++previewSeq
  try {
    const r = (await api.get('/admin/docs/' + d.id + '/preview')).data
    if (seq !== previewSeq) return
    previewDocData.value = { ...d, ...r }
    previewHtml.value = md.render(r.content || '')
  } catch (e) {
    if (seq !== previewSeq) return
    previewDocData.value = d
    previewHtml.value = '<p>' + t('正文没加载出来：{err}。关掉重试一次。', { err: escapeHtml(errText(e, '没加载出来')) }) + '</p>'
  }
}

async function banUser(u) { if (!(await askConfirm({ title: t('封禁用户'), msg: t('确认封禁 {name}？封禁后其公开笔记会隐藏。', { name: u.username }), danger: true }))) return; await withOpsBusy('u' + u.id, async () => { try { await api.post(`/admin/users/${u.id}/ban`); toast(t('已封禁 {name}', { name: u.username })); selUsers.remove(u.id); loadUsers(uPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } }) }
async function unbanUser(u) { await withOpsBusy('u' + u.id, async () => { try { await api.post(`/admin/users/${u.id}/unban`); toast(t('已解封 {name}', { name: u.username })); selUsers.remove(u.id); loadUsers(uPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } }) }
async function delUser(u) { if (!(await askConfirm({ title: t('删除用户'), msg: t('确认删除用户 {name}？其全部笔记/评论/个人数据将被清除，不可恢复！其建的群聊将转给剩余成员，已上架宠物/每日一题匿名保留。', { name: u.username }), danger: true }))) return; await withOpsBusy('u' + u.id, async () => { try { await api.delete(`/admin/users/${u.id}`); toast(t('已删除用户')); selUsers.remove(u.id); loadUsers(uPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } }) }
async function openManager(u) {
  // 用户列表一键设为辅助管理员（默认：审核/笔记/评论），精细权限在「管理员」模块调整
  if (!(await askConfirm({ title: t('设为辅助管理员'), msg: t('确认将 {name} 设为辅助管理员？（默认权限：审核/笔记/评论）', { name: u.username }) }))) return
  await withOpsBusy('mgr' + u.id, async () => {
    try {
      await api.post('/admin/managers', { user_id: u.id, role: 'moderator', perms: ['audit', 'notes', 'comments'] })
      toast(t('已设为辅助管理员，可在「管理员」模块调整权限'))
      loadUsers(uPage.value)
    } catch (e) { toast(errText(e, '操作失败'), 'err') }
  })
}

async function unpublishDoc(d) { if (!(await askConfirm({ title: t('下架笔记'), msg: t('确认下架「{title}」？（转为私密）', { title: d.title }), danger: true }))) return; await withOpsBusy('d' + d.id, async () => { try { await api.post(`/admin/docs/${d.id}/unpublish`); toast(t('已下架')); selDocs.remove(d.id); loadDocs(dPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } }) }
async function delDoc(d) { if (!(await askConfirm({ title: t('删除笔记'), msg: t('确认删除笔记「{title}」？不可恢复！', { title: d.title }), danger: true }))) return; await withOpsBusy('d' + d.id, async () => { try { await api.delete(`/admin/docs/${d.id}`); toast(t('已删除笔记')); selDocs.remove(d.id); loadDocs(dPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } }) }

async function approveAudit(a) { const visMsg = a.visibility === 'public' ? t('确认通过「{title}」？通过后这篇笔记公开可见。', { title: a.title }) : a.visibility === 'unlisted' ? t('确认通过「{title}」？它是链接可见，通过后仍只有拿到链接的人能看。', { title: a.title }) : t('确认通过「{title}」？它是私密笔记，通过后仍只有作者自己能看。', { title: a.title }); if (!(await askConfirm({ title: t('通过审核'), msg: visMsg }))) return; await withOpsBusy('a' + a.id, async () => { try { await api.post(`/admin/audits/${a.id}/approve`); toast(t('已通过审核')); selAudits.remove(a.id); loadAudits(aPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } }) }
function rejectAudit(a) { openReject('audit', a) }

// ── 评论管理 ──
const cQuery = ref('')
const cExpand = ref(null)
const commentList = ref([])
const commentTotal = ref(0)
const cPage = ref(1)
async function loadComments(page) {
  const seq = bumpLoadSeq('comments')
  const prevPage = cPage.value
  try {
  cPage.value = page || 1
    const r = (await api.get('/admin/comments', { params: { q: cQuery.value, page: cPage.value, size: 20 } })).data
    if (isStaleLoad('comments', seq)) return
    if (await clampPage(cPage.value, r.items || [], r.total || 0, loadComments)) return
    clearLoadError('comments')
    commentList.value = r.items || []
    commentTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, cPage.value)
  } catch (e) { if (!isStaleLoad('comments', seq)) { cPage.value = prevPage; failLoad('评论管理', e) } } finally { endLoad() }
}
async function delComment(c) {
  if (!(await askConfirm({ title: t('删除评论'), msg: t('确认删除{name}的这条评论？「{text}」删除后不可恢复。', { name: c.nickname || c.username || t('用户', { ctx: 'admin' }), text: String(c.content || '').slice(0, 40) }), danger: true }))) return
  await withOpsBusy('c' + c.id, async () => { try { await api.delete(`/admin/comments/${c.id}`); toast(t('已删除评论')); selComments.remove(c.id); loadComments(cPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } })
}

// ── 知屿币 ──
const coinUserQ = ref('')
const coinUserResults = ref([])
const coinSel = ref(null)
const noticeUserQ = ref('')
const noticeUserResults = ref([])
const noticeSelList = ref([])
const userSelOpen = ref({ coin: false, notice: false })
// 失焦延时关下拉（给 mousedown 选人留时间）；setTimeout 不能写模板里，
// Vue 模板不暴露它、每次失焦都抛错且下拉关不掉
function closeCoinSelSoon() { setTimeout(() => { userSelOpen.value.coin = false }, 200) }
// 发币搜人状态：找/没找到/失败分开说；序号防竞态（慢的旧响应不盖新结果）
const coinSearchState = ref('')
let coinSearchSeq = 0
async function searchUsers(which) {
  const q = which === 'coin' ? coinUserQ.value : noticeUserQ.value
  if (!q.trim()) {
    if (which === 'coin') { coinUserResults.value = []; coinSearchState.value = '' }
    else noticeUserResults.value = []
    return
  }
  const seq = which === 'coin' ? ++coinSearchSeq : 0
  if (which === 'coin') coinSearchState.value = 'searching'
  try {
    const r = (await api.get('/admin/users', { params: { q: q.trim(), size: 8 } })).data
    if (which === 'coin' && seq !== coinSearchSeq) return
    const items = r.items || []
    if (which === 'coin') { coinUserResults.value = items; coinSearchState.value = items.length ? '' : 'empty' }
    else noticeUserResults.value = items
  } catch (e) {
    if (which === 'coin' && seq !== coinSearchSeq) return
    if (which === 'coin') { coinUserResults.value = []; coinSearchState.value = 'error' }
    else noticeUserResults.value = []
  }
}
function onCoinQueryInput() {
  // 改了搜索字就取消旧选择：不然框里显示新名字、币却发给上一个人
  if (coinSel.value && coinUserQ.value !== coinSel.value.name) coinSel.value = null
  searchUsers('coin')
}
function pickUser(which, u) {
  if (which === 'coin') {
    coinSel.value = { id: u.id, name: u.nickname || u.username }
    coinUserQ.value = u.nickname || u.username
  } else {
    // 通知：支持多选（去重）
    if (!noticeSelList.value.some(x => x.id === u.id)) {
      noticeSelList.value.push({ id: u.id, name: u.nickname || u.username })
    }
    noticeUserQ.value = ''
  }
  userSelOpen.value[which] = false
}
const granting = ref(false)
const coinMode = ref('grant')
const coinReason = ref('')
const coinReasonOptions = [
  { value: 'admin_grant', label: '管理员发放' },
  { value: 'admin_deduct', label: '管理员扣除' },
  { value: 'checkin', label: '每日签到' },
  { value: 'focus_done', label: '专注奖励' },
  { value: 'note_published', label: '发布笔记' },
  { value: 'note_liked', label: '笔记被点赞' },
  { value: 'note_favorited', label: '笔记被收藏' },
  { value: 'note_commented', label: '发表评论' },
  { value: 'note_received_comment', label: '收到评论' },
  { value: 'note_rating', label: '笔记评分' },
  { value: 'note_shared', label: '笔记被分享' },
  { value: 'read', label: '阅读奖励' },
  { value: 'first_comment', label: '首次评论' },
  { value: 'achievement', label: '成就奖励' },
  { value: 'redeem_code', label: '兑换码' },
  { value: 'note_buy', label: '购买笔记' },
  { value: 'note_sold', label: '笔记售出' },
  { value: 'mall_buy', label: '商城购买' },
  { value: 'exchange_badge', label: '买徽章' },
  { value: 'exchange_ai_quota', label: '买 AI 额度' },
  { value: 'exchange_pin', label: '买置顶' },
  { value: 'pet_unlock', label: '解锁宠物' },
]
const coinAmount = ref(100)
const coinNote = ref('')
const coinQuery = ref('')
const coinLogs = ref([])
const coinTotal = ref(0)
const coinPage = ref(1)
async function grantCoins() {
  if (granting.value) return
  if (!coinSel.value) { toast(t('请先从下拉里选择用户'), 'err'); return }
  if (!Number.isInteger(coinAmount.value) || coinAmount.value < 1 || coinAmount.value > 100000) { toast(t('数量请填 1 到 100000 的整数'), 'err'); return }
  const deduct = coinMode.value === 'deduct'
  if (deduct && !coinNote.value.trim()) { toast(t('扣币备注必填，写清为什么扣，用户会收到通知'), 'err'); return }
  if (!(await askConfirm(deduct
    ? { title: t('扣除知屿币'), msg: t('确认扣除 {name} 的 {n} 知屿币？原因「{note}」会通知他，余额不足会直接拒绝、不会扣成负数。', { name: coinSel.value.name, n: coinAmount.value, note: coinNote.value.trim() }), danger: true }
    : { title: t('发放知屿币'), msg: t('确认给 {name} 发放 {n} 知屿币？{note}', { name: coinSel.value.name, n: coinAmount.value, note: coinNote.value.trim() ? t('备注「{note}」会通知他。', { note: coinNote.value.trim() }) : t('发放后用户会收到通知。') }) }))) return
  if (granting.value) return
  granting.value = true
  try {
    await api.post(deduct ? '/admin/coins/deduct' : '/admin/coins/grant', { user_id: coinSel.value.id, amount: coinAmount.value, note: coinNote.value })
    toast(deduct ? t('已扣除 {name} 的 {n} 知屿币', { name: coinSel.value.name, n: coinAmount.value }) : t('已给 {name} 发放 {n} 知屿币', { name: coinSel.value.name, n: coinAmount.value }))
    coinNote.value = ''
    coinSel.value = null
    coinUserQ.value = ''
    // 清掉流水旧筛选：不然刚发的这条被藏住，看着像没发成功
    coinQuery.value = ''
    coinReason.value = ''
    loadCoins(1)
  } catch (e) { toast(errText(e, '操作失败'), 'err') } finally { granting.value = false }
}
async function loadCoins(page) {
  const seq = bumpLoadSeq('coins')
  const prevPage = coinPage.value
  try {
  coinPage.value = page || 1
    const r = (await api.get('/admin/coins/logs', { params: { q: coinQuery.value, reason: coinReason.value, page: coinPage.value, size: 20 } })).data
    if (isStaleLoad('coins', seq)) return
    if (await clampPage(coinPage.value, r.items || [], r.total || 0, loadCoins)) return
    clearLoadError('coins')
    coinLogs.value = r.items || []
    coinTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, coinPage.value)
  } catch (e) { if (!isStaleLoad('coins', seq)) { coinPage.value = prevPage; failLoad('知屿币流水', e) } } finally { endLoad() }
}

// ── 兑换码 ──
const genning = ref(false)
const codeAmount = ref(100)
const codeCount = ref(10)
const codeDays = ref(0)
const newCodes = ref([])
const codeQuery = ref('')
const codeStatusFilter = ref('')
const codeList = ref([])
const codeTotal = ref(0)
const codePage = ref(1)
function codeStatus(cd) {
  if (cd.used_by) return { label: '已使用', cls: 'st-ok' }
  if (cd.expires_at && new Date(String(cd.expires_at).replace(' ', 'T')) < new Date()) return { label: '已过期', cls: 'st-bad' }
  return { label: '待使用', cls: '' }
}
async function genCodes() {
  if (genning.value) return
  if (!Number.isInteger(codeAmount.value) || codeAmount.value < 1 || codeAmount.value > 100000) { toast(t('面值请填 1 到 100000 的整数'), 'err'); return }
  if (!Number.isInteger(codeCount.value) || codeCount.value < 1 || codeCount.value > 200) { toast(t('数量请填 1 到 200'), 'err'); return }
  if (!Number.isInteger(codeDays.value) || codeDays.value < 0 || codeDays.value > 3650) { toast(t('有效期天数请填 0 到 3650（0 表示永久有效）'), 'err'); return }
  if (!(await askConfirm({ title: t('生成兑换码'), msg: t('确认生成 {count} 个面值 {amount} 知屿币的兑换码（{valid}）？谁拿到码谁就能兑，未使用的可在下方作废。', { count: codeCount.value, amount: codeAmount.value, valid: codeDays.value ? t('{n} 天内有效', { n: codeDays.value }) : t('永久有效') }) }))) return
  genning.value = true
  try {
    const r = (await api.post('/admin/codes/generate', { amount: codeAmount.value, count: codeCount.value, days: codeDays.value })).data
    newCodes.value = r.codes || []
    toast(t('已生成 {n} 个兑换码', { n: newCodes.value.length }))
    codeQuery.value = ''
    codeStatusFilter.value = ''
    loadCodes(1)
  } catch (e) { toast(errText(e, '操作失败'), 'err') } finally { genning.value = false }
}
async function loadCodes(page) {
  const seq = bumpLoadSeq('codes')
  const prevPage = codePage.value
  try {
  codePage.value = page || 1
    const r = (await api.get('/admin/codes', { params: { q: codeQuery.value, status: codeStatusFilter.value, page: codePage.value, size: 20 } })).data
    if (isStaleLoad('codes', seq)) return
    if (await clampPage(codePage.value, r.items || [], r.total || 0, loadCodes)) return
    clearLoadError('codes')
    codeList.value = r.items || []
    codeTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, codePage.value)
  } catch (e) { if (!isStaleLoad('codes', seq)) { codePage.value = prevPage; failLoad('兑换码', e) } } finally { endLoad() }
}
async function copyText(text, okMsg) {
  try {
    if (!navigator.clipboard?.writeText) throw new Error('no clipboard')
    await navigator.clipboard.writeText(text)
    toast(okMsg)
  } catch (e) { toast(t('复制没成功，长按或手动选中复制'), 'err') }
}
function copyCode(c) { copyText(c, t('已复制：{code}', { code: c })) }
function copyAllCodes() { copyText(newCodes.value.join('\n'), t('已复制全部 {n} 个兑换码', { n: newCodes.value.length })) }
async function revokeCode(cd) {
  if (!(await askConfirm({ title: t('作废兑换码'), msg: t('确认作废兑换码 {code}（面值 {amount} 知屿币）？作废后谁都兑不了，不可恢复。', { code: cd.code, amount: cd.amount }), danger: true }))) return
  await withOpsBusy('code' + cd.id, async () => {
    try { await api.delete(`/admin/codes/${cd.id}`); toast(t('兑换码已作废')); loadCodes(codePage.value) }
    catch (e) { toast(errText(e, '作废没成功，可以重试'), 'err') }
  })
}

// ── 通知 ──
const noticeTarget = ref('all')
// VisibilitySelect 直接渲染 label 不翻译，这里用 computed 让 label 随语言走
const noticeTargetOptions = computed(() => [
  { value: 'all', label: t('全站用户') },
  { value: 'one', label: t('指定用户（可多选）') },
])
// 通知：页内选人（列表直接勾选即选，搜索可选）
const userPickOpen = ref(false)
const pickQ = ref('')
const pickUsers = ref([])
const pickTotal = ref(0)
const pickPage = ref(1)
const pickError = ref('')
let pickSeq = 0
async function loadPickUsers(page) {
  // 输入即搜：序号防竞态，慢的旧响应不盖新关键词的结果
  const seq = ++pickSeq
  pickPage.value = page || 1
  pickError.value = ''
  try {
    const r = (await api.get('/admin/users', { params: { q: pickQ.value, page: pickPage.value, size: 20 } })).data
    if (seq !== pickSeq) return
    pickUsers.value = r.items || []
    pickTotal.value = r.total || 0
  } catch (e) {
    if (seq !== pickSeq) return
    pickUsers.value = []
    pickTotal.value = 0
    pickError.value = t('用户列表没加载出来：{err}，可以重试。', { err: errText(e, '没加载出来') })
  }
}
function openUserPick() {
  userPickOpen.value = !userPickOpen.value
  if (userPickOpen.value) { pickQ.value = ''; loadPickUsers(1) }
}
function toggleNoticeUser(u, checked) {
  if (checked) {
    if (!noticeSelList.value.some(x => x.id === u.id)) noticeSelList.value.push({ id: u.id, name: u.nickname || u.username })
  } else {
    noticeSelList.value = noticeSelList.value.filter(x => x.id !== u.id)
  }
}

const noticeQuery = ref('')
const noticeHistory = ref([])
const noticeExpand = ref(null)
const noticeTotal = ref(0)
const noticePage = ref(1)
async function loadNoticeHistory(page) {
  const seq = bumpLoadSeq('notices')
  const prevPage = noticePage.value
  try {
  noticePage.value = page || 1
  const r = (await api.get('/admin/notices/history', { params: { q: noticeQuery.value, page: noticePage.value, size: 20 } })).data || {}
  if (isStaleLoad('notices', seq)) return
    if (await clampPage(noticePage.value, r.items || [], r.total || 0, loadNoticeHistory)) return
    clearLoadError('notices')
  noticeHistory.value = r.items || []
  noticeTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, noticePage.value)
  } catch (e) { if (!isStaleLoad('notices', seq)) { noticePage.value = prevPage; failLoad('历史通知', e) } } finally { endLoad() }
}

const sendingNotice = ref(false)
const noticeTitle = ref('')
const noticeContent = ref('')
async function sendNotice() {
  if (sendingNotice.value) return
  if (!noticeContent.value.trim()) { toast(t('通知内容不能为空'), 'err'); return }
  if (noticeTarget.value === 'one' && !noticeSelList.value.length) { toast(t('请至少选择一个用户'), 'err'); return }
  const who = noticeTarget.value === 'all' ? t('全站用户') : t('选中的 {n} 位用户', { n: noticeSelList.value.length })
  const summary = noticeContent.value.trim().slice(0, 60)
  const titleText = noticeTitle.value.trim() || t('系统通知')
  if (!(await askConfirm({ title: t('发送系统通知'), msg: t('确认把「{title}」发给{who}？内容：「{summary}」发出去撤不回来。', { title: titleText, who, summary: summary + (noticeContent.value.trim().length > 60 ? '…' : '') }), danger: noticeTarget.value === 'all' }))) return
  sendingNotice.value = true
  try {
    const target = noticeTarget.value === 'all' ? 'all' : noticeSelList.value.map(x => x.id)
    const r = (await api.post('/admin/notices', { target, title: noticeTitle.value, content: noticeContent.value })).data
    toast(t('已发送给 {n} 位用户', { n: r.sent }))
    noticeTitle.value = ''
    noticeContent.value = ''
    noticeQuery.value = ''
    loadNoticeHistory(1)
    noticeSelList.value = []
    userPickOpen.value = false
    noticeUserQ.value = ''
  } catch (e) { toast(errText(e, '操作失败'), 'err') } finally { sendingNotice.value = false }
}

// ── 意见反馈 ──
// 后端 /admin/feedback 是 require_backend（站长/辅助管理员都能看），菜单不设权限点与后端同口径。
const fbQuery = ref('')
const fbStatus = ref('')
const fbList = ref([])
const fbTotal = ref(0)
const fbPage = ref(1)
const crashOpen = ref({})
const fbReply = ref({})
const fbExpand = ref({})
const fbCatLabel = c => t({ bug: '问题反馈', suggestion: '功能建议', account: '账号问题', other: '其他' }[c] || '其他')
const fbStatusLabel = st => t({ new: '待处理', read: '已读', done: '已处理' }[st] || '状态未知')
async function loadFeedback(page) {
  const seq = bumpLoadSeq('feedback')
  const prevPage = fbPage.value
  try {
  fbPage.value = page || 1
  const r = (await api.get('/admin/feedback', { params: { q: fbQuery.value, status: fbStatus.value, page: fbPage.value, size: 20 } })).data
  if (isStaleLoad('feedback', seq)) return
    if (await clampPage(fbPage.value, r.items || [], r.total || 0, loadFeedback)) return
    clearLoadError('feedback')
  fbList.value = r.items || []
  // 回复草稿不被重查冲掉：刷新/翻页/标状态后重查以前整表重建，
  // 写了一半的回复全没。本地有未保存草稿（与服务器已存回复不同）就留着。
  const nextReply = { ...fbReply.value }
  for (const f of fbList.value) {
    if (nextReply[f.id] == null || nextReply[f.id] === '' || nextReply[f.id] === f.reply) nextReply[f.id] = f.reply || ''
  }
  fbReply.value = nextReply
  fbTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, fbPage.value)
  } catch (e) { if (!isStaleLoad('feedback', seq)) { fbPage.value = prevPage; failLoad('意见反馈', e) } } finally { endLoad() }
}
async function setFeedbackStatus(f, status) {
  await withOpsBusy('fb' + f.id, async () => {
    try {
      await api.patch(`/admin/feedback/${f.id}`, { status })
      toast(t('已标为{status}', { status: fbStatusLabel(status) }))
      // 筛选着某个状态时改完这条就不再属于本页，重查当前页（删空末页自动回上一页）
      if (fbStatus.value && fbStatus.value !== status) loadFeedback(fbPage.value)
      else f.status = status
    } catch (e) { toast(errText(e, '操作失败，可以重试'), 'err') }
  })
}
async function replyFeedback(f) {
  if (!(fbReply.value[f.id] || '').trim() &&
      !(await askConfirm({ title: t('不回复就标已处理'), msg: t('回复框是空的。标为已处理后，用户只会看到「已处理」却没有答复，确认这样做？') }))) return
  await withOpsBusy('fbr' + f.id, async () => {
    try {
      await api.patch(`/admin/feedback/${f.id}`, { status: 'done', reply: fbReply.value[f.id] || '' })
      f.status = 'done'; f.reply = fbReply.value[f.id] || ''
      // 筛选着待处理/已读时回复完这条已不属于本页，重查（与标状态同口径）
      if (fbStatus.value && fbStatus.value !== 'done') loadFeedback(fbPage.value)
      toast(t('回复已保存，用户能在「我的反馈」里看到'))
    } catch (e) { toast(errText(e, '回复没保存上，可以重试'), 'err') }
  })
}
async function loadCrashLog(f) {
  if (crashOpen.value[f.id]) { const m = { ...crashOpen.value }; delete m[f.id]; crashOpen.value = m; return }
  await withOpsBusy('fbc' + f.id, async () => {
    try {
      const r = (await api.get(`/admin/feedback/${f.id}`)).data
      crashOpen.value = { ...crashOpen.value, [f.id]: r.crash_log || t('（崩溃日志为空）') }
    } catch (e) { toast(errText(e, '崩溃日志没加载出来，可以重试'), 'err') }
  })
}

// ── 崩溃报告（仅站长，后端 require_role('admin')，菜单 perm __admin__ 同口径） ──
const crQuery = ref('')
const crList = ref([])
const crTotal = ref(0)
const crPage = ref(1)
const crOpen = ref({})
async function loadCrashReports(page) {
  const seq = bumpLoadSeq('crash')
  const prevPage = crPage.value
  try {
    crPage.value = page || 1
    const r = (await api.get('/admin/crash-reports', { params: { q: crQuery.value, page: crPage.value, size: 20 } })).data
    if (isStaleLoad('crash', seq)) return
    if (await clampPage(crPage.value, r.items || [], r.total || 0, loadCrashReports)) return
    clearLoadError('crash')
    crList.value = r.items || []
    crTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, crPage.value)
  } catch (e) { if (!isStaleLoad('crash', seq)) { crPage.value = prevPage; failLoad('崩溃报告', e) } } finally { endLoad() }
}
async function loadCrashDetail(c) {
  if (crOpen.value[c.id]) { const m = { ...crOpen.value }; delete m[c.id]; crOpen.value = m; return }
  await withOpsBusy('cr' + c.id, async () => {
    try {
      const r = (await api.get(`/admin/crash-reports/${c.id}`)).data
      crOpen.value = { ...crOpen.value, [c.id]: r.body || t('（崩溃日志为空）') }
    } catch (e) { toast(errText(e, '崩溃日志没加载出来，可以重试'), 'err') }
  })
}
async function deleteCrashReport(c) {
  if (!(await askConfirm({ title: t('删除崩溃报告'), msg: t('确认删除这条崩溃报告？删除后全文一并清除，不可恢复。'), danger: true }))) return
  await withOpsBusy('cr' + c.id, async () => {
    try {
      await api.delete(`/admin/crash-reports/${c.id}`)
      toast(t('已删除这条崩溃报告'))
      loadCrashReports(crPage.value)
    } catch (e) { toast(errText(e, '崩溃报告没删掉，可以重试'), 'err') }
  })
}

// ── 管理员管理 ──
const permKeys = ['audit', 'notes', 'comments', 'coins', 'codes', 'users', 'notices', 'admins']
// 权限名以接口回的 perm_labels 为准（与后端 PERM_LABELS 同一份），本地只作兜底
const permLabels = ref({ audit: '内容审核', notes: '笔记管理', comments: '评论管理', coins: '知屿币', codes: '兑换码', users: '用户管理', notices: '通知', admins: '管理员管理' })
const mgrList = ref([])
async function loadManagers() {
  const seq = bumpLoadSeq('admins')
  try {
    const d = (await api.get('/admin/managers')).data || {}
    if (isStaleLoad('admins', seq)) return
    mgrList.value = d.items || []
    if (d.perm_labels) permLabels.value = { ...permLabels.value, ...d.perm_labels }
    clearLoadError('admins')
  } catch (e) { if (!isStaleLoad('admins', seq)) failLoad('管理员', e) } finally { endLoad() }
}
// 用户行发币：跳知屿币页并预选好人，在页面表单里填数量/备注（不用弹窗）
function openCoinFor(u) {
  coinMode.value = 'grant'
  // 上一个人的备注/数量不清会带到新选的人头上（备注会通知他）
  coinNote.value = ''
  coinAmount.value = 100
  coinSel.value = { id: u.id, name: u.nickname || u.username }
  coinUserQ.value = u.nickname || u.username
  mod.value = 'coins'
  window.scrollTo(0, 0)
}
// 权限设置行内展开
const permEdit = ref(null)
const permSaving = ref(false)
function openPerm(m) {
  permEdit.value = permEdit.value?.id === m.id ? null : { id: m.id, username: m.username, nickname: m.nickname, perms: [...(m.perms || [])] }
}
async function savePerm() {
  if (permSaving.value || !permEdit.value) return
  const permNames = permEdit.value.perms.map(k => t(permLabels.value[k] || k)).join(t('、')) || t('无（等于取消全部权限）')
  if (!(await askConfirm({ title: t('保存权限'), msg: t('确认把 {name} 的权限设为：{perms}？保存后立即生效。', { name: permEdit.value.nickname || permEdit.value.username, perms: permNames }) }))) return
  permSaving.value = true
  try {
    await api.post('/admin/managers', { user_id: permEdit.value.id, role: 'moderator', perms: permEdit.value.perms })
    toast(t('权限已保存'))
    permEdit.value = null
    loadManagers()
  } catch (e) { toast(errText(e, '操作失败'), 'err') } finally { permSaving.value = false }
}
// 取消管理员（带确认弹窗）
async function removeManager(m) {
  if (!(await askConfirm({ title: t('取消管理员'), msg: t('确认取消 {name} 的辅助管理员身份？取消后他立即失去后台权限，变回普通用户，账号与数据不受影响。', { name: m.nickname || m.username }), danger: true }))) return
  await withOpsBusy('mgr' + m.id, async () => {
    try {
      await api.post('/admin/managers', { user_id: m.id, role: 'user', perms: [] })
      toast(t('已取消管理员'))
      loadManagers()
    } catch (e) { toast(errText(e, '操作失败'), 'err') }
  })
}

// ── AI 每日摘要 ──
const dgQuery = ref('')
const dgExpand = ref(null)
const digestList = ref([])
const digestTotal = ref(0)
const dgPage = ref(1)
async function loadDigests(page) {
  const seq = bumpLoadSeq('digests')
  const prevPage = dgPage.value
  try {
  dgPage.value = page || 1
    const r = (await api.get('/admin/digests', { params: { q: dgQuery.value, page: dgPage.value, size: 20 } })).data
    if (isStaleLoad('digests', seq)) return
    if (await clampPage(dgPage.value, r.items || [], r.total || 0, loadDigests)) return
    clearLoadError('digests')
    digestList.value = r.items || []
    digestTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, dgPage.value)
  } catch (e) { if (!isStaleLoad('digests', seq)) { dgPage.value = prevPage; failLoad('AI 摘要', e) } } finally { endLoad() }
}

// ── 备案管理 ──
const beian = ref({ icp_no: '', icp_link: '', gongan_no: '', gongan_link: '' })
// 页脚预览：图标随前端打包（官方图标本地化），链接留空时按备案号自动拼官方查询地址
const gonganIcon = '/gongan-beian.png'
const adminGonganHref = computed(() => {
  if (beian.value.gongan_link) return beian.value.gongan_link
  const code = String(beian.value.gongan_no || '').replace(/\D/g, '')
  return code ? `https://beian.mps.gov.cn/#/query/webSearch?code=${code}` : 'https://beian.mps.gov.cn/'
})
const beianLoaded = ref(false)
const beianDirty = ref(false)
async function loadBeian() {
  // 有未保存编辑时不重新加载覆盖：切走再回来改了一半悄悄变回旧值最坑
  if (beianDirty.value && beianLoaded.value) return
  const seq = bumpLoadSeq('beian')
  // 加载失败时表单是空的：不标已加载、保存按钮禁用，防止空表单把官网页脚备案覆盖没
  beianLoaded.value = false
  try {
    const d = (await api.get('/admin/site-config')).data
    if (isStaleLoad('beian', seq)) return
    Object.assign(beian.value, d)
    beianLoaded.value = true
    clearLoadError('beian')
  } catch (e) { if (!isStaleLoad('beian', seq)) failLoad('备案管理', e) } finally { endLoad() }
}
const savingBeian = ref(false)
const beianError = ref('')
// 保存前先校验格式：填错直接明说并留在本页，输入原样保留，不让错字挂上官网页脚
function validateBeian() {
  const b = beian.value
  if (b.icp_no.trim() && !/^[\u4e00-\u9fa5]ICP[备证]\d{6,}号(-\d+)?$/.test(b.icp_no.trim()))
    return t('ICP 备案号格式不对，应像「粤ICP备2025000000号」（省简称+ICP备+数字+号），改好再保存。')
  if (b.gongan_no.trim() && !/^[\u4e00-\u9fa5]公网安备\s?\d{10,}号$/.test(b.gongan_no.trim()))
    return t('公安备案号格式不对，应像「粤公网安备 44030000000000号」，改好再保存。')
  for (const [v, label] of [[b.icp_link, 'ICP 链接'], [b.gongan_link, '公安链接']]) {
    if (v.trim() && !/^https?:\/\/\S+$/.test(v.trim()))
      return t('{label}格式不对，要以 http:// 或 https:// 开头（留空用默认），改好再保存。', { label: t(label) })
  }
  return ''
}
async function saveBeian() {
  if (savingBeian.value) return
  for (const k of ['icp_no', 'icp_link', 'gongan_no', 'gongan_link']) beian.value[k] = String(beian.value[k] || '').trim()
  beianError.value = validateBeian()
  if (beianError.value) return
  if (!(await askConfirm({ title: t('保存备案信息'), msg: t('确认保存？保存后官网页脚立即按新内容展示，填错了访客会看到错的备案号。') }))) return
  savingBeian.value = true
  try {
    await api.post('/admin/site-config', beian.value)
    beianDirty.value = false
    toast(t('备案信息已保存，主页页脚将展示'))
  } catch (e) {
    beianError.value = t('{err}，你填的内容还在，改好再保存。', { err: errText(e, '保存失败') })
  } finally { savingBeian.value = false }
}

// ── AI 日志 ──
const aiQuery = ref('')
const aiLogs = ref([])
const aiExpand = ref(null)
const aiLogTotal = ref(0)
const aiPage = ref(1)
async function loadAiLogs(page) {
  const seq = bumpLoadSeq('ailogs')
  const prevPage = aiPage.value
  try {
  aiPage.value = page || 1
    const r = (await api.get('/admin/ai-logs', { params: { q: aiQuery.value, page: aiPage.value, size: 20 } })).data
    if (isStaleLoad('ailogs', seq)) return
    if (await clampPage(aiPage.value, r.items || [], r.total || 0, loadAiLogs)) return
    clearLoadError('ailogs')
    aiLogs.value = r.items || []
    aiLogTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, aiPage.value)
  } catch (e) { if (!isStaleLoad('ailogs', seq)) { aiPage.value = prevPage; failLoad('AI 日志', e) } } finally { endLoad() }
}

// ── 合集管理 ──
const srQuery = ref('')
const srHidden = ref('')
const seriesList = ref([])
const seriesTotal = ref(0)
const srPage = ref(1)
async function loadSeries(page) {
  const seq = bumpLoadSeq('series')
  const prevPage = srPage.value
  try {
  srPage.value = page || 1
    const r = (await api.get('/admin/series', { params: { q: srQuery.value, hidden: srHidden.value, page: srPage.value, size: 20 } })).data
    if (isStaleLoad('series', seq)) return
    if (await clampPage(srPage.value, r.items || [], r.total || 0, loadSeries)) return
    clearLoadError('series')
    seriesList.value = r.items || []
    seriesTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, srPage.value)
  } catch (e) { if (!isStaleLoad('series', seq)) { srPage.value = prevPage; failLoad('合集管理', e) } } finally { endLoad() }
}
async function hideSeries(sr) {
  const toHidden = !sr.hidden
  if (!(await askConfirm({ title: toHidden ? t('隐藏合集') : t('恢复展示'), msg: toHidden ? t('确认隐藏合集「{title}」？广场将不再展示，章节笔记本身不动。', { title: sr.title }) : t('确认恢复展示合集「{title}」？', { title: sr.title }), danger: toHidden }))) return
  await withOpsBusy('sr' + sr.id, async () => { try { await api.post(`/admin/series/${sr.id}/hide`, { hidden: toHidden }); toast(toHidden ? t('已隐藏合集') : t('已恢复展示')); loadSeries(srPage.value) } catch (e) { toast(errText(e, '操作失败'), 'err') } })
}

// ── 自定义宠物审核 ──
// 后端 /admin/custom-pets 是 require_perm('audit')，菜单权限点同口径；
// 无权限直达 URL 由 canEnter 守卫回仪表盘（第五刀口径）。
const cpQuery = ref('')
const cpStatus = ref('pending_review')
const cpList = ref([])
const cpTotal = ref(0)
const cpPage = ref(1)
const cpDetail = ref({})
const cpPrice = ref({})
// 管理员手动改过的档位（记下改时版本）：没改过的每次加载都跟服务器
// 最新建议价/定档价走——以前只在为空时赋值，作者改建议价或别人
// 改了定档，刷新还是旧档，点通过就按旧价上架。版本变了（作者
// 重新提交）手动标记失效，重新跟服务器。
const cpPriceDirty = ref({})
const markCpPriceDirty = (pet) => { cpPriceDirty.value = { ...cpPriceDirty.value, [pet.id]: pet.pending_version || pet.version } }
const cpPriceTiers = [600, 700, 900, 1100, 1300, 1500]
const cpFilters = [
  { value: 'pending_review', label: '待审' },
  { value: 'listed', label: '已上架' },
  { value: 'approved', label: '已通过' },
  { value: 'rejected', label: '已驳回' },
  { value: 'taken_down', label: '已下架' },
  { value: 'withdrawn', label: '已撤回' },
]
const cpPending = pet => pet.status === 'pending_review' || !!pet.pending_version
const cpStatusLabel = pet => pet.pending_version
  ? t('新版本 v{n} 待审', { n: pet.pending_version })
  : t({ pending_review: '待审', approved: '已通过未上架', listed: '已上架', rejected: '已驳回', taken_down: '已下架', withdrawn: '作者已撤回' }[pet.status] || '状态未知')
const cpLineLabel = c => t({ idle: '日常', tap: '摸摸', feed: '喂食', focus: '专注', sleep: '睡觉', adopt: '领养', levelup: '升级' }[c] || '其他台词')
const cpManifest = pet => {
  const d = cpDetail.value[pet.id] || {}
  return d.pending_manifest || d.manifest || {}
}
// 精灵图多动作多帧播放：以前只显 idle 首帧，审的时候看不出动作顺不顺、
// 其余动作（摸摸/喂食/专注/睡觉）画没画对也看不到。帧序轮播+动作/阶段切换。
const cpAction = ref({})
const cpStage = ref({})
const cpTick = ref(0)
let cpTimer = null
const CP_ACTION_LABELS = { idle: '日常', tap: '摸摸', feed: '喂食', focus: '专注', sleep: '睡觉', drag: '拖动' }
const cpActionLabel = a => t(CP_ACTION_LABELS[a] || '其他动作')
const cpStages = pet => {
  const m = cpManifest(pet)
  const out = []
  if (m.sprites) out.push({ key: 'sprites', label: '一阶' })
  if (m.stage2_sprites) out.push({ key: 'stage2_sprites', label: '二阶' })
  if (m.stage3_sprites) out.push({ key: 'stage3_sprites', label: '三阶' })
  return out
}
const cpStageOf = pet => {
  const stages = cpStages(pet)
  return stages.some(st => st.key === cpStage.value[pet.id]) ? cpStage.value[pet.id] : (stages[0]?.key || 'sprites')
}
const cpActions = pet => Object.keys(cpManifest(pet)[cpStageOf(pet)] || {})
const cpActionOf = pet => {
  const acts = cpActions(pet)
  return acts.includes(cpAction.value[pet.id]) ? cpAction.value[pet.id] : (acts.includes('idle') ? 'idle' : acts[0])
}
const cpFrames = pet => cpManifest(pet)[cpStageOf(pet)]?.[cpActionOf(pet)] || []
const cpFrame = pet => {
  const frames = cpFrames(pet)
  return frames.length ? frames[cpTick.value % frames.length] : ''
}
const cpFrameInfo = pet => {
  const frames = cpFrames(pet)
  return frames.length ? t('{action} · 共 {n} 帧轮播中', { action: cpActionLabel(cpActionOf(pet)), n: frames.length }) : ''
}
const cpSprite = pet => {
  const d = cpDetail.value[pet.id] || {}
  const dir = d.pending_sprites_dir || d.sprites_dir
  const frame = cpFrame(pet)
  return dir && frame ? '/uploads/' + String(dir).replace(/^\/+/, '') + '/' + frame : ''
}
async function loadCustomPets(page) {
  const seq = bumpLoadSeq('custompets')
  const prevPage = cpPage.value
  try {
  cpPage.value = page || 1
  const r = (await api.get('/admin/custom-pets', { params: { q: cpQuery.value, status: cpStatus.value, page: cpPage.value, size: 20 } })).data
  if (isStaleLoad('custompets', seq)) return
    if (await clampPage(cpPage.value, r.items || [], r.total || 0, loadCustomPets)) return
    clearLoadError('custompets')
  cpList.value = r.items || []
  cpTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, cpPage.value)
  for (const pet of cpList.value) {
    const dirtyHere = cpPriceDirty.value[pet.id] != null &&
      cpPriceDirty.value[pet.id] === (pet.pending_version || pet.version)
    if (!dirtyHere) {
      const want = pet.final_price || pet.suggested_price || 900
      cpPrice.value[pet.id] = cpPriceTiers.reduce((a, b) => Math.abs(b - want) < Math.abs(a - want) ? b : a)
    }
  }
  } catch (e) { if (!isStaleLoad('custompets', seq)) { cpPage.value = prevPage; failLoad('自定义宠物审核', e) } } finally { endLoad() }
}
async function loadCustomPetDetail(pet) {
  if (cpDetail.value[pet.id]) { const m = { ...cpDetail.value }; delete m[pet.id]; cpDetail.value = m; return }
  await withOpsBusy('cpd' + pet.id, async () => {
    try {
      const r = (await api.get(`/admin/custom-pets/${pet.id}`)).data
      cpDetail.value = { ...cpDetail.value, [pet.id]: r }
    } catch (e) { toast(errText(e, '详情没加载出来，可以重试'), 'err') }
  })
}
async function approveCustomPet(pet) {
  const price = cpPrice.value[pet.id]
  if (!(await askConfirm({ title: t('通过自定义宠物'), msg: t('确认通过「{name}」并以 {price} 知屿币上架？作者会看到已上架。', { name: pet.default_name, price }) }))) return
  await withOpsBusy('cp' + pet.id, async () => {
    try {
      await api.post(`/admin/custom-pets/${pet.id}/approve`, { final_price: price, list_immediately: true })
      const d = { ...cpPriceDirty.value }; delete d[pet.id]; cpPriceDirty.value = d
      toast(t('已通过并上架'))
      loadCustomPets(cpPage.value)
    } catch (e) { toast(errText(e, '操作失败，可以重试'), 'err') }
  })
}
function rejectCustomPet(pet) { openReject('pet', pet) }
async function takedownCustomPet(pet) {
  if (!(await askConfirm({ title: t('下架自定义宠物'), msg: t('确认下架「{name}」？商城不再展示，已解锁用户的不受影响。', { name: pet.default_name }), danger: true }))) return
  await withOpsBusy('cp' + pet.id, async () => {
    try { await api.post(`/admin/custom-pets/${pet.id}/takedown`, {}); toast(t('已下架')); loadCustomPets(cpPage.value) }
    catch (e) { toast(errText(e, '操作失败，可以重试'), 'err') }
  })
}
async function listCustomPet(pet) {
  if (!(await askConfirm({ title: t('上架自定义宠物'), msg: t('确认上架「{name}」？商城将展示。', { name: pet.default_name }) }))) return
  await withOpsBusy('cp' + pet.id, async () => {
    try { await api.post(`/admin/custom-pets/${pet.id}/list`, {}); toast(t('已上架')); loadCustomPets(cpPage.value) }
    catch (e) { toast(errText(e, '操作失败，可以重试'), 'err') }
  })
}

// ── 商城管理 ──
// 商品与订单隔离：以前 loadMall 先拉商品再拉订单，商品接口一挂订单
// 也不加载、整页只剩顶部一条错。现在各自加载、各自失败明说可重试、
// 失败留旧数据，互不连带装空。
const goodsList = ref([])
const goodsQuery = ref('')
// 商品已全量加载（接口不分页），搜索在本地过滤是真过滤；类型说人话不漏英文
const filteredGoods = computed(() => {
  const q = goodsQuery.value.trim().toLowerCase()
  return q ? goodsList.value.filter(g => [g.name, g.desc, g.sku].some(v => String(v || '').toLowerCase().includes(q))) : goodsList.value
})
const goodsTypeLabel = ty => t({ theme: '主题', avatar_frame: '头像框', pin: '置顶', badge: '徽章', pet: '宠物', title: '称号', nav_style: '导航栏样式', ai_quota: 'AI 额度', storage: '存储空间' }[ty] || '商品')
const goodsError = ref('')
const ordQuery = ref('')
const orderList = ref([])
const orderTotal = ref(0)
const ordPage = ref(1)
const ordersError = ref('')
const ordExpand = ref(null)
async function loadGoods() {
  const seq = bumpLoadSeq('goods')
  try {
    const r = (await api.get('/admin/mall/goods')).data
    if (isStaleLoad('goods', seq)) return
    goodsList.value = r.items || []
    goodsError.value = ''
  } catch (e) { if (!isStaleLoad('goods', seq)) goodsError.value = errText(e, '商品没加载出来') } finally { endLoad() }
}
async function loadOrders(page) {
  const seq = bumpLoadSeq('orders')
  const prevPage = ordPage.value
  ordPage.value = page || 1
  try {
    const r = (await api.get('/admin/mall/orders', { params: { q: ordQuery.value, page: ordPage.value, size: 20 } })).data
    if (isStaleLoad('orders', seq)) return
    if (await clampPage(ordPage.value, r.items || [], r.total || 0, loadOrders)) return
    orderList.value = r.items || []
    orderTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, ordPage.value)
    ordersError.value = ''
  } catch (e) { if (!isStaleLoad('orders', seq)) { ordPage.value = prevPage; ordersError.value = errText(e, '订单没加载出来') } } finally { endLoad() }
}
async function loadMall() {
  await Promise.all([loadGoods(), loadOrders(ordPage.value)])
}
const priceEdit = ref(null)
async function saveGoodsPrice(g) {
  const cost = priceEdit.value?.cost
  if (!Number.isInteger(cost) || cost < 1 || cost > 100000) { toast(t('价格请填 1 到 100000 的整数（知屿币）'), 'err'); return }
  if (cost === g.cost) { priceEdit.value = null; return }
  if (!(await askConfirm({ title: t('商品改价'), msg: t('确认把「{name}」从 {old} 币改成 {cost} 币？今后购买按新价，已买用户的不受影响。', { name: g.name, old: g.cost, cost }) }))) return
  await withOpsBusy('gp' + g.id, async () => {
    try {
      await api.post(`/admin/mall/goods/${g.id}/price`, { cost })
      toast(t('已改价：{name} 现在 {cost} 币', { name: g.name, cost }))
      priceEdit.value = null
      loadGoods()
    } catch (e) { toast(errText(e, '改价没成功，可以重试'), 'err') }
  })
}
async function toggleGoods(g) {
  const toActive = !g.active
  if (!(await askConfirm({ title: toActive ? t('上架商品') : t('下架商品'), msg: toActive ? t('确认上架「{name}」？商城将重新展示。', { name: g.name }) : t('确认下架「{name}」？商城将不再展示，已买用户的不受影响。', { name: g.name }), danger: !toActive }))) return
  await withOpsBusy('g' + g.id, async () => { try { await api.post(`/admin/mall/goods/${g.id}/active`, { active: toActive }); toast(toActive ? t('已上架') : t('已下架')); loadGoods() } catch (e) { toast(errText(e, '操作失败'), 'err') } })
}

// ── 操作日志 ──
const logQuery = ref('')
const logAction = ref('')
const logList = ref([])
const logTotal = ref(0)
const logPage = ref(1)
const logExpand = ref(null)
const LOG_ACTION_LABELS = {
  ban_user: '封禁用户', unban_user: '解封用户', delete_user: '删除用户',
  unpublish_doc: '下架笔记', delete_doc: '删除笔记',
  audit_approve: '审核通过', audit_reject: '审核拒绝',
  delete_comment: '删除评论', grant_coins: '发放知屿币', deduct_coins: '扣除知屿币',
  gen_codes: '生成兑换码', revoke_code: '作废兑换码',
  notice: '发送通知', set_manager: '调整管理员', site_config: '修改备案',
  hide_series: '隐藏合集', unhide_series: '恢复合集',
  mall_goods_active: '商品上架', mall_goods_off: '商品下架', mall_goods_price: '商品改价',
  delete_crash_report: '删除崩溃报告', feedback_update: '处理反馈',
  custom_pet_approve: '宠物审核通过', custom_pet_reject: '宠物审核驳回',
  custom_pet_takedown: '宠物下架', custom_pet_list: '宠物上架',
}
const logActionLabel = a => t(LOG_ACTION_LABELS[a] || '其他操作')
// 全部 25 个动作都可筛（以前只有 7 个，删用户/作废码/改价/宠物审核等筛不出来）
const logActionFilters = [
  { value: '', label: '全部动作' },
  { value: 'ban_user', label: '封禁用户' },
  { value: 'unban_user', label: '解封用户' },
  { value: 'delete_user', label: '删除用户' },
  { value: 'unpublish_doc', label: '下架笔记' },
  { value: 'delete_doc', label: '删除笔记' },
  { value: 'audit_approve', label: '审核通过' },
  { value: 'audit_reject', label: '审核拒绝' },
  { value: 'delete_comment', label: '删除评论' },
  { value: 'grant_coins', label: '发放知屿币' },
  { value: 'deduct_coins', label: '扣除知屿币' },
  { value: 'gen_codes', label: '生成兑换码' },
  { value: 'revoke_code', label: '作废兑换码' },
  { value: 'notice', label: '发送通知' },
  { value: 'set_manager', label: '调整管理员' },
  { value: 'site_config', label: '修改备案' },
  { value: 'hide_series', label: '隐藏合集' },
  { value: 'unhide_series', label: '恢复合集' },
  { value: 'mall_goods_active', label: '商品上架' },
  { value: 'mall_goods_off', label: '商品下架' },
  { value: 'mall_goods_price', label: '商品改价' },
  { value: 'delete_crash_report', label: '删除崩溃报告' },
  { value: 'feedback_update', label: '处理反馈' },
  { value: 'custom_pet_approve', label: '宠物审核通过' },
  { value: 'custom_pet_reject', label: '宠物审核驳回' },
  { value: 'custom_pet_takedown', label: '宠物下架' },
  { value: 'custom_pet_list', label: '宠物上架' },
]
// 详情里历史存的是 moderator ['audit', ...] 这种英文原样，翻成人话再显
const logDetailLabel = l => {
  const d = (l.detail || '').trim()
  if (!d) return '—'
  // 后端固定文案详情翻成人话（英文档不漏中文）；用户内容（拒绝理由/通知标题等）原样
  const fb = /^状态改为(待处理|已读|已处理)(，已回复)?$/.exec(d)
  if (l.action === 'feedback_update' && fb) return t('状态改为{status}', { status: t(fb[1]) }) + (fb[2] ? t('，已回复') : '')
  if (l.action === 'site_config' && d === '备案配置更新') return t('备案配置更新')
  const gc = /^面值(\d+)$/.exec(d)
  if (l.action === 'gen_codes' && gc) return t('面值 {n} 知屿币', { n: gc[1] })
  const mp = /^(.+) (\d+)→(\d+) 币$/.exec(d)
  if (l.action === 'mall_goods_price' && mp) return t('{name} {old}→{cost} 币', { name: t(mp[1]), old: mp[2], cost: mp[3] })
  if (l.action === 'set_manager') {
    if (d.startsWith('user')) return t('取消辅助管理员')
    const perms = [...d.matchAll(/'([a-z]+)'/g)].map(m => t(permLabels.value[m[1]] || m[1]))
    return perms.length ? t('设为辅助管理员（{perms}）', { perms: perms.join(t('、')) }) : t('设为辅助管理员')
  }
  return d
}
const logTargetLabel = l => {
  const kind = { user: '用户', doc: '笔记', comment: '评论', code: '兑换码', series: '合集', mall_goods: '商品', custom_pet: '自定义宠物', site: '站点', crash_report: '崩溃报告', feedback: '反馈' }[l.target_type] || '其他对象'
  // 批量对象后端记 xN（发通知 x128、生成兑换码 x10），原样显像内部编号
  const m = /^x(\d+)$/.exec(String(l.target_id || ''))
  if (m) return l.target_type === 'user' ? t('共 {n} 位用户', { n: m[1] }) : t('{kind}共 {n} 个', { kind: t(kind), n: m[1] })
  return l.target_id ? t(kind) + ' ' + l.target_id : t(kind)
}
async function loadAdminLogs(page) {
  const seq = bumpLoadSeq('adminlogs')
  const prevPage = logPage.value
  try {
  logPage.value = page || 1
  const r = (await api.get('/admin/logs', { params: { q: logQuery.value, action: logAction.value, page: logPage.value, size: 20 } })).data
  if (isStaleLoad('adminlogs', seq)) return
    if (await clampPage(logPage.value, r.items || [], r.total || 0, loadAdminLogs)) return
    clearLoadError('adminlogs')
  logList.value = r.items || []
  logTotal.value = r.total || 0; scrollTopIfPageChanged(prevPage, logPage.value)
  } catch (e) { if (!isStaleLoad('adminlogs', seq)) { logPage.value = prevPage; failLoad('操作日志', e) } } finally { endLoad() }
}

onMounted(async () => {
  // 非管理员/辅助管理员禁止进入
  if (!auth.isLogin || !['admin', 'moderator'].includes(auth.user?.role)) {
    toast(t('无权限访问管理后台'), 'err')
    router.replace('/')
    return
  }
  // 支持 /admin-panel?mod=xxx 直达模块
  const qm = route.query.mod
  if (qm && canEnter(qm)) mod.value = qm
  else if (qm) toast(t('你没有这个模块的权限，已回到仪表盘'), 'err')
  cpTimer = setInterval(() => { cpTick.value++ }, 300)
  document.addEventListener('click', closeMore)
  document.addEventListener('keydown', onEscCloseMore)
  // 滚动/缩放后菜单与行脱离（固定定位不跟行走），直接关掉
  document.addEventListener('scroll', closeMore, true)
  window.addEventListener('resize', closeMore)
  // 只加载当前模块（以前进门就把 8 个模块全拉一遍，慢且无谓）
  loadModule(mod.value)
})

const onEscCloseMore = (e) => { if (e.key === 'Escape') closeMore() }
onUnmounted(() => {
  if (cpTimer) clearInterval(cpTimer)
  window.removeEventListener('resize', resizeCharts)
  document.removeEventListener('click', closeMore)
  document.removeEventListener('keydown', onEscCloseMore)
  document.removeEventListener('scroll', closeMore, true)
  window.removeEventListener('resize', closeMore)
  chart?.dispose()
})
</script>

<style scoped>
/* 批次 12：管理后台已脱离应用壳全屏（App.vue isAdminFull），页内不再有 60px 顶栏——
   侧栏从顶部起，内容顶部只留正常留白，不再双倍顶出。 */
.admin-panel { display: flex; min-height: 100vh; max-width: 1680px; margin: 0 auto; padding: 16px 20px 28px; gap: 16px; }
.ap-side {
  width: 208px; flex-shrink: 0;
  /* 超宽屏跟随 .admin-panel 的 1680 居中：贴视口左边缘会与内容拉开一大段空档 */
  position: fixed; left: max(0px, calc((100vw - 1680px) / 2 - 24px)); top: 0; bottom: 0;
  display: flex; flex-direction: column;
  background: transparent;
  padding: 14px 10px;
  z-index: 50;
  border-radius: 0;
  border: none;
}
.ap-brand { font-weight: var(--fw-bold); font-size: 14px; padding: 4px 10px 10px; color: var(--text1); border-bottom: 1px solid var(--border); margin-bottom: var(--sp-2); display: flex; align-items: center; gap: var(--sp-2); }
.ap-brand .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.ap-nav-item .app-ic { width: 15px; height: 15px; }
.ap-nav { display: flex; flex-direction: column; gap: 2px; flex: 1; min-height: 0; overflow-y: auto; }
/* 18 个模块收紧行距，1000 高的窗口也全露出，不把操作日志藏在折叠下 */
.ap-nav-item { display: flex; align-items: center; gap: 9px; padding: 7px 10px; min-height: 36px; box-sizing: border-box; border: none; background: transparent; color: var(--text2); font-size: 13.5px; cursor: pointer; border-radius: 10px; text-align: left; line-height: 1.4; }
.ap-nav-item:hover { background: color-mix(in srgb, var(--text2) 10%, transparent); color: var(--text1); }
.ap-nav-item.on { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); font-weight: var(--fw-semi); }
.ap-foot { flex: none; margin-top: var(--sp-2); padding: 8px 0 2px; border-top: 1px solid var(--border); }
.ap-back { width: 100%; min-height: 40px; padding: 6px var(--sp-2); border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 9px; cursor: pointer; font-size: 12.5px; }
.ap-back:hover { color: var(--text1); }
.ap-main { flex: 1; min-width: 0; margin-top: 0; margin-left: 216px; }
/* 去掉模块大标题后，内容顶部保留间距（与侧边栏同高，不贴导航栏） */
.ap-main > section { padding-top: 2px; }
.ap-head .ap-btn { white-space: nowrap; flex: none; }
.ap-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding-top: 4px; margin-bottom: 10px; }
.ap-head-title { font-size: 18px; font-weight: var(--fw-bold); color: var(--text1); margin: 0; display: flex; align-items: center; gap: 8px; }
.ap-head-title .app-ic { width: 19px; height: 19px; color: var(--brand-1); }
.ap-head-sub { margin: 2px 0 0; font-size: 12.5px; color: var(--text2); line-height: 1.5; }
.ap-error { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 9px 12px; margin-bottom: 10px; border: 1px solid color-mix(in srgb, #e5484d 45%, transparent); border-radius: var(--r-md); background: color-mix(in srgb, #e5484d 8%, transparent); color: var(--text1); font-size: 13px; }
.ap-title { font-size: 17px; font-weight: var(--fw-bold); color: var(--text1); margin: var(--sp-1) 0 var(--sp-3); display: flex; align-items: center; gap: var(--sp-2); }
.ap-title .app-ic { width: 18px; height: 18px; color: var(--brand-1); }
.ap-sub { font-size: 12.5px; color: var(--text2); font-weight: 400; }
/* 统计卡片铺平：内容直接铺暖纸底，不再是白卡片墙；整排下面只留一条细分隔线 */
.stat-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); gap: 10px; margin-bottom: 12px; border-bottom: 1px solid var(--border); padding-bottom: 4px; }
.stat-card { padding: 10px 8px 8px; border: none; border-radius: 0; background: transparent; position: relative; overflow: hidden; }
.sc-icon { font-size: 18px; margin-bottom: 4px; display: flex; color: var(--brand-1); }
.sc-icon .app-ic { width: 18px; height: 18px; }
.st-ok { color: color-mix(in srgb, #22c55e 72%, var(--text1)); display: inline-flex; align-items: center; gap: var(--sp-1); }
.st-bad { color: color-mix(in srgb, #e5484d 78%, var(--text1)); display: inline-flex; align-items: center; gap: var(--sp-1); }
.st-miss { color: var(--text2); display: inline-flex; align-items: center; gap: var(--sp-1); }
.st-ok .app-ic, .st-bad .app-ic { width: 13px; height: 13px; }
.stat-card b { display: block; font-size: 22px; line-height: 1.25; color: var(--text1); margin-bottom: 2px; }
.stat-card span { font-size: 12.5px; color: var(--text2); }
.stat-card.warn { cursor: pointer; }
button.stat-card { font: inherit; text-align: left; width: 100%; }
button.stat-card:disabled { cursor: default; }
button.dash-row { width: 100%; background: transparent; border-top: none; border-left: none; border-right: none; font: inherit; text-align: left; }
/* 待办为 0 时不橙色报警，有待办才亮 */
.stat-card.warn.has-warn b { color: color-mix(in srgb, #f59e0b 78%, var(--text1)); }
/* 仪表盘看板 */
.quick-list { display: flex; flex-direction: column; gap: 5px; }
.quick-item { display: flex; align-items: center; gap: var(--sp-2); min-height: 40px; box-sizing: border-box; padding: 8px 12px; border-radius: 10px; border: 1px solid var(--border); background: transparent; color: var(--text1); font-size: 13.5px; cursor: pointer; text-align: left; }
.quick-item .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.quick-item:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
/* 仪表盘底部：最新注册 / 最新笔记 */
/* minmax(0,...)：列不许被 dash-row 的 nowrap 日期撑出整页横滚（320 窄窗/200% 字号实测 353px） */
.dash-bottom { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; margin-top: 10px; }
.echart-box { width: 100%; height: 200px; }
.echart-box.tall { height: 230px; }
.chart-pair { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); gap: 10px; margin-top: 10px; }
.dash-row { display: flex; align-items: center; gap: 4px 10px; flex-wrap: wrap; min-width: 0; max-width: 100%; box-sizing: border-box; padding: 6px 2px; border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent); font-size: var(--fs-md); }
.dash-row:last-child { border-bottom: none; }
.dr-name { flex: 1; min-width: 0; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dash-row .ap-meta { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.dr-role { flex-shrink: 0; font-size: var(--fs-xs); padding: 1px 7px; border-radius: 999px; background: color-mix(in srgb, var(--text2) 16%, transparent); color: var(--text2); }
.dr-role.admin { background: color-mix(in srgb, #f59e0b 20%, transparent); color: color-mix(in srgb, #f59e0b 75%, var(--text1)); }
.dr-role.moderator { background: color-mix(in srgb, var(--brand-1) 20%, transparent); color: var(--brand-1); }
/* 模块提示小字（替代标题） */
.audit-tip { font-size: 12.5px; color: var(--text2); margin: 2px 0 10px; display: flex; align-items: flex-start; gap: 6px; }
.audit-tip .app-ic { width: 14px; height: 14px; flex: none; margin-top: 1px; }
/* AI 摘要卡片 */
.digest-card { border: 1px solid var(--border); border-radius: var(--r-md); background: var(--btn-bg); padding: 10px 12px; margin-bottom: 8px; }
.digest-head { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.digest-head b { color: var(--text1); font-size: 13.5px; }
.digest-body { margin: 0 0 4px; color: var(--text2); font-size: var(--fs-md); line-height: 1.6; white-space: pre-wrap; display: -webkit-box; -webkit-line-clamp: 6; -webkit-box-orient: vertical; overflow: hidden; }
.digest-body.expanded { -webkit-line-clamp: unset; }
.trend-card, .audit-card { min-width: 0; border: 1px solid var(--border); border-radius: 12px; background: var(--btn-bg); padding: 12px; margin-bottom: var(--sp-2); }
.chart-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.chart-head h3 { margin: 0; }
.trend-card h3 { font-size: 14px; margin: 0 0 8px; color: var(--text1); display: flex; align-items: center; gap: 6px; }
.trend-card h3 .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.toolbar { display: flex; gap: var(--sp-2); margin-bottom: 10px; flex-wrap: wrap; align-items: center; }
/* 主题风格分段筛选（替代原生 select） */
/* 长筛选单行横滑（宠物审核6项/操作日志8项），不换行成大药丸 */
.filter-seg { display: inline-flex; max-width: 100%; overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch; padding: 3px; border-radius: 999px; background: var(--btn-bg); border: 1px solid var(--border); }
.filter-seg::-webkit-scrollbar { display: none; }
.filter-seg button { flex: none; white-space: nowrap; border: none; background: transparent; color: var(--text2); font-size: 12.5px; min-height: 40px; padding: 4px var(--sp-3); border-radius: 999px; cursor: pointer; transition: background .2s, color .2s; }
.filter-seg button:hover { color: var(--text1); background: color-mix(in srgb, var(--text2) 10%, transparent); }
.filter-seg button.on { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); font-weight: var(--fw-semi); }
.ap-search { position: relative; display: inline-flex; align-items: center; }
.ap-search .ap-input { padding-right: 30px; }
.ap-search.w100 { display: flex; width: 100%; }
.ap-search-clear { position: absolute; right: 2px; width: 36px; height: 40px; border: none; border-radius: 50%; background: transparent; color: var(--text2); cursor: pointer; font-size: 12px; line-height: 1; }
.ap-search-clear:hover { color: var(--text1); background: color-mix(in srgb, var(--text2) 14%, transparent); }
.stat-card.no-link { cursor: default; }
.ap-input { min-height: 40px; box-sizing: border-box; padding: 6px var(--sp-3); border-radius: 9px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: var(--fs-md); outline: none; min-width: 180px; }
.ap-input.sel { min-width: 120px; }
.ap-btn { min-height: 40px; box-sizing: border-box; justify-content: center; padding: 6px 14px; border: none; border-radius: 9px; cursor: pointer; font-size: var(--fs-md); background: var(--brand-1); color: var(--btn-text-contrast, #fff); font-weight: var(--fw-semi); transition: background .15s, transform .1s; display: inline-flex; align-items: center; gap: 5px; }
.ap-btn .app-ic { width: 13px; height: 13px; }
.ap-btn:hover { background: color-mix(in srgb, var(--brand-1) 82%, #1a1a1c); }
.ap-btn:active { transform: scale(.97); }
.ap-btn.sm { min-height: 34px; padding: 4px 10px; font-size: var(--fs-sm); }
.ap-btn.danger { background: #e5484d; }
.ap-btn.ghost { background: transparent; border: 1px solid var(--border); color: var(--text2); }
/* 卡片里的危险操作描边风，与表格操作列一致，不整排实心红 */
.ap-btn.ghost.danger { color: color-mix(in srgb, #e5484d 82%, var(--text1)); border-color: color-mix(in srgb, #e5484d 45%, transparent); }
.ap-btn.ghost.danger:hover { background: color-mix(in srgb, #e5484d 12%, transparent); border-color: #e5484d; }
.ap-btn:disabled { opacity: .5; cursor: not-allowed; }
/* 玄黑 brand-1 是浅金，白字对比度不够，主按钮改深字 */
html[data-theme="black"] .ap-btn:not(.ghost):not(.danger) { color: #1a1408; }
/* 批量操作栏 */
.batch-bar { position: sticky; top: 8px; z-index: 40; display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; margin-bottom: var(--sp-2); padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--card-bg); box-shadow: 0 6px 18px rgba(0, 0, 0, .14); }
.sel-all-mobile { display: none; }
.batch-count { font-size: 12.5px; color: var(--text2); margin-right: 2px; white-space: nowrap; }
.batch-bar .ap-btn:disabled { opacity: .45; cursor: not-allowed; }
/* 多选列 */
.sel-col { width: 34px; }
.sel-col input, .sel-cell input, .card-check { width: 16px; height: 16px; accent-color: var(--brand-1); cursor: pointer; }
.card-check { flex: none; margin-top: 2px; }
/* 表格横向滚动容器：窄屏上表格保持自然列宽、横向滚，不把字压成竖排 */
/* 表格成一张卡面：操作列 sticky 底色与卡面同色，不再在点阵页底上显纯色竖带 */
.ap-table-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; background: var(--card-bg); border: 1px solid var(--border); border-radius: 12px; padding: 0 8px; }
.ap-table { width: 100%; border-collapse: collapse; font-size: var(--fs-md); }
.ap-table th { text-align: left; padding: 6px 10px; color: var(--text2); font-weight: var(--fw-semi); border-bottom: 1px solid var(--border); white-space: nowrap; }
.ap-table td { padding: 6px 10px; color: var(--text1); border-bottom: 1px solid color-mix(in srgb, var(--border) 60%, transparent); }
.price-edit { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.price-input { width: 92px; }
.ap-table .ellipsis { max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* 名字列截断：以前昵称列被多列挤成竖排字，长昵称整列竖排撑高行 */
.ap-table td.name-cell { max-width: 170px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* 操作按钮右对齐：按钮数不同的行（有无下架）删除键位置不跳 */
.ops { display: flex; gap: 6px; flex-wrap: nowrap; white-space: nowrap; justify-content: flex-end; }
/* 操作列固定在表格右侧：列多横滚时操作不被滚走，按钮一行排开不撑高行 */
.ap-table td.ops, .ap-table th.ops-col { position: sticky; right: 0; background: var(--card-bg); border-left: 1px solid color-mix(in srgb, var(--border) 70%, transparent); }
.ap-table th.ops-col { text-align: right; }
/* 表格操作列按钮：淡雅描边风（不再用大红块/大蓝块） */
.ops .ap-btn.sm {
  background: transparent;
  border: 1px solid color-mix(in srgb, var(--text2) 45%, transparent);
  color: color-mix(in srgb, var(--text1) 82%, transparent);
  min-height: 30px;
  padding: 3px 9px;
  font-size: var(--fs-sm);
  border-radius: var(--r-sm);
  transition: all .15s;
}
.ops .ap-btn.sm:hover { color: var(--text1); border-color: var(--text1); background: color-mix(in srgb, var(--text2) 8%, transparent); }
/* 玄黑主按钮深字规则会盖住操作列描边按钮（透明底+深字看不清），这里压回来 */
html[data-theme="black"] .ops .ap-btn.sm:not(.danger) { color: color-mix(in srgb, var(--text1) 88%, transparent); }
.ops .ap-btn.sm.danger { color: color-mix(in srgb, #e5484d 80%, var(--text1)); border-color: color-mix(in srgb, #e5484d 45%, transparent); }
.ops .ap-btn.sm.danger:hover { background: color-mix(in srgb, #e5484d 12%, transparent); border-color: #e5484d; }
.role-tag { padding: 2px var(--sp-2); border-radius: 999px; font-size: 11.5px; }
/* 角色/状态/时间不许折行成竖排字（1280 用户表实测管理员/已封禁/时间被挤折） */
/* inline 标签背景会被行盒裁掉上下（390 日志动作标签实测），改 inline-flex 撑开行高 */
.role-tag, .audit-tag { display: inline-flex; align-items: center; line-height: 1.5; }
.role-tag, .audit-tag, .st-ok, .st-bad { white-space: nowrap; }
.ap-table td[data-label$="时间"] { white-space: nowrap; }
.role-tag.admin { background: color-mix(in srgb, #f59e0b 20%, transparent); color: color-mix(in srgb, #f59e0b 75%, var(--text1)); }
.role-tag.moderator { background: color-mix(in srgb, var(--brand-1) 20%, transparent); color: var(--brand-1); }
.role-tag.user { background: color-mix(in srgb, var(--text2) 16%, transparent); color: var(--text2); }
.audit-tag { padding: 2px var(--sp-2); border-radius: 999px; font-size: 11.5px; }
.audit-tag.approved { background: color-mix(in srgb, #22c55e 18%, transparent); color: color-mix(in srgb, #22c55e 70%, var(--text1)); }
.audit-tag.pending { background: color-mix(in srgb, #f59e0b 18%, transparent); color: color-mix(in srgb, #f59e0b 75%, var(--text1)); }
.audit-tag.blocked { background: color-mix(in srgb, #e5484d 18%, transparent); color: color-mix(in srgb, #e5484d 78%, var(--text1)); }
.page-bar { display: flex; gap: var(--sp-3); align-items: center; justify-content: center; margin-top: var(--sp-3); color: var(--text2); font-size: var(--fs-md); }
.form-card { border: 1px solid var(--border); border-radius: 12px; background: var(--btn-bg); padding: 12px; margin-bottom: 12px; }
.form-card h3 { font-size: 14px; margin: 0 0 var(--sp-2); color: var(--text1); }
.form-row { display: flex; gap: var(--sp-2); flex-wrap: wrap; margin-bottom: 8px; }
.form-row .ap-input { flex: 1; min-width: 0; }
.coin-user-field .user-pick { min-width: 0; }
.ap-input.ta { min-height: 100px; resize: vertical; width: 100%; font-size: 14px; line-height: 1.7; }
.nowrap { white-space: nowrap; }
.beian-label { width: 90px; flex-shrink: 0; font-size: var(--fs-md); color: var(--text2); display: flex; align-items: center; }
.beian-preview { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-4); min-height: 24px; }
.beian-preview-link { color: var(--text2); font-size: var(--fs-sm); text-decoration: none; display: inline-flex; align-items: center; gap: var(--sp-1); }
.beian-preview-link:hover { color: var(--text1); }
.beian-preview-hint { color: var(--text2); font-size: var(--fs-sm); opacity: .7; }
.beian-icon { height: 16px; width: auto; display: block; flex-shrink: 0; }
.ap-field { flex: 1; min-width: 140px; display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; color: var(--text2); }
.ap-field .ap-input { width: 100%; box-sizing: border-box; }
.form-row .ap-btn { align-self: flex-end; }
.ap-picked { margin: 2px 0 0; font-size: 12.5px; color: var(--brand-1); }
.ap-sec { font-size: 14px; margin: var(--sp-3) 0 8px; color: var(--text1); display: flex; align-items: center; gap: 6px; }
.ap-sec .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.empty-tip .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.digest-head b { display: inline-flex; align-items: center; gap: 5px; }
.digest-head b .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.modal-head b { display: inline-flex; align-items: center; gap: 6px; }
.modal-head b .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.mono { font-family: Consolas, monospace; letter-spacing: .5px; }
.coin-plus { color: color-mix(in srgb, #3aa88f 72%, var(--text1)); font-weight: var(--fw-semi); }
.coin-minus { color: color-mix(in srgb, #d9534f 78%, var(--text1)); font-weight: var(--fw-semi); }
.coin-mode { display: flex; gap: 8px; margin-bottom: var(--sp-3); }
.code-box { margin-top: var(--sp-2); padding: 10px; border-radius: 10px; background: color-mix(in srgb, var(--brand-1) 8%, transparent); border: 1px dashed color-mix(in srgb, var(--brand-1) 40%, transparent); }
.code-box-head { font-size: 12.5px; color: var(--text2); margin-bottom: var(--sp-2); }
.code-list { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-bottom: 10px; }
.code-chip { min-height: 36px; padding: var(--sp-1) 10px; border-radius: var(--r-sm); background: var(--bg); border: 1px solid var(--border); font-family: Consolas, monospace; font-size: 12.5px; color: var(--text1); cursor: pointer; }
.code-chip:hover { border-color: var(--brand-1); color: var(--brand-1); }
.perm-cell { display: flex; flex-wrap: wrap; gap: var(--sp-1) 10px; }
.perm-item { display: inline-flex; align-items: center; gap: 3px; font-size: var(--fs-sm); color: var(--text2); cursor: pointer; }
.perm-item input { accent-color: var(--brand-1); }
.perm-item.big { display: flex; align-items: center; gap: 9px; min-height: 40px; box-sizing: border-box; padding: 8px var(--sp-3); border-radius: 10px; margin-bottom: 5px; font-size: 13.5px; color: var(--text1); background: var(--btn-bg); border: 1px solid var(--border); }
.perm-item.big input { width: 16px; height: 16px; }
/* 用户选择器（搜索下拉） */
.user-pick { position: relative; flex: 1; min-width: 160px; }
.user-pick .ap-input { width: 100%; box-sizing: border-box; }
.user-sel {
  position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 60;
  background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
  max-height: 220px; overflow-y: auto; box-shadow: 0 10px 30px rgba(0, 0, 0, .3);
}
.user-sel-item { display: flex; align-items: center; min-height: 40px; box-sizing: border-box; padding: 7px var(--sp-3); font-size: var(--fs-md); color: var(--text1); cursor: pointer; }
.user-sel-item:hover { background: color-mix(in srgb, var(--brand-1) 14%, transparent); }
.user-picked { display: inline-flex; align-items: center; gap: 6px; margin-top: 6px; font-size: 12.5px; color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 14%, transparent); padding: var(--sp-1) 10px; border-radius: 999px; }
.user-picked-list { display: flex; flex-wrap: wrap; gap: 6px; }
/* 选择用户弹窗列表 */
.modal.mid { width: min(520px, 94vw); }
.pick-list { margin-top: var(--sp-2); max-height: min(46vh, 340px); overflow-y: auto; display: flex; flex-direction: column; gap: var(--sp-1); }
.pick-item { display: flex; align-items: center; gap: 9px; min-height: 40px; box-sizing: border-box; padding: 7px var(--sp-3); border-radius: 9px; font-size: 13.5px; color: var(--text1); cursor: pointer; overflow-wrap: anywhere; }
.pick-item input { flex: none; }
.pick-item:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.pick-item input { width: 15px; height: 15px; accent-color: var(--brand-1); }
.up-clear { border: none; background: transparent; color: inherit; cursor: pointer; font-size: var(--fs-sm); }
.empty-tip { color: var(--text2); font-size: 13.5px; padding: 18px; text-align: center; }
.audit-head { display: flex; align-items: baseline; gap: 8px; margin-bottom: 4px; flex-wrap: wrap; }
.audit-head .role-tag { flex-shrink: 0; white-space: nowrap; }
.audit-head .ap-meta { white-space: normal; overflow-wrap: anywhere; }
.audit-head b { flex: 1 1 55%; min-width: 0; text-align: left; overflow-wrap: anywhere; }
.audit-head b { color: var(--text1); }
.ap-meta { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; }
/* 正文按行截断不切半行；反馈长文可展开看全文 */
.audit-content { color: var(--text2); font-size: var(--fs-md); line-height: 1.55; margin: 0 0 8px; white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.audit-content.expanded { -webkit-line-clamp: unset; }
.fb-expand-btn { margin: -4px 0 10px; }
.audit-ops { display: flex; gap: var(--sp-2); flex-wrap: wrap; align-items: center; }
.modal-mask { position: fixed; inset: 0; z-index: 300; background: rgba(0,0,0,.55); display: flex; align-items: center; justify-content: center; padding: 14px; }
/* 确认/输入弹窗要压在发币/权限等业务弹窗之上：同为 300 时后写的业务弹窗盖住确认框，点了像没反应 */
.modal-mask.top { z-index: 400; }
.fb-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 6px 0 0; }
.cp-reason { color: color-mix(in srgb, #e5484d 80%, var(--text1)); }
.cp-sprite-box { display: flex; flex-direction: column; gap: 8px; align-items: flex-start; }
.cp-action-seg { flex-wrap: wrap; }
.cp-sprite-empty { display: flex; align-items: center; justify-content: center; color: var(--text2); font-size: 12.5px; }
.ai-detail p { margin: 0 0 6px; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
.cp-detail { display: flex; gap: 14px; align-items: flex-start; margin: 10px 0; flex-wrap: wrap; }
.cp-sprite { width: 96px; height: 96px; object-fit: contain; border: 1px solid var(--border); border-radius: 12px; background: var(--btn-bg); }
.cp-detail-text { flex: 1; min-width: 220px; font-size: 13px; line-height: 1.7; color: var(--text1); }
.cp-detail-text p { margin: 0 0 6px; overflow-wrap: anywhere; }
.cp-price { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text2); }
.cp-price-sel { min-width: 0; padding: 5px 8px; }
.fb-reply { display: flex; gap: 8px; align-items: flex-start; margin-top: 10px; flex-wrap: wrap; }
.fb-reply-input { flex: 1; min-width: 240px; resize: vertical; }
.cr-title { min-width: 0; overflow-wrap: anywhere; }
.fb-crash { margin: 8px 0 0; padding: 8px 10px; max-height: 220px; overflow: auto; white-space: pre-wrap; word-break: break-all; font-size: 12px; line-height: 1.6; color: var(--text2); background: color-mix(in srgb, var(--text2) 8%, transparent); border: 1px solid var(--border); border-radius: 10px; }
.notice-full { white-space: normal; word-break: break-word; cursor: pointer; }
.ap-table td.ellipsis[title] { cursor: pointer; }
.modal { width: min(680px, 94vw); max-height: 86vh; display: flex; flex-direction: column; border-radius: 14px; background: var(--bg); border: 1px solid var(--border); overflow: hidden; }
.modal-head { display: flex; justify-content: space-between; align-items: center; padding: 11px 14px; border-bottom: 1px solid var(--border); color: var(--text1); }
.modal-close { border: none; background: transparent; color: var(--text2); font-size: var(--fs-lg); cursor: pointer; }
.modal-body { padding: 12px 14px; overflow-y: auto; color: var(--text1); font-size: 13.5px; line-height: 1.6; }
.preview-raw { margin: 0; white-space: pre-wrap; word-break: break-word; font-family: inherit; color: var(--text1); }
.modal-foot { padding: 10px 14px; border-top: 1px solid var(--border); display: flex; justify-content: flex-end; gap: var(--sp-2); }
.modal.small { width: min(420px, 92vw); }
.ap-input.w100 { width: 100%; box-sizing: border-box; }
/* 主题 toast */
.ap-toasts { position: fixed; top: 74px; right: 20px; z-index: 400; display: flex; flex-direction: column; gap: var(--sp-2); }
.ap-toast { cursor: pointer; font: inherit; text-align: left;
  padding: 8px 14px; border-radius: var(--r-md); font-size: var(--fs-md); font-weight: var(--fw-semi);
  background: var(--bg); border: 1px solid var(--border); color: var(--text1);
  box-shadow: 0 8px 30px rgba(0, 0, 0, .3);
  max-width: min(360px, calc(100vw - 40px));
  overflow-wrap: anywhere;
}
.ap-toast.err { border-color: #e5484d; color: color-mix(in srgb, #e5484d 80%, var(--text1)); }
.toast-enter-active, .toast-leave-active { transition: opacity .25s, transform .25s; }
.dash-row.clickable { cursor: pointer; border-radius: 8px; }
.dash-row.clickable:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.more-menu { position: fixed; z-index: 350; min-width: 168px; display: flex; flex-direction: column; padding: 6px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg); box-shadow: 0 12px 36px rgba(0,0,0,.28); }
.more-menu button { border: none; background: transparent; color: var(--text1); text-align: left; min-height: 40px; padding: 7px 12px; border-radius: 8px; font-size: 13.5px; cursor: pointer; }
.more-menu button:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.more-menu button.danger { color: color-mix(in srgb, #e5484d 82%, var(--text1)); }
.prompt-error { margin: 8px 0 0; font-size: 12.5px; color: color-mix(in srgb, #e5484d 82%, var(--text1)); }
/* 页内填写面板（拒绝理由/通知选人/权限展开，替代原弹窗） */
.reject-panel { margin-top: 8px; padding: 10px 12px; border: 1px solid color-mix(in srgb, #e5484d 35%, transparent); border-radius: var(--r-md); background: color-mix(in srgb, #e5484d 5%, transparent); display: flex; flex-direction: column; gap: 8px; }
.reject-panel b { color: var(--text1); font-size: 13.5px; }
.reject-panel .ap-meta { white-space: normal; overflow-wrap: anywhere; }
.reject-panel .audit-ops { justify-content: flex-end; }
.pick-panel { margin: 0 0 8px; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--btn-bg); display: flex; flex-direction: column; gap: 8px; }
.pick-panel b { color: var(--text1); font-size: 13.5px; }
.perm-expand { background: color-mix(in srgb, var(--brand-1) 5%, transparent); }
.perm-expand b { color: var(--text1); font-size: 13.5px; display: block; margin-bottom: 8px; }
.perm-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 6px; margin-bottom: 10px; }
.perm-grid .perm-item.big { margin-bottom: 0; }
.perm-expand .audit-ops { justify-content: flex-end; }
.user-sel-item.muted { color: var(--text2); cursor: default; }
.user-sel-item.muted:hover { background: transparent; }
button.code-chip { font: inherit; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateX(16px); }

@media (max-width: 900px) {
  .admin-panel { flex-direction: column; padding: 12px 12px 24px; }
  .ap-side { width: 100%; position: static; margin-top: 0; max-height: none; overflow-y: visible; padding: 0 0 var(--sp-2); }
  .ap-brand { display: none; }
  /* 顶部导航：单行横向滚动，不换行成格子（格子会把按钮压成竖排字） */
  .ap-foot { margin-top: 4px; padding-top: 4px; border-top: none; }
  .ap-back { width: auto; min-height: 40px; padding: 6px 12px; }
  .ap-head-title { font-size: 16.5px; }
  .ap-btn.sm, .ops .ap-btn.sm { min-height: 40px; }
  .code-chip { min-height: 40px; }
  .ap-nav { flex-direction: row; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch; padding-bottom: var(--sp-1); }
  .ap-nav::-webkit-scrollbar { display: none; }
  .ap-nav-item { flex-shrink: 0; white-space: nowrap; min-height: 40px; padding: 8px var(--sp-3); }
  .ap-main { margin-top: 6px; margin-left: 0; }
  /* 数据卡：5 列 → 2 列，最后一张跨两列；标签永不竖排 */
  .stat-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
  .stat-card { padding: 8px 6px 6px; }
  .stat-card b { font-size: 20px; }
  /* 英文标签比中文长：允许换行，不截断（390 英文不溢出） */
  .stat-card span { white-space: normal; overflow-wrap: break-word; line-height: 1.35; }
  /* 图表 + 快捷入口 + 底部两栏：上下堆叠，按钮全宽不竖排 */
  .chart-pair { grid-template-columns: minmax(0, 1fr); }
  .dash-bottom { grid-template-columns: minmax(0, 1fr); }
  .quick-item { white-space: nowrap; }
  /* 表格 → 卡片：每行一张卡，字段按“标签：值”排布，操作按钮成行；不再横向滚动 */
  .ap-table-wrap { overflow-x: visible; margin: 0; background: transparent; border: none; border-radius: 0; padding: 0; }
  .ap-table { font-size: var(--fs-md); min-width: 0; }
  .ap-table thead { display: none; }
  .ap-table, .ap-table tbody, .ap-table tr, .ap-table td { display: block; width: 100%; box-sizing: border-box; }
  .ap-table tr { border: 1px solid var(--border); border-radius: var(--r-md); background: var(--btn-bg); padding: 8px 12px; margin-bottom: 8px; }
  .ap-table td { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-3); padding: 3px 0; border-bottom: 1px solid color-mix(in srgb, var(--border) 45%, transparent); overflow-wrap: anywhere; }
  .ap-table td:last-child { border-bottom: none; }
  .ap-table td::before { content: attr(data-label); flex: none; font-size: var(--fs-sm); color: var(--text2); }
  .ap-table td .ellipsis, .ap-table .ellipsis { max-width: none; white-space: normal; }
  .ap-table td.ops { display: flex; flex-wrap: wrap; gap: 6px; padding-top: var(--sp-2); position: static; background: transparent; box-shadow: none; justify-content: flex-start; }
  .ap-table td.name-cell { max-width: none; white-space: normal; }
  .perm-expand-row td.perm-expand { display: block; }
  .perm-expand-row td.perm-expand::before { display: none; }
  .ap-table td.ops::before { display: none; }
  /* 空表/整行提示没有 data-label，::before 空占位会把文字顶到右边 */
  .ap-table td.empty-tip, .ap-table td.ai-detail, .ap-table td.ap-meta { justify-content: center; text-align: center; }
  .ap-table td.empty-tip::before, .ap-table td.ai-detail::before, .ap-table td.ap-meta::before { display: none; }
  .ap-table td.ai-detail { justify-content: flex-start; text-align: left; }
  .ops { flex-direction: row; }
  .sel-col input, .sel-cell input, .card-check { width: 18px; height: 18px; }
  /* 批量栏在手机端贴紧内容 */
  .batch-bar { padding: 7px 9px; gap: 6px; }
  .sel-all-mobile { display: inline-flex; margin-bottom: 8px; }
}

.ap-link { color: var(--brand-1); text-decoration: underline; text-underline-offset: 3px; }
.ap-link:hover { text-decoration: underline; }
.ap-link-btn { background: none; border: none; padding: 0; font: inherit; color: var(--brand-1); cursor: pointer; display: inline-flex; align-items: center; gap: 6px; text-align: left; }
.ap-link-btn:hover { text-decoration: underline; }
.beian-dirty { color: var(--brand-1); font-size: 12.5px; margin: 4px 0 10px; }
.beian-error { color: color-mix(in srgb, #e5484d 80%, var(--text1)); font-size: 13px; margin: 4px 0 10px; }
.ap-h3 { font-size: 14.5px; margin: 14px 0 8px; color: var(--text1); }
.ap-h3:first-child { margin-top: 0; }
</style>

<template>
  <div class="settings-page">
    <div class="set-head">
      <div>
        <h1 class="set-title">{{ $t(sectionTitle) }}</h1>
        <p class="set-sub">{{ section ? '' : $t('管理你的账号、外观与偏好') }}</p>
      </div>
      <button class="page-back" :aria-label="$t('返回')" @click="pageBack">← {{ $t(backLabel) }}</button>
    </div>


    <!-- 设置主页：分组入口，每行右侧 > 进整页子设置（与 App 定案一致，不摊开关、不弹窗） -->
    <template v-if="!section">
      <div class="set-search">
        <input v-model="setQuery" class="set-search-input" :aria-label="$t('搜索设置')" :placeholder="$t('搜索设置')" />
      </div>
      <template v-if="setQuery.trim()">
        <button v-for="e in searchResults" :key="e.title" type="button" class="set-entry" @click="goEntry(e)">
          <span class="set-row-txt">
            <span class="set-row-title">{{ $t(e.title) }}</span>
            <span class="set-row-sub">{{ $t(e.sub) }}</span>
          </span>
          <span class="set-chev">›</span>
        </button>
        <div v-if="!searchResults.length" class="set-empty">{{ $t('没有找到这个设置，换个词试试（比如字体、密码、通知）') }}</div>
      </template>
      <div v-for="grp in (setQuery.trim() ? [] : filteredGroups)" :key="grp.name" class="set-home-group">
        <div class="set-group-name">{{ $t(grp.name) }}</div>
        <button v-for="e in grp.entries" :key="e.key" type="button" class="set-entry" @click="goEntry(e)">
          <span class="set-row-txt">
            <span class="set-row-title">{{ $t(e.title) }}</span>
            <span class="set-row-sub">{{ $t(e.sub) }}</span>
          </span>
          <span class="set-chev">›</span>
        </button>
      </div>
    </template>

    <!-- 写错段名不许整页空白：明说没有这个页，给回设置主页的路 -->
    <section v-if="section && !sectionKnown" class="set-card">
      <div class="set-empty">{{ $t('没有这个设置页，可能链接写错了。') }}</div>
      <button type="button" class="set-entry" @click="$router.push('/zhiyu/settings')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('回设置主页') }}</span></span><span class="set-chev">›</span>
      </button>
    </section>

    <!-- 外观 -->
    <section v-if="section === 'appearance'" class="set-card">
      <h3 class="set-group"><AppIcon name="pen" />{{ $t('外观') }}</h3>
      <div class="set-row">
        <div class="set-row-txt">
          <div class="set-row-title">{{ $t('主题') }}</div>
          <div class="set-row-sub">{{ $t('全站生效：官网和应用都用选中的主题，在设置页里统一切换') }}</div>
        </div>
        <div class="theme-pick">
          <button
            v-for="t in themeOptions" :key="t.id" type="button"
            class="theme-opt" :class="{ on: currentTheme === t.id }"
            :aria-pressed="currentTheme === t.id"
            @click="setTheme(t.id)"
          >
            <span class="theme-dot" :class="'dot-' + t.id"><span v-if="currentTheme === t.id" class="theme-check">✓</span></span>
            <span class="theme-label">{{ $t(t.label) }}</span>
          </button>
        </div>
      </div>
      <div class="set-row">
        <div class="set-row-txt">
          <div class="set-row-title">{{ $t('商城主题') }}</div>
          <div class="set-row-sub">{{ $t('墨绿、晚霞、深海在知屿币商城解锁，买了就能在这里换') }}</div>
        </div>
        <div class="theme-pick">
          <button
            v-for="t in mallThemeOptions" :key="t.id" type="button"
            class="theme-opt" :class="{ on: currentTheme === t.id, locked: !t.owned }"
            :aria-pressed="currentTheme === t.id"
            @click="setMallTheme(t)"
          >
            <span class="theme-dot" :class="'dot-' + t.id"><span v-if="currentTheme === t.id" class="theme-check">✓</span><span v-else-if="!t.owned" class="theme-check">{{ $t('锁') }}</span></span>
            <span class="theme-label">{{ $t(t.label) }}</span>
          </button>
        </div>
      </div>
      <p v-if="mallThemesError" class="set-msg err" role="alert">{{ $t('商城主题没加载出来，上面显示的解锁状态可能不对。') }}<button type="button" class="set-retry" @click="loadOwnedThemes">{{ $t('重新加载') }}</button></p>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('导航栏样式') }}</span><span class="set-row-sub">{{ $t('手机底栏的样子：经典免费，浮岛、墨滴相连、伸缩标签、聚光追踪在商城解锁') }}</span></span>
        <span class="seg-pick">
          <button v-for="n in navStyleOptions" :key="n.id" type="button" class="seg-btn" :class="{ on: currentNavStyle === n.id }" :aria-pressed="currentNavStyle === n.id"  :disabled="navSaving" @click="setNavStyle(n)">{{ $st(n, 'label') }}{{ n.locked ? $t(' · 锁') : '' }}</button>
        </span>
      </div>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('壁纸') }}</span><span class="set-row-sub">{{ $t('跟随主题是主题自带的氛围背景，纯净只留底色') }}</span></span>
        <span class="seg-pick">
          <button v-for="o in wallpaperOptions" :key="o.id" type="button" class="seg-btn" :class="{ on: wallpaper === o.id }" :aria-pressed="wallpaper === o.id" @click="setWallpaper(o.id)">{{ $t(o.label) }}</button>
        </span>
      </div>
      <div class="set-divider"></div>
      <h3 class="set-group">{{ $t('阅读排版') }}</h3>
      <p class="set-note">{{ $t('和阅读页里的排版面板是同一份设置，这里改完，打开任意笔记就按新排版显示。保存在这台设备上。') }}</p>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('字号') }}</span><span class="set-row-sub">{{ $t('正文字大小') }}</span></span>
        <span class="seg-pick">
          <button type="button" class="seg-btn" :aria-label="$t('减小字号')" @click="bumpFontSize(-1)">A−</button>
          <span class="seg-val">{{ typeset.fs }}px</span>
          <button type="button" class="seg-btn" :aria-label="$t('增大字号')" @click="bumpFontSize(1)">A＋</button>
        </span>
      </div>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('行距') }}</span><span class="set-row-sub">{{ $t('每行之间的空隙') }}</span></span>
        <span class="seg-pick">
          <button v-for="o in lineHeightOptions" :key="o.v" type="button" class="seg-btn" :class="{ on: typeset.lh === o.v }" :aria-pressed="typeset.lh === o.v" @click="setTypeset({ lh: o.v })">{{ $t(o.label) }}</button>
        </span>
      </div>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('字体') }}</span><span class="set-row-sub">{{ $t('正文用衬线还是无衬线') }}</span></span>
        <span class="seg-pick">
          <button type="button" class="seg-btn" :class="{ on: typeset.font === 'serif' }" :aria-pressed="typeset.font === 'serif'" @click="setTypeset({ font: 'serif' })">{{ $t('衬线') }}</button>
          <button type="button" class="seg-btn" :class="{ on: typeset.font === 'sans' }" :aria-pressed="typeset.font === 'sans'" @click="setTypeset({ font: 'sans' })">{{ $t('无衬线') }}</button>
        </span>
      </div>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('阅读背景') }}</span><span class="set-row-sub">{{ $t('只影响阅读页正文底色') }}</span></span>
        <span class="seg-pick">
          <button v-for="o in readerBgOptions" :key="o.v" type="button" class="seg-btn" :class="{ on: typeset.bg === o.v }" :aria-pressed="typeset.bg === o.v" @click="setTypeset({ bg: o.v })">{{ $t(o.label) }}</button>
        </span>
      </div>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('阅读亮度') }}</span><span class="set-row-sub">{{ $t('阅读页压暗程度') }}</span></span>
        <span class="seg-pick">
          <input class="bright-range" type="range" min="60" max="100" step="5" :value="typeset.brightness" :aria-label="$t('阅读亮度')" @input="setTypeset({ brightness: Number($event.target.value) })" />
          <span class="seg-val">{{ typeset.brightness }}%</span>
        </span>
      </div>
      <div class="typeset-preview" :class="'pv-' + typeset.bg">
        <div class="pv-dim" :style="{ background: 'rgba(0,0,0,' + ((100 - typeset.brightness) / 100).toFixed(2) + ')' }"></div>
        <p :style="previewStyle">{{ $t('知屿把笔记收成一座岛。这一段就是按上面选的字号、行距和字体排的，打开任意一篇笔记，正文也是这个样子。') }}</p>
      </div>
      <button type="button" class="set-entry" @click="$router.push('/zhiyu/mall')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('去商城看看') }}</span><span class="set-row-sub">{{ $t('更多主题和装扮，用知屿币解锁') }}</span></span>
        <span class="set-chev">›</span>
      </button>
    </section>

    <!-- 账号与安全：主页只放入口，资料/邮箱/密码/ID/注销各自整页 -->
    <section v-if="section === 'account'" class="set-card">
      <h3 class="set-group"><AppIcon name="user" />{{ $t('账号与安全') }}</h3>
      <p v-if="accountLoadError" class="set-msg err" role="alert">{{ $t('账号信息没加载出来，下面显示的可能不是最新的。') }}<button type="button" class="set-retry" @click="loadAccount">{{ $t('重新加载') }}</button></p>
      <div class="acct-top">
        <div class="set-avatar big">
          <img v-if="account.avatar" :src="account.avatar" alt="avatar" />
          <span v-else>{{ (account.nickname || '?').slice(0, 1) }}</span>
        </div>
        <div class="acct-info">
          <div class="acct-name">{{ account.nickname || account.username }}<span class="role-badge" :class="{ admin: account.role === 'admin' }">{{ account.role === 'admin' ? $t('管理员') : $t('用户', { ctx: 'role' }) }}</span></div>
          <div class="acct-username">{{ $t('ID：') }}<b>@{{ account.username }}</b></div>
          <div class="acct-email" v-if="currentEmail">{{ $t('邮箱：{email}', { email: currentEmail }) }}</div>
        </div>
      </div>
      <div class="acct-stats">
        <div class="stat"><b>{{ account.points ?? 0 }}</b><span>{{ $t('知屿币') }}</span></div>
        <div class="stat"><b>{{ fmtSeconds(account.read_seconds) }}</b><span>{{ $t('阅读时长') }}</span></div>
        <div class="stat"><b :title="(account.created_at || '').slice(0, 10)">{{ fmtJoinDate(account.created_at) }}</b><span>{{ $t('加入时间') }}</span></div>
      </div>
      <div class="set-divider"></div>
      <button type="button" class="set-entry" @click="goSection('account-profile')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('个人资料') }}</span><span class="set-row-sub">{{ $t('头像、昵称、签名、简介、兴趣') }}</span></span><span class="set-chev">›</span>
      </button>
      <button type="button" class="set-entry" @click="goSection('account-email')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('邮箱') }}</span><span class="set-row-sub">{{ currentEmail ? $t('已绑定 {email}', { email: currentEmail }) : $t('未绑定邮箱') }}</span></span><span class="set-chev">›</span>
      </button>
      <button type="button" class="set-entry" @click="goSection('account-password')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('密码') }}</span><span class="set-row-sub">{{ hasPassword === null ? $t('正在确认账号状态') : (hasPassword ? $t('修改登录密码') : $t('还没设置密码，点这里设置')) }}</span></span><span class="set-chev">›</span>
      </button>
      <button type="button" class="set-entry" @click="goSection('account-id')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('修改 ID') }}</span><span class="set-row-sub">{{ $t('@{username}，每月可改一次', { username: account.username }) }}</span></span><span class="set-chev">›</span>
      </button>
      <button type="button" class="set-entry danger-entry" @click="goSection('account-cancel')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('注销账号') }}</span><span class="set-row-sub">{{ $t('注销后不能再登录，想清楚再点') }}</span></span><span class="set-chev">›</span>
      </button>
    </section>

    <!-- 个人资料子页 -->
    <section v-if="section === 'account-profile'" class="set-card">
      <h3 class="set-group">{{ $t('个人资料') }}</h3>
      <p v-if="accountLoadError" class="set-msg err" role="alert">{{ $t('资料没加载出来，先别保存，免得把原来的覆盖掉。') }}<button type="button" class="set-retry" @click="loadAccount">{{ $t('重新加载') }}</button></p>
      <div class="avatar-row">
        <div class="set-avatar" :class="{ clickable: form.avatar }" :tabindex="form.avatar ? 0 : -1" :role="form.avatar ? 'button' : undefined" :aria-label="form.avatar ? $t('查看头像大图') : undefined" @click="form.avatar && (viewAvatar = true)" @keydown.enter.prevent.self="form.avatar && (viewAvatar = true)" @keydown.space.prevent.self="form.avatar && (viewAvatar = true)" :data-tip="$t('点击查看大图')">
          <img v-if="form.avatar" :src="form.avatar" alt="avatar" />
          <span v-else>{{ (form.nickname || '?').slice(0, 1) }}</span>
        </div>
        <label class="set-btn ghost">{{ uploadingAvatar ? $t('上传中…') : $t('更换头像') }}<input type="file" accept="image/*" hidden :disabled="uploadingAvatar" @change="onAvatar" /></label>
        <router-link class="set-btn ghost" to="/zhiyu/edit-profile">{{ $t('历史头像与更多资料') }}</router-link>
      </div>
      <div class="set-row"><label>{{ $t('昵称') }}</label><input v-model="form.nickname" class="set-input" maxlength="32" :aria-label="$t('2–32 个字符')" :placeholder="$t('2–32 个字符')" @input="formTouched = true" /></div>
      <div class="set-row"><label>{{ $t('主页签名') }}</label><input v-model="form.home_signature" class="set-input" maxlength="40" :aria-label="$t('显示在主页名字下面，留空显示简介')" :placeholder="$t('显示在主页名字下面，留空显示简介')" @input="formTouched = true" /></div>
      <div class="set-row"><label>{{ $t('简介') }}</label><textarea v-model="form.bio" class="set-input" rows="2" maxlength="200" :aria-label="$t('一句话介绍自己')" :placeholder="$t('一句话介绍自己')" @input="formTouched = true"></textarea></div>
      <div class="set-row"><label>{{ $t('兴趣') }}</label><input v-model="form.interests" class="set-input" maxlength="200" :aria-label="$t('如：数学、摄影、羽毛球')" :placeholder="$t('如：数学、摄影、羽毛球')" @input="formTouched = true" /></div>
      <p v-if="profileMsg" class="set-msg" :class="{ err: profileErr }">{{ profileMsg }}</p>
      <div class="set-actions"><button class="set-btn primary" :disabled="savingProfile || accountLoadError" @click="saveProfile">{{ savingProfile ? $t('保存中…') : $t('保存资料') }}</button></div>
    </section>

    <!-- 邮箱子页 -->
    <section v-if="section === 'account-email'" class="set-card">
      <h3 class="set-group">{{ $t('邮箱') }}</h3>
      <div class="set-row">
        <label>{{ $t('当前邮箱') }}</label>
        <span v-if="currentEmail" class="set-static">{{ $t('已绑定 {email}', { email: currentEmail }) }}</span>
        <span v-else class="set-static dim">{{ $t('未绑定邮箱') }}</span>
      </div>
      <p class="set-note">{{ $t('换邮箱要往新邮箱发验证码，填对了才换得上；换之前旧邮箱照常能登录。') }}</p>
      <div class="set-row">
        <label>{{ $t('新邮箱') }}</label>
        <input v-model="email.value" type="email" autocomplete="email" class="set-input" :aria-label="$t('输入新邮箱')" :placeholder="$t('输入新邮箱')" />
        <button class="set-btn ghost" :disabled="sending || codeCountdown > 0" @click="sendEmailCode">{{ sending ? $t('发送中…') : (codeCountdown > 0 ? $t('{n} 秒后重发', { n: codeCountdown }) : $t('发验证码')) }}</button>
      </div>
      <div class="set-row">
        <label>{{ $t('验证码') }}</label>
        <input v-model="email.code" class="set-input" maxlength="6" inputmode="numeric" autocomplete="one-time-code" :aria-label="$t('邮箱收到的 6 位验证码')" :placeholder="$t('邮箱收到的 6 位验证码')" />
      </div>
      <p v-if="emailMsg" class="set-msg" :class="{ err: emailErr }">{{ emailMsg }}</p>
      <div class="set-actions"><button class="set-btn primary" :disabled="savingEmail" @click="saveEmail">{{ savingEmail ? $t('保存中…') : (currentEmail ? $t('更换邮箱') : $t('绑定邮箱')) }}</button></div>
    </section>

    <!-- 密码子页 -->
    <section v-if="section === 'account-password'" class="set-card">
      <h3 class="set-group">{{ $t('密码') }}</h3>
      <p v-if="hasPassword === null" class="set-msg err" role="alert">{{ $t('正在确认你的账号状态，确认完才能改密码。') }}<button type="button" class="set-retry" @click="loadAccount">{{ $t('重新加载') }}</button></p>
      <p v-else class="set-note">{{ hasPassword ? $t('改完密码，其他设备会被退出登录，这台设备保持登录。') : $t('你还没设置过密码（之前用验证码登录），在这里设置一个，之后也能用密码登录。') }}</p>
      <div v-if="hasPassword" class="set-row"><label>{{ $t('当前密码') }}</label><input v-model="pwd.old" type="password" autocomplete="current-password" class="set-input" :aria-label="$t('输入当前密码')" :placeholder="$t('输入当前密码')" /></div>
      <div class="set-row"><label>{{ $t('新密码') }}</label><input v-model="pwd.nw" type="password" autocomplete="new-password" class="set-input" :aria-label="$t('至少 6 位')" :placeholder="$t('至少 6 位')" /></div>
      <div class="set-row"><label>{{ $t('确认新密码') }}</label><input v-model="pwd.confirm" type="password" autocomplete="new-password" class="set-input" :aria-label="$t('再输一次新密码')" :placeholder="$t('再输一次新密码')" /></div>
      <p v-if="pwdMsg" class="set-msg" :class="{ err: pwdErr }">{{ pwdMsg }}</p>
      <div class="set-actions"><button class="set-btn primary" :disabled="savingPwd || hasPassword === null" @click="savePwd">{{ savingPwd ? $t('保存中…') : (hasPassword ? $t('修改密码') : $t('设置密码')) }}</button></div>
    </section>

    <!-- 修改 ID 子页 -->
    <section v-if="section === 'account-id'" class="set-card">
      <h3 class="set-group">{{ $t('修改 ID') }}</h3>
      <p class="modal-tip">{{ $t('ID 是你在知屿的唯一标识（@用户名），会显示在个人主页。每月仅可修改一次，改完旧 ID 立刻失效。') }}</p>
      <div class="set-row"><label>{{ $t('当前 ID') }}</label><span class="set-static">@{{ account.username }}</span></div>
      <div class="set-row"><label>{{ $t('新 ID') }}</label><input v-model="idForm.username" class="set-input" maxlength="32" autocomplete="username" :aria-label="$t('字母/数字/下划线，3–32 位')" :placeholder="$t('字母/数字/下划线，3–32 位')" /></div>
      <p v-if="idMsg" class="set-msg" :class="{ err: idErr }">{{ idMsg }}</p>
      <div class="set-actions"><button class="set-btn primary" :disabled="savingId" @click="saveId">{{ savingId ? $t('修改中…') : $t('确认修改') }}</button></div>
    </section>

    <!-- 注销子页：真接口 /user/cancel-account，后果先说清 -->
    <section v-if="section === 'account-cancel'" class="set-card">
      <h3 class="set-group">{{ $t('注销账号') }}</h3>
      <p class="set-note">{{ $t('注销后：这个账号立刻不能再登录，所有设备都会被退出；你公开的笔记会保留，作者显示为「已注销用户」；私密内容保留在库里但谁也打不开。注销不能自己撤销，想清楚再继续。') }}</p>
      <p v-if="hasPassword === null" class="set-msg err" role="alert">{{ $t('正在确认你的账号状态，确认完才能注销。') }}<button type="button" class="set-retry" @click="loadAccount">{{ $t('重新加载') }}</button></p>
      <div v-else-if="hasPassword" class="set-row"><label>{{ $t('登录密码') }}</label><input v-model="cancelForm.password" type="password" class="set-input" :aria-label="$t('输入密码确认是你本人')" :placeholder="$t('输入密码确认是你本人')" /></div>
      <template v-else>
        <div class="set-row">
          <label>{{ $t('邮箱验证码') }}</label>
          <input v-model="cancelForm.code" class="set-input" :aria-label="$t('发到你邮箱的验证码')" :placeholder="$t('发到你邮箱的验证码')" />
          <button class="set-btn ghost" :disabled="sending || codeCountdown > 0" @click="sendCancelCode">{{ sending ? $t('发送中…') : (codeCountdown > 0 ? $t('{n} 秒后重发', { n: codeCountdown }) : $t('发验证码')) }}</button>
        </div>
      </template>
      <div class="set-row"><label>{{ $t('确认') }}</label><input v-model="cancelForm.confirm" class="set-input" :aria-label="$t('输入「注销」两个字')" :placeholder="$t('输入「注销」两个字')" /></div>
      <p v-if="cancelMsg" class="set-msg" :class="{ err: cancelErr }">{{ cancelMsg }}</p>
      <div class="set-actions"><button class="set-btn danger" :disabled="cancelling || hasPassword === null" @click="doCancelAccount">{{ cancelling ? $t('注销中…') : $t('确认注销') }}</button></div>
    </section>

    <!-- 隐私设置 -->
    <section v-if="section === 'privacy'" class="set-card">
      <h3 class="set-group"><AppIcon name="settings" />{{ $t('隐私') }}</h3>
      <p v-if="accountLoadError" class="set-msg err" role="alert">{{ $t('隐私设置没加载出来，下面显示的可能不是最新的，先别动开关。') }}<button type="button" class="set-retry" @click="loadAccount">{{ $t('重新加载') }}</button></p>
      <div v-for="r in privacyRows" :key="r.key" class="set-row priv-row">
        <span class="set-row-txt">
          <span class="set-row-title">{{ $t(r.label) }}</span>
          <span class="set-row-sub">{{ $t(r.hint) }}</span>
        </span>
        <button class="set-switch" role="switch" :aria-checked="!!privacy[r.key]" :class="{ on: privacy[r.key] }" :disabled="privSaving === r.key || accountLoadError" :aria-label="$t(r.label)" @click="togglePriv(r.key)"><span class="knob"></span></button>
      </div>
      <div class="set-row dm-row">
        <label class="dm-label" for="dm-permission">{{ $t('谁能给我发私信') }}</label>
        <select id="dm-permission" v-model="privacy.dm_permission" class="set-input dm-select" :disabled="dmSaving || !!accountLoadError" @change="saveDm">
          <option value="all">{{ $t('所有人') }}</option>
          <option value="followers">{{ $t('我关注的人') }}</option>
          <option value="none">{{ $t('不接收私信') }}</option>
        </select>
      </div>
    </section>

    <!-- 通知：分类开关接真接口，关掉的类别不再进通知列表（旧通知不删，重新打开还在） -->
    <section v-if="section === 'notifications'" class="set-card">
      <h3 class="set-group"><AppIcon name="bell" />{{ $t('通知') }}</h3>
      <p class="set-note">{{ $t('关掉哪类，哪类就不再出现在通知列表里，也不再算未读；已经收到的不会被删，重新打开还能看到。系统通知（站长通知、知屿币发放与兑换）涉及账号和知屿币，不能关。') }}</p>
      <p v-if="notifLoading" class="set-note">{{ $t('正在读取你的通知设置…') }}</p>
      <p v-else-if="notifError" class="set-msg err" role="alert">{{ notifError }} <button type="button" class="set-retry" @click="loadNotifPrefs">{{ $t('重新加载') }}</button></p>
      <template v-else>
        <div v-for="r in notifRows" :key="r.key" class="set-row priv-row">
          <span class="set-row-txt">
            <span class="set-row-title">{{ $t(r.label) }}</span>
            <span class="set-row-sub">{{ $t(r.hint) }}</span>
          </span>
          <button class="set-switch" role="switch" :aria-checked="!!notifPrefs[r.key]" :class="{ on: notifPrefs[r.key] }" :disabled="notifSaving === r.key" :aria-label="$t(r.label)" @click="toggleNotif(r.key)"><span class="knob"></span></button>
        </div>
      </template>
    </section>

    <!-- 通用：语言常驻；开机自启动只有桌面版 -->
    <section v-if="section === 'general'" class="set-card">
      <h3 class="set-group"><AppIcon name="globe" />{{ $t('通用') }}</h3>
      <button type="button" class="set-entry" @click="goSection('language')">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('语言') }}</span><span class="set-row-sub">{{ $t(languageLabel) }}</span></span><span class="set-chev">›</span>
      </button>
      <div v-if="!isDesktop" class="set-row"><span class="set-row-txt"><span class="set-row-title">{{ $t('开机自启动') }}</span><span class="set-row-sub">{{ $t('桌面版才有这个开关，网页版不用设置') }}</span></span></div>
      <div v-if="isDesktop" class="set-row">
        <div class="set-row-txt">
          <div class="set-row-title">{{ $t('开机自启动') }}</div>
          <div class="set-row-sub">{{ $t('登录 Windows 后自动启动知屿桌面版') }}</div>
        </div>
        <button class="switch" type="button" role="switch" :aria-label="$t('开机自启动')" :aria-checked="autoLaunch" :class="{ on: autoLaunch }"  :disabled="autoLaunchSaving" @click="toggleAutoLaunch"><i></i></button>
      </div>
    </section>

    <!-- 语言子页：切换即时生效 -->
    <section v-if="section === 'language'" class="set-card">
      <h3 class="set-group">{{ $t('语言') }}</h3>
      <p class="set-note">{{ $t('切换后立刻生效。英文界面已覆盖主要页面，其余页面会逐步补上，暂时仍显示中文。') }}</p>
      <button v-for="o in languageOptions" :key="o.id" type="button" class="set-entry" @click="setLanguage(o.id)">
        <span class="set-row-txt"><span class="set-row-title">{{ $t(o.label) }}</span><span class="set-row-sub">{{ $t(o.sub) }}</span></span>
        <span v-if="language === o.id" class="lang-on">{{ $t('使用中') }}</span><span v-else class="set-chev">›</span>
      </button>
      <p v-if="languageMsg" class="set-msg">{{ languageMsg }}</p>
    </section>

    <!-- 关于 -->
    <section v-if="section === 'about'" class="set-card">
      <h3 class="set-group"><AppIcon name="help" />{{ $t('关于') }}</h3>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('版本号') }}</span></span>
        <span class="set-static">v{{ version }}</span>
      </div>
      <button v-if="hasUpdateCheck" class="set-row set-link" @click="checkUpdate">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('检查更新') }}</span></span>
        <span class="set-chev">{{ checkingUpdate ? $t('检查中…') : '›' }}</span>
      </button>
      <!-- 最新版简介：只说最新版的简略内容（读 /changelog.xml 第一项），
           完整更新日志只在官网，不再从应用里链进去 -->
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('最新版') }}</span><span class="set-row-sub">{{ latestSummary || $t('当前版本 v{version}', { version }) }}</span></span>
      </div>
      <!-- 知屿官网：桌面端走系统浏览器打开，不在应用壳内打开官网页 -->
      <button class="set-row set-link" @click="openSite">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('知屿官网') }}</span></span>
        <span class="set-chev">›</span>
      </button>
      <router-link class="set-row set-link" to="/privacy">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('隐私政策') }}</span></span>
        <span class="set-chev">›</span>
      </router-link>
      <router-link class="set-row set-link" to="/terms">
        <span class="set-row-txt"><span class="set-row-title">{{ $t('用户协议') }}</span></span>
        <span class="set-chev">›</span>
      </router-link>
    </section>

    <!-- 退出登录：吸底固定栏，滚到哪都能点，不再藏在某个分组中间 -->
    <div v-if="!section && !setQuery.trim()" class="set-logout-bar">
      <button class="set-btn logout-btn" :disabled="loggingOut" @click="doLogout">{{ loggingOut ? $t('正在退出…') : $t('退出登录') }}</button>
    </div>

  </div>

  <!-- 查看大头像 -->
  <div v-if="viewAvatar && form.avatar" class="avatar-view" role="dialog" aria-modal="true" :aria-label="$t('头像大图，点任意处关闭')" v-trap="() => viewAvatar = false" @click="viewAvatar = false">
    <img :src="form.avatar" alt="avatar" />
  </div>

  <!-- 头像裁剪 -->
  <AvatarCrop :visible="cropVisible" :file="cropFile" @done="onCropDone" @close="cropVisible = false" />
</template>

<script>
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import { toast } from '@/utils/toast.js'
import { isAndroidApp, isDesktopApp } from '@/utils/env.js'
import AvatarCrop from '@/components/AvatarCrop.vue'
import AppIcon from '@/design/AppIcon.vue'
import { applyTheme, themeState, THEMES, MALL_THEMES, enforceOwnedTheme, WALLPAPER_OPTIONS, getWallpaper, applyWallpaper } from '@/design/theme.js'
import { PRIVACY_ROWS, filterSettingsEntries } from '@/utils/webSync4.js'
import { NAV_STYLES, applyNavStyle, navStyleState, enforceOwnedNavStyle } from '@/design/navStyle.js'
import { searchSettings, loadTypeset, saveTypeset, clampFontSize, LANGUAGE_OPTIONS, loadLanguage } from '@/utils/webSettings.js'
import { t, setLanguage as applyI18nLanguage } from '@/i18n/index.js'
import { isNewer } from '@/buildInfo.js'
import { validateNickname, validateUsername, validateEmail, humanError } from '@/utils/profileEdit.js'
import { openExternal } from '@/utils/openExternal.js'
import { confirmDialog } from '@/utils/confirm.js'
import { onNetRecovered } from '@/utils/netState.js'
import pkg from '../../package.json'

export default {
  name: 'Settings',
  components: { AvatarCrop, AppIcon },
  data() {
    const u = JSON.parse(localStorage.getItem('kb_user') || 'null') || {}
    return {
      auth: null,
      account: {},
      currentEmail: u.email || '',
      form: { nickname: u.nickname || '', home_signature: u.home_signature || '', bio: u.bio || '', interests: u.interests || '', avatar: u.avatar || '' },
      formTouched: false, accountLoadError: false, uploadingAvatar: false,
      savingProfile: false, savingEmail: false, savingPwd: false, savingId: false, codeCountdown: 0,
      email: { value: '', code: '' },
      sending: false,
      cropVisible: false,
      cropFile: null,
      viewAvatar: false,
      typeset: loadTypeset(),
      language: loadLanguage(),
      languageMsg: '',
      hasPassword: null,
      profileMsg: '', profileErr: false,
      emailMsg: '', emailErr: false,
      pwdMsg: '', pwdErr: false,
      idMsg: '', idErr: false,
      cancelForm: { password: '', code: '', confirm: '' },
      cancelMsg: '', cancelErr: false, cancelling: false,
      idForm: { username: '' },
      pwd: { old: '', nw: '', confirm: '' },
      privacy: Object.fromEntries([...PRIVACY_ROWS.map(r => [r.key, u[r.key] !== 0]), ['dm_permission', u.dm_permission || 'all']]),
      setQuery: '',
      ownedThemeSkus: [], mallThemesError: false, loggingOut: false,
      wallpaper: getWallpaper(), wallpaperOptions: WALLPAPER_OPTIONS,
      // 桌面版：开机自启动开关
      autoLaunch: false,
      isDesktop: false,
      // 关于：版本号取自 package.json，不硬编码
      version: pkg.version,
      checkingUpdate: false,
      // 最新版简介：读 /changelog.xml 第一项的标题 + 描述（一句话），读不到就只显示当前版本
      latestSummary: '',
      notifPrefs: { like: true, favorite: true, comment: true, message: true, friend_request: true, follow: true, updates: true, digest: true },
      notifLoading: false, notifError: '', notifSaving: '', privSaving: '',
      dmSaving: false, dmSaved: u.dm_permission || 'all',
      navSaving: false, autoLaunchSaving: false, privTouchedKeys: [],
    }
  },
  computed: {
    section() { return this.$route.params.section || '' },
    sectionKnown() {
      return ['appearance', 'account', 'account-profile', 'account-email',
        'account-password', 'account-id', 'account-cancel', 'privacy',
        'notifications', 'general', 'language', 'about'].includes(this.section)
    },
    sectionTitle() {
      return {
        appearance: '外观', account: '账号与安全', 'account-profile': '个人资料',
        'account-email': '邮箱', 'account-password': '密码', 'account-id': '修改 ID',
        'account-cancel': '注销账号', privacy: '隐私', general: '通用',
        language: '语言', about: '关于', notifications: '通知',
      }[this.section] || '设置'
    },
    backLabel() {
      if (this.section.startsWith('account-')) return '返回账号与安全'
      if (this.section === 'language') return '返回通用'
      return '返回'
    },
    searchResults() { return searchSettings(this.setQuery) },
    lineHeightOptions() {
      return [{ v: 1.8, label: '紧凑' }, { v: 2, label: '标准' }, { v: 2.3, label: '疏朗' }]
    },
    readerBgOptions() {
      return [{ v: 'paper', label: '跟随主题' }, { v: 'cream', label: '米白' }, { v: 'dark', label: '暗色' }]
    },
    languageOptions() { return LANGUAGE_OPTIONS },
    languageLabel() {
      return (LANGUAGE_OPTIONS.find(o => o.id === this.language) || {}).label || '跟随系统'
    },
    previewStyle() {
      return {
        fontSize: this.typeset.fs + 'px',
        lineHeight: this.typeset.lh,
        fontFamily: this.typeset.font === 'serif' ? 'var(--font-display)' : undefined,
      }
    },
    privacyRows() { return PRIVACY_ROWS },
    notifRows() {
      return [
        { key: 'like', label: '点赞', hint: '有人点赞你的笔记时提醒' },
        { key: 'favorite', label: '收藏', hint: '有人收藏你的笔记时提醒' },
        { key: 'comment', label: '评论与回复', hint: '有人评论你的笔记、回复你的评论、或在评论/群聊里 @你时提醒' },
        { key: 'message', label: '私信', hint: '有人发私信时进通知列表；关掉后私信本身照常到，只是不再进通知' },
        { key: 'friend_request', label: '好友动态', hint: '有人请求添加你为好友、或通过你的好友申请时提醒' },
        { key: 'follow', label: '新关注', hint: '有人关注你时提醒' },
        { key: 'updates', label: '更新动态', hint: '追更的合集出新章、订阅的笔记更新、你的笔记被引用时提醒' },
        { key: 'digest', label: '每日摘要', hint: '每天一条站内动态摘要' },
      ]
    },
    mallThemeOptions() {
      return MALL_THEMES.map(t => ({ ...t, owned: this.ownedThemeSkus.includes(t.sku) }))
    },
    currentNavStyle() { return navStyleState.id },
    navStyleOptions() {
      return NAV_STYLES.map(n => ({ ...n, locked: n.id !== 'classic' && !this.ownedThemeSkus.includes(n.sku) }))
    },
    settingGroups() {
      return [
        { name: '常用', entries: [
          { key: 'appearance', title: '外观', sub: '主题、字体、阅读排版', section: 'appearance' },
          { key: 'account', title: '账号与安全', sub: '资料、头像、邮箱、密码、ID', section: 'account' },
          { key: 'privacy', title: '隐私', sub: '主页、点赞收藏、私信权限', section: 'privacy' },
          { key: 'notifications', title: '通知', sub: '点赞、评论、私信等提醒开关', section: 'notifications' },
          { key: 'general', title: '通用', sub: '语言、开机自启动', section: 'general' },
        ] },
        { name: '更多', entries: [
          { key: 'pet', title: '宠物', sub: '喂食、性格、喂养记录', path: '/zhiyu/pet' },
          { key: 'mcp', title: '外部接入', sub: '发链接配对、权限、调用记录', path: '/zhiyu/mcp' },
          { key: 'ai-settings', title: 'AI 设置', sub: '选模型、联网、自带密钥', path: '/zhiyu/ai-settings' },
          { key: 'ai-memory', title: 'AI 记忆', sub: 'AI 自动记的偏好，查看修改删除', path: '/zhiyu/ai-memory' },
          { key: 'tasks', title: '任务中心', sub: '导入、导出、AI 任务', path: '/zhiyu/tasks' },
          { key: 'backup', title: '整库备份与恢复', sub: '导出全部笔记、从备份恢复', path: '/zhiyu/backup-restore' },
          { key: 'drafts', title: '草稿箱', sub: '没写完的和修改稿', path: '/zhiyu/drafts' },
          { key: 'recycle', title: '回收站', sub: '删掉的笔记保留 30 天', path: '/zhiyu/recycle-bin' },
          { key: 'help', title: '帮助与反馈', sub: '常见问题、提交反馈看回复', path: '/zhiyu/help-feedback' },
          { key: 'about', title: '关于', sub: '版本、官网、协议', section: 'about' },
        ] },
      ]
    },
    filteredGroups() {
      return this.settingGroups
        .map(g => ({ ...g, entries: filterSettingsEntries(g.entries, this.setQuery) }))
        .filter(g => g.entries.length)
    },
    currentTheme() { return themeState.id },
    themeOptions() {
      // 四个主题全在设置页里切换（2026-11-30：顶栏主题下拉已删，守卫不再拉回暖纸）
      return THEMES.map((t) => ({ id: t.id, label: t.short }))
    },
    // 检查更新：桌面与安卓都有（window.desktop 在两端都被注入），网页没有更新机制。
    // 安卓走 HTTPS version.json + 更新弹窗；桌面走 window.desktop.checkUpdate（读 HTTP 直连 IP 的 version.json）。
    hasUpdateCheck() { return !!(window.desktop && window.desktop.checkUpdate) },
  },
  watch: { section() { this._leaveConfirmed = false } },
  async mounted() {
    // 注意：不能用 !!window.desktop 判桌面——Tauri 在安卓上也会注入 window.desktop，
    // 手机会被误判成桌面，通用（开机自启动）就显示出来了（yao 2026-11-30 反馈）。
    // 真桌面端 UA 含 Electron，安卓 UA 是 zhiyu/x.x.x，用 isDesktopApp() 区分。
    this.isDesktop = isDesktopApp()
    if (this.isDesktop && window.desktop?.getAutoLaunch) {
      try { this.autoLaunch = await window.desktop.getAutoLaunch() } catch (e) { /* 忽略 */ }
    }
    this.loadLatestSummary()
    // 恢复网络/回前台：账号或通知偏好没加载出来就自动重试，不用手动点
    this._offNet = onNetRecovered(() => {
      if (this.accountLoadError) this.loadAccount()
      if (this.notifError) this.loadNotifPrefs()
      if (this.mallThemesError) this.loadOwnedThemes()
    })
  },
  beforeUnmount() { if (this._offNet) this._offNet(); clearInterval(this._codeTimer) },
  async beforeRouteLeave() { return this.confirmLeave() },
  async beforeRouteUpdate(to, from) {
    // 子页之间切换（如资料→账号）也算离开当前表单；进子页时表单是空的不会误拦
    if (to.params.section === from.params.section) return true
    return this.confirmLeave()
  },
  created() {
    this.auth = useAuthStore()
    this.loadAccount()
    this.loadNotifPrefs()
    this.loadOwnedThemes()
  },
  methods: {
    // 拉最新账号信息：失败明说（accountLoadError），不静默拿本地旧值冒充；
    // 用户已经在资料表单里打字时不覆盖他的输入
    loadAccount() {
      // 重试期间不先清错误：旧值可能已过期，开关先保持锁定，
      // 两路都成功才清；任一路失败明说可重试。
      if (this._loadingAccount) return
      this._loadingAccount = true
      let failed = false
      let pending = this.auth.user ? 2 : 1
      const done = () => {
        pending -= 1
        if (pending <= 0) {
          this._loadingAccount = false
          if (!failed) this.accountLoadError = false
        }
      }
      const markFail = () => { failed = true; this.accountLoadError = true; done() }
      api.get('/auth/me').then((res) => {
        const u = res.data || {}
        this.currentEmail = u.email || ''
        // 这次加载期间用户刚拨过的开关以他的操作为准，旧响应不许盖回去
        for (const r of PRIVACY_ROWS) {
          if (!this.privTouchedKeys.includes(r.key)) this.privacy[r.key] = u[r.key] !== 0
        }
        if (!this.privTouchedKeys.includes('dm_permission')) {
          this.privacy.dm_permission = u.dm_permission || 'all'
          this.dmSaved = this.privacy.dm_permission
        }
        if (typeof u.has_password === 'boolean') this.hasPassword = u.has_password
        done()
      }).catch(markFail)
      if (this.auth.user) {
        api.get('/users/' + this.auth.user.id).then((res) => {
          this.account = res.data || {}
          if (!this.formTouched) {
            this.form.nickname = this.account.nickname || ''
            this.form.home_signature = this.account.home_signature || ''
            this.form.bio = this.account.bio || ''
            this.form.interests = this.account.interests || ''
            this.form.avatar = this.account.avatar || ''
          }
          done()
        }).catch(markFail)
      }
    },
    loadOwnedThemes() {
      api.get('/mall/my-items').then((res) => {
        this.ownedThemeSkus = (res.data.items || []).map(i => i.sku)
        this.mallThemesError = false
        // 当前正用着没买的商城主题（残留/改存储）就换回墨白，明说不静默
        if (enforceOwnedTheme(this.ownedThemeSkus)) toast.warning(t('这个商城主题还没解锁，已换回墨白'))
        if (enforceOwnedNavStyle(this.ownedThemeSkus)) toast.warning(t('这个导航栏样式还没解锁，已换回经典'))
      }).catch(() => { this.mallThemesError = true })
    },
    startCodeCountdown() {
      this.codeCountdown = 60
      clearInterval(this._codeTimer)
      this._codeTimer = setInterval(() => {
        this.codeCountdown -= 1
        if (this.codeCountdown <= 0) { this.codeCountdown = 0; clearInterval(this._codeTimer) }
      }, 1000)
    },
    hasUnsaved() {
      return this.formTouched || !!(this.email.value || this.email.code ||
        this.pwd.old || this.pwd.nw || this.pwd.confirm ||
        this.idForm.username || this.cancelForm.password || this.cancelForm.code)
    },
    async confirmLeave() {
      if (this._leaveConfirmed || !this.hasUnsaved()) return true
      try {
        await confirmDialog(t('有没保存的改动，离开就丢了。确定离开吗？'), t('未保存的改动'),
          { confirmButtonText: t('离开'), cancelButtonText: t('继续编辑'), type: 'warning' })
      } catch (e) { return false }
      this._leaveConfirmed = true
      return true
    },
    pageBack() {
      if (this.section.startsWith('account-')) { this.$router.push('/zhiyu/settings/account'); return }
      if (this.section === 'language') { this.$router.push('/zhiyu/settings/general'); return }
      if (this.section) { this.$router.push('/zhiyu/settings'); return }
      if (window.history.length > 1) this.$router.back()
      else this.$router.push('/')
    },
    goSection(sec) { this.$router.push('/zhiyu/settings/' + sec) },
    setTypeset(patch) { this.typeset = saveTypeset({ ...this.typeset, ...patch }) },
    bumpFontSize(d) { this.setTypeset({ fs: clampFontSize(this.typeset.fs + d) }) },
    setLanguage(id) {
      this.language = applyI18nLanguage(id)
      this.languageMsg = t('已保存语言偏好')
    },
    goEntry(e) {
      if (e.path) this.$router.push(e.path)
      else this.$router.push('/zhiyu/settings/' + e.section)
    },
    async setNavStyle(n) {
      if (n.id === navStyleState.id || this.navSaving) return
      if (n.locked) { toast.warning(t('这个导航栏样式还没解锁，去商城看看')); this.$router.push('/zhiyu/mall'); return }
      this.navSaving = true
      try {
        await api.post('/mall/equip', { sku: n.sku })
        applyNavStyle(n.id)
        toast.success(n.id === 'classic' ? t('换回经典导航栏了') : t('导航栏换好了，手机底栏就是新样子'))
      } catch (e) { toast.error(t('没换上，还是原来的导航栏，再试一次')) }
      finally { this.navSaving = false }
    },
    setMallTheme(t) {
      if (!t.owned) { toast.warning(t('这个主题还没解锁，去商城看看')); this.$router.push('/zhiyu/mall'); return }
      applyTheme(t.id)
    },
    async loadNotifPrefs() {
      this.notifLoading = true; this.notifError = ''
      try {
        const r = await api.get('/notifications/prefs')
        if (r.data && r.data.prefs) this.notifPrefs = { ...this.notifPrefs, ...r.data.prefs }
      } catch (e) {
        this.notifError = t('通知设置没读出来，下面的开关先别动。')
      } finally { this.notifLoading = false }
    },
    async toggleNotif(key) {
      if (this.notifSaving || this.notifError) return
      const next = !this.notifPrefs[key]
      this.notifPrefs[key] = next
      this.notifSaving = key
      try {
        const r = await api.put('/notifications/prefs', { [key]: next })
        if (r.data && r.data.prefs) this.notifPrefs = { ...this.notifPrefs, ...r.data.prefs }
        toast.success(next ? t('已打开这类通知') : t('已关掉这类通知'))
      } catch (e) {
        this.notifPrefs[key] = !next
        toast.error(t('没保存上，开关已恢复原样'))
      } finally { this.notifSaving = '' }
    },
    async saveDm() {
      if (this.dmSaving || this.accountLoadError) {
        this.privacy.dm_permission = this.dmSaved
        return
      }
      const next = this.privacy.dm_permission
      if (!this.privTouchedKeys.includes('dm_permission')) this.privTouchedKeys.push('dm_permission')
      this.dmSaving = true
      try {
        await this.auth.updateProfile({ dm_permission: next })
        this.dmSaved = next
        toast.success(t('私信权限已更新'))
      } catch (e) {
        // 回滚到改前真正生效的值（dmSaved），不拿 auth 里的旧值冒充
        this.privacy.dm_permission = this.dmSaved
        toast.error(t('没保存上，已恢复原来的私信权限'))
      } finally { this.dmSaving = false }
    },
    setTheme(id) {
      if (id !== themeState.id) applyTheme(id)
    },
    setWallpaper(id) { this.wallpaper = applyWallpaper(id) },
    // 最新版简介：读 /changelog.xml 第一项（标题 + 描述），只取一句话；失败就留空（模板 fallback 显示当前版本）
    async loadLatestSummary() {
      try {
        const r = await fetch('/changelog.xml', { cache: 'no-store' })
        if (!r.ok) return
        const xml = new DOMParser().parseFromString(await r.text(), 'text/xml')
        const item = xml.querySelector('item')
        if (!item) return
        const title = (item.querySelector('title')?.textContent || '').replace(/^知屿\s*/, '')
        const desc = (item.querySelector('description')?.textContent || '').trim()
        if (title || desc) this.latestSummary = title + (desc ? '：' + desc : '')
      } catch (e) { /* 忽略，fallback 显示当前版本 */ }
    },
    // 知屿官网：系统浏览器打开，不在应用壳内打开官网页
    openSite() { openExternal('https://www.zhiyur.cn/') },
    async checkUpdate() {
      if (this.checkingUpdate) return
      this.checkingUpdate = true
      try {
        // 安卓：不走桌面版的 window.desktop.checkUpdate（它读 HTTP 直连 IP 的 version.json，
        // 且“发现新版本”后只弹 toast、没有下载入口）。直接读 HTTPS version.json，
        // 有新版就发事件让 App.vue 弹出更新弹窗（和开机自动检查同一张弹窗），没新版就弹单例提示。
        if (isAndroidApp()) {
          const ctrl = new AbortController()
          const timer = setTimeout(() => ctrl.abort(), 5000)
          try {
            const r = await fetch('https://www.zhiyur.cn/downloads/version.json', { signal: ctrl.signal })
            const d = await r.json()
            // “新”按 buildInfo.js 的 isNewer 判（与 App.vue 自动检查同一套逻辑）：
            // version 更新，或 version 相同但安卓 build 更大（如 1.15.0 build25 → build26）
            if (d && isNewer(d)) {
              try { localStorage.removeItem('kb-update-dismissed') } catch (e) {}
              window.dispatchEvent(new CustomEvent('zhiyu-show-update', { detail: d }))
            } else {
              toast.success(t('已是最新版本'))
            }
          } catch (e) {
            toast.error(t('检查更新失败，请稍后重试'))
          } finally {
            clearTimeout(timer)
          }
          return
        }
        if (!window.desktop?.checkUpdate) return
        const d = await window.desktop.checkUpdate()
        // 桌面只看 build.windows（version 是手机版号，isNewer 桌面分支已处理）；
        // 检查失败回 { error }，明说失败，不假报「已是最新版本」
        if (d && d.error) {
          toast.error(t('检查更新失败，请稍后重试'))
        } else if (d && isNewer(d)) {
          // 清掉该版本的“已忽略”标记，让现有的 UpdateNotice 更新卡片能在下次检测时正常弹出
          try { localStorage.removeItem('kb-update-dismissed') } catch (e) {}
          toast.success(t('发现新版本 build {build}', { build: d.build?.windows || '' }))
        } else {
          toast.success(t('已是最新版本'))
        }
      } catch (e) { toast.error(t('检查更新失败，请稍后重试')) }
      finally { this.checkingUpdate = false }
    },
    fmtSeconds(s) {
      s = Number(s) || 0
      if (s < 60) return t('{n} 秒', { n: s })
      if (s < 3600) return t('{n} 分', { n: Math.floor(s / 60) })
      return t('{n} 时', { n: (s / 3600).toFixed(1) })
    },
    // 加入时间只显年月（2026年8月）：窄屏上 2026-08-08 会被折成两行，很掉价；完整日期放 title 里
    fmtJoinDate(s) {
      const d = String(s || '').slice(0, 10)
      if (!d) return ''
      const [y, m] = d.split('-')
      return y && m ? t('{y}年{m}月', { y: Number(y), m: Number(m) }) : d
    },
    async onAvatar(e) {
      const file = e.target.files && e.target.files[0]
      e.target.value = ''
      if (!file || this.uploadingAvatar) return
      if (!file.type.startsWith('image/')) { toast.warning(t('选的不是图片，换一张试试')); return }
      this.cropFile = file
      this.cropVisible = true
    },
    async onCropDone(file) {
      this.cropVisible = false
      if (this.uploadingAvatar) return
      this.uploadingAvatar = true
      try {
        const res = await this.auth.uploadAvatar(file)
        this.form.avatar = res.avatar
        this.account.avatar = res.avatar
        toast.success(t('头像已更换'))
      } catch (err) { toast.error(humanError(err, t('头像没上传上，现在的头像没变，稍后重试'))) }
      finally { this.uploadingAvatar = false }
    },
    async saveProfile() {
      if (this.savingProfile || this.accountLoadError) return
      const nickErr = validateNickname(this.form.nickname)
      if (nickErr) { this.profileMsg = nickErr; this.profileErr = true; toast.warning(nickErr); return }
      this.savingProfile = true
      try {
        await this.auth.updateProfile({ nickname: this.form.nickname.trim(), home_signature: (this.form.home_signature || '').trim(), bio: this.form.bio, interests: this.form.interests, avatar: this.form.avatar })
        this.account.nickname = this.form.nickname.trim()
        this.account.home_signature = (this.form.home_signature || '').trim()
        this.formTouched = false
        this.profileMsg = t('资料已保存'); this.profileErr = false
        toast.success(t('资料已保存'))
      } catch (e) {
        this.profileMsg = t('保存失败：{error}', { error: humanError(e, t('网络或服务器问题，改动还在这一页，稍后重试')) })
        this.profileErr = true
        toast.error(t('保存失败'))
      } finally { this.savingProfile = false }
    },
    async sendEmailCode() {
      if (this.sending || this.codeCountdown > 0) return
      const mailErr = validateEmail(this.email.value)
      if (mailErr) { this.emailMsg = mailErr; this.emailErr = true; toast.warning(mailErr); return }
      this.sending = true
      try {
        const r = await api.post('/auth/send-code', { email: this.email.value })
        // dev_code 只在开发构建里生效：生产构建会被 tree-shake 掉（与 Login.vue 同款防护，P0-5 补漏）
        if (import.meta.env.DEV && r.data.dev_code) { this.email.code = r.data.dev_code; toast.success(t('开发模式：验证码已自动填入')) }
        else toast.success(t('验证码已发送到邮箱'))
        this.startCodeCountdown()
        this.emailMsg = t('验证码已发送到 {email}，查收后填进来', { email: this.email.value }); this.emailErr = false
      } catch (e) {
        this.emailMsg = t('验证码没发出去：{error}', { error: humanError(e, t('稍后重试')) })
        this.emailErr = true
        toast.error(humanError(e, t('发送失败')))
      }
      this.sending = false
    },
    async saveEmail() {
      if (this.savingEmail) return
      const mailErr = validateEmail(this.email.value)
      if (mailErr) { this.emailMsg = mailErr; this.emailErr = true; toast.warning(mailErr); return }
      if (!/^\d{6}$/.test(this.email.code.trim())) {
        this.emailMsg = t('验证码是 6 位数字，核对邮箱里的那串再填'); this.emailErr = true
        toast.warning(t('请填写 6 位验证码')); return
      }
      this.savingEmail = true
      try {
        const r = await api.post('/auth/update-email', { email: this.email.value.trim(), code: this.email.code.trim() })
        // 后端回的是脱敏邮箱，只用来显示；不能覆盖 auth.user.email，
        // 不然注销等流程会把验证码发到脱敏的假地址上
        this.currentEmail = r.data.email
        this.email = { value: '', code: '' }
        this.emailMsg = t('邮箱已换成 {email}', { email: this.currentEmail }); this.emailErr = false
        toast.success(t('邮箱已绑定'))
      } catch (e) {
        this.emailMsg = t('没换上：{error}', { error: humanError(e, t('验证码可能不对或过期，重新发一次再试')) })
        this.emailErr = true
        toast.error(humanError(e, t('绑定失败')))
      } finally { this.savingEmail = false }
    },
    async saveId() {
      if (this.savingId) return
      const v = this.idForm.username.trim()
      const idErr = validateUsername(v)
      if (idErr) { this.idMsg = idErr; this.idErr = true; toast.warning(idErr); return }
      if (v === this.account.username) {
        this.idMsg = t('新 ID 和现在的一样，不用改，也不会占用本月次数'); this.idErr = true; return
      }
      this.savingId = true
      try {
        const r = await api.post('/auth/update-username', { username: v })
        this.account.username = r.data.username
        if (this.auth.user) {
          this.auth.user.username = r.data.username
          localStorage.setItem('kb_user', JSON.stringify(this.auth.user))
        }
        this.idForm.username = ''
        this.idMsg = t('ID 已改成 @{username}，下次修改需等 30 天', { username: r.data.username }); this.idErr = false
        toast.success(t('ID 已修改，下次修改需等 30 天'))
      } catch (e) {
        this.idMsg = t('没改上：{error}', { error: humanError(e, t('稍后重试')) })
        this.idErr = true
        toast.error(humanError(e, t('修改失败')))
      } finally { this.savingId = false }
    },
    async togglePriv(key) {
      if (this.privSaving || this.accountLoadError) return
      if (!this.privTouchedKeys.includes(key)) this.privTouchedKeys.push(key)
      this.privacy[key] = !this.privacy[key]
      this.privSaving = key
      try {
        await this.auth.updateProfile({ [key]: this.privacy[key] ? 1 : 0 })
        toast.success(t('隐私设置已更新'))
      } catch (e) {
        this.privacy[key] = !this.privacy[key]
        toast.error(t('没保存上，开关已恢复原样'))
      } finally { this.privSaving = '' }
    },
    async savePwd() {
      if (this.savingPwd || this.hasPassword === null) return
      if (this.hasPassword && !this.pwd.old) {
        this.pwdMsg = t('先输入当前密码'); this.pwdErr = true
        toast.warning(t('先输入当前密码')); return
      }
      if (this.hasPassword && this.pwd.nw && this.pwd.nw === this.pwd.old) {
        this.pwdMsg = t('新密码和当前密码一样，换一个不同的'); this.pwdErr = true
        toast.warning(t('新密码不能和当前密码一样')); return
      }
      if (this.pwd.nw.length < 6) {
        this.pwdMsg = t('新密码至少 6 位'); this.pwdErr = true
        toast.warning(t('新密码至少 6 位')); return
      }
      if (this.pwd.nw !== this.pwd.confirm) {
        this.pwdMsg = t('两次输入的新密码不一致，再核对一次'); this.pwdErr = true
        toast.warning(t('两次输入的新密码不一致')); return
      }
      // 未设置过密码（邮箱验证码注册）可留空旧密码直接设置；已设置密码则后端校验旧密码
      this.savingPwd = true
      try {
        await api.post('/auth/change-password', { old_password: this.pwd.old, new_password: this.pwd.nw })
        this.hasPassword = true
        this.pwdMsg = t('密码已修改，下次登录用新密码'); this.pwdErr = false
        toast.success(t('密码已修改'))
        this.pwd = { old: '', nw: '', confirm: '' }
      } catch (e) {
        this.pwdMsg = t('没改上：{error}', { error: humanError(e, t('当前密码可能不对，核对后再试')) })
        this.pwdErr = true
        toast.error(humanError(e, t('修改失败')))
      } finally { this.savingPwd = false }
    },
    async sendCancelCode() {
      // 无密码账号注销验本人邮箱验证码：本人邮箱前端只有脱敏值，
      // 由服务端发到绑定邮箱（/user/cancel-account/send-code）
      if (this.sending || this.codeCountdown > 0) return
      this.sending = true
      try {
        const r = await api.post('/user/cancel-account/send-code')
        this.startCodeCountdown()
        this.cancelMsg = r.data.email ? t('验证码已发送到你的邮箱（{email}）', { email: r.data.email }) : t('验证码已发送到你的邮箱'); this.cancelErr = false
      } catch (e) {
        this.cancelMsg = t('验证码没发出去：{error}', { error: humanError(e, t('稍后重试')) }); this.cancelErr = true
      }
      this.sending = false
    },
    async doCancelAccount() {
      if (this.cancelling || this.hasPassword === null) return
      if (this.cancelForm.confirm.trim() !== '注销') {
        this.cancelMsg = t('在确认框输入「注销」两个字，才会执行'); this.cancelErr = true; return
      }
      if (this.hasPassword && !this.cancelForm.password) {
        this.cancelMsg = t('先输入登录密码确认是你本人'); this.cancelErr = true; return
      }
      if (!this.hasPassword && !this.cancelForm.code) {
        this.cancelMsg = t('先发验证码并填进来'); this.cancelErr = true; return
      }
      this.cancelling = true
      try {
        await api.post('/user/cancel-account', {
          password: this.cancelForm.password, code: this.cancelForm.code,
        })
        toast.success(t('账号已注销'))
        this._leaveConfirmed = true
        await this.auth.logout()
        this.$router.push('/login')
      } catch (e) {
        this.cancelMsg = t('没注销成：{error}', { error: humanError(e, t('稍后重试')) })
        this.cancelErr = true
      }
      this.cancelling = false
    },
    async doLogout() {
      if (this.loggingOut) return
      this.loggingOut = true
      this._leaveConfirmed = true
      try {
        await this.auth.logout()
        this.$router.push('/login')
      } finally { this.loggingOut = false }
    },
    async toggleAutoLaunch() {
      if (!window.desktop?.setAutoLaunch || this.autoLaunchSaving) return
      const next = !this.autoLaunch
      this.autoLaunchSaving = true
      try {
        await window.desktop.setAutoLaunch(next)
        this.autoLaunch = next
        toast.success(next ? t('已开启开机自启动') : t('已关闭开机自启动'))
      } catch (e) { toast.error(t('操作失败')) }
      finally { this.autoLaunchSaving = false }
    },
  },
}
</script>

<style scoped>
.settings-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 20px 40px; }
.set-head { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--sp-4); margin-bottom: 14px; }
.set-title {
  font-family: var(--font-display);
  font-size: 21px; font-weight: var(--fw-bold); margin: 0 0 var(--sp-1); color: var(--text1);
}
.set-sub { font-size: var(--fs-md); color: var(--text2); margin: 0; }
.page-back {
  background: var(--btn-bg); border: 1px solid var(--border); border-radius: 999px;
  color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi); font-family: inherit;
  padding: 8px 16px; line-height: 1.4; flex-shrink: 0; min-height: 40px;
  cursor: pointer; transition: color .15s, border-color .15s;
}
.page-back:hover { color: var(--brand-1); }
/* 设置分区不再用白卡片：直接铺在暖纸底上，分区间只留一条细分隔线
   （白卡片在暖纸底上太突兀，和每日简报的平铺分区一个做法） */
.set-card {
  position: relative;
  background: transparent; border: none;
  border-radius: 0; padding: 14px 20px var(--sp-1); margin-bottom: 4px;
  box-shadow: none;
}
.set-card + .set-card { border-top: 1px solid var(--border); }
.set-group {
  margin: 0 0 4px; font-family: var(--font-display);
  font-size: var(--fs-lg); font-weight: var(--fw-bold); color: var(--text1);
  display: flex; align-items: center; gap: var(--sp-2);
}
.set-group .app-ic { color: var(--brand-1); }
.set-divider { height: 1px; background: var(--border); margin: 12px 0; }
.acct-top { display: flex; align-items: center; gap: var(--sp-4); margin: var(--sp-2) 0 var(--sp-3); }
.set-avatar {
  width: 56px; height: 56px; border-radius: 50%; overflow: hidden;
  background: var(--brand-1);
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: 22px; font-weight: var(--fw-bold); flex-shrink: 0;
}
.set-avatar.big { width: 60px; height: 60px; font-size: 24px; }
.set-avatar img { width: 100%; height: 100%; object-fit: cover; }
.set-avatar.clickable { cursor: zoom-in; }
.avatar-view { position: fixed; inset: 0; z-index: 300; background: rgba(0,0,0,.6); display: flex; align-items: center; justify-content: center; cursor: zoom-out; }
.avatar-view img { width: 220px; height: 220px; border-radius: 50%; object-fit: cover; border: 3px solid #fff; box-shadow: 0 8px 40px rgba(0,0,0,.5); }
.acct-info { min-width: 0; }
.acct-name { font-size: 16px; font-weight: var(--fw-xbold); color: var(--text1); display: flex; align-items: center; gap: var(--sp-2); }
.role-badge {
  font-size: 10.5px; font-weight: var(--fw-bold); padding: 2px var(--sp-2); border-radius: 999px;
  color: var(--text2); background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid var(--border); white-space: nowrap;
}
.role-badge.admin { color: #fff; background: var(--brand-1); border-color: transparent; }
.acct-username { font-size: var(--fs-md); color: var(--text2); margin-top: 2px; display: flex; align-items: center; gap: 6px; }
.id-edit {
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: var(--fs-xs); min-height: 36px; padding: 0 var(--sp-2);
  border-radius: 6px; cursor: pointer; display: inline-flex;
  align-items: center; justify-content: center; transition: all .15s;
}
.id-edit:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.acct-email { font-size: 12.5px; color: var(--text2); margin-top: var(--sp-1); }
.acct-stats { display: flex; gap: 10px; }
.acct-stats .stat {
  flex: 1; min-width: 0; text-align: center; padding: 8px 6px;
  background: var(--btn-bg); border: 1px solid var(--border);
  border-radius: var(--r-md);
}
/* 数值永不换行成两排：窄屏上宁可字小一点，也不能把日期折成两行 */
.acct-stats .stat b { display: block; font-size: 14px; color: var(--text1); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.acct-stats .stat span { font-size: var(--fs-xs); color: var(--text2); }
.avatar-row { display: flex; align-items: center; gap: var(--sp-4); padding: var(--sp-3) 0 var(--sp-1); }
/* 行高统一 48px：border-box 下 min-height 就是整行高，内容高的行（多行输入）自然长高 */
.set-row { display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-3); padding: 10px 0; border-bottom: 1px solid var(--border); box-sizing: border-box; min-height: 48px; }
.set-row:last-child { border-bottom: none; }
.set-row label { width: 86px; flex-shrink: 0; font-size: 13.5px; color: var(--text2); }
.set-row-txt { flex: 1 1 170px; min-width: 0; }
.set-row-title { font-size: 13.5px; color: var(--text1); }
.set-row-sub { font-size: var(--fs-sm); color: var(--text2); margin-top: 2px; }
.set-static { font-size: 13.5px; color: var(--text1); }
.set-static.dim { color: var(--text2); }
.set-input {
  flex: 1; min-height: 40px; box-sizing: border-box; padding: 8px var(--sp-3); border-radius: 10px;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-family: inherit;
  resize: vertical; min-width: 0;
}
.set-input:focus { outline: none; border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.set-hint { font-size: 11.5px; color: var(--text2); }
.set-actions { display: flex; justify-content: flex-end; padding-top: 10px; }
.set-btn {
  min-height: 40px; padding: 8px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: 13.5px; transition: all .2s;
  white-space: nowrap;
}
.set-btn.primary { color: #fff; border-color: transparent; background: var(--brand-1); }
.set-btn.ghost { padding: var(--sp-2) 14px; font-size: 12.5px; }
.set-btn:hover { transform: translateY(-1px); opacity: .92; }
.set-btn:disabled { opacity: .5; cursor: not-allowed; transform: none; }
.set-switch {
  width: 44px; height: 24px; border-radius: 999px; cursor: pointer;
  border: none; background: #cbd5e1; position: relative;
  transition: background .2s; flex-shrink: 0; padding: 0;
}
.set-switch.on { background: var(--brand-1); }
.set-switch .knob {
  position: absolute; top: 3px; left: 3px; width: 18px; height: 18px;
  border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.25);
  transition: left .2s;
}
.set-switch.on .knob { left: 23px; }
/* 通用里的开关（旧 .switch 结构） */
.switch {
  width: 44px; height: 24px; border-radius: 999px; cursor: pointer;
  border: none; background: #cbd5e1; position: relative;
  transition: background .2s; flex-shrink: 0; padding: 0;
}
.switch.on { background: var(--brand-1); }
.switch i {
  position: absolute; top: 3px; left: 3px; width: 18px; height: 18px;
  border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.25);
  transition: left .2s;
}
.switch.on i { left: 23px; }
/* 主题四选 */
.theme-pick { display: flex; gap: 14px; flex-wrap: wrap; justify-content: flex-end; margin-left: auto; }
.theme-opt {
  display: flex; flex-direction: column; align-items: center; gap: 6px;
  background: none; border: none; padding: 2px; cursor: pointer;
}
.theme-dot {
  width: 34px; height: 34px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  border: 1px solid var(--border);
  color: #fff; font-size: var(--fs-base); font-weight: var(--fw-bold);
  box-shadow: inset 0 0 0 2px rgba(255,255,255,.35);
}
.dot-paper { background: #f5efe2; color: var(--brand-1); box-shadow: inset 0 0 0 2px rgba(154,106,53,.25); }
.dot-sky { background: #e8f1f8; color: #0369a1; }
.dot-black { background: #0a0a0b; }
.dot-inkwhite { background: #ffffff; color: #26292e; box-shadow: inset 0 0 0 2px rgba(38,41,46,.25); }
.theme-opt.on .theme-dot { box-shadow: 0 0 0 2px var(--card-bg), 0 0 0 4px var(--brand-1); }
.theme-label { font-size: var(--fs-sm); color: var(--text2); }
.theme-opt.on .theme-label { color: var(--text1); font-weight: var(--fw-bold); }
/* 退出登录吸底栏：sticky 贴视口底部，滚到哪都看得见、点得到；
   去卡片：直接铺暖纸底，只留按钮自己的一圈边框（双边框修复） */
/* 退出登录在设置主页底部（App 定案）：静态排在入口列表之后，不吸底盖住回收站/关于 */
.set-logout-bar {
  background: transparent; border: none;
  border-radius: 0; padding: var(--sp-3) 0 0; margin-top: var(--sp-2);
  box-shadow: none;
}
.logout-btn { width: 100%; min-height: 44px; padding: 10px 20px; font-size: 14.5px; background: transparent; color: var(--brand-1); border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent); }
.logout-btn:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.set-link { width: 100%; cursor: pointer; text-decoration: none; color: inherit; font-family: inherit; background: none; border: none; padding: 0; text-align: left; }
.set-link:hover .set-row-title { color: var(--brand-1); }
.set-chev { font-size: var(--fs-lg); color: var(--text2); flex-shrink: 0; }
.modal-mask { position: fixed; inset: 0; background: rgba(0,0,0,.45); backdrop-filter: blur(4px); z-index: 200; display: flex; align-items: center; justify-content: center; }
/* 弹窗按应用的设计语言走：暖纸底 + 顶部铜棕细线 + 衬线标题，别像浏览器系统弹窗 */
.modal {
  width: 440px; max-width: 92vw; background: var(--bg-soft);
  border: 1px solid var(--border); border-top: 3px solid var(--brand-1);
  border-radius: 18px; padding: 20px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, .28);
}
.modal h3 { margin: 0 0 8px; font-family: var(--font-display); font-size: 17px; font-weight: var(--fw-bold); color: var(--text1); letter-spacing: .02em; }
.modal-tip { font-size: 12.5px; color: var(--text2); margin: 0 0 var(--sp-3); line-height: 1.6; }
.modal-row { display: flex; align-items: center; gap: var(--sp-3); margin-bottom: 10px; }
.modal-row label { width: 60px; flex-shrink: 0; font-size: 13.5px; color: var(--text2); }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 14px; }
@media (max-width: 560px) {
  .set-row { flex-wrap: wrap; }
  .set-row label { width: 100%; }
  .theme-pick { gap: 14px; }
  .modal { max-width: 86vw; padding: 18px var(--sp-4); }
}
/* 移动端（≤900px）底部有 54px 高的 MobileTabBar（+ 刘海安全区）：
   吸底栏要停在 tab 栏上方，不能被它盖住或盖住它 */
@media (max-width: 900px) {
  /* 底部 tab 栏 54px + 安全区：页底留足，最后一行和保存按钮不被切 */
  .settings-page { padding-bottom: calc(54px + env(safe-area-inset-bottom, 0px) + 24px); }
}

/* 设置主页入口 */
.set-search { margin-bottom: 10px; }
.set-search-input { width: 100%; box-sizing: border-box; min-height: 40px; padding: 9px 16px; border-radius: 999px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 14px; outline: none; font-family: inherit; }
.set-search-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.set-home-group { margin-bottom: 12px; }
.set-group-name { font-size: 12.5px; font-weight: var(--fw-bold); color: var(--text2); letter-spacing: .06em; margin: 14px 0 2px; }
.priv-row .set-row-title, .priv-row .set-row-sub { display: block; }
.set-entry { display: flex; align-items: center; gap: var(--sp-3); width: 100%; box-sizing: border-box; min-height: 48px; padding: 11px 6px; background: none; border: none; border-bottom: 1px solid var(--border); cursor: pointer; text-align: left; font-family: inherit; }
.set-entry:hover .set-row-title { color: var(--brand-1); }
.set-entry .set-row-title, .set-entry .set-row-sub { display: block; }
.set-empty { text-align: center; color: var(--text2); padding: 28px 0; }
.dm-select { max-width: 220px; }
.dot-forest { background: #1d2f23; }
.dot-sunset { background: #f0c493; color: #7c4d1d; }
.dot-deepsea { background: #142a45; }
.theme-opt.locked .theme-dot { opacity: .55; }
.theme-opt.locked .theme-check { font-size: 11px; }
/* 设置做厚：说明、页内消息、分段选择、排版预览 */
.set-row .set-row-title, .set-row .set-row-sub { display: block; }
.set-note { font-size: 12.5px; color: var(--text2); line-height: 1.6; margin: 6px 0 8px; }
.set-retry { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 8px; min-height: 36px; padding: 6px 12px; cursor: pointer; font-size: 12.5px; }
.set-msg { font-size: 13px; color: var(--brand-1); margin: 12px 0 0; line-height: 1.6; }
.set-msg.err { color: #c0392b; }
.seg-pick { margin-left: auto; display: flex; align-items: center; gap: 8px; flex: 1 1 auto; min-width: 0; flex-wrap: wrap; justify-content: flex-end; }
.seg-btn {
  min-height: 40px; padding: 8px 14px; border-radius: 999px; cursor: pointer; font-family: inherit;
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13px;
}
.seg-btn.on { background: var(--brand-1); border-color: transparent; color: var(--btn-text-contrast, #fff); font-weight: var(--fw-bold); }
.seg-val { font-size: 13px; color: var(--text1); min-width: 44px; text-align: center; }
.bright-range { width: 130px; accent-color: var(--brand-1); }
.typeset-preview {
  position: relative; overflow: hidden; border: 1px solid var(--border);
  border-radius: var(--r-md); padding: 14px 16px; margin: 12px 0 6px; color: var(--text1);
}
.typeset-preview p { margin: 0; position: relative; }
.pv-cream { background: #fbf7ee; color: #33302a; }
.pv-dark { background: #17181c; color: #ececf1; }
.pv-dim { position: absolute; inset: 0; pointer-events: none; }
.danger-entry .set-row-title { color: #c0392b; }
.set-btn.danger { background: #c0392b; border-color: transparent; color: #fff; }
.lang-on { font-size: 12.5px; font-weight: var(--fw-bold); color: var(--brand-1); flex-shrink: 0; }
.dm-row { flex-wrap: nowrap; }
.dm-row .dm-label { white-space: nowrap; flex-shrink: 0; width: auto; }
.dm-select { margin-left: auto; min-width: 150px; flex: 0 1 220px; }
</style>

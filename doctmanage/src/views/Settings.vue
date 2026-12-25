<template>
  <div class="settings-page">
    <div class="set-head">
      <div>
        <h2 class="set-title">{{ sectionTitle }}</h2>
        <p class="set-sub">{{ section ? '' : '管理你的账号、外观与偏好' }}</p>
      </div>
      <button class="page-back" aria-label="返回" @click="pageBack">← 返回</button>
    </div>


    <!-- 设置主页：分组入口，每行右侧 > 进整页子设置（与 App 定案一致，不摊开关、不弹窗） -->
    <template v-if="!section">
      <div class="set-search">
        <input v-model="setQuery" class="set-search-input" placeholder="搜索设置" />
      </div>
      <div v-for="grp in filteredGroups" :key="grp.name" class="set-home-group">
        <div class="set-group-name">{{ grp.name }}</div>
        <button v-for="e in grp.entries" :key="e.key" type="button" class="set-entry" @click="goEntry(e)">
          <span class="set-row-txt">
            <span class="set-row-title">{{ e.title }}</span>
            <span class="set-row-sub">{{ e.sub }}</span>
          </span>
          <span class="set-chev">›</span>
        </button>
      </div>
      <div v-if="!filteredGroups.length" class="set-empty">没有找到这个设置，换个词试试</div>
    </template>

    <!-- 外观 -->
    <section v-if="section === 'appearance'" class="set-card">
      <h3 class="set-group"><AppIcon name="pen" />外观</h3>
      <div class="set-row">
        <div class="set-row-txt">
          <div class="set-row-title">主题</div>
          <div class="set-row-sub">全站生效：官网和应用都用选中的主题，在设置页里统一切换</div>
        </div>
        <div class="theme-pick">
          <button
            v-for="t in themeOptions" :key="t.id"
            class="theme-opt" :class="{ on: currentTheme === t.id }"
            @click="setTheme(t.id)"
          >
            <span class="theme-dot" :class="'dot-' + t.id"><span v-if="currentTheme === t.id" class="theme-check">✓</span></span>
            <span class="theme-label">{{ t.label }}</span>
          </button>
        </div>
      </div>
      <div class="set-row">
        <div class="set-row-txt">
          <div class="set-row-title">商城主题</div>
          <div class="set-row-sub">墨绿、晚霞、深海在知屿币商城解锁，买了就能在这里换</div>
        </div>
        <div class="theme-pick">
          <button
            v-for="t in mallThemeOptions" :key="t.id"
            class="theme-opt" :class="{ on: currentTheme === t.id, locked: !t.owned }"
            @click="setMallTheme(t)"
          >
            <span class="theme-dot" :class="'dot-' + t.id"><span v-if="currentTheme === t.id" class="theme-check">✓</span><span v-else-if="!t.owned" class="theme-check">锁</span></span>
            <span class="theme-label">{{ t.label }}</span>
          </button>
        </div>
      </div>
    </section>

    <!-- 账号与安全 -->
    <section v-if="section === 'account'" class="set-card">
      <h3 class="set-group"><AppIcon name="user" />账号与安全</h3>
      <div class="acct-top">
        <div class="set-avatar big">
          <img v-if="account.avatar" :src="account.avatar" alt="avatar" />
          <span v-else>{{ (account.nickname || '?').slice(0, 1) }}</span>
        </div>
        <div class="acct-info">
          <div class="acct-name">{{ account.nickname || account.username }}<span class="role-badge" :class="{ admin: account.role === 'admin' }">{{ account.role === 'admin' ? '管理员' : '用户' }}</span></div>
          <div class="acct-username">ID：<b>@{{ account.username }}</b><button class="id-edit" data-tip="修改 ID（每月一次）" @click="openIdModal">修改</button></div>
          <div class="acct-email" v-if="currentEmail">邮箱：{{ currentEmail }}</div>
        </div>
      </div>
      <div class="acct-stats">
        <div class="stat"><b>{{ account.points ?? 0 }}</b><span>知屿币</span></div>
        <div class="stat"><b>{{ fmtSeconds(account.read_seconds) }}</b><span>阅读时长</span></div>
        <div class="stat"><b :title="(account.created_at || '').slice(0, 10)">{{ fmtJoinDate(account.created_at) }}</b><span>加入时间</span></div>
      </div>
      <div class="set-divider"></div>
      <div class="avatar-row">
        <div class="set-avatar" :class="{ clickable: form.avatar }" @click="form.avatar && (viewAvatar = true)" data-tip="点击查看大图">
          <img v-if="form.avatar" :src="form.avatar" alt="avatar" />
          <span v-else>{{ (form.nickname || '?').slice(0, 1) }}</span>
        </div>
        <label class="set-btn ghost">更换头像<input type="file" accept="image/*" hidden @change="onAvatar" /></label>
      </div>
      <div class="set-row"><label>昵称</label><input v-model="form.nickname" class="set-input" placeholder="昵称" /></div>
      <div class="set-row"><label>简介</label><textarea v-model="form.bio" class="set-input" rows="2" placeholder="一句话介绍自己"></textarea></div>
      <div class="set-row"><label>兴趣</label><input v-model="form.interests" class="set-input" placeholder="如：408 考研、高等数学" /></div>
      <div class="set-actions"><button class="set-btn primary" @click="saveProfile">保存资料</button></div>
      <div class="set-divider"></div>
      <div class="set-row">
        <label>邮箱</label>
        <span v-if="currentEmail" class="set-static">已绑定 {{ currentEmail }}</span>
        <span v-else class="set-static dim">未绑定邮箱</span>
      </div>
      <div class="set-row">
        <label>新邮箱</label>
        <input v-model="email.value" class="set-input" placeholder="输入邮箱" />
        <button class="set-btn ghost" :disabled="sending" @click="sendEmailCode">{{ sending ? '发送中…' : '发验证码' }}</button>
      </div>
      <div class="set-row">
        <label>验证码</label>
        <input v-model="email.code" class="set-input" placeholder="邮箱收到的验证码" />
        <button class="set-btn primary" @click="saveEmail">绑定邮箱</button>
      </div>
      <div class="set-divider"></div>
      <div class="set-row"><label>当前密码</label><input v-model="pwd.old" type="password" class="set-input" placeholder="未设置过密码可留空" /></div>
      <div class="set-row"><label>新密码</label><input v-model="pwd.nw" type="password" class="set-input" placeholder="至少 6 位" /></div>
      <div class="set-row"><label>确认新密码</label><input v-model="pwd.confirm" type="password" class="set-input" /></div>
      <div class="set-actions"><button class="set-btn primary" @click="savePwd">修改密码</button></div>
    </section>

    <!-- 隐私设置 -->
    <section v-if="section === 'privacy'" class="set-card">
      <h3 class="set-group"><AppIcon name="settings" />隐私</h3>
      <div v-for="r in privacyRows" :key="r.key" class="set-row priv-row">
        <span class="set-row-txt">
          <span class="set-row-title">{{ r.label }}</span>
          <span class="set-row-sub">{{ r.hint }}</span>
        </span>
        <button class="set-switch" :class="{ on: privacy[r.key] }" :aria-label="r.label" @click="togglePriv(r.key)"><span class="knob"></span></button>
      </div>
      <div class="set-row">
        <label>谁能给我发私信</label>
        <select v-model="privacy.dm_permission" class="set-input dm-select" @change="saveDm">
          <option value="all">所有人</option>
          <option value="followers">我关注的人</option>
          <option value="none">不接收私信</option>
        </select>
      </div>
    </section>

    <!-- 通用（仅桌面版有设置项） -->
    <section v-if="section === 'general'" class="set-card">
      <h3 class="set-group"><AppIcon name="globe" />通用</h3>
      <div v-if="!isDesktop" class="set-row"><span class="set-row-txt"><span class="set-row-title">开机自启动</span><span class="set-row-sub">桌面版才有这个开关，网页版不用设置</span></span></div>
      <div v-if="isDesktop" class="set-row">
        <div class="set-row-txt">
          <div class="set-row-title">开机自启动</div>
          <div class="set-row-sub">登录 Windows 后自动启动知屿桌面版</div>
        </div>
        <button class="switch" :class="{ on: autoLaunch }" @click="toggleAutoLaunch"><i></i></button>
      </div>
    </section>

    <!-- 关于 -->
    <section v-if="section === 'about'" class="set-card">
      <h3 class="set-group"><AppIcon name="help" />关于</h3>
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">版本号</span></span>
        <span class="set-static">v{{ version }}</span>
      </div>
      <button v-if="hasUpdateCheck" class="set-row set-link" @click="checkUpdate">
        <span class="set-row-txt"><span class="set-row-title">检查更新</span></span>
        <span class="set-chev">{{ checkingUpdate ? '检查中…' : '›' }}</span>
      </button>
      <!-- 最新版简介：只说最新版的简略内容（读 /changelog.xml 第一项），
           完整更新日志只在官网，不再从应用里链进去 -->
      <div class="set-row">
        <span class="set-row-txt"><span class="set-row-title">最新版</span><span class="set-row-sub">{{ latestSummary || ('当前版本 v' + version) }}</span></span>
      </div>
      <!-- 知屿官网：桌面端走系统浏览器打开，不在应用壳内打开官网页 -->
      <button class="set-row set-link" @click="openSite">
        <span class="set-row-txt"><span class="set-row-title">知屿官网</span></span>
        <span class="set-chev">›</span>
      </button>
      <router-link class="set-row set-link" to="/privacy">
        <span class="set-row-txt"><span class="set-row-title">隐私政策</span></span>
        <span class="set-chev">›</span>
      </router-link>
      <router-link class="set-row set-link" to="/terms">
        <span class="set-row-txt"><span class="set-row-title">用户协议</span></span>
        <span class="set-chev">›</span>
      </router-link>
    </section>

    <!-- 退出登录：吸底固定栏，滚到哪都能点，不再藏在某个分组中间 -->
    <div v-if="!section" class="set-logout-bar">
      <button class="set-btn logout-btn" @click="doLogout">退出登录</button>
    </div>

    <!-- 修改 ID：整页内表单，不弹窗 -->
    <section v-if="section === 'account' && idOpen" class="set-card">
      <h3 class="set-group">修改 ID</h3>
      <p class="modal-tip">ID 是你在知屿的唯一标识（@用户名），会显示在个人主页。每月仅可修改一次。</p>
      <div class="set-row"><label>新 ID</label><input v-model="idForm.username" class="set-input" placeholder="字母/数字/下划线，3-32 位" /></div>
      <div class="set-actions">
        <button class="set-btn ghost" @click="idOpen = false">取消</button>
        <button class="set-btn primary" @click="saveId">确认修改</button>
      </div>
    </section>
  </div>

  <!-- 查看大头像 -->
  <div v-if="viewAvatar && form.avatar" class="avatar-view" @click="viewAvatar = false">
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
import { applyTheme, themeState, THEMES, MALL_THEMES } from '@/design/theme.js'
import { PRIVACY_ROWS, filterSettingsEntries } from '@/utils/webSync4.js'
import { isNewer } from '@/buildInfo.js'
import { openExternal } from '@/utils/openExternal.js'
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
      form: { nickname: u.nickname || '', bio: u.bio || '', interests: u.interests || '', avatar: u.avatar || '' },
      email: { value: '', code: '' },
      sending: false,
      cropVisible: false,
      cropFile: null,
      viewAvatar: false,
      idOpen: false,
      idForm: { username: '' },
      pwd: { old: '', nw: '', confirm: '' },
      privacy: Object.fromEntries([...PRIVACY_ROWS.map(r => [r.key, u[r.key] !== 0]), ['dm_permission', u.dm_permission || 'all']]),
      setQuery: '',
      ownedThemeSkus: [],
      // 桌面版：开机自启动开关
      autoLaunch: false,
      isDesktop: false,
      // 关于：版本号取自 package.json，不硬编码
      version: pkg.version,
      checkingUpdate: false,
      // 最新版简介：读 /changelog.xml 第一项的标题 + 描述（一句话），读不到就只显示当前版本
      latestSummary: '',
    }
  },
  computed: {
    section() { return this.$route.params.section || '' },
    sectionTitle() {
      return { appearance: '外观', account: '账号与安全', privacy: '隐私', general: '通用', about: '关于' }[this.section] || '设置'
    },
    privacyRows() { return PRIVACY_ROWS },
    mallThemeOptions() {
      return MALL_THEMES.map(t => ({ ...t, owned: this.ownedThemeSkus.includes(t.sku) }))
    },
    settingGroups() {
      return [
        { name: '常用', entries: [
          { key: 'appearance', title: '外观', sub: '主题、商城主题', section: 'appearance' },
          { key: 'account', title: '账号与安全', sub: '资料、头像、邮箱、密码、ID', section: 'account' },
          { key: 'privacy', title: '隐私', sub: '主页、点赞收藏、私信权限', section: 'privacy' },
          ...(this.isDesktop ? [{ key: 'general', title: '通用', sub: '开机自启动', section: 'general' }] : []),
        ] },
        { name: '更多', entries: [
          { key: 'mcp', title: 'MCP管理', sub: '接入、权限、调用记录', path: '/zhiyu/mcp' },
          { key: 'tasks', title: '任务中心', sub: '导入、导出、AI 任务', path: '/zhiyu/tasks' },
          { key: 'drafts', title: '草稿箱', sub: '没写完的和修改稿', path: '/zhiyu/drafts' },
          { key: 'recycle', title: '回收站', sub: '删掉的笔记保留 30 天', path: '/zhiyu/recycle-bin' },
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
  async mounted() {
    // 注意：不能用 !!window.desktop 判桌面——Tauri 在安卓上也会注入 window.desktop，
    // 手机会被误判成桌面，通用（开机自启动）就显示出来了（yao 2026-11-30 反馈）。
    // 真桌面端 UA 含 Electron，安卓 UA 是 zhiyu/x.x.x，用 isDesktopApp() 区分。
    this.isDesktop = isDesktopApp()
    if (this.isDesktop && window.desktop?.getAutoLaunch) {
      try { this.autoLaunch = await window.desktop.getAutoLaunch() } catch (e) { /* 忽略 */ }
    }
    this.loadLatestSummary()
  },
  created() {
    this.auth = useAuthStore()
    // 拉最新账号信息 + 隐私值
    api.get('/auth/me').then((res) => {
      const u = res.data || {}
      this.currentEmail = u.email || ''
      for (const r of PRIVACY_ROWS) this.privacy[r.key] = u[r.key] !== 0
      this.privacy.dm_permission = u.dm_permission || 'all'
    }).catch(() => { /* 忽略 */ })
    api.get('/mall/my-items').then((res) => {
      this.ownedThemeSkus = (res.data.items || []).map(i => i.sku)
    }).catch(() => { /* 忽略 */ })
    if (this.auth.user) {
      api.get('/users/' + this.auth.user.id).then((res) => {
        this.account = res.data || {}
        this.form.nickname = this.account.nickname || ''
        this.form.bio = this.account.bio || ''
        this.form.interests = this.account.interests || ''
        this.form.avatar = this.account.avatar || ''
      }).catch(() => { /* 忽略 */ })
    }
  },
  methods: {
    pageBack() {
      if (this.section) { this.$router.push('/zhiyu/settings'); return }
      if (window.history.length > 1) this.$router.back()
      else this.$router.push('/')
    },
    goEntry(e) {
      if (e.path) this.$router.push(e.path)
      else this.$router.push('/zhiyu/settings/' + e.section)
    },
    setMallTheme(t) {
      if (!t.owned) { toast.warning('这个主题还没解锁，去商城看看'); this.$router.push('/zhiyu/mall'); return }
      applyTheme(t.id)
    },
    async saveDm() {
      try {
        await this.auth.updateProfile({ dm_permission: this.privacy.dm_permission })
        toast.success('私信权限已更新')
      } catch (e) { toast.error('保存失败') }
    },
    setTheme(id) {
      if (id !== themeState.id) applyTheme(id)
    },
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
              toast.success('已是最新版本')
            }
          } catch (e) {
            toast.error('检查更新失败，请稍后重试')
          } finally {
            clearTimeout(timer)
          }
          return
        }
        if (!window.desktop?.checkUpdate) return
        const d = await window.desktop.checkUpdate()
        // 桌面分支同一套逻辑：check_update 只取数不比对（Rust 侧不知道本机 build 号），
        // 这里用 isNewer 判——version 相同但 build.windows 更大也要提示有新版
        if (d && isNewer(d)) {
          // 清掉该版本的“已忽略”标记，让现有的 UpdateNotice 更新卡片能在下次检测时正常弹出
          try { localStorage.removeItem('kb-update-dismissed') } catch (e) {}
          toast.success('发现新版本 v' + d.version)
        } else {
          toast.success('已是最新版本')
        }
      } catch (e) { toast.error('检查更新失败，请稍后重试') }
      finally { this.checkingUpdate = false }
    },
    fmtSeconds(s) {
      s = Number(s) || 0
      if (s < 60) return s + ' 秒'
      if (s < 3600) return Math.floor(s / 60) + ' 分'
      return (s / 3600).toFixed(1) + ' 时'
    },
    // 加入时间只显年月（2026年8月）：窄屏上 2026-08-08 会被折成两行，很掉价；完整日期放 title 里
    fmtJoinDate(s) {
      const d = String(s || '').slice(0, 10)
      if (!d) return ''
      const [y, m] = d.split('-')
      return y && m ? `${Number(y)}年${Number(m)}月` : d
    },
    async onAvatar(e) {
      const file = e.target.files && e.target.files[0]
      if (!file) return
      this.cropFile = file
      this.cropVisible = true
      e.target.value = ''
    },
    async onCropDone(file) {
      this.cropVisible = false
      try {
        const res = await this.auth.uploadAvatar(file)
        this.form.avatar = res.avatar
        this.account.avatar = res.avatar
        toast.success('头像已更换')
      } catch (err) { toast.error('头像上传失败') }
    },
    async saveProfile() {
      try {
        await this.auth.updateProfile({ nickname: this.form.nickname, bio: this.form.bio, interests: this.form.interests, avatar: this.form.avatar })
        this.account.nickname = this.form.nickname
        toast.success('资料已保存')
      } catch (e) { toast.error('保存失败') }
    },
    async sendEmailCode() {
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(this.email.value)) { toast.warning('邮箱格式不正确'); return }
      this.sending = true
      try {
        const r = await api.post('/auth/send-code', { email: this.email.value })
        // dev_code 只在开发构建里生效：生产构建会被 tree-shake 掉（与 Login.vue 同款防护，P0-5 补漏）
        if (import.meta.env.DEV && r.data.dev_code) { this.email.code = r.data.dev_code; toast.success('开发模式：验证码已自动填入') }
        else toast.success('验证码已发送到邮箱')
      } catch (e) { toast.error(e.response?.data?.error || '发送失败') }
      this.sending = false
    },
    async saveEmail() {
      if (!this.email.value || !this.email.code) { toast.warning('请填写邮箱和验证码'); return }
      try {
        const r = await api.post('/auth/update-email', { email: this.email.value, code: this.email.code })
        this.currentEmail = r.data.email
        api.get('/mall/my-items').then((res) => {
      this.ownedThemeSkus = (res.data.items || []).map(i => i.sku)
    }).catch(() => { /* 忽略 */ })
    if (this.auth.user) {
          this.auth.user.email = r.data.email
          localStorage.setItem('kb_user', JSON.stringify(this.auth.user))
        }
        this.email = { value: '', code: '' }
        toast.success('邮箱已绑定')
      } catch (e) { toast.error(e.response?.data?.error || '绑定失败') }
    },
    openIdModal() { this.idForm.username = this.account.username || ''; this.idOpen = true },
    async saveId() {
      const v = this.idForm.username.trim()
      if (!v) { toast.warning('请输入新 ID'); return }
      try {
        const r = await api.post('/auth/update-username', { username: v })
        this.account.username = r.data.username
        api.get('/mall/my-items').then((res) => {
      this.ownedThemeSkus = (res.data.items || []).map(i => i.sku)
    }).catch(() => { /* 忽略 */ })
    if (this.auth.user) {
          this.auth.user.username = r.data.username
          localStorage.setItem('kb_user', JSON.stringify(this.auth.user))
        }
        this.idOpen = false
        toast.success('ID 已修改，下次修改需等 30 天')
      } catch (e) { toast.error(e.response?.data?.error || '修改失败') }
    },
    async togglePriv(key) {
      this.privacy[key] = !this.privacy[key]
      try {
        await this.auth.updateProfile({ [key]: this.privacy[key] ? 1 : 0 })
        toast.success('隐私设置已更新')
      } catch (e) {
        this.privacy[key] = !this.privacy[key]
        toast.error('保存失败')
      }
    },
    async savePwd() {
      if (this.pwd.nw.length < 6) { toast.warning('新密码至少 6 位'); return }
      if (this.pwd.nw !== this.pwd.confirm) { toast.warning('两次输入的新密码不一致'); return }
      // 未设置过密码（邮箱验证码注册）可留空旧密码直接设置；已设置密码则后端校验旧密码
      try {
        await api.post('/auth/change-password', { old_password: this.pwd.old, new_password: this.pwd.nw })
        toast.success('密码已修改')
        this.pwd = { old: '', nw: '', confirm: '' }
      } catch (e) { toast.error(e.response?.data?.error || '修改失败') }
    },
    async doLogout() {
      await this.auth.logout()
      this.$router.push('/login')
    },
    async toggleAutoLaunch() {
      if (!window.desktop?.setAutoLaunch) return
      const next = !this.autoLaunch
      try {
        await window.desktop.setAutoLaunch(next)
        this.autoLaunch = next
        toast.success(next ? '已开启开机自启动' : '已关闭开机自启动')
      } catch (e) { toast.error('操作失败') }
    },
  },
}
</script>

<style scoped>
.settings-page { max-width: var(--content-narrow); margin: 0 auto; padding: var(--page-pad-top) 20px 60px; }
.set-head { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--sp-4); margin-bottom: 20px; }
.set-title {
  font-family: var(--font-display);
  font-size: var(--title-lg); font-weight: 700; margin: 0 0 var(--sp-1); color: var(--text1);
}
.set-sub { font-size: var(--fs-md); color: var(--text2); margin: 0; }
.page-back {
  background: var(--btn-bg); border: 1px solid var(--border); border-radius: 999px;
  color: var(--text1); font-size: 13.5px; font-weight: 600; font-family: inherit;
  padding: 8px 16px; line-height: 1.4; flex-shrink: 0; min-height: 40px;
  cursor: pointer; transition: color .15s, border-color .15s;
}
.page-back:hover { color: var(--brand-1); }
/* 设置分区不再用白卡片：直接铺在暖纸底上，分区间只留一条细分隔线
   （白卡片在暖纸底上太突兀，和每日简报的平铺分区一个做法） */
.set-card {
  position: relative;
  background: transparent; border: none;
  border-radius: 0; padding: 20px var(--sp-6) var(--sp-2); margin-bottom: 6px;
  box-shadow: none;
}
.set-card + .set-card { border-top: 1px solid var(--border); }
.set-group {
  margin: 0 0 6px; font-family: var(--font-display);
  font-size: var(--fs-lg); font-weight: 700; color: var(--text1);
  display: flex; align-items: center; gap: var(--sp-2);
}
.set-group .app-ic { color: var(--brand-1); }
.set-divider { height: 1px; background: var(--border); margin: 18px 0; }
.acct-top { display: flex; align-items: center; gap: var(--sp-4); margin: var(--sp-3) 0 var(--sp-4); }
.set-avatar {
  width: 56px; height: 56px; border-radius: 50%; overflow: hidden;
  background: var(--brand-1);
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: 22px; font-weight: 700; flex-shrink: 0;
}
.set-avatar.big { width: 68px; height: 68px; font-size: 28px; }
.set-avatar img { width: 100%; height: 100%; object-fit: cover; }
.set-avatar.clickable { cursor: zoom-in; }
.avatar-view { position: fixed; inset: 0; z-index: 300; background: rgba(0,0,0,.6); display: flex; align-items: center; justify-content: center; cursor: zoom-out; }
.avatar-view img { width: 220px; height: 220px; border-radius: 50%; object-fit: cover; border: 3px solid #fff; box-shadow: 0 8px 40px rgba(0,0,0,.5); }
.acct-info { min-width: 0; }
.acct-name { font-size: 17px; font-weight: 800; color: var(--text1); display: flex; align-items: center; gap: var(--sp-2); }
.role-badge {
  font-size: 10.5px; font-weight: 700; padding: 2px var(--sp-2); border-radius: 999px;
  color: var(--text2); background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  border: 1px solid var(--border); white-space: nowrap;
}
.role-badge.admin { color: #fff; background: var(--brand-1); border-color: transparent; }
.acct-username { font-size: var(--fs-md); color: var(--text2); margin-top: 2px; display: flex; align-items: center; gap: 6px; }
.id-edit {
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: var(--fs-xs); height: 22px; padding: 0 var(--sp-2);
  border-radius: 6px; cursor: pointer; display: inline-flex;
  align-items: center; justify-content: center; transition: all .15s;
}
.id-edit:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.acct-email { font-size: 12.5px; color: var(--text2); margin-top: var(--sp-1); }
.acct-stats { display: flex; gap: 10px; }
.acct-stats .stat {
  flex: 1; min-width: 0; text-align: center; padding: 10px 6px;
  background: var(--btn-bg); border: 1px solid var(--border);
  border-radius: var(--r-md);
}
/* 数值永不换行成两排：窄屏上宁可字小一点，也不能把日期折成两行 */
.acct-stats .stat b { display: block; font-size: 14px; color: var(--text1); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.acct-stats .stat span { font-size: var(--fs-xs); color: var(--text2); }
.avatar-row { display: flex; align-items: center; gap: var(--sp-4); padding: var(--sp-3) 0 var(--sp-1); }
/* 行高统一 52px：border-box 下 min-height 就是整行高，内容高的行（多行输入）自然长高 */
.set-row { display: flex; align-items: center; gap: var(--sp-3); padding: var(--sp-3) 0; border-bottom: 1px solid var(--border); box-sizing: border-box; min-height: 52px; }
.set-row:last-child { border-bottom: none; }
.set-row label { width: 86px; flex-shrink: 0; font-size: 13.5px; color: var(--text2); }
.set-row-txt { flex: 1; min-width: 0; }
.set-row-title { font-size: 13.5px; color: var(--text1); }
.set-row-sub { font-size: var(--fs-sm); color: var(--text2); margin-top: 2px; }
.set-static { font-size: 13.5px; color: var(--text1); }
.set-static.dim { color: var(--text2); }
.set-input {
  flex: 1; padding: 9px var(--sp-3); border-radius: 10px;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text1); font-size: 13.5px; font-family: inherit;
  resize: vertical; min-width: 0;
}
.set-input:focus { outline: none; border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.set-hint { font-size: 11.5px; color: var(--text2); }
.set-actions { display: flex; justify-content: flex-end; padding-top: 14px; }
.set-btn {
  padding: 9px 20px; border-radius: 999px; cursor: pointer;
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
.theme-pick { display: flex; gap: 18px; flex-shrink: 0; }
.theme-opt {
  display: flex; flex-direction: column; align-items: center; gap: 6px;
  background: none; border: none; padding: 2px; cursor: pointer;
}
.theme-dot {
  width: 34px; height: 34px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  border: 1px solid var(--border);
  color: #fff; font-size: var(--fs-base); font-weight: 700;
  box-shadow: inset 0 0 0 2px rgba(255,255,255,.35);
}
.dot-paper { background: #f5efe2; color: var(--brand-1); box-shadow: inset 0 0 0 2px rgba(154,106,53,.25); }
.dot-sky { background: #e8f1f8; }
.dot-black { background: #0a0a0b; }
.dot-inkwhite { background: #ffffff; color: #26292e; box-shadow: inset 0 0 0 2px rgba(38,41,46,.25); }
.theme-opt.on .theme-dot { box-shadow: 0 0 0 2px var(--card-bg), 0 0 0 4px var(--brand-1); }
.theme-label { font-size: var(--fs-sm); color: var(--text2); }
.theme-opt.on .theme-label { color: var(--text1); font-weight: 700; }
/* 退出登录吸底栏：sticky 贴视口底部，滚到哪都看得见、点得到；
   去卡片：直接铺暖纸底，只留按钮自己的一圈边框（双边框修复） */
/* 退出登录在设置主页底部（App 定案）：静态排在入口列表之后，不吸底盖住回收站/关于 */
.set-logout-bar {
  background: transparent; border: none;
  border-radius: 0; padding: var(--sp-3) 0 0; margin-top: var(--sp-2);
  box-shadow: none;
}
.logout-btn { width: 100%; padding: 11px 20px; font-size: 14.5px; background: transparent; color: var(--brand-1); border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent); }
.logout-btn:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.set-link { width: 100%; cursor: pointer; text-decoration: none; color: inherit; font-family: inherit; background: none; border: none; padding: 0; text-align: left; }
.set-link:hover .set-row-title { color: var(--brand-1); }
.set-chev { font-size: var(--fs-lg); color: var(--text2); flex-shrink: 0; }
.modal-mask { position: fixed; inset: 0; background: rgba(0,0,0,.45); backdrop-filter: blur(4px); z-index: 200; display: flex; align-items: center; justify-content: center; }
/* 弹窗按应用的设计语言走：暖纸底 + 顶部铜棕细线 + 衬线标题，别像浏览器系统弹窗 */
.modal {
  width: 440px; max-width: 92vw; background: var(--bg-soft);
  border: 1px solid var(--border); border-top: 3px solid var(--brand-1);
  border-radius: 18px; padding: 26px 26px 22px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, .28);
}
.modal h3 { margin: 0 0 10px; font-family: var(--font-display); font-size: var(--title-sm); font-weight: 700; color: var(--text1); letter-spacing: .02em; }
.modal-tip { font-size: 12.5px; color: var(--text2); margin: 0 0 var(--sp-4); line-height: 1.7; }
.modal-row { display: flex; align-items: center; gap: var(--sp-3); margin-bottom: 14px; }
.modal-row label { width: 60px; flex-shrink: 0; font-size: 13.5px; color: var(--text2); }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 18px; }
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
  .settings-page { padding-bottom: calc(54px + env(safe-area-inset-bottom, 0px) + 40px); }
}

/* 设置主页入口 */
.set-search { margin-bottom: 14px; }
.set-search-input { width: 100%; box-sizing: border-box; padding: 11px 16px; border-radius: 999px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 14px; outline: none; font-family: inherit; }
.set-search-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.set-home-group { margin-bottom: 18px; }
.set-group-name { font-size: 12.5px; font-weight: 700; color: var(--text2); letter-spacing: .06em; margin: 18px 0 4px; }
.priv-row .set-row-title, .priv-row .set-row-sub { display: block; }
.set-entry { display: flex; align-items: center; gap: var(--sp-3); width: 100%; box-sizing: border-box; padding: 14px 6px; background: none; border: none; border-bottom: 1px solid var(--border); cursor: pointer; text-align: left; font-family: inherit; }
.set-entry:hover .set-row-title { color: var(--brand-1); }
.set-entry .set-row-title, .set-entry .set-row-sub { display: block; }
.set-empty { text-align: center; color: var(--text2); padding: 40px 0; }
.dm-select { max-width: 220px; }
.dot-forest { background: #1d2f23; }
.dot-sunset { background: #f0c493; color: #7c4d1d; }
.dot-deepsea { background: #142a45; }
.theme-opt.locked .theme-dot { opacity: .55; }
.theme-opt.locked .theme-check { font-size: 11px; }
</style>

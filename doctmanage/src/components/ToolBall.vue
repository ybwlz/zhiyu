<!-- 全局浮层：领养了宠物就是它自己（六只形态+呼吸眨眼小动作），
     没领养是 AI 助手入口（小屿吉祥物，不冒充宠物）。
     宠物手势与 App 一致：单击只拖动（不打扰它）、长按开五项菜单
     （喂食/专注/睡眠/聊天/主页）、双击摸它（蹦+爱心+台词）。
     未领养时单击打招呼、双击开 AI 面板。60 秒无操作打瞌睡。
     拖到角落吸附收起成小圆点；位置持久化并钳回视口，拖到哪各页都在哪。
     气泡/菜单贴宠物同容器，宠物藏起（面板打开/收起）时它们同藏。 -->
<template>
  <div
    ref="ballEl"
    class="tball"
    :class="{ placed: !!ballPos, 'is-hidden': panelOpen, minimized, sleeping, dragging: !!drag }"
    :style="ballStyle"
    tabindex="0" role="button" :aria-label="petSpecies ? $t('{name}，长按打开菜单，双击摸它，拖动换位置', { name: displayPetName || $t('宠物') }) : $t('打开 AI 助手')"
    @keydown.enter.prevent="onEnter"
    @keydown.esc="closeMenu"
    @pointerdown="onDown"
    @pointermove="onMove"
    @pointerup="onUp"
    @pointercancel="onCancel"
    @dblclick="onDblClick"
  >
    <div class="tball-inner" :class="{ petting, 'has-pet': !!petSpecies }">
      <!-- 领养了宠物：浮层就是自己的那只（六只形态，气泡贴着它同容器）；
           没领养/未登录：这是 AI 助手入口，不冒充宠物 -->
      <span v-if="petSpecies" class="tball-pet"><PetFigure :species="petSpecies" :state="(sleeping || forcedSleep) && !minimized ? 'sleep' : 'idle'" :label="displayPetName || $t('宠物')" :tempo="petTempo(petSpecies, petPreset)" /></span>
      <AiAvatar v-else :sleeping="sleeping && !minimized" />
    </div>
    <!-- 打瞌睡：飘 Zzz -->
    <div v-if="(sleeping || forcedSleep) && !minimized" class="tball-zzz" aria-hidden="true"><span>Z</span><span>z</span><span>z</span></div>
    <!-- 摸头冒出的小爱心（SVG 画，不是 emoji） -->
    <div class="tball-hearts" aria-hidden="true">
      <span
        v-for="h in hearts"
        :key="h.id"
        class="tball-heart"
        :style="{ left: h.x + 'px', top: h.y + 'px', width: h.s + 'px', height: h.s + 'px' }"
      >
        <svg viewBox="0 0 24 24"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z" fill="#c96f4a" /></svg>
      </span>
    </div>
    <!-- 摸头气泡：打招呼 / 今日提醒 + 打开 AI 助手；几秒后自动消失，不挡操作 -->
    <div v-if="bubble && !minimized" class="tball-bubble" :class="bubbleClass" @pointerdown.stop>
      <span class="tball-bubble-text">{{ bubble.text }}</span>
      <button v-if="bubble.showGo" class="tball-bubble-go" type="button" @click.stop="openAI">{{ $t('打开 AI 助手') }}</button>
      <button class="tball-bubble-x" type="button" :aria-label="$t('关闭')" @click.stop="bubble = null">✕</button>
    </div>
    <!-- 长按菜单五项（与 App 一致）：喂食/专注/睡眠/聊天/主页，小一号贴宠物 -->
    <div v-if="menuOpen && !minimized" class="tball-menu" :class="menuClass" role="menu" :aria-label="$t('{name}菜单', { name: displayPetName || $t('宠物') })" @pointerdown.stop>
      <button type="button" role="menuitem" :disabled="menuBusy || petCheckedIn" @click.stop="menuFeed">{{ petCheckedIn ? $t('已喂食') : $t('喂食') }}</button>
      <button type="button" role="menuitem" :disabled="menuBusy" @click.stop="menuFocus">{{ $t('专注') }}</button>
      <button type="button" role="menuitem" :disabled="menuBusy" @click.stop="menuSleep">{{ $t('睡眠') }}</button>
      <button type="button" role="menuitem" :disabled="menuBusy" @click.stop="menuChat">{{ $t('聊天') }}</button>
      <button type="button" role="menuitem" :disabled="menuBusy" @click.stop="menuHome">{{ $t('主页') }}</button>
      <p v-if="menuError" class="tball-menu-err" role="alert">{{ menuError }}</p>
    </div>
  </div>
</template>

<script>
import AiAvatar from './AiAvatar.vue'
import PetFigure from './PetFigure.vue'
import api from '@/utils/api.js'
import { checkinMsg, interactMsg, petTempo, patLine, bubblePlacement } from '@/utils/webPet.js'
import { netErrorText, isUncertainResult } from '@/utils/netState.js'
import { t, localized } from '@/i18n/index.js'

const STORE_KEY = 'zhiyu_toolball_v1'
const IDLE_MS = 60000        // 闲 60 秒无操作 → 打瞌睡
const DOT = 16               // 收起后的小圆点直径
const SNAP_BOX = 72          // 拖到离角落这么近就吸附收起
const WAKE_DIST = 150        // 鼠标离球这么近就醒
const LONG_PRESS_MS = 450    // 长按开菜单（与 App 一致）

export default {
  name: 'ToolBall',
  components: { AiAvatar, PetFigure },
  data() {
    return {
      ballPos: null,        // 拖拽后的位置（null = CSS 默认右下角）
      drag: null,
      panelOpen: false,     // 面板打开时把球藏起来（停靠面板占满右沿，球会盖住输入框）
      sleeping: false,      // 打瞌睡中
      petting: false,       // 摸头蹦一下的动画进行中
      hearts: [],           // 飘着的小爱心
      heartSeq: 0,
      bubble: null,         // 摸头气泡 { text }
      minimized: false,     // 已收起成角落小圆点
      corner: 'br',         // 收起在哪个角落：tl / tr / bl / br
      idleTimer: null,
      bubbleTimer: null,
      reviewCache: null,    // { data, ts }：简报提醒缓存 5 分钟
      petSpecies: '',       // 已领养宠物的种类（空=未领养，浮层是 AI 入口）
      petName: '',
      petNameEn: '',
      petPreset: '',        // 性格预设（决定动画节奏）
      petCheckedIn: false,  // 今天已喂食（菜单明说，不黑底黑字）
      menuOpen: false,      // 长按五项菜单
      menuBusy: false,      // 菜单动作防连点
      menuError: '',        // 菜单动作失败明说（不假成功）
      forcedSleep: false,   // 菜单哄睡后睡着，直到下次操作
      patCount: 0,          // 连摸计数（台词升级制止）
      lastPatAt: 0,
      patBusy: false,       // 摸它接口防连点
      longTimer: null,
    }
  },
  mounted() {
    window.addEventListener('zhiyu:ai-panel-state', this.onPanelState)
    window.addEventListener('pointerdown', this.onActivity)
    window.addEventListener('keydown', this.onActivity)
    window.addEventListener('wheel', this.onActivity, { passive: true })
    window.addEventListener('mousemove', this.onMouseMove)
    window.addEventListener('resize', this.onResize)
    window.addEventListener('zhiyu:pet-changed', this.loadPet)
    window.addEventListener('zhiyu:auth-changed', this.loadPet)
    window.addEventListener('zhiyu:pet-sleep', this.onPetSleep)
    document.addEventListener('pointerdown', this.onDocDown)
    this.restorePos()
    this.resetIdle()
    this.loadPet()
  },
  beforeUnmount() {
    window.removeEventListener('zhiyu:ai-panel-state', this.onPanelState)
    window.removeEventListener('pointerdown', this.onActivity)
    window.removeEventListener('keydown', this.onActivity)
    window.removeEventListener('wheel', this.onActivity)
    window.removeEventListener('mousemove', this.onMouseMove)
    window.removeEventListener('resize', this.onResize)
    window.removeEventListener('zhiyu:pet-changed', this.loadPet)
    window.removeEventListener('zhiyu:auth-changed', this.loadPet)
    window.removeEventListener('zhiyu:pet-sleep', this.onPetSleep)
    document.removeEventListener('pointerdown', this.onDocDown)
    if (this.longTimer) clearTimeout(this.longTimer)
    if (this.idleTimer) clearTimeout(this.idleTimer)
    if (this.bubbleTimer) clearTimeout(this.bubbleTimer)
  },
  computed: {
    // 默认名英文模式走服务端 name_en，改过名回退原文（用户内容不译）
    displayPetName() { return localized(this.petName, this.petNameEn) },
    ballStyle() {
      return this.ballPos ? { left: this.ballPos.x + 'px', top: this.ballPos.y + 'px' } : null
    },
    // 气泡贴哪边：球在右半边就向左贴着球，球贴顶就把气泡放球下面
    bubbleClass() {
      if (!this.ballPos) return 'at-right' // 默认在右下角：居中气泡 210px 会冲出右缘，贴右
      return bubblePlacement(this.ballPos.x, this.ballPos.y, window.innerWidth, window.innerHeight, 210, 170, this.ballSize())
    },
    // 长按菜单五项比气泡高一截：球偏上时放下面，喂食那项不冲出顶边
    menuClass() {
      if (!this.ballPos) return 'at-right'
      return bubblePlacement(this.ballPos.x, this.ballPos.y, window.innerWidth, window.innerHeight, 130, 230, this.ballSize())
    },
  },
  methods: {
    // 宠物页哄睡：全局这只也跟着睡（与长按菜单哄睡同一状态）
    onPetSleep() { if (this.petSpecies) { this.forcedSleep = true; this.menuOpen = false } },
    onPanelState(e) {
      this.panelOpen = !!(e.detail && e.detail.open)
      if (this.panelOpen) { this.bubble = null; this.menuOpen = false; this.hearts = [] }
    },
    // 读真实宠物：领养了浮层换成它自己的形态；失败/未登录保持 AI 入口，不装宠物
    async loadPet() {
      if (!localStorage.getItem('kb_token')) { this.petSpecies = ''; this.petName = ''; this.petNameEn = ''; this.menuOpen = false; this.bubble = null; return }
      const tokenAtStart = localStorage.getItem('kb_token')
      try {
        const r = await api.get('/pet')
        // 请求途中登出/换了账号：旧账号的宠物不许挂到新会话上
        if (localStorage.getItem('kb_token') !== tokenAtStart) { this.loadPet(); return }
        const pet = r.data && r.data.pet
        if (pet && pet.adopted && pet.species) {
          this.petSpecies = pet.species; this.petName = pet.name || ''; this.petNameEn = pet.name_en || ''
          this.petPreset = (pet.personality && pet.personality.preset) || ''
          this.petCheckedIn = !!pet.checked_in_today
        } else { this.petSpecies = ''; this.menuOpen = false }
      } catch (e) { /* 未登录或加载失败：保持 AI 入口 */ }
    },
    // 完整球直径（≤900px 窄屏 46px，桌面 52px）；收起是 16px 小圆点
    ballSize() {
      return this.minimized ? DOT : (window.innerWidth <= 900 ? 46 : 52)
    },
    // 某个角落的落点（收起用 12px 小边距贴角，完整球用 20px；窄屏底角留 70px 避开底部导航栏，顶角留 48px 避开标题栏）
    cornerPos(corner, minimized) {
      const size = minimized ? DOT : (window.innerWidth <= 900 ? 46 : 52)
      const ix = 12
      const topY = 48
      const botY = window.innerWidth <= 900 ? 70 : 20
      const x = corner.endsWith('l') ? ix : window.innerWidth - size - ix
      const y = corner.startsWith('t') ? topY : window.innerHeight - size - botY
      return { x, y }
    },
    savePos() {
      if (!this.ballPos) return
      try {
        localStorage.setItem(STORE_KEY, JSON.stringify({ x: this.ballPos.x, y: this.ballPos.y, minimized: this.minimized, corner: this.corner }))
      } catch (e) { /* 忽略 */ }
    },
    // 钳回视口：存的位置在小窗口/换屏后不能把宠物丢到屏幕外
    clampPos(pos) {
      const size = this.ballSize()
      return {
        x: Math.max(8, Math.min(pos.x, window.innerWidth - size - 8)),
        y: Math.max(8, Math.min(pos.y, window.innerHeight - size - 8)),
      }
    },
    restorePos() {
      let stored = null
      try { stored = JSON.parse(localStorage.getItem(STORE_KEY) || 'null') } catch (e) {}
      if (!stored || typeof stored.x !== 'number' || typeof stored.y !== 'number') return
      this.corner = ['tl', 'tr', 'bl', 'br'].includes(stored.corner) ? stored.corner : 'br'
      this.minimized = !!stored.minimized
      // 收起态按角落重算（视口可能变了），完整球直接用存的位置
      this.ballPos = this.minimized ? this.cornerPos(this.corner, true) : this.clampPos({ x: stored.x, y: stored.y })
    },
    onResize() {
      // 视口变了：收起的小圆点跟回自己的角落，完整球钳回视口内
      if (this.minimized && this.corner) this.ballPos = this.cornerPos(this.corner, true)
      else if (this.ballPos) this.ballPos = this.clampPos(this.ballPos)
    },
    // ── 闲置 / 打瞌睡 ──
    resetIdle() {
      this.sleeping = false
      if (this.idleTimer) clearTimeout(this.idleTimer)
      this.idleTimer = setTimeout(() => { if (!this.minimized) this.sleeping = true }, IDLE_MS)
    },
    onActivity(e) {
      // Esc 关长按菜单：鼠标长按后焦点不在浮层上，也要关得掉
      if (e && e.key === 'Escape' && this.menuOpen) { this.menuOpen = false; return }
      this.forcedSleep = false; this.resetIdle()
    },
    onMouseMove(e) {
      // 睡着时鼠标靠近就醒
      if (!this.sleeping || this.minimized || !this.$refs.ballEl) return
      const r = this.$refs.ballEl.getBoundingClientRect()
      const cx = r.left + r.width / 2
      const cy = r.top + r.height / 2
      if (Math.hypot(e.clientX - cx, e.clientY - cy) < WAKE_DIST) this.resetIdle()
    },
    // ── 拖动 / 点击 / 收起 ──
    onDown(e) {
      if (e.currentTarget.setPointerCapture) e.currentTarget.setPointerCapture(e.pointerId)
      let rect = e.currentTarget.getBoundingClientRect()
      const wasMin = this.minimized
      if (wasMin) {
        // 抓起小圆点：先弹回完整球（就地按角落放回），再开始拖动
        const pos = this.cornerPos(this.corner, false)
        this.minimized = false
        this.ballPos = pos
        const size = this.ballSize()
        rect = { left: pos.x, top: pos.y, width: size, height: size }
        this.savePos()
      } else if (!this.ballPos) {
        this.ballPos = { x: rect.left, y: rect.top }
      }
      this.drag = { dx: e.clientX - rect.left, dy: e.clientY - rect.top, moved: false, sx: e.clientX, sy: e.clientY, wasMin, longFired: false }
      if (this.petSpecies && !wasMin) {
        if (this.longTimer) clearTimeout(this.longTimer)
        this.longTimer = setTimeout(() => {
          if (this.drag && !this.drag.moved) {
            this.drag.longFired = true
            this.bubble = null; this.menuError = ''; this.menuOpen = true
            this.loadPet() // 开菜单先对账已喂食状态
          }
        }, LONG_PRESS_MS)
      }
    },
    onMove(e) {
      if (!this.drag) return
      if (this.drag.longFired) return // 长按已开菜单：不移动宠物
      if (Math.abs(e.clientX - this.drag.sx) > 4 || Math.abs(e.clientY - this.drag.sy) > 4) {
        if (!this.drag.moved) { this.drag.moved = true; this.menuOpen = false; this.bubble = null }
        if (this.longTimer) { clearTimeout(this.longTimer); this.longTimer = null }
      }
      if (!this.drag.moved) return // 单击微抖不漂移位置
      const size = this.ballSize()
      const x = Math.max(8, Math.min(e.clientX - this.drag.dx, window.innerWidth - size - 8))
      const y = Math.max(8, Math.min(e.clientY - this.drag.dy, window.innerHeight - size - 8))
      this.ballPos = { x, y }
    },
    onCancel() {
      if (this.longTimer) { clearTimeout(this.longTimer); this.longTimer = null }
      this.drag = null
    },
    onUp(e) {
      if (!this.drag) return
      const wasClick = !this.drag.moved
      const wasMin = this.drag.wasMin
      const longFired = this.drag.longFired
      if (this.longTimer) { clearTimeout(this.longTimer); this.longTimer = null }
      this.drag = null
      if (e.currentTarget.releasePointerCapture) {
        try { e.currentTarget.releasePointerCapture(e.pointerId) } catch (err) { /* 忽略 */ }
      }
      // 长按已开菜单：松手不关菜单、不拖动吸附
      if (longFired) return
      if (wasClick) {
        if (wasMin) return
        // 宠物模式单击只拖动、不打扰它（摸它走双击，菜单走长按）；
        // 未领养的 AI 入口单击打招呼
        if (!this.petSpecies) this.pet()
        return
      }
      // 拖动结束：贴近角落 → 吸附收起成小圆点，否则只记位置
      const c = this.nearestCorner()
      if (c) {
        this.corner = c
        this.minimized = true
        this.sleeping = false
        this.bubble = null; this.menuOpen = false
        this.ballPos = this.cornerPos(c, true)
      }
      this.savePos()
    },
    nearestCorner() {
      if (!this.ballPos) return null
      const size = this.ballSize()
      const cx = this.ballPos.x + size / 2
      const cy = this.ballPos.y + size / 2
      const W = window.innerWidth
      const H = window.innerHeight
      if (cx < SNAP_BOX && cy < SNAP_BOX) return 'tl'
      if (W - cx < SNAP_BOX && cy < SNAP_BOX) return 'tr'
      if (cx < SNAP_BOX && H - cy < SNAP_BOX) return 'bl'
      if (W - cx < SNAP_BOX && H - cy < SNAP_BOX) return 'br'
      return null
    },
    // ── 摸头 ──
    async pet() {
      this.resetIdle() // 醒来
      // 开心地蹦一下
      this.petting = true
      setTimeout(() => { this.petting = false }, 600)
      // 冒一两个小爱心
      const mk = (dx) => ({ id: ++this.heartSeq, x: 26 + dx * 13 + (Math.random() * 8 - 4), y: 2, s: 13 + Math.random() * 5 })
      const h1 = mk(-1)
      const h2 = mk(1)
      this.hearts.push(h1, h2)
      setTimeout(() => { this.hearts = this.hearts.filter((h) => h.id !== h1.id && h.id !== h2.id) }, 1500)
      // 气泡：真实提醒优先，没有就打招呼
      const text = await this.reminderText()
      this.showBubble(text, true)
    },
    // 今日提醒：简报数据（今日待复习 / 今日已读 / 连续天数），5 分钟缓存一次
    async reminderText() {
      const now = Date.now()
      if (!this.reviewCache || now - this.reviewCache.ts > 5 * 60 * 1000) {
        try {
          const r = await api.get('/review/stats')
          this.reviewCache = { data: r.data || {}, ts: now }
        } catch (e) { this.reviewCache = { data: null, ts: now } }
      }
      const s = this.reviewCache.data
      if (s && typeof s.due === 'number') {
        if (s.due > 0) return s.streak > 0
          ? t('今天还有 {n} 篇待复习，已经连续学了 {d} 天', { n: s.due, d: s.streak })
          : t('今天还有 {n} 篇待复习', { n: s.due })
        if (s.done_today > 0) return t('今天已读 {n} 篇，复习都完成啦', { n: s.done_today })
        return t('今天的复习都完成啦，逛逛广场吧')
      }
      const greetings = ['你好呀，今天也要加油哦', '摸摸头，今天过得怎么样？', '小屿在呢，有什么想聊的吗？', '累了就歇一会儿，喝口水吧']
      return t(greetings[Math.floor(Math.random() * greetings.length)])
    },
    onDblClick() {
      if (this.minimized) return
      if (this.petSpecies) this.patPet()
      else this.openAI()
    },
    onEnter() {
      if (this.petSpecies && !this.minimized) { this.menuError = ''; this.menuOpen = !this.menuOpen; if (this.menuOpen) this.loadPet() }
      else this.openAI()
    },
    closeMenu() { this.menuOpen = false },
    onDocDown(e) {
      if (this.menuOpen && this.$refs.ballEl && !this.$refs.ballEl.contains(e.target)) this.menuOpen = false
    },
    petTempo,
    showBubble(text, showGo) {
      this.bubble = { text, showGo: !!showGo }
      if (this.bubbleTimer) clearTimeout(this.bubbleTimer)
      this.bubbleTimer = setTimeout(() => { this.bubble = null }, 5000)
    },
    // 双击摸它：蹦+爱心+台词（连摸升级制止），亲密度走真接口、失败明说
    async patPet() {
      this.forcedSleep = false
      this.resetIdle()
      this.menuOpen = false
      this.petting = true
      setTimeout(() => { this.petting = false }, 600)
      const mk = (dx) => ({ id: ++this.heartSeq, x: 26 + dx * 13 + (Math.random() * 8 - 4), y: 2, s: 13 + Math.random() * 5 })
      const h1 = mk(-1); const h2 = mk(1)
      this.hearts.push(h1, h2)
      setTimeout(() => { this.hearts = this.hearts.filter((h) => h.id !== h1.id && h.id !== h2.id) }, 1500)
      if (Date.now() - this.lastPatAt > 10000) this.patCount = 0
      this.lastPatAt = Date.now()
      this.patCount += 1
      this.showBubble(patLine(this.patCount), false)
      if (this.patBusy) return
      this.patBusy = true
      try {
        const r = await api.post('/pet/interact', { kind: 'tap' })
        if (r.data && r.data.pet) this.petCheckedIn = !!r.data.pet.checked_in_today
        if (r.data && !(r.data.fed > 0)) this.showBubble(t('{line}（这一小时亲密度涨过啦）', { line: patLine(this.patCount) }), false)
      } catch (e) {
        this.showBubble(isUncertainResult(e) ? t('刚才那下没确认成，可能已经摸到了') : t('刚才没摸成，{err}', { err: netErrorText(e, t('网络好像断了')) }), false)
      } finally { this.patBusy = false }
    },
    // 菜单动作统一：防连点、失败留在菜单里明说、不假成功
    async menuAct(fn, onOk) {
      if (this.menuBusy) return
      this.menuBusy = true; this.menuError = ''
      try {
        const r = await fn()
        if (r.data && r.data.pet) this.petCheckedIn = !!r.data.pet.checked_in_today
        this.menuOpen = false
        if (onOk) onOk(r.data || {})
      } catch (e) {
        this.menuError = isUncertainResult(e) ? t('结果没确认成，可能已经生效了，关掉菜单再长按看看') : netErrorText(e, t('操作失败，再试一次'))
        this.loadPet()
      } finally { this.menuBusy = false }
    },
    menuFeed() {
      if (this.petCheckedIn) return
      this.menuAct(() => api.post('/pet/checkin'), (d) => { this.petCheckedIn = true; this.showBubble(checkinMsg(d.fed), false) })
    },
    menuFocus() {
      this.menuAct(() => api.post('/pet/interact', { kind: 'focus' }), () => { if (this.$router) this.$router.push('/zhiyu/focus') })
    },
    menuSleep() {
      this.menuAct(() => api.post('/pet/interact', { kind: 'sleep' }), (d) => { this.forcedSleep = true; this.showBubble(interactMsg('sleep', d.fed), false) })
    },
    menuChat() { this.menuOpen = false; this.openAI() },
    menuHome() { this.menuOpen = false; if (this.$router) this.$router.push('/zhiyu/pet') },
    openAI() {
      this.bubble = null; this.menuOpen = false
      const r = this.$refs.ballEl ? this.$refs.ballEl.getBoundingClientRect() : null
      const pos = r ? { x: r.left, y: r.top } : { x: window.innerWidth - 76, y: window.innerHeight - 76 }
      window.dispatchEvent(new CustomEvent('zhiyu:toggle-ai', { detail: pos }))
    },
  },
}
</script>

<style scoped>
.tball {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 2147483000;
  width: 52px;
  height: 52px;
  /* 待机：轻轻上下浮动 */
  animation: tball-float 3.6s ease-in-out infinite;
  transition: opacity .2s ease, width .25s ease, height .25s ease;
}
@keyframes tball-float {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-4px); }
}
/* 拖动 / 收起成小圆点时不浮动 */
.tball.dragging, .tball.minimized { animation: none; }
/* 拖拽跟手：进行时零过渡零延迟，松手回位才走过渡 */
.tball.dragging { transition: none; cursor: grabbing; }
.tball.placed { right: auto; }
/* 面板打开时球淡出（不拦截面板底部的输入框/发送按钮），关闭后淡回 */
.tball.is-hidden { opacity: 0; pointer-events: none; visibility: hidden; }
.tball-inner {
  position: absolute;
  inset: 0;
  width: 100%; height: 100%;
  box-sizing: border-box;
  border-radius: 50%;
  border: 2.5px solid #fff;              /* 最外圈白色（缩小一倍） */
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: var(--fs-xxl); font-weight: var(--fw-xbold); letter-spacing: 0;
  cursor: grab;
  touch-action: none;
  user-select: none;
  transition: box-shadow .2s var(--ease-out), transform .22s var(--ease-spring);
}
.tball-inner:hover { transform: scale(1.06); box-shadow: 0 12px 36px rgba(0, 0, 0, 0.38); }
/* 摸头：开心地蹦一下 */
.tball-inner.petting { animation: tball-hop .55s ease; }
@keyframes tball-hop {
  0% { transform: translateY(0) scale(1); }
  35% { transform: translateY(-16px) scale(1.05); }
  60% { transform: translateY(0) scale(0.97); }
  100% { transform: translateY(0) scale(1); }
}
/* 收起：缩成贴在角落的小圆点 */
.tball.minimized { width: 16px; height: 16px; cursor: pointer; }
.tball.minimized .tball-inner { border-width: 1.5px; box-shadow: 0 2px 8px rgba(0, 0, 0, .3); }

/* 打瞌睡飘出的 Zzz */
.tball-zzz {
  position: absolute;
  left: 50%;
  bottom: calc(100% + 2px);
  transform: translateX(-50%);
  pointer-events: none;
  font-family: var(--font-display);
  color: #8a6d4b;
  font-weight: var(--fw-bold);
  white-space: nowrap;
}
.tball-zzz span { display: inline-block; opacity: 0; animation: tball-zzz-rise 2.6s linear infinite; }
.tball-zzz span:nth-child(1) { font-size: var(--fs-lg); animation-delay: 0s; }
.tball-zzz span:nth-child(2) { font-size: var(--fs-md); animation-delay: .85s; }
.tball-zzz span:nth-child(3) { font-size: var(--fs-xs); animation-delay: 1.7s; }
@keyframes tball-zzz-rise {
  0% { opacity: 0; transform: translate(0, 0); }
  25% { opacity: .9; }
  100% { opacity: 0; transform: translate(10px, -26px); }
}

/* 小爱心：从球顶飘上去、淡出（容器不拦截点击） */
.tball-hearts { position: absolute; inset: 0; pointer-events: none; }
.tball-heart { position: absolute; display: block; animation: tball-heart-rise 1.4s ease-out forwards; }
.tball-heart svg { width: 100%; height: 100%; display: block; }
@keyframes tball-heart-rise {
  0% { opacity: 0; transform: translateY(6px) scale(.6); }
  20% { opacity: 1; transform: translateY(0) scale(1); }
  100% { opacity: 0; transform: translateY(-36px) scale(1.1); }
}

/* 摸头气泡：暖纸底 + 细线边，不挡操作（容器 pointer-events:none，只有按钮可点） */
.tball-bubble {
  position: absolute;
  bottom: calc(100% + 12px);
  left: 50%;
  transform: translateX(-50%);
  width: 210px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--sp-2);
  padding: 11px var(--sp-3);
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  box-shadow: 0 10px 28px rgba(0, 0, 0, .18);
  pointer-events: none;
  z-index: 2;
}
.tball-bubble.at-left { left: -4px; transform: none; }
.tball-bubble.at-right { left: auto; right: -4px; transform: none; }
.tball-bubble.below { bottom: auto; top: calc(100% + 12px); }
.tball-bubble-text { font-size: var(--fs-md); line-height: 1.55; color: var(--text1); padding-right: 14px; }
.tball-bubble-go {
  pointer-events: auto;
  border: 1px solid var(--brand-1);
  background: transparent;
  color: var(--brand-1);
  font-size: 12.5px;
  font-weight: var(--fw-semi);
  padding: 5px var(--sp-3);
  border-radius: 999px;
  cursor: pointer;
}
.tball-bubble-go:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.tball-bubble-x {
  position: absolute;
  top: 2px; right: 4px;
  pointer-events: auto;
  border: none; background: transparent;
  color: var(--text2);
  font-size: var(--fs-xs);
  padding: 5px;
  cursor: pointer;
  border-radius: 6px;
}
.tball-bubble-x:hover { color: var(--text1); }

/* 移动端：抬高到底部导航栏（54px）之上，避免遮住「我的」等按钮；
   同时略缩一号，减少对内容的遮挡（桌面端不变） */
@media (max-width: 900px) {
  .tball { right: 14px; bottom: 70px; width: 46px; height: 46px; }
}
.tball-pet{width:88%;height:88%;display:block}
/* 宠物模式球底用软底：阿玄深墨身在深色品牌渐变上沉底，软底双主题都读得清 */
.tball-inner.has-pet { background: var(--bg-soft); }

/* 长按五项菜单：小一号、贴宠物同容器，主题色驱动玄黑可读 */
.tball-menu {
  position: absolute; bottom: calc(100% + 10px); left: 50%; transform: translateX(-50%);
  display: flex; flex-direction: column; gap: 2px; min-width: 104px; box-sizing: border-box;
  padding: 6px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--r-md);
  box-shadow: 0 10px 28px rgba(0, 0, 0, .18); z-index: 3;
}
.tball-menu.at-left { left: -4px; transform: none; }
.tball-menu.at-right { left: auto; right: -4px; transform: none; }
.tball-menu.below { bottom: auto; top: calc(100% + 10px); }
.tball-menu button {
  border: none; background: transparent; color: var(--text1); text-align: left;
  font-size: var(--fs-sm); font-family: inherit; padding: 7px 12px; border-radius: 8px; cursor: pointer;
}
.tball-menu button:hover:not(:disabled) { background: var(--bg-soft); }
/* 已喂食/忙碌禁用态：软底+次级字成对，四套主题可读，不黑底黑字 */
.tball-menu button:disabled { background: var(--bg-soft); color: var(--text2); cursor: default; }
.tball-menu-err { margin: 4px 6px 2px; font-size: var(--fs-xs); line-height: 1.5; color: #b3402e; }
:global(html[data-theme="black"] .tball-menu-err ) { color: #ff9d8a; }

@media (prefers-reduced-motion: reduce) {
  .tball, .tball-inner.petting, .tball-zzz span, .tball-heart { animation: none !important; }
}
</style>

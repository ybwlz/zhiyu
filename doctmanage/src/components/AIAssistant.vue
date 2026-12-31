<!-- AI 助手：右侧停靠面板（纸底、细线分隔），由全局工具球 ToolBall 调起 -->
<template>
  <div class="ai-assistant" :class="{ 'is-page': fullPage }">
    <!-- 聊天面板（由全局工具球 ToolBall 调起） -->
    <Transition name="panel">
      <div v-if="open || fullPage" class="ai-panel" role="complementary" :aria-label="$t('AI 助手')" @keydown.esc="onPanelEsc">
        <!-- 会话历史（P1-16）：抽屉；整页宽屏时为常驻左栏 -->
        <Transition name="drawer">
          <aside v-if="sessionsOpen" class="ai-sessions">
            <div class="ai-sessions-head">
              <span class="ai-sessions-title">{{ $t('会话历史') }}</span>
              <button class="ai-close" type="button" :aria-label="$t('关闭会话列表')" @click="sessionsOpen = false">✕</button>
            </div>
            <button class="ai-sessions-new" type="button" :disabled="thinking" @click="createSession">{{ $t('＋ 新建会话') }}</button>
            <div class="ai-sessions-list">
              <div v-if="sessionsError" class="ai-sessions-empty">{{ sessionsError }}<br /><button class="ai-op" type="button" @click="syncFromServer">{{ $t('重新加载') }}</button></div>
              <div v-else-if="!sessions.length" class="ai-sessions-empty">{{ $t('还没有会话') }}</div>
              <div
                v-for="s in sortedSessions"
                :key="s.id"
                class="ai-session-item" tabindex="0" role="button" :aria-label="$t('会话《') + s.title + '》'" :aria-current="s.id === currentSessionId ? 'true' : undefined"
                :class="{ active: s.id === currentSessionId }"
                @click="switchSession(s.id)" @keydown.enter.prevent.self="switchSession(s.id)" @keydown.space.prevent.self="switchSession(s.id)"
              >
                <span class="ai-session-main">
                  <input v-if="renamingId === s.id" v-model="renameText" class="ai-rename-input" :aria-label="$t('会话名称')" maxlength="40" :ref="el => el && el.focus()" 
                    @click.stop @keyup.enter="renameSession(s)" @keyup.esc="renamingId = null" />
                  <span v-else class="ai-session-title">{{ s.title }}</span>
                  <span class="ai-session-time">{{ fmtTime(s.updatedAt) }}</span>
                </span>
                <button v-if="renamingId === s.id" class="ai-session-del" type="button" :aria-label="$t('保存会话《') + s.title + $t('》的名字')" @click.stop="renameSession(s)">✓</button>
                <button v-else class="ai-session-del" type="button" :aria-label="$t('重命名会话《') + s.title + '》'" @click.stop="startRename(s)"><AppIcon name="pen" /></button>
                <button class="ai-session-del" type="button" :aria-label="$t('删除会话《') + s.title + '》'" @click.stop="deleteSession(s.id)"><AppIcon name="x" /></button>
              </div>
            </div>
            <button class="ai-sessions-new" type="button" @click="router.push('/zhiyu/ai-settings')">{{ $t('AI 设置 · 选模型') }}</button>
          </aside>
        </Transition>
        <div class="ai-chat">
        <header class="ai-header">
          <div class="ai-header-left">
            <span class="ai-avatar">
              <!-- AI 头像：按所选形象画（小屿/小舟/小灯塔/小书）；思考中播思考动作 -->
              <AiAvatar :mood="thinking ? 'thinking' : 'idle'" />
            </span>
            <div>
              <div class="ai-title">{{ $t(ai.title) }}</div>
              <div class="ai-status">
                <span class="status-dot" :class="{ on: online }"></span>
                {{ online ? $t('已接入') : $t('登录后使用') }}
                <span v-if="quota" class="quota-tag">{{ quota.used }}/{{ quota.quota }}</span>
              </div>
            </div>
          </div>
          <div class="ai-header-right">
            <button class="ai-close" type="button" :data-tip="$t('换形象')" :aria-label="$t('换形象')" :aria-expanded="characterPickerOpen" @click="characterPickerOpen = !characterPickerOpen"><AppIcon name="smile" /></button>
            <button class="ai-close" type="button" :data-tip="$t('会话历史')" :aria-label="$t('会话历史')" :aria-expanded="sessionsOpen" @click="sessionsOpen = !sessionsOpen"><AppIcon name="clock" /></button>
            <button class="ai-close" type="button" :data-tip="$t('清空对话')" :aria-label="$t('清空对话')" :disabled="thinking" @click="clearChat"><AppIcon name="trash" /></button>
            <!-- 导出对话（批次12-任务13）：当前会话导出成 .md 文件下载 -->
            <button class="ai-close" type="button" :data-tip="$t('导出对话')" :aria-label="$t('导出对话')" :disabled="!hasUserMessage" @click="exportChat"><AppIcon name="download" /></button>
            <!-- 整页模式：返回上一页（浮窗模式仍是关闭） -->
            <button v-if="fullPage" class="ai-close" type="button" :aria-label="$t('返回')" @click="leavePage">✕</button>
            <button v-else class="ai-close" type="button" :aria-label="$t('关闭 AI 助手')" @click="closePanel">✕</button>
          </div>
          <!-- 换形象：小屿/小舟/小灯塔/小书，点一下即换，全站头像同步 -->
          <div v-if="characterPickerOpen" class="ai-char-pop">
            <div class="ai-char-pop-title">{{ $t('换个形象') }}</div>
            <AiCharacterPicker @change="characterPickerOpen = false" />
          </div>
        </header>
        <!-- 弱网明说：会话历史没拉到时主区直接说清可重试，不只藏在会话抽屉里装已接入 -->
        <div v-if="sessionsError" class="ai-net-err" role="alert">
          <span>{{ sessionsError }}</span>
          <button type="button" class="ai-net-retry" @click="syncFromServer">{{ $t('重新加载') }}</button>
        </div>

        <div ref="msgBoxRef" class="ai-messages">
          <div
            v-for="(m, i) in messages"
            :key="i"
            class="ai-msg"
            :class="m.role"
          >
            <!-- 思考中：只要流式回答还没出正文，就只显示简洁的“正在思考…”；思考内容不逐字裸露，
                 回答完才收到折叠区里默认合上（无论后端给不给 reasoning 帧，等待首字时也是这个状态） -->
            <div v-if="m.stream && !m.content" class="ai-thinking"><span class="ai-thinking-ico"><AppIcon name="sparkles" /></span>{{ $t('正在思考…') }}</div>
            <div v-if="m.reasoning" class="ai-reasoning">
              <button type="button" class="ai-reasoning-toggle" :aria-expanded="!!m.reasoningOpen" @click="m.reasoningOpen = !m.reasoningOpen">
                <span class="ai-reasoning-dot"><AppIcon name="sparkles" /></span>
                <span>{{ m.reasoningOpen ? $t('收起思考过程') : $t('查看思考过程') }}</span>
                <span class="ai-reasoning-arrow">{{ m.reasoningOpen ? '▾' : '▸' }}</span>
              </button>
              <div v-if="m.reasoningOpen" class="ai-reasoning-body">{{ m.reasoning }}</div>
            </div>
            <!-- 工具调用细节不展示（既定形态）；真用到的笔记只挂紧凑依据一行 -->
            <div v-if="m.cites && m.cites.length" class="ai-cite-line">{{ $t('依据：') }}
              <button v-for="c in m.cites" :key="c.id" type="button" class="ai-cite" @click="runAction({ type: 'open', id: c.id, public_id: c.public_id })">{{ $t('《{title}》', { title: c.title }) }}</button>
            </div>
            <!-- 用户消息带的图片（批次12-任务5）：气泡里直接显示缩略图；只在内存里，落盘/同步时剥离（见 sanitizeMessages） -->
            <div v-if="m.role === 'user' && m.images && m.images.length" class="ai-user-imgs">
              <img v-for="(src, si) in m.images" :key="si" :src="src" :alt="$t('图片')" />
            </div>
            <!-- 长文文件卡：全文不刷进气泡，卡上看标题/字数/摘录/状态，点开整页读 -->
            <div v-if="isFileCard(m, i)" class="ai-file-card">
              <button type="button" class="ai-file-main" :aria-label="$t('打开全文《') + longDocMeta(draftContent(m)).title + '》'" @click="openDoc(m)">
                <span class="ai-file-ico"><AppIcon name="doc" /></span>
                <span class="ai-file-text">
                  <b class="ai-file-title">{{ longDocMeta(draftContent(m)).title }}</b>
                  <span class="ai-file-excerpt">{{ longDocMeta(draftContent(m)).excerpt }}</span>
                  <span class="ai-file-status">{{ longDocStatus({ ...m, content: draftContent(m) }) }}</span>
                </span>
              </button>
              <div class="ai-file-ops">
                <button class="ai-act" type="button" @click="openDoc(m)">{{ $t('打开全文') }}</button>
                <button v-if="saveNoteAction(m)" class="ai-act" type="button" @click="runAction(saveNoteAction(m))"><AppIcon name="download" /> {{ $t('存为笔记') }}</button>
                <button class="ai-act" type="button" @click="copyMsg(m)"><AppIcon name="copy" /> {{ m.copied ? $t('已复制') : $t('复制') }}</button>
                <button v-if="m.failed" class="ai-act" type="button" :disabled="thinking" @click="regenerate(m)"><AppIcon name="refresh" /> {{ $t('重试') }}</button>
                <button v-else-if="!m.stream && hasPrevUser(i)" class="ai-act" type="button" :disabled="thinking" @click="regenerate(m)"><AppIcon name="refresh" /> {{ $t('重新生成') }}</button>
              </div>
            </div>
            <div class="ai-answer" v-else-if="m.html" v-html="m.content"></div>
            <div class="ai-user-q" v-else-if="m.role === 'user'">{{ m.content }}</div>
            <div class="ai-answer" v-else-if="m.content && !m.stream" v-html="renderMd(m.welcome ? welcomeText : m.content)"></div>
            <div class="ai-answer ai-streaming" v-else-if="m.content && m.stream"><span v-for="(c, ci) in inkChunks(m.content)" :key="ci" class="ai-ink-chunk">{{ c }}</span></div>
            <div v-if="m.failed && !isFileCard(m, i)" class="ai-actions">
              <button class="ai-act" type="button" :disabled="thinking" @click="regenerate(m)"><AppIcon name="refresh" /> {{ $t('重试') }}</button>
            </div>
            <div v-if="visibleActions(m, i).length" class="ai-actions">
              <button v-for="(a, ai) in visibleActions(m, i)" :key="ai" class="ai-act" @click="runAction(a)"><AppIcon v-if="a.icon" :name="a.icon" /> {{ a.label }}</button>
            </div>
            <!-- 破坏性工具挂起确认：后端发 confirm_required 后停流，这里确认才真执行 -->
            <div v-if="m.confirmReq && !m.confirmDone" class="ai-confirm-card">
              <p>{{ m.confirmReq.summary || $t('AI 想做这件事，确认后才会执行：') }}</p>
              <div class="ai-actions">
                <button class="ai-act" type="button" :disabled="m.confirmBusy" @click="confirmTool(m, true)">{{ m.confirmBusy ? $t('执行中…') : $t('确认执行') }}</button>
                <button class="ai-act" type="button" :disabled="m.confirmBusy" @click="confirmTool(m, false)">{{ $t('取消，不做了') }}</button>
              </div>
            </div>
            <!-- AI 出题草稿卡：题目在这里过目，点收进题库才逐条入库 -->
            <div v-if="m.questionDrafts?.length" class="ai-qdraft-card">
              <p>{{ $t('出好了 {a} 道题，过目后收进题库：', { a: m.questionDrafts.length }) }}</p>
              <div v-for="(qd, qi) in m.questionDrafts" :key="qi" class="ai-qdraft">
                <b>{{ qi + 1 }}. {{ qd.stem }}</b>
                <span v-for="o in qd.options || []" :key="o.key">{{ o.key }}. {{ o.text }}</span>
                <span class="ai-qdraft-ans">{{ $t('答案：{a}', { a: Array.isArray(qd.answer) ? qd.answer.join('、') : qd.answer }) }}<template v-if="qd.explanation"> · {{ qd.explanation }}</template></span>
              </div>
              <div class="ai-actions">
                <button class="ai-act" type="button" :disabled="m.qdraftBusy || m.qdraftSaved" @click="saveQuestionDrafts(m)">{{ m.qdraftSaved ? $t('已收进题库') : m.qdraftBusy ? $t('收进题库中…') : $t('收进题库') }}</button>
                <button class="ai-act" type="button" :disabled="m.qdraftBusy" @click="router.push('/zhiyu/questions')">{{ $t('去题库练') }}</button>
              </div>
            </div>
            <!-- 每条 AI 回答的操作（P1-16）：复制 / 重新生成 / 点赞 -->
            <div v-if="m.role === 'assistant' && m.content && !m.stream && hasPrevUser(i) && !isFileCard(m, i)" class="ai-msg-ops">
              <button class="ai-op" type="button" @click="copyMsg(m)"><AppIcon name="copy" /> {{ m.copied ? $t('已复制') : $t('复制') }}</button>
              <button class="ai-op" type="button" :disabled="thinking" @click="regenerate(m)"><AppIcon name="refresh" /> {{ $t('重新生成') }}</button>
              <button class="ai-op" type="button" :class="{ liked: m.liked }" :aria-pressed="!!m.liked" @click="m.liked = !m.liked"><AppIcon name="like" /> {{ m.liked ? $t('已赞') : $t('点赞') }}</button>
            </div>
          </div>
        </div>

        <!-- 开场推荐（P1-16）：先给当前上下文的问题（正在读/正在编辑的笔记），再给最近笔记的卡片；
             都没有才给通用问题——不再是写死的固定几条 -->
        <div v-if="!hasUserMessage" class="ai-suggest" :class="{ 'as-page': fullPage }">
          <template v-if="contextQuestions.length">
            <div class="ai-suggest-label">{{ contextLabel }}</div>
            <div class="ai-chip-row">
              <button v-for="cq in contextQuestions" :key="cq.label" type="button" class="ai-chip" @click="quickAsk(cq.q)">
                {{ cq.label }}
              </button>
            </div>
          </template>
          <template v-if="suggestCards.length">
            <div class="ai-suggest-label">{{ $t('从你的笔记出发') }}</div>
            <button
              v-for="c in suggestCards"
              :key="c.title"
              type="button"
              class="ai-index-row"
              @click="quickAsk(serverText(c, 'prompt'))"
            >
              <span class="ai-index-ico"><AppIcon v-if="c.icon" :name="c.icon" /></span>
              <span class="ai-index-main">
                <span class="ai-index-act">{{ serverText(c, 'action') }}</span>
                <b class="ai-index-title">{{ serverText(c, 'title') }}</b>
                <span class="ai-index-desc">{{ cleanDesc(serverText(c, 'desc')) }}</span>
              </span>
            </button>
          </template>
          <template v-else-if="!contextQuestions.length">
            <div class="ai-suggest-label">{{ $t('可以试试') }}</div>
            <div class="ai-chip-row">
              <button v-for="s in genericQuestions" :key="s" type="button" class="ai-chip" @click="quickAsk(s)">
                {{ s }}
              </button>
            </div>
          </template>
        </div>

        <!-- 待发送图片预览（批次12-任务5）：选图后缩略图，可逐张移除；最多 3 张 -->
        <div v-if="pendingImages.length" class="ai-pending-imgs">
          <span v-for="(p, i) in pendingImages" :key="i" class="ai-pending-thumb">
            <img :src="p.dataUrl" :alt="$t('图片')" />
            <button type="button" class="ai-pending-x" :aria-label="$t('移除第 ') + (i + 1) + $t(' 张待发送图片')" @click="removePendingImage(i)">✕</button>
          </span>
          <span class="ai-pending-hint">{{ pendingImages.length }}{{ $t('/3 张') }}</span>
        </div>

        <div class="ai-sr-live" aria-live="polite" role="status">{{ liveMsg }}</div>
        <footer class="ai-footer">
          <button class="ai-img-btn" type="button" :data-tip="$t('上传图片')" :aria-label="$t('上传图片')" :disabled="thinking" @click="pickImages"><AppIcon name="image" /></button>
          <textarea
            ref="inputRef"
            v-model="input"
            class="ai-input"
            rows="1"
            :aria-label="$t('向 AI 提问')"
            :placeholder="$t(ai.placeholder)"
            @keydown.enter="onInputEnter"
            @input="growInput"
          ></textarea>
          <button v-if="thinking" class="ai-send ai-stop" type="button" @click="stopAsking">{{ $t('停止') }}</button>
          <button v-else class="ai-send" type="button" :disabled="!input.trim() && !pendingImages.length" @click="send">{{ $t('发送') }}</button>
        </footer>
        <input ref="imgInputRef" type="file" accept="image/*" multiple hidden @change="onImagesPicked" />
        </div><!-- /.ai-chat -->
        <!-- 长文整页预览：整屏一页读全文，可滚动，返回回对话 -->
        <div v-if="docMsg" class="ai-doc-page" role="dialog" aria-modal="true" v-trap="() => docMsg = null" :aria-label="$t('全文《') + longDocMeta(draftContent(docMsg)).title + '》'">
          <header class="ai-doc-head">
            <button class="ai-close" type="button" :aria-label="$t('返回对话')" @click="docMsg = null">←</button>
            <div class="ai-doc-head-main">
              <b class="ai-doc-title">{{ longDocMeta(draftContent(docMsg)).title }}</b>
              <span class="ai-file-status">{{ longDocStatus({ ...docMsg, content: draftContent(docMsg) }) }}</span>
            </div>
            <button v-if="saveNoteAction(docMsg)" class="ai-act" type="button" @click="runAction(saveNoteAction(docMsg))"><AppIcon name="download" /> {{ $t('存为笔记') }}</button>
            <button class="ai-act" type="button" @click="copyMsg(docMsg)"><AppIcon name="copy" /> {{ docMsg.copied ? $t('已复制') : $t('复制') }}</button>
          </header>
          <div class="ai-doc-body">
            <div v-if="docMsg.stream" class="ai-answer ai-streaming"><span v-for="(c, ci) in inkChunks(draftContent(docMsg))" :key="ci" class="ai-ink-chunk">{{ c }}</span></div>
            <div v-else class="ai-answer" v-html="renderMd(draftContent(docMsg))"></div>
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, watch, reactive, onMounted } from 'vue'
import { t as tr, serverText } from '@/i18n/index.js'
import toast from '@/utils/toast.js'
import { useRoute, useRouter } from 'vue-router'
import MarkdownIt from 'markdown-it'
import katex from 'katex'
import 'katex/dist/katex.min.css'
import { confirmDialog } from '@/utils/confirm.js'
import { kbConfig } from '@/constants/homeConfig.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import AiAvatar from './AiAvatar.vue'
import AiCharacterPicker from './AiCharacterPicker.vue'

import { citationLine } from '@/utils/webAiMcp.js'
import { longDocMeta, longDocStatus } from '@/utils/webAiLongDoc.js'

const open = defineModel('open', { default: false })

// 整页模式：移动端 AI 独立页（/ai）用它；false = 桌面悬浮球调起的浮窗
// sessionsDefaultOpen：整页模式在宽屏下默认展开左侧会话栏（AiPage 传 true），浮窗默认收起
const props = defineProps({ fullPage: { type: Boolean, default: false }, sessionsDefaultOpen: { type: Boolean, default: false } })

// route/router/auth 必须先声明：下面监听 ask 参数的 watch getter
// 在 setup 期间立即执行，声明在后面会 TDZ 崩溃（/zhiyu/ai 整页空白）
const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

// 开场推荐卡片：读用户自己的最近笔记生成（接口 /api/ai/suggestions）
const suggestCards = ref([])
async function loadSuggestCards() {
  if (!localStorage.getItem('kb_token')) return
  try {
    const res = await api.get('/ai/suggestions')
    suggestCards.value = res.data?.cards || []
  } catch (e) { /* 忽略，回退到配置里的静态建议 */ }
}
// 整页模式（移动端 /ai）：挂载即拉推荐卡片 + 当前笔记标题（快捷问题用）
onMounted(() => {
  if (props.fullPage) { loadSuggestCards(); loadCurrentNoteTitle(); syncFromServer() }
  // 就题问 AI 等入口带 ?ask= 进来：预填进输入框，用户看过再发，不自动发送
  applyAsk(route.query.ask)
})
// 预填后输入框长高到看得全（长题目只露一行没法核对）；
// 新 ask 是用户刚点的入口，输入框里有旧字也以新问题为准，不悄悄吞掉。
const applyAsk = (ask) => {
  if (typeof ask !== 'string' || !ask.trim()) return
  input.value = ask.slice(0, 4000)
  nextTick(() => { growInput(); inputRef.value?.focus({ preventScroll: true }) })
}
watch(() => route.query.ask, (ask) => applyAsk(ask))

// 缩略图取不到（本地库没同步该图片等）→ 直接移除，别在卡片里留一块空白
const onThumbError = (e) => {
  const box = e && e.target && e.target.parentElement
  if (box) box.style.display = 'none'
}
// 开场推荐摘要里的数学片段（$...$）不原样显示，统一替换成〔公式〕
const cleanDesc = (s) => String(s || '')
  .replace(/\$\$[\s\S]+?\$\$/g, tr('〔公式〕'))
  .replace(/\$[^$\n]+?\$/g, tr('〔公式〕'))
  .replace(/\\\[[\s\S]+?\\\]/g, tr('〔公式〕'))
  .replace(/\\\([^)\n]+?\\\)/g, tr('〔公式〕'))
  .replace(/(〔公式〕\s*){2,}/g, tr('〔公式〕 '))
  .trim()
// 停靠面板：位置由 CSS 固定在右侧，打开只切换 open
if (typeof window !== 'undefined') {
  window.addEventListener('zhiyu:toggle-ai', () => {
    open.value = !open.value
    // 打开即刷新次数
    if (open.value) loadQuota()
    // 打开时拉一次开场推荐卡片
    if (open.value && !suggestCards.value.length) loadSuggestCards()
    // 打开时刷新当前笔记标题（快捷问题按上下文生成）
    if (open.value) loadCurrentNoteTitle()
    // 打开时刷新会话列表（别的浏览器改过也能看到）
    if (open.value) syncFromServer()
    // 打开时若还没有对话，把欢迎语换成当前页面的
    if (open.value && !(messages.value && messages.value.some(m => m.role === 'user'))) {
      setMessages([welcomeMessage()])
    }
  })
}

// 页面感知：告诉后端当前在哪个页面，AI 回答后渲染对应的动作按钮
const pageInfo = computed(() => {
  const p = route.path
  if (p.startsWith('/zhiyu/edit')) return { kind: 'editor', isNew: !route.params.id, note_id: route.params.id ? Number(route.params.id) : null }
  if (p.startsWith('/zhiyu/notes/')) return { kind: 'note-reader', note_key: route.params.key, note_slug: route.params.key }
  if (p.startsWith('/zhiyu/docs')) return { kind: 'docs-reader', note_key: route.params.key || undefined, note_slug: route.params.key || undefined }
  if (p === '/zhiyu/notes') return { kind: 'notes-square' }
  return { kind: 'other' }
})

const ai = kbConfig.ai
const input = ref('')
const inputRef = ref(null)
// 输入框多行：Enter 发送、Shift+Enter 换行；中文输入法组词选词的回车不误发。
// 高度随内容长（上限 120px 内滚），长问题能看全再发。
const onInputEnter = (e) => {
  if (e.isComposing || e.shiftKey) return
  e.preventDefault()
  send()
}
const growInput = () => {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 120) + 'px'
}
// 读屏礼貌播报：只报「正在思考 / 回答完成」两句，流式逐字不进 live 区防刷屏
const liveMsg = ref('')
// 长文整页预览当前打开的那条消息（null=没打开）
const docMsg = ref(null)
const openDoc = (m) => { docMsg.value = m }
const prevUserText = (i) => {
  for (let j = i - 1; j >= 0; j--) if (messages.value[j].role === 'user') return messages.value[j].content || ''
  return ''
}
// 文件卡只认模型调 propose_note_draft 带来的 draft（2026-12-29：
// 不再按问题/长度猜，提问的长回答永远是气泡）
const draftContent = (m) => m.draft?.content || m.content || ''
const isFileCard = (m, i) => m.role === 'assistant' && !m.html && !!m.draft
const saveNoteAction = (m) => (m.actions || []).find(a => a.type === 'save-note') || null
const visibleActions = (m, i) => (m.actions || []).filter(a => !(isFileCard(m, i) && a.type === 'save-note'))
const thinking = ref(false)
let abortCtl = null
const stopAsking = () => { if (abortCtl) abortCtl.abort() }
// 换形象浮层开关（AI 面板头里的笑脸按钮）
const characterPickerOpen = ref(false)

// ── 图片上传（批次12-任务5）：输入框旁回形针/图片按钮，选图后缩略图预览、可移除；
// 发送时以 base64 dataURL 放进 JSON 的 image（1 张）/ images（多张）字段随问题一起发 /api/ai/chat。
// 后端约定：最多 3 张，单个 dataURL 上限 8MB 字符（约 6MB 图）。
const MAX_AI_IMAGES = 3
const MAX_AI_IMAGE_CHARS = 8 * 1024 * 1024
const pendingImages = ref([]) // [{ dataUrl, name }]
const imgInputRef = ref(null)
const pickImages = () => {
  if (!thinking.value && imgInputRef.value) imgInputRef.value.click()
}
const removePendingImage = (i) => { pendingImages.value.splice(i, 1) }
const readAsDataURL = (file) => new Promise((resolve, reject) => {
  const r = new FileReader()
  r.onload = () => resolve(r.result)
  r.onerror = () => reject(new Error(tr('读取图片失败')))
  r.readAsDataURL(file)
})
const onImagesPicked = async (e) => {
  const files = [...(e.target.files || [])]
  e.target.value = ''
  for (const file of files) {
    if (pendingImages.value.length >= MAX_AI_IMAGES) { toast.warning(tr('一次最多发 3 张图片')); break }
    if (!file.type.startsWith('image/')) { toast.error(tr('请选择图片文件')); continue }
    try {
      const dataUrl = await readAsDataURL(file)
      if (typeof dataUrl !== 'string' || dataUrl.length > MAX_AI_IMAGE_CHARS) {
        toast.error(tr('图片「') + file.name + tr('」太大了（单张上限约 6MB），请压缩后重试'))
        continue
      }
      pendingImages.value.push({ dataUrl, name: file.name })
    } catch (err) { toast.error(tr('读取图片失败：') + file.name) }
  }
}
const msgBoxRef = ref(null)
const quota = ref(null) // {used, quota}

const md = new MarkdownIt({ breaks: true, linkify: true, html: false })
// 流式水墨渐显：正文按 ~14 字切块，key 按块序稳定——旧块 DOM 不重建，
// 只有新块挂载时播 opacity+blur 晕染动画，字不再逐个硬蹦。
const inkChunks = (t) => {
  const str = String(t || '')
  const out = []
  for (let i = 0; i < str.length; i += 14) out.push(str.slice(i, i + 14))
  return out
}
const escHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
// 公式占位 + KaTeX 渲染（不依赖外部 MathJax 脚本）
const renderMd = (srcText) => {
  const eqs = []
  // 系统标记隐藏：【原内容】块和声明行去掉，保留【新内容】给用户看效果
  let s = String(srcText || '').replace(/【原内容】[\s\S]*?【新内容】/g, tr('【新内容】')).replace(/【知屿应用[:：][^】]*】/g, '').replace(/【知屿操作[:：][^】]*】/g, '')
  s = s.replace(/\$\$([\s\S]+?)\$\$/g, (m, eq) => { eqs.push({ eq: eq.trim(), display: true }); return '%%EQ%%' + (eqs.length - 1) + '%%' })
  s = s.replace(/\$([^\$\n]+?)\$/g, (m, eq) => { eqs.push({ eq: eq.trim(), display: false }); return '%%EQ%%' + (eqs.length - 1) + '%%' })
  let html = md.render(s)
  html = html.replace(/%%EQ%%(\d+)%%/g, (m, i) => {
    const it = eqs[+i]
    if (!it) return m
    try { return katex.renderToString(it.eq, { displayMode: it.display, throwOnError: false }) } catch (e) { return escHtml(it.eq) }
  })
  return html
}

// 不同页面的欢迎语：让助手显得更专业
const welcomeByPage = () => ({
  'note-reader': tr('我是知屿 AI。我正在读这篇笔记，可以帮你总结要点、讲解难点、回答疑问，也能帮你写评论。'),
  'notes-square': tr('我是知屿 AI。在笔记广场告诉我你想找什么，我帮你检索相关笔记并直接打开。'),
  other: tr('我是知屿 AI。我已经能基于你的笔记库检索答疑了——直接问我，比如"这篇笔记讲了什么""某个知识点怎么理解"，也可以让我帮你写笔记、总结要点、讲解难点。'),
})
// 欢迎语：编辑器区分「新建空笔记」与「编辑已有笔记」
const welcomeMsg = () => {
  const pi = pageInfo.value
  if (pi.kind === 'editor') {
    return pi.isNew
      ? tr('我是知屿 AI。你正在新建一篇空笔记——直接告诉我你想写什么：主题、提纲、要覆盖的知识点都可以，我帮你生成 Markdown + LaTeX 内容，点「插入正文」即可用。')
      : tr('我是知屿 AI。正在编辑这篇笔记——续写、总结、润色、解答疑问，告诉我就行。')
  }
  const byPage = welcomeByPage()
  return byPage[pi.kind] || byPage.other
}
// 欢迎语带标记、渲染时现算：英文词典是懒加载的，setup 时算好的
// content 会冻成中文，词典到了也不更新（英文首屏整段中文）。
// welcomeText 是 computed，词典就绪/切语言自动重算。
const welcomeMessage = () => ({ role: 'assistant', content: welcomeMsg(), welcome: true })
const welcomeText = computed(() => welcomeMsg())
const isWelcomeText = (s) => typeof s === 'string' && (
  s.startsWith('我是知屿 AI') || s.startsWith("I'm Zhiyu AI") || s.startsWith('I am Zhiyu AI'))
const messages = ref([
  welcomeMessage(),
])

// ── 历史会话：服务端存（/api/ai/sessions），localStorage 只作缓存/兜底 ──
// 服务端是唯一真源：打开面板拉列表、点进会话拉详情；新建/改动/删除同步调 POST/PUT/DELETE。
// 服务端拉不到（离线/接口异常）时用本地缓存顶着，恢复后以服务端为准。
// 本地旧会话（localStorage 里的 s_ 开头 id）首次加载时一次性迁上服务端，成功后写迁移标记键。
// 会话缓存按用户隔离：换号 / 退出后不再把上一个用户的聊天记录拿出来。
// 之前是固定 key，组件又是全局常驻的，换号后内存里的旧会话还在、本地缓存也被新号直接读走；
// 没登录时也一样（面板上写着“登录后使用”，底下却还显示旧记录）。
const currentUid = () => auth.user?.value?.id || 'guest'
const sessionsKey = () => 'zhiyu_ai_sessions_v1_' + currentUid()
const migratedKey = () => 'zhiyu_ai_sessions_migrated_v1_' + currentUid()
const genSessionId = () => 's_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7)
// 服务端 id 是数字，本地临时的才是 's_...' 字符串
const isServerId = (id) => typeof id === 'number'
const sessions = ref([])
const sessionsError = ref('')
const renamingId = ref(null)
const renameText = ref('')
const currentSessionId = ref(null)
// 整页宽屏默认展开左栏（AiPage 传 sessionsDefaultOpen）；浮窗/窄屏默认收起抽屉
const sessionsOpen = ref(props.sessionsDefaultOpen && typeof window !== 'undefined' && window.innerWidth >= 900)
const currentSession = computed(() => sessions.value.find((s) => s.id === currentSessionId.value) || null)
const sortedSessions = computed(() => [...sessions.value].sort((a, b) => b.updatedAt - a.updatedAt))
// 存盘前去掉瞬时字段（流式标记、复制提示），工具调用默认收起，思考过程默认合上；
// base64 图片只留在内存气泡里，不进 localStorage/服务端（单张可达 8MB 字符，写盘会爆 quota）
const sanitizeMessages = (list) => (list || []).map((m) => {
  const c = { ...m }
  delete c.stream
  delete c.copied
  delete c.images
  delete c.tools
  c.reasoningOpen = false
  if (c.tools) c.tools = c.tools.map((t) => ({ ...t, open: false }))
  return c
})
// 发给服务端的消息体：role/content/reasoning + 依据原始引用 + 草稿卡，
// 否则重开会话依据行和草稿卡（存为笔记）就丢了（后端 citations 已落库，
// 前端此前没送没接）。引用必须带 quote 原始形状，后端保存时对库校验。
const serverMessages = (list) => sanitizeMessages(list)
  .filter((m) => m.role === 'user' || m.role === 'assistant')
  .map((m) => ({
    role: m.role, content: m.content || '', reasoning: m.reasoning || undefined,
    citations: m.role === 'assistant' ? (m.citations || undefined) : undefined,
    draft: m.role === 'assistant' ? (m.draft || undefined) : undefined,
  }))
// 服务端 updated_at 是 'YYYY-MM-DD HH:mm:ss' 字符串（CAST AS CHAR），转本地毫秒
const parseServerTime = (v) => {
  if (typeof v === 'number') return v
  const t = Date.parse(String(v || '').replace(' ', 'T'))
  return Number.isFinite(t) ? t : Date.now()
}
let persistTimer = null
const schedulePersist = () => {
  if (persistTimer) return
  persistTimer = setTimeout(() => { persistTimer = null; persistSessions() }, 400)
}
const persistSessions = () => {
  const dump = () => JSON.stringify({ currentId: currentSessionId.value, sessions: sessions.value.map((s) => ({ ...s, messages: sanitizeMessages(s.messages) })) })
  try {
    localStorage.setItem(sessionsKey(), dump())
  } catch (e) {
    // 存不下（localStorage 满了）：删掉最旧的非当前会话再试一次
    try {
      const others = sessions.value.filter((s) => s.id !== currentSessionId.value).sort((a, b) => a.updatedAt - b.updatedAt)
      if (others.length) {
        sessions.value = sessions.value.filter((s) => s.id !== others[0].id)
        localStorage.setItem(sessionsKey(), dump())
      }
    } catch (e2) {}
  }
}
const updateSessionTitle = (s) => {
  if (s._renamed) return
  const firstUser = (s.messages || []).find((m) => m.role === 'user')
  s.title = firstUser ? String(firstUser.content || '').replace(/\s+/g, ' ').slice(0, 18) || tr('新会话') : tr('新会话')
}
// 消息数组与当前会话双向绑定：所有 messages.value = [...] 都走这里，会话里同步换掉
const setMessages = (arr) => {
  messages.value = arr
  const s = currentSession.value
  if (s) s.messages = arr
}

// ── 服务端同步：本地会话首次落盘用 POST（拿回服务端 id），之后改动用 PUT（防抖） ──
let serverSyncTimer = null
const scheduleServerSync = () => {
  if (serverSyncTimer) return
  serverSyncTimer = setTimeout(() => { serverSyncTimer = null; syncCurrentSession() }, 1200)
}
const syncCurrentSession = async () => {
  const s = currentSession.value
  if (!s || !localStorage.getItem('kb_token')) return
  // 只有用户说过话的会话才值得建到服务端（纯欢迎语的空会话不同步）
  if (!(s.messages || []).some((m) => m.role === 'user')) return
  await syncSessionToServer(s)
}
const syncSessionToServer = async (s) => {
  try {
    if (isServerId(s.id)) {
      await api.put('/ai/sessions/' + s.id, { title: s.title, messages: serverMessages(s.messages) })
    } else {
      const res = await api.post('/ai/sessions', { title: s.title, messages: serverMessages(s.messages) })
      const newId = res.data && res.data.id
      if (typeof newId === 'number') {
        const wasCurrent = s.id === currentSessionId.value
        s.id = newId
        s._server = true
        s._loaded = true
        if (wasCurrent) currentSessionId.value = newId
        persistSessions()
      }
    }
  } catch (e) { /* 同步失败不打扰用户：本地缓存还在，下次改动再试 */ }
}

// ── 从服务端拉列表 + 一次性迁移本地旧会话 ──
const readLocalSessions = () => {
  try {
    const stored = JSON.parse(localStorage.getItem(sessionsKey()) || 'null')
    if (stored && Array.isArray(stored.sessions)) return stored
  } catch (e) {}
  return null
}
// 返回 Map<本地旧 id, 服务端新 id>（null = 服务端已有重复，丢弃本地副本）
const migrateLocalSessions = async (serverList) => {
  const idMap = new Map()
  if (localStorage.getItem(migratedKey())) return idMap
  const stored = readLocalSessions()
  if (!stored) { localStorage.setItem(migratedKey(), '1'); return idMap }
  const pending = stored.sessions.filter((s) => !isServerId(s.id) && (s.messages || []).some((m) => m.role === 'user'))
  let allOk = true
  for (const s of pending) {
    // 已在服务端（同标题 + 同消息数，多半是上次迁移成功后没来得及写标记）→ 跳过，不重复建
    const msgCount = sanitizeMessages(s.messages).filter((m) => m.role === 'user' || m.role === 'assistant').length
    const dup = serverList.some((sv) => sv.title === s.title && Number(sv.message_count) === msgCount)
    if (dup) { idMap.set(s.id, null); continue }
    try {
      const res = await api.post('/ai/sessions', { title: s.title || tr('新会话'), messages: serverMessages(s.messages) })
      if (typeof res.data?.id === 'number') idMap.set(s.id, res.data.id)
      else allOk = false
    } catch (e) { allOk = false }
  }
  if (allOk) {
    try { localStorage.removeItem(sessionsKey()) } catch (e) {}
    localStorage.setItem(migratedKey(), '1')
  }
  return idMap
}
// 点进服务端会话时拉详情（列表接口不带消息）
const loadSessionDetail = async (s) => {
  if (!isServerId(s.id) || s._loaded) return
  try {
    const res = await api.get('/ai/sessions/' + s.id)
    const msgs = (res.data?.messages || []).map((m, mi) => ({
      role: m.role, content: m.content || '', reasoning: m.reasoning || '', reasoningOpen: false,
      // 首条若是存下来的欢迎语，标记后渲染现算，跟当前语言走
      welcome: mi === 0 && m.role === 'assistant' && isWelcomeText(m.content) || undefined,
      citations: m.citations || [], cites: citationLine(m.citations),
      draft: m.draft || undefined,
      actions: m.draft ? [{ type: 'save-note', icon: 'download', label: tr('存为笔记') }] : [],
    }))
    s.messages = msgs.length ? msgs : [welcomeMessage()]
    s._loaded = true
    if (s.id === currentSessionId.value) messages.value = s.messages
  } catch (e) {
    if (!(s.messages || []).length) toast.error(tr('这个会话没加载出来，请检查网络后重试'))
  }
}
// ── 服务端拉取 + 迁移：跨实例共享，只跑一份（不碰任何实例状态） ──
// 同一页面可能短暂挂两个 AIAssistant 实例（路由 /ai → /zhiyu/ai 跳转瞬间，App.vue 的浮窗实例
// 先挂载、随即卸载，AiPage 的整页实例后挂载），各实例闭包里的守卫互不相通，并发跑会在服务端
// 造出重复会话。所以“拉取 + 迁移”只跑一份（window 级共享 promise），各实例拿到同一份
// { serverList, idMap } 后，各自把结果应用到自己的 sessions 上（见下面的 syncFromServer）。
const fetchServerState = () => {
  const g = window.__zhiyuAiSync || (window.__zhiyuAiSync = {})
  if (!g.promise) g.promise = doFetchServerState().finally(() => { g.promise = null })
  return g.promise
}
const doFetchServerState = async () => {
  let serverList = (await api.get('/ai/sessions')).data?.sessions || []
  // 首次：把本地旧会话迁上服务端（只跑一次，成功后写标记键）
  const idMap = await migrateLocalSessions(serverList)
  if ([...idMap.values()].some((v) => typeof v === 'number')) {
    try { serverList = (await api.get('/ai/sessions')).data?.sessions || serverList } catch (e) {}
  }
  return { serverList, idMap }
}
// 把服务端状态应用到本实例：以服务端列表为准重建自己的 sessions（每个实例各自跑一遍）
let syncPromise = null
const syncFromServer = () => {
  if (!localStorage.getItem('kb_token')) return Promise.resolve()
  if (!syncPromise) syncPromise = applyServerState().finally(() => { syncPromise = null })
  return syncPromise
}
const applyServerState = async () => {
  try {
    const { serverList, idMap } = await fetchServerState()
    // 刚迁上去的本地会话：内存里的消息要带到服务端新 id 那条上
    const byId = new Map(sessions.value.map((s) => [s.id, s]))
    const migratedMsgs = new Map()
    for (const [oldId, newId] of idMap) {
      if (typeof newId === 'number' && byId.get(oldId)) migratedMsgs.set(newId, byId.get(oldId).messages)
    }
    // 以服务端列表为准重建；内存里已有消息的会话保留消息数组（与 messages.value 保持同一引用，
    // 避免详情拉取失败时双数组脱节丢消息）；但 _loaded 只认刚迁移上来的——其余点进/打开时
    // 都要拉一次详情，避免缓存里的旧消息盖住别的浏览器新发的
    const next = serverList.map((sv) => {
      const old = byId.get(sv.id)
      const carried = migratedMsgs.get(sv.id)
      return {
        id: sv.id, title: sv.title || tr('新会话'),
        createdAt: parseServerTime(sv.updated_at), updatedAt: parseServerTime(sv.updated_at),
        messages: old ? old.messages : (carried || []), _server: true, _loaded: !!carried,
      }
    })
    // 本地独占会话（还没迁上去的）追加在后面，丢了就不可恢复
    for (const s of sessions.value) {
      if (isServerId(s.id)) continue
      if (idMap.has(s.id)) continue // 已迁（服务端列表里已有）或服务端已有重复
      next.push(s)
    }
    // 当前会话若是刚迁上去的本地会话，切到服务端新 id
    if (idMap.has(currentSessionId.value) && idMap.get(currentSessionId.value)) {
      currentSessionId.value = idMap.get(currentSessionId.value)
    }
    sessions.value = next
    if (!sessions.value.length) {
      const s = { id: genSessionId(), title: tr('新会话'), createdAt: Date.now(), updatedAt: Date.now(), messages: messages.value, _server: false, _loaded: true }
      sessions.value = [s]
      currentSessionId.value = s.id
    } else if (!currentSession.value) {
      currentSessionId.value = sessions.value[0].id
      messages.value = currentSession.value.messages
    }
    // 当前会话以服务端详情为准刷新一次（别的浏览器改过也能看到）
    if (currentSession.value && isServerId(currentSession.value.id)) {
      await loadSessionDetail(currentSession.value)
      scrollToBottom()
    }
    sessionsError.value = ''
    persistSessions()
  } catch (e) {
    // 服务端拉不到：本地缓存顶着；本地也没有就明说，别装成「还没有会话」
    if (!sessions.value.some((x) => (x.messages || []).some((m) => m.role === 'user'))) {
      sessionsError.value = tr('会话历史没加载出来，请检查网络。')
    }
  }
}
const loadSessions = () => {
  // 没登录不读任何缓存：退出后面板不能再显示任何人的旧记录，只留一条新的欢迎语
  if (!localStorage.getItem('kb_token')) {
    messages.value = [welcomeMessage()]
    const s = { id: genSessionId(), title: tr('新会话'), createdAt: Date.now(), updatedAt: Date.now(), messages: messages.value, _server: false, _loaded: true }
    sessions.value = [s]
    currentSessionId.value = s.id
    return
  }
  let stored = null
  try { stored = JSON.parse(localStorage.getItem(sessionsKey()) || 'null') } catch (e) {}
  if (stored && Array.isArray(stored.sessions) && stored.sessions.length) {
    // 缓存里的消息直接可用（_loaded=true）；思考过程重进默认合上
    sessions.value = stored.sessions.map((s) => ({
      ...s, _server: isServerId(s.id), _loaded: true,
      messages: (s.messages || []).map((m, mi) => ({
        ...m, reasoningOpen: false, stream: false,
        welcome: m.welcome || (mi === 0 && m.role === 'assistant'
          && isWelcomeText(m.content)) || undefined,
      })),
    }))
    currentSessionId.value = stored.sessions.some((s) => s.id === stored.currentId) ? stored.currentId : stored.sessions[0].id
    messages.value = currentSession.value.messages
  } else {
    const s = { id: genSessionId(), title: tr('新会话'), createdAt: Date.now(), updatedAt: Date.now(), messages: messages.value, _server: false, _loaded: true }
    sessions.value = [s]
    currentSessionId.value = s.id
  }
}
loadSessions()
// 先读本地缓存秒开，再以后台同步服务端为准（失败也不影响使用）
syncFromServer()

// 换号 / 退出 / 登录时：先把内存里的旧会话清掉、消息回到欢迎语，
// 再按新用户重新加载，否则全局常驻的面板一直拿着上一个人的会话，缓存也会被新号读走。
watch(() => auth.user?.value?.id, (uid, prevUid) => {
  if (uid === prevUid) return
  sessions.value = []
  currentSessionId.value = null
  messages.value = [welcomeMessage()]
  loadSessions()
  syncFromServer()
})

// 消息变化 → 更新会话标题/时间并持久化（防抖，流式输出时不逐字写盘）；同时防抖同步到服务端
watch(messages, () => {
  const s = currentSession.value
  if (!s) return
  s.updatedAt = Date.now()
  updateSessionTitle(s)
  schedulePersist()
  scheduleServerSync()
}, { deep: true })

// 切换页面：保留对话（上下文延续），不再显示提示；AI 每轮请求都带当前页面信息，能感知跳转

const hasUserMessage = computed(() => messages.value.some((m) => m.role === 'user'))
const online = computed(() => !!localStorage.getItem('kb_token'))

// ── 快捷问题按上下文生成（P1-16）：正在读/正在编辑哪篇笔记，就问哪篇；没有上下文才给通用问题 ──
const currentNoteTitle = ref('')
async function loadCurrentNoteTitle() {
  const pi = pageInfo.value
  const key = pi.note_key || pi.note_slug
  if ((pi.kind === 'note-reader' || pi.kind === 'docs-reader') && key) {
    try {
      const r = await api.get('/docs/by-key/' + encodeURIComponent(key))
      currentNoteTitle.value = r.data?.title || ''
    } catch (e) { currentNoteTitle.value = '' }
  } else {
    currentNoteTitle.value = ''
  }
}
// 编辑器：取本地暂存草稿的标题（有标题才带上，没标题就按“这篇笔记”问）
const editorTitle = computed(() => {
  const pi = pageInfo.value
  if (pi.kind !== 'editor' || !pi.note_id) return ''
  try {
    const d = JSON.parse(localStorage.getItem('zhiyu_draft_' + pi.note_id) || 'null')
    return (d && d.title) || ''
  } catch (e) { return '' }
})
const contextQuestions = computed(() => {
  if (currentNoteTitle.value) {
    const noteRef = '《' + currentNoteTitle.value + '》'
    return [
      { label: tr('总结要点'), q: tr('总结') + noteRef + tr('的要点') },
      { label: tr('讲讲难点'), q: noteRef + tr('里最难理解的概念是什么？用通俗的话讲一讲') },
      { label: tr('出几道题'), q: tr('根据') + noteRef + tr('出几道复习题，并附答案') },
    ]
  }
  if (pageInfo.value.kind === 'editor') {
    const noteRef = editorTitle.value ? '《' + editorTitle.value + '》' : tr('这篇笔记')
    return [
      { label: tr('帮我续写'), q: tr('帮我续写') + noteRef },
      { label: tr('检查问题'), q: tr('检查') + noteRef + tr('有什么问题') },
      { label: tr('润色一下'), q: tr('把') + noteRef + tr('润色得更通顺') },
    ]
  }
  return []
})
const contextLabel = computed(() => {
  if (currentNoteTitle.value) return tr('关于《') + currentNoteTitle.value + '》'
  if (pageInfo.value.kind === 'editor') return tr('正在编辑这篇笔记')
  return tr('就当前内容问问')
})
// 没有任何上下文时的通用问题（不绑定任何具体学科/章节）
const genericQuestions = computed(() => [
  tr('今天有哪些内容值得复习？'),
  tr('帮我把最近的笔记整理成一份复习提纲'),
  tr('基于我的笔记，给我出几道复习题'),
])
// 路由变化 → 重新取当前笔记标题（快捷问题跟着页面走）
watch(pageInfo, () => { loadCurrentNoteTitle() })

// 清空当前 AI 对话（回到欢迎消息）
const clearChat = () => {
  if (thinking.value || !hasUserMessage.value) return // 思考中清空会让流式回答写进已丢弃的消息
  confirmDialog(tr('确定清空与 AI 助手的本次对话吗？'), tr('清空对话'), {
    confirmButtonText: tr('清空'), cancelButtonText: tr('取消'), type: 'warning',
  }).then(() => {
    setMessages([welcomeMessage()])
    input.value = ''
    // 显式把清空后的状态同步到服务端（无用户消息的会话平时不同步，这里必须推一次，否则重进还会看到旧消息）
    if (currentSession.value) syncSessionToServer(currentSession.value)
    toast.success(tr('对话已清空'))
  }).catch(() => {})
}

const scrollToBottom = async () => {
  await nextTick()
  if (msgBoxRef.value) msgBoxRef.value.scrollTop = msgBoxRef.value.scrollHeight
}

// ── 会话操作：新建 / 切换 / 删除（思考中不允许，避免流式回答写进错的会话） ──
const fmtTime = (ts) => {
  const d = new Date(ts)
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  const hm = pad(d.getHours()) + ':' + pad(d.getMinutes())
  if (d.toDateString() === now.toDateString()) return tr('今天 ') + hm
  const yest = new Date(now)
  yest.setDate(now.getDate() - 1)
  if (d.toDateString() === yest.toDateString()) return tr('昨天 ') + hm
  return (d.getMonth() + 1) + '-' + d.getDate() + ' ' + hm
}
const createSession = async () => {
  if (thinking.value) return
  const s = { id: genSessionId(), title: tr('新会话'), createdAt: Date.now(), updatedAt: Date.now(), messages: [welcomeMessage()], _server: false, _loaded: true }
  sessions.value.unshift(s)
  switchSession(s.id)
  // 先在服务端占位，拿到服务端 id；失败则保持本地态，首条消息发出时再建
  if (localStorage.getItem('kb_token')) {
    try {
      const res = await api.post('/ai/sessions', { title: tr('新会话'), messages: [] })
      if (typeof res.data?.id === 'number') {
        const wasCurrent = s.id === currentSessionId.value
        s.id = res.data.id
        s._server = true
        if (wasCurrent) currentSessionId.value = res.data.id
        persistSessions()
      }
    } catch (e) {}
  }
}
const switchSession = async (id) => {
  if (thinking.value || id === currentSessionId.value) return
  currentSessionId.value = id
  const s = currentSession.value
  if (s) {
    // 服务端会话首次点进才拉详情（列表接口不带消息）
    if (isServerId(s.id) && !s._loaded) await loadSessionDetail(s)
    if (currentSessionId.value !== id) return // 慢详情回来时已切去别的会话，不盖当前消息
    messages.value = s.messages
    scrollToBottom()
  }
  // 抽屉模式切完就收起；整页宽屏的常驻左栏保持展开
  if (!(props.fullPage && window.innerWidth >= 900)) sessionsOpen.value = false
  schedulePersist()
}
const startRename = (s) => { renamingId.value = s.id; renameText.value = s.title }
const renameSession = async (s) => {
  const title = renameText.value.trim()
  if (!title) { renamingId.value = null; return }
  const old = s.title
  s.title = title
  s._renamed = true
  renamingId.value = null
  schedulePersist()
  if (isServerId(s.id)) {
    // 只送标题：没点开过的会话本地 messages 是空的，带上全量替换会冲掉服务端消息
    try { await api.put('/ai/sessions/' + s.id, { title }) }
    catch (e) { s.title = old; s._renamed = false; schedulePersist(); toast.error(tr('名字没改成功，请再试一次')) }
  }
}
const deleteSession = (id) => {
  if (thinking.value) return
  confirmDialog(tr('确定删除这个会话吗？删除后无法恢复。'), tr('删除会话'), {
    confirmButtonText: tr('删除'), cancelButtonText: tr('取消'), type: 'warning',
  }).then(async () => {
    const idx = sessions.value.findIndex((s) => s.id === id)
    if (idx < 0) return
    const wasCurrent = id === currentSessionId.value
    // 服务端删失败就别假装删了：本地保留、明说可重试（404 视为已删）
    if (isServerId(id)) {
      try { await api.delete('/ai/sessions/' + id) }
      catch (e) {
        if (e?.response?.status !== 404) { toast.error(tr('会话没删掉，请检查网络后重试')); return }
      }
    }
    sessions.value.splice(idx, 1)
    if (!sessions.value.length) {
      const s = { id: genSessionId(), title: tr('新会话'), createdAt: Date.now(), updatedAt: Date.now(), messages: [welcomeMessage()], _server: false, _loaded: true }
      sessions.value = [s]
      currentSessionId.value = s.id
      messages.value = s.messages
    } else if (wasCurrent) {
      const next = sessions.value[Math.max(0, idx - 1)]
      currentSessionId.value = next.id
      if (isServerId(next.id) && !next._loaded) await loadSessionDetail(next)
      messages.value = next.messages
      scrollToBottom()
    }
    schedulePersist()
    toast.success(tr('会话已删除'))
  }).catch(() => {})
}

const quickAsk = (text) => {
  input.value = text
  send()
}

// 整页模式下的返回：优先回上一页，没有历史就回学习页
const leavePage = () => {
  if (window.history.length > 1) router.back()
  else router.push('/zhiyu/learn')
}

// 破坏性工具确认：确认才执行，取消丢弃；结果追加进这条回答
const confirmTool = async (m, confirm) => {
  if (!m.confirmReq || m.confirmBusy || m.confirmDone) return
  m.confirmBusy = true
  try {
    const r = await api.post('/ai/tool-confirm', { tool_call_id: m.confirmReq.tool_call_id, confirm })
    m.confirmDone = true
    const note = confirm
      ? (r.data?.follow_up || r.data?.message || tr('已执行。'))
      : tr('已取消，没有执行。')
    m.content = ((m.content || '').trim() ? m.content.trim() + '\n\n' : '') + note
    if (confirm && r.data?.executed) window.dispatchEvent(new CustomEvent('zhiyu:ai-changed'))
  } catch (e) {
    m.confirmDone = true
    m.content = ((m.content || '').trim() ? m.content.trim() + '\n\n' : '') +
      tr('这个确认已过期或没执行成，再说一次让我重新来。')
  }
  m.confirmBusy = false
  scrollToBottom()
}
// AI 出题草稿收进题库：逐条入库，部分失败只重试没成的
const saveQuestionDrafts = async (m) => {
  if (!m.questionDrafts?.length || m.qdraftBusy || m.qdraftSaved) return
  m.qdraftBusy = true
  const failed = []
  let saved = 0
  for (const d of m.questionDrafts) {
    if (d._saved) { saved += 1; continue }
    try {
      await api.post('/questions', {
        stem: d.stem, qtype: d.qtype, options: d.options, answer: d.answer,
        explanation: d.explanation, source_quote: d.source_quote,
        material: d.material, grading_points: d.grading_points,
        source_kind: d.source_kind, source_anchor: d.source_anchor,
        knowledge_tag: d.knowledge_tag, difficulty: d.difficulty,
        source_type: d.source_type, source_id: d.source_id,
      })
      d._saved = true; saved += 1
    } catch { failed.push(d) }
  }
  m.qdraftBusy = false
  if (!failed.length) { m.qdraftSaved = true; toast.success(tr('收进题库 {a} 道题', { a: saved })) }
  else toast.error(tr('{a} 道没收进去，已收的不会重复，再点一次只重试没成的', { a: failed.length }))
}
const pushAssistant = (html) => {
  messages.value.push({ role: 'assistant', content: html, html: true })
  scrollToBottom()
}

const send = async () => {
  const text = input.value.trim()
  const imgs = pendingImages.value.map((p) => p.dataUrl)
  if ((!text && !imgs.length) || thinking.value) return
  if (!auth.isLogin) {
    toast.warning(tr('请先登录使用 AI 助手'))
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  // 只发图不写字：问题用后端同样的默认文案，气泡里同时显示图片
  const q = text || tr('请描述这张图片的内容')
  messages.value.push({ role: 'user', content: q, images: imgs.length ? imgs : undefined })
  input.value = ''
  nextTick(growInput)
  pendingImages.value = []
  askQuestion(q, imgs)
}

// 流式提问（send 与“重新生成”共用）：用户消息已入队，这里只发请求并逐字呈现回答
const askQuestion = async (text, images = []) => {
  thinking.value = true
  scrollToBottom()
  // 流式回答（打字机）：content 实时逐字累加；reasoning 只在后台累积，流结束才一次性放进折叠区（默认合上），
  // 思考中界面上只显示“正在思考…”（流式消息还没出正文时），不逐字裸露思考内容
  const assistantMsg = reactive({ role: 'assistant', content: '', reasoning: '', stream: true, actions: [], reasoningOpen: false, tools: [] })
  messages.value.push(assistantMsg)
  scrollToBottom()
  // 打字机节流：Vue 响应式是异步批处理，同一批到达的 delta 若直接 += 只触发一次渲染（正文“唰”地一次性出现）。
  // 把 delta 先累积到 typeBuf，由定时器逐字追加到 content（16ms/字 ≈ 60字/秒）。
  // flushType 仅用于：流结束等待超时兜底 / 异常路径（错误信息覆盖正文）；正常流结束靠等待循环自然收尾。
  let typeBuf = ''
  let typeTimer = null
  const flushType = () => {
    if (typeTimer) { clearInterval(typeTimer); typeTimer = null }
    if (typeBuf) { assistantMsg.content += typeBuf; typeBuf = '' }
  }
  const startType = () => {
    if (typeTimer) return
    typeTimer = setInterval(() => {
      if (typeBuf) {
        // 打字机：短回答逐字蹦；积压多了按比例加速排空（长文不再 60字/秒
        // 拖几十秒），仍是一段段往外蹦而不是整批一次性出现
        const step = Math.max(1, Math.ceil(typeBuf.length / 24))
        assistantMsg.content += typeBuf.slice(0, step)
        typeBuf = typeBuf.slice(step)
        scrollToBottom()
      } else {
        clearInterval(typeTimer)
        typeTimer = null
      }
    }, 16)
  }
  // 思考过程只在后台累积（不打字机、不渲染），流结束才一次性交给 reasoning 折叠区
  let reasoningBuf = ''
  let citeNotes = []
  let aiChanged = false
  try {
    const token = localStorage.getItem('kb_token') || ''
    // 编辑页：优先带本地未保存的暂存草稿，让 AI 知道最新修改（比数据库已保存内容新）
    let draftContent
    if (pageInfo.value.kind === 'editor' && pageInfo.value.note_id) {
      try {
        const d = JSON.parse(localStorage.getItem('zhiyu_draft_' + pageInfo.value.note_id) || 'null')
        if (d && d.content) draftContent = d.content
      } catch (e) {}
    }
    abortCtl = new AbortController()
    const resp = await fetch('/api/ai/chat', {
      method: 'POST',
      signal: abortCtl.signal,
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
      body: JSON.stringify({
        question: text,
        stream: true,
        // 图片走 JSON（优先，不用 multipart）：1 张用 image，2-3 张用 images 数组
        ...(images.length === 1 ? { image: images[0] } : images.length > 1 ? { images } : {}),
        page: pageInfo.value.kind,
        note_id: pageInfo.value.note_id || undefined,
        note_slug: pageInfo.value.note_slug || undefined,
        note_key: pageInfo.value.note_key || undefined,
        draft_content: draftContent,
        history: messages.value.slice(-7, -1).filter(m => !m.stream && m.role !== 'sys').map(m => ({ role: m.role, content: m.content })),
      }),
    })
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}))
      if (resp.status === 402) assistantMsg.content = tr('免费额度已用完，可去知屿币商城兑换 AI 次数。')
      else if (resp.status === 401) assistantMsg.content = tr('登录已过期，请重新登录后再问。')
      else assistantMsg.content = (typeof err.error === 'string' && err.error) || tr('AI 这会儿没答上来，请稍后再试。')
      assistantMsg.failed = resp.status !== 402 && resp.status !== 400
      assistantMsg.stream = false
      scrollToBottom()
    } else {
      const reader = resp.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let buf = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const parts = buf.split('\n\n')
        buf = parts.pop()
        for (const part of parts) {
          const line = part.split('\n').find(l => l.startsWith('data:'))
          if (!line) continue
          const raw = line.slice(5).trim()
          if (!raw || raw === '[DONE]') continue
          try {
            const obj = JSON.parse(raw)
            if (obj.reasoning) {
              // 思考内容只进后台缓冲，不渲染、不打字机
              reasoningBuf += obj.reasoning
            } else if (obj.delta) {
              typeBuf += obj.delta
              startType()
            } else if (obj.note_draft) {
              // 模型决定出草稿卡：正文进 draft，气泡只留它的一句收尾
              assistantMsg.draft = obj.note_draft
              assistantMsg.fileCard = true
            } else if (obj.confirm_required) {
              // 破坏性工具被挂起：出确认卡，用户点了才调 tool-confirm 真执行
              assistantMsg.confirmReq = obj.confirm_required
            } else if (obj.question_drafts) {
              assistantMsg.questionDrafts = obj.question_drafts.items || obj.question_drafts || []
            } else if (obj.tool_call) {
              // 工具调用细节不展示（既定形态），只等正文与依据
            } else if (obj.error) {
              assistantMsg.failed = true
              if (!assistantMsg.content && !typeBuf) typeBuf += tr('AI 这会儿没答上来，请稍后再试。')
            } else if (obj.action) {
              // AI 工具触发的前端动作：跳转页面 / 新建笔记
              const a = obj.action
              if (a.type === 'navigate' && a.to) {
                router.push(a.to)
              }
            } else if (obj.done) {
              // 依据只认后端真引用 citations（服务端判定真用到的笔记）；
              // context_notes 是检索捞到的候选，不摊出来、不当依据挂
              citeNotes = obj.citations || []
              // AI 通过工具改了笔记/存了草稿 → 通知当前页面刷新
              if (obj.changed) {
                aiChanged = true
                window.dispatchEvent(new CustomEvent('zhiyu:ai-changed'))
                if (pageInfo.value.kind === 'docs-reader') toast.success(tr('AI 已修改笔记，正在刷新…'))
              }
            }
          } catch (e) { /* 忽略坏帧 */ }
        }
      }
      // 流结束：等正文打字机把残余 typeBuf 输出完（自然收尾），超时/异常才兜底补齐，保证 content 完整。
      // 思考内容此时才一次性交给 reasoning 折叠区（默认合上，reasoningOpen 保持 false）
      const tWait0 = Date.now()
      while (typeBuf && Date.now() - tWait0 < 10000) {
        await new Promise(r => setTimeout(r, 20))
      }
      flushType()
      if (reasoningBuf) { assistantMsg.reasoning = reasoningBuf; reasoningBuf = '' }
      assistantMsg.stream = false
      // 思考识别：DeepSeek-chat 的思考是 content 开头的叙述段（无 reasoning_content 字段），
      // 把开头「我来/我先/根据/用户要求/需要/好的/接下来/这是插入…」等思考口吻的段落挪进 reasoning 折叠框
      if (!assistantMsg.reasoning) {
        const c = (assistantMsg.content || '').trim()
        const thinkRe = /^(?:用户要求|我先(?:查|看|读|检索|检查|确认)|我(?:检查|读取|看了|已经(?:查|读|看|检索))|这是(?:插入|修改|新增))/m
        const m = c.match(thinkRe)
        if (m) {
          // 思考段 = 从开头到第一个"正文转折"（空行+标题/代码块/【知屿操作】之前）
          const cut = c.search(/\n\s*(?:#{1,4}\s|```|【知屿操作|>|[-*] )/)
          const sep = cut > 0 ? cut : c.length
          const thinkText = c.slice(0, sep).trim()
          const rest = c.slice(sep).trim()
          if (thinkText && rest && thinkText.length < rest.length) {
            assistantMsg.reasoning = thinkText
            assistantMsg.content = rest
          }
        }
      }
      // 动作按钮：检索到的笔记可打开 + 页面能力 + 生成内容可存为笔记
      const acts = []
      assistantMsg.citations = citeNotes
      assistantMsg.cites = citationLine(citeNotes)
      const lastUser = [...messages.value].reverse().find(m => m.role === 'user')
      const intent = lastUser ? (lastUser.content || '') : ''
      // 意图交模型自己判断（2026-12-29 真 agent）：前端不按措辞正则
      // 猜诊断/写入/插入/修改，只认模型声明与工具结果。
      if (pageInfo.value.kind === 'editor') {
        // AI 声明改标题（【知屿标题：新标题】）→ 通知编辑页填入标题输入框
        const aiTitle = (assistantMsg.content.match(/【知屿标题[:：]\s*(.+?)】/) || [])[1]?.trim()
        if (aiTitle) {
          window.dispatchEvent(new CustomEvent('zhiyu:ai-title', { detail: { title: aiTitle } }))
        }
        const op = (assistantMsg.content.match(/【知屿操作[:：](.+?)】/) || [])[1]?.trim()
        const aiText = (assistantMsg.content || '').trim()
        if (aiChanged) {
          // AI 用了工具（存草稿/改笔记）→ 自动弹红绿 diff，不追加不跳转
          window.dispatchEvent(new CustomEvent('zhiyu:ai-diff', { detail: { fromDraft: true } }))
        } else if (op === '插入' && aiText) {
          // 插入也走红绿 diff 预览（不直接写正文）：用户在编辑区确认后才应用，避免误插到末尾
          window.dispatchEvent(new CustomEvent('zhiyu:ai-diff', { detail: { suggestion: assistantMsg.content, insert: true } }))
        } else if (op === '修改') {
          window.dispatchEvent(new CustomEvent('zhiyu:ai-diff', {
            detail: aiChanged ? { fromDraft: true } : { suggestion: assistantMsg.content },
          }))
        }
        // op === '回答' → 无操作，正常显示
      }
      // 阅览室：按钮选择权交给 AI——按回复末尾【知屿应用：xxx】声明决定显示哪个按钮；AI 未声明才用意图兜底
      if (pageInfo.value.kind === 'docs-reader') {
        const meta = (assistantMsg.content.match(/【知屿应用[:：](.+?)】/) || [])[1]?.trim()
        // 局部替换：AI 输出了「原内容/新内容」结构 → 精确定位替换后进编辑页
        const om = assistantMsg.content.match(/【原内容】\n([\s\S]*?)【新内容】\n([\s\S]*)$/)
        if (meta === '局部替换' && om && om[1].trim() && om[2].trim()) {
          const replacement = om[2].replace(/【知屿应用[:：][^】]*】/g, '').trim()
          if (replacement) {
            window.dispatchEvent(new CustomEvent('zhiyu:ai-local-edit', { detail: { original: om[1].trim(), replacement } }))
          }
        } else if (/^#{1,6}\s/.test(assistantMsg.content.trim())) {
          // AI 输出了笔记内容（整篇或片段，无论是否带声明）→ 自动进编辑页预览，AI 自己判断，无需用户触发
          window.dispatchEvent(new CustomEvent('zhiyu:ai-goto-edit', { detail: { text: assistantMsg.content.replace(/【知屿应用[:：][^】]*】/g, '').trim() } }))
        } else if (meta === '追加到末尾') acts.push({ type: 'insert-doc', icon: 'download', label: tr('追加到末尾') })
      }
      // 声明行是给系统的指令，从用户看到的回复里去掉
      assistantMsg.content = assistantMsg.content.replace(/【知屿应用[:：][^】]*】/g, '').replace(/【知屿操作[:：][^】]*】/g, '').replace(/【知屿标题[:：][^】]*】/g, '').trim()
      if (!assistantMsg.content.trim() && !assistantMsg.draft && !assistantMsg.confirmReq && !assistantMsg.questionDrafts?.length) {
        assistantMsg.content = tr('AI 这会儿没答上来，请稍后再试。')
        assistantMsg.failed = true
      }
      // 存为笔记只跟模型出的草稿卡走（2026-12-29 复走：此前每条回答
      // 都常驻挂「存为笔记」，问「你会做什么」也挂，控件堆叠且回潮
      // yao 定案——普通问答只给回答，想存说一声模型出卡确认）。
      // aiChanged（AI 已通过 save_draft/write_note 存草稿/改笔记）时
      // 也不再弹：内容已进草稿，再存会误存成新笔记（脏数据）。
      if (assistantMsg.draft && !aiChanged) {
        acts.push({ type: 'save-note', icon: 'download', label: tr('存为笔记') })
      }
      // 正在编辑 / 正在阅读某篇具体笔记时，AI 内容可插入当前笔记
      if (!aiChanged && (assistantMsg.content || '').trim()) {
        if (pageInfo.value.kind === 'editor') acts.push({ type: 'insert', icon: 'download', label: tr('插入正文') })
        if (pageInfo.value.kind === 'note-reader') acts.push({ type: 'insert', icon: 'download', label: tr('插入笔记') })
      }
      // AI 已通过工具改了笔记/存草稿 → 任何页面都提供「去编辑页查看红绿 diff」入口
      if (aiChanged) {
        acts.push({ type: 'goto-edit-current', icon: 'pen', label: tr('去编辑页查看修改') })
      }
      if (pageInfo.value.kind === 'note-reader') acts.push({ type: 'comment', icon: 'chat', label: tr('写评论') })
      assistantMsg.actions = acts
      scrollToBottom()
    }
  } catch (e) {
    if (reasoningBuf) { assistantMsg.reasoning = reasoningBuf; reasoningBuf = '' }
    if (e && e.name === 'AbortError') {
      // 用户主动停止：请求已真断；未显示的缓冲直接丢弃（不整段倒出来），
      // 已出的正文保留，明说已停止，不算失败。文件卡靠状态行明说，
      // 不把「（已停止）」写进长文正文（免得存笔记/复制带上）。
      if (typeTimer) { clearInterval(typeTimer); typeTimer = null }
      typeBuf = ''
      assistantMsg.stopped = true
      if (!assistantMsg.fileCard) {
        assistantMsg.content = (assistantMsg.content || '').trim()
          ? assistantMsg.content + tr('\n\n（已停止）') : tr('已停止。')
      }
    } else {
      flushType()
      assistantMsg.failed = true
      if (!assistantMsg.fileCard) {
        assistantMsg.content = (assistantMsg.content || '').trim()
          ? assistantMsg.content + tr('\n\n（回答中断，可点重试）')
          : tr('网络不通，AI 没答上来，可点重试。')
      }
    }
    assistantMsg.stream = false
    scrollToBottom()
  }
  abortCtl = null
  thinking.value = false
  // 刷新额度
  loadQuota()
}

// ── 每条 AI 回答的操作（P1-16）：复制 / 重新生成 / 点赞 ──
// 该条回答前面有没有用户提问（欢迎语没有，操作按钮不显示）
const hasPrevUser = (i) => {
  for (let j = i - 1; j >= 0; j--) if (messages.value[j].role === 'user') return true
  return false
}
const copyMsg = async (m) => {
  // 文件卡复制全文，不是气泡里那句收尾
  let text = m.draft ? draftContent(m) : (m.content || '')
  if (m.html) {
    const d = document.createElement('div')
    d.innerHTML = text
    text = d.textContent || ''
  }
  try {
    await navigator.clipboard.writeText(text)
  } catch (e) {
    // 剪贴板 API 不可用（非安全上下文等）→ 兜底 textarea 复制
    const ta = document.createElement('textarea')
    ta.value = text
    document.body.appendChild(ta)
    ta.select()
    try { document.execCommand('copy') } catch (e2) {}
    ta.remove()
  }
  m.copied = true
  toast.success(tr('已复制'))
  setTimeout(() => { m.copied = false }, 1500)
}
const regenerate = (m) => {
  if (thinking.value) return
  const idx = messages.value.indexOf(m)
  if (idx < 0) return
  let userIdx = -1
  for (let j = idx - 1; j >= 0; j--) { if (messages.value[j].role === 'user') { userIdx = j; break } }
  if (userIdx < 0) return
  const q = messages.value[userIdx].content
  const imgs = messages.value[userIdx].images || []
  // 截断到该条用户提问（含），删掉这条回答及之后内容，再用同一问题重新提问（不重复追加用户消息）；
  // 带图提问把原图一起重发，不然重新生成是瞎答
  setMessages(messages.value.slice(0, userIdx + 1))
  askQuestion(q, imgs)
}

// ── 导出对话（批次12-任务13）：当前会话导出成 .md 文件下载 ──
const exportChat = () => {
  if (!hasUserMessage.value) return
  const pad = (n) => String(n).padStart(2, '0')
  const now = new Date()
  const dateStr = now.getFullYear() + '-' + pad(now.getMonth() + 1) + '-' + pad(now.getDate())
  const timeStr = dateStr + ' ' + pad(now.getHours()) + ':' + pad(now.getMinutes())
  // 系统声明行（【知屿操作/应用/标题】）是指令，不进导出文件
  const stripMeta = (t) => String(t || '')
    .replace(/【知屿应用[:：][^】]*】/g, '')
    .replace(/【知屿操作[:：][^】]*】/g, '')
    .replace(/【知屿标题[:：][^】]*】/g, '').trim()
  // html:true 的消息是后端直接给的富文本，转纯文本再导出
  const stripHtml = (html) => {
    const d = document.createElement('div')
    d.innerHTML = html
    return (d.textContent || '').trim()
  }
  const lines = [tr('# 知屿 AI 对话'), '', tr('导出时间：') + timeStr, '']
  for (let i = 0; i < messages.value.length; i++) {
    const m = messages.value[i]
    if (m.role === 'user') {
      lines.push(tr('## 你'), '', (m.content || '').trim(), '')
    } else if (m.role === 'assistant' && m.content && !m.stream && hasPrevUser(i)) {
      // 欢迎语（前面没有用户提问）不导出
      const text = stripMeta(m.draft ? m.draft.content : (m.html ? stripHtml(m.content) : m.content))
      if (!text) continue
      if (m.reasoning) {
        lines.push(tr('> 思考：') + String(m.reasoning).trim().split('\n').join('\n> '), '')
      }
      lines.push(tr('## 知屿 AI'), '', text, '')
      lines.push('---', '')
    }
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'zhiyu-ai-chat-' + dateStr + '.md'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  toast.success(tr('对话已导出为 Markdown'))
}

// 拉取 AI 次数（已用/总额）
const loadQuota = async () => {
  try {
    const t = await api.get('/user/today')
    quota.value = { used: t.data.ai_used, quota: t.data.ai_quota }
  } catch (e) { /* 忽略 */ }
}

// 动作按钮点击：打开笔记 / 插入编辑器正文 / 填入评论框
const runAction = async (act) => {
  const msg = messages.value.find(m => m.actions && m.actions.includes(act))
  if (act.type === 'goto-edit-current') {
    // 阅览室：AI 已改当前笔记 → 跳到编辑页看红绿 diff（由 Docs.vue 用当前文档 id 处理）
    window.dispatchEvent(new CustomEvent('zhiyu:ai-goto-current-edit'))
    return
  }
  if (act.type === 'open') {
    // 阅览室：就地打开对应笔记（切到当前阅览室的该篇），不跳笔记广场
    if (pageInfo.value.kind === 'docs-reader') {
      window.dispatchEvent(new CustomEvent('zhiyu:ai-open-note', { detail: { id: act.id, public_id: act.public_id } }))
      return
    }
    router.push('/zhiyu/notes/' + (act.public_id || act.id))
    return
  }
  if (act.type === 'insert' || act.type === 'insert-doc') {
    const text = (msg?.content || '').replace(/^```(?:markdown)?\s*/m, '').replace(/\s*```$/, '').trim()
    // 不在这里报成功：成没成、去哪确认由监听页面如实提示
    // （此前无条件弹「已插入」，阅览室无人监听时是假成功）
    window.dispatchEvent(new CustomEvent('zhiyu:ai-insert', { detail: { text } }))
    return
  }
  if (act.type === 'save-note') {
    // 剥离 AI 回复中的对话性叙述（"我注意到…你看要不要…回复「新建」即可"），只存真正的正文
    let text = (msg?.draft?.content || msg?.content || '').replace(/^```(?:markdown)?\s*/m, '').replace(/\s*```$/, '').trim()
    // 先补一个换行再剥离：剥离规则要求行尾有换行，而正文进这里前已被 trim，最后一行没有换行——
    // 否则结尾那句客套话（如“你可以选择继续或者重来”）永远剥不掉，会跟着存进笔记
    text = (text + '\n')
      .replace(/^(我(?:注意到|查看|看了|发现)|根据|你(?:提到|说|想要)|这是(?:给|在)[^\n]*)[^\n]*\n+/g, '')
      .replace(/(?:你看|你觉得|你想|要不要|是否要|回复「|请(?:告诉|回复|选择)|你可以选择|需要我)[^\n]*\n+/g, '')
      .replace(/^\s*(新建|确定|还是|或者|告诉|请回复)[：:][^\n]*\n+/g, '')
      .trim()
    // 标题优先级：① 正在总结/来源笔记的标题（在读/在编某篇笔记时用它，如“总结《三角函数》的要点”就存成《三角函数》，而不是“AI 笔记”）；
    // ② 正文第一个 Markdown 标题行；③ 剥离对话性叙述后的正文首句；④ 剥离后为空时用剥离前的原文首句；
    // ⑤ 实在都没有才用用户的问题当标题。永远不用“AI 笔记”这种无意义名字，也绝不发空标题。
    const firstLine = (t) => String(t || '').split('\n').find((l) => l.trim())?.trim() || ''
    const cleanTitle = (t) => String(t || '')
      .replace(/^#{1,6}\s+/, '').replace(/[*_`]+/g, '').replace(/^\d+[.、]\s*/, '')
      .replace(/[：:。.!！?？、，,；;]+$/g, '').trim()
    const lastUser = [...messages.value].reverse().find((m) => m.role === 'user')
    let title = cleanTitle(msg?.draft?.title || currentNoteTitle.value || editorTitle.value)
    if (!title) title = cleanTitle((text.match(/^#{1,6}\s+(.+)$/m) || [])[1])
    if (!title) title = cleanTitle(firstLine(text)).slice(0, 30)
    if (!title) title = cleanTitle(firstLine(msg?.content)).slice(0, 30)
    if (!title) title = cleanTitle(lastUser?.content).slice(0, 30)
    try {
      // 存为真笔记（AI 专用入口 /api/ai/save-note）：在 docs 表里建一条真正的私密笔记。
      // 确认机制保留：只有用户点了「存为笔记」才调接口，AI 不会自动存；点一次存一篇。
      const res = await api.post('/ai/save-note', { title: title.slice(0, 50), content: text || (msg?.content || '') })
      toast.success(tr('已保存为笔记，可在书房查看'))
      router.push('/zhiyu/edit/' + res.data.id)
    } catch (e) { toast.error(e.response?.data?.error || tr('保存失败')) }
    return
  }
  if (act.type === 'comment') {
    window.dispatchEvent(new CustomEvent('zhiyu:ai-comment', { detail: { text: msg?.content || '' } }))
  }
}

// 非模态侧栏键盘口径：不做强焦点陷阱（Tab 可自然进出），但打开焦点进输入框、
// Esc 先关内层浮层（换形象/会话列表）再关面板，关闭后焦点回 AI 球不丢回 body。
const closePanel = () => { open.value = false }
const onPanelEsc = (e) => {
  if (docMsg.value) { docMsg.value = null; e.stopPropagation(); return }
  if (characterPickerOpen.value) { characterPickerOpen.value = false; e.stopPropagation(); return }
  if (sessionsOpen.value && !props.fullPage) { sessionsOpen.value = false; e.stopPropagation(); return }
  if (!props.fullPage) { e.stopPropagation(); closePanel() }
}
watch(thinking, (v, prev) => {
  if (v && !prev) liveMsg.value = tr('AI 正在思考…')
  else if (!v && prev) liveMsg.value = tr('AI 回答完成')
})
watch(open, (v) => {
  if (v) {
    scrollToBottom()
    if (!props.fullPage) nextTick(() => inputRef.value?.focus({ preventScroll: true }))
  } else if (!props.fullPage) {
    // 球在面板打开时被藏起，关闭后等它重新显示再回焦点
    nextTick(() => document.querySelector('.tball')?.focus({ preventScroll: true }))
  }
  // 通知悬浮球：面板打开时把球藏起来，避免球盖住面板底部的输入框/发送按钮
  window.dispatchEvent(new CustomEvent('zhiyu:ai-panel-state', { detail: { open: v } }))
})
</script>

<style scoped>
/* ── 停靠面板：桌面端 fixed 右侧、全高、纸底、左侧 1px 细线、无圆角、无阴影 ── */
.ai-assistant {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  z-index: 2000;
}

/* ── 整页模式（移动端 /ai）：整屏铺满，只避让手机状态栏与底部手势条 ── */
.ai-assistant.is-page { position: static; z-index: 1; }
.ai-assistant.is-page .ai-panel {
  position: fixed;
  left: 0; right: 0;
  top: 0;
  bottom: 0;
  width: auto;
  height: auto;
  max-height: none;
  border-radius: 0;
  border: none;
  /* 不避让任何导航栏（/ai 页全局栏已隐藏），只避让系统状态栏与手势条 */
  padding-top: env(safe-area-inset-top, 0px);
  padding-bottom: env(safe-area-inset-bottom, 0px);
  box-sizing: border-box;
}
.ai-header-right { display: flex; align-items: center; gap: 6px; }

.ai-panel {
  position: absolute;
  right: 0;
  top: 0;
  bottom: 0;
  width: min(400px, 100vw);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--bg);
  border: none;
  border-left: 1px solid var(--border);
  border-radius: 0;
  box-shadow: none;
}

/* 移动端：AI 面板全屏 sheet（浮窗模式下也铺满，不再跟随悬浮球定位）
   注意：/ai 整页模式的样式写在前面且更具体（.ai-assistant.is-page .ai-panel），不受此处影响 */
@media (max-width: 900px) {
  .ai-assistant:not(.is-page) { position: static; }
  .ai-assistant:not(.is-page) .ai-panel {
    position: fixed;
    left: 0; right: 0;
    top: 0;
    bottom: 0;
    width: auto;
    border-left: none;
    /* 根因修复（批次12-任务8）：≤900px 时外层 .ai-assistant 被置为 static，
       它身上的 z-index:2000 随之失效（z-index 只对定位元素生效），而面板本身
       没有 z-index，在根层叠上下文里是 z-auto，与带 z-index:1 的 .app-shell
       （AppShell.vue）同层比较时按 DOM 顺序应居上——但 .app-shell 是
       position:relative + z-index:1 的层叠上下文，整块（含设置页）都压在
       z-auto 的面板上面，于是面板全屏铺开了却被设置页内容盖住。
       给面板自己 z-index:2000，让它回到 .app-shell 之上。 */
    z-index: 2000;
    padding-top: env(safe-area-inset-top, 0px);
    padding-bottom: env(safe-area-inset-bottom, 0px);
    box-sizing: border-box;
  }
}

/* ── 顶栏：纸底 + 「屿」印 + 衬线标题，底部细线分隔（无拖拽） ── */
.ai-header {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  border-bottom: 1px solid var(--border);
  background: var(--bg);
}
/* 换形象浮层：贴在面板头下方，右对齐 */
.ai-char-pop {
  position: absolute;
  top: calc(100% + 8px);
  right: 12px;
  z-index: 120;
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: var(--sp-3) 14px 14px;
  box-shadow: 0 8px 28px rgba(60, 40, 20, .18);
}
.ai-char-pop-title { font-size: 12.5px; color: var(--text2); margin-bottom: 10px; }
.ai-header-left { display: flex; align-items: center; gap: 10px; }
.ai-avatar {
  width: 34px; height: 34px;
  border-radius: var(--r-md);
  background: linear-gradient(135deg, var(--brand-1), var(--brand-2));
  display: flex; align-items: center; justify-content: center;
  font-size: var(--fs-xl);
}
.ai-title { font-family: var(--font-display); font-weight: var(--fw-bold); font-size: 16px; color: var(--text1); letter-spacing: .02em; }
.ai-status { font-size: var(--fs-sm); color: var(--text2); display: flex; align-items: center; gap: 5px; }
.status-dot {
  width: 7px; height: 7px; border-radius: 50%;
  background: var(--text2);
  box-shadow: none;
}
.status-dot.on {
  background: var(--brand-1);
  box-shadow: 0 0 6px color-mix(in srgb, var(--brand-1) 60%, transparent);
}
.quota-tag {
  font-size: var(--fs-xs);
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--btn-bg);
  border: 1px solid var(--border);
}
.ai-close {
  border: none; background: transparent; color: var(--text2);
  font-size: var(--fs-base); cursor: pointer; padding: 6px; min-width: 40px; min-height: 40px;
  border-radius: var(--r-sm); display: inline-flex; align-items: center; justify-content: center;
}
.ai-close .app-ic { width: 15px; height: 15px; }
.ai-close:hover { background: var(--btn-bg-hover); color: var(--text1); }
.ai-close:disabled { opacity: .35; cursor: default; }
.ai-close:disabled:hover { background: transparent; color: var(--text2); }

/* ── 消息区：无气泡。用户提问 = 衬线引用块；AI 回答 = 疏朗正文段落 ── */
.ai-net-err { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin: 10px 14px 0; padding: 8px 12px; border: 1px solid var(--border); border-radius: 12px; background: var(--btn-bg); color: var(--text1); font-size: 13px; }
.ai-net-retry { min-height: 40px; padding: 6px 16px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--brand-1); font-weight: var(--fw-bold); cursor: pointer; font-family: inherit; flex-shrink: 0; }
.ai-messages {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  background: var(--bg);
}
.ai-msg { display: flex; flex-direction: column; align-items: stretch; }

/* 用户提问：左侧铜棕细线 + 衬线字 */
.ai-user-q {
  font-family: var(--font-display);
  font-size: 15px;
  font-weight: var(--fw-bold);
  line-height: 1.6;
  color: var(--text1);
  border-left: 2px solid var(--brand-1);
  padding: 2px 0 2px 14px;
  margin: 2px 0;
  white-space: pre-wrap;
  word-break: break-word;
}

/* AI 回答：疏朗正文，合理行距与行宽 */
.ai-answer {
  font-size: 14.5px;
  line-height: 1.75;
  color: var(--text1);
  word-break: break-word;
}
.ai-answer :deep(p) { margin: 0 0 var(--sp-3); }
.ai-answer :deep(p:last-child) { margin-bottom: 0; }
.ai-answer :deep(h1), .ai-answer :deep(h2), .ai-answer :deep(h3), .ai-answer :deep(h4) {
  font-family: var(--font-display);
  color: var(--text1);
  line-height: 1.4;
  margin: 14px 0 var(--sp-2);
}
.ai-answer :deep(h1) { font-size: 18px; }
.ai-answer :deep(h2) { font-size: 16.5px; }
.ai-answer :deep(h3), .ai-answer :deep(h4) { font-size: var(--fs-base); }
.ai-answer :deep(code) {
  background: color-mix(in srgb, var(--text1) 7%, transparent);
  border: 1px solid var(--hairline, var(--border));
  border-radius: var(--r-xs);
  padding: 1px 5px;
  font-size: 12.5px;
}
.ai-answer :deep(pre) {
  background: var(--bg-soft);
  border: 1px solid var(--border);
  border-radius: var(--r-sm);
  padding: var(--sp-3) 14px;
  overflow-x: auto;
  margin: 10px 0;
}
.ai-answer :deep(pre code) { background: none; border: none; padding: 0; font-size: 12.5px; }
.ai-answer :deep(blockquote) {
  margin: 10px 0;
  padding: 2px 0 2px var(--sp-3);
  border-left: 2px solid var(--brand-1);
  color: var(--text2);
}
.ai-answer :deep(ul), .ai-answer :deep(ol) {
  padding-left: 20px; margin: var(--sp-2) 0;
}
.ai-answer :deep(li) { margin-bottom: var(--sp-1); }
.ai-answer :deep(a) { color: var(--brand-1); }
.ai-answer :deep(hr) { border: none; border-top: 1px solid var(--border); margin: var(--sp-4) 0; }
.ai-answer :deep(table) { border-collapse: collapse; margin: 10px 0; font-size: var(--fs-md); display: block; overflow-x: auto; }
.ai-answer :deep(th), .ai-answer :deep(td) { border: 1px solid var(--border); padding: 6px 10px; text-align: left; min-width: 5em; }
/* 对话内图片限宽，避免撑满面板 */
.ai-answer :deep(img) {
  max-width: min(280px, 100%) !important;
  width: auto !important;
  height: auto !important;
  max-height: 280px;
  object-fit: contain;
  display: block;
  margin: var(--sp-2) auto;
  border-radius: var(--r-sm);
}
/* 流式中的纯文本：与正文同款排版（不再是等宽字体） */
.ai-answer.ai-streaming { white-space: pre-wrap; }
.ai-confirm-card, .ai-qdraft-card { border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; margin-top: 8px; }
.ai-confirm-card p, .ai-qdraft-card p { margin: 0 0 8px; }
.ai-qdraft { display: flex; flex-direction: column; gap: 2px; padding: 6px 0; border-bottom: 1px solid var(--border); overflow-wrap: anywhere; }
.ai-qdraft-ans { color: var(--text2); font-size: var(--fs-sm); }
/* 水墨晕染：新块从淡+糊渐显到实，像墨在纸上洇开 */
@keyframes ai-ink-in {
  from { opacity: 0; filter: blur(5px); }
  to { opacity: 1; filter: blur(0); }
}
.ai-ink-chunk { animation: ai-ink-in 520ms var(--ease-out) both; }

/* 思考中：简洁的“正在思考…”状态（思考内容不裸露） */
.ai-thinking {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
  color: var(--text2);
  font-size: 12.5px;
}
.ai-thinking-ico { display: inline-flex; color: var(--brand-1); animation: think-pulse 1.4s ease-in-out infinite; }
.ai-thinking-ico .app-ic { width: 14px; height: 14px; }
@keyframes think-pulse { 0%, 100% { opacity: .45; } 50% { opacity: 1; } }
/* 思考过程：细线 + 小字，不再是虚线圆角框 */
.ai-reasoning {
  width: 100%;
  margin-bottom: var(--sp-1);
}
.ai-reasoning-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
  min-height: 40px;
  border: none;
  background: transparent;
  color: var(--text2);
  font-size: var(--fs-sm);
  cursor: pointer;
  transition: color .2s;
}
.ai-reasoning-toggle:hover { color: var(--brand-1); }
.ai-reasoning-dot { font-size: var(--fs-md); display: inline-flex; color: var(--brand-1); }
.ai-reasoning-dot .app-ic { width: 14px; height: 14px; }
.ai-reasoning-arrow { font-size: 10px; }
.ai-reasoning-body {
  margin-top: 6px;
  padding: var(--sp-1) 0 var(--sp-1) var(--sp-3);
  border-left: 2px solid var(--border);
  color: var(--text2);
  font-size: 12.5px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
}
.ai-cite-line { font-size: 12.5px; color: var(--text2); margin: var(--sp-1) 0 var(--sp-2); }
.ai-cite { border: none; background: transparent; color: var(--brand-1); cursor: pointer; font-size: 12.5px; padding: 0 2px; font-family: inherit; }
.ai-cite:hover { text-decoration: underline; }
.ai-rename-input { width: 100%; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 6px; padding: 3px 8px; font-size: var(--fs-sm); font-family: inherit; box-sizing: border-box; }
/* 快捷操作：纸面描边小钮（无渐变） */
.ai-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.ai-act {
  padding: 6px 13px; min-height: 40px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--btn-border);
  background: transparent;
  color: var(--brand-1); font-size: 12.5px;
  transition: all .15s; display: inline-flex; align-items: center; gap: 5px;
}
.ai-act .app-ic { width: 14px; height: 14px; }
.ai-act:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
/* ── 开场推荐：索引行（细线分隔的条目，无灰色方块卡片） ── */
.ai-suggest {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 4px 16px 10px;
  border-top: 1px solid var(--border);
  background: var(--bg);
}
.ai-suggest-label {
  font-size: var(--fs-xs);
  letter-spacing: .14em;
  color: var(--text2);
  padding: 10px 0 2px;
}
.ai-index-row {
  display: flex;
  gap: 10px;
  width: 100%;
  padding: 10px 0;
  min-height: 40px;
  border: none;
  border-bottom: 1px solid var(--hairline, var(--border));
  background: transparent;
  cursor: pointer;
  text-align: left;
}
.ai-index-row:last-child { border-bottom: none; }
.ai-index-ico {
  flex-shrink: 0;
  width: 18px;
  margin-top: 3px;
  color: var(--brand-1);
  display: inline-flex;
}
.ai-index-ico .app-ic { width: 16px; height: 16px; }
.ai-index-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ai-index-act { font-size: var(--fs-xs); font-weight: var(--fw-bold); color: var(--brand-1); letter-spacing: .04em; }
.ai-index-title {
  font-family: var(--font-display);
  font-size: var(--fs-base);
  font-weight: var(--fw-bold);
  color: var(--text1);
  line-height: 1.4;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  transition: color .15s;
}
.ai-index-row:hover .ai-index-title { color: var(--brand-1); }
.ai-index-desc {
  font-size: var(--fs-sm);
  color: var(--text2);
  line-height: 1.55;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
}
.ai-chip {
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text1);
  font-size: 12.5px;
  padding: 7px var(--sp-3);
  min-height: 40px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 0.2s;
  align-self: flex-start;
  margin-top: 6px;
}
.ai-chip:hover {
  border-color: var(--brand-1);
  color: var(--brand-1);
}

/* ── 用户消息里的图片（批次12-任务5）：缩略图排在问题文字上方 ── */
.ai-user-imgs { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin: 2px 0 var(--sp-2); }
.ai-user-imgs img {
  max-width: min(200px, 100%);
  max-height: 160px;
  border-radius: var(--r-sm);
  border: 1px solid var(--border);
  object-fit: contain;
  background: var(--bg-soft);
}

/* ── 待发送图片预览（批次12-任务5）：输入框上方一排小缩略图，可逐张移除 ── */
.ai-pending-imgs {
  display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-2);
  padding: 8px var(--sp-4) 0;
  background: var(--bg);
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
/* 图片上传按钮：输入框左侧的幽灵圆钮（暖纸风格，线条图标，不用 emoji） */
.ai-img-btn {
  flex-shrink: 0;
  width: 40px; height: 40px; border-radius: 10px;
  border: 1px solid var(--border); background: transparent;
  color: var(--text2); cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center;
}
.ai-img-btn .app-ic { width: 18px; height: 18px; }
.ai-img-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.ai-img-btn:disabled { opacity: .45; cursor: not-allowed; }

.ai-footer {
  display: flex;
  align-items: flex-end;
  gap: var(--sp-2);
  padding: 10px var(--sp-4);
  border-top: 1px solid var(--border);
  background: var(--bg);
}
.ai-input {
  flex: 1;
  resize: none;
  font-family: inherit;
  line-height: 1.55;
  max-height: 120px;
  overflow-y: auto;
  box-sizing: border-box;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 9px 12px;
  min-height: 40px;
  font-size: 14px;
  background: var(--card-bg);
  color: var(--text1);
  outline: none;
  transition: border-color 0.2s;
}
.ai-input:focus { border-color: var(--brand-1); outline: none; box-shadow: none; }
.ai-input::placeholder { color: var(--text2); }
.ai-sr-live { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.ai-send {
  border: none;
  border-radius: 10px;
  padding: 9px 16px;
  min-height: 40px;
  font-size: 14px;
  font-weight: var(--fw-semi);
  cursor: pointer;
  background: var(--brand-1);
  color: #fff;
  transition: opacity 0.2s;
}
.ai-send:hover { background: var(--brand-2); }
.ai-send:disabled { opacity: 0.45; cursor: not-allowed; }

/* ── 聊天列：平时不生成盒子（子元素直接参与面板的纵向布局）；整页宽屏时才成为独立列 ── */
.ai-chat { display: contents; }

/* ── 会话历史（P1-16）：浮窗/窄屏为左侧滑出的抽屉；整页宽屏为常驻左栏 ── */
.ai-sessions {
  position: absolute;
  left: 0; top: 0; bottom: 0;
  width: min(300px, 86%);
  z-index: 6;
  display: flex; flex-direction: column;
  background: var(--bg);
  border-right: 1px solid var(--border);
}
/* 浮窗（400px 窄面板）：抽屉铺满整个面板，不留一截聊天露在外面 */
.ai-assistant:not(.is-page) .ai-sessions { width: 100%; }
.ai-sessions-head { display: flex; align-items: center; justify-content: space-between; padding: 10px var(--sp-4) 6px; }
.ai-sessions-title { font-family: var(--font-display); font-weight: var(--fw-bold); font-size: 15px; color: var(--text1); }
.ai-sessions-new {
  margin: 0 var(--sp-4) 8px; padding: 8px 0; min-height: 40px; border-radius: 10px; cursor: pointer;
  border: 1px solid var(--btn-border); background: transparent; color: var(--brand-1);
  font-size: 13.5px; font-weight: var(--fw-semi);
}
.ai-sessions-new:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }
.ai-sessions-new:disabled { opacity: .45; cursor: not-allowed; }
.ai-sessions-list { flex: 1; overflow-y: auto; padding: 0 10px var(--sp-3); display: flex; flex-direction: column; gap: 2px; }
.ai-sessions-empty { padding: 14px var(--sp-4); font-size: var(--fs-md); color: var(--text2); text-align: center; }
.ai-session-item {
  display: flex; align-items: center; gap: var(--sp-2); width: 100%;
  box-sizing: border-box;
  padding: 8px 10px; min-height: 40px; border: none; border-left: 2px solid transparent; border-radius: var(--r-sm);
  background: transparent; cursor: pointer; text-align: left;
}
.ai-session-item:hover { background: var(--btn-bg); }
.ai-session-item.active { background: color-mix(in srgb, var(--brand-1) 8%, transparent); border-left-color: var(--brand-1); }
.ai-session-main { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
.ai-session-title { display: block; font-size: 13.5px; color: var(--text1); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ai-session-time { font-size: var(--fs-xs); color: var(--text2); }
.ai-session-del {
  border: none; background: transparent; color: var(--text2); cursor: pointer;
  padding: var(--sp-1); min-width: 40px; min-height: 40px; justify-content: center; align-items: center; border-radius: 6px; display: inline-flex; flex-shrink: 0;
}
.ai-session-del:hover { color: #b4442c; background: var(--btn-bg); }
.ai-session-del .app-ic { width: 13px; height: 13px; }

/* ── 每条 AI 回答的操作：复制 / 重新生成 / 点赞（小字文字钮，无填充） ── */
.ai-msg-ops { display: flex; gap: 2px; margin-top: 4px; }
.ai-op {
  display: inline-flex; align-items: center; gap: var(--sp-1);
  padding: 5px var(--sp-2); min-height: 40px; border: none; border-radius: 7px;
  background: transparent; color: var(--text2); font-size: var(--fs-sm); cursor: pointer;
}
.ai-op .app-ic { width: 13px; height: 13px; }
.ai-op:hover { color: var(--brand-1); background: var(--btn-bg); }
.ai-op:disabled { opacity: .4; cursor: default; }
.ai-op.liked { color: var(--brand-1); }

/* 快捷问题多枚并排：自动换行 */
.ai-chip-row { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: 6px; }
.ai-chip-row .ai-chip { margin-top: 0; }

/* 整页宽屏（≥900px）：会话栏常驻左侧，聊天列占剩余宽度 */
@media (min-width: 900px) {
  .ai-assistant.is-page .ai-panel { flex-direction: row; }
  .ai-assistant.is-page .ai-chat { display: flex; flex-direction: column; flex: 1; min-width: 0; }
  .ai-assistant.is-page .ai-sessions { position: static; width: 280px; flex-shrink: 0; z-index: 1; }
  /* 整页宽屏聊天列限宽居中（2026-12-29 复走：1280 下正文一行拉到
     近千像素没法读）：消息/推荐/待发图/输入栏同宽 860 对齐，
     顶栏标题也跟正文左缘对齐，输入栏仍钉底 */
  .ai-assistant.is-page .ai-header,
  .ai-assistant.is-page .ai-messages,
  .ai-assistant.is-page .ai-suggest,
  .ai-assistant.is-page .ai-pending-imgs,
  .ai-assistant.is-page .ai-footer {
    padding-left: max(16px, calc((100% - 860px) / 2));
    padding-right: max(16px, calc((100% - 860px) / 2));
  }
}

/* 停靠面板：右侧滑入滑出 */
.panel-enter-active, .panel-leave-active { transition: opacity 0.25s ease, transform 0.28s ease; }
.panel-enter-from, .panel-leave-to { opacity: 0; transform: translateX(48px); }
/* 会话抽屉：左侧滑入滑出 */
.drawer-enter-active, .drawer-leave-active { transition: transform 0.25s ease; }
.drawer-enter-from, .drawer-leave-to { transform: translateX(-105%); }
/* ── 长文文件卡 + 整页预览 ── */
.ai-file-card { border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-soft); padding: var(--sp-3); margin: var(--sp-1) 0; max-width: 100%; box-sizing: border-box; }
.ai-file-main { display: flex; gap: var(--sp-3); width: 100%; text-align: left; background: none; border: none; cursor: pointer; padding: 0; font-family: inherit; color: var(--text1); }
.ai-file-ico { flex: none; width: 38px; height: 46px; display: flex; align-items: center; justify-content: center; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg); color: var(--brand-1); }
.ai-file-ico .app-ic { width: 20px; height: 20px; }
.ai-file-text { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.ai-file-title { font-size: var(--fs-base); color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ai-file-excerpt { font-size: var(--fs-sm); color: var(--text2); line-height: 1.55; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.ai-file-status { font-size: var(--fs-xs); color: var(--text2); }
.ai-file-ops { display: flex; flex-wrap: wrap; gap: 6px; margin-top: var(--sp-3); }
.ai-doc-page { position: fixed; inset: 0; z-index: 2100; background: var(--bg); color: var(--text1); display: flex; flex-direction: column; }
.ai-doc-head { display: flex; align-items: center; gap: var(--sp-2); padding: var(--sp-3) max(14px, calc((100% - 760px) / 2)); border-bottom: 1px solid var(--border); flex-wrap: wrap; }
.ai-doc-head-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.ai-doc-title { font-size: 16px; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ai-doc-body { flex: 1; overflow-y: auto; overflow-x: clip; padding: var(--sp-4) 18px calc(var(--sp-4) + env(safe-area-inset-bottom, 0px)); }
.ai-doc-body .ai-answer { max-width: 760px; margin: 0 auto; overflow-wrap: anywhere; }
</style>
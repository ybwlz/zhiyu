<!-- 帮助与反馈（2026-12-26 遗留组）：提交反馈 + 我的反馈（状态/回复可见）。
     网页此前只有官网联系页走邮件，应用内无反馈入口、交了也查不到。 -->
<template>
  <div class="hf-page">
    <div class="hf-head">
      <button class="hf-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="hf-title">{{ $t('帮助与反馈') }}</h1>
    </div>

    <section class="hf-sec">
      <h2>{{ $t('提交反馈') }}</h2>
      <div class="hf-cats">
        <button v-for="c in cats" :key="c.key" type="button" class="hf-chip"
                :class="{ on: category === c.key }" @click="category = c.key">{{ $t(c.label) }}</button>
      </div>
      <textarea v-model="content" class="hf-input" rows="5" maxlength="2000"
                :aria-label="$t('把问题写清楚一点：你在哪个页面、点了什么、看到了什么')" :placeholder="$t('把问题写清楚一点：你在哪个页面、点了什么、看到了什么')"></textarea>
      <div class="hf-count">{{ $t('{n} / 2000 字', { n: content.trim().length }) }}<template v-if="content.trim().length < 2">{{ $t(' · 至少写 2 个字才能提交') }}</template></div>
      <input v-model="contact" class="hf-contact" maxlength="128"
             :aria-label="$t('联系方式（选填，方便我们回你；登录提交也能在下面看回复）')" :placeholder="$t('联系方式（选填，方便我们回你；登录提交也能在下面看回复）')" />
      <div class="hf-actions">
        <span class="hf-hint">{{ auth.isLogin ? $t('提交后能在下面「我的反馈」里看处理状态和回复') : $t('没登录也能提交；登录后提交才能在「我的反馈」里看回复') }}</span>
        <button class="hf-btn primary" type="button" :disabled="!canSubmit || submitting" @click="submit">
          {{ submitting ? $t('提交中…') : $t('提交反馈') }}
        </button>
      </div>
    </section>

    <section class="hf-sec">
      <h2>{{ $t('我的反馈') }}</h2>
      <div v-if="!auth.isLogin" class="hf-tip">
        {{ $t('登录后能看到你提交过的反馈和回复。') }}
        <button class="hf-btn" type="button" @click="$router.push({ path: '/login', query: { redirect: '/zhiyu/help-feedback' } })">{{ $t('去登录') }}</button>
      </div>
      <div v-else-if="mineLoading" class="hf-tip">{{ $t('加载中…') }}</div>
      <div v-else-if="mineError && !mine.length" class="hf-tip">
        {{ $t('我的反馈没加载出来，你交过的反馈还在。') }}
        <button class="hf-btn" type="button" @click="loadMine">{{ $t('重新加载') }}</button>
      </div>
      <div v-else-if="!mine.length" class="hf-tip">{{ $t('还没有提交过反馈，上面写一条试试。') }}</div>
      <div v-if="mineRefreshError" class="hf-tip">
        {{ $t('刷新失败，还是刚才的反馈。') }}
        <button class="hf-btn" type="button" @click="loadMine">{{ $t('再试一次') }}</button>
      </div>
      <div v-for="f in mine" :key="f.id" class="hf-item">
        <div class="hf-item-head">
          <span class="hf-cat">{{ $t(catLabel(f.category)) }}</span>
          <span class="hf-status" :class="f.status">{{ $t(statusLabel(f.status)) }}</span>
          <span class="hf-date">{{ fmtDate(f.created_at) }}</span>
        </div>
        <p class="hf-content">{{ f.content }}</p>
        <p v-if="f.reply" class="hf-reply"><b>{{ $t('回复：') }}</b>{{ f.reply }}</p>
        <p v-else-if="f.status === 'done'" class="hf-noreply">{{ $t('已处理，没有留下文字回复。') }}</p>
      </div>
      <button v-if="hasMore" class="hf-btn hf-more" type="button" :disabled="loadingMore" @click="loadMore">
        {{ loadingMore ? $t('加载中…') : $t('查看更多') }}
      </button>
    </section>

    <section class="hf-sec">
      <h2>{{ $t('常见问题') }}</h2>
      <div v-for="(f, i) in faqs" :key="i" class="hf-faq">
        <button type="button" class="hf-faq-q" @click="openFaq = openFaq === i ? -1 : i">
          <span>{{ $t(f[0]) }}</span><span class="hf-faq-arrow">{{ openFaq === i ? $t('收起') : $t('展开') }}</span>
        </button>
        <p v-if="openFaq === i" class="hf-faq-a">{{ $t(f[1]) }}</p>
      </div>
      <p class="hf-mail">{{ $t('也可以直接写邮件到') }}
        <button type="button" class="hf-mail-btn" @click="copyEmail">{{ contactEmail }}</button>
        <span class="hf-hint">{{ $t('（点一下复制）') }}</span></p>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import { t } from '@/i18n/index.js'

const auth = useAuthStore()
const cats = [
  { key: 'bug', label: '出问题了' },
  { key: 'suggestion', label: '功能建议' },
  { key: 'account', label: '账号问题' },
  { key: 'other', label: '其他' },
]
const DRAFT_KEY = 'zy_feedback_draft'
const category = ref('bug')
const content = ref(localStorage.getItem(DRAFT_KEY) || '')
const contact = ref('')
const contactEmail = ref('505340458@qq.com')
const openFaq = ref(-1)
const faqs = [
  ['笔记写了一半退出，会丢吗？', '不会。新建笔记先进草稿箱，边写边自动保存；改已经发布的笔记改的是副本，点「更新发布」才替换线上那版，不想改了可以丢弃草稿，线上不受影响。'],
  ['合集是什么，怎么把一整套文章发出去？', '同一主题的一批文章攒成一本合集，在广场只占一个入口，点开是目录逐篇读。发整套可以一次多选文件整套上传，或者在「我的合集」里手动挑篇编排。'],
  ['导出笔记失败怎么办？', '先到任务中心看失败原因，点重试就行，不用重新选格式。还不行就从本页提交反馈告诉我们。'],
  ['知屿币怎么赚、能买什么？', '签到、专注、发布笔记、笔记被收藏、达成成就都能赚。在商城里能换 AI 额度、笔记置顶、头像框、主题皮肤和存储扩容。'],
  ['登录老是掉线，或者换了设备？', '登录会自己续期，正常用不会掉。笔记存在账号里，换设备登录同一个账号就能看到，草稿箱里的草稿也会跟着账号走。'],
  ['闪卡是怎么来的，要背什么？', '闪卡只收你自己指定要记的：可以手动建、让 AI 先挑候选你确认了再入库，做错的题也能转成闪卡。没确认的不会进复习队列。'],
]
watch(content, (v) => {
  if (v) localStorage.setItem(DRAFT_KEY, v)
  else localStorage.removeItem(DRAFT_KEY)
})
const submitting = ref(false)
const canSubmit = computed(() => content.value.trim().length >= 2)

const mine = ref([])
const mineLoading = ref(false)
const mineError = ref(false)
const mineRefreshError = ref(false)
const page = ref(1)
const hasMore = ref(false)
const loadingMore = ref(false)

function catLabel(k) { return (cats.find((c) => c.key === k) || {}).label || '其他' }
function statusLabel(s) {
  return { new: '待处理', read: '已看到', done: '已处理', replied: '已回复' }[s] || '处理中'
}
function fmtDate(s) { return s ? String(s).slice(0, 16) : '' }

async function submit() {
  if (!canSubmit.value || submitting.value) return
  submitting.value = true
  try {
    await api.post('/feedback', { category: category.value, content: content.value.trim(), contact: contact.value.trim() })
    content.value = ''
    localStorage.removeItem(DRAFT_KEY)
    toast.success(t('反馈已提交，谢谢你'))
    if (auth.isLogin) loadMine()
  } catch (e) {
    toast.error(e?.response?.data?.error || t('提交失败，写的内容还在，再点一次试试'))
  }
  submitting.value = false
}

async function loadMine() {
  const keepOld = mine.value.length > 0
  if (!keepOld) mineLoading.value = true
  mineError.value = false
  mineRefreshError.value = false
  try {
    const r = await api.get('/feedback/mine', { params: { page: 1, limit: 20 } })
    mine.value = r.data?.items || []
    hasMore.value = !!r.data?.has_more
    page.value = 1
  } catch (e) {
    if (keepOld) mineRefreshError.value = true
    else mineError.value = true
  }
  mineLoading.value = false
}
async function copyEmail() {
  try {
    await navigator.clipboard.writeText(contactEmail.value)
    toast.success(t('邮箱已复制'))
  } catch (e) {
    toast.error(t('没复制上，邮箱是 {email}', { email: contactEmail.value }))
  }
}
async function loadMore() {
  if (loadingMore.value || !hasMore.value) return
  loadingMore.value = true
  try {
    const r = await api.get('/feedback/mine', { params: { page: page.value + 1, limit: 20 } })
    const seen = new Set(mine.value.map((x) => x.id))
    mine.value = mine.value.concat((r.data?.items || []).filter((x) => !seen.has(x.id)))
    hasMore.value = !!r.data?.has_more
    page.value += 1
  } catch (e) {
    toast.error(t('更多反馈没加载出来，再点一次试试'))
  }
  loadingMore.value = false
}
onMounted(async () => {
  if (auth.isLogin) loadMine()
  try {
    const r = await api.get('/feedback/contact-info')
    if (r.data?.contact_email) contactEmail.value = r.data.contact_email
  } catch (e) { /* 拿不到就用默认邮箱，不编 */ }
})
</script>

<style scoped>
.hf-page { padding: var(--page-pad-top) 32px 40px; max-width: 760px; margin: 0 auto; box-sizing: border-box; }
.hf-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.hf-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.hf-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); font-family: var(--font-display); }
.hf-sec { margin-bottom: 20px; }
.hf-sec h2 { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: 0 0 var(--sp-3); }
.hf-cats { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: var(--sp-3); }
.hf-chip { border: 1px solid var(--border); background: transparent; color: var(--text1);
  border-radius: 999px; padding: 7px 16px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.hf-chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.hf-input { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 14px;
  background: transparent; color: var(--text1); padding: 12px 14px; font-size: var(--fs-base);
  font-family: inherit; line-height: 1.6; resize: vertical; }
.hf-actions { display: flex; align-items: center; gap: 12px; margin-top: var(--sp-3); flex-wrap: wrap; }
.hf-hint { flex: 1; min-width: 200px; font-size: var(--fs-xs); color: var(--text2); line-height: 1.6; }
.hf-btn { border: 1px solid var(--border); background: transparent; color: var(--text1);
  border-radius: 999px; padding: 9px 24px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.hf-btn.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.hf-btn:disabled { opacity: .55; cursor: default; }
.hf-more { display: block; margin: 18px auto 0; }
.hf-tip { color: var(--text2); font-size: var(--fs-md); padding: 18px 0; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.hf-item { padding: 10px 4px; border-bottom: 1px solid var(--border); }
.hf-item-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.hf-cat { font-size: 10.5px; font-weight: var(--fw-bold); color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 11%, transparent); border-radius: 999px; padding: 3px 9px; }
.hf-status { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border);
  border-radius: 999px; padding: 2px 10px; }
.hf-status.done { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.hf-date { margin-left: auto; font-size: var(--fs-xs); color: var(--text2); }
.hf-content { margin: 8px 0 0; color: var(--text1); font-size: var(--fs-base); line-height: 1.65; white-space: pre-wrap; word-break: break-word; }
.hf-reply { margin: 8px 0 0; padding: 10px 12px; border-radius: 12px; color: var(--text1);
  background: color-mix(in srgb, var(--brand-1) 8%, transparent); font-size: var(--fs-md); line-height: 1.65; white-space: pre-wrap; }
.hf-noreply { margin: 8px 0 0; font-size: var(--fs-sm); color: var(--text2); }
.hf-count { font-size: var(--fs-xs); color: var(--text2); margin-top: 6px; text-align: right; }
.hf-contact { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 999px;
  background: transparent; color: var(--text1); padding: 10px 16px; font-size: var(--fs-sm);
  font-family: inherit; margin-top: var(--sp-3); min-height: 44px; }
.hf-faq { border-bottom: 1px solid var(--border); }
.hf-faq-q { width: 100%; display: flex; align-items: center; gap: 10px; border: none; background: transparent;
  color: var(--text1); font: inherit; font-size: var(--fs-base); text-align: left; padding: 13px 4px; cursor: pointer; min-height: 44px; }
.hf-faq-q span:first-child { flex: 1; }
.hf-faq-arrow { font-size: var(--fs-xs); color: var(--text2); }
.hf-faq-a { margin: 0 4px 14px; color: var(--text2); font-size: var(--fs-md); line-height: 1.7; }
.hf-mail { margin-top: var(--sp-4); color: var(--text2); font-size: var(--fs-md); }
.hf-mail-btn { border: none; background: transparent; color: var(--brand-1); font: inherit; cursor: pointer; padding: 4px 2px; }
@media (max-width: 900px) { .hf-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } }
</style>

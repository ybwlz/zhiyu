<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import AppIcon from '@/design/AppIcon.vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()
const auth = useAuthStore()
const points = ref(0)
const logs = ref([])
const exchanges = ref([])
const loading = ref(true)
const redeemCode = ref('')

// 商品走后端 /api/mall/goods；接口挂了才回退到这份与后端 MALL_GOODS 一致的硬编码，页面永不挂
const FALLBACK_GOODS = [
  { id: 1, name: 'AI 助手额度 ×5', desc: '额外 5 次 DeepSeek 智能问答额度', cost: 100, icon: 'bot', image: null },
  { id: 2, name: '笔记广场置顶 24h', desc: '让你的公开笔记在广场顶部展示一天', cost: 200, icon: 'pin', image: null },
  { id: 3, name: '专属徽章·学霸', desc: '个人主页永久展示「学霸」徽章', cost: 500, icon: 'award', image: null },
]
const goods = ref([...FALLBACK_GOODS])

const redeem = async () => {
  if (!auth.isLogin) { ElMessage.warning('请先登录'); return }
  if (!redeemCode.value.trim()) { ElMessage.warning('请输入兑换码'); return }
  try {
    const res = await api.post('/mall/redeem', { code: redeemCode.value })
    ElMessage.success(`兑换成功！获得 ${res.data.amount} 知屿币`)
    redeemCode.value = ''
    load()
  } catch (e) {
    ElMessage.error(e.response?.data?.error || '兑换失败')
  }
}

const load = async () => {
  loading.value = true
  try {
    const res = await api.get('/user/points')
    points.value = res.data.points
    logs.value = res.data.logs
  } catch (e) { /* 忽略 */ }
  try {
    const res = await api.get('/mall/goods')
    goods.value = Array.isArray(res.data) && res.data.length ? res.data : FALLBACK_GOODS
  } catch (e) { goods.value = FALLBACK_GOODS }
  try {
    const res = await api.get('/mall/exchanges')
    exchanges.value = Array.isArray(res.data) ? res.data : []
  } catch (e) { exchanges.value = [] }
  loading.value = false
}

const loadExchanges = async () => {
  try {
    const res = await api.get('/mall/exchanges')
    exchanges.value = Array.isArray(res.data) ? res.data : []
  } catch (e) { /* 忽略 */ }
}

const loadLogs = async () => {
  try {
    const res = await api.get('/user/points')
    points.value = res.data.points
    logs.value = res.data.logs
  } catch (e) { /* 忽略 */ }
}

const pickGoods = ref(null)
const confirmGoods = ref(null)
const myNotes = ref([])
const loadingNotes = ref(false)

const exchange = async (g) => {
  if (!auth.isLogin) { ElMessage.warning('请先登录'); return }
  if (!loading.value && points.value < g.cost) { ElMessage.warning('知屿币不足（需 ' + g.cost + ' 知屿币）'); return }
  if (g.id === 2) {
    // 置顶商品：选择笔记弹窗
    pickGoods.value = g
    loadingNotes.value = true
    try {
      const res = await api.get('/docs?scope=mine')
      myNotes.value = res.data.filter(n => n.visibility === 'public')
    } catch (e) { myNotes.value = [] }
    loadingNotes.value = false
    return
  }
  // 先弹确认（商品名 + 积分），不再一点就直接扣
  confirmGoods.value = g
}

const doExchange = async (g) => {
  confirmGoods.value = null
  try {
    const res = await api.post('/mall/exchange', { goods_id: g.id })
    points.value = res.data.points_left
    loadExchanges()
    loadLogs()
    if (res.data.badge) ElMessage.success(`兑换成功！「学霸」徽章已佩戴到你的主页`)
    else ElMessage.success(`兑换成功！「${g.name}」已到账（AI 额度 +${res.data.bonus} 次）`)
  } catch (e) {
    ElMessage.error(e.response?.data?.error || '兑换失败')
  }
}

const confirmPin = async (note) => {
  if (points.value < pickGoods.value.cost) { ElMessage.warning('知屿币不足（需 ' + pickGoods.value.cost + ' 知屿币）'); return }
  try {
    const res = await api.post('/mall/exchange', { goods_id: pickGoods.value.id, doc_id: note.id })
    points.value = res.data.points_left
    pickGoods.value = null
    loadExchanges()
    loadLogs()
    ElMessage.success(`「${note.title}」已置顶 24 小时，快去广场看看！`)
  } catch (e) {
    ElMessage.error(e.response?.data?.error || '兑换失败')
  }
}

const reasonText = (r) => ({
  read: '阅读笔记', note_commented: '发表评论', note_liked: '笔记被点赞',
  note_favorited: '笔记被收藏', note_shared: '笔记被转发',
  note_received_comment: '笔记收到评论', note_published: '发布公开笔记',
  note_rating: '笔记被评分', daily_answer: '每日一问答题',
  exchange_ai_quota: '兑换 AI 助手额度', exchange_badge: '兑换专属徽章',
  exchange_pin: '兑换笔记置顶', redeem_code: '兑换码领取', admin_grant: '管理员发放',
}[r] || r)

// 置顶选笔记弹窗为空时：关弹窗，去编辑器写一篇公开笔记
const goWriteNote = () => {
  pickGoods.value = null
  router.push('/zhiyu/edit')
}

onMounted(load)
</script>

<template>
  <div class="mall-page">
    <h1 class="page-title">知屿币商城</h1>
    <div class="balance-card">
      <div class="balance-num">{{ points }}</div>
      <div class="balance-label">我的知屿币</div>
      <p class="balance-tip">阅读笔记、发表评论、笔记被点赞/收藏/转发都能获得知屿币</p>
    </div>

    <h3 class="section-title">兑换好物</h3>
    <div class="goods-grid">
      <div v-for="g in goods" :key="g.id" class="goods-card">
        <div class="goods-cover">
          <img v-if="g.image" :src="g.image" :alt="g.name" />
          <span v-else class="goods-cover-char">{{ g.name.charAt(0) }}</span>
        </div>
        <div class="goods-body">
          <h4>{{ g.name }}</h4>
          <p>{{ g.desc }}</p>
          <button class="exchange-btn" :disabled="!loading && points < g.cost" @click="exchange(g)">{{ !loading && points < g.cost ? '积分不足' : '兑换 · ' + g.cost + ' 知屿币' }}</button>
        </div>
      </div>
    </div>

    <h3 class="section-title">兑换记录</h3>
    <div v-if="loading" class="center">加载中…</div>
    <EmptyState v-else-if="exchanges.length === 0" icon="coin" title="还没有兑换记录" text="兑换一件好物后会显示在这里" />
    <div v-else class="log-list ex-list">
      <div v-for="x in exchanges" :key="x.id" class="log-row">
        <span class="ex-icon"><AppIcon :name="x.goods_icon || 'award'" /></span>
        <span class="log-reason">{{ x.goods_name }}</span>
        <span class="ex-status">{{ x.status }}</span>
        <span class="log-time">{{ x.created_at }}</span>
        <span class="log-delta">-{{ x.cost }}</span>
      </div>
    </div>

    <!-- 兑换确认弹窗 -->
    <div v-if="confirmGoods" class="modal-mask" @click.self="confirmGoods = null">
      <div class="modal">
        <h3>确认兑换</h3>
        <p class="modal-tip">兑换「{{ confirmGoods.name }}」，消耗 {{ confirmGoods.cost }} 知屿币（当前 {{ points }}）。</p>
        <div class="modal-actions">
          <button class="cancel" @click="confirmGoods = null">取消</button>
          <button class="exchange-btn" @click="doExchange(confirmGoods)">确认兑换</button>
        </div>
      </div>
    </div>

    <!-- 兑换码兑换 -->
    <div class="redeem-card">
      <h3 class="section-title"><AppIcon name="ticket" /> 兑换码</h3>
      <p class="redeem-tip">输入兑换码领取知屿币（兑换码由管理员发放）</p>
      <div class="redeem-row">
        <input v-model="redeemCode" class="redeem-input" placeholder="请输入兑换码" @keyup.enter="redeem" />
        <button class="exchange-btn" @click="redeem">兑换</button>
      </div>
    </div>

    <!-- 置顶选笔记弹窗 -->
    <div v-if="pickGoods" class="modal-mask" @click.self="pickGoods = null">
      <div class="modal">
        <h3><AppIcon name="pin" /> 选择要置顶的笔记（24h）</h3>
        <p class="modal-tip">仅公开笔记可置顶 · 消耗 {{ pickGoods.cost }} 知屿币</p>
        <div v-if="loadingNotes" class="center">加载中…</div>
        <EmptyState v-else-if="myNotes.length === 0" icon="doc" title="你还没有公开笔记" text="先去发布一篇吧" cta-text="去写一篇" @cta="goWriteNote" />
        <div v-else class="note-pick-list">
          <div v-for="n in myNotes" :key="n.id" class="note-pick" @click="confirmPin(n)">
            <span class="np-title">{{ n.title }}</span>
            <span class="np-stats"><AppIcon name="like" />{{ n.likes_count }} <AppIcon name="star" :filled="true" />{{ n.favorites_count }}</span>
          </div>
        </div>
        <div class="modal-actions">
          <button class="cancel" @click="pickGoods = null">取消</button>
        </div>
      </div>
    </div>

    <h3 class="section-title">知屿币明细</h3>
    <div v-if="loading" class="center">加载中…</div>
    <EmptyState v-else-if="logs.length === 0" icon="coin" title="暂无知屿币记录" />
    <div v-else class="log-list points-log-list">
      <div v-for="(l, i) in logs" :key="i" class="log-row">
        <span class="log-reason">{{ reasonText(l.reason) }}</span>
        <span class="log-time">{{ l.created_at }}</span>
        <span class="log-delta" :class="{ plus: l.delta > 0 }">{{ l.delta > 0 ? '+' + l.delta : l.delta }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mall-page { max-width: var(--content-narrow); margin: 0 auto; min-height: 100vh; padding: var(--page-pad-top) 24px 60px; box-sizing: border-box; }
.page-title { font-size: var(--title-lg); font-weight: 800; margin: 0 0 20px; color: var(--text1); }
.balance-card {
  background: color-mix(in srgb, var(--brand-1) 10%, var(--card-bg));
  border: 1px solid var(--border); border-radius: var(--r-xl);
  padding: 28px; text-align: center; margin-bottom: 26px;
  box-shadow: var(--shadow-1);
}
.balance-num { font-size: 44px; font-weight: 800; color: var(--brand-1); }
.balance-label { font-size: 13.5px; color: var(--text2); margin: var(--sp-1) 0 10px; }
.balance-tip { font-size: 12.5px; color: var(--text2); margin: 0; }
.section-title { font-size: var(--fs-lg); font-weight: 700; margin: 26px 0 14px; color: var(--text1); display: flex; align-items: center; gap: 6px; }
.section-title .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
/* 兑换码 */
.redeem-card { margin-top: 6px; padding: var(--sp-4); border-radius: 14px; border: 1px dashed var(--border); background: var(--btn-bg); }
.redeem-card .section-title { margin: 0 0 6px; }
.redeem-tip { color: var(--text2); font-size: 12.5px; margin: 0 0 var(--sp-3); }
.redeem-row { display: flex; gap: 10px; max-width: 460px; }
.redeem-input { flex: 1; padding: 10px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--bg); color: var(--text1); font-size: 14px; letter-spacing: 1px; text-transform: uppercase; outline: none; }
.redeem-input:focus { border-color: var(--brand-1); }
.goods-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 14px; }
.goods-card {
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: var(--r-lg); overflow: hidden; text-align: center;
  transition: transform .25s, border-color .25s;
}
.goods-card:hover { transform: translateY(-3px); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
/* 商品图：有真实图片显示真图；没有时暖纸纯色底 + 衬线首字兜底，不用假图 */
.goods-cover {
  height: 120px; display: flex; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--brand-1) 12%, var(--bg-soft));
  border-bottom: 1px solid var(--border); overflow: hidden;
}
.goods-cover img { width: 100%; height: 100%; object-fit: cover; }
.goods-cover-char { font-family: var(--font-display, serif); font-size: 44px; font-weight: 700; color: var(--brand-1); }
.goods-body { padding: var(--sp-4) 20px 20px; }
.goods-card h4 { margin: 0 0 6px; font-size: var(--fs-base); color: var(--text1); }
.goods-card p { margin: 0 0 14px; font-size: 12.5px; color: var(--text2); line-height: 1.5; }
.exchange-btn {
  width: 100%; padding: 9px 0; border: none; border-radius: 999px;
  background: var(--brand-1);
  color: #fff; font-size: var(--fs-md); font-weight: 600; cursor: pointer;
}
/* 积分不足：置灰禁用，不再能点 */
.exchange-btn:disabled { background: color-mix(in srgb, var(--text2) 25%, transparent); color: var(--text2); cursor: not-allowed; }
.log-list { display: flex; flex-direction: column; gap: var(--sp-2); }
.log-row {
  display: flex; align-items: center; gap: var(--sp-3);
  background: var(--card-bg); border: 1px solid var(--border);
  border-radius: var(--r-md); padding: 11px var(--sp-4); font-size: 13.5px;
}
.log-reason { flex: 1; color: var(--text1); }
.ex-icon { display: inline-flex; color: var(--brand-1); flex-shrink: 0; }
.ex-icon .app-ic { width: 16px; height: 16px; }
.ex-status { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; }
.log-time { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; }
.log-delta { font-weight: 700; color: var(--brand-1); }
.center { text-align: center; color: var(--text2); padding: var(--sp-6) 0; }
.modal-mask {
  position: fixed; inset: 0; z-index: 200;
  background: var(--overlay-bg);
  display: flex; align-items: center; justify-content: center;
}
.modal {
  width: 420px; max-width: 92vw; max-height: 70vh;
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 18px; padding: var(--sp-6);
  display: flex; flex-direction: column;
}
.modal h3 { margin: 0 0 6px; color: var(--text1); }
.modal-tip { font-size: 12.5px; color: var(--text2); margin: 0 0 14px; }
.note-pick-list { overflow-y: auto; flex: 1; display: flex; flex-direction: column; gap: var(--sp-2); }
.note-pick {
  display: flex; align-items: center; gap: 10px;
  padding: 11px 14px; border-radius: 10px;
  border: 1px solid var(--border); background: var(--card-bg);
  cursor: pointer; transition: all .2s;
}
.note-pick:hover { border-color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 6%, transparent); }
.np-title { flex: 1; font-size: 13.5px; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.np-stats { font-size: var(--fs-sm); color: var(--text2); flex-shrink: 0; display: inline-flex; align-items: center; gap: 3px; }
.np-stats .app-ic { width: 13px; height: 13px; }
.modal-actions { display: flex; justify-content: flex-end; margin-top: 14px; }
.cancel { padding: var(--sp-2) 18px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; }

@media (max-width: 900px) {
  /* 平板：兑换记录行（图标+商品名+状态+时间+扣费）提前换行，不挤出视口 */
  .log-row { flex-wrap: wrap; gap: var(--sp-2); }
  .balance-card { padding: 22px var(--sp-4); }
}
@media (max-width: 640px) {
  .mall-page { padding: var(--page-pad-top) 16px 60px; }
  .balance-num { font-size: 36px; }
  .goods-grid { grid-template-columns: repeat(2, 1fr); gap: 10px; }
  .goods-cover { height: 96px; }
  .goods-cover-char { font-size: 36px; }
  .goods-body { padding: var(--sp-3) var(--sp-3) 14px; }
  .goods-card h4 { font-size: 14px; }
  .redeem-row { max-width: none; }
  .modal { padding: 20px var(--sp-4); }
}
/* 触屏：兑换/取消按钮点按区垫到 44px */
@media (hover: none) and (pointer: coarse) {
  .exchange-btn, .cancel { min-height: 44px; }
}
</style>
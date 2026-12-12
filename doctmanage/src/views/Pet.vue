<!-- 宠物（网站版第二片对齐 App）：看心情/亲密度、每日签到喂养、摸摸互动、
     领养/解锁/换养、改名、性格预设。动画陪伴在手机 App 里，网站先能养。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()">←</button>
      <h1 class="box-title">宠物</h1>
      <span v-if="pet" class="box-count">{{ pet.coins }} 知屿币</span>
    </div>
    <div v-if="loading" class="box-tip">加载中…</div>
    <template v-else-if="pet">
      <div v-if="pet.adopted" class="pet-main">
        <span class="pet-face"><AppIcon :name="speciesIcon(pet.species)" /></span>
        <div class="pet-info">
          <b class="pet-name">{{ pet.name }}</b>
          <span class="pet-meta">{{ petStageLabel(pet.stage) }} · 亲密度 {{ pet.intimacy }} 级 {{ pet.intimacy_level }}<template v-if="pet.next_intimacy_at">（{{ pet.next_intimacy_at }} 升下一级）</template></span>
          <span class="pet-meta">心情：{{ pet.mood?.label }}<template v-if="pet.mood?.desc">，{{ pet.mood.desc }}</template></span>
          <div class="pet-acts">
            <button type="button" class="primary" :disabled="pet.checked_in_today" @click="checkin">{{ pet.checked_in_today ? '今天已签到喂养' : '签到喂养' }}</button>
            <button type="button" @click="interact">摸摸它</button>
          </div>
        </div>
      </div>
      <EmptyState v-else icon="smile" title="还没有伙伴" text="第一只免费领养，选哪只都行" />

      <h2 class="sec-title">{{ pet.adopted ? '伙伴们' : '选一只伙伴' }}</h2>
      <div class="grid">
        <div v-for="c in pet.catalog" :key="c.species" class="card" :class="{ current: c.current }">
          <span class="card-face"><AppIcon :name="speciesIcon(c.species)" /></span>
          <b>{{ c.default_name }}</b>
          <span class="card-kind">{{ c.kind }}</span>
          <button v-if="c.current" type="button" disabled>正在陪你</button>
          <button v-else-if="c.locked" type="button" @click="unlock(c)">{{ c.unlock_coins }} 币解锁</button>
          <button v-else type="button" @click="adopt(c)">{{ pet.adopted ? '换它陪你' : '领养它' }}</button>
        </div>
      </div>

      <template v-if="pet.adopted">
        <h2 class="sec-title">改名字</h2>
        <div class="row-form">
          <input v-model="newName" maxlength="12" :placeholder="pet.name" />
          <button type="button" @click="rename">保存</button>
        </div>
        <h2 class="sec-title">性格</h2>
        <div class="seg wrap">
          <button type="button" :class="{ on: !pet.personality?.preset }" @click="setPreset('')">跟随本性</button>
          <button v-for="p in pet.personality?.presets || []" :key="p.id" type="button"
            :class="{ on: pet.personality?.preset === p.id }" :title="p.desc" @click="setPreset(p.id)">{{ p.label }}</button>
        </div>
        <p class="hint">性格会影响它在 AI 对话里的说话方式，细改提示词在手机 App 里。</p>
        <template v-if="pet.logs?.length">
          <h2 class="sec-title">喂养记录</h2>
          <div v-for="(l, i) in pet.logs" :key="i" class="log-row">
            <span>{{ l.label }}</span><span class="log-meta">+{{ l.amount }} · {{ String(l.created_at || '').slice(0, 16) }}</span>
          </div>
        </template>
      </template>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessageBox } from 'element-plus'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { petStageLabel } from '@/utils/webSync2.js'
import EmptyState from '@/components/EmptyState.vue'
import AppIcon from '@/design/AppIcon.vue'

const pet = ref(null)
const loading = ref(true)
const newName = ref('')
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d
const speciesIcon = (s) => ({ pixel_cat: 'smile', pixel_moss: 'leaf', cartoon_moss: 'leaf', ink_drop: 'fountain-pen', book_page: 'book-open', night_lamp: 'sun' }[s] || 'smile')

async function load() {
  loading.value = true
  try { const r = await api.get('/pet'); pet.value = r.data.pet }
  catch (e) { toast.error(errMsg(e, '宠物加载失败')) }
  loading.value = false
}
async function act(fn, ok) {
  try { const r = await fn(); if (r.data.pet) pet.value = r.data.pet; if (ok) toast.success(ok) }
  catch (e) { toast.error(errMsg(e, '操作失败')) }
}
const checkin = () => act(() => api.post('/pet/checkin'), '喂好了，它很开心')
const interact = () => act(() => api.post('/pet/interact'), '摸摸成功，亲密度涨了')
const adopt = (c) => act(() => api.post('/pet/adopt', { species: c.species }), `${c.default_name} 来陪你了`)
async function unlock(c) {
  try { await ElMessageBox.confirm(`花 ${c.unlock_coins} 枚知屿币解锁${c.default_name}？你现在有 ${pet.value.coins} 枚。`, '解锁伙伴', { confirmButtonText: '解锁', cancelButtonText: '再想想' }) }
  catch { return }
  await act(() => api.post('/pet/unlock', { species: c.species }), `${c.default_name} 解锁了`)
}
async function rename() {
  const name = newName.value.trim()
  if (!name) { toast.error('先写个新名字'); return }
  await act(() => api.post('/pet/rename', { name }), '名字改好了')
  newName.value = ''
}
const setPreset = (id) => act(() => api.post('/pet/personality', { preset: id }), '性格已更新')
onMounted(load)
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 76px; max-width: 1060px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); }
.box-title { margin: 0; font-size: var(--title-sm); font-weight: 800; color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 44px 0; color: var(--text2); }
.pet-main { display: flex; gap: 20px; align-items: center; padding: 18px 0; border-bottom: 1px solid var(--border); }
.pet-face { width: 84px; height: 84px; border-radius: 50%; background: var(--bg-soft); border: 1px solid var(--border); display: flex; align-items: center; justify-content: center; color: var(--brand-1); flex-shrink: 0; }
.pet-face .app-ic { width: 40px; height: 40px; }
.pet-info { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.pet-name { font-family: var(--font-display); font-size: 22px; color: var(--text1); }
.pet-meta { font-size: var(--fs-sm); color: var(--text2); }
.pet-acts { display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; }
.pet-acts button, .card button, .row-form button { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pet-acts button.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.pet-acts button:disabled, .card button:disabled { opacity: .55; cursor: default; }
.sec-title { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: var(--sp-4) 0 var(--sp-2); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 14px; }
.card { display: flex; flex-direction: column; align-items: center; gap: 5px; padding: 18px 10px; border: 1px solid var(--border); border-radius: 14px; color: var(--text1); }
.card.current { border-color: var(--brand-1); }
.card-face { color: var(--brand-1); } .card-face .app-ic { width: 34px; height: 34px; }
.card-kind { font-size: var(--fs-xs); color: var(--text2); margin-bottom: 6px; }
.row-form { display: flex; gap: 8px; }
.row-form input { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 16px; font-size: var(--fs-sm); font-family: inherit; }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; }
.seg.wrap { flex-wrap: wrap; border-radius: 18px; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 6px 16px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.hint { font-size: var(--fs-xs); color: var(--text2); }
.log-row { display: flex; justify-content: space-between; padding: 8px var(--sp-1); border-bottom: 1px solid var(--border); color: var(--text1); font-size: var(--fs-sm); }
.log-meta { color: var(--text2); }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } }
</style>

<!-- 成就（2026-12-27 走查对照 App）：等级称号/徽章档位/一键领取/
     奖励流水/阅读足迹（汇总+合集进度+近30天时间线）。
     加载失败明说可重试不装空；领取防连点、成功本地更新不整页闪。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()" :aria-label="$t('返回')">←</button><h1 class="box-title">{{ $t('成就') }}</h1>
<span v-if="data" class="box-count">{{ $t('{a} 知屿币', { a: data.coin_balance }) }}</span></div>
<div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
<div v-else-if="loadError" class="box-tip">{{ $t('成就没加载出来，你的徽章和知屿币都在。') }} <button class="btn" @click="load">{{ $t('重新加载') }}</button></div>
<template v-else-if="data">
<p v-if="data.level" class="level-line">Lv.{{data.level.level}} · {{$st(data.level, 'title')}}<span class="meta"> {{ $t('· {a} 经验', { a: data.level.score }) }}<template v-if="data.level.next_at">{{ $t('，再攒 {a} 到下一级', { a: data.level.next_at-data.level.score }) }}</template><template v-else>{{ $t('，已是最高等级') }}</template></span></p>
<div class="stats"><div class="stat"><b>{{data.earned_tiers}}/{{data.total_tiers}}</b><span class="meta">{{ $t('已达成档位') }}</span></div>
<div class="stat"><b>{{data.claimable_total}}</b><span class="meta">{{ $t('可领取知屿币') }}</span></div>
<div class="stat"><b>{{data.coin_balance}}</b><span class="meta">{{ $t('知屿币余额') }}</span></div></div>
<div v-if="claimable.length" class="claim-all">
<span>{{ $t('{a} 档奖励可领，共 {b} 知屿币', { a: claimable.length, b: claimableCoins }) }}</span>
<button class="btn primary" :disabled="claimingAll||!!claiming" @click="claimAll">{{claimingAll?$t('领取中…'):$t('一键领取全部')}}</button></div>
<div class="chips"><button v-for="c in chipCats" :key="c" class="chip" :class="{on:cat===c}" @click="cat=c">{{c==='all'?$t('全部'):achCategoryLabel(c)}}</button></div>
<template v-for="c in shownCats" :key="c"><h2 class="sec">{{achCategoryLabel(c)}}</h2>
<div v-for="a in data.achievements.filter(x=>x.category===c)" :key="a.key" class="row">
<div class="row-main"><b>{{$st(a, 'name')}}</b><span class="meta">{{ $t('{a} · 现在 {b} {c}', { a: $st(a, 'description'), b: a.metric, c: $st(a, 'unit') }) }}<template v-if="a.next"> {{ $t('· 还差 {a} {b} 到{c}', { a: a.next.remaining, b: $st(a, 'unit'), c: $st(a.next, 'label') }) }}</template><template v-else> {{ $t('· 已满级') }}</template></span>
<span class="ach-bar" role="img" :aria-label="a.next?$t('离{a}还差 {b} {c}', { a: $st(a.next, 'label'), b: a.next.remaining, c: $st(a, 'unit') }):$t('已满级')"><span class="ach-bar-fill" :style="{width:achPct(a)+'%'}"></span></span>
<span class="form"><span v-for="t in a.tiers" :key="t.tier" class="tag" :class="{got:t.earned}">{{$st(t, 'label')}} {{t.threshold}}{{$st(a, 'unit')}} · {{rewardStateLabel(t.reward_state)}}</span></span></div>
<button v-for="t in a.tiers.filter(t=>t.reward_state==='claimable')" :key="'c'+t.tier" class="btn primary"
:disabled="claiming===a.key+'-'+t.tier||claimingAll" @click="claim(a,t)">{{claiming===a.key+'-'+t.tier?$t('领取中…'):$t('领 {a} 币', { a: t.reward_coins })}}</button>
</div></template>

<h2 class="sec">{{ $t('奖励流水') }}</h2>
<div v-if="rewardsLoading" class="hint">{{ $t('加载中…') }}</div>
<div v-else-if="rewardsError" class="hint">{{ $t('奖励流水没加载出来，领过的币都在。') }}<button class="btn" @click="loadRewards">{{ $t('重新加载') }}</button></div>
<div v-else-if="!rewards.length" class="hint">{{ $t('还没有奖励记录，达成成就后奖励会出现在这里。') }}</div>
<template v-else>
<div v-for="r in rewards" :key="r.id" class="row"><div class="row-main">
<span>{{ $t('{a} · {b}档', { a: $st(r, 'name'), b: $st(r, 'label') }) }}</span>
<span class="meta">{{r.status==='claimed'?$t('已领取 · {a}', { a: fmtDate(r.claimed_at) }):$t('待领取 · 达成于 {a}', { a: fmtDate(r.created_at) })}}</span></div>
<b class="coins">{{ $t('+{a} 币', { a: r.coins }) }}</b></div>
<p v-if="rewardsTotal>rewards.length" class="hint">{{ $t('只显示最近 {a} 笔，共 {b} 笔。', { a: rewards.length, b: rewardsTotal }) }}</p>
</template>

<h2 class="sec">{{ $t('阅读足迹') }}</h2>
<div v-if="footError" class="hint">{{ $t('阅读足迹没加载出来，你的记录还在。') }}<button class="btn" @click="loadFoot">{{ $t('重新加载') }}</button></div>
<template v-else-if="foot">
<div v-if="foot.summary" class="stats foot-stats">
<div class="stat"><b>{{foot.summary.total_docs}}</b><span class="meta">{{ $t('近半年读过（篇）') }}</span></div>
<div class="stat"><b>{{foot.summary.finished_docs}}</b><span class="meta">{{ $t('读完（篇）') }}</span></div>
<div class="stat"><b>{{foot.summary.total_minutes}}</b><span class="meta">{{ $t('阅读时长（分钟）') }}</span></div>
<div class="stat"><b>{{foot.summary.active_days}}</b><span class="meta">{{ $t('活跃天数') }}</span></div></div>
<template v-if="foot.series?.length"><h3 class="sub-sec">{{ $t('读过的合集') }}</h3>
<div v-for="s in foot.series" :key="s.series_id" class="row">
<div class="row-main"><button class="link-title" @click="$router.push('/zhiyu/series/'+s.series_id)">{{s.title}}</button>
<span class="meta">{{ $t('读过 {a}/{b} 篇 · 读完 {c} 篇', { a: s.read, b: s.total, c: s.finished }) }}</span></div>
<span class="meta">{{s.progress_pct}}%</span></div></template>
<template v-if="foot.timeline?.length">
<div class="foot-bar"><span class="hint">{{ $t('近 30 天的浏览记录；删掉的只是记录，阅读进度（继续阅读）不受影响') }}</span>
<button v-if="!confirmClear" class="btn danger" @click="confirmClear=true">{{ $t('清空浏览历史') }}</button>
<span v-else class="foot-confirm">{{ $t('确定清空全部浏览历史？') }}<button class="btn danger" :disabled="clearing" @click="clearHistory">{{clearing?$t('清空中…'):$t('确定清空')}}</button><button class="btn" @click="confirmClear=false">{{ $t('再想想') }}</button></span></div>
<template v-for="d in foot.timeline" :key="d.date"><div class="meta" style="margin-top:10px">{{d.date}}</div>
<div v-for="it in d.items" :key="it.doc_id" class="row"><div class="row-main">
<button v-if="it.title&&it.public_id" class="link-title" @click="$router.push('/zhiyu/docs/'+it.public_id)">{{it.title}}</button>
<span v-else-if="it.title">{{it.title}}</span>
<span v-else class="meta">{{ $t('这篇笔记已删除') }}</span>
<span class="meta">{{fmtSeconds(it.seconds)}}<template v-if="it.finished"> {{ $t('· 已读完') }}</template><template v-else-if="it.pct"> {{ $t('· 读到 {a}%', { a: it.pct }) }}</template></span></div>
<button v-if="confirmDel!==d.date+'-'+it.doc_id" class="btn" @click="confirmDel=d.date+'-'+it.doc_id">{{ $t('删除') }}</button>
<span v-else class="foot-confirm">{{ $t('删这条？') }}<button class="btn danger" :disabled="deleting" @click="delHistory(d,it)">{{deleting?$t('删除中…'):$t('确定删')}}</button><button class="btn" @click="confirmDel=''">{{ $t('取消') }}</button></span>
</div></template>
</template>
<div v-else class="hint">{{ $t('还没有阅读记录，去广场挑一篇开始读吧。') }} <button class="btn" @click="$router.push('/zhiyu/notes')">{{ $t('去广场逛逛') }}</button></div>
</template>
</template></div></template>
<script setup>
import { t as tr, serverText as st } from '@/i18n/index.js'
import {ref,computed,onMounted,onUnmounted} from 'vue';import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {achCategoryLabel,rewardStateLabel,errMsg} from '@/utils/webSync3.js'
const data=ref(null),foot=ref(null),loading=ref(true),loadError=ref(false),footError=ref(false)
const confirmClear=ref(false),clearing=ref(false),confirmDel=ref(''),deleting=ref(false)
const claiming=ref(''),claimingAll=ref(false),cat=ref('all')
const rewards=ref([]),rewardsTotal=ref(0),rewardsLoading=ref(false),rewardsError=ref(false)
const cats=computed(()=>[...new Set((data.value?.achievements||[]).map(a=>a.category))])
const chipCats=computed(()=>['all',...cats.value])
const shownCats=computed(()=>cat.value==='all'?cats.value:[cat.value])
const claimable=computed(()=>(data.value?.achievements||[]).flatMap(a=>a.tiers.filter(t=>t.reward_state==='claimable').map(t=>({a,t}))))
const claimableCoins=computed(()=>claimable.value.reduce((s,x)=>s+x.t.reward_coins,0))
const achPct=a=>a.next?Math.min(100,Math.round((a.metric||0)/Math.max(1,a.next.threshold)*100)):100
const fmtDate=s=>s?String(s).slice(0,16):''
const fmtSeconds=s=>{s=Number(s)||0;if(s<60)return tr('读了不到 1 分钟');const m=Math.round(s/60);return m<60?tr('读了 {a} 分钟', { a: m }):(m%60?tr('读了 {a} 小时 {b} 分', { a: Math.floor(m/60), b: m%60 }):tr('读了 {a} 小时', { a: Math.floor(m/60) }))}
async function loadFoot(){footError.value=false;try{foot.value=(await api.get('/reading/footprint')).data}catch(e){footError.value=true}}
async function loadRewards(){rewardsLoading.value=true;rewardsError.value=false
try{const r=(await api.get('/achievements/rewards')).data;rewards.value=r.rewards||[];rewardsTotal.value=r.total??rewards.value.length}
catch(e){rewardsError.value=true}rewardsLoading.value=false}
async function load(){if(!data.value)loading.value=true;loadError.value=false
try{data.value=(await api.get('/achievements')).data
const newly=data.value?.newly||[]
if(newly.length)toast.success(tr('获得新徽章：{a}', { a: newly.map(n=>st(n,'name')+'·'+st(n,'label')).join(tr('、')) }))}
catch(e){if(!data.value)loadError.value=true}
loading.value=false;if(!loadError.value){loadFoot();loadRewards()}}
function applyClaim(a,t,res){
t.reward_state='claimed'
if(data.value){if(res?.balance!=null)data.value.coin_balance=res.balance
if(!res?.already_claimed)data.value.claimable_total=Math.max(0,(data.value.claimable_total||0)-t.reward_coins)}}
async function claim(a,t){const k=a.key+'-'+t.tier;if(claiming.value||claimingAll.value)return;claiming.value=k
try{const r=(await api.post('/achievements/claim',{key:a.key,tier:t.tier})).data
applyClaim(a,t,r)
toast.success(r?.already_claimed?tr('这档之前已经领过了'):tr('领到了 {a} 知屿币', { a: t.reward_coins }));loadRewards()}
catch(e){toast.error(errMsg(e,tr('领取失败，奖励还在，再点一次试试')))}claiming.value=''}
async function claimAll(){if(claimingAll.value||claiming.value)return;claimingAll.value=true
const list=[...claimable.value];let done=0,coins=0,settled=0
for(const {a,t} of list){
try{const r=(await api.post('/achievements/claim',{key:a.key,tier:t.tier})).data
applyClaim(a,t,r);settled++;if (!r?.already_claimed) { done++; coins += t.reward_coins }}
catch(e){toast.error(tr('领了 {a} 档后停下了，还剩 {b} 档没领，再点一次继续', { a: settled, b: list.length-settled }));break}}
if(settled===list.length)toast.success(done?tr('一共领到了 {a} 知屿币', { a: coins }):tr('这些奖励之前都已经领过了'))
claimingAll.value=false;if(done)loadRewards()}
async function delHistory(d,it){if(deleting.value)return;deleting.value=true
try{await api.delete('/reading/history/'+it.doc_id,{params:{date:d.date}})
d.items=d.items.filter(x=>x.doc_id!==it.doc_id)
if(foot.value)foot.value.timeline=foot.value.timeline.filter(x=>x.items.length)
confirmDel.value='';toast.success(tr('已删掉这条浏览记录'));reloadFootQuiet()}
catch(e){toast.error(errMsg(e,tr('删除失败，这条记录还在')))}deleting.value=false}
async function clearHistory(){if(clearing.value)return;clearing.value=true
try{await api.delete('/reading/history');confirmClear.value=false
if(foot.value){foot.value.timeline=[];foot.value.series=[]}
toast.success(tr('浏览历史已清空'));reloadFootQuiet()}
catch(e){toast.error(errMsg(e,tr('清空失败，记录还在')))}clearing.value=false}
async function reloadFootQuiet(){try{foot.value=(await api.get('/reading/footprint')).data;footError.value=false}catch(e){/* 本地已是删后样子，留着 */}}
onMounted(()=>{load();window.addEventListener('zhiyu:net-recovered',load);document.addEventListener('visibilitychange',onVis)})
const onVis=()=>{if(!document.hidden)load()}
onUnmounted(()=>{window.removeEventListener('zhiyu:net-recovered',load);document.removeEventListener('visibilitychange',onVis)})
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:8px;margin-bottom:10px}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;padding:6px 10px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight: var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.box-count{font-size:var(--fs-sm);color:var(--text2)} .box-tip{text-align:center;padding:24px 0;color:var(--text2);display:flex;flex-direction:column;align-items:center;gap:14px}
.level-line{color:var(--text1);font-weight: var(--fw-bold);margin:0 0 10px}
.sec{font-family:var(--font-display);font-size:15px;color:var(--text1);margin:14px 0 6px}
.sub-sec{font-size:var(--fs-md);color:var(--text1);margin:var(--sp-3) 0 var(--sp-1)}
.row{display:flex;align-items:center;gap:10px;padding:9px 4px;min-height:40px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:180px;display:flex;flex-direction:column;gap:3px;align-items:flex-start}.meta{font-size:var(--fs-sm);color:var(--text2)}
.link-title{border:none;background:transparent;padding:0;min-height:40px;color:var(--text1);font:inherit;text-align:left;cursor:pointer}
.link-title:hover{color:var(--brand-1);text-decoration:underline}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;cursor:pointer;font-size:var(--fs-sm);font-family:inherit;min-height:40px}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.hint{font-size:var(--fs-sm);color:var(--text2);display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.btn.danger{color:#c0392b;border-color:color-mix(in srgb,#c0392b 45%,transparent)}
.foot-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.foot-bar .hint{flex:1;min-width:200px}
.foot-confirm{display:inline-flex;align-items:center;gap:8px;font-size:var(--fs-sm);color:var(--text1)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.foot-stats{margin-bottom:var(--sp-2)}
.stat{border:1px solid var(--border);border-radius:14px;padding:12px;color:var(--text1)}.stat b{display:block;font-size:19px;font-family:var(--font-display)}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:2px 10px;color:var(--text2)}
.tag.got{color:var(--brand-1);border-color:color-mix(in srgb,var(--brand-1) 45%,transparent)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 0}
.chip{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;cursor:pointer;font-size:var(--fs-sm);font-family:inherit;min-height:40px}
.chip.on{background:var(--brand-1);border-color:var(--brand-1);color:#fff}
.claim-all{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:10px;padding:10px 12px;border:1px solid color-mix(in srgb,var(--brand-1) 40%,transparent);border-radius:14px;color:var(--text1)}
.claim-all span{flex:1;min-width:180px}
.coins{color:var(--brand-1)}
.ach-bar{display:block;width:100%;max-width:420px;height:6px;border-radius:999px;background:color-mix(in srgb,var(--border) 70%,transparent);overflow:hidden;margin:4px 0 2px}
.ach-bar-fill{display:block;height:100%;background:var(--brand-1);border-radius:999px}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
@media(max-width:480px){.stats{grid-template-columns:repeat(3,1fr);gap:8px}.stat{padding:12px 10px}.stat b{font-size:18px}.foot-stats{grid-template-columns:repeat(2,1fr)}}
/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>

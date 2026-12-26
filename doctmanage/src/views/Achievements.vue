<!-- 成就（网站版第三片）：徽章档位/领取知屿币/奖励流水/阅读足迹。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()">←</button><h1 class="box-title">成就</h1>
<span v-if="data" class="box-count">{{data.coin_balance}} 知屿币</span></div>
<div v-if="loading" class="box-tip">加载中…</div>
<template v-else-if="data">
<div class="stats"><div class="stat"><b>{{data.earned_tiers}}/{{data.total_tiers}}</b><span class="meta">已达成档位</span></div>
<div class="stat"><b>{{data.claimable_total}}</b><span class="meta">可领取知屿币</span></div>
<div class="stat"><b>{{data.coin_balance}}</b><span class="meta">知屿币余额</span></div></div>
<template v-for="cat in cats" :key="cat"><h2 class="sec">{{achCategoryLabel(cat)}}</h2>
<div v-for="a in data.achievements.filter(x=>x.category===cat)" :key="a.key" class="row">
<div class="row-main"><b>{{a.name}}</b><span class="meta">{{a.description}} · 现在 {{a.metric}} {{a.unit}}<template v-if="a.next"> · 还差 {{a.next.remaining}} {{a.unit}} 到{{a.next.label}}</template></span>
<span class="form"><span v-for="t in a.tiers" :key="t.tier" class="tag">{{t.label}} {{t.threshold}}{{a.unit}} · {{rewardStateLabel(t.reward_state)}}</span></span></div>
<button v-for="t in a.tiers.filter(t=>t.reward_state==='claimable')" :key="'c'+t.tier" class="btn primary" @click="claim(a,t)">领 {{t.reward_coins}} 币</button>
</div></template>
<h2 class="sec">阅读足迹</h2>
<div v-if="footError" class="hint">阅读足迹没加载出来，你的记录还在。<button class="btn" @click="loadFoot">重新加载</button></div>
<template v-else-if="foot?.timeline?.length">
<div class="foot-bar"><span class="hint">删掉的只是浏览记录，阅读进度（继续阅读）不受影响</span>
<button v-if="!confirmClear" class="btn danger" @click="confirmClear=true">清空浏览历史</button>
<span v-else class="foot-confirm">确定清空全部浏览历史？<button class="btn danger" :disabled="clearing" @click="clearHistory">{{clearing?'清空中…':'确定清空'}}</button><button class="btn" @click="confirmClear=false">再想想</button></span></div>
</template>
<div v-else-if="foot" class="hint">还没有阅读记录</div>
<template v-for="d in foot?.timeline||[]" :key="d.date"><div class="meta" style="margin-top:10px">{{d.date}}</div>
<div v-for="it in d.items" :key="it.doc_id" class="row"><div class="row-main"><span>{{it.title||'未命名'}}</span>
<span class="meta">读了 {{Math.round(it.seconds/60)}} 分钟<template v-if="it.finished"> · 已读完</template><template v-else-if="it.pct"> · {{it.pct}}%</template></span></div>
<button v-if="confirmDel!==d.date+'-'+it.doc_id" class="btn" @click="confirmDel=d.date+'-'+it.doc_id">删除</button>
<span v-else class="foot-confirm">删这条？<button class="btn danger" :disabled="deleting" @click="delHistory(d,it)">{{deleting?'删除中…':'确定删'}}</button><button class="btn" @click="confirmDel=''">取消</button></span>
</div></template>
</template></div></template>
<script setup>
import {ref,computed,onMounted} from 'vue';import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {achCategoryLabel,rewardStateLabel,errMsg} from '@/utils/webSync3.js'
const data=ref(null),foot=ref(null),loading=ref(true),footError=ref(false),confirmClear=ref(false),clearing=ref(false),confirmDel=ref(''),deleting=ref(false)
const cats=computed(()=>[...new Set((data.value?.achievements||[]).map(a=>a.category))])
async function loadFoot(){footError.value=false;try{foot.value=(await api.get('/reading/footprint')).data}catch(e){footError.value=true}}
async function load(){loading.value=true;try{data.value=(await api.get('/achievements')).data}catch(e){toast.error(errMsg(e,'成就加载失败'))}
await loadFoot();loading.value=false}
async function delHistory(d,it){if(deleting.value)return;deleting.value=true
try{await api.delete('/reading/history/'+it.doc_id,{params:{date:d.date}})
d.items=d.items.filter(x=>x.doc_id!==it.doc_id)
if(foot.value)foot.value.timeline=foot.value.timeline.filter(x=>x.items.length)
confirmDel.value='';toast.success('已删掉这条浏览记录')}
catch(e){toast.error(errMsg(e,'删除失败，这条记录还在'))}deleting.value=false}
async function clearHistory(){if(clearing.value)return;clearing.value=true
try{await api.delete('/reading/history');confirmClear.value=false;await loadFoot();toast.success('浏览历史已清空')}
catch(e){toast.error(errMsg(e,'清空失败，记录还在'))}clearing.value=false}
async function claim(a,t){try{await api.post('/achievements/claim',{key:a.key,tier:t.tier});toast.success(`领到了 ${t.reward_coins} 知屿币`);load()}catch(e){toast.error(errMsg(e,'领取失败'))}}
onMounted(load)
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 76px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:var(--sp-4)}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer}
.box-title{margin:0;font-size:var(--title-sm);font-weight:800;color:var(--text1);flex:1;font-family:var(--font-display)}
.box-count{font-size:var(--fs-sm);color:var(--text2)} .box-tip{text-align:center;padding:44px 0;color:var(--text2)}
.sec{font-family:var(--font-display);font-size:var(--fs-lg);color:var(--text1);margin:var(--sp-4) 0 var(--sp-2)}
.row{display:flex;align-items:center;gap:10px;padding:12px 4px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:180px;display:flex;flex-direction:column;gap:3px}.meta{font-size:var(--fs-sm);color:var(--text2)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.on{background:var(--brand-1);color:#fff;border-color:var(--brand-1)}
input,select{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 14px;font-size:var(--fs-sm);font-family:inherit}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.hint{font-size:var(--fs-xs);color:var(--text2)}
.btn.danger{color:#c0392b;border-color:color-mix(in srgb,#c0392b 45%,transparent)}
.foot-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.foot-bar .hint{flex:1;min-width:200px}
.foot-confirm{display:inline-flex;align-items:center;gap:8px;font-size:var(--fs-sm);color:var(--text1)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px}
.stat{border:1px solid var(--border);border-radius:14px;padding:16px;color:var(--text1)}.stat b{display:block;font-size:22px;font-family:var(--font-display)}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:2px 10px;color:var(--text2)}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}</style>
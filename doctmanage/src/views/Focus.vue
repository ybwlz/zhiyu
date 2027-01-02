<!-- 专注（网站版第三片）：开始/结束专注、今日本周全年、最佳时段、分类与记录管理。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()" :aria-label="$t('返回')">←</button><h1 class="box-title">{{ $t('专注') }}</h1>
<span v-if="ov" class="box-count">{{ $t('连续 {a} 天', { a: ov.streak }) }}</span></div>
<div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
<div v-else-if="loadError" class="done"><p>{{ $t('{a}，没加载出来，不代表没有记录。', { a: loadError }) }}</p>
<button class="btn primary" @click="load">{{ $t('重试') }}</button></div><template v-else>
<div v-if="session" class="stat" style="text-align:center"><b>{{remain}}</b><span class="meta">{{paused?$t('已暂停，回来时间不会少算'):$t('专注中')}}{{sessionCat?' · '+sessionCat:''}}</span>
<div class="form" style="justify-content:center;margin-top:10px"><button v-if="!paused" class="btn" :disabled="busy" @click="pauseFocus">{{ $t('暂停') }}</button><button v-else class="btn primary" :disabled="busy" @click="resumeFocus">{{ $t('继续专注') }}</button><button class="btn primary" :disabled="busy" @click="finish('done')">{{busy?$t('保存中…'):$t('完成')}}</button>
<button class="btn" :disabled="busy" @click="finish('interrupted')">{{ $t('放弃') }}</button></div></div>
<div v-else class="form"><select v-model="mins" :aria-label="$t('专注时长')"><option v-for="m in [15,25,45,60,90]" :key="m" :value="m">{{ $t('{a} 分钟', { a: m }) }}</option><option value="custom">{{ $t('自定义') }}</option></select>
<input v-if="mins==='custom'" v-model.number="customMins" type="number" min="1" max="180" :aria-label="$t('自定义分钟数，1 到 180')" :placeholder="$t('分钟（1-180）')" style="width:130px"/>
<select v-model="catId"><option :value="null">{{ $t('不选分类') }}</option><option v-for="c in cats" :key="c.id" :value="c.id">{{c.name}}</option></select>
<button class="btn primary" :disabled="busy||!validMins" @click="start">{{busy?$t('开始中…'):$t('开始专注')}}</button>
<span v-if="mins==='custom'&&!validMins" class="hint">{{ $t('自定义时长填 1–180 分钟') }}</span>
<span v-if="planId" class="hint">{{ $t('这次专注挂在计划「{a}」上，完成后推进这个计划的进度。', { a: planTitle || ('#' + planId) }) }}</span></div>
<div v-if="ov" class="stats" style="margin-top:16px">
<div class="stat"><b>{{fmtMinutes(ov.today.minutes)}}</b><span class="meta">{{ $t('今天 · {a} 次', { a: ov.today.sessions }) }}</span></div>
<div class="stat"><b>{{fmtMinutes(ov.week.minutes)}}</b><span class="meta">{{ $t('本周 · {a} 次', { a: ov.week.sessions }) }}</span></div>
<div class="stat"><b>{{fmtMinutes(ov.year.minutes)}}</b><span class="meta">{{ $t('今年 · {a} 天', { a: ov.year.active_days }) }}</span></div>
<div class="stat"><b :class="{empty: !ov.best_hour}">{{bestHourLabel(ov.best_hour)}}</b><span class="meta">{{ $t('最佳专注时段') }}</span></div></div>
<template v-if="ov"><h2 class="sec">{{ $t('今年专注') }}</h2>
<p v-if="!heatDays.length" class="hint">{{ $t('今年的逐日专注数据没回来，刷新一下再看；上面的今年总数不受影响。') }}</p>
<template v-else>
<div class="heat-wrap" ref="heatWrap" role="img" :aria-label="$t('今年专注热力图：有专注 {a} 天，共 {b}', { a: ov.year.active_days, b: fmtMinutes(ov.year.minutes) })">
<div class="heat-months" aria-hidden="true"><span v-for="(m,i) in heatMonths" :key="i" class="heat-month">{{m}}</span></div>
<div class="heat-grid">
<template v-for="(c,i) in heatCells" :key="i"><span v-if="!c" class="heat-cell blank"></span>
<button v-else type="button" tabindex="-1" class="heat-cell" :class="['lv'+c.level,{sel:heatSel&&heatSel.date===c.date}]"
:aria-label="heatLabel(c)" :title="heatLabel(c)" @mouseenter="heatSel=c" @click="heatSel=c" @focus="heatSel=c"></button></template>
</div></div>
<p class="heat-sel" aria-live="polite">{{heatSel?heatLabel(heatSel):$t('把鼠标放到格子上，或点一下格子，看那天专注了多久')}}</p>
<div class="heat-legend"><span>{{ $t('少') }}</span><i class="heat-cell lv0"></i><span>0</span><i class="heat-cell lv1"></i><span>&lt;25</span><i class="heat-cell lv2"></i><span>25–59</span><i class="heat-cell lv3"></i><span>60–119</span><i class="heat-cell lv4"></i><span>≥120{{ $t('分钟') }}</span><span>{{ $t('多') }}</span></div>
<p v-if="!ov.year.minutes" class="hint">{{ $t('今年还没有专注记录，格子都是空的；上面开始第一次专注，这里就会亮起来。') }}</p>
</template></template>
<template v-if="ov.week.by_category?.length"><h2 class="sec">{{ $t('本周各分类专注') }}</h2>
<div v-for="c in ov.week.by_category" :key="c.name" class="row"><div class="row-main"><span>{{c.name}}</span></div>
<span class="meta">{{ $t('{a} · {b} 次', { a: fmtMinutes(c.minutes), b: c.sessions }) }}</span></div></template>
<h2 class="sec">{{ $t('分类') }}</h2>
<div class="form"><input v-model="newCat" :aria-label="$t('新分类，如 背单词')" :placeholder="$t('新分类，如 背单词')" maxlength="16"/><button class="btn" :disabled="busy||!newCat.trim()" @click="addCat">{{ $t('添加') }}</button></div>
<div v-if="!cats.length" class="hint">{{ $t('还没有分类，上面加一个（如背单词），开始专注时就能选。') }}</div>
<div v-for="c in cats" :key="c.id" class="row"><div class="row-main"><span>{{c.name}}</span></div>
<template v-if="renameId===c.id"><input v-model="renameName" maxlength="16" :aria-label="$t('新分类名')" :placeholder="$t('新名字')" @keyup.enter="saveRename(c)"/>
<button class="btn primary" :disabled="busy||!renameName.trim()" @click="saveRename(c)">{{ $t('保存') }}</button>
<button class="btn" :disabled="busy" @click="renameId=null">{{ $t('取消') }}</button></template>
<template v-else><button class="btn" :disabled="busy" @click="renameId=c.id;renameName=c.name">{{ $t('改名') }}</button>
<button class="btn" :disabled="busy" @click="delCat(c)">{{ $t('删除') }}</button></template></div>
<h2 class="sec">{{ $t('最近记录') }}</h2>
<div v-if="!records.length" class="hint">{{ $t('还没有专注记录，上面选个时长开始第一次专注') }}</div>
<div v-for="r in records" :key="r.id" class="row"><div class="row-main">
<span>{{r.category||$t('未分类')}} · {{fmtMinutes(r.actual_min??r.duration_min)}}<span class="tag">{{r.status==='done'?$t('完成'):$t('放弃')}}</span></span>
<span class="meta">{{String(r.started_at||'').slice(0,16)}}<template v-if="r.doc_title"> · {{r.doc_title}}</template></span></div>
<select :value="r.category_id??''" :aria-label="$t('改这条记录的分类')" @change="move(r,$event)"><option value="">{{ $t('未分类') }}</option>
<option v-for="c in cats" :key="c.id" :value="c.id">{{c.name}}</option></select>
<button class="btn" :disabled="busy" @click="delRec(r)">{{ $t('删除') }}</button></div>
</template></div></template>
<script setup>
import { t as tr } from '@/i18n/index.js'
import {ref,computed,nextTick,onMounted,onUnmounted} from 'vue';import {useRoute} from 'vue-router';import {confirmDialog} from '@/utils/confirm.js';import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {fmtMinutes,bestHourLabel,errMsg} from '@/utils/webSync3.js'
const ov=ref(null),cats=ref([]),records=ref([]),loading=ref(true),mins=ref(25),catId=ref(null),newCat=ref('')
// 从计划页「去专注」进来带 plan_id：开始时发给后端，完成后推进该计划
const route=useRoute()
const planId=computed(()=>{const n=Number(route.query.plan_id);return Number.isInteger(n)&&n>0?n:null})
const planTitle=computed(()=>typeof route.query.plan_title==='string'?route.query.plan_title:'')
const customMins=ref(40)
const validMins=computed(()=>mins.value!=='custom'||(Number.isInteger(customMins.value)&&customMins.value>=1&&customMins.value<=180))
const session=ref(null),sessionCat=ref(''),remain=ref(''),loadError=ref(''),busy=ref(false),paused=ref(false);let timer=null,endAt=0,autoFinishTried=false,pausedRemainSec=0
let loadSeq=0
async function load(){const seq=++loadSeq;if(!ov.value)loading.value=true;try{const got=await Promise.all([
api.get('/focus/overview').then(r=>r.data),api.get('/focus/categories').then(r=>r.data.categories||[]),
api.get('/focus/records').then(r=>r.data.records||[])]);if(seq!==loadSeq)return;[ov.value,cats.value,records.value]=got;
loadError.value='';await restore()}catch(e){if(!ov.value)loadError.value=errMsg(e,tr('专注加载失败'))}
// heatInit 必须在 loading 关掉后跑：loading 时热力图还没渲染，
// heatWrap 为空、窄屏滚不到最近月份（2026-12-31 截图实测停在 1–6 月）
loading.value=false;heatInit()}
// 刷新/重进恢复：服务端有进行中的就接上计时（剩余以服务端 remaining_sec 为准）；
// 过期未结自动收尾一次，失败留手动按钮、不每秒重试。
async function restore(seq=loadSeq){try{const r=await api.get('/focus/current');if(seq!==loadSeq)return;const s=r.data.session;
if(!s){if(session.value&&!busy.value){clearInterval(timer);session.value=null;paused.value=false}return}
session.value=s;sessionCat.value=s.category_name||'';paused.value=!!s.paused;
clearInterval(timer);
if(s.paused){pausedRemainSec=s.remaining_sec||0;remain.value=fmtRemain(pausedRemainSec);return}
endAt=Date.now()+(s.remaining_sec||0)*1000;tick();timer=setInterval(tick,1000);
if(s.expired&&!autoFinishTried&&!busy.value){autoFinishTried=true;finish('done')}}catch(e){/* 恢复失败不挡页面，开始按钮照常 */}}
function fmtRemain(sec){const s=Math.max(0,Math.round(sec));return `${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`}
async function pauseFocus(){if(!session.value||busy.value||paused.value)return;busy.value=true;
try{const r=await api.post('/focus/pause',{session_id:session.value.id});const s=r.data.session;
paused.value=true;pausedRemainSec=s.remaining_sec||0;remain.value=fmtRemain(pausedRemainSec);clearInterval(timer);timer=null;
toast.success(r.data.already_paused?tr('已经是暂停状态了'):tr('已暂停，回来点继续专注'))}
catch(e){toast.error(errMsg(e,tr('暂停没保存，计时还在走，点一次重试')))}busy.value=false}
async function resumeFocus(){if(!session.value||busy.value||!paused.value)return;busy.value=true;
try{const r=await api.post('/focus/resume',{session_id:session.value.id});const s=r.data.session;
paused.value=false;autoFinishTried=false;endAt=Date.now()+(s.remaining_sec||0)*1000;
clearInterval(timer);tick();timer=setInterval(tick,1000);toast.success(tr('继续专注'))}
catch(e){toast.error(errMsg(e,tr('恢复没保存，还在暂停，点一次重试')))}busy.value=false}
function tick(){if(paused.value)return;const s=Math.max(0,Math.round((endAt-Date.now())/1000));remain.value=`${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`;if(s<=0&&!autoFinishTried&&!busy.value){autoFinishTried=true;finish('done')}}
async function start(){if(busy.value||!validMins.value)return;loadSeq++;const dur=mins.value==='custom'?customMins.value:mins.value;busy.value=true;try{const r=await api.post('/focus/start',{duration_min:dur,category_id:catId.value,plan_id:planId.value});session.value=r.data.session;
sessionCat.value=cats.value.find(c=>c.id===catId.value)?.name||'';paused.value=false;endAt=Date.now()+dur*60000;autoFinishTried=false;clearInterval(timer);tick();timer=setInterval(tick,1000)}catch(e){toast.error(errMsg(e,tr('开始失败，没开始计时，点一次重试')))}busy.value=false}
async function finish(st){if(!session.value||busy.value)return;loadSeq++;busy.value=true;const id=session.value.id;
try{await api.post('/focus/finish',{session_id:id,status:st});clearInterval(timer);timer=null;session.value=null;paused.value=false;autoFinishTried=false;toast.success(st==='done'?tr('专注完成'):tr('已放弃这次'));load()}catch(e){toast.error(errMsg(e,tr('结束没保存，这次专注还在，点一次重试')))}busy.value=false}
async function addCat(){if(!newCat.value.trim()||busy.value)return;busy.value=true;try{await api.post('/focus/categories',{name:newCat.value.trim()});newCat.value='';load()}catch(e){toast.error(errMsg(e,tr('添加失败，分类名还在')))}busy.value=false}
const renameId=ref(null),renameName=ref('')
async function saveRename(c){if(busy.value||!renameName.value.trim())return;busy.value=true;
try{await api.put('/focus/categories/'+c.id,{name:renameName.value.trim()});renameId.value=null;toast.success(tr('分类改名了，旧记录也跟着改'));load()}
catch(e){toast.error(errMsg(e,tr('改名没保存，名字还在输入框里')))}busy.value=false}
async function delCat(c){try{await confirmDialog(tr('删除分类「{a}」？已有记录会变成未分类。', { a: c.name }),tr('确认删除'),{confirmButtonText:tr('删除'),cancelButtonText:tr('再想想'),type:'warning'})}catch{return}
busy.value=true;try{await api.delete('/focus/categories/'+c.id);load()}catch(e){toast.error(errMsg(e,tr('删除失败，分类还在')))}busy.value=false}
async function delRec(r){try{await confirmDialog(tr('删除这条专注记录？删了统计也会跟着少。'),tr('确认删除'),{confirmButtonText:tr('删除'),cancelButtonText:tr('再想想'),type:'warning'})}catch{return}
busy.value=true;try{await api.delete('/focus/records/'+r.id);load()}catch(e){toast.error(errMsg(e,tr('删除失败，记录还在')))}busy.value=false}
async function move(r,ev){const old=r.category_id??'';try{await api.patch('/focus/records/'+r.id,{category_id:ev.target.value?Number(ev.target.value):null});load()}catch(e){ev.target.value=old;toast.error(errMsg(e,tr('改分类失败，已恢复原分类')))}}
// 全年热力图：后端 year.days 是 1 月 1 日到今天逐日分钟（0 填充），
// 按周排成 GitHub 式格子（列=周、行=周一到周日），窄屏横滑看全年。
const heatWrap=ref(null),heatSel=ref(null)
const heatDays=computed(()=>Array.isArray(ov.value?.year?.days)?ov.value.year.days:[])
const heatLevel=m=>m<=0?0:m<25?1:m<60?2:m<120?3:4
const heatCells=computed(()=>{const days=heatDays.value;if(!days.length)return[]
const first=new Date(days[0].date+'T00:00:00');const pad=(first.getDay()+6)%7
const cells=Array(pad).fill(null)
for(const d of days)cells.push({date:d.date,minutes:d.minutes||0,sessions:d.sessions||0,level:heatLevel(d.minutes||0)})
while(cells.length%7)cells.push(null);return cells})
// 月份刻度：每列一周，某月 1 日落在哪列就在哪列标「N月」，
// 与格子同宽（11+3）对齐；相邻太近的跳过免得挤成一团。
const heatMonths=computed(()=>{const days=heatDays.value;if(!days.length)return[]
const first=new Date(days[0].date+'T00:00:00');const pad=(first.getDay()+6)%7
const cols=Math.ceil((pad+days.length)/7);const out=Array(cols).fill('')
let lastCol=-3
days.forEach((d,i)=>{const[,m,dd]=d.date.split('-');const col=Math.floor((pad+i)/7)
if((dd==='01'||i===0)&&col-lastCol>=3){out[col]=tr(parseInt(m)+'月');lastCol=col}})
return out})
function heatLabel(c){const[,m,d]=c.date.split('-');return tr('{a}月{b}日 · {c}', { a: parseInt(m), b: parseInt(d), c: c.minutes>0?tr('专注 {a} 分钟',{a:c.minutes})+(c.sessions?tr('（{a} 次）',{a:c.sessions}):''):tr('没专注') })}
// 数据回来后默认选中最近有专注的一天（没有就今天），并把横滑滚到最近
function heatInit(){const days=heatDays.value;if(!days.length)return
// 回前台刷新不重置：用户已点的那天还在数据里就保留选中与滚动位置
if(heatSel.value && days.some(d=>d.date===heatSel.value.date))return
const last=[...days].reverse().find(d=>d.minutes>0)||days[days.length-1]
heatSel.value={date:last.date,minutes:last.minutes||0,sessions:last.sessions||0,level:heatLevel(last.minutes||0)}
nextTick(()=>{if(heatWrap.value)heatWrap.value.scrollLeft=heatWrap.value.scrollWidth})}
const onVis=()=>{if(!document.hidden)load()}
onMounted(()=>{load();window.addEventListener('zhiyu:net-recovered',load);document.addEventListener('visibilitychange',onVis)})
onUnmounted(()=>{clearInterval(timer);window.removeEventListener('zhiyu:net-recovered',load);document.removeEventListener('visibilitychange',onVis)})
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:8px;margin-bottom:10px}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;min-width:40px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight: var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.box-count{font-size:var(--fs-sm);color:var(--text2)} .box-tip{text-align:center;padding:24px 0;color:var(--text2)}
.sec{font-family:var(--font-display);font-size:15px;color:var(--text1);margin:14px 0 6px}
.row{display:flex;align-items:center;gap:10px;padding:9px 4px;min-height:40px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:180px;display:flex;flex-direction:column;gap:3px}.meta{font-size:var(--fs-sm);color:var(--text2)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.on{background:var(--brand-1);color:#fff;border-color:var(--brand-1)}
input,select{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 14px;font-size:var(--fs-sm);font-family:inherit}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.hint{font-size:var(--fs-xs);color:var(--text2)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.stat{border:1px solid var(--border);border-radius:14px;padding:12px;color:var(--text1)}.stat b{display:block;font-size:19px;font-family:var(--font-display)} .stat b.empty{font-size:16px;line-height:1.5}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:2px 10px;color:var(--text2)}
.done{text-align:center;padding:20px 0;color:var(--text1)}.btn{min-height:40px}input,select{min-height:40px}
.heat-wrap{overflow-x:auto;max-width:100%;padding:4px 2px 8px;box-sizing:border-box}
.heat-months{display:flex;gap:3px;width:max-content;margin-bottom:3px}
.heat-month{width:11px;flex-shrink:0;font-size:10px;line-height:1.2;color:var(--text2);white-space:nowrap;overflow:visible}
.heat-grid{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,11px);grid-auto-columns:11px;gap:3px;width:max-content}
.heat-cell{width:11px;height:11px;border:none;padding:0;border-radius:2px;background:color-mix(in srgb, var(--border) 60%,transparent);cursor:pointer}
.heat-cell.blank{background:transparent;cursor:default}
.heat-cell.lv1{background:color-mix(in srgb, var(--brand-1) 28%,transparent)}
.heat-cell.lv2{background:color-mix(in srgb, var(--brand-1) 50%,transparent)}
.heat-cell.lv3{background:color-mix(in srgb, var(--brand-1) 74%,transparent)}
.heat-cell.lv4{background:var(--brand-1)}
.heat-cell.sel{outline:2px solid var(--text1);outline-offset:1px}
.heat-sel{font-size:var(--fs-sm);color:var(--text1);margin:2px 0 0}
.heat-legend{display:flex;align-items:center;gap:4px;margin-top:6px;font-size:var(--fs-xs);color:var(--text2);flex-wrap:wrap}
.heat-legend .heat-cell{cursor:default}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
@media(max-width:480px){.stats{grid-template-columns:repeat(2,1fr);gap:10px}.stat{padding:12px}.stat b{font-size:18px;white-space:nowrap}.stat b.empty{font-size:14px;white-space:normal}}
/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>
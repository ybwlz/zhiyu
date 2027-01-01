<!-- 外部接入：两步配对（复制 skill 链接→输 8 位码确认）/手动令牌/权限开关/撤销删除/调用记录。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()" :aria-label="$t('返回')">←</button><h1 class="box-title">{{ $t('外部接入') }}</h1></div>
<p class="hint">{{ $t('把知屿接给外部 AI 用，两步就好，不用自己填令牌。') }}</p>
<h2 class="sec">{{ $t('第一步：把链接发给对方 AI') }}</h2>
<p class="hint">{{ $t('复制下面这条链接，发给要接入的 AI，它会自己装好并申请连接。') }}</p>
<div class="form"><input class="grow" readonly :value="SKILL_URL" @focus="$event.target.select()"/>
<button class="btn primary" @click="copy(SKILL_URL)">{{ $t('复制链接') }}</button></div>
<h2 class="sec">{{ $t('第二步：输入配对码确认') }}</h2>
<p class="hint">{{ $t('对方 AI 会给你一个 8 位配对码（也可能让你扫二维码，扫完会直接跳到这里）。输进来核对是谁在连，再确认。') }}</p>
<div class="form"><input v-model="pairCode" :aria-label="$t('8 位配对码，如 ABCD-2345')" :placeholder="$t('8 位配对码，如 ABCD-2345')" maxlength="9" @keyup.enter="lookupPair" @input="pairing=null;pairingCode=''"/>
<button class="btn primary" :disabled="pairLooking||!normalizePairCode(pairCode)" @click="lookupPair">{{pairLooking?$t('核对中…'):$t('核对配对码')}}</button></div>
<div v-if="pairError" class="hint">{{pairError}}</div>
<div v-if="pairing" class="row"><div class="row-main">
<b>{{ $t('「{name}」想连接你的知屿',{name:pairing.client_name}) }}</b>
<span class="meta">{{ $t('申请权限：{perms} · {status}',{perms:pairPermText,status:$t(pairingStatusLabel(pairing.status))}) }}</span>
<span v-if="pairing.status==='pending'" class="meta">{{ $t('确认后它能按上面的权限读写你的笔记；删除东西仍要你在这里逐条批准。之后随时可在下面撤销。') }}</span>
<span v-else-if="pairing.status==='expired'" class="meta">{{ $t('这个配对码过期了，还没连上。让对方 AI 重新生成一个配对码（或重新扫二维码），再把新码输进来确认。') }}</span>
<span v-else-if="pairing.status==='denied'" class="meta">{{ $t('这个配对请求已被拒绝，对方连不上。想连的话让对方重新生成配对码再确认。') }}</span>
<span v-else-if="pairing.status==='approved'" class="meta">{{ $t('已经连接好了，对方现在能按上面的权限用；想收回在下面「我的接入」里撤销。') }}</span>
</div>
<template v-if="pairing.status==='pending'">
<button class="btn primary" :disabled="pairDeciding" @click="decidePair(true)">{{pairDeciding?$t('处理中…'):$t('确认连接')}}</button>
<button class="btn" :disabled="pairDeciding" @click="decidePair(false)">{{ $t('拒绝') }}</button>
</template></div>
<h2 class="sec">{{ pendingCount ? $t('待确认的删除请求（{n} 条）',{n:pendingCount}) : $t('待确认的删除请求') }}</h2>
<p class="hint">{{ $t('外部 AI 想删东西时不会直接删，先挂在这里等你点头。你批准才真删，拒绝或过期都不删。') }}</p>
<div v-if="confLoading" class="box-tip">{{ $t('加载中…') }}</div>
<div v-else-if="confError" class="hint">{{confError}} <button class="btn" @click="loadConfirmations">{{ $t('再试一次') }}</button></div>
<EmptyState v-else-if="!confirmations.length" icon="bot" :title="$t('没有待确认的删除请求')" :text="$t('外部 AI 提出删除时，会先出现在这里等你批准')" />
<div v-for="c in confirmations" :key="c.id" class="row"><div class="row-main">
<b>{{ $t('{who} 想{action}',{who:whoText(c),action:$t(confirmActionLabel(c.action))}) }}</b>
<span>{{confirmWhat(c)}}</span>
<span class="meta"><template v-if="c.created_at">{{ $t('{time} 提出 · ',{time:String(c.created_at).slice(0,16)}) }}</template>{{confirmWhen(c)}}</span>
</div>
<button class="btn primary" :disabled="decidingId===c.id" @click="decide(c,true)">{{decidingId===c.id?$t('处理中…'):$t('批准删除')}}</button>
<button class="btn" :disabled="decidingId===c.id" @click="decide(c,false)">{{ $t('拒绝，不删') }}</button>
</div>
<h2 class="sec">{{ $t('手动新建接入（不用配对时）') }}</h2>
<div class="form"><input class="grow" v-model="name" :aria-label="$t('给这个接入起个名，如 我的电脑')" :placeholder="$t('给这个接入起个名，如 我的电脑')" maxlength="64"/>
<select v-model="days"><option :value="null">{{ $t('永不过期') }}</option><option :value="30">{{ $t('30 天') }}</option><option :value="90">{{ $t('90 天') }}</option><option :value="365">{{ $t('365 天') }}</option></select>
<button class="btn primary" :disabled="creating||foldersLoading||!!foldersError" @click="create">{{creating?$t('新建中…'):$t('新建')}}</button></div>
<div class="scope-box">
<p class="hint">{{ $t('建之前先勾它能看哪些文件夹，新建时就能限定，不用建完再改。一个不勾，就是能看全部文件夹。子文件夹要单独勾，不会跟着父文件夹一起放行；限定之后，没放进文件夹的笔记它也看不到。') }}</p>
<div v-if="foldersLoading" class="hint">{{ $t('文件夹加载中…') }}</div>
<div v-else-if="foldersError" class="hint">{{ $t('{e}，先别新建',{e:foldersError}) }} <button class="btn" @click="loadFolders">{{ $t('再试一次') }}</button></div>
<div v-else-if="!flatFolders.length" class="hint">{{ $t('你还没有文件夹，那就先全部放行；以后建了文件夹，可在下面这个接入里再限定。') }}</div>
<label v-for="f in flatFolders" :key="'new-'+f.id" class="scope-row" :style="{paddingLeft:(8+f.depth*22)+'px'}">
<input type="checkbox" :checked="createSel.includes(f.id)" @change="createSel=toggleFolderId(createSel,f.id)"/><span>{{f.name}}</span></label>
<p class="hint">{{scopeSummary(createSel,flatFolders)}}</p>
</div>
<div v-if="newToken" class="row"><div class="row-main"><b>{{ $t('令牌只显示这一次，复制保存好') }}</b><span class="meta" style="word-break:break-all">{{newToken}}</span></div>
<button class="btn" @click="copy(newToken)">{{ $t('复制令牌') }}</button></div>
<h2 class="sec">{{ $t('我的接入') }}</h2>
<div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
<div v-else-if="clientsError" class="hint">{{clientsError}} <button class="btn" @click="load">{{ $t('重新加载') }}</button></div>
<EmptyState v-else-if="!clients.length" icon="bot" :title="$t('还没有接入')" :text="$t('按上面两步把链接发给对方 AI，或手动新建一个')" />
<div v-for="c in clients" :key="c.id" class="row"><div class="row-main">
<b>{{c.name}} <span class="tag">{{mcpStatusLabel(c.status)}}</span></b>
<span class="meta">{{ $t('{prefix}… · 调用 {n} 次',{prefix:c.token_prefix,n:c.call_count}) }}<template v-if="c.last_used_at">{{ $t(' · 最近 {time}',{time:String(c.last_used_at).slice(0,16)}) }}</template><template v-if="c.expires_at">{{ $t(' · {date} 过期',{date:String(c.expires_at).slice(0,10)}) }}</template></span>
<span v-if="c.status==='active'" class="form"><button v-for="k in ['read','draft','publish']" :key="k" class="btn" :class="{on:c.permissions?.[k]}" :aria-pressed="!!c.permissions?.[k]" :disabled="togglingId===c.id" @click="toggle(c,k)">{{permLabel(k)}}</button>
<button class="btn" @click="openScope(c)">{{ $t('能看哪些文件夹') }}</button></span>
<span v-if="c.status==='active'" class="meta">{{scopeSummary(c.folder_ids,flatFolders)}}</span>
<span v-else class="meta">{{c.status==='expired'?$t('已过期，令牌已失效，不能再改；要继续用请重新新建接入'):$t('已撤销，令牌已失效；要继续用请重新新建接入')}}</span>
</div>
<button v-if="c.status==='active'" class="btn" :disabled="revokingId===c.id" @click="revoke(c)">{{revokingId===c.id?$t('撤销中…'):$t('撤销')}}</button>
<button v-else class="btn" :disabled="deletingId===c.id" @click="del(c)">{{deletingId===c.id?$t('删除中…'):$t('删除记录')}}</button>
<div v-if="scopeFor===c.id" class="scope-box">
<p class="hint">{{ $t('勾上这个接入能看的文件夹。一个不勾，就是能看全部文件夹。子文件夹要单独勾，不会跟着父文件夹一起放行；限定之后，没放进文件夹的笔记它也看不到。') }}</p>
<div v-if="foldersLoading" class="hint">{{ $t('文件夹加载中…') }}</div>
<div v-else-if="foldersError" class="hint">{{foldersError}} <button class="btn" @click="loadFolders">{{ $t('再试一次') }}</button></div>
<div v-else-if="!flatFolders.length" class="hint">{{ $t('你还没有文件夹，先去书房建一个，再回来限定范围。') }}</div>
<label v-for="f in flatFolders" :key="f.id" class="scope-row" :style="{paddingLeft:(8+f.depth*22)+'px'}">
<input type="checkbox" :checked="scopeSel.includes(f.id)" @change="scopeSel=toggleFolderId(scopeSel,f.id)"/><span>{{f.name}}</span></label>
<p class="hint">{{scopeSummary(scopeSel,flatFolders)}}</p>
<div class="form"><button class="btn primary" :disabled="scopeSaving||foldersLoading||!!foldersError" @click="saveScope(c)">{{scopeSaving?$t('保存中…'):$t('保存范围')}}</button>
<button class="btn" :disabled="scopeSaving" @click="scopeFor=null">{{ $t('取消') }}</button></div>
</div></div>
<h2 class="sec">{{ $t('调用记录') }}</h2>
<div v-if="auditLoading" class="hint">{{ $t('加载中…') }}</div>
<div v-else-if="auditError" class="hint">{{auditError}} <button class="btn" @click="loadAudit">{{ $t('重新加载') }}</button></div>
<div v-else-if="!audit.length" class="hint">{{ $t('暂无调用记录') }}</div>
<div v-for="(a,i) in audit" :key="i" class="row"><div class="row-main"><span>{{ $t(auditToolLabel(a.tool_name)) }}<template v-if="a.success===false">{{ $t('（没成功）') }}</template></span>
<span class="meta">{{String(a.created_at||'').slice(0,16)}}<template v-if="a.client_name"> · {{a.client_name}}</template></span></div></div>
</div></template>
<script setup>
import {ref,computed,onMounted} from 'vue';import {useRoute} from 'vue-router';import {confirmDialog} from '@/utils/confirm.js'
import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {mcpStatusLabel,permLabel,errMsg} from '@/utils/webSync3.js';import EmptyState from '@/components/EmptyState.vue'
import {flattenFolders,scopeSummary,toggleFolderId,normalizeSelected,scopePayload,createPayload} from '@/utils/webMcpScope.js'
import {confirmActionLabel,confirmWho,confirmWhat,confirmWhen,normalizeConfirmations,pendingCountOf,removeDecided,decideErrorMsg,decideSuccessMsg} from '@/utils/webMcpConfirm.js'
import {SKILL_URL,normalizePairCode,auditToolLabel,pairingStatusLabel} from '@/utils/webAiMcp.js'
import {t} from '@/i18n/index.js'
const whoText=c=>{const w=confirmWho(c);return w==='未命名接入'?t(w):w}
const clients=ref([]),audit=ref([]),loading=ref(true),name=ref(''),days=ref(null),newToken=ref('')
const clientsError=ref(''),auditError=ref(''),auditLoading=ref(true)
const creating=ref(false),togglingId=ref(null),revokingId=ref(null),deletingId=ref(null)
let loadSeq=0
async function load(){const seq=++loadSeq;loading.value=true;clientsError.value=''
try{const r=await api.get('/mcp/clients');if(seq!==loadSeq)return;clients.value=r.data.clients||[]}
catch(e){if(seq===loadSeq)clientsError.value=t('接入列表没加载出来：{e}',{e:errMsg(e,t('请检查网络'))})}
if(seq===loadSeq){loading.value=false;loadAudit()}}
let auditSeq=0
async function loadAudit(){const seq=++auditSeq;auditLoading.value=true;auditError.value=''
try{const r=await api.get('/mcp/audit',{params:{page_size:20}});if(seq!==auditSeq)return;audit.value=r.data.logs||[]}
catch(e){if(seq===auditSeq)auditError.value=t('调用记录没加载出来：{e}',{e:errMsg(e,t('请检查网络'))})}
if(seq===auditSeq)auditLoading.value=false}
const createSel=ref([])
async function create(){if(creating.value)return;creating.value=true
const sentName=name.value,sentSel=[...createSel.value]
try{const r=await api.post('/mcp/clients',createPayload(sentName,days.value,sentSel));newToken.value=r.data.token||r.data.plain_token||''
if(name.value===sentName)name.value=''
if(createSel.value.length===sentSel.length&&createSel.value.every(id=>sentSel.includes(id)))createSel.value=[]
toast.success(t('接入建好了'));load()}
catch(e){toast.error(errMsg(e,t('新建失败')))}
creating.value=false}
async function toggle(c,k){if(togglingId.value)return;togglingId.value=c.id
const nextPerm=!c.permissions?.[k]
try{const r=await api.patch('/mcp/clients/'+c.id,{permissions:{[k]:nextPerm}})
const cur=clients.value.find(x=>x.id===c.id)||c
if(r.data.client)Object.assign(cur,r.data.client);else cur.permissions={...cur.permissions,[k]:nextPerm}
c.permissions=cur.permissions
toast.success(t('「{name}」的「{perm}」权限已{state}',{name:c.name,perm:permLabel(k),state:t(c.permissions?.[k]?'打开':'关闭',{ctx:'perm'})}))}
catch(e){toast.error(t('权限没改成功：{e}',{e:errMsg(e,t('请再试一次'))}))}
togglingId.value=null}
async function revoke(c){if(revokingId.value)return
try{await confirmDialog(t('撤销「{name}」？它的令牌立刻失效。',{name:c.name}),t('撤销接入'),{confirmButtonText:t('撤销'),cancelButtonText:t('再想想')})}catch{return}
revokingId.value=c.id
try{await api.post('/mcp/clients/'+c.id+'/revoke');toast.success(t('已撤销'));load()}
catch(e){toast.error(t('没撤销成功：{e}',{e:errMsg(e,t('请再试一次'))}))}
revokingId.value=null}
async function del(c){if(deletingId.value)return
try{await confirmDialog(t('删除这条接入记录「{name}」？记录删了就找不回来。',{name:c.name}),t('删除记录'),{confirmButtonText:t('删除'),cancelButtonText:t('再想想')})}catch{return}
deletingId.value=c.id
try{await api.delete('/mcp/clients/'+c.id);clients.value=clients.value.filter(x=>x.id!==c.id);toast.success(t('记录已删除'))}
catch(e){toast.error(t('没删掉：{e}',{e:errMsg(e,t('请再试一次'))}))}
deletingId.value=null}

// 两步配对：输 8 位码核对是谁在连，确认/拒绝（二维码扫进来带 ?code= 自动核对）
const route=useRoute()
const pairCode=ref(''),pairing=ref(null),pairingCode=ref(''),pairError=ref(''),pairLooking=ref(false),pairDeciding=ref(false)
const pairPermText=computed(()=>{const p=pairing.value?.permissions||{}
const on=['read','draft','publish','pets_submit'].filter(k=>p[k]).map(permLabel)
return on.length?on.join('、'):permLabel('read')})
async function lookupPair(){const code=normalizePairCode(pairCode.value)
if(!code||pairLooking.value)return;pairLooking.value=true;pairError.value='';pairing.value=null;pairingCode.value=''
try{const r=await api.get('/mcp/pairing/'+code)
// 核对期间输入框被改过：这份结果不算数，别拿它批准另一个码
if(normalizePairCode(pairCode.value)===code){pairing.value=r.data.pairing;pairingCode.value=code}}
catch(e){if(normalizePairCode(pairCode.value)===code)pairError.value=errMsg(e,t('配对码没核对上，检查一下再输'))}
pairLooking.value=false}
async function decidePair(approve){const code=pairingCode.value
if(!code||pairDeciding.value)return;pairDeciding.value=true
try{const r=await api.post('/mcp/pairing/'+code+(approve?'/approve':'/deny'))
pairing.value=r.data.pairing
toast.success(approve?t('已连接，对方 AI 现在能用了'):t('已拒绝，不会连接'))
if(approve)load()}
catch(e){toast.error(errMsg(e,approve?t('确认失败，请再试一次'):t('拒绝失败，请再试一次')))}
pairDeciding.value=false}
const copy=async text=>{try{await navigator.clipboard.writeText(text);toast.success(t('已复制'))}catch{toast.error(t('复制失败，手动选一下'))}}
const flatFolders=ref([]),foldersLoading=ref(false),foldersError=ref(''),foldersLoaded=ref(false)
const scopeFor=ref(null),scopeSel=ref([]),scopeSaving=ref(false)
let foldersSeq=0
async function loadFolders(){const seq=++foldersSeq;foldersLoading.value=true;foldersError.value=''
try{const r=await api.get('/folders');if(seq!==foldersSeq)return;flatFolders.value=flattenFolders(Array.isArray(r.data)?r.data:r.data?.folders||[]);foldersLoaded.value=true}
catch(e){if(seq===foldersSeq)foldersError.value=t('文件夹没加载出来：{e}',{e:errMsg(e,t('请检查网络'))})}
if(seq===foldersSeq)foldersLoading.value=false}
async function openScope(c){if(scopeFor.value===c.id){scopeFor.value=null;return}
scopeFor.value=c.id;scopeSel.value=[...(c.folder_ids||[])]
if(!foldersLoaded.value)await loadFolders()
if(scopeFor.value===c.id&&foldersLoaded.value)scopeSel.value=normalizeSelected(c.folder_ids,flatFolders.value)}
async function saveScope(c){if(scopeSaving.value)return;scopeSaving.value=true
const sel=[...scopeSel.value]
try{await api.patch('/mcp/clients/'+c.id,scopePayload(sel));toast.success(t('范围保存好了'));if(scopeFor.value===c.id)scopeFor.value=null;load()}
catch(e){toast.error(t('保存失败，范围没改动：{e}',{e:errMsg(e,t('请再试一次'))}))}
scopeSaving.value=false}

const confirmations=ref([]),pendingCount=ref(0),confLoading=ref(true),confError=ref(''),decidingId=ref(null)
let confSeq=0
async function loadConfirmations(){const seq=++confSeq;confLoading.value=true;confError.value=''
try{const r=await api.get('/mcp/confirmations');if(seq!==confSeq)return;confirmations.value=normalizeConfirmations(r.data);pendingCount.value=pendingCountOf(r.data)}
catch(e){if(seq===confSeq)confError.value=t('待确认列表没加载出来：{e}',{e:errMsg(e,t('请检查网络'))})}
if(seq===confSeq)confLoading.value=false}
async function decide(c,approve){if(decidingId.value)return;decidingId.value=c.id
try{const r=await api.post('/mcp/confirmations/'+c.id+(approve?'/approve':'/reject'))
toast.success(t(decideSuccessMsg(approve,r.data)));confirmations.value=removeDecided(confirmations.value,c.id);pendingCount.value=Math.max(0,pendingCount.value-1);loadConfirmations()}
catch(e){toast.error(t(decideErrorMsg(e?.response?.status,e?.response?.data?.error,approve)))
if([404,409,410].includes(e?.response?.status))loadConfirmations()}
decidingId.value=null}
onMounted(()=>{load();loadConfirmations();loadFolders()
const q=route.query.code;if(q){pairCode.value=String(q);lookupPair()}})
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:var(--sp-4)}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;min-width:40px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight: var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.box-count{font-size:var(--fs-sm);color:var(--text2)} .box-tip{text-align:center;padding:28px 0;color:var(--text2)}
.sec{font-family:var(--font-display);font-size:var(--fs-lg);color:var(--text1);margin:var(--sp-3) 0 var(--sp-2)}
.row{display:flex;align-items:center;gap:10px;padding:10px 4px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:180px;display:flex;flex-direction:column;gap:3px}.meta{font-size:var(--fs-sm);color:var(--text2)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;min-height:40px;box-sizing:border-box;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.on{background:var(--brand-1);color:#fff;border-color:var(--brand-1)}
input,select{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 14px;min-height:40px;box-sizing:border-box;font-size:var(--fs-sm);font-family:inherit}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.grow{flex:1;min-width:220px}.hint{font-size:var(--fs-xs);color:var(--text2)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px}
.stat{border:1px solid var(--border);border-radius:14px;padding:12px 14px;color:var(--text1)}.stat b{display:block;font-size:19px;font-family:var(--font-display)}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:2px 10px;color:var(--text2)}
.scope-box{flex-basis:100%;border:1px solid var(--border);border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:8px}
.scope-row{display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--text1);font-size:var(--fs-sm);padding-top:4px;padding-bottom:4px;min-height:40px;box-sizing:border-box}
.scope-row input{width:16px;height:16px;accent-color:var(--brand-1)}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>
<!-- MCP管理（网站版第三片）：接入列表/新建令牌只显一次/权限开关/撤销删除/调用记录。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()">←</button><h1 class="box-title">MCP管理</h1></div>
<p class="hint">把知屿接给外部 AI 用。接入地址：https://www.zhiyur.cn/api/mcp · <a href="/api/mcp/skill" target="_blank">技能说明</a></p>
<h2 class="sec">待确认的删除请求<template v-if="pendingCount">（{{pendingCount}} 条）</template></h2>
<p class="hint">外部 AI 想删东西时不会直接删，先挂在这里等你点头。你批准才真删，拒绝或过期都不删。</p>
<div v-if="confLoading" class="box-tip">加载中…</div>
<div v-else-if="confError" class="hint">{{confError}} <button class="btn" @click="loadConfirmations">再试一次</button></div>
<EmptyState v-else-if="!confirmations.length" icon="bot" title="没有待确认的删除请求" text="外部 AI 提出删除时，会先出现在这里等你批准" />
<div v-for="c in confirmations" :key="c.id" class="row"><div class="row-main">
<b>{{confirmWho(c)}} 想{{confirmActionLabel(c.action)}}</b>
<span>{{confirmWhat(c)}}</span>
<span class="meta"><template v-if="c.created_at">{{String(c.created_at).slice(0,16)}} 提出 · </template>{{confirmWhen(c)}}</span>
</div>
<button class="btn primary" :disabled="decidingId===c.id" @click="decide(c,true)">{{decidingId===c.id?'处理中…':'批准删除'}}</button>
<button class="btn" :disabled="decidingId===c.id" @click="decide(c,false)">拒绝，不删</button>
</div>
<h2 class="sec">新建接入</h2>
<div class="form"><input v-model="name" placeholder="给这个接入起个名，如 我的电脑" maxlength="64"/>
<select v-model="days"><option :value="null">永不过期</option><option :value="30">30 天</option><option :value="90">90 天</option><option :value="365">365 天</option></select>
<button class="btn primary" :disabled="foldersLoading||!!foldersError" @click="create">新建</button></div>
<div class="scope-box">
<p class="hint">建之前先勾它能看哪些文件夹，新建时就能限定，不用建完再改。一个不勾，就是能看全部文件夹。子文件夹要单独勾，不会跟着父文件夹一起放行；限定之后，没放进文件夹的笔记它也看不到。</p>
<div v-if="foldersLoading" class="hint">文件夹加载中…</div>
<div v-else-if="foldersError" class="hint">{{foldersError}}，先别新建 <button class="btn" @click="loadFolders">再试一次</button></div>
<div v-else-if="!flatFolders.length" class="hint">你还没有文件夹，那就先全部放行；以后建了文件夹，可在下面这个接入里再限定。</div>
<label v-for="f in flatFolders" :key="'new-'+f.id" class="scope-row" :style="{paddingLeft:(8+f.depth*22)+'px'}">
<input type="checkbox" :checked="createSel.includes(f.id)" @change="createSel=toggleFolderId(createSel,f.id)"/><span>{{f.name}}</span></label>
<p class="hint">{{scopeSummary(createSel,flatFolders)}}</p>
</div>
<div v-if="newToken" class="row"><div class="row-main"><b>令牌只显示这一次，复制保存好</b><span class="meta" style="word-break:break-all">{{newToken}}</span></div>
<button class="btn" @click="copy(newToken)">复制令牌</button></div>
<h2 class="sec">我的接入</h2>
<div v-if="loading" class="box-tip">加载中…</div>
<EmptyState v-else-if="!clients.length" icon="bot" title="还没有接入" text="新建一个，把令牌填到外部 AI 里" />
<div v-for="c in clients" :key="c.id" class="row"><div class="row-main">
<b>{{c.name}} <span class="tag">{{mcpStatusLabel(c.status)}}</span></b>
<span class="meta">{{c.token_prefix}}… · 调用 {{c.call_count}} 次<template v-if="c.last_used_at"> · 最近 {{String(c.last_used_at).slice(0,16)}}</template><template v-if="c.expires_at"> · {{String(c.expires_at).slice(0,10)}} 过期</template></span>
<span v-if="c.status==='active'" class="form"><button v-for="k in ['read','draft','publish']" :key="k" class="btn" :class="{on:c.permissions?.[k]}" @click="toggle(c,k)">{{permLabel(k)}}</button>
<button class="btn" :class="{on:(c.folder_ids||[]).length}" @click="openScope(c)">能看哪些文件夹</button></span>
<span v-if="c.status==='active'" class="meta">{{scopeSummary(c.folder_ids,flatFolders)}}</span>
</div>
<button v-if="c.status==='active'" class="btn" @click="revoke(c)">撤销</button>
<button v-else class="btn" @click="del(c)">删除记录</button>
<div v-if="scopeFor===c.id" class="scope-box">
<p class="hint">勾上这个接入能看的文件夹。一个不勾，就是能看全部文件夹。子文件夹要单独勾，不会跟着父文件夹一起放行；限定之后，没放进文件夹的笔记它也看不到。</p>
<div v-if="foldersLoading" class="hint">文件夹加载中…</div>
<div v-else-if="foldersError" class="hint">{{foldersError}} <button class="btn" @click="loadFolders">再试一次</button></div>
<div v-else-if="!flatFolders.length" class="hint">你还没有文件夹，先去书房建一个，再回来限定范围。</div>
<label v-for="f in flatFolders" :key="f.id" class="scope-row" :style="{paddingLeft:(8+f.depth*22)+'px'}">
<input type="checkbox" :checked="scopeSel.includes(f.id)" @change="scopeSel=toggleFolderId(scopeSel,f.id)"/><span>{{f.name}}</span></label>
<p class="hint">{{scopeSummary(scopeSel,flatFolders)}}</p>
<div class="form"><button class="btn primary" :disabled="scopeSaving||foldersLoading||!!foldersError" @click="saveScope(c)">{{scopeSaving?'保存中…':'保存范围'}}</button>
<button class="btn" :disabled="scopeSaving" @click="scopeFor=null">取消</button></div>
</div></div>
<h2 class="sec">调用记录</h2>
<div v-if="!audit.length" class="hint">暂无调用记录</div>
<div v-for="(a,i) in audit" :key="i" class="row"><div class="row-main"><span>{{a.tool_name||a.tool||a.action||'调用'}}</span>
<span class="meta">{{String(a.created_at||'').slice(0,16)}}<template v-if="a.client_name"> · {{a.client_name}}</template></span></div></div>
</div></template>
<script setup>
import {ref,onMounted} from 'vue';import {ElMessageBox} from 'element-plus'
import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {mcpStatusLabel,permLabel,errMsg} from '@/utils/webSync3.js';import EmptyState from '@/components/EmptyState.vue'
import {flattenFolders,scopeSummary,toggleFolderId,normalizeSelected,scopePayload,createPayload} from '@/utils/webMcpScope.js'
import {confirmActionLabel,confirmWho,confirmWhat,confirmWhen,normalizeConfirmations,pendingCountOf,removeDecided,decideErrorMsg,decideSuccessMsg} from '@/utils/webMcpConfirm.js'
const clients=ref([]),audit=ref([]),loading=ref(true),name=ref(''),days=ref(null),newToken=ref('')
async function load(){loading.value=true;try{clients.value=(await api.get('/mcp/clients')).data.clients||[]}catch(e){toast.error(errMsg(e,'加载失败'))}
try{audit.value=(await api.get('/mcp/audit',{params:{page_size:20}})).data.items||[]}catch{}loading.value=false}
const createSel=ref([])
async function create(){try{const r=await api.post('/mcp/clients',createPayload(name.value,days.value,createSel.value));newToken.value=r.data.token||r.data.plain_token||'';name.value='';createSel.value=[];toast.success('接入建好了');load()}catch(e){toast.error(errMsg(e,'新建失败'))}}
async function toggle(c,k){try{await api.patch('/mcp/clients/'+c.id,{permissions:{[k]:!c.permissions?.[k]}});load()}catch(e){toast.error(errMsg(e,'改权限失败'))}}
async function revoke(c){try{await ElMessageBox.confirm(`撤销「${c.name}」？它的令牌立刻失效。`,'撤销接入',{confirmButtonText:'撤销',cancelButtonText:'再想想'})}catch{return}
try{await api.post('/mcp/clients/'+c.id+'/revoke');toast.success('已撤销');load()}catch(e){toast.error(errMsg(e,'撤销失败'))}}
async function del(c){try{await api.delete('/mcp/clients/'+c.id);load()}catch(e){toast.error(errMsg(e,'删除失败'))}}
const copy=async t=>{try{await navigator.clipboard.writeText(t);toast.success('已复制')}catch{toast.error('复制失败，手动选一下')}}
const flatFolders=ref([]),foldersLoading=ref(false),foldersError=ref(''),foldersLoaded=ref(false)
const scopeFor=ref(null),scopeSel=ref([]),scopeSaving=ref(false)
async function loadFolders(){foldersLoading.value=true;foldersError.value=''
try{const r=await api.get('/folders');flatFolders.value=flattenFolders(Array.isArray(r.data)?r.data:r.data?.folders||[]);foldersLoaded.value=true}
catch(e){foldersError.value='文件夹没加载出来：'+errMsg(e,'请检查网络')}
foldersLoading.value=false}
async function openScope(c){if(scopeFor.value===c.id){scopeFor.value=null;return}
scopeFor.value=c.id;scopeSel.value=[...(c.folder_ids||[])]
if(!foldersLoaded.value)await loadFolders()
if(scopeFor.value===c.id&&foldersLoaded.value)scopeSel.value=normalizeSelected(c.folder_ids,flatFolders.value)}
async function saveScope(c){scopeSaving.value=true
try{await api.patch('/mcp/clients/'+c.id,scopePayload(scopeSel.value));toast.success('范围保存好了');scopeFor.value=null;load()}
catch(e){toast.error('保存失败，范围没改动：'+errMsg(e,'请再试一次'))}
scopeSaving.value=false}

const confirmations=ref([]),pendingCount=ref(0),confLoading=ref(true),confError=ref(''),decidingId=ref(null)
async function loadConfirmations(){confLoading.value=true;confError.value=''
try{const r=await api.get('/mcp/confirmations');confirmations.value=normalizeConfirmations(r.data);pendingCount.value=pendingCountOf(r.data)}
catch(e){confError.value='待确认列表没加载出来：'+errMsg(e,'请检查网络')}
confLoading.value=false}
async function decide(c,approve){if(decidingId.value)return;decidingId.value=c.id
try{const r=await api.post('/mcp/confirmations/'+c.id+(approve?'/approve':'/reject'))
toast.success(decideSuccessMsg(approve,r.data));confirmations.value=removeDecided(confirmations.value,c.id);pendingCount.value=Math.max(0,pendingCount.value-1);loadConfirmations()}
catch(e){toast.error(decideErrorMsg(e?.response?.status,e?.response?.data?.error,approve))
if([404,409,410].includes(e?.response?.status))loadConfirmations()}
decidingId.value=null}
onMounted(()=>{load();loadConfirmations();loadFolders()})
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
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px}
.stat{border:1px solid var(--border);border-radius:14px;padding:16px;color:var(--text1)}.stat b{display:block;font-size:22px;font-family:var(--font-display)}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:2px 10px;color:var(--text2)}
.scope-box{flex-basis:100%;border:1px solid var(--border);border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:8px}
.scope-row{display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--text1);font-size:var(--fs-sm);padding-top:4px;padding-bottom:4px}
.scope-row input{width:16px;height:16px;accent-color:var(--brand-1)}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}</style>
<!-- AI 记忆（网页版补齐，对照 App）：自动记、去重合并，不逐条确认；
     这里只查看/修改/删除，也可手动加一条、关掉自动记。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()" :aria-label="$t('返回')">←</button><h1 class="box-title">{{ $t('AI 记忆') }}</h1></div>
<p class="hint">{{ $t('AI 会自动记住你的偏好和进度，重复的会合并，不用你逐条确认。记错了在这里改掉或删掉，删掉就不会再用。') }}</p>
<div class="row"><div class="row-main"><b>{{ $t('自动记住') }}</b>
<span class="meta">{{ $t('聊天时自动提取值得长期记住的事。关掉后不再新记，已记的保留。') }}</span></div>
<button class="btn" :class="{on:autoExtract}" :disabled="loading||!!loadError||savingAuto" @click="toggleAuto">{{savingAuto?$t('保存中…'):(autoExtract?$t('已开启'):$t('已关闭'))}}</button></div>
<h2 class="sec">{{ $t('手动加一条') }}</h2>
<div class="form"><input v-model="newText" class="grow" :aria-label="$t('如：复习时先给提纲再展开')" :placeholder="$t('如：复习时先给提纲再展开')" maxlength="200" @keyup.enter="add"/>
<button class="btn primary" :disabled="adding||!newText.trim()" @click="add">{{adding?$t('添加中…'):$t('记住')}}</button></div>
<h2 class="sec">{{ $t('已记住的') }}<template v-if="!loading&&!loadError">{{ $t('（{n} 条）', { n: items.length }) }}</template></h2>
<div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
<div v-else-if="loadError" class="hint">{{loadError}} <button class="btn" @click="load">{{ $t('重新加载') }}</button></div>
<EmptyState v-else-if="!items.length" icon="bot" :title="$t('还没有记住什么')" :text="$t('多和 AI 聊聊，它会自己记；也可以在上面手动加一条')" />
<div v-for="it in items" :key="it.id" class="row"><div class="row-main">
<template v-if="editingId===it.id">
<input v-model="editText" class="grow" maxlength="200" @keyup.enter="saveEdit(it)"/>
</template>
<template v-else>
<b>{{it.content}}</b>
<span class="meta">{{catLabel(it.category)}}<template v-if="it.source"> · {{it.source}}</template><template v-if="it.created_at"> · {{String(it.created_at).slice(0,10)}}</template></span>
</template>
</div>
<template v-if="editingId===it.id">
<button class="btn primary" :disabled="savingId===it.id||!editText.trim()" @click="saveEdit(it)">{{savingId===it.id?$t('保存中…'):$t('保存')}}</button>
<button class="btn" :disabled="savingId===it.id" @click="editingId=null">{{ $t('取消') }}</button>
</template>
<template v-else>
<button class="btn" :disabled="busyId===it.id" @click="startEdit(it)">{{ $t('改一改') }}</button>
<button class="btn" :disabled="busyId!==null" @click="del(it)">{{busyId===it.id?$t('删除中…'):$t('删掉')}}</button>
</template>
</div>
</div></template>
<script setup>
import {ref,onMounted} from 'vue';import {confirmDialog} from '@/utils/confirm.js'
import { t as tr } from '@/i18n/index.js'
import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {errMsg} from '@/utils/webSync3.js';import EmptyState from '@/components/EmptyState.vue'
const items=ref([]),loading=ref(true),loadError=ref(''),autoExtract=ref(true)
const newText=ref(''),adding=ref(false),editingId=ref(null),editText=ref('')
const savingId=ref(null),busyId=ref(null),savingAuto=ref(false)
const catLabel=c=>({preference:tr('偏好'),fact:tr('事实'),progress:tr('进度'),style:tr('风格')}[c]||tr('记忆'))
let loadSeq=0
async function load(){const seq=++loadSeq;loading.value=true;loadError.value=''
try{const r=await api.get('/ai/memory/items');if(seq!==loadSeq)return
items.value=[...(r.data.confirmed||[]),...(r.data.pending||[])]
autoExtract.value=r.data.auto_extract!==false}
catch(e){if(seq===loadSeq)loadError.value=tr('记忆没加载出来：')+errMsg(e,tr('请检查网络'))}
if(seq===loadSeq)loading.value=false}
async function toggleAuto(){if(savingAuto.value)return;savingAuto.value=true
const next=!autoExtract.value
try{await api.put('/ai/memory/settings',{auto_extract:next});loadSeq++;loading.value=false;autoExtract.value=next
toast.success(next?tr('自动记住已开启'):tr('自动记住已关闭，已记的保留'))}
catch(e){toast.error(tr('没改成功：')+errMsg(e,tr('请再试一次')))}
savingAuto.value=false}
async function add(){const content=newText.value.trim();if(!content||adding.value)return;adding.value=true
try{await api.post('/ai/memory/items',{content});if(newText.value.trim()===content)newText.value='';toast.success(tr('记住了'));await load()}
catch(e){toast.error(errMsg(e,tr('没记上，请再试一次')))}
adding.value=false}
function startEdit(it){editingId.value=it.id;editText.value=it.content}
async function saveEdit(it){const content=editText.value.trim();if(!content||savingId.value)return;savingId.value=it.id
try{await api.put('/ai/memory/items/'+it.id,{content,category:it.category})
loadSeq++;loading.value=false;it.content=content
if(editingId.value===it.id&&editText.value.trim()===content)editingId.value=null
toast.success(tr('改好了'))}
catch(e){toast.error(tr('没改成功：')+errMsg(e,tr('请再试一次')))}
savingId.value=null}
async function del(it){if(busyId.value)return
try{await confirmDialog(tr('删掉这条记忆？删了 AI 就不再记得这件事。'),tr('删掉记忆'),{confirmButtonText:tr('删掉'),cancelButtonText:tr('再想想')})}catch{return}
busyId.value=it.id
try{await api.delete('/ai/memory/items/'+it.id)
loadSeq++;loading.value=false;items.value=items.value.filter(x=>x.id!==it.id);toast.success(tr('已删掉'))}
catch(e){toast.error(tr('没删掉：')+errMsg(e,tr('请再试一次')))}
busyId.value=null}
onMounted(load)
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:var(--sp-4)}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;min-width:40px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight: var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.box-tip{text-align:center;padding:28px 0;color:var(--text2)}
.sec{font-family:var(--font-display);font-size:var(--fs-lg);color:var(--text1);margin:var(--sp-3) 0 var(--sp-2)}
.row{display:flex;align-items:center;gap:10px;padding:10px 4px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:180px;display:flex;flex-direction:column;gap:3px}.meta{font-size:var(--fs-sm);color:var(--text2)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;min-height:40px;box-sizing:border-box;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.on{background:var(--brand-1);color:#fff;border-color:var(--brand-1)}
input{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 14px;min-height:40px;box-sizing:border-box;font-size:var(--fs-sm);font-family:inherit}
.grow{flex:1;min-width:200px}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.hint{font-size:var(--fs-xs);color:var(--text2)}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>

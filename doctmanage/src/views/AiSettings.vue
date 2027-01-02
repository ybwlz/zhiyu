<!-- AI 设置（网页版补齐，对照 App）：选模型、联网开关、自带密钥、额度。
     后端 /api/ai/settings 早已就绪，网页此前没有入口，模型选不了。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()" :aria-label="$t('返回')">←</button><h1 class="box-title">{{ $t('AI 设置') }}</h1></div>
<div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
<div v-else-if="loadError" class="hint">{{loadError}} <button class="btn" @click="load">{{ $t('重新加载') }}</button></div>
<template v-else>
<p class="hint" v-if="quota">{{quota.unlimited ? $t('正在用你自己的密钥，不占平台额度。') : $t('平台额度已用 ') + quota.used + ' / ' + quota.total + $t(' 次。')}}</p>
<h2 class="sec">{{ $t('用哪个模型') }}</h2>
<button v-for="m in models" :key="m.id" type="button" class="model-row" :class="{on:modelId===m.id}"
  :disabled="saving" :aria-pressed="modelId===m.id" @click="pickModel(m)">
  <span class="row-main"><b>{{$st(m, 'name')}}</b><span class="meta">{{$st(m, 'desc')}}</span>
  <span class="caps"><span v-for="(label,k) in m.capability_labels" :key="k" class="cap" :class="{off:!m.capabilities[k]}">{{$loc(label, m.capability_labels_en?.[k])}}{{m.capabilities[k]?'':$t(' · 不支持')}}</span></span></span>
  <span class="pick">{{modelId===m.id?$t('正在用'):$t('选它')}}</span>
</button>
<h2 class="sec">{{ $t('联网查资料') }}</h2>
<div class="row"><div class="row-main"><b>{{ $t('允许联网搜索') }}</b>
<span class="meta">{{currentModel && !currentModel.capabilities.web_search ? $t('当前模型不能联网，换回能联网的模型才生效。') : $t('回答时可以上网查最新资料；关掉就只用你的笔记和模型本身的知识。')}}</span></div>
<button class="btn" :class="{on:webSearch}" :disabled="saving" @click="toggleWeb">{{webSearch?$t('已开启'):$t('已关闭')}}</button></div>
<h2 class="sec">{{ $t('用我自己的密钥') }}</h2>
<div class="row"><div class="row-main"><b>{{byok.configured ? $t('已保存密钥（尾号 ') + byok.key_tail + '）' : $t('还没填自己的密钥')}}</b>
<span class="meta">{{ $t('填 DeepSeek 密钥后走你自己的账，不占平台额度；密钥加密保存，这里只显示尾号。') }}</span></div>
<button v-if="byok.configured" class="btn" :class="{on:byok.enabled}" :disabled="saving" @click="toggleByok">{{byok.enabled?$t('使用中'):$t('未使用')}}</button>
<button v-if="byok.configured" class="btn" :disabled="saving" @click="clearByok">{{ $t('删掉') }}</button></div>
<div class="form"><input v-model="keyInput" type="password" class="grow" autocomplete="off"
  :aria-label="$t('DeepSeek 密钥')" :placeholder="byok.configured ? $t('换一把新密钥，粘进来') : $t('把 DeepSeek 密钥粘进来')" @keyup.enter="saveByok"/>
<button class="btn primary" :disabled="saving||!keyInput.trim()" @click="saveByok">{{saving?$t('保存中…'):$t('保存密钥')}}</button></div>
<h2 class="sec">{{ $t('AI 记忆') }}</h2>
<div class="row"><div class="row-main"><b>{{ $t('它记住的事') }}</b>
<span class="meta">{{ $t('查看、修改、删掉 AI 自动记住的偏好和进度。') }}</span></div>
<button class="btn" @click="$router.push('/zhiyu/ai-memory')">{{ $t('去看看') }}</button></div>
</template>
</div></template>
<script setup>
import {ref,computed,onMounted} from 'vue';import {confirmDialog} from '@/utils/confirm.js'
import { t as tr, serverText as st } from '@/i18n/index.js'
import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {errMsg} from '@/utils/webSync3.js'
const loading=ref(true),loadError=ref(''),saving=ref(false)
const models=ref([]),modelId=ref(''),webSearch=ref(true),quota=ref(null)
const byok=ref({configured:false,key_tail:'',enabled:false}),keyInput=ref('')
const currentModel=computed(()=>models.value.find(m=>m.id===modelId.value)||null)
function apply(d){loadSeq++;models.value=d.models||[];modelId.value=d.model_id||''
webSearch.value=d.web_search_enabled!==false;quota.value=d.quota||null
byok.value=d.byok||{configured:false,key_tail:'',enabled:false}}
let loadSeq=0
async function load(silent=false){const seq=++loadSeq
if(!silent){loading.value=true;loadError.value=''}
try{const r=await api.get('/ai/settings');if(seq!==loadSeq)return;apply(r.data);loadError.value='';loading.value=false}
catch(e){if(seq===loadSeq&&!models.value.length)loadError.value=tr('AI 设置没加载出来：')+errMsg(e,tr('请检查网络'))}
if(seq===loadSeq)loading.value=false}
async function put(body,okMsg){if(saving.value)return;saving.value=true
try{apply((await api.put('/ai/settings',body)).data);if(okMsg)toast.success(okMsg)}
catch(e){toast.error(errMsg(e,tr('没改成功，请再试一次')));await load(true)}
saving.value=false}
function pickModel(m){if(m.id!==modelId.value)put({model_id:m.id},tr('已换成 ')+st(m,'name'))}
function toggleWeb(){put({web_search_enabled:!webSearch.value},!webSearch.value?tr('联网搜索已开启'):tr('联网搜索已关闭'))}
function toggleByok(){put({byok_enabled:!byok.value.enabled},!byok.value.enabled?tr('已改用你自己的密钥'):tr('已改回平台额度'))}
async function saveByok(){const api_key=keyInput.value.trim();if(!api_key||saving.value)return
saving.value=true
try{apply((await api.put('/ai/settings/byok',{api_key})).data);if(keyInput.value.trim()===api_key)keyInput.value=''
toast.success(tr('已改用你自己的密钥'))}
catch(e){toast.error(errMsg(e,tr('密钥没保存上，请检查后重试')))}
saving.value=false}
async function clearByok(){if(saving.value)return;try{await confirmDialog(tr('删掉已保存的密钥？删了就改回用平台额度。'),tr('删掉密钥'),{confirmButtonText:tr('删掉'),cancelButtonText:tr('再想想')})}catch{return}
saving.value=true
try{apply((await api.delete('/ai/settings/byok')).data);toast.success(tr('密钥已删掉'))}
catch(e){toast.error(tr('没删掉：')+errMsg(e,tr('请再试一次')))}
saving.value=false}
onMounted(load)
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:var(--sp-4)}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;min-width:40px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight:var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.box-tip{text-align:center;padding:28px 0;color:var(--text2)}
.sec{font-family:var(--font-display);font-size:var(--fs-lg);color:var(--text1);margin:var(--sp-3) 0 var(--sp-2)}
.row{display:flex;align-items:center;gap:10px;padding:10px 4px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:180px;display:flex;flex-direction:column;gap:3px;text-align:left}
.meta{font-size:var(--fs-sm);color:var(--text2)}
.model-row{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;margin-bottom:6px;min-height:40px;box-sizing:border-box;
border:1px solid var(--border);border-radius:var(--r-md);background:transparent;color:var(--text1);cursor:pointer;font-family:inherit;text-align:left}
.model-row.on{border-color:var(--brand-1);background:color-mix(in srgb,var(--brand-1) 7%,transparent)}
.model-row:disabled{opacity:.6;cursor:default}
.caps{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.cap{font-size:var(--fs-xs);color:var(--brand-1);border:1px solid color-mix(in srgb,var(--brand-1) 45%,transparent);border-radius:999px;padding:2px 9px}
.cap.off{color:var(--text2);border-color:var(--border)}
.pick{flex-shrink:0;font-size:var(--fs-sm);color:var(--brand-1);font-weight:var(--fw-bold)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;min-height:40px;box-sizing:border-box;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.on{background:var(--brand-1);color:#fff;border-color:var(--brand-1)}
input{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 14px;min-height:40px;box-sizing:border-box;font-size:var(--fs-sm);font-family:inherit}
.grow{flex:1;min-width:200px}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px}.hint{font-size:var(--fs-xs);color:var(--text2)}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
@media(min-width:1440px){.box-page{max-width:1300px}}
@media(min-width:1760px){.box-page{max-width:1500px}}
</style>

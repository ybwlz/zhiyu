<!-- 任务中心（网站版第三片）：导入文件、导出笔记、本地任务记录、AI任务查询。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()">←</button><h1 class="box-title">任务中心</h1></div>
<h2 class="sec">导入文件</h2><p class="hint">Word、PDF、Markdown 等文件导入成私密笔记，之后在书房整理。</p>
<div class="form"><input type="file" ref="fileEl"/><button class="btn primary" :disabled="busy" @click="doImport">导入</button></div>
<h2 class="sec">导出笔记</h2>
<div class="form"><select v-model="docId" style="max-width:420px"><option :value="null">选一篇我的笔记</option>
<option v-for="d in docs" :key="d.id" :value="d.id">{{d.title||'未命名'}}</option></select>
<select v-model="fmt"><option value="docx">Word</option><option value="pdf">PDF</option><option value="pptx">PPT</option></select>
<button class="btn primary" :disabled="busy||!docId" @click="doExport">导出下载</button></div>
<h2 class="sec">AI 任务查询</h2>
<div class="form"><input v-model="taskId" placeholder="任务编号，如 t_12"/><button class="btn" @click="queryTask">查询</button>
<span v-if="taskState" class="tag">{{taskStatusLabel(taskState)}}</span></div>
<h2 class="sec">最近任务</h2>
<div v-if="!tasks.length" class="hint">导入导出后会记在这里（只记这台浏览器）</div>
<div v-for="(t,i) in tasks" :key="i" class="row"><div class="row-main"><span>{{t.title}}</span>
<span class="meta">{{t.at}}<template v-if="t.note"> · {{t.note}}</template></span></div>
<span class="tag">{{taskStatusLabel(t.status)}}</span>
<button v-if="t.docId" class="btn" @click="$router.push('/zhiyu/notes/'+t.docId)">打开笔记</button></div>
<button v-if="tasks.length" class="btn" style="margin-top:12px" @click="clearTasks">清空记录</button>
</div></template>
<script setup>
import {ref,onMounted} from 'vue';import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {taskStatusLabel,errMsg} from '@/utils/webSync3.js'
const docs=ref([]),docId=ref(null),fmt=ref('docx'),busy=ref(false),fileEl=ref(null),taskId=ref(''),taskState=ref('')
const KEY='zy_web_tasks';const tasks=ref(JSON.parse(localStorage.getItem(KEY)||'[]'))
const save=()=>localStorage.setItem(KEY,JSON.stringify(tasks.value.slice(0,30)))
const log=(title,status,note='',id=null)=>{tasks.value.unshift({title,status,note,docId:id,at:new Date().toLocaleString('zh-CN',{hour12:false})});save()}
async function doImport(){const f=fileEl.value?.files?.[0];if(!f){toast.error('先选个文件');return}busy.value=true
const fd=new FormData();fd.append('file',f)
try{const r=await api.post('/import',fd);log('导入 '+f.name,'done',r.data.title||'',r.data.id);toast.success('导入好了，已进书房')}
catch(e){log('导入 '+f.name,'failed',errMsg(e,''));toast.error(errMsg(e,'导入失败'))}busy.value=false}
async function doExport(){busy.value=true;const d=docs.value.find(x=>x.id===docId.value)
try{const r=await api.post(`/notes/${docId.value}/export?format=${fmt.value}`,null,{responseType:'blob',timeout:120000})
const url=URL.createObjectURL(r.data);const a=document.createElement('a');a.href=url;a.download=`${d?.title||'笔记'}.${fmt.value}`;a.click();URL.revokeObjectURL(url)
log('导出 '+(d?.title||''),'done',fmt.value.toUpperCase());toast.success('导出好了')}
catch(e){log('导出 '+(d?.title||''),'failed');toast.error('导出失败，稍后再试')}busy.value=false}
async function queryTask(){if(!taskId.value.trim())return;try{const r=await api.get('/ai/tasks/'+taskId.value.trim());taskState.value=r.data.data?.status||r.data.status||''}
catch(e){taskState.value='';toast.error(errMsg(e,'查不到这个任务'))}}
const clearTasks=()=>{tasks.value=[];save()}
onMounted(async()=>{try{const r=await api.get('/docs',{params:{scope:'mine'}});docs.value=Array.isArray(r.data)?r.data:[]}catch{}})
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
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}</style>
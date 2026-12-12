<!-- 任务中心（网站版）：AI 流水线任务（纸整理/出题/闪卡，产物待确认）、
     导入文件、导出笔记、本地任务记录、AI 任务查询。后端没有任务列表
     接口，自己建的 AI 任务登记在本机浏览器，按编号轮询。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" @click="$router.back()">←</button><h1 class="box-title">任务中心</h1></div>

<h2 class="sec">AI 流水线</h2>
<p class="hint">纸 AI 整理成笔记、出题、生成闪卡都在这里看进度。生成的东西先待确认，点确认才进题库/牌组，不会自动入库。</p>
<div v-if="!aiTasks.length" class="hint" style="margin-top:8px">还没有 AI 任务。在笔记页点「出题到任务中心 / 生成闪卡」，自己的纸还能点「AI 整理成笔记」。</div>
<div v-for="t in aiTasks" :key="t.taskId" class="ai-task">
  <div class="row" style="border-bottom:none;padding-bottom:4px">
    <div class="row-main"><span>{{t.title}}</span>
    <span class="meta">{{t.at}} · {{t.taskId}}</span></div>
    <span class="tag">{{taskStatusLabel(t.status)}}</span>
    <button v-if="t.status==='failed'" class="btn" :disabled="busyTask===t.taskId" @click="retryAiTask(t)">重试</button>
    <button class="btn" @click="removeAiTask(t)">移除</button>
  </div>
  <p v-if="t.status==='failed'" class="fail">{{pipelineFailureMessage(t.error)}}</p>
  <template v-if="t.status==='done' && t.kind==='paper_note' && paperResult(t)">
    <p class="hint">整理好了，草稿《{{paperResult(t).draftTitle||'未命名'}}》已进草稿箱，原纸没动。</p>
    <div class="form" style="margin-top:8px">
      <button class="btn" @click="$router.push('/zhiyu/drafts')">去草稿箱看</button>
      <button class="btn" :disabled="busyTask===t.taskId" @click="pipelineFromDraft(t,'questions')">出题</button>
      <button class="btn" :disabled="busyTask===t.taskId" @click="pipelineFromDraft(t,'flashcards')">生成闪卡</button>
    </div>
  </template>
  <template v-if="t.status==='done' && t.kind==='pipeline' && pipelineResult(t)">
    <p class="hint">已生成 {{pipelineResult(t).items.length}} {{t.target==='flashcards'?'张闪卡':'道题'}}，待确认{{t.target==='flashcards'?'收进牌组':'入库'}}（来源《{{pipelineResult(t).sourceTitle||'未命名'}}》）。</p>
    <div v-for="(item,i) in pipelineResult(t).items" :key="i" class="item-row">
      <div class="row-main">
        <span v-if="t.target==='flashcards'">{{item.front}}</span>
        <span v-else>{{item.stem}}</span>
        <span class="meta" v-if="t.target==='flashcards'">{{item.back}}</span>
        <span class="meta" v-else-if="item.explanation">{{item.explanation}}</span>
        <span class="meta" v-if="item.source_quote">原文依据：{{item.source_quote}}</span>
      </div>
      <span v-if="(t.savedItems||[]).includes(i)" class="tag">已确认</span>
      <button v-else class="btn" :disabled="busyItem===t.taskId+':'+i" @click="confirmItem(t,i)">
        {{t.target==='flashcards'?'收进牌组':'确认入库'}}</button>
    </div>
    <button v-if="(t.savedItems||[]).length < pipelineResult(t).items.length" class="btn primary" style="margin-top:8px"
      :disabled="busyTask===t.taskId" @click="confirmAll(t)">全部确认</button>
  </template>
</div>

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
import {ref,onMounted,onUnmounted} from 'vue';import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {taskStatusLabel,errMsg} from '@/utils/webSync3.js'
import {loadAiTaskRegistry,saveAiTaskRegistry,upsertAiTaskEntry,parseAiTask,
  parsePaperNoteResult,parsePipelineResult,pipelineFailureMessage,aiTaskTitle,
  questionConfirmPayload,flashcardConfirmPayload} from '@/utils/webPipeline.js'
const docs=ref([]),docId=ref(null),fmt=ref('docx'),busy=ref(false),fileEl=ref(null),taskId=ref(''),taskState=ref('')
const KEY='zy_web_tasks';const tasks=ref(JSON.parse(localStorage.getItem(KEY)||'[]'))
const save=()=>localStorage.setItem(KEY,JSON.stringify(tasks.value.slice(0,30)))
const log=(title,status,note='',id=null)=>{tasks.value.unshift({title,status,note,docId:id,at:new Date().toLocaleString('zh-CN',{hour12:false})});save()}

// ── AI 流水线任务：登记在本机，按编号轮询到终态 ──
const aiTasks=ref(loadAiTaskRegistry())
const busyTask=ref(''),busyItem=ref('')
const persistAi=()=>saveAiTaskRegistry(aiTasks.value)
const paperResult=(t)=>parsePaperNoteResult(t.result)
const pipelineResult=(t)=>parsePipelineResult(t.result)
async function refreshAiTask(t){
  try{
    const r=await api.get('/ai/tasks/'+t.taskId)
    const remote=parseAiTask(r.data)
    if(!remote)return
    aiTasks.value=upsertAiTaskEntry(aiTasks.value,{taskId:t.taskId,status:remote.status,result:remote.result,error:remote.error})
    persistAi()
  }catch(e){/* 轮询失败不判死，下一轮再查 */}
}
let pollTimer=null,pollRounds=0
function startPolling(){
  stopPolling();pollRounds=0
  const tick=async()=>{
    const active=aiTasks.value.filter(t=>t.status==='pending'||t.status==='running')
    if(!active.length||pollRounds>=100){stopPolling();return}
    pollRounds++
    for(const t of active)await refreshAiTask(t)
  }
  tick();pollTimer=setInterval(tick,3000)
}
function stopPolling(){if(pollTimer){clearInterval(pollTimer);pollTimer=null}}
onUnmounted(stopPolling)
async function createAiTask(payload,title,kind,target){
  const r=await api.post('/ai/tasks',payload)
  const id=r.data?.data?.task_id
  if(!id)throw new Error('任务没建起来')
  aiTasks.value=upsertAiTaskEntry(aiTasks.value,{taskId:id,kind,target:target||null,title,
    status:r.data.data.status||'pending',params:payload,savedItems:[],
    at:new Date().toLocaleString('zh-CN',{hour12:false})})
  persistAi();startPolling()
  return id
}
async function retryAiTask(t){
  if(!t.params||busyTask.value)return
  busyTask.value=t.taskId
  try{await createAiTask(t.params,t.title,t.kind,t.target);toast.success('已重新开始')}
  catch(e){toast.error(errMsg(e,'重试没建起来，稍后再试'))}
  busyTask.value=''
}
async function pipelineFromDraft(t,target){
  const p=paperResult(t);if(!p||busyTask.value)return
  busyTask.value=t.taskId
  try{
    await createAiTask({kind:'pipeline',target,draft_id:p.draftId},
      aiTaskTitle('pipeline',target,p.draftTitle),'pipeline',target)
    toast.success('已开始，生成好在这里确认')
  }catch(e){toast.error(errMsg(e,'没建起来，稍后再试'))}
  busyTask.value=''
}
async function confirmItem(t,i){
  const res=pipelineResult(t);if(!res)return
  busyItem.value=t.taskId+':'+i
  try{
    if(t.target==='flashcards')await api.post('/flashcards',flashcardConfirmPayload(res.items[i]))
    else await api.post('/questions',questionConfirmPayload(res.items[i]))
    const saved=[...(t.savedItems||[]),i]
    aiTasks.value=upsertAiTaskEntry(aiTasks.value,{taskId:t.taskId,savedItems:saved});persistAi()
    toast.success(t.target==='flashcards'?'已收进牌组':'已入库')
  }catch(e){toast.error(errMsg(e,'确认失败，稍后再试'))}
  busyItem.value=''
}
async function confirmAll(t){
  const res=pipelineResult(t);if(!res||busyTask.value)return
  busyTask.value=t.taskId
  for(let i=0;i<res.items.length;i++){
    if((t.savedItems||[]).includes(i))continue
    await confirmItem(t,i)
    t=aiTasks.value.find(x=>x.taskId===t.taskId)||t
  }
  busyTask.value=''
}
function removeAiTask(t){aiTasks.value=aiTasks.value.filter(x=>x.taskId!==t.taskId);persistAi()}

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
onMounted(async()=>{
  startPolling()
  try{const r=await api.get('/docs',{params:{scope:'mine'}});docs.value=Array.isArray(r.data)?r.data:[]}catch{}
})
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
.ai-task{border-bottom:1px solid var(--border);padding-bottom:12px;margin-bottom:4px}
.fail{color:var(--danger,#b3402e);font-size:var(--fs-sm);margin:4px 0}
.item-row{display:flex;align-items:flex-start;gap:10px;padding:10px 4px;border-top:1px dashed var(--border);color:var(--text1);flex-wrap:wrap}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}</style>

<!-- 任务中心（网站版）：AI 流水线任务（纸整理/出题/闪卡，产物待确认）、
     导入文件、导出笔记、本地任务记录、AI 任务查询。后端没有任务列表
     接口，自己建的 AI 任务登记在本机浏览器，按编号轮询。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" type="button" @click="goBack" :aria-label="$t('返回')">←</button><h1 class="box-title">{{ $t('任务中心') }}</h1></div>

<h2 class="sec">{{ $t('AI 流水线') }}</h2>
<p class="hint">{{ $t('出题、闪卡、纸整理都在这里看进度；生成好先给你确认，不会自动收进去。') }}</p>
<div v-if="!aiTasks.length" class="hint" style="margin-top:8px">{{ $t('还没有 AI 任务。在笔记页点「出题到任务中心 / 生成闪卡」，自己的纸还能点「AI 整理成笔记」。') }}</div>
<div v-for="t in aiTasks" :key="t.taskId" class="ai-task">
  <div class="row" style="border-bottom:none;padding-bottom:4px">
    <div class="row-main"><span>{{t.title}}</span>
    <span class="meta">{{t.at}} · {{t.taskId}}</span></div>
    <span class="tag">{{taskStatusLabel(t.status)}}</span>
    <button v-if="t.status==='failed'" class="btn" :disabled="busyTask===t.taskId" @click="retryAiTask(t)">{{ $t('重试') }}</button>
    <button class="btn" @click="removeAiTask(t)">{{ $t('移除') }}</button>
  </div>
  <p v-if="t.status==='failed'" class="fail">{{pipelineFailureMessage(t.error)}}</p>
  <template v-if="t.status==='done' && t.kind==='paper_note' && paperResult(t)">
    <p class="hint">{{ $t('整理好了，草稿《{a}》已进草稿箱，原纸没动。', { a: paperResult(t).draftTitle||$t('未命名') }) }}</p>
    <div class="form" style="margin-top:8px">
      <button class="btn" @click="$router.push('/zhiyu/drafts')">{{ $t('去草稿箱看') }}</button>
      <button class="btn" :disabled="busyTask===t.taskId" @click="pipelineFromDraft(t,'questions')">{{ $t('出题') }}</button>
      <button class="btn" :disabled="busyTask===t.taskId" @click="pipelineFromDraft(t,'flashcards')">{{ $t('生成闪卡') }}</button>
    </div>
  </template>
  <template v-if="t.status==='done' && t.kind==='pipeline' && pipelineResult(t)">
    <p class="hint">{{ $t('已生成 {a} {b}，待确认{c}（来源《{d}》）。', { a: pipelineResult(t).items.length, b: t.target==='flashcards'?$t('张闪卡'):$t('道题'), c: t.target==='flashcards'?$t('收进牌组'):$t('入库'), d: pipelineResult(t).sourceTitle||$t('未命名') }) }}</p>
    <div v-for="(item,i) in pipelineResult(t).items" :key="i" class="item-row">
      <div class="row-main">
        <span v-if="t.target==='flashcards'">{{item.front}}</span>
        <span v-else>{{item.stem}}</span>
        <span class="meta" v-if="t.target==='flashcards'">{{item.back}}</span>
        <span class="meta" v-else-if="item.explanation">{{item.explanation}}</span>
        <span class="meta" v-if="item.source_quote">{{ $t('原文依据：{a}', { a: item.source_quote }) }}</span>
      </div>
      <span v-if="(t.savedItems||[]).includes(i)" class="tag">{{ $t('已确认') }}</span>
      <button v-else class="btn" :disabled="busyItem===t.taskId+':'+i" @click="confirmItem(t,i)">
        {{t.target==='flashcards'?$t('收进牌组'):$t('确认入库')}}</button>
    </div>
    <button v-if="(t.savedItems||[]).length < pipelineResult(t).items.length" class="btn primary" style="margin-top:8px"
      :disabled="busyTask===t.taskId" @click="confirmAll(t)">{{ $t('全部确认') }}</button>
  </template>
</div>

<h2 class="sec">{{ $t('导入文件') }}</h2><p class="hint">{{ $t('选好直接进书房（私密），不用先选：Word / PPT / Excel / Markdown / 文本 / 网页导成文字笔记，手写 PDF 自动识别成手写笔记，扫描件自动识别文字，图片导成图片笔记。单个不超过 20MB，可多选；.zip 整包不超过 50MB。选文件夹或导入成合集，去书房「导入」。') }}</p>
<div class="form"><label class="btn file-btn">{{ $t('选文件') }}<input type="file" ref="fileEl" multiple accept=".docx,.pptx,.xlsx,.pdf,.md,.markdown,.txt,.html,.htm,.zip,.png,.jpg,.jpeg,.gif,.webp" hidden @change="pickedNames=Array.from($event.target.files||[]).map(f=>f.name)"/></label><span v-if="pickedNames.length" class="hint" style="margin:0">{{ $t('已选 {a} 个：{b}', { a: pickedNames.length, b: pickedNames.join($t('、')) }) }}</span>
<button class="btn primary" :disabled="busyImport" @click="doImport">{{busyImport?$t('导入中…'):$t('导入')}}</button></div>
<h2 class="sec">{{ $t('导出笔记') }}</h2>
<p class="hint">{{ $t('勾选笔记、选格式，加入队列逐篇导，导好自动下载；下面队列里能再次下载。') }}</p>
<div v-if="docsError" class="fail-row"><span>{{docsError}}</span><button class="btn" :disabled="docsLoading" @click="loadDocs">{{ $t('重新加载') }}</button></div>
<div v-else-if="docsLoading" class="hint">{{ $t('正在加载我的笔记…') }}</div>
<div v-else-if="!docs.length" class="hint">{{ $t('你还没有笔记，没什么可导出的。先去写第一篇，回来再导出。') }}</div>
<template v-else>
<div class="form export-tools"><input v-model="docSearch" :aria-label="$t('搜笔记标题')" :placeholder="$t('搜笔记标题')" class="grow"/>
<select v-model="folderFilter" class="grow"><option value="all">{{ $t('全部文件夹（共 {a} 篇）', { a: docs.length }) }}</option><option value="root">{{ $t('未分类') }}</option><option v-for="f in flatFolders" :key="f.id" :value="String(f.id)">{{'　'.repeat(f.depth)+f.name}}</option></select>
<select v-model="fmt"><option v-for="f in EXPORT_FORMATS" :key="f.value" :value="f.value">{{f.label}}</option></select>
<select v-model="mode"><option v-for="m in EXPORT_MODES" :key="m.value" :value="m.value" :disabled="!exportModeAllowed(fmt,m.value)">{{ $t(m.label) }}</option></select>
<button class="btn" :disabled="!filteredDocs.length" @click="selectVisible">{{seenAllPicked?$t('取消全选看到的'):$t('全选看到的')}}</button>
<button class="btn" :disabled="!picked.size" @click="picked=new Set()">{{ $t('清空已选') }}</button></div>
<div class="pick-list">
<label v-for="d in filteredDocs" :key="d.id" class="pick-row"><input type="checkbox" :checked="picked.has(d.id)" @change="togglePick(d.id)"/>
<span>{{d.title||$t('未命名')}}</span><span class="meta">{{d.visibility==='public'?$t('公开'):$t('私密')}}</span></label>
</div>
<p v-if="!filteredDocs.length" class="hint">{{ $t('没有符合的笔记，换个词或换个文件夹试试。') }}</p>
<div class="export-bar"><span class="export-summary">{{picked.size?$t('已选 {a} 篇', { a: picked.size }):$t('勾选要导的笔记')}}</span>
<button class="btn primary" :disabled="!picked.size" @click="enqueueExport">{{ $t('加入导出队列{a}', { a: picked.size?$t('（{a} 篇）', { a: picked.size }):'' }) }}</button></div>
</template>
<h2 class="sec">{{ $t('合集整本导出') }}</h2>
<p class="hint">{{ $t('整本打包成 zip，目录和图片都跟随；别人的合集去合集页导出。') }}</p>
<div v-if="seriesError" class="fail-row"><span>{{seriesError}}</span><button class="btn" :disabled="seriesLoading" @click="loadMySeries">{{ $t('重新加载') }}</button></div>
<div v-else-if="seriesLoading" class="hint">{{ $t('正在加载我的合集…') }}</div>
<div v-else-if="!mySeries.length" class="hint">{{ $t('你还没有合集。先去合集页新建或整套上传一本，回来就能整本导出。') }}</div>
<div v-for="s in mySeries" :key="s.id" class="row">
<div class="row-main"><span>{{s.title}}</span><span class="meta">{{ $t('{a} 章', { a: s.chapter_count ?? 0 }) }}</span></div>
<button class="btn" @click="enqueueSeries(s)">{{ $t('整本导出') }}</button>
<button class="btn" @click="$router.push('/zhiyu/series/'+s.id)">{{ $t('打开合集') }}</button></div>
<h2 class="sec">{{ $t('整库备份与恢复') }}</h2>
<p class="hint">{{ $t('全部笔记打包成 zip 下载；恢复时先预览，确认后才恢复。') }}</p>
<div class="form"><button class="btn primary" @click="enqueueBackup">{{ $t('导出整库备份') }}</button>
<button class="btn" @click="$router.push('/zhiyu/backup-restore')">{{ $t('从备份恢复') }}</button></div>
<h2 class="sec">{{ $t('AI 任务查询') }}</h2>
<div class="form"><input v-model="taskId" :aria-label="$t('任务编号，如 t_12')" :placeholder="$t('任务编号，如 t_12')" @keyup.enter="queryTask"/><button class="btn" :disabled="querying" @click="queryTask">{{querying?$t('查询中…'):$t('查询')}}</button>
<span v-if="taskState" class="tag">{{taskStatusLabel(taskState)}}</span></div>
<div class="sec-row"><h2 class="sec">{{ $t('导入任务（服务端）') }}</h2><button class="btn small" :disabled="serverLoading" @click="loadServerTasks">{{ $t('刷新') }}</button></div>
<p class="hint">{{ $t('导入和转换都在服务端跑，切走、换设备回来也能在这里对上账；完成或失败也会发通知。') }}</p>
<div v-if="serverError" class="fail-row"><span>{{serverError}}</span><button class="btn" @click="loadServerTasks">{{ $t('重新加载') }}</button></div>
<div v-else-if="!serverTasks.length" class="hint">{{ $t('还没有导入任务。') }}</div>
<div v-for="t in serverTasks" :key="'srv'+t.id" class="task-row">
<div class="row" style="border-bottom:none;padding-bottom:2px"><div class="row-main"><span>{{t.title||t.filename||$t('导入的笔记')}}</span>
<span class="meta">{{t.filename}}<template v-if="t.created_at"> · {{t.created_at}}</template></span></div>
<span class="tag" :class="{bad:t.status==='failed'}">{{importTaskLabel(t)}}</span>
<button v-if="t.status==='done'&&t.doc_id&&t.kind==='text'" class="btn" :disabled="convertingId===t.id" @click="convertServer(t,'handwriting')">{{convertingId===t.id?$t('转换中…'):$t('转为手写')}}</button>
<button v-if="t.status==='done'&&t.doc_id&&t.kind==='handwriting'" class="btn" :disabled="convertingId===t.id" @click="convertServer(t,'text')">{{convertingId===t.id?$t('转换中…'):$t('转为文字')}}</button>
<button v-if="t.kind==='archive'&&t.result?.series_id" class="btn" @click="$router.push('/zhiyu/series/'+t.result.series_id)">{{ $t('去看这本合集') }}</button>
<button v-else-if="t.doc_id&&t.kind!=='archive'" class="btn" @click="$router.push('/zhiyu/notes/'+t.doc_id)">{{ $t('打开笔记') }}</button></div>
<div v-if="t.status==='pending'||t.status==='running'" class="bar"><i :style="{width:(t.progress||0)+'%'}"></i></div>
</div>
<div class="sec-row"><h2 class="sec">{{ $t('导入导出队列') }}</h2><button v-if="tasks.length" class="btn small" @click="clearTasks">{{ $t('清空记录') }}</button></div>
<div v-if="!tasks.length" class="hint">{{ $t('导入导出后会记在这里（只记这台浏览器），导好的文件也能在这里再次下载') }}</div>
<div v-for="t in tasks" :key="t.id||t.at+t.title" class="task-row">
<div class="row" style="border-bottom:none;padding-bottom:2px"><div class="row-main"><span>{{t.title}}</span>
<span class="meta">{{t.at}}<template v-if="t.note"> · {{t.note}}</template></span></div>
<span class="tag" :class="{bad:t.status==='failed'}">{{localStatusLabel(t)}}</span>
<button v-if="t.kind==='export'&&t.status==='failed'&&(t.docId||t.seriesId||t.backup)" class="btn" @click="retryExport(t)">{{ $t('重试') }}</button>
<button v-if="t.kind==='import'&&t.status==='failed'&&importFiles[t.id]" class="btn" :disabled="busyImport" @click="retryImport(t)">{{ $t('只重试这个') }}</button>
<button v-if="t.kind==='export'&&t.status==='done'&&blobs[t.id]" class="btn" @click="redownload(t)">{{ $t('再次下载') }}</button>
<button v-else-if="t.kind==='export'&&t.status==='done'&&(t.docId||t.seriesId||t.backup)" class="btn" @click="retryExport(t)">{{ $t('重新导出') }}</button>
<button v-if="t.seriesId" class="btn" @click="$router.push('/zhiyu/series/'+t.seriesId)">{{ $t('打开合集') }}</button>
<button v-if="t.docId" class="btn" @click="$router.push('/zhiyu/notes/'+t.docId)">{{ $t('打开笔记') }}</button>
<button v-if="t.status!=='running'&&t.status!=='queued'" class="btn" @click="removeTask(t)">{{ $t('移除') }}</button></div>
<div v-if="t.status==='running'||t.status==='queued'" class="bar"><i :class="{indet:t.progress==null}" :style="t.progress!=null?{width:t.progress+'%'}:{}"></i></div>
</div>
</div></template>
<script setup>
import { t as tr } from '@/i18n/index.js'
import {ref,computed,watch,onMounted,onUnmounted} from 'vue';import {useRouter} from 'vue-router';import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {taskStatusLabel,errMsg} from '@/utils/webSync3.js'
import {loadAiTaskRegistry,saveAiTaskRegistry,upsertAiTaskEntry,parseAiTask,
  parsePaperNoteResult,parsePipelineResult,pipelineFailureMessage,aiTaskTitle,
  questionConfirmPayload,flashcardConfirmPayload} from '@/utils/webPipeline.js'
import {importTaskLabel,importCharsSuffix,convertEndpoint,pollImportTask,isImportImage} from '@/utils/webImportTasks.js'
import {EXPORT_FORMATS,EXPORT_MODES,exportModeAllowed,exportFilename,exportTaskTitle,parseLocalTasks,parseExportErrorText,importFileCheck,uniqueExportFilename,archiveFileCheck,enqueueSeriesExport,enqueueBackupExport} from '@/utils/webExportSeries.js'
import {flattenFolders} from '@/utils/webMcpScope.js'
import {useAuthStore} from '@/stores/auth.js'
const auth=useAuthStore()
const router=useRouter()
const goBack=()=>{if(window.history.length>1)router.back();else router.push('/zhiyu/admin')}
const docs=ref([]),fmt=ref('docx'),mode=ref('article'),docSearch=ref(''),folderFilter=ref('all'),flatFolders=ref([]),picked=ref(new Set())
const docsLoading=ref(false),docsError=ref('')
const busyImport=ref(false),fileEl=ref(null),pickedNames=ref([]),taskId=ref(''),taskState=ref(''),querying=ref(false)
watch(fmt,()=>{if(!exportModeAllowed(fmt.value,mode.value))mode.value='article'})
const filteredDocs=computed(()=>{const q=docSearch.value.trim().toLowerCase()
  return docs.value.filter(d=>{
    if(folderFilter.value==='root'&&d.folder_id)return false
    if(folderFilter.value!=='all'&&folderFilter.value!=='root'&&String(d.folder_id||'')!==folderFilter.value)return false
    return !q||(d.title||'').toLowerCase().includes(q)})})
function togglePick(id){const n=new Set(picked.value);n.has(id)?n.delete(id):n.add(id);picked.value=n}
const seenAllPicked=computed(()=>filteredDocs.value.length>0&&filteredDocs.value.every(d=>picked.value.has(d.id)))
function selectVisible(){const n=new Set(picked.value)
  if(seenAllPicked.value)filteredDocs.value.forEach(d=>n.delete(d.id))
  else filteredDocs.value.forEach(d=>n.add(d.id))
  picked.value=n}
async function loadDocs(){
  if(docsLoading.value)return
  docsLoading.value=true
  try{const r=await api.get('/docs',{params:{scope:'mine'}});docs.value=Array.isArray(r.data)?r.data:[];docsError.value=''}
  catch(e){docsError.value=errMsg(e,tr('我的笔记没加载出来，导出先用不了，重新加载看看'))}
  docsLoading.value=false
}
const KEY='zy_web_tasks';const tasks=ref(parseLocalTasks(localStorage.getItem(KEY)))
const blobs=ref({})
const save=()=>localStorage.setItem(KEY,JSON.stringify(tasks.value.slice(0,30).map(({progress,...r})=>r)))
const nowText=()=>new Date().toLocaleString('zh-CN',{hour12:false})
const log=(title,status,note='',id=null,kind='')=>{const t={id:Date.now()+'-'+Math.random().toString(36).slice(2,7),title,status,note,docId:id,kind,at:nowText()};tasks.value.unshift(t);save();return t}
const localStatusLabel=(t)=>({queued:tr('排队中'),running:t.kind==='import'?tr('导入中'):tr('导出中'),done:t.kind==='export'?tr('已下载'):tr('已完成'),failed:tr('失败了')}[t.status]||taskStatusLabel(t.status))
function patchTask(t,patch){Object.assign(t,patch);tasks.value=[...tasks.value];save()}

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
  if(!id)throw new Error(tr('任务没建起来'))
  aiTasks.value=upsertAiTaskEntry(aiTasks.value,{taskId:id,kind,target:target||null,title,
    status:r.data.data.status||'pending',params:payload,savedItems:[],
    at:new Date().toLocaleString('zh-CN',{hour12:false})})
  persistAi();startPolling()
  return id
}
async function retryAiTask(t){
  if(!t.params||busyTask.value)return
  busyTask.value=t.taskId
  try{await createAiTask(t.params,t.title,t.kind,t.target);toast.success(tr('已重新开始'))}
  catch(e){toast.error(errMsg(e,tr('重试没建起来，稍后再试')))}
  busyTask.value=''
}
async function pipelineFromDraft(t,target){
  const p=paperResult(t);if(!p||busyTask.value)return
  busyTask.value=t.taskId
  try{
    await createAiTask({kind:'pipeline',target,draft_id:p.draftId},
      aiTaskTitle('pipeline',target,p.draftTitle),'pipeline',target)
    toast.success(tr('已开始，生成好在这里确认'))
  }catch(e){toast.error(errMsg(e,tr('没建起来，稍后再试')))}
  busyTask.value=''
}
async function confirmItem(t,i){
  const res=pipelineResult(t);if(!res||busyItem.value)return
  busyItem.value=t.taskId+':'+i
  try{
    if(t.target==='flashcards')await api.post('/flashcards',flashcardConfirmPayload(res.items[i]))
    else await api.post('/questions',questionConfirmPayload(res.items[i]))
    const saved=[...(t.savedItems||[]),i]
    aiTasks.value=upsertAiTaskEntry(aiTasks.value,{taskId:t.taskId,savedItems:saved});persistAi()
    toast.success(t.target==='flashcards'?tr('已收进牌组'):tr('已入库'))
  }catch(e){toast.error(errMsg(e,tr('确认失败，稍后再试')))}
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

const importFiles=ref({})
async function runOneImport(t,f){
  patchTask(t,{status:'running',note:'',progress:0})
  const fd=new FormData();fd.append('file',f)
  const isZip=/\.zip$/i.test(f.name||'')
  if(isZip)fd.append('destination','study')
  try{
    if(isImportImage(f.name)){
      const r=await api.post('/ink-import',fd,{timeout:300000})
      patchTask(t,{status:'done',note:tr('已导入成图片笔记，进书房了')+importCharsSuffix(r.data,true),docId:r.data.id??r.data.data?.id,progress:null})
      loadServerTasks()
      return true
    }
    if(!isZip){
      fd.append('mode','auto')
      const r=await api.post('/import/async',fd,{timeout:120000,onUploadProgress:e=>{if(e.total)patchTask(t,{progress:Math.round(e.loaded/e.total*100)})}})
      const task=await pollImportTask(async id=>(await api.get('/import/tasks/'+id)).data,r.data.task_id,
        x=>patchTask(t,{note:importTaskLabel(x),progress:x.progress??null}))
      loadServerTasks()
      if(task.status==='failed')throw new Error(task.error||tr('导入失败，请重试'))
      patchTask(t,{status:'done',note:importTaskLabel(task),docId:task.doc_id,progress:null})
      return true
    }
    const r=await api.post('/import/archive',fd,{timeout:300000,onUploadProgress:e=>{if(e.total)patchTask(t,{progress:Math.round(e.loaded/e.total*100)})}})
    if(isZip){
      const bad=(r.data.results||[]).filter(x=>x.status==='failed')
      patchTask(t,{status:'done',progress:null,
        note:tr('整包导入 {a} 篇进书房（私密）', { a: r.data.ok_count })+importCharsSuffix(r.data)+(r.data.skip_count?tr('，跳过 {a} 个', { a: r.data.skip_count }):'')+(bad.length?tr('，{a} 篇没成：', { a: bad.length })+bad.map(x=>x.name).join(tr('、')):'')})
    }else{
      patchTask(t,{status:'done',note:tr('{a}（私密，已进书房）',{a:r.data.title||''}),docId:r.data.id,progress:null})
    }
    return true
  }catch(e){
    const results=e?.response?.data?.results
    const m=results?errMsg(e,tr('导入失败'))+'：'+results.filter(x=>x.status!=='ok').map(x=>x.name+'（'+(x.error||tr('失败'))+'）').join('；'):errMsg(e,tr('导入失败，稍后再试'))
    patchTask(t,{status:'failed',note:m,progress:null});return false}
}
async function doImport(){
  if(busyImport.value)return
  const files=Array.from(fileEl.value?.files||[]);if(!files.length){toast.error(tr('先选个文件'));return}
  busyImport.value=true
  let ok=0,bad=0
  for(const f of files){
    const t=log(tr('导入 {a}', { a: f.name }),'running','',null,'import')
    importFiles.value={...importFiles.value,[t.id]:f}
    const check=/\.zip$/i.test(f.name)?archiveFileCheck(f):(isImportImage(f.name)?(f.size>20*1024*1024?tr('文件超过 20MB'):''):importFileCheck(f))
    if(check){patchTask(t,{status:'failed',note:check,progress:null});bad++;continue}
    if(await runOneImport(t,f))ok++;else bad++
  }
  if(fileEl.value)fileEl.value.value='';pickedNames.value=[]
  busyImport.value=false
  if(ok)loadDocs()
  if(bad)toast.error(tr('成了 {a} 个，{b} 个没成，在下面队列里点「只重试这个」', { a: ok, b: bad }))
  else toast.success(tr('导入好了，已进书房（私密）'))
}
async function retryImport(t){
  const f=importFiles.value[t.id];if(!f||busyImport.value)return
  busyImport.value=true
  if(await runOneImport(t,f)){toast.success(tr('导入好了，已进书房（私密）'));loadDocs()}
  busyImport.value=false
}
// ── 导出队列：逐篇导，导好的 blob 留在本页可再次下载 ──
let queueRunning=false
function saveBlob(t,blob,filename){
  blobs.value={...blobs.value,[t.id]:{blob,filename}}
  const url=URL.createObjectURL(blob);const a=document.createElement('a')
  a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(url),4000)
}
function redownload(t){const b=blobs.value[t.id];if(b)saveBlob(t,b.blob,b.filename)}
async function runExport(t){
  patchTask(t,{status:'running',note:'',progress:null})
  try{
    let blob,filename
    if(t.seriesId){
      const r=await api.post(`/series/${t.seriesId}/export`,null,{responseType:'blob',timeout:300000})
      blob=r.data;filename=exportFilename(t.seriesTitle||tr('未命名合集'),'zip')
    }else if(t.backup){
      const r=await api.post('/export/backup',null,{responseType:'blob',timeout:300000})
      blob=r.data;filename=tr('知屿备份-{a}.zip', { a: new Date().toISOString().slice(0,10) })
    }else if(t.fmt==='md'){
      const r=await api.post(`/notes/${t.docId}/download`)
      if(!(r.data.content||'').trim())throw new Error(tr('笔记正文为空，无法导出'))
      blob=new Blob([r.data.content||''],{type:'text/markdown;charset=utf-8'})
      filename=exportFilename(r.data.title||t.docTitle,'md')
    }else{
      const r=await api.post(`/notes/${t.docId}/export?format=${t.fmt}&mode=${t.mode||'article'}`,null,{responseType:'blob',timeout:120000})
      blob=r.data;filename=exportFilename(t.docTitle,t.fmt,t.mode||'article')
    }
    filename=uniqueExportFilename(filename,tasks.value.filter(x=>x!==t&&x.status==='done').map(x=>x.note))
    patchTask(t,{status:'done',note:filename})
    saveBlob(t,blob,filename)
    toast.success(tr('导出好了：{a}', { a: filename }))
  }catch(e){
    let m=''
    if(e?.response?.data instanceof Blob){try{m=parseExportErrorText(await e.response.data.text())}catch{}}
    if(!m)m=e?.message&&!e?.response?e.message:errMsg(e,tr('导出失败，稍后再试'))
    patchTask(t,{status:'failed',note:m});toast.error(m)
  }
}
async function processQueue(){
  if(queueRunning)return
  queueRunning=true
  for(;;){
    const t=[...tasks.value].reverse().find(x=>x.kind==='export'&&x.status==='queued')
    if(!t)break
    await runExport(t)
  }
  queueRunning=false
}
function enqueueExport(){
  const chosen=docs.value.filter(d=>picked.value.has(d.id));if(!chosen.length)return
  let added=0,dup=0
  for(const d of chosen){
    const isDup=tasks.value.some(x=>x.kind==='export'&&x.docId===d.id&&x.fmt===fmt.value&&(x.mode||'article')===mode.value&&(x.status==='queued'||x.status==='running'))
    if(isDup){dup++;continue}
    const t=log(exportTaskTitle(d.title,fmt.value,mode.value),'queued','',d.id,'export')
    Object.assign(t,{fmt:fmt.value,mode:mode.value,docTitle:d.title||tr('未命名')});added++
  }
  save();picked.value=new Set()
  toast.success(tr('已加入导出队列 {a} 篇{b}，导好会自动下载', { a: added, b: dup ? tr('，{a} 篇已在队列里跳过', { a: dup }) : '' }))
  processQueue()
}
function retryExport(t){patchTask(t,{status:'queued',note:''});processQueue()}
const mySeries=ref([]),seriesLoading=ref(false),seriesError=ref('')
async function loadMySeries(){
  if(seriesLoading.value)return
  seriesLoading.value=true
  try{const r=await api.get('/series/mine',{params:{limit:50,page:1}});mySeries.value=r.data.data?.items||[];seriesError.value=''}
  catch(e){seriesError.value=errMsg(e,tr('我的合集没加载出来，整本导出先用不了，重新加载看看'))}
  seriesLoading.value=false
}
function enqueueSeries(s){
  const {added,task}=enqueueSeriesExport(tasks.value,s)
  if(!added){toast.warning(tr('这本已经在导出队列里了'));return}
  tasks.value.unshift(task);save()
  toast.success(tr('已加入导出队列，导好会自动下载'))
  processQueue()
}
function enqueueBackup(){
  const {added,task}=enqueueBackupExport(tasks.value)
  if(!added){toast.warning(tr('整库备份已经在导出队列里了'));return}
  tasks.value.unshift(task);save()
  toast.success(tr('已加入导出队列，导好会自动下载'))
  processQueue()
}
function removeTask(t){tasks.value=tasks.value.filter(x=>x!==t);const b={...blobs.value};delete b[t.id];blobs.value=b;save()}
async function queryTask(){
  if(querying.value)return
  if(!taskId.value.trim()){toast.warning(tr('先填任务编号'));return}
  querying.value=true
  try{const r=await api.get('/ai/tasks/'+taskId.value.trim());taskState.value=r.data.data?.status||r.data.status||''}
  catch(e){taskState.value='';toast.error(errMsg(e,tr('查不到这个任务')))}
  querying.value=false
}
const clearTasks=()=>{tasks.value=tasks.value.filter(t=>t.status==='queued'||t.status==='running');blobs.value={};save()}
const serverTasks=ref([]),serverLoading=ref(false),serverError=ref(''),convertingId=ref(0)
let serverTimer=null
async function loadServerTasks(){
  if(serverLoading.value)return
  serverLoading.value=true
  try{const r=await api.get('/import/tasks');serverTasks.value=r.data.tasks||[];serverError.value=''}
  catch(e){serverError.value=errMsg(e,tr('导入任务没加载出来，重新加载看看'))}
  serverLoading.value=false
  const active=serverTasks.value.some(t=>t.status==='pending'||t.status==='running')
  if(active&&!serverTimer)serverTimer=setInterval(loadServerTasks,3000)
  if(!active&&serverTimer){clearInterval(serverTimer);serverTimer=null}
}
async function convertServer(t,kind){
  if(convertingId.value)return
  convertingId.value=t.id
  try{
    const r=await api.post(convertEndpoint(t.doc_id,kind))
    const task=await pollImportTask(async id=>(await api.get('/import/tasks/'+id)).data,r.data.task_id)
    if(task.status==='failed')throw new Error(task.error||tr('转换失败，请重试'))
    toast.success(kind==='handwriting'?tr('已转成手写笔记（原件还在）'):tr('已转成文字笔记（原件还在）'))
  }catch(e){toast.error(e?.response?errMsg(e,tr('转换失败，请重试')):(e.message||tr('转换失败，请重试')))}
  convertingId.value=0;loadServerTasks()
}
function onVisible(){if(document.visibilityState==='visible'){loadDocs();loadMySeries();startPolling();loadServerTasks()}}
function onBeforeUnload(e){if(busyImport.value||tasks.value.some(t=>t.status==='queued'||t.status==='running')){e.preventDefault();e.returnValue=''}}
onMounted(()=>{
  if(!auth.isLogin){toast.warning(tr('登录后就能导入、导出文件了'));router.push({path:'/login',query:{redirect:'/zhiyu/tasks'}});return}
  startPolling();loadDocs();loadMySeries();loadServerTasks();processQueue();document.addEventListener('visibilitychange',onVisible);window.addEventListener('beforeunload',onBeforeUnload)})
onUnmounted(()=>{if(serverTimer)clearInterval(serverTimer);document.removeEventListener('visibilitychange',onVisible);window.removeEventListener('beforeunload',onBeforeUnload)})
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:1060px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:var(--sp-3)}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;min-width:40px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight: var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.box-count{font-size:var(--fs-sm);color:var(--text2)} .box-tip{text-align:center;padding:28px 0;color:var(--text2)}
.sec{font-family:var(--font-display);font-size:15px;color:var(--text1);margin:16px 0 6px}
.sec-row{display:flex;align-items:center;justify-content:space-between;gap:10px}.sec-row .sec{flex:1}
.btn.small{padding:3px 10px}.file-btn{display:inline-flex;align-items:center;cursor:pointer}
.row{display:flex;align-items:center;gap:8px;padding:8px 4px;border-bottom:1px solid var(--border);color:var(--text1);flex-wrap:wrap}
.row-main{flex:1;min-width:160px;display:flex;flex-direction:column;gap:2px;font-size:var(--fs-md)}.meta{font-size:var(--fs-sm);color:var(--text2)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:5px 12px;min-height:40px;box-sizing:border-box;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.on{background:var(--brand-1);color:#fff;border-color:var(--brand-1)}
input,select{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:6px 12px;min-height:40px;box-sizing:border-box;font-size:var(--fs-sm);font-family:inherit}
.form{display:flex;gap:6px;flex-wrap:wrap;align-items:center}.hint{font-size:var(--fs-xs);color:var(--text2);margin:0 0 8px;line-height:1.6}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px}
.stat{border:1px solid var(--border);border-radius:14px;padding:12px 14px;color:var(--text1)}.stat b{display:block;font-size:19px;font-family:var(--font-display)}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:1px 8px;color:var(--text2)}
.ai-task{border-bottom:1px solid var(--border);padding-bottom:8px;margin-bottom:2px}
.fail{color:var(--danger,#b3402e);font-size:var(--fs-sm);margin:4px 0}
.fail-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;color:var(--danger,#b3402e);font-size:var(--fs-sm)}
.task-row{border-bottom:1px solid var(--border);padding-bottom:6px}
.tag.bad{color:var(--danger,#b3402e);border-color:var(--danger,#b3402e)}
.bar{height:6px;border-radius:999px;background:var(--border);overflow:hidden;margin:4px 4px 8px}
.bar i{display:block;height:100%;background:var(--brand-1);border-radius:999px;transition:width .3s}
.bar i.indet{width:40%;animation:bar-slide 1.2s ease-in-out infinite alternate}
@keyframes bar-slide{from{margin-left:0}to{margin-left:60%}}
.item-row{display:flex;align-items:flex-start;gap:8px;padding:7px 4px;border-top:1px dashed var(--border);color:var(--text1);flex-wrap:wrap}
.pick-list{max-height:min(52dvh,520px);overflow-y:auto;border-top:1px solid var(--border);margin-top:8px}.pick-row{display:flex;align-items:center;gap:10px;min-height:40px;box-sizing:border-box;padding:5px 4px;border-bottom:1px solid var(--border);color:var(--text1);font-size:var(--fs-md);cursor:pointer}
.export-bar{position:sticky;bottom:12px;z-index:5;display:flex;align-items:center;gap:12px;margin-top:8px;padding:8px 12px;border:1px solid var(--border);border-radius:14px;background:var(--card-bg,var(--bg));box-shadow:0 6px 20px rgba(0,0,0,.14)}
.export-summary{flex:1;font-size:var(--fs-sm);color:var(--text2)}.export-bar .btn{flex-shrink:0;min-height:40px}
@media(max-width:900px){.export-bar{bottom:84px}}
.export-tools .grow{flex:1 1 150px;min-width:0}.export-tools select{padding-right:8px}.export-tools .btn{padding:5px 10px;white-space:nowrap}.pick-row input{accent-color:var(--brand-1);width:16px;height:16px;flex-shrink:0}.pick-row span:first-of-type{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
/* 桌面宽屏放宽一档（2026-12-29）：1060 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1300px; } }
@media (min-width: 1760px) { .box-page { max-width: 1500px; } }
</style>

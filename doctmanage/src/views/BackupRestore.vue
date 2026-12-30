<!-- 整库备份与恢复（2026-12-27）：选备份 zip → 预览（新增/相同/冲突/
     恢复不了什么）→ 选冲突策略并确认 → 执行（恢复前自动快照）→
     逐项结果 + 快照下载。填东西用整页不用弹窗。 -->
<template><div class="box-page">
<div class="box-head"><button class="box-back" type="button" @click="goBack" aria-label="返回">←</button><h1 class="box-title">整库备份与恢复</h1></div>
<p class="hint">把自己的全部笔记（私密也含，回收站不在内）打包成 zip 备份，图片、文件夹、标签、合集都跟随。恢复时先预览、再确认，恢复前会自动给当前数据留一份快照，恢复错了能下回来再恢复。</p>

<h2 class="sec">导出备份</h2>
<div class="form"><button class="btn primary" :disabled="exporting" @click="doExport">{{exporting?'导出中…':'导出整库备份'}}</button>
<span v-if="exportError" class="fail">{{exportError}}</span></div>

<h2 class="sec">从备份恢复</h2>
<p class="hint">选之前导出的备份 zip。只恢复到你自己的账号；新增的笔记一律先是私密，备份里原本公开的恢复后自己再公开。</p>
<div class="form"><label class="btn file-btn">选择备份 zip<input type="file" ref="fileEl" accept=".zip" @change="onPick" hidden/></label>
<span class="meta" v-if="fileName">{{fileName}}</span>
<button class="btn" :disabled="!file||previewing||restoring" @click="doPreview">{{previewing?'预览中…':'预览这个备份'}}</button></div>
<p v-if="previewError" class="fail-row"><span>{{previewError}}</span><button class="btn" :disabled="previewing" @click="doPreview">重试预览</button></p>

<template v-if="previewData">
<h2 class="sec">预览：{{fileName}}</h2>
<p class="summary">{{previewSummary(previewData)}}</p>
<div v-if="previewData.new_folders?.length" class="hint">将新建文件夹：{{previewData.new_folders.join('、')}}</div>
<div v-if="previewData.new_tags?.length" class="hint">将新建标签：{{previewData.new_tags.join('、')}}</div>
<div v-if="previewData.new_series?.length" class="hint">将新建合集：{{previewData.new_series.join('、')}}</div>
<div v-if="previewData.existing_series?.length" class="hint">合集已存在、章节并进去：{{previewData.existing_series.join('、')}}</div>
<ul class="unsupported"><li v-for="(u,i) in previewData.unsupported" :key="i">{{u}}</li></ul>
<div class="pick-list">
<div v-for="(it,i) in previewData.items" :key="i" class="pick-row">
<span class="row-title">{{it.title}}</span>
<span class="meta" v-if="it.folder">{{it.folder}}</span>
<span class="meta" v-if="it.tags?.length">{{it.tags.join('、')}}</span>
<span class="tag" :class="{bad:it.action==='failed',warn:it.action==='conflict'}">{{ACTION_LABEL[it.action]||it.action}}</span>
<span class="meta" v-if="it.error">{{it.error}}</span>
</div></div>

<h2 class="sec">同名冲突怎么处理</h2>
<label v-for="s in RESTORE_STRATEGIES" :key="s.value" class="strategy">
<input type="radio" name="strategy" :value="s.value" v-model="strategy"/>
<span><b>{{s.label}}</b><span class="meta">{{s.desc}}</span></span></label>

<div class="confirm-box">
<p>确认后立即恢复。恢复前会自动把你现在的全部笔记打包成一份快照留着（恢复完能下载）；逐篇结果会列在下面，失败的不会装成功。</p>
<label class="strategy"><input type="checkbox" v-model="confirmed"/>
<span>我看过预览，知道将新增/跳过/覆盖多少篇，也知道什么恢复不了</span></label>
<div class="form" style="margin-top:10px">
<button class="btn primary" :disabled="!confirmed||restoring" @click="doRestore">{{restoring?'恢复中…别关页面':'确认恢复'}}</button>
<button class="btn" :disabled="restoring" @click="reset">取消，重新选</button></div>
<p v-if="restoreError" class="fail-row"><span>{{restoreError}}</span><button class="btn" :disabled="restoring" @click="doRestore">重试恢复</button></p>
</div>
</template>

<template v-if="result">
<h2 class="sec">恢复结果</h2>
<p class="summary">{{resultSummary(result)}}</p>
<p v-for="(w,i) in result.warnings" :key="'w'+i" class="hint">{{w}}</p>
<div class="form" v-if="result.snapshot">
<button class="btn" @click="downloadSnapshot(result.snapshot.name)">下载恢复前快照（{{result.snapshot.note_count}} 篇）</button>
<button class="btn" @click="$router.push('/zhiyu/admin')">去书房看</button></div>
<div class="pick-list">
<div v-for="(r,i) in result.results" :key="i" class="pick-row">
<span class="row-title">{{r.title}}</span>
<span class="tag" :class="{bad:r.status==='failed'}">{{RESULT_LABEL[r.status]||r.status}}</span>
<span class="meta" v-if="r.error">{{r.error}}</span>
<button v-if="r.doc_id" class="btn small" @click="$router.push('/zhiyu/notes/'+r.doc_id)">打开</button>
</div></div>
</template>

<template v-if="snapshots.length">
<h2 class="sec">恢复前快照</h2>
<p class="hint">每次恢复前自动留的，只保留最近 5 份。选它当备份文件就能恢复回当时。</p>
<div v-for="s in snapshots" :key="s.name" class="pick-row">
<span class="row-title">{{s.created_at}}</span><span class="meta">{{(s.size/1024).toFixed(0)}} KB</span>
<button class="btn small" @click="downloadSnapshot(s.name)">下载</button></div>
</template>
</div></template>
<script setup>
import {ref,onMounted,onUnmounted} from 'vue';import {useRouter,onBeforeRouteLeave} from 'vue-router'
import toast from '@/utils/toast.js';import api from '@/utils/api.js'
import {errMsg} from '@/utils/webSync3.js'
import {RESTORE_STRATEGIES,ACTION_LABEL,RESULT_LABEL,backupFileCheck,previewSummary,resultSummary} from '@/utils/webBackupRestore.js'
import {useAuthStore} from '@/stores/auth.js'
const auth=useAuthStore();const router=useRouter()
const goBack=()=>{if(window.history.length>1)router.back();else router.push('/zhiyu/tasks')}
const exporting=ref(false),exportError=ref('')
const fileEl=ref(null),file=ref(null),fileName=ref('')
const previewing=ref(false),previewData=ref(null),previewError=ref('')
const strategy=ref('skip'),confirmed=ref(false)
const restoring=ref(false),result=ref(null),restoreError=ref('')
const snapshots=ref([])
async function doExport(){
  if(exporting.value)return;exporting.value=true;exportError.value=''
  try{
    const r=await api.post('/export/backup',null,{responseType:'blob',timeout:300000})
    const url=URL.createObjectURL(r.data);const a=document.createElement('a')
    a.href=url;a.download='知屿备份-'+new Date().toISOString().slice(0,10)+'.zip'
    document.body.appendChild(a);a.click();a.remove()
    setTimeout(()=>URL.revokeObjectURL(url),4000)
    toast.success('备份导出好了，存好这个 zip')
  }catch(e){exportError.value=errMsg(e,'备份导出失败，稍后再试')}
  exporting.value=false
}
function onPick(){
  const f=fileEl.value?.files?.[0]||null
  file.value=f;fileName.value=f?f.name:''
  previewData.value=null;result.value=null;previewError.value='';restoreError.value='';confirmed.value=false
  const check=backupFileCheck(f)
  if(f&&check)previewError.value=check
}
async function doPreview(){
  if(!file.value||previewing.value)return
  const check=backupFileCheck(file.value)
  if(check){previewError.value=check;return}
  previewing.value=true;previewError.value=''
  const fd=new FormData();fd.append('file',file.value)
  try{
    const r=await api.post('/backup/restore/preview',fd,{timeout:300000})
    previewData.value=r.data;confirmed.value=false
  }catch(e){previewError.value=errMsg(e,'预览失败，换个备份包或稍后再试')}
  previewing.value=false
}
async function doRestore(){
  if(!file.value||restoring.value||!confirmed.value)return
  restoring.value=true;restoreError.value=''
  const fd=new FormData();fd.append('file',file.value)
  fd.append('strategy',strategy.value);fd.append('confirm','1')
  try{
    const r=await api.post('/backup/restore',fd,{timeout:600000})
    result.value=r.data;previewData.value=null
    toast.success('恢复完成：'+resultSummary(r.data))
    loadSnapshots()
  }catch(e){restoreError.value=errMsg(e,'恢复失败，当前数据没被改动，可以重试')}
  restoring.value=false
}
function reset(){
  file.value=null;fileName.value='';previewData.value=null;result.value=null
  previewError.value='';restoreError.value='';confirmed.value=false
  if(fileEl.value)fileEl.value.value=''
}
async function downloadSnapshot(name){
  try{
    const r=await api.get('/backup/snapshots/'+name,{responseType:'blob',timeout:300000})
    const url=URL.createObjectURL(r.data);const a=document.createElement('a')
    a.href=url;a.download='知屿恢复前快照-'+name
    document.body.appendChild(a);a.click();a.remove()
    setTimeout(()=>URL.revokeObjectURL(url),4000)
  }catch(e){toast.error(errMsg(e,'快照下载失败，稍后再试'))}
}
async function loadSnapshots(){
  try{const r=await api.get('/backup/snapshots');snapshots.value=r.data.items||[]}catch(e){snapshots.value=[]}
}
function onBeforeUnload(e){if(restoring.value||exporting.value){e.preventDefault();e.returnValue=''}}
onBeforeRouteLeave(()=>{if(restoring.value){toast.warning('正在恢复，别离开这一页');return false}})
onMounted(()=>{
  if(!auth.isLogin){toast.warning('登录后就能备份和恢复了');router.push({path:'/login',query:{redirect:'/zhiyu/backup-restore'}});return}
  loadSnapshots();window.addEventListener('beforeunload',onBeforeUnload)})
onUnmounted(()=>window.removeEventListener('beforeunload',onBeforeUnload))
</script><style scoped>.box-page{padding:var(--page-pad-top) 32px 40px;max-width:880px;margin:0 auto;box-sizing:border-box}
.box-head{display:flex;align-items:center;gap:10px;margin-bottom:var(--sp-4)}
.box-back{border:none;background:transparent;font-size:18px;color:var(--text1);cursor:pointer;min-width:40px;min-height:40px}
.box-title{margin:0;font-size:17px;font-weight: var(--fw-xbold);color:var(--text1);flex:1;font-family:var(--font-display)}
.sec{font-family:var(--font-display);font-size:var(--fs-lg);color:var(--text1);margin:var(--sp-3) 0 var(--sp-2)}
.btn{border:1px solid var(--border);background:transparent;color:var(--text1);border-radius:999px;padding:7px 16px;min-height:40px;box-sizing:border-box;cursor:pointer;font-size:var(--fs-sm);font-family:inherit}
.btn.primary{background:var(--brand-1);border-color:var(--brand-1);color:#fff}.btn:disabled{opacity:.55;cursor:default}
.btn.small{padding:3px 12px;min-height:40px}
.file-btn{display:inline-block}
.form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.hint{font-size:var(--fs-xs);color:var(--text2);line-height:1.7}
.summary{font-size:var(--fs-sm);color:var(--text1);font-weight: var(--fw-semi)}
.fail{color:var(--danger,#b3402e);font-size:var(--fs-sm)}
.fail-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;color:var(--danger,#b3402e);font-size:var(--fs-sm)}
.tag{font-size:var(--fs-xs);border:1px solid var(--border);border-radius:999px;padding:2px 10px;color:var(--text2);white-space:nowrap}
.tag.bad{color:var(--danger,#b3402e);border-color:var(--danger,#b3402e)}
.tag.warn{color:var(--brand-1);border-color:var(--brand-1)}
.meta{font-size:var(--fs-sm);color:var(--text2)}
.unsupported{margin:8px 0;padding-left:18px;font-size:var(--fs-xs);color:var(--text2);line-height:1.8}
.pick-list{max-height:min(52dvh,520px);overflow-y:auto;border-top:1px solid var(--border);margin-top:10px}
.pick-row{display:flex;align-items:center;gap:10px;padding:8px 4px;min-height:40px;box-sizing:border-box;border-bottom:1px solid var(--border);color:var(--text1);font-size:var(--fs-sm);flex-wrap:wrap}
.row-title{flex:1;min-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.strategy{display:flex;gap:10px;align-items:flex-start;padding:10px 4px;color:var(--text1);font-size:var(--fs-sm);cursor:pointer}
.strategy input{accent-color:var(--brand-1);width:16px;height:16px;flex-shrink:0;margin-top:2px}
.strategy b{display:block;margin-bottom:2px}
.strategy>span{flex:1;min-width:0}
.confirm-box{border:1px solid var(--border);border-radius:14px;padding:14px 16px;margin-top:14px;color:var(--text1);font-size:var(--fs-sm);line-height:1.7}
.confirm-box p{margin:0 0 8px}
@media(max-width:900px){.box-page{padding-left:var(--sp-3);padding-right:var(--sp-3)}}
/* 桌面宽屏放宽一档（2026-12-29）：880 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>

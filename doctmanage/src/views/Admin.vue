<!-- 书房：私人工作台（不是书架陈列）。
     布局：左栏文件夹筛选 + 主区「继续写 / 筛选后的笔记列表 / 收藏的句子 / 待复习」。
     新建笔记：标题行右端铜色「+ 新建笔记」是本页新建的唯一主入口（直达空白编辑器 /zhiyu/edit），
     侧栏不再放全局新建按钮；文件夹在写完之后再定（编辑器不预选文件夹；归档用右键「移入文件夹」）。
     导入文件 / AI 构建 / 上传：标题行下方一行小字按钮（P2-22），Word/PDF/PPT/Excel/MD/TXT/HTML 解析为 Markdown 草稿。
     左栏点文件夹只看该文件夹（全部笔记 / 未分类 / 各文件夹），文件夹右键可重命名/删除。 -->
<template>
  <div class="study-page" :class="{ collapsed: sideCollapsed, 'side-open': sideOpen }">
    <!-- 移动端抽屉遮罩，点击关闭 -->
    <div v-if="sideOpen" class="sb-mask" @click="sideOpen = false"></div>
    <!-- 左侧：文件夹导航 -->
    <aside class="study-side">
      <template v-if="sideFull">
        <div class="side-head">
          <span class="side-count">{{ myNotes.length }} 篇</span>
          <button class="side-toggle" data-tip="收起左侧栏" @click="onSideToggle">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><line x1="10.2" y1="4" x2="10.2" y2="20"/></svg>
          </button>
          <!-- 移动端抽屉内关闭按钮（仅 ≤860px 显示）：标题行里的 ☰ 打开抽屉后会被遮罩盖住，抽屉里要留一个 ✕ -->
          <button class="side-close" type="button" aria-label="关闭书房" @click="sideOpen = false">✕</button>
        </div>
        <div class="side-nav">
          <div v-if="loading" class="side-empty">加载中…</div>
          <div v-else-if="!folderNav.length" class="side-empty">还没有文件夹</div>
          <div v-for="f in folderNav" :key="f.key" class="side-group">
            <div class="side-type" :class="{ on: activeFolder === f.key }" :style="{ paddingLeft: (10 + f.depth * 14) + 'px' }" @click="selectFolder(f.key)" @contextmenu.prevent="onFolderCtx($event, f)">
              <AppIcon name="folder" />
              <span class="type-name">{{ f.name }}</span>
              <span class="type-num">{{ f.count }}</span>
              <button v-if="f.key !== 'all' && f.key !== 'root'" class="type-menu" type="button" title="管理文件夹" @click.stop="onFolderCtx($event, f)">···</button>
            </div>
          </div>
          <div class="rail-new">
            <button v-if="!newFolderOpen" class="rail-new-btn" type="button" @click="newFolderOpen = true">+ 新建文件夹</button>
            <div v-else class="rail-new-row">
              <input v-model="newFolderName" class="modal-input" placeholder="文件夹名称" @keyup.enter="createFolder" />
              <div class="rail-new-acts">
                <button class="modal-btn ghost" type="button" @click="newFolderOpen = false; newFolderName = ''">取消</button>
                <button class="modal-btn primary" type="button" :disabled="!newFolderName.trim() || creatingFolder" @click="createFolder">创建</button>
              </div>
            </div>
          </div>
        </div>
      </template>
      <button v-else class="sb-rail" data-tip="展开书房" data-tip-align="left" @click="onRailClick">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><line x1="10.2" y1="4" x2="10.2" y2="20"/></svg>
      </button>
    </aside>

    <!-- 右侧主区：工作台 -->
    <main class="study-main">
      <div class="main-head">
        <div class="head-row">
          <!-- 移动端：打开文件夹抽屉（仅 ≤860px 显示，收在标题行里，不悬浮） -->
          <button class="sb-open" :data-tip="sideOpen ? '关闭书房' : '打开书房'" @click="sideOpen = !sideOpen">{{ sideOpen ? '✕' : '☰' }}</button>
          <h2 class="main-title">我的书房</h2>
          <button class="act-btn primary" @click="newNote"><span class="plus">+</span> 新建笔记</button>
        </div>
        <div class="head-meta">
          <span class="main-sub">共 {{ myNotes.length }} 篇 · {{ flatFolders.length }} 个文件夹</span>
          <div class="study-actions">
            <button class="act-btn" type="button" @click="importOpen = true"><AppIcon name="doc" /> 导入成笔记</button>
            <button class="act-btn" type="button" @click="uploadOpen = true"><AppIcon name="upload" /> 上传原文件</button>
            <button class="act-btn" type="button" @click="aiOpen = true"><AppIcon name="bot" /> AI 构建</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/tasks')"><AppIcon name="download" /> 导出笔记</button>
          </div>
        </div>
      </div>

      <!-- 继续写：未保存的本地草稿 + 最近编辑的 2 篇 -->
      <section v-if="resumeList.length" class="wb-section">
        <div class="section-head"><h3 class="section-title">继续写</h3></div>
        <div class="resume-list">
          <div v-for="r in resumeList" :key="r.key" class="resume-row" @click="resumeGo(r)">
            <div class="resume-info">
              <div class="resume-title">{{ r.title || '未命名笔记' }}<span v-if="r.unsaved" class="unsaved-tag">未保存</span></div>
              <div class="resume-meta">{{ r.meta }}</div>
            </div>
            <span class="resume-go">继续写 →</span>
          </div>
        </div>
      </section>

      <!-- 笔记列表：按左栏文件夹筛选（全部 / 未分类 / 某文件夹），最新在前 -->
      <section class="wb-section">
        <div class="section-head">
          <h3 class="section-title">{{ listTitle }}</h3>
          <span class="section-num">{{ filteredNotes.length }} 篇</span>
          <label class="study-search"><AppIcon name="search" /><input v-model="searchText" type="search" placeholder="搜标题或内容…" @input="onSearchInput" /></label>
        </div>
        <div v-if="loading" class="list-empty">加载中…</div>
        <div v-else-if="!filteredNotes.length && searchText.trim()" class="list-empty">没有找到「{{ searchText.trim() }}」相关的笔记<br /><button class="empty-act" type="button" @click="searchText = ''; onSearchInput()">清空搜索</button></div>
        <div v-else-if="!filteredNotes.length && activeFolder === 'all'" class="list-empty">还没有笔记，写下第一篇吧<br /><button class="empty-act" type="button" @click="newNote">新建笔记</button> <button class="empty-act ghost" type="button" @click="importOpen = true">导入成笔记</button></div>
        <div v-else-if="!filteredNotes.length" class="list-empty">这个文件夹还是空的<br /><button class="empty-act" type="button" @click="newNote">新建笔记</button></div>
        <div v-else class="shelf-list">
          <div v-for="shelf in noteShelves" :key="shelf.key" class="shelf">
            <div class="shelf-head">
              <AppIcon name="folder" />
              <span class="shelf-name">{{ shelf.name }}</span>
              <span class="shelf-count">{{ shelf.docs.length }} 本</span>
            </div>
            <div class="book-grid">
              <div v-for="n in shelf.docs" :key="n.id" class="book-cell" @click="openNote(n.public_id || n.id)" @contextmenu.prevent="openCtxMenu($event, n)">
                <div class="book-cover-wrap">
                  <BookCover :doc="n" size="lg" />
                  <button class="book-more" type="button" title="更多操作：出题 / 生成闪卡 / 移入文件夹 / 删除" @click.stop="openCtxMenu($event, n)">···</button>
                </div>
                <p class="book-title">{{ n.title }}<span v-if="n.ink_pages" class="ink-badge"><AppIcon name="pen" /> 手写</span></p>
                <p class="book-meta">{{ n.type || '笔记' }} · {{ fmtTime(n.updated_at) }}</p>
              </div>
            </div>
          </div>
        </div>
        <button v-if="filteredNotes.length > recentLimit" class="more-btn" type="button" @click="showAllRecent = !showAllRecent">{{ showAllRecent ? '收起' : '查看全部 ' + filteredNotes.length + ' 篇' }}</button>
      </section>

      <!-- 底部：收藏的句子 / 待复习 -->
      <div class="wb-bottom">
        <section class="wb-section half">
          <div class="section-head">
            <h3 class="section-title">收藏的句子</h3>
            <router-link class="more-link" to="/zhiyu/user/favorites">全部收藏 →</router-link>
          </div>
          <div v-if="favLoading" class="list-empty">加载中…</div>
          <div v-else-if="!favSentences.length" class="list-empty">还没有收藏的句子<br /><span class="empty-hint">在笔记行点「收藏句子」，挑一句收进来</span></div>
          <div v-else class="sentence-list">
            <div v-for="s in favSentences" :key="s.id" class="sentence-row" @click="openNote(s.public_id || s.doc_id)">
              <p class="sentence-text">“{{ s.sentence }}”</p>
              <div class="sentence-foot">
                <span class="sentence-src">—— 《{{ s.title }}》</span>
                <button class="sentence-unfav" type="button" title="取消收藏" @click.stop="unfavSentence(s)"><AppIcon name="star" filled /> 取消收藏</button>
              </div>
            </div>
          </div>
        </section>
        <section class="wb-section half">
          <div class="section-head">
            <h3 class="section-title">待复习</h3>
            <router-link class="more-link" to="/zhiyu/review">去复习 →</router-link>
          </div>
          <div v-if="reviewLoading" class="list-empty">加载中…</div>
          <div v-else-if="!reviewDue.length" class="list-empty">今日没有到期的复习</div>
          <div v-else class="review-list">
            <div v-for="r in reviewDue" :key="r.doc_id" class="review-row" @click="openNote(r.public_id || r.doc_id)">
              <div class="review-info">
                <div class="review-title">{{ r.title }}</div>
                <div class="review-meta">间隔 {{ r.interval_days }} 天 · 第 {{ (r.reps || 0) + 1 }} 次</div>
              </div>
              <span class="review-go">复习 →</span>
            </div>
          </div>
        </section>
      </div>
    </main>

    <!-- 右键菜单：打开 / 编辑 / 收藏句子 / 移入文件夹 / 加入阅览室 / 删除 -->
    <div v-if="ctxMenu.show" ref="ctxMenuEl" class="ctx-menu" :style="{ left: ctxMenu.x + 'px', top: ctxMenu.y + 'px' }">
      <button class="ctx-item" @click="ctxOpen"><AppIcon name="doc" /> 打开</button>
      <button class="ctx-item" @click="ctxEdit"><AppIcon name="pen" /> 编辑</button>
      <button class="ctx-item" @click="ctxFavSentence"><AppIcon name="star" /> 收藏句子</button>
      <button class="ctx-item" @click="openMoveModal(ctxMenu.doc)"><AppIcon name="folder" /> 移入文件夹</button>
      <button v-if="showListPipeline(ctxMenu.doc, null, true)" class="ctx-item" :disabled="!!pipelineBusy" @click="ctxPipeline('questions')"><AppIcon name="bot" /> 出题到任务中心</button>
      <button v-if="showListPipeline(ctxMenu.doc, null, true)" class="ctx-item" :disabled="!!pipelineBusy" @click="ctxPipeline('flashcards')"><AppIcon name="bot" /> 生成闪卡</button>
      <button class="ctx-item" @click="ctxToggleRoom"><AppIcon name="book-open" /> {{ ctxMenu.doc && roomIds.has(ctxMenu.doc.id) ? '移出阅览室' : '加入阅览室' }}</button>
      <button class="ctx-item danger" @click="askDelete(ctxMenu.doc)"><AppIcon name="trash" /> 删除</button>
    </div>

    <!-- 文件夹右键菜单：重命名 / 删除 -->
    <div v-if="folderMenu.show" ref="folderMenuEl" class="ctx-menu" :style="{ left: folderMenu.x + 'px', top: folderMenu.y + 'px' }">
      <button class="ctx-item" @click="askRenameFolder"><AppIcon name="pen" /> 重命名</button>
      <button class="ctx-item danger" @click="askDeleteFolder"><AppIcon name="trash" /> 删除</button>
    </div>

    <!-- 重命名文件夹 -->
    <div v-if="renameOpen" class="modal-mask" @click.self="renameOpen = false">
      <div class="modal-card">
        <div class="modal-title"><AppIcon name="folder" /> 重命名文件夹</div>
        <div class="modal-row" style="margin-top: var(--sp-3);"><input v-model="renameName" class="modal-input" placeholder="文件夹名称" @keyup.enter="confirmRenameFolder" /></div>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="renameOpen = false">取消</button>
          <button class="modal-btn primary" :disabled="!renameName.trim() || renaming" @click="confirmRenameFolder">{{ renaming ? '保存中…' : '确认' }}</button>
        </div>
      </div>
    </div>

    <!-- 删除文件夹确认（仅空文件夹可删） -->
    <div v-if="folderDelOpen" class="modal-mask" @click.self="folderDelOpen = false">
      <div class="modal-card">
        <div class="modal-title"><AppIcon name="trash" /> 删除文件夹</div>
        <p class="modal-desc">确定删除「{{ folderDelTarget?.name }}」吗？仅空文件夹可以删除，里面还有笔记或子文件夹时请先移出。</p>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="folderDelOpen = false">取消</button>
          <button class="modal-btn danger" :disabled="deletingFolder" @click="confirmDeleteFolder">{{ deletingFolder ? '删除中…' : '确认删除' }}</button>
        </div>
      </div>
    </div>

    <!-- 移入文件夹 -->
    <div v-if="moveOpen" class="modal-mask" @click.self="moveOpen = false">
      <div class="modal-card">
        <div class="modal-title"><AppIcon name="folder" /> 移入文件夹</div>
        <p class="modal-desc">《{{ moveTarget?.title }}》</p>
        <div class="move-list">
          <button
            v-for="f in moveOptions" :key="f.key" type="button"
            class="move-opt" :class="{ on: moveFolderId === f.id }"
            :style="{ paddingLeft: (14 + (f.depth || 0) * 14) + 'px' }"
            @click="moveFolderId = f.id"
          ><AppIcon name="folder" /> {{ f.name }}</button>
        </div>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="moveOpen = false">取消</button>
          <button class="modal-btn primary" :disabled="moving" @click="confirmMove">{{ moving ? '移动中…' : '确认移动' }}</button>
        </div>
      </div>
    </div>

    <!-- 删除确认（主题风格弹窗） -->
    <div v-if="delOpen" class="modal-mask" @click.self="delOpen = false">
      <div class="modal-card">
        <div class="modal-title"><AppIcon name="trash" /> 删除笔记</div>
        <p class="modal-desc">确定删除《{{ delTarget?.title }}》吗？会先移入回收站保留 30 天，期间能恢复；彻底删除在回收站里做。</p>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="delOpen = false">取消</button>
          <button class="modal-btn danger" :disabled="deleting" @click="confirmDelete">{{ deleting ? '删除中…' : '移入回收站' }}</button>
        </div>
      </div>
    </div>

    <!-- 收藏句子：从这篇笔记里挑一句收进书房 -->
    <div v-if="sentenceOpen" class="modal-mask" @click.self="sentenceOpen = false">
      <div class="modal-card wide">
        <div class="modal-title"><AppIcon name="star" /> 收藏句子</div>
        <p class="modal-desc">《{{ sentenceTarget?.title }}》</p>
        <div v-if="sentenceLoading" class="list-empty">加载中…</div>
        <div v-else-if="!sentenceOptions.length" class="list-empty">这篇笔记没有可收藏的句子</div>
        <div v-else class="sentence-pick-list">
          <button v-for="(s, i) in sentenceOptions" :key="i" type="button" class="sentence-pick" @click="favSentence(s)">“{{ s }}”</button>
        </div>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="sentenceOpen = false">关闭</button>
        </div>
      </div>
    </div>

    <!-- 上传弹窗 -->
    <div v-if="uploadOpen" class="modal-mask" @click.self="uploadOpen = false">
      <div class="modal">
        <h3><AppIcon name="upload" /> 上传原文件</h3>
        <p class="modal-tip">支持 Markdown / PDF / PPT / Word / 图片 / 文本（md 自动解析为笔记，其他作为附件）</p>
        <div class="sec-group">
          <button type="button" class="sec-head" @click="upSec.file = !upSec.file"><span class="sec-chev" :class="{ open: upSec.file }"></span>文件</button>
          <div v-if="upSec.file" class="sec-body">
            <input type="file" multiple class="file-input" @change="onPickFiles" />
            <div v-if="uploadFiles.length" class="file-list">
              <span v-for="f in uploadFiles" :key="f.name" class="file-item">{{ f.name }}</span>
            </div>
          </div>
        </div>
        <div class="sec-group">
          <button type="button" class="sec-head" @click="upSec.meta = !upSec.meta"><span class="sec-chev" :class="{ open: upSec.meta }"></span>分类与可见</button>
          <div v-if="upSec.meta" class="sec-body">
            <div class="modal-row"><label>科目</label><input v-model="uploadType" class="modal-input" placeholder="如：高等数学" /></div>
            <div class="modal-row">
              <label>公开</label>
              <VisibilitySelect v-model="uploadVis" :options="uploadVisOptions" />
            </div>
          </div>
        </div>
        <div class="sec-group">
          <button type="button" class="sec-head" @click="upSec.price = !upSec.price"><span class="sec-chev" :class="{ open: upSec.price }"></span>下载与定价</button>
          <div v-if="upSec.price" class="sec-body">
            <div class="modal-row">
              <label>开放下载</label><input type="checkbox" v-model="uploadDL" />
              <label class="ml">收费（知屿币）</label><input v-model.number="uploadPrice" type="number" min="0" max="99999" class="modal-input w60" :class="{ 'input-err': uploadPriceErr || uploadPriceMaxErr }" :disabled="uploadVis === 'private'" />
              <span v-if="uploadPriceErr" class="price-err">价格不能为负数</span>
              <span v-else-if="uploadPriceMaxErr" class="price-err">价格不能超过 99999</span>
              <span v-else-if="uploadVis === 'private'" class="hint">私密笔记不可购买，无需定价</span>
            </div>
            <div class="modal-row">
              <label>仅预览</label><input type="checkbox" v-model="uploadPreview" />
              <span class="hint">开启后未购买者只能预览前 500 字</span>
            </div>
          </div>
        </div>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="uploadOpen = false">取消</button>
          <button class="modal-btn primary" :disabled="uploading" @click="doUpload">{{ uploading ? '上传中…' : '确认上传' }}</button>
        </div>
      </div>
    </div>

    <!-- 导入弹窗：多格式文件解析为 Markdown 草稿（P2-22） -->
    <div v-if="importOpen" class="modal-mask" @click.self="importOpen = false">
      <div class="modal">
        <h3><AppIcon name="doc" /> 导入成笔记</h3>
        <p class="modal-tip">支持 Word / PDF / PPT / Excel / Markdown / 文本 / 网页，解析为 Markdown 草稿存入书房，可继续编辑。单个文件不超过 20MB；扫描版 PDF（无文字层）暂不支持。</p>
        <div class="modal-row"><label>文件</label><input type="file" class="file-input" accept=".docx,.pptx,.xlsx,.pdf,.md,.markdown,.txt,.html,.htm" @change="onPickImportFile" /></div>
        <div v-if="importFile" class="file-list"><span class="file-item">{{ importFile.name }}（{{ (importFile.size / 1024).toFixed(0) }} KB）</span></div>
        <div class="modal-row"><label>标题</label><input v-model="importTitle" class="modal-input" placeholder="留空则用文件名" /></div>
        <div class="modal-row"><label>科目</label><input v-model="importType" class="modal-input" placeholder="如：高等数学" /></div>
        <p v-if="importErr" class="price-err">{{ importErr }}</p>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="importOpen = false">取消</button>
          <button class="modal-btn primary" :disabled="!importFile || importing" @click="doImport">{{ importing ? '正在解析…' : '开始导入' }}</button>
        </div>
      </div>
    </div>

    <!-- AI 构建弹窗 -->
    <div v-if="aiOpen" class="modal-mask" @click.self="aiOpen = false">
      <div class="modal wide">
        <h3><AppIcon name="bot" /> AI 构建笔记</h3>
        <div v-if="aiMode === 'draft'">
          <p class="modal-tip">输入主题，AI 基于你的知识库生成一份 Markdown 笔记草稿，预览确认后加入书房。</p>
          <div class="modal-row"><label>主题</label><input v-model="aiTopic" class="modal-input" placeholder="如：二重积分的换序方法" @keyup.enter="aiGenerate" /></div>
          <div class="modal-row"><label>标题</label><input v-model="aiTitle" class="modal-input" placeholder="留空则用主题" /></div>
          <div class="modal-actions">
            <button class="modal-btn ghost" @click="aiOpen = false">取消</button>
            <button class="modal-btn primary" :disabled="aiBusy || !aiTopic.trim()" @click="aiGenerate">{{ aiBusy ? '生成中…' : '生成草稿' }}</button>
          </div>
        </div>
        <div v-else>
          <div class="sec-group">
            <button type="button" class="sec-head" @click="aiSec.meta = !aiSec.meta"><span class="sec-chev" :class="{ open: aiSec.meta }"></span>基本信息</button>
            <div v-if="aiSec.meta" class="sec-body">
              <div class="modal-row"><label>标题</label><input v-model="aiTitle" class="modal-input" /></div>
              <div class="modal-row"><label>科目</label><input v-model="aiType" class="modal-input" /></div>
            </div>
          </div>
          <div class="sec-group">
            <button type="button" class="sec-head" @click="aiSec.pub = !aiSec.pub"><span class="sec-chev" :class="{ open: aiSec.pub }"></span>发布设置</button>
            <div v-if="aiSec.pub" class="sec-body">
              <div class="modal-row">
                <label>公开</label>
                <VisibilitySelect v-model="aiVis" :options="aiVisOptions" />
              </div>
              <div class="modal-row">
                <label>开放下载</label><input type="checkbox" v-model="aiDL" />
                <label class="ml">收费</label><input v-model.number="aiPrice" type="number" min="0" max="99999" class="modal-input w60" :class="{ 'input-err': aiPriceErr || aiPriceMaxErr }" :disabled="aiVis === 'private'" />
                <span v-if="aiPriceErr" class="price-err">价格不能为负数</span>
                <span v-else-if="aiPriceMaxErr" class="price-err">价格不能超过 99999</span>
              </div>
              <div class="modal-row">
                <label>仅预览</label><input type="checkbox" v-model="aiPreview" />
              </div>
            </div>
          </div>
          <div class="ai-preview"><pre class="ai-gen">{{ aiGen }}</pre></div>
          <div class="modal-actions">
            <button class="modal-btn ghost" @click="aiMode = 'draft'; aiGen = ''">重新生成</button>
            <button class="modal-btn primary" :disabled="aiBusy" @click="aiConfirm">确认加入书房</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import api from '@/utils/api.js'
import { toast } from '@/utils/toast.js'
import { escapeHtml } from '@/utils/mdText.js'
import VisibilitySelect from '@/components/VisibilitySelect.vue'
import BookCover from '@/components/BookCover.vue'
import AppIcon from '@/design/AppIcon.vue'
import { aiTaskTitle, registerAiTask, showListPipeline, listPipelinePayload } from '@/utils/webPipeline.js'

export default {
  name: 'AdminStudy',
  components: { VisibilitySelect, AppIcon, BookCover },
  data() {
    return {
      myNotes: [],
      loading: true,
      folders: [],          // /api/folders 返回的嵌套树
      activeFolder: 'all',  // all | root | f<id>：左栏筛选，默认全部
      newFolderOpen: false,
      newFolderName: '',
      creatingFolder: false,
      // 收藏的句子（真实句子收藏）与待复习
      favSentences: [],
      favLoading: true,
      // 收藏句子选择器：从一篇笔记的正文里挑一句
      sentenceOpen: false, sentenceTarget: null, sentenceOptions: [], sentenceLoading: false,
      reviewDue: [],
      reviewLoading: true,
      // 阅读进度：doc_id → { pct, finished }（云端 reading_progress）
      progressMap: {},
      // 本地未保存的新建草稿（编辑器 zhiyu_draft_new）
      localDraft: null,
      recentLimit: 12,
      showAllRecent: false,
      searchText: '',  // 书房内搜索：标题/内容，跨文件夹
      searchResults: null, // 后端搜索结果（null=未搜索，用本地列表；数组=按相关度排好的结果）
      searching: false,
      _searchTimer: null,
      _searchSeq: 0,
      uploadOpen: false, uploadFiles: [], uploadType: '数学', uploadVis: 'private',
      uploadDL: true, uploadPrice: 0, uploadPreview: false, uploading: false,
      // 多格式导入（P2-22）：单文件解析为 Markdown 草稿
      importOpen: false, importFile: null, importTitle: '', importType: '数学', importing: false, importErr: '',
      upSec: { file: true, meta: true, price: false }, // 上传弹窗分组折叠
      uploadVisOptions: [{ value: 'private', label: '私密（仅自己）' }, { value: 'public', label: '公开（上笔记广场）' }],
      aiVisOptions: [{ value: 'private', label: '私密' }, { value: 'public', label: '公开' }],
      aiOpen: false, aiTopic: '', aiTitle: '', aiType: '数学', aiVis: 'private',
      aiDL: true, aiPrice: 0, aiPreview: false, aiGen: '', aiBusy: false, aiMode: 'draft',
      aiSec: { meta: true, pub: false }, // AI 弹窗分组折叠
      sideCollapsed: false,
      sideOpen: false, // 移动端：侧边栏抽屉开合
      roomIds: new Set(),
      // 右键菜单 + 删除确认（主题风格弹窗）
      ctxMenu: { show: false, x: 0, y: 0, doc: null },
      pipelineBusy: '', // 列表出题/闪卡建任务中，防重复点
      delOpen: false, delTarget: null, deleting: false,
      // 移入文件夹
      moveOpen: false, moveTarget: null, moveFolderId: null, moving: false,
      // 文件夹右键菜单 + 重命名/删除
      folderMenu: { show: false, x: 0, y: 0, folder: null },
      renameOpen: false, renameTarget: null, renameName: '', renaming: false,
      folderDelOpen: false, folderDelTarget: null, deletingFolder: false,
    }
  },
  computed: {
    // 侧栏展开态：只由收起按钮控制；901–1180px 也不再强制收成图标轨 + 悬浮抽屉
    //（2026-11-30：桌面浏览器窗口在这个宽度下也要内联侧栏，不要抽屉和遮罩）。
    sideFull() {
      return !this.sideCollapsed
    },
    // 价格负数提示（私密时价格已禁用，无需提示）
    uploadPriceErr() { return this.uploadVis !== 'private' && this.uploadPrice < 0 },
    aiPriceErr() { return this.aiVis !== 'private' && this.aiPrice < 0 },
    // 价格超上限提示（封顶 99999）
    uploadPriceMaxErr() { return this.uploadVis !== 'private' && this.uploadPrice > 99999 },
    aiPriceMaxErr() { return this.aiVis !== 'private' && this.aiPrice > 99999 },
    // 文件夹树拍平（保留层级深度与树内顺序）
    flatFolders() {
      const out = []
      const walk = (nodes, depth) => {
        for (const n of nodes || []) {
          out.push({ id: n.id, name: n.name, depth, doc_count: n.doc_count || 0 })
          walk(n.children, depth + 1)
        }
      }
      walk(this.folders, 0)
      return out
    },
    // 侧栏导航：全部笔记 + 各文件夹计数 + 未分类（点一下只看该文件夹）
    folderNav() {
      const nav = [{ key: 'all', name: '全部笔记', depth: 0, count: this.myNotes.length }]
      for (const f of this.flatFolders) {
        nav.push({
          key: 'f' + f.id, name: f.name, depth: f.depth,
          count: this.myNotes.filter(n => n.folder_id === f.id).length,
        })
      }
      const rootCount = this.myNotes.filter(n => !n.folder_id).length
      if (rootCount > 0 || !nav.length) nav.push({ key: 'root', name: '未分类', depth: 0, count: rootCount })
      return nav
    },
    // 按左栏筛选后的笔记（最新在前）：全部 / 未分类 / 某文件夹；再按搜索词过滤标题与内容
    filteredNotes() {
      // 搜索中：直接用后端按相关度排好的结果（已按文件夹过滤），不再本地重排/重滤
      if (this.searchResults !== null) return this.searchResults
      const sorted = [...this.myNotes].sort((a, b) =>
        String(b.updated_at || b.created_at || '').localeCompare(String(a.updated_at || a.created_at || '')))
      let list = sorted
      if (this.activeFolder === 'root') list = sorted.filter(n => !n.folder_id)
      else if (this.activeFolder !== 'all') {
        const fid = Number(String(this.activeFolder).slice(1))
        list = sorted.filter(n => n.folder_id === fid)
      }
      const q = this.searchText.trim().toLowerCase()
      if (q) list = list.filter(n => (n.title || '').toLowerCase().includes(q) || (n.content || '').toLowerCase().includes(q))
      return list
    },
    // 筛选后列表的标题
    listTitle() {
      if (this.activeFolder === 'all') return '最近更新'
      if (this.activeFolder === 'root') return '未分类'
      return this.folderName(Number(String(this.activeFolder).slice(1)))
    },
    // 移入文件夹的选项：全部文件夹 + 未分类
    moveOptions() {
      const opts = this.flatFolders.map(f => ({ key: 'f' + f.id, id: f.id, name: f.name, depth: f.depth }))
      opts.push({ key: 'root', id: null, name: '未分类（根目录）', depth: 0 })
      return opts
    },
    // 继续写：未保存的本地草稿 + 最近编辑的 2 篇
    resumeList() {
      const list = []
      if (this.localDraft && (this.localDraft.title || this.localDraft.content)) {
        list.push({
          key: 'local-draft', unsaved: true, docId: null,
          title: this.localDraft.title || '未命名笔记',
          meta: '未保存的草稿 · ' + this.fmtTime(this.localDraft.ts),
        })
      }
      for (const n of this.myNotes.slice(0, 2)) {
        if (list.length >= 2 && !this.localDraft) break
        if (list.length >= 2) break
        list.push({
          key: 'doc-' + n.id, unsaved: false, docId: n.id,
          title: n.title, meta: '上次编辑 · ' + this.fmtTime(n.updated_at),
        })
      }
      return list.slice(0, 2)
    },
    recentNotes() {
      return this.showAllRecent ? this.filteredNotes : this.filteredNotes.slice(0, this.recentLimit)
    },
    // 书架分组：把当前页的笔记按文件夹分架（树内顺序，未分类垫底）；
    // 侧栏已选某文件夹时只有一架；搜索时只剩有结果的架
    noteShelves() {
      const byKey = new Map()
      for (const n of this.recentNotes) {
        const key = n.folder_id || 'root'
        if (!byKey.has(key)) byKey.set(key, [])
        byKey.get(key).push(n)
      }
      const shelves = []
      for (const f of this.flatFolders) {
        if (byKey.has(f.id)) shelves.push({ key: f.id, name: f.name, docs: byKey.get(f.id) })
      }
      if (byKey.has('root')) shelves.push({ key: 'root', name: '未分类', docs: byKey.get('root') })
      return shelves
    },
  },
  methods: {
    // 回前台刷新列表（别处改了笔记回来不用手动刷，定案）
    onVisible() { if (!document.hidden) { this.loadMyNotes(); this.loadFolders() } },
    // 笔记正文首行（去 markdown 符号，截 90 字）
    firstLine(n) {
      const raw = (n.content || '').replace(/\r/g, '')
      for (const line of raw.split('\n')) {
        const t = line.replace(/[#>*`~|\-]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim()
        if (t) return t.length > 90 ? t.slice(0, 90) + '…' : t
      }
      return '（空笔记）'
    },
    // 搜索摘要优先（P2-24：服务端已给带 <mark> 高亮的 excerpt，转义过可直接 v-html）；
    // 非搜索行用正文首行（转义后插）
    previewHtml(n) {
      if (n.excerpt) return n.excerpt
      return escapeHtml(this.firstLine(n))
    },
    // 书房搜索：走后端 /api/search（P2-24），300ms 防抖；清空即回本地列表
    onSearchInput() {
      if (this._searchTimer) { clearTimeout(this._searchTimer); this._searchTimer = null }
      const q = this.searchText.trim()
      if (!q) { this.searchResults = null; this.searching = false; return }
      this.searching = true
      this._searchTimer = setTimeout(() => this.doSearch(), 300)
    },
    async doSearch() {
      const q = this.searchText.trim()
      if (!q) { this.searchResults = null; this.searching = false; return }
      const seq = ++this._searchSeq
      const params = { q, scope: 'mine', limit: 50 }
      if (this.activeFolder === 'root') params.folder_id = 'root'
      else if (this.activeFolder !== 'all') params.folder_id = Number(String(this.activeFolder).slice(1))
      try {
        const res = await api.get('/search', { params })
        if (seq !== this._searchSeq) return // 后来的请求已发出，丢弃过期结果
        this.searchResults = res.data?.results || []
      } catch (e) {
        if (seq !== this._searchSeq) return
        this.searchResults = []
      } finally {
        if (seq === this._searchSeq) this.searching = false
      }
    },
    // 今天显示 HH:MM，否则 YYYY-MM-DD（数字时间戳也支持）
    fmtTime(ts) {
      if (!ts) return ''
      let s = String(ts)
      if (/^\d{10,}$/.test(s)) {
        const d = new Date(Number(s))
        const pad = (x) => String(x).padStart(2, '0')
        s = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())
      }
      const d = new Date()
      const pad = (x) => String(x).padStart(2, '0')
      const today = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
      if (s.slice(0, 10) === today) return '今天 ' + s.slice(11, 16)
      return s.slice(0, 10)
    },
    folderName(fid) {
      if (!fid) return '未分类'
      const f = this.flatFolders.find(x => x.id === fid)
      return f ? f.name : '未分类'
    },
    readLocalDraft() {
      try {
        const raw = localStorage.getItem('zhiyu_draft_new')
        if (!raw) { this.localDraft = null; return }
        const d = JSON.parse(raw)
        this.localDraft = { title: d.title || '', content: d.content || '', ts: d.ts || 0 }
      } catch (e) { this.localDraft = null }
    },
    resumeGo(r) {
      if (r.unsaved || !r.docId) this.$router.push('/zhiyu/edit')
      else this.$router.push('/zhiyu/edit/' + r.docId + '?from=study')
    },
    // 图标轨点击：恢复展开（内联侧栏）
    onRailClick() {
      this.sideCollapsed = false
    },
    // 侧栏内收起按钮：收起为图标轨
    onSideToggle() {
      this.sideCollapsed = true
    },
    // 点击侧栏文件夹：只看该文件夹的笔记（全部 / 未分类 / 某文件夹）
    selectFolder(key) {
      this.activeFolder = key
      this.showAllRecent = false
      this.sideOpen = false // 移动端抽屉：点击后收起
      // 搜索中换文件夹：按新文件夹重搜
      if (this.searchText.trim()) this.doSearch()
    },
    // 文件夹右键菜单：仅真实文件夹可重命名/删除（全部笔记、未分类不行）
    onFolderCtx(e, f) {
      if (!f.key || !String(f.key).startsWith('f')) return
      this.folderMenu = { show: true, x: e.clientX, y: e.clientY, folder: { id: Number(f.key.slice(1)), name: f.name } }
      this.clampMenu('folder')
    },
    closeFolderMenu() { this.folderMenu.show = false },
    askRenameFolder() {
      const f = this.folderMenu.folder
      this.closeFolderMenu()
      if (!f) return
      this.renameTarget = f
      this.renameName = f.name
      this.renameOpen = true
    },
    async confirmRenameFolder() {
      const name = this.renameName.trim()
      if (!name || !this.renameTarget) return
      this.renaming = true
      try {
        await api.patch('/folders/' + this.renameTarget.id, { name })
        this.renameOpen = false
        toast.success('已重命名')
        await this.loadFolders()
      } catch (e) {
        toast.error(e.response?.data?.error || '重命名失败')
      } finally { this.renaming = false }
    },
    askDeleteFolder() {
      const f = this.folderMenu.folder
      this.closeFolderMenu()
      if (!f) return
      this.folderDelTarget = f
      this.folderDelOpen = true
    },
    async confirmDeleteFolder() {
      if (!this.folderDelTarget) return
      this.deletingFolder = true
      try {
        await api.delete('/folders/' + this.folderDelTarget.id)
        this.folderDelOpen = false
        if (this.activeFolder === 'f' + this.folderDelTarget.id) this.activeFolder = 'all'
        toast.success('文件夹已删除')
        await this.loadFolders()
        await this.loadMyNotes()
      } catch (e) {
        toast.error(e.response?.data?.error || '删除失败')
      } finally { this.deletingFolder = false; this.folderDelTarget = null }
    },
    async loadMyNotes() {
      this.loading = true
      try {
        const token = localStorage.getItem('kb_token') || ''
        const resp = await fetch('/api/docs?scope=mine&t=' + Date.now(), { headers: { 'Authorization': 'Bearer ' + token }, cache: 'no-store' })
        const data = await resp.json()
        this.myNotes = data || []
      } catch (e) { /* 忽略 */ }
      this.loading = false
    },
    async loadFolders() {
      try {
        const res = await api.get('/folders')
        this.folders = Array.isArray(res.data) ? res.data : []
      } catch (e) { /* 忽略 */ }
    },
    async createFolder() {
      const name = this.newFolderName.trim()
      if (!name) return
      this.creatingFolder = true
      try {
        await api.post('/folders', { name })
        this.newFolderName = ''
        this.newFolderOpen = false
        await this.loadFolders()
        toast.success('文件夹已创建')
      } catch (e) {
        toast.error(e.response?.data?.error || '创建失败')
      } finally {
        this.creatingFolder = false
      }
    },
    async loadFavorites() {
      this.favLoading = true
      try {
        const r = await api.get('/sentence-favorites')
        const list = Array.isArray(r.data) ? r.data : []
        this.favSentences = list.slice(0, 5)
      } catch (e) { /* 忽略 */ }
      this.favLoading = false
    },
    // ── 句子收藏 ──
    // 把正文拆成句子（按中文句末标点与换行切，去 markdown 符号，太短的碎片不要）
    splitSentences(content) {
      const raw = (content || '').replace(/\r/g, '')
      const out = []
      for (const line of raw.split('\n')) {
        const t = line.replace(/[#>*`~|]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim()
        if (!t) continue
        if (/^[\s\-:—–]+$/.test(t)) continue // 表格分隔行（---|---|---）不是句子
        for (const part of t.split(/(?<=[。！？；…])\s*/)) {
          const s = part.trim()
          if (s.length >= 4 && s.length <= 200) out.push(s)
          if (out.length >= 40) return out
        }
      }
      return out
    },
    async openSentencePicker(n) {
      this.sentenceTarget = n
      this.sentenceOpen = true
      this.sentenceLoading = true
      this.sentenceOptions = []
      try {
        // 取全文（列表只给前 2000 字），句子从完整正文里挑
        const r = await api.get('/docs/' + n.id)
        this.sentenceOptions = this.splitSentences(r.data && r.data.content)
      } catch (e) { /* 忽略 */ }
      this.sentenceLoading = false
    },
    async favSentence(s) {
      if (!this.sentenceTarget) return
      try {
        const r = await api.post('/sentence-favorites', { doc_id: this.sentenceTarget.id, sentence: s })
        toast.success(r.data && r.data.duplicated ? '这句已经收藏过了' : '已收藏')
        this.sentenceOpen = false
        await this.loadFavorites()
      } catch (e) {
        toast.error(e.response?.data?.error || '收藏失败')
      }
    },
    async unfavSentence(s) {
      try {
        await api.delete('/sentence-favorites/' + s.id)
        toast.success('已取消收藏')
        await this.loadFavorites()
      } catch (e) {
        toast.error(e.response?.data?.error || '取消失败')
      }
    },
    // ── 字数与阅读进度（真实数据，不瞎编） ──
    // 字数：按列表返回的真实正文去 markdown 后计非空白字符；正文截到 2000 字，截断的标 2000+
    // 搜索结果行：正文只有摘要，字数用服务端按全文算好的 word_count
    wordCountText(n) {
      if (typeof n.word_count === 'number') return n.word_count + ' 字'
      const raw = (n.content || '').replace(/[#>*`~|\-]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
      if ((n.content || '').length >= 2000) return '2000+ 字'
      return raw.replace(/\s/g, '').length + ' 字'
    },
    progressOf(n) {
      return this.progressMap[n.id] || null
    },
    progressText(n) {
      const p = this.progressOf(n)
      if (!p) return ''
      if (p.finished || (p.pct || 0) >= 98) return '已读完'
      if ((p.pct || 0) > 0) return '已读 ' + p.pct + '%'
      return ''
    },
    async loadProgress() {
      try {
        const r = await api.get('/reading-progress')
        const map = {}
        for (const row of (Array.isArray(r.data) ? r.data : [])) map[row.doc_id] = row
        this.progressMap = map
      } catch (e) { /* 忽略 */ }
    },
    async loadReviewDue() {
      this.reviewLoading = true
      try {
        const r = await api.get('/review/due')
        this.reviewDue = (r.data.list || []).slice(0, 5)
      } catch (e) { /* 忽略 */ }
      this.reviewLoading = false
    },
    openNote(id) { this.$router.push('/zhiyu/notes/' + id + '?from=study') },
    // 阅览室：把书房的笔记放进去（引用），定点学习
    async loadRoom() {
      try {
        const res = await api.get('/reading-list', { params: { t: Date.now() } })
        this.roomIds = new Set((res.data || []).map(d => d.id))
      } catch (e) { /* 忽略 */ }
    },
    async toggleRoom(n) {
      if (this.roomIds.has(n.id)) {
        try { await api.delete('/reading-list/' + n.id) } catch (e) { /* 忽略 */ }
        const s = new Set(this.roomIds); s.delete(n.id); this.roomIds = s
      } else {
        try { await api.post('/reading-list', { doc_id: n.id, source: 'study' }) } catch (e) { /* 忽略 */ }
        const s = new Set(this.roomIds); s.add(n.id); this.roomIds = s
      }
    },
    editNote(id) { this.$router.push('/zhiyu/edit/' + id + '?from=study') },
    newNote() { this.$router.push('/zhiyu/edit') },
    onPickFiles(e) {
      // 累积选择：多次点选追加而不是覆盖（避免先选 md 再选图片时 md 丢失）
      const picked = Array.from(e.target.files || [])
      const names = new Set(this.uploadFiles.map(f => f.name))
      for (const f of picked) if (!names.has(f.name)) { this.uploadFiles.push(f); names.add(f.name) }
      e.target.value = ''
    },
    // 图片文件？
    isImageFile(f) { return /^\.(png|jpe?g|gif|webp)$/i.test((f.name || '').replace(/.*\./, '.')) },
    // md/txt 文件？
    isMdFile(f) { return /\.(md|markdown|txt)$/i.test(f.name || '') },
    // 读取文件文本
    readText(f) { return new Promise((res) => { const r = new FileReader(); r.onload = () => res(String(r.result || '')); r.readAsText(f) }) },
    async doUpload() {
      if (!this.uploadFiles.length) return
      this.uploading = true
      let ok = 0
      let mdContent = null      // 第一篇 md 正文
      let mdTitle = ''
      const imgPromises = []   // 图片上传任务（先传拿 URL）
      const attachFiles = []   // 附件类文件（走老逻辑直接建篇）
      for (const file of this.uploadFiles) {
        if (this.isImageFile(file)) {
          const fd = new FormData()
          fd.append('file', file)
          imgPromises.push(api.post('/upload/image', fd).then(r => r.data.url).catch(() => null))
        } else if (this.isMdFile(file)) {
          if (mdContent === null) {
            mdContent = await this.readText(file)
            mdTitle = file.name.replace(/\.[^.]+$/, '')
          } else {
            attachFiles.push(file) // 多余的 md 视作附件
          }
        } else {
          attachFiles.push(file)
        }
      }
      // 图片上传拿 URL
      const imgUrls = (await Promise.all(imgPromises)).filter(Boolean)
      // 附件：保持老逻辑直接入库（每个一篇）
      for (const file of attachFiles) {
        const fd = new FormData()
        fd.append('file', file)
        fd.append('type', this.uploadType)
        fd.append('title', file.name.replace(/\.[^.]+$/, ''))
        fd.append('visibility', this.uploadVis)
        try { await api.post('/docs', fd); ok++ } catch (e) { /* 忽略 */ }
      }
      // md/图片：组装成一篇草稿，进编辑器确认后再入库
      if (mdContent !== null || imgUrls.length) {
        let body = mdContent !== null ? mdContent.trim() : ''
        for (const u of imgUrls) body += (body ? '\n\n' : '') + `![${u.split('/').pop()}](${u})`
        try {
          sessionStorage.setItem('zhiyu_upload_new', JSON.stringify({
            title: mdTitle || (imgUrls[0] || '').split('/').pop() || '未命名',
            type: this.uploadType,
            visibility: this.uploadVis,
            content: body,
          }))
          this.$router.push('/zhiyu/edit?from=upload')
          return
        } catch (e) { /* sessionStorage 失败则降级：忽略 */ }
      }
      this.uploading = false
      this.uploadOpen = false
      this.uploadFiles = []
      if (ok) { this.loadMyNotes(); this.loadRoom() }
    },
    // ── 多格式导入（P2-22）：单文件解析为 Markdown 草稿 ──
    onPickImportFile(e) {
      const f = (e.target.files || [])[0] || null
      this.importFile = f
      this.importErr = ''
      if (f) this.importTitle = f.name.replace(/\.[^.]+$/, '').slice(0, 100)
      e.target.value = ''
    },
    async doImport() {
      if (!this.importFile || this.importing) return
      this.importing = true
      this.importErr = ''
      try {
        const fd = new FormData()
        fd.append('file', this.importFile)
        fd.append('title', this.importTitle.trim() || this.importFile.name.replace(/\.[^.]+$/, ''))
        fd.append('type', this.importType.trim() || '笔记')
        const res = await api.post('/import', fd, { timeout: 120000 })
        const d = res.data
        this.importOpen = false
        this.importFile = null
        toast.success('已导入「' + (d.title || '') + '」，提取 ' + (d.chars || 0) + ' 字' + (d.truncated ? '（内容过长已截断）' : ''))
        this.loadMyNotes()
        this.$router.push('/zhiyu/edit/' + d.id + '?from=import')
      } catch (e) {
        this.importErr = (e.response && e.response.data && e.response.data.error) || '导入失败，请重试'
      } finally {
        this.importing = false
      }
    },
    async aiGenerate() {
      const topic = this.aiTopic.trim()
      if (!topic) return
      this.aiBusy = true
      this.aiGen = ''
      this.aiMode = 'preview'
      this.aiTitle = this.aiTitle || topic
      try {
        const token = localStorage.getItem('kb_token') || ''
        const resp = await fetch('/api/ai/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
          body: JSON.stringify({ question: `请为「${topic}」写一篇结构清晰的 Markdown 学习笔记：包含标题、概述、重点内容（分点）、公式（LaTeX）与小结。直接输出 Markdown 正文。`, stream: true }),
        })
        if (!resp.ok) { this.aiGen = '生成失败' }
        else {
          const reader = resp.body.getReader()
          const decoder = new TextDecoder('utf-8')
          let buf = ''
          while (true) {
            const { done, value } = await reader.read()
            if (done) break
            buf += decoder.decode(value, { stream: true })
            const parts = buf.split('\n\n')
            buf = parts.pop()
            for (const part of parts) {
              const line = part.split('\n').find(l => l.startsWith('data:'))
              if (!line) continue
              try {
                const obj = JSON.parse(line.slice(5).trim())
                if (obj.delta) this.aiGen += obj.delta
                else if (obj.error) this.aiGen += '\n' + obj.error
              } catch (e) { /* 忽略 */ }
            }
          }
        }
      } catch (e) { this.aiGen = '网络异常：' + e.message }
      this.aiBusy = false
    },
    async aiConfirm() {
      if (!this.aiGen.trim()) return
      this.aiBusy = true
      try {
        const res = await api.post('/docs', {
          type: this.aiType, title: this.aiTitle.trim() || this.aiTopic.trim(),
          content: this.aiGen, visibility: this.aiVis,
          downloadable: this.aiDL ? 1 : 0, price: Number(this.aiPrice) || 0,
          preview_only: this.aiPreview ? 1 : 0,
        })
        this.aiOpen = false
        this.aiGen = ''
        this.aiMode = 'draft'
        this.loadMyNotes()
        this.$router.push('/zhiyu/edit/' + res.data.id + '?from=study')
      } catch (e) { /* 忽略 */ }
      this.aiBusy = false
    },
    // ── 右键菜单：打开 / 编辑 / 移入文件夹 / 删除 ──
    openCtxMenu(e, doc) {
      this.ctxMenu = { show: true, x: e.clientX, y: e.clientY, doc }
      this.clampMenu('note')
    },
    // 右键菜单边缘收敛：靠近视口边缘时收进视口内，不溢出
    clampMenu(which) {
      this.$nextTick(() => {
        const el = which === 'folder' ? this.$refs.folderMenuEl : this.$refs.ctxMenuEl
        if (!el) return
        const menu = which === 'folder' ? this.folderMenu : this.ctxMenu
        const w = el.offsetWidth, h = el.offsetHeight
        menu.x = Math.max(8, Math.min(menu.x, window.innerWidth - w - 8))
        menu.y = Math.max(8, Math.min(menu.y, window.innerHeight - h - 8))
      })
    },
    closeCtxMenu() { this.ctxMenu.show = false; this.folderMenu.show = false },
    closeCtxMenuGlobal(e) {
      if (e.target.closest('.ctx-menu') || e.target.closest('.note-row') || e.target.closest('.book-cell') || e.target.closest('.resume-row')) return
      this.ctxMenu.show = false
      this.folderMenu.show = false
    },
    showListPipeline,
    // 书房列表流水线入口：明确点才建 ai/tasks，产物待确认进任务中心不自动入库
    async ctxPipeline(target) {
      const d = this.ctxMenu.doc
      this.closeCtxMenu()
      if (!d || this.pipelineBusy) return
      if (!localStorage.getItem('kb_token')) { toast.warning('请先登录'); this.$router.push('/login'); return }
      const payload = listPipelinePayload(d, target)
      if (!payload) return
      this.pipelineBusy = d.id + ':' + target
      try {
        const r = await api.post('/ai/tasks', payload)
        const taskId = r.data?.data?.task_id
        if (!taskId) throw new Error('任务没建起来')
        registerAiTask({
          taskId, kind: 'pipeline', target,
          title: aiTaskTitle('pipeline', target, d.title),
          status: r.data.data.status || 'pending',
          params: payload, savedItems: [],
          at: new Date().toLocaleString('zh-CN', { hour12: false }),
        })
        toast.success('已开始，去任务中心看进度')
        this.$router.push('/zhiyu/tasks')
      } catch (e) {
        toast.error(e?.response?.data?.error?.message || e?.response?.data?.error || '没建起来，稍后再试')
      }
      this.pipelineBusy = ''
    },
    ctxEdit() {
      const d = this.ctxMenu.doc
      this.closeCtxMenu()
      if (d) this.editNote(d.id)
    },
    ctxFavSentence() {
      const d = this.ctxMenu.doc
      this.closeCtxMenu()
      if (d) this.openSentencePicker(d)
    },
    ctxToggleRoom() {
      const d = this.ctxMenu.doc
      this.closeCtxMenu()
      if (d) this.toggleRoom(d)
    },
    ctxOpen() {
      const d = this.ctxMenu.doc
      this.closeCtxMenu()
      if (d) this.openNote(d.public_id || d.id)
    },
    openMoveModal(doc) {
      this.closeCtxMenu()
      if (!doc) return
      this.moveTarget = doc
      this.moveFolderId = doc.folder_id || null
      this.moveOpen = true
    },
    async confirmMove() {
      if (!this.moveTarget) return
      this.moving = true
      try {
        await api.post('/docs/' + this.moveTarget.id + '/move', { folder_id: this.moveFolderId })
        // 先立刻改本地状态：笔记当场换架、侧栏计数跟着变，不等重新拉取；
        // 搜索进行中时列表读的是搜索快照，那份也要同步改，否则书架不动
        const moved = this.myNotes.find((n) => n.id === this.moveTarget.id)
        if (moved) moved.folder_id = this.moveFolderId
        if (this.searchResults !== null) {
          const hit = this.searchResults.find((n) => n.id === this.moveTarget.id)
          if (hit) hit.folder_id = this.moveFolderId
        }
        this.moveOpen = false
        toast.success('已移入' + this.folderName(this.moveFolderId))
        await this.loadMyNotes()
        await this.loadFolders()
        // 搜索进行中时结果是移动前的快照，重新搜一次才跟得上这次移动
        if (this.searchResults !== null) this.doSearch()
      } catch (e) {
        toast.error(e.response?.data?.error || '移动失败')
      } finally {
        this.moving = false
        this.moveTarget = null
      }
    },
    askDelete(doc) {
      this.delTarget = doc
      this.delOpen = true
      this.closeCtxMenu()
    },
    async confirmDelete() {
      if (!this.delTarget) return
      this.deleting = true
      try {
        await api.delete('/docs/' + this.delTarget.id)
        this.myNotes = this.myNotes.filter(n => n.id !== this.delTarget.id)
        if (this.searchResults !== null) this.searchResults = this.searchResults.filter(n => n.id !== this.delTarget.id)
        if (this.searchResults !== null) this.doSearch()
        toast.success('已移入回收站，30 天内能恢复')
      } catch (err) {
        toast.error('删除失败：' + ((err.response?.data?.error) || '网络异常'))
      } finally {
        this.deleting = false
        this.delOpen = false
        this.delTarget = null
      }
    },
  },
  mounted() {
    this.loadMyNotes()
    this.loadFolders()
    this.loadRoom()
    this.loadFavorites()
    this.loadProgress()
    this.loadReviewDue()
    this.readLocalDraft()
    // 从「我」页的封面文件夹点进来：?folder=all|root|f<id>，直接选中对应文件夹
    const qf = this.$route && this.$route.query && this.$route.query.folder
    if (qf === 'all' || qf === 'root' || /^f\d+$/.test(String(qf || ''))) {
      this.activeFolder = qf
      this.showAllRecent = false
    }
    document.addEventListener('visibilitychange', this.onVisible)
    this.$nextTick(() => {
      document.addEventListener('click', this.closeCtxMenuGlobal)
      window.addEventListener('blur', this.closeCtxMenu)
    })
  },
  beforeUnmount() {
    document.removeEventListener('visibilitychange', this.onVisible)
    document.removeEventListener('click', this.closeCtxMenuGlobal)
    window.removeEventListener('blur', this.closeCtxMenu)
  },
}
</script>

<style scoped>
.study-page {
  /* 抽屉/侧栏顶：52px 固定顶栏的高度，全文件只写一次（P1-28：原来 60px 与 52px 顶栏漏 8px 缝） */
  --drawer-top: 52px;
  display: grid; grid-template-columns: 260px minmax(0, 1fr); min-height: 100vh; padding-top: var(--page-pad-top); box-sizing: border-box; transition: grid-template-columns .25s ease;
}
.study-page.collapsed { grid-template-columns: 48px minmax(0, 1fr); }
.side-toggle {
  width: 28px; height: 28px; flex-shrink: 0; border-radius: var(--r-sm); cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2);
  display: inline-flex; align-items: center; justify-content: center;
  transition: all .2s;
}
.side-toggle:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.side-toggle svg { width: 16px; height: 16px; }
/* 移动端抽屉遮罩（仅 ≤860px 显示），点击关闭 */
.sb-mask {
  display: none;
  position: fixed; inset: 0; z-index: 115;
  background: rgba(0, 0, 0, .35);
}
.study-side {
  width: 100%; min-width: 0;
  border-right: 1px solid var(--border);
  padding: 20px 18px;
  height: calc(100vh - var(--drawer-top)); overflow-y: auto;
  position: sticky; top: var(--drawer-top);
  display: flex; flex-direction: column;
}
.study-page.collapsed .study-side {
  padding: 0; border-right: none; overflow: hidden;
  display: flex;
}
.sb-rail {
  width: 100%; height: 100%;
  border: none; background: transparent; cursor: pointer;
  display: flex; flex-direction: column; align-items: center;
  justify-content: flex-start;
  padding-top: 18px;
  gap: 14px;
  color: var(--text2);
  transition: background .2s, color .2s;
}
.sb-rail:hover { color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.sb-rail svg { width: 20px; height: 20px; color: var(--brand-1); }
.side-head { display: flex; align-items: center; gap: var(--sp-2); padding: 0 6px 14px; }
.side-count { font-size: var(--fs-sm); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); padding: 2px 10px; border-radius: 999px; margin-right: auto; }
.side-empty { color: var(--text2); font-size: var(--fs-md); padding: 20px var(--sp-2); text-align: center; }
.side-nav { flex: 1; min-height: 0; overflow-y: auto; }
.side-group { margin-bottom: 2px; }
.side-type { display: flex; align-items: center; gap: 7px; padding: var(--sp-2) 10px; border-radius: 10px; cursor: pointer; color: var(--text2); transition: all .15s; }
.side-type:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.side-type.on { color: var(--brand-1); font-weight: 600; background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.side-type .app-ic { width: 15px; height: 15px; flex-shrink: 0; }
.type-name { flex: 1; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.type-num { font-size: var(--fs-xs); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); border-radius: 999px; padding: 0 var(--sp-2); }
/* 文件夹管理按钮（···）：桌面右键的平替，手机上也能重命名/删除 */
.type-menu { margin-left: auto; border: none; background: transparent; color: var(--text2); font-size: var(--fs-lg); line-height: 1; letter-spacing: 1px; padding: var(--sp-1) 6px; border-radius: 6px; cursor: pointer; }
.type-menu:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); }
/* 触摸目标 ≥44px（审计 P1-27）：触屏上文件夹行高提到 44px，··· 按钮点按区垫到 44×44 */
@media (hover: none) and (pointer: coarse) {
  .side-type { padding-top: var(--sp-3); padding-bottom: var(--sp-3); min-height: 44px; box-sizing: border-box; }
  .type-menu { min-width: 44px; min-height: 44px; display: inline-flex; align-items: center; justify-content: center; }
  .book-more { opacity: 1; width: 34px; height: 34px; }
}
/* 左栏新建文件夹 */
.rail-new { margin-top: 14px; }
.rail-new-btn {
  width: 100%; padding: var(--sp-2) var(--sp-3); border-radius: 999px; cursor: pointer;
  border: 1px dashed var(--border); background: transparent; color: var(--text2); font-size: 12.5px;
  transition: all .15s;
}
.rail-new-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.rail-new-row { display: flex; flex-direction: column; gap: var(--sp-2); }
.rail-new-row .modal-input { width: 100%; box-sizing: border-box; }
.rail-new-acts { display: flex; justify-content: flex-end; gap: var(--sp-2); }
.rail-new-acts .modal-btn { padding: 7px var(--sp-4); font-size: 12.5px; }
/* ── 主区 ── */
.study-main { flex: 1; padding: var(--sp-6) 56px 60px; min-width: 0; }
.main-head { margin-bottom: var(--sp-2); padding-bottom: 14px; border-bottom: 1px solid var(--border); }
/* 标题行：☰（仅手机）+ 标题 + 唯一主按钮「+ 新建笔记」 */
.head-row { display: flex; align-items: center; gap: 10px; }
.head-row .main-title { flex: 1 1 auto; min-width: 0; }
.main-title { font-size: var(--title-md); font-weight: 800; color: var(--text1); margin: 0; font-family: var(--font-display); }
/* 标题行下方小字行：篇数统计（小灰字）+ 导入/AI构建/上传（一行小字按钮，不摞墙） */
.head-meta { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-1) 14px; flex-wrap: wrap; margin-top: 6px; }
.main-sub { font-size: var(--fs-sm); color: var(--text2); margin: 0; }
.study-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.study-actions .act-btn { padding: 7px 14px; font-size: 13px; }
.act-btn { padding: 9px 18px; border-radius: 999px; cursor: pointer; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; transition: all .2s; display: inline-flex; align-items: center; gap: 5px; }
.act-btn .app-ic { width: 15px; height: 15px; }
.act-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.act-btn.primary { background: var(--brand-1); border-color: transparent; color: #fff; font-weight: 700; }
.act-btn.primary:hover { filter: brightness(1.08); color: #fff; }
.act-btn .plus { font-size: var(--fs-lg); line-height: 1; font-weight: 400; }

/* ── 工作台分区 ── */
.wb-section { margin-bottom: 30px; }
.section-head { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
/* 书房内搜索：标题/内容 */
.study-search { margin-left: auto; display: flex; align-items: center; gap: 6px; border: 1px solid var(--border); border-radius: 999px; background: var(--btn-bg); padding: 6px var(--sp-3); }
.study-search .app-ic { width: 14px; height: 14px; color: var(--text2); flex-shrink: 0; }
.study-search input { border: none; outline: none; background: transparent; font-size: var(--fs-md); color: var(--text1); width: 130px; }
.study-search input::placeholder { color: var(--text2); }
.section-title { font-size: var(--fs-lg); font-weight: 800; color: var(--text1); margin: 0; font-family: var(--font-display); }
.section-num { font-size: var(--fs-sm); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); padding: 2px 10px; border-radius: 999px; }
.more-link { margin-left: auto; font-size: 12.5px; color: var(--brand-1); text-decoration: none; white-space: nowrap; }
.list-empty { padding: 26px 0; text-align: center; color: var(--text2); font-size: var(--fs-md); line-height: 1.9; }
.empty-act { margin-top: 8px; padding: 8px 18px; border-radius: 999px; border: 1px solid var(--border); background: var(--brand-1); color: #fff; font-size: 13px; cursor: pointer; }
.empty-act.ghost { background: var(--btn-bg); color: var(--text2); }
.empty-hint { font-size: 11.5px; opacity: .8; }

/* 继续写 */
.resume-list { border-top: 1px solid var(--border); }
.resume-row {
  display: flex; align-items: center; gap: var(--sp-3);
  padding: 14px var(--sp-1); cursor: pointer;
  border-bottom: 1px solid var(--border);
}
.resume-row:hover .resume-title { color: var(--brand-1); }
.resume-info { flex: 1; min-width: 0; }
.resume-title { font-size: var(--fs-base); font-weight: 700; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.unsaved-tag {
  font-size: 10.5px; font-weight: 600; color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent);
  padding: 1px 7px; border-radius: 999px; margin-left: var(--sp-2); vertical-align: middle; white-space: nowrap;
}
.resume-meta { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; }
.resume-go { font-size: var(--fs-md); color: var(--brand-1); font-weight: 600; white-space: nowrap; }

/* 书架：文件夹是一架书（架头：线图标 + 夹名 + 本数），笔记是一本本书
   （封面 + 标题，和“我的”页的书壳样式一致）；架与架之间只用细线分隔 */
.shelf-list { border-top: 1px solid var(--border); }
.shelf { padding: 18px 0 10px; border-bottom: 1px solid var(--border); }
.shelf-head { display: flex; align-items: center; gap: var(--sp-2); margin-bottom: 14px; }
.shelf-head .app-ic { width: 17px; height: 17px; color: var(--brand-1); flex-shrink: 0; }
.shelf-name { font-size: var(--fs-base); font-weight: 700; color: var(--text1); font-family: var(--font-display); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.shelf-count { font-size: var(--fs-sm); color: var(--text2); flex-shrink: 0; }
.book-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 18px var(--sp-3);
}
.book-cell { cursor: pointer; text-align: center; min-width: 0; }
.book-cover-wrap { position: relative; display: inline-block; }
.book-cell .book-cover { margin: 0 auto; box-shadow: 0 4px 14px rgba(0, 0, 0, .16); }
.book-cell:active .book-cover { transform: scale(.97); }
.book-title {
  margin: var(--sp-2) 0 0; font-size: 13.5px; font-weight: 700; color: var(--text1);
  font-family: var(--font-display); line-height: 1.4;
  overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
}
.book-cell:hover .book-title { color: var(--brand-1); }
.book-meta { margin: 3px 0 0; font-size: 11.5px; color: var(--text2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
/* 书上的「···」：管理入口（编辑/移入文件夹/加入阅览室/删除）；桌面悬停才显，触屏常显 */
.book-more {
  position: absolute; top: 4px; right: 4px; z-index: 2;
  width: 26px; height: 26px; padding: 0; border-radius: 50%;
  border: none; background: rgba(255, 255, 255, .92); color: var(--text1);
  font-size: var(--fs-base); letter-spacing: 1px; line-height: 1; cursor: pointer;
  display: inline-flex; align-items: center; justify-content: center;
  opacity: 0; transition: opacity .15s;
}
.book-cell:hover .book-more { opacity: 1; }
.book-more:hover { color: var(--brand-1); }
/* 手写标识（P2-25）：铜棕描边小徽章 */
.ink-badge {
  display: inline-flex; align-items: center; gap: 3px;
  font-size: 10.5px; font-weight: 600; color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent);
  padding: 1px 7px; border-radius: 999px; margin-left: var(--sp-2); vertical-align: middle; white-space: nowrap;
}
.ink-badge .app-ic { width: 11px; height: 11px; }
.more-btn {
  display: block; margin: 14px auto 0; padding: var(--sp-2) 20px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: var(--fs-md);
}
.more-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }

/* 底部两栏 */
.wb-bottom { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; }
.wb-bottom .wb-section { margin-bottom: 0; }
.sentence-list, .review-list { border-top: 1px solid var(--border); }
.sentence-row { padding: var(--sp-3) var(--sp-1); cursor: pointer; border-bottom: 1px solid var(--border); }
.sentence-row:hover .sentence-text { color: var(--brand-1); }
.sentence-text { font-size: 13.5px; line-height: 1.7; color: var(--text1); margin: 0 0 var(--sp-1); font-family: var(--font-display); }
.sentence-foot { display: flex; align-items: center; gap: var(--sp-2); }
.sentence-src { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11.5px; color: var(--text2); }
.sentence-unfav {
  border: none; background: transparent; cursor: pointer; flex-shrink: 0;
  display: inline-flex; align-items: center; gap: 3px;
  font-size: 11.5px; color: var(--text2); padding: 2px var(--sp-1); border-radius: 6px;
}
.sentence-unfav:hover { color: var(--brand-1); }
.sentence-unfav .app-ic { width: 12px; height: 12px; color: var(--brand-1); }
/* 收藏句子选择器：点一句即收藏 */
.sentence-pick-list { max-height: 320px; overflow-y: auto; margin: var(--sp-3) 0 var(--sp-1); border-top: 1px solid var(--border); }
.sentence-pick {
  display: block; width: 100%; text-align: left; padding: 11px var(--sp-1); cursor: pointer;
  border: none; border-bottom: 1px solid var(--border); background: transparent;
  font-size: 13.5px; line-height: 1.7; color: var(--text1); font-family: var(--font-display);
}
.sentence-pick:hover { color: var(--brand-1); }
.review-row { display: flex; align-items: center; gap: var(--sp-3); padding: var(--sp-3) var(--sp-1); cursor: pointer; border-bottom: 1px solid var(--border); }
.review-row:hover .review-title { color: var(--brand-1); }
.review-info { flex: 1; min-width: 0; }
.review-title { font-size: 14px; font-weight: 700; color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.review-meta { font-size: 11.5px; color: var(--text2); margin-top: 3px; }
.review-go { font-size: 12.5px; color: var(--brand-1); font-weight: 600; white-space: nowrap; }

/* 弹窗与右键菜单 */
.modal-mask { position: fixed; inset: 0; background: rgba(0,0,0,.45); backdrop-filter: blur(4px); z-index: 200; display: flex; align-items: center; justify-content: center; }
.modal { width: 460px; max-width: 92vw; max-height: 86vh; overflow-y: auto; background: var(--bg-soft); border: 1px solid var(--border); border-radius: 18px; padding: 26px 28px; }
@media (max-width: 560px) {
  .modal { max-width: 86vw; padding: 18px var(--sp-4); border-radius: 14px; }
}
.modal.wide { width: 640px; }
.modal h3 { margin: 0 0 var(--sp-2); font-size: var(--title-sm); color: var(--text1); }
.modal-tip { font-size: 12.5px; color: var(--text2); margin: 0 0 var(--sp-4); line-height: 1.7; }
.file-input { margin-bottom: 10px; }
.file-list { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--sp-3); }
.file-item { font-size: var(--fs-sm); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); border-radius: var(--r-sm); padding: 3px 10px; }
.modal-row { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.modal-row label { font-size: var(--fs-md); color: var(--text2); width: 62px; flex-shrink: 0; }
.modal-row label.ml { width: auto; }
.modal-input { flex: 1; padding: var(--sp-2) var(--sp-3); border-radius: 10px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: 13.5px; }
.modal-input.w60 { width: 70px; flex: none; }
.modal-input:disabled { opacity: .5; cursor: not-allowed; }
.input-err { border-color: var(--danger, #e5484d) !important; }
.price-err { font-size: var(--fs-sm); color: var(--danger, #e5484d); font-weight: 600; flex-shrink: 0; }
.vis-select { flex: 1; min-width: 0; }
html[data-theme="black"] .vis-select {
  background: #232b3d;
  border-color: rgba(255, 255, 255, .14);
  color: #e8ecf8;
  color-scheme: dark;
}
.hint { font-size: 11.5px; color: var(--text2); }
.modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 18px; }
.modal-btn { padding: 9px 22px; border-radius: 999px; cursor: pointer; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; }
.modal-btn.primary { color: #fff; border-color: transparent; background: var(--brand-1); }
.modal-btn.primary:hover { filter: brightness(1.08); }
.modal-btn.primary:disabled { opacity: .5; cursor: not-allowed; }
.modal-btn.ghost:hover { color: var(--brand-1); }
.modal-btn.danger { color: #fff; border-color: transparent; background: var(--danger, #e45); }
.modal-btn.danger:hover { filter: brightness(1.08); }
.modal-btn.danger:disabled { opacity: .5; cursor: not-allowed; }
/* 弹窗内分組折叠（上传 / AI）：标题行点一下展开收起，默认只开常用组 */
.sec-group { border-top: 1px solid var(--border); margin-bottom: var(--sp-1); }
.sec-group:first-of-type { border-top: none; }
.sec-head {
  display: flex; align-items: center; gap: var(--sp-2); width: 100%;
  padding: var(--sp-3) 2px; border: none; background: transparent; cursor: pointer;
  font-size: 13.5px; font-weight: 700; color: var(--text1); text-align: left;
}
.sec-chev {
  width: 7px; height: 7px; flex-shrink: 0;
  border-right: 1.8px solid var(--text2); border-bottom: 1.8px solid var(--text2);
  transform: rotate(-45deg); transition: transform .2s;
}
.sec-chev.open { transform: rotate(45deg); }
.sec-body { padding-bottom: 6px; }
.sec-body .modal-row:last-child { margin-bottom: 6px; }
.modal-card {
  width: 380px; max-width: 92vw; background: var(--bg-soft, #fff);
  border: 1px solid var(--border); border-radius: var(--r-lg); padding: 22px var(--sp-6);
  box-shadow: var(--shadow-1); color: var(--text1);
}
.modal-card.wide { width: 520px; }
.modal-title { font-size: var(--fs-lg); font-weight: 700; margin-bottom: 10px; display: flex; align-items: center; gap: 6px; }
.modal-title .app-ic, .modal h3 .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.modal h3 { display: flex; align-items: center; gap: 6px; }
.modal-desc { font-size: 13.5px; line-height: 1.8; color: var(--text2); margin: 0 0 var(--sp-1); }
.move-list { max-height: 300px; overflow-y: auto; margin: var(--sp-3) 0 var(--sp-1); border-top: 1px solid var(--border); }
.move-opt {
  display: flex; align-items: center; gap: var(--sp-2); width: 100%; text-align: left;
  padding: 10px 14px; border: none; border-bottom: 1px solid var(--border);
  background: transparent; font-size: 13.5px; color: var(--text1); cursor: pointer;
}
.move-opt .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.move-opt:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.move-opt.on { color: var(--brand-1); font-weight: 700; background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.ctx-menu {
  position: fixed; z-index: 300; min-width: 150px;
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: var(--r-md); padding: 6px; box-shadow: var(--shadow-1);
}
.ctx-item {
  display: flex; align-items: center; gap: var(--sp-2); width: 100%; text-align: left; padding: var(--sp-2) var(--sp-3);
  border: none; background: transparent; border-radius: var(--r-sm);
  font-size: 13.5px; color: var(--text1); cursor: pointer;
}
.ctx-item .app-ic { width: 14px; height: 14px; }
.ctx-item:hover { background: var(--btn-bg); }
.ctx-item.danger { color: var(--danger, #e45); }
.ctx-item.danger:hover { background: color-mix(in srgb, var(--danger, #e45) 12%, transparent); }
.ai-preview { border: 1px solid var(--border); border-radius: var(--r-md); padding: 14px; max-height: 300px; overflow-y: auto; background: var(--btn-bg); }
.ai-gen { margin: 0; white-space: pre-wrap; font-size: 12.5px; line-height: 1.7; color: var(--text1); font-family: inherit; }
/* 移动端文件夹抽屉开关：收在标题行里（仅 ≤860px 显示），不悬浮、不固定 */
.sb-open {
  display: none;
  flex-shrink: 0;
  width: 36px; height: 36px; border-radius: 10px;
  align-items: center; justify-content: center;
  border: none; background: transparent;
  color: var(--text1); font-size: 18px; cursor: pointer; padding: 0;
}
.sb-open:hover { color: var(--brand-1); }
.sb-open:active { transform: scale(.92); }
/* 抽屉内关闭按钮：标题行里的 ☰ 打开抽屉后会被遮罩盖住，抽屉里要留一个 ✕（仅手机） */
.side-close { display: none; }

@media (max-width: 860px) {
  /* 全局顶栏已撤：页面顶边只留 16px（之前 64px 是给 52px 顶栏留的）；
     抽屉也顶到安全区，不再从 52px 处开始 */
  .study-page { grid-template-columns: 1fr; padding-top: var(--sp-4); --drawer-top: var(--sat); }
  .study-page.collapsed { grid-template-columns: 1fr; }
  /* 侧边栏变抽屉：默认滑出屏幕外，点 ☰ 打开；毛玻璃半透明 */
  .study-side {
    position: fixed; left: 0; top: var(--drawer-top); bottom: 0; z-index: 120;
    width: 260px; max-width: 82vw;
    transform: translateX(-100%);
    transition: transform .25s ease;
    border-right: 1px solid var(--border);
    background: color-mix(in srgb, var(--bg-soft) 82%, transparent);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
    overflow-y: auto;
  }
  .study-page.side-open .study-side { transform: translateX(0); }
  .side-toggle, .sb-rail { display: none; }
  .sb-mask { display: block; }
  /* ☰ 收在标题行里，不再悬浮 */
  .sb-open { display: inline-flex; }
  /* 抽屉打开时：标题行里的 ☰/✕ 藏起来，别透过毛玻璃抽屉露出来（抽屉里已有自己的 ✕） */
  .study-page.side-open .sb-open { visibility: hidden; }
  /* 抽屉内关闭按钮：标题行里的 ☰ 被遮罩盖住时用它关 */
  .side-close {
    display: inline-flex; flex-shrink: 0;
    width: 32px; height: 32px; border-radius: var(--r-sm);
    align-items: center; justify-content: center;
    border: none; background: transparent;
    color: var(--text2); font-size: var(--fs-base); cursor: pointer; padding: 0;
  }
  .side-close:hover { color: var(--brand-1); }
  .study-main { padding: 20px var(--sp-4) 60px; }
  .wb-bottom { grid-template-columns: 1fr; gap: 0; }
  .wb-bottom .wb-section { margin-bottom: 30px; }
  /* 手机上书格更密：3 本一行 */
  .book-grid { grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 14px 10px; }
  .folder-items { padding-left: var(--sp-3); }
}
</style>

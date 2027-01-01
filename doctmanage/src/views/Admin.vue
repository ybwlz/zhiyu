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
          <span class="side-count">{{ $t('{n} 篇', { n: myNotes.length }) }}</span>
          <button class="side-toggle" :data-tip="$t('收起左侧栏')" :aria-label="$t('收起左侧栏')" @click="onSideToggle">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><line x1="10.2" y1="4" x2="10.2" y2="20"/></svg>
          </button>
          <!-- 移动端抽屉内关闭按钮（仅 ≤860px 显示）：标题行里的 ☰ 打开抽屉后会被遮罩盖住，抽屉里要留一个 ✕ -->
          <button class="side-close" type="button" :aria-label="$t('关闭书房')" @click="sideOpen = false">✕</button>
        </div>
        <div class="side-nav">
          <div v-if="loading && !notesLoaded" class="side-empty">{{ $t('加载中…') }}</div>
          <div v-else-if="foldersError && !flatFolders.length" class="side-empty">{{ $t('文件夹没加载出来') }}<br /><button class="empty-act ghost" type="button" @click="loadFolders">{{ $t('重试') }}</button></div>
          <div v-else-if="!flatFolders.length" class="side-empty">{{ $t('还没有文件夹') }}</div>
          <div v-for="f in folderNav" :key="f.key" class="side-group">
            <div class="side-type"
              :class="{ on: activeFolder === f.key, dragging: dragFolderId === f.id, 'drop-before': dragOverKey === f.key && !dragAfter, 'drop-after': dragOverKey === f.key && dragAfter }"
              :style="{ paddingLeft: (10 + f.depth * 14) + 'px' }"
              :draggable="!!f.id && !folderOrderSaving"
              :title="f.id ? $t('拖动可调整同层顺序') : ''"
              tabindex="0" role="button" :aria-label="$t('只看「{name}」，{n} 篇', { name: (f.key === 'all' || f.key === 'root') ? $t(f.name) : f.name, n: f.count })" :aria-current="activeFolder === f.key ? 'true' : undefined"
              @click="selectFolder(f.key)" @keydown.enter.prevent.self="selectFolder(f.key)" @keydown.space.prevent.self="selectFolder(f.key)" @contextmenu.prevent="onFolderCtx($event, f)"
              @dragstart="onFolderDragStart($event, f)" @dragover="onFolderDragOver($event, f)"
              @dragleave="onFolderDragLeave(f)" @drop.prevent="onFolderDrop($event, f)"
              @dragend="onFolderDragEnd">
              <AppIcon name="folder" />
              <span class="type-name">{{ (f.key === 'all' || f.key === 'root') ? $t(f.name) : f.name }}</span>
              <span class="type-num">{{ notesError && !myNotes.length ? '—' : f.count }}</span>
              <button v-if="f.key !== 'all' && f.key !== 'root'" class="type-menu" type="button" :title="$t('管理文件夹')" :aria-label="$t('管理文件夹「{name}」', { name: f.name })" @click.stop="onFolderCtx($event, f)">···</button>
            </div>
          </div>
          <div v-if="flatFolders.length > 1" class="side-hint">{{ $t('拖动可调顺序，手机点 ··· 上移/下移') }}</div>
          <div class="rail-new">
            <button v-if="!newFolderOpen" class="rail-new-btn" type="button" @click="openNewFolder">+ {{ $t('新建文件夹') }}</button>
            <div v-else class="rail-new-row">
              <input ref="newFolderInput" v-model="newFolderName" class="modal-input" maxlength="100" :aria-label="$t('文件夹名称')" :placeholder="$t('文件夹名称')" @keyup.enter="createFolder" />
              <p v-if="newFolderError" class="folder-err" role="alert">{{ newFolderError }}</p>
              <div class="rail-new-acts">
                <button class="modal-btn ghost" type="button" :disabled="creatingFolder" @click="newFolderOpen = false; newFolderName = ''; newFolderError = ''">{{ $t('取消') }}</button>
                <button class="modal-btn primary" type="button" :disabled="!newFolderName.trim() || creatingFolder" @click="createFolder">{{ creatingFolder ? $t('创建中…') : $t('创建') }}</button>
              </div>
            </div>
            <!-- 重命名文件夹：左栏页内表单（填东西不用弹窗），失败留在这里重试 -->
            <div v-if="renameOpen" class="rail-new-row folder-rename">
              <div class="folder-form-title">{{ $t('重命名「{name}」', { name: renameTarget?.name }) }}</div>
              <input ref="renameInput" v-model="renameName" class="modal-input" maxlength="100" :aria-label="$t('文件夹新名称')" :placeholder="$t('文件夹名称')" @keyup.enter="confirmRenameFolder" />
              <p v-if="renameError" class="folder-err" role="alert">{{ renameError }}</p>
              <div class="rail-new-acts">
                <button class="modal-btn ghost" type="button" :disabled="renaming" @click="renameOpen = false; renameError = ''">{{ $t('取消') }}</button>
                <button class="modal-btn primary" type="button" :disabled="!renameName.trim() || renameName.trim() === renameTarget?.name || renaming" @click="confirmRenameFolder">{{ renaming ? $t('保存中…') : $t('保存') }}</button>
              </div>
            </div>
          </div>
        </div>
      </template>
      <button v-else class="sb-rail" :data-tip="$t('展开书房')" :aria-label="$t('展开书房')" data-tip-align="left" @click="onRailClick">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><line x1="10.2" y1="4" x2="10.2" y2="20"/></svg>
      </button>
    </aside>

    <!-- 右侧主区：工作台 -->
    <div class="study-main">
      <div class="main-head">
        <div class="head-row">
          <!-- 移动端：打开文件夹抽屉（仅 ≤860px 显示，收在标题行里，不悬浮） -->
          <button class="sb-open" :data-tip="sideOpen ? $t('关闭书房') : $t('打开书房')" :aria-label="sideOpen ? $t('关闭书房') : $t('打开书房')" @click="sideOpen = !sideOpen">{{ sideOpen ? '✕' : '☰' }}</button>
          <h1 class="main-title">{{ $t('我的书房') }}</h1>
          <button class="act-btn primary" @click="newNote"><span class="plus">+</span> {{ $t('新建笔记') }}</button>
        </div>
        <div class="head-meta">
          <span class="main-sub">{{ notesError && !myNotes.length ? $t('笔记没加载出来') : $t('共 {n} 篇 · {m} 个文件夹', { n: myNotes.length, m: flatFolders.length }) }}</span>
          <div class="study-actions">
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/admin/import?mode=import')"><AppIcon name="doc" /> {{ $t('导入成笔记') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/admin/import?mode=upload')"><AppIcon name="upload" /> {{ $t('上传原文件') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/admin/import?mode=ai')"><AppIcon name="bot" /> {{ $t('AI 构建') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/admin/batch')"><AppIcon name="folder" /> {{ $t('批量整理') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/tasks')"><AppIcon name="download" /> {{ $t('导出笔记') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/tags')">{{ $t('标签管理') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/drafts')"><AppIcon name="pen" /> {{ $t('草稿箱') }}</button>
            <button class="act-btn" type="button" @click="$router.push('/zhiyu/recycle-bin')"><AppIcon name="trash" /> {{ $t('回收站') }}</button>
          </div>
        </div>
      </div>

      <!-- 移入文件夹：主区页内面板（不用弹窗），失败留在这里重试 -->
      <section v-if="moveOpen" class="wb-section move-panel" :aria-label="$t('移入文件夹')">
        <div class="section-head"><h2 class="section-title">{{ $t('移入文件夹') }}</h2>
          <span class="section-num">{{ $t('《{title}》现在在「{folder}」', { title: moveTarget?.title || $t('未命名'), folder: folderName(moveTarget?.folder_id) }) }}</span></div>
        <div class="move-list move-list-page">
          <button v-for="f in moveOptions" :key="f.key" type="button"
            class="move-opt" :class="{ on: moveFolderId === f.id }"
            :style="{ paddingLeft: (14 + (f.depth || 0) * 14) + 'px' }"
            :aria-pressed="moveFolderId === f.id" @click="moveFolderId = f.id; moveError = ''"
          ><AppIcon name="folder" /> {{ f.id === null ? $t(f.name) : f.name }}<span v-if="f.id === moveCurrentId" class="move-cur">{{ $t('当前') }}</span></button>
        </div>
        <p v-if="moveError" class="folder-err" role="alert">{{ moveError }}</p>
        <div class="rail-new-acts move-acts">
          <button class="modal-btn ghost" type="button" :disabled="moving" @click="moveOpen = false; moveError = ''">{{ $t('取消') }}</button>
          <button class="modal-btn primary" type="button" :disabled="moving || moveFolderId === moveCurrentId" @click="confirmMove">{{ moving ? $t('移动中…') : (moveFolderId === moveCurrentId ? $t('已经在这个文件夹') : $t('确认移动')) }}</button>
        </div>
      </section>

      <!-- 继续写：未保存的本地草稿 + 最近编辑的 2 篇 -->
      <section v-if="resumeList.length && !searchText.trim()" class="wb-section">
        <div class="section-head"><h2 class="section-title">{{ $t('继续写') }}</h2></div>
        <div class="resume-list">
          <div v-for="r in resumeList" :key="r.key" class="resume-row" tabindex="0" role="button" @click="resumeGo(r)" @keydown.enter.prevent="resumeGo(r)" @keydown.space.prevent="resumeGo(r)">
            <div class="resume-info">
              <div class="resume-title">{{ r.title || $t('未命名笔记') }}<span v-if="r.unsaved" class="unsaved-tag">{{ $t('未保存') }}</span></div>
              <div class="resume-meta">{{ r.meta }}</div>
            </div>
            <span class="resume-go">{{ $t('继续写 →') }}</span>
          </div>
        </div>
      </section>

      <!-- 笔记列表：按左栏文件夹筛选（全部 / 未分类 / 某文件夹），最新在前 -->
      <section class="wb-section">
        <div class="section-head">
          <h2 class="section-title">{{ listTitle }}</h2>
          <span class="section-num">{{ notesError && !myNotes.length && searchResults === null ? $t('没加载出来') : (searchResults !== null ? $t('共 {n} 篇', { n: searchTotal }) : $t('{n} 篇', { n: filteredNotes.length })) }}</span>
          <select v-if="searchResults === null" v-model="sortMode" class="sort-select" :aria-label="$t('笔记排序')">
            <option value="recent">{{ $t('最近更新') }}</option>
            <option value="oldest">{{ $t('最早更新') }}</option>
            <option value="title">{{ $t('按标题') }}</option>
          </select>
          <label class="study-search"><AppIcon name="search" /><input v-model="searchText" type="search" :aria-label="$t('搜索笔记')" :placeholder="$t('搜标题或内容…')" @input="onSearchInput" /></label>
        </div>
        <div v-if="notesError && myNotes.length && searchResults === null" class="list-empty" style="padding:10px 0">{{ notesError }}<br /><button class="empty-act ghost" type="button" @click="loadMyNotes">{{ $t('重试') }}</button></div>
        <div v-if="loading && !notesLoaded" class="list-empty">{{ $t('加载中…') }}</div>
        <div v-else-if="notesError && !myNotes.length && searchResults === null" class="list-empty">{{ notesError }}<br /><button class="empty-act" type="button" @click="loadMyNotes">{{ $t('重试') }}</button></div>
        <div v-else-if="searching && searchText.trim() && !filteredNotes.length" class="list-empty">{{ $t('正在搜索「{q}」…', { q: searchText.trim() }) }}</div>
        <div v-if="searching && searchText.trim() && filteredNotes.length" class="list-empty" style="padding:6px 0">{{ $t('正在搜索「{q}」，下面还是上一次的结果…', { q: searchText.trim() }) }}</div>
        <div v-if="searching && searchText.trim() && filteredNotes.length" class="list-empty" style="padding:6px 0">{{ $t('正在搜索「{q}」，下面还是上一次的结果…', { q: searchText.trim() }) }}</div>
        <div v-else-if="searchError && searchText.trim()" class="list-empty">{{ searchError }}<br /><button class="empty-act" type="button" @click="doSearch">{{ $t('重试') }}</button> <button class="empty-act ghost" type="button" @click="searchText = ''; onSearchInput()">{{ $t('清空搜索') }}</button></div>
        <div v-else-if="!filteredNotes.length && searchText.trim()" class="list-empty">{{ $t('没有找到「{q}」相关的笔记', { q: searchText.trim() }) }}<br /><button class="empty-act" type="button" @click="searchText = ''; onSearchInput()">{{ $t('清空搜索') }}</button></div>
        <div v-else-if="!filteredNotes.length && activeFolder === 'all'" class="list-empty">{{ $t('还没有笔记，写下第一篇吧') }}<br /><button class="empty-act" type="button" @click="newNote">{{ $t('新建笔记') }}</button> <button class="empty-act ghost" type="button" @click="$router.push('/zhiyu/admin/import?mode=import')">{{ $t('导入成笔记') }}</button></div>
        <div v-else-if="!filteredNotes.length" class="list-empty">{{ $t('这个文件夹还是空的') }}<br /><button class="empty-act" type="button" @click="newNote">{{ $t('新建笔记') }}</button></div>
        <div v-else class="shelf-list">
          <div v-for="shelf in noteShelves" :key="shelf.key" class="shelf">
            <div class="shelf-head">
              <AppIcon name="folder" />
              <span class="shelf-name">{{ shelf.key === 'root' ? $t(shelf.name) : shelf.name }}</span>
              <span class="shelf-count">{{ searchResults !== null && searchHasMore ? $t('已显示 {n} 本', { n: shelf.docs.length }) : $t('{n} 本', { n: shelf.shelfTotal }) }}</span>
            </div>
            <div class="book-grid">
              <div v-for="n in shelf.docs" :key="n.id" class="book-cell" tabindex="0" role="button" :aria-label="$t('打开《{title}》', { title: n.title || $t('无标题') })" @click="openNote(n.public_id || n.id)" @keydown.enter.prevent.self="openNote(n.public_id || n.id)" @keydown.space.prevent.self="openNote(n.public_id || n.id)" @contextmenu.prevent="openCtxMenu($event, n)">
                <div class="book-cover-wrap">
                  <BookCover :doc="n" size="lg" />
                  <button class="book-more" type="button" :aria-label="$t('更多操作')" :title="$t('更多操作：出题 / 生成闪卡 / 移入文件夹 / 删除')" @click.stop="openCtxMenu($event, n)">···</button>
                </div>
                <p class="book-title">{{ n.title }}<span v-if="n.ink_pages" class="ink-badge"><AppIcon name="pen" /> {{ $t('手写') }}</span></p>
                <p class="book-meta">{{ n.type || $t('笔记') }} · {{ fmtTime(n.updated_at) }}</p>
              </div>
            </div>
          </div>
        </div>
        <button v-if="searchResults === null && filteredNotes.length > recentLimit" class="more-btn" type="button" @click="showAllRecent = !showAllRecent">{{ showAllRecent ? $t('收起') : $t('查看全部 {n} 篇', { n: filteredNotes.length }) }}</button>
        <div v-if="searchResults !== null && searchMoreError" class="list-empty">{{ searchMoreError }} <button class="empty-act" type="button" @click="loadMoreSearch">{{ $t('重试') }}</button></div>
        <button v-else-if="searchResults !== null && searchHasMore" class="more-btn" type="button" :disabled="searchMoreLoading" @click="loadMoreSearch">{{ searchMoreLoading ? $t('正在加载…') : $t('加载更多（共 {total} 篇，已显示 {shown} 篇）', { total: searchTotal, shown: searchResults.length }) }}</button>
      </section>

      <!-- 底部：收藏的句子 / 待复习 -->
      <div v-if="!searchText.trim()" class="wb-bottom">
        <section class="wb-section half">
          <div class="section-head">
            <h2 class="section-title">{{ $t('收藏的句子') }}</h2>
            <router-link class="more-link" to="/zhiyu/user/favorites">{{ $t('全部收藏 →') }}</router-link>
          </div>
          <div v-if="favLoading && !favSentences.length" class="list-empty">{{ $t('加载中…') }}</div>
          <div v-else-if="favError && !favSentences.length" class="list-empty">{{ favError }}<br /><button class="empty-act ghost" type="button" @click="loadFavorites">{{ $t('重试') }}</button></div>
          <div v-else-if="!favSentences.length" class="list-empty">{{ $t('还没有收藏的句子') }}<br /><span class="empty-hint">{{ $t('在笔记行点「收藏句子」，挑一句收进来') }}</span></div>
          <div v-else class="sentence-list">
            <div v-for="s in favSentences" :key="s.id" class="sentence-row" tabindex="0" role="button" @click="openNote(s.public_id || s.doc_id)" @keydown.enter.prevent.self="openNote(s.public_id || s.doc_id)" @keydown.space.prevent.self="openNote(s.public_id || s.doc_id)">
              <p class="sentence-text">“{{ s.sentence }}”</p>
              <div class="sentence-foot">
                <span class="sentence-src">—— 《{{ s.title }}》</span>
                <button class="sentence-unfav" type="button" :title="$t('取消收藏')" @click.stop="unfavSentence(s)"><AppIcon name="star" filled /> {{ $t('取消收藏') }}</button>
              </div>
            </div>
          </div>
        </section>
        <section class="wb-section half">
          <div class="section-head">
            <h2 class="section-title">{{ $t('待复习') }}</h2>
            <router-link class="more-link" to="/zhiyu/review">{{ $t('去复习 →') }}</router-link>
          </div>
          <div v-if="reviewLoading && !reviewDue.length" class="list-empty">{{ $t('加载中…') }}</div>
          <div v-else-if="reviewError && !reviewDue.length" class="list-empty">{{ reviewError }}<br /><button class="empty-act ghost" type="button" @click="loadReviewDue">{{ $t('重试') }}</button></div>
          <div v-else-if="!reviewDue.length" class="list-empty">{{ $t('今日没有到期的复习') }}</div>
          <div v-else class="review-list">
            <div v-for="r in reviewDue" :key="r.doc_id" class="review-row" tabindex="0" role="button" @click="openNote(r.public_id || r.doc_id)" @keydown.enter.prevent="openNote(r.public_id || r.doc_id)" @keydown.space.prevent="openNote(r.public_id || r.doc_id)">
              <div class="review-info">
                <div class="review-title">{{ r.title }}</div>
                <div class="review-meta">{{ $t('间隔 {d} 天 · 第 {n} 次', { d: r.interval_days, n: (r.reps || 0) + 1 }) }}</div>
              </div>
              <span class="review-go">{{ $t('复习 →') }}</span>
            </div>
          </div>
        </section>
      </div>
    </div>

    <!-- 右键菜单：打开 / 编辑 / 收藏句子 / 移入文件夹 / 加入阅览室 / 删除 -->
    <div v-if="ctxMenu.show" ref="ctxMenuEl" class="ctx-menu" role="menu" :aria-label="$t('笔记操作：{title}', { title: ctxMenu.doc?.title || '' })" v-trap.menu="closeCtxMenu" :style="{ left: ctxMenu.x + 'px', top: ctxMenu.y + 'px' }">
      <button class="ctx-item" @click="ctxOpen"><AppIcon name="doc" /> {{ $t('打开') }}</button>
      <button class="ctx-item" @click="ctxEdit"><AppIcon name="pen" /> {{ $t('编辑') }}</button>
      <button class="ctx-item" @click="ctxFavSentence"><AppIcon name="star" /> {{ $t('收藏句子') }}</button>
      <button class="ctx-item" @click="openMoveModal(ctxMenu.doc)"><AppIcon name="folder" /> {{ $t('移入文件夹') }}</button>
      <button v-if="showListPipeline(ctxMenu.doc, null, true)" class="ctx-item" :disabled="!!pipelineBusy" @click="ctxPipeline('questions')"><AppIcon name="bot" /> {{ $t('出题到任务中心') }}</button>
      <button v-if="showListPipeline(ctxMenu.doc, null, true)" class="ctx-item" :disabled="!!pipelineBusy" @click="ctxPipeline('flashcards')"><AppIcon name="bot" /> {{ $t('生成闪卡') }}</button>
      <button class="ctx-item" @click="ctxToggleRoom"><AppIcon name="book-open" /> {{ ctxMenu.doc && roomIds.has(ctxMenu.doc.id) ? $t('移出阅览室') : $t('加入阅览室') }}</button>
      <button class="ctx-item danger" @click="askDelete(ctxMenu.doc)"><AppIcon name="trash" /> {{ $t('删除') }}</button>
    </div>

    <!-- 文件夹右键菜单：上移/下移（触屏拖不了的兜底）/ 重命名 / 删除 -->
    <div v-if="folderMenu.show" ref="folderMenuEl" class="ctx-menu" role="menu" :aria-label="$t('文件夹操作')" v-trap.menu="closeCtxMenu" :style="{ left: folderMenu.x + 'px', top: folderMenu.y + 'px' }">
      <button class="ctx-item" :disabled="folderOrderSaving" @click="moveFolderBy(1)"><AppIcon name="folder" /> {{ $t('上移一位') }}</button>
      <button class="ctx-item" :disabled="folderOrderSaving" @click="moveFolderBy(-1)"><AppIcon name="folder" /> {{ $t('下移一位') }}</button>
      <button class="ctx-item" @click="askRenameFolder"><AppIcon name="pen" /> {{ $t('重命名') }}</button>
      <button class="ctx-item danger" @click="askDeleteFolder"><AppIcon name="trash" /> {{ $t('删除') }}</button>
    </div>

    <!-- 删除文件夹确认（仅空文件夹可删） -->
    <div v-if="folderDelOpen" class="modal-mask" @click.self="folderDelOpen = false">
      <div class="modal-card" role="dialog" aria-modal="true" :aria-label="$t('删除文件夹')" v-trap="() => folderDelOpen = false">
        <div class="modal-title"><AppIcon name="trash" /> {{ $t('删除文件夹') }}</div>
        <p class="modal-desc">{{ $t('确定删除「{name}」吗？里面还有笔记或子文件夹时不能删，请先移出；回收站里的笔记不挡删除，恢复后会回到「未分类」。', { name: folderDelTarget?.name }) }}</p>
        <p v-if="folderDelError" class="folder-err" role="alert">{{ folderDelError }}</p>
        <div class="modal-actions">
          <button class="modal-btn ghost" :disabled="deletingFolder" @click="folderDelOpen = false; folderDelError = ''">{{ $t('取消') }}</button>
          <button class="modal-btn danger" :disabled="deletingFolder" @click="confirmDeleteFolder">{{ deletingFolder ? $t('删除中…') : $t('确认删除') }}</button>
        </div>
      </div>
    </div>

    <!-- 删除确认（主题风格弹窗） -->
    <div v-if="delOpen" class="modal-mask" @click.self="delOpen = false">
      <div class="modal-card" role="dialog" aria-modal="true" :aria-label="$t('删除笔记')" v-trap="() => delOpen = false">
        <div class="modal-title"><AppIcon name="trash" /> {{ $t('删除笔记') }}</div>
        <p class="modal-desc">{{ $t('确定删除《{title}》吗？会先移入回收站保留 30 天，期间能恢复；彻底删除在回收站里做。', { title: delTarget?.title }) }}</p>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="delOpen = false">{{ $t('取消') }}</button>
          <button class="modal-btn danger" :disabled="deleting" @click="confirmDelete">{{ deleting ? $t('删除中…') : $t('移入回收站') }}</button>
        </div>
      </div>
    </div>

    <!-- 收藏句子：从这篇笔记里挑一句收进书房 -->
    <div v-if="sentenceOpen" class="modal-mask" @click.self="sentenceOpen = false">
      <div class="modal-card wide" role="dialog" aria-modal="true" :aria-label="$t('收藏句子')" v-trap="() => sentenceOpen = false">
        <div class="modal-title"><AppIcon name="star" /> {{ $t('收藏句子') }}</div>
        <p class="modal-desc">《{{ sentenceTarget?.title }}》</p>
        <div v-if="sentenceLoading" class="list-empty">{{ $t('加载中…') }}</div>
        <div v-else-if="sentenceError" class="list-empty">{{ sentenceError }}<br /><button class="empty-act ghost" type="button" @click="openSentencePicker(sentenceTarget)">{{ $t('重试') }}</button></div>
        <div v-else-if="!sentenceOptions.length" class="list-empty">{{ $t('这篇笔记没有可收藏的句子') }}</div>
        <div v-else class="sentence-pick-list">
          <button v-for="(s, i) in sentenceOptions" :key="i" type="button" class="sentence-pick" @click="favSentence(s)">“{{ s }}”</button>
        </div>
        <div class="modal-actions">
          <button class="modal-btn ghost" @click="sentenceOpen = false">{{ $t('关闭') }}</button>
        </div>
      </div>
    </div>

  </div>
</template>

<script>
import api from '@/utils/api.js'
import { mergeNotePage } from '@/utils/searchPaging.js'
import { toast } from '@/utils/toast.js'
import { escapeHtml } from '@/utils/mdText.js'
import BookCover from '@/components/BookCover.vue'
import AppIcon from '@/design/AppIcon.vue'
import { aiTaskTitle, registerAiTask, showListPipeline, listPipelinePayload } from '@/utils/webPipeline.js'
import { t } from '@/i18n/index.js'
import { humanError } from '@/utils/humanError.js'

export default {
  name: 'AdminStudy',
  components: { AppIcon, BookCover },
  data() {
    return {
      myNotes: [],
      loading: true,
      notesLoaded: false, notesError: '', foldersError: '',
      favError: '', reviewError: '', sentenceError: '',
      roomBusy: {}, sortMode: 'recent',
      folders: [],          // /api/folders 返回的嵌套树
      activeFolder: 'all',  // all | root | f<id>：左栏筛选，默认全部
      newFolderOpen: false,
      newFolderName: '', newFolderError: '',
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
      // 搜索分页（后端 /api/search offset，一页 20 篇；旧版静默截 50 篇）
      searchTotal: 0, searchHasMore: false, searchNextOffset: 0,
      searchMoreLoading: false, searchMoreError: '', searchError: '',
      _searchTimer: null,
      _searchSeq: 0,
      _notesSeq: 0, _foldersSeq: 0, _favSeq: 0, _reviewSeq: 0, _roomSeq: 0, _sentenceSeq: 0,
      sentenceBusy: false,
      _notesSeq: 0, _foldersSeq: 0, _favSeq: 0, _reviewSeq: 0, _roomSeq: 0, _sentenceSeq: 0,
      sentenceBusy: false,
      sideCollapsed: false,
      sideOpen: false, // 移动端：侧边栏抽屉开合
      roomIds: new Set(),
      // 右键菜单 + 删除确认（主题风格弹窗）
      ctxMenu: { show: false, x: 0, y: 0, doc: null },
      pipelineBusy: '', // 列表出题/闪卡建任务中，防重复点
      delOpen: false, delTarget: null, deleting: false,
      // 移入文件夹
      moveOpen: false, moveTarget: null, moveFolderId: null, moving: false, moveError: '',
      // 文件夹右键菜单 + 重命名/删除
      folderMenu: { show: false, x: 0, y: 0, folder: null },
      // 文件夹拖拽排序：只同层互换，落点上/下半区分插前插后
      dragFolderId: null, dragOverKey: '', dragAfter: false, folderOrderSaving: false,
      renameOpen: false, renameTarget: null, renameName: '', renaming: false, renameError: '',
      folderDelOpen: false, folderDelTarget: null, deletingFolder: false, folderDelError: '',
    }
  },
  computed: {
    // 侧栏展开态：只由收起按钮控制；901–1180px 也不再强制收成图标轨 + 悬浮抽屉
    //（2026-11-30：桌面浏览器窗口在这个宽度下也要内联侧栏，不要抽屉和遮罩）。
    sideFull() {
      return !this.sideCollapsed
    },
    // 文件夹树拍平（保留层级深度与树内顺序）
    flatFolders() {
      const out = []
      const walk = (nodes, depth, parentId) => {
        for (const n of nodes || []) {
          out.push({ id: n.id, name: n.name, depth, parent_id: parentId ?? null, doc_count: n.doc_count || 0 })
          walk(n.children, depth + 1, n.id)
        }
      }
      walk(this.folders, 0, null)
      return out
    },
    // 文件夹 id → 自己+全部子文件夹 id（篇数与点开列表同一口径，含子夹）
    descendantMap() {
      const map = {}
      const walk = (list) => {
        for (const n of list || []) map[n.id] = [n.id, ...walk(n.children)]
        return (list || []).flatMap(n => map[n.id])
      }
      walk(this.folders)
      return map
    },
    // 侧栏导航：全部笔记 + 各文件夹计数 + 未分类（点一下只看该文件夹）
    folderNav() {
      const nav = [{ key: 'all', name: '全部笔记', depth: 0, count: this.myNotes.length }]
      const desc = this.descendantMap
      for (const f of this.flatFolders) {
        const ids = new Set(desc[f.id] || [f.id])
        nav.push({
          key: 'f' + f.id, id: f.id, parent_id: f.parent_id, name: f.name, depth: f.depth,
          count: this.myNotes.filter(n => ids.has(n.folder_id)).length,
        })
      }
      const knownIds = new Set(this.flatFolders.map(f => f.id))
      const rootCount = this.myNotes.filter(n => !n.folder_id || !knownIds.has(n.folder_id)).length
      if (rootCount > 0 || !nav.length) nav.push({ key: 'root', name: '未分类', depth: 0, count: rootCount })
      return nav
    },
    // 按左栏筛选后的笔记（最新在前）：全部 / 未分类 / 某文件夹；再按搜索词过滤标题与内容
    filteredNotes() {
      // 搜索中：直接用后端按相关度排好的结果（已按文件夹过滤），不再本地重排/重滤
      if (this.searchResults !== null) return this.searchResults
      const byTime = (a, b) =>
        String(b.updated_at || b.created_at || '').localeCompare(String(a.updated_at || a.created_at || ''))
      const sorted = [...this.myNotes].sort(
        this.sortMode === 'oldest' ? (a, b) => byTime(b, a)
        : this.sortMode === 'title' ? (a, b) => String(a.title || '').localeCompare(String(b.title || ''), 'zh')
        : byTime)
      let list = sorted
      if (this.activeFolder === 'root') { const knownIds = new Set(this.flatFolders.map(f => f.id)); list = sorted.filter(n => !n.folder_id || !knownIds.has(n.folder_id)) }
      else if (this.activeFolder !== 'all') {
        const fid = Number(String(this.activeFolder).slice(1))
        const ids = new Set(this.descendantMap[fid] || [fid])
        list = sorted.filter(n => ids.has(n.folder_id))
      }
      const q = this.searchText.trim().toLowerCase()
      if (q) list = list.filter(n => (n.title || '').toLowerCase().includes(q) || (n.content || '').toLowerCase().includes(q))
      return list
    },
    // 筛选后列表的标题
    listTitle() {
      if (this.searchText.trim()) return t('搜索结果')
      if (this.activeFolder === 'all') return t('最近更新')
      if (this.activeFolder === 'root') return t('未分类')
      return this.folderName(Number(String(this.activeFolder).slice(1)))
    },
    // 移入文件夹的选项：全部文件夹 + 未分类
    moveOptions() {
      const opts = this.flatFolders.map(f => ({ key: 'f' + f.id, id: f.id, name: f.name, depth: f.depth }))
      opts.push({ key: 'root', id: null, name: '未分类（根目录）', depth: 0 })
      return opts
    },
    // 移入面板的「当前位」：孤儿笔记 folder_id 指向已删文件夹时归一到
    // 未分类（null），不许面板说在未分类、确认键却假禁用「已经在这个文件夹」
    moveCurrentId() {
      const fid = this.moveTarget?.folder_id || null
      return fid && this.flatFolders.some(f => f.id === fid) ? fid : null
    },
    // 继续写：未保存的本地草稿 + 最近编辑的 2 篇
    resumeList() {
      const list = []
      if (this.localDraft && (this.localDraft.title || this.localDraft.content)) {
        list.push({
          key: 'local-draft', unsaved: true, docId: null,
          title: this.localDraft.title || t('未命名笔记'),
          meta: t('未保存的草稿 · {time}', { time: this.fmtTime(this.localDraft.ts) }),
        })
      }
      const byRecent = [...this.myNotes].sort((a, b) =>
        String(b.updated_at || b.created_at || '').localeCompare(String(a.updated_at || a.created_at || '')))
      for (const n of byRecent.slice(0, 2)) {
        if (list.length >= 2 && !this.localDraft) break
        if (list.length >= 2) break
        list.push({
          key: 'doc-' + n.id, unsaved: false, docId: n.id,
          title: n.title, meta: t('上次编辑 · {time}', { time: this.fmtTime(n.updated_at) }),
        })
      }
      return list.slice(0, 2)
    },
    recentNotes() {
      if (this.searchResults !== null) return this.filteredNotes
      return this.showAllRecent ? this.filteredNotes : this.filteredNotes.slice(0, this.recentLimit)
    },
    // 书架分组：把当前页的笔记按文件夹分架（树内顺序，未分类垫底）；
    // 侧栏已选某文件夹时只有一架；搜索时只剩有结果的架
    noteShelves() {
      const byKey = new Map()
      const knownIds = new Set(this.flatFolders.map(f => f.id))
      for (const n of this.recentNotes) {
        // orphan：folder_id 指向已删文件夹的笔记归未分类，不许从书架消失
        const key = (n.folder_id && knownIds.has(n.folder_id)) ? n.folder_id : 'root'
        if (!byKey.has(key)) byKey.set(key, [])
        byKey.get(key).push(n)
      }
      // 架头计数报真总数（filteredNotes 全量按架算），不报截断子集；
      // 搜索还有更多页时总数未知，模板改报已显示
      const totals = new Map()
      for (const n of this.filteredNotes) {
        const key = (n.folder_id && knownIds.has(n.folder_id)) ? n.folder_id : 'root'
        totals.set(key, (totals.get(key) || 0) + 1)
      }
      const shelves = []
      for (const f of this.flatFolders) {
        if (byKey.has(f.id)) shelves.push({ key: f.id, name: f.name, docs: byKey.get(f.id), shelfTotal: totals.get(f.id) || byKey.get(f.id).length })
      }
      if (byKey.has('root')) shelves.push({ key: 'root', name: '未分类', docs: byKey.get('root'), shelfTotal: totals.get('root') || byKey.get('root').length })
      return shelves
    },
  },
  methods: {
    // 回前台刷新列表（别处改了笔记回来不用手动刷，定案）
    onVisible() {
      if (document.hidden) return
      this.loadMyNotes(); this.loadFolders(); this.loadRoom(); this.loadFavorites(); this.loadReviewDue(); this.readLocalDraft()
      // 搜索态列表读的是 searchResults 快照，不重搜就与侧栏计数打架、已删笔记还在
      if (this.searchText.trim()) this.doSearch()
    },
    // 笔记正文首行（去 markdown 符号，截 90 字）
    firstLine(n) {
      const raw = (n.content || '').replace(/\r/g, '')
      for (const line of raw.split('\n')) {
        const t = line.replace(/[#>*`~|\-]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim()
        if (t) return t.length > 90 ? t.slice(0, 90) + '…' : t
      }
      return t('（空笔记）')
    },
    // 搜索摘要优先（P2-24：服务端已给带 <mark> 高亮的 excerpt，转义过可直接 v-html）；
    // 非搜索行用正文首行（转义后插）
    previewHtml(n) {
      if (n.excerpt) return n.excerpt
      return escapeHtml(this.firstLine(n))
    },
    // 书房搜索：走后端 /api/search（P2-24），300ms 防抖；清空即回本地列表
    onSearchInput() {
      // 改词/清空先作废在途请求（2026-12-30 三走）：旧词的请求后回来
      // 不许把旧结果盖到新词/已清空的列表上（搜索留旧结果）
      this._searchSeq++
      this.searchMoreLoading = false
      if (this._searchTimer) { clearTimeout(this._searchTimer); this._searchTimer = null }
      const q = this.searchText.trim()
      if (!q) {
        this.searchResults = null; this.searching = false
        this.searchTotal = 0; this.searchHasMore = false; this.searchNextOffset = 0
        this.searchMoreError = ''; this.searchError = ''
        return
      }
      this.searching = true
      this._searchTimer = setTimeout(() => this.doSearch(), 300)
    },
    searchParams(offset) {
      const params = { q: this.searchText.trim(), scope: 'mine', limit: 20, offset }
      if (this.activeFolder === 'root') params.folder_id = 'root'
      else if (this.activeFolder !== 'all') params.folder_id = Number(String(this.activeFolder).slice(1))
      return params
    },
    async doSearch() {
      const q = this.searchText.trim()
      if (!q) { this.searchResults = null; this.searching = false; return }
      const seq = ++this._searchSeq
      // 换关键词/文件夹一律从第一页重来
      this.searchHasMore = false; this.searchNextOffset = 0
      this.searchMoreLoading = false; this.searchMoreError = ''; this.searchError = ''
      try {
        const res = await api.get('/search', { params: this.searchParams(0) })
        if (seq !== this._searchSeq) return // 后来的请求已发出，丢弃过期结果
        this.searchResults = res.data?.results || []
        this.searchTotal = res.data?.total ?? this.searchResults.length
        this.searchHasMore = !!res.data?.has_more
        this.searchNextOffset = 20
      } catch (e) {
        if (seq !== this._searchSeq) return
        // 搜索没连上不装「没有找到」：明说并给重试
        this.searchResults = []
        this.searchError = t('搜索没连上，可能是网络不通，可以重试')
      } finally {
        if (seq === this._searchSeq) this.searching = false
      }
    },
    // 加载更多：接后端 offset 追加下一页，去重；失败留旧结果可重试同一页；防连点
    async loadMoreSearch() {
      if (this.searchMoreLoading || !this.searchHasMore || this.searchResults === null) return
      const seq = this._searchSeq
      const offset = this.searchNextOffset
      this.searchMoreLoading = true
      this.searchMoreError = ''
      try {
        const res = await api.get('/search', { params: this.searchParams(offset) })
        if (seq !== this._searchSeq) return
        this.searchResults = mergeNotePage(this.searchResults, res.data?.results || [])
        this.searchTotal = res.data?.total ?? this.searchTotal
        this.searchHasMore = !!res.data?.has_more
        this.searchNextOffset = offset + 20
      } catch (e) {
        if (seq !== this._searchSeq) return
        this.searchMoreError = t('更多笔记没加载出来，已显示的还在，可以重试')
      }
      if (seq === this._searchSeq) this.searchMoreLoading = false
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
      if (s.slice(0, 10) === today) return t('今天 {time}', { time: s.slice(11, 16) })
      return s.slice(0, 10)
    },
    folderName(fid) {
      if (!fid) return t('未分类')
      const f = this.flatFolders.find(x => x.id === fid)
      return f ? f.name : t('未分类')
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
      this.ctxMenu.show = false // 两菜单互斥，不许同时悬浮
      if (!f.key || !String(f.key).startsWith('f')) return
      this.folderMenu = { show: true, x: e.clientX, y: e.clientY, folder: { id: Number(f.key.slice(1)), name: f.name } }
      this.clampMenu('folder')
    },
    closeFolderMenu() { this.folderMenu.show = false },
    // ── 文件夹拖拽排序（同层；后端 PATCH sort_order，App 同一接口）──
    folderSiblingList(parentId) {
      if (!parentId) return this.folders
      const find = (nodes) => {
        for (const n of nodes || []) {
          if (n.id === parentId) return n.children || (n.children = [])
          const hit = find(n.children)
          if (hit) return hit
        }
        return null
      }
      return find(this.folders) || []
    },
    onFolderDragStart(e, f) {
      if (!f.id || this.folderOrderSaving) return
      this.dragFolderId = f.id
      try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(f.id)) } catch { /* 忽略 */ }
    },
    draggedFolder() { return this.flatFolders.find(x => x.id === this.dragFolderId) || null },
    onFolderDragOver(e, f) {
      const drag = this.draggedFolder()
      // 只许同层落点：跨层拖放不接（改层级走移入文件夹，不混在排序里）
      if (!drag || !f.id || f.id === drag.id || (f.parent_id ?? null) !== (drag.parent_id ?? null)) {
        this.dragOverKey = ''
        return
      }
      e.preventDefault()
      try { e.dataTransfer.dropEffect = 'move' } catch { /* 忽略 */ }
      const rect = e.currentTarget.getBoundingClientRect()
      this.dragAfter = (e.clientY - rect.top) > rect.height / 2
      this.dragOverKey = f.key
    },
    onFolderDragLeave(f) { if (this.dragOverKey === f.key) this.dragOverKey = '' },
    onFolderDragEnd() { this.dragFolderId = null; this.dragOverKey = '' },
    async onFolderDrop(e, f) {
      const drag = this.draggedFolder()
      const after = this.dragAfter
      this.onFolderDragEnd()
      if (!drag || !f.id || f.id === drag.id) return
      if ((f.parent_id ?? null) !== (drag.parent_id ?? null)) {
        toast.warning(t('只能在同一层里调整顺序'))
        return
      }
      await this.reorderFolder(drag.id, f.id, after)
    },
    // 菜单上移/下移（触屏兜底）：dir=1 上移一位，-1 下移一位
    async moveFolderBy(dir) {
      const target = this.folderMenu.folder
      this.closeFolderMenu()
      if (!target || this.folderOrderSaving) return
      const me = this.flatFolders.find(x => x.id === target.id)
      if (!me) return
      const siblings = this.folderSiblingList(me.parent_id)
      const idx = siblings.findIndex(n => n.id === me.id)
      const swapIdx = dir === 1 ? idx - 1 : idx + 1
      if (idx < 0 || swapIdx < 0 || swapIdx >= siblings.length) {
        toast.info(dir === 1 ? t('已经是同层第一个了') : t('已经是同层最后一个了'))
        return
      }
      await this.reorderFolder(me.id, siblings[swapIdx].id, dir !== 1)
    },
    async reorderFolder(dragId, targetId, after) {
      const me = this.flatFolders.find(x => x.id === dragId)
      if (!me) return
      const snapshot = JSON.parse(JSON.stringify(this.folders))
      const siblings = this.folderSiblingList(me.parent_id)
      const from = siblings.findIndex(n => n.id === dragId)
      if (from < 0) return
      const [node] = siblings.splice(from, 1)
      let to = siblings.findIndex(n => n.id === targetId)
      if (to < 0) { this.folders = snapshot; return }
      if (after) to += 1
      siblings.splice(to, 0, node)
      await this.saveFolderOrder(siblings, snapshot)
    },
    // 整组保存 sort_order：任一失败整组滚回（本地快照 + 已写的尽力写回旧序
    // + 重拉对齐服务端），明说没保存成，不假成功
    async saveFolderOrder(siblings, snapshot) {
      this.folderOrderSaving = true
      const before = {}
      const collect = (nodes) => { for (const n of nodes || []) { before[n.id] = n.sort_order ?? 0; collect(n.children) } }
      collect(snapshot)
      const patched = []
      try {
        for (let i = 0; i < siblings.length; i++) {
          await api.patch('/folders/' + siblings[i].id, { sort_order: i })
          siblings[i].sort_order = i
          patched.push(siblings[i].id)
        }
        toast.success(t('文件夹顺序已保存'))
      } catch (e) {
        this.folders = snapshot
        for (const id of patched) {
          try { await api.patch('/folders/' + id, { sort_order: before[id] ?? 0 }) } catch { /* 尽力恢复，下面重拉对齐 */ }
        }
        toast.error(t('顺序没保存成，已恢复原来的顺序，可以重试'))
        await this.loadFolders()
      } finally {
        this.folderOrderSaving = false
      }
    },
    askRenameFolder() {
      const f = this.folderMenu.folder
      this.closeFolderMenu()
      if (!f) return
      this.renameTarget = f
      this.renameName = f.name
      this.renameError = ''
      this.sideCollapsed = false; this.sideOpen = true
      this.renameOpen = true
      this.$nextTick(() => { this.$refs.renameInput?.focus(); this.$refs.renameInput?.select() })
    },
    async confirmRenameFolder() {
      const name = this.renameName.trim()
      if (!name || !this.renameTarget || this.renaming) return
      this.renaming = true; this.renameError = ''
      try {
        await api.patch('/folders/' + this.renameTarget.id, { name })
        this.renameOpen = false; this.renameError = ''
        toast.success(t('已重命名'))
        await this.loadFolders()
      } catch (e) {
        this.renameError = humanError(e, t('重命名没成功，可能是网络不通')) + t('，可以改个名字或点保存重试')
      } finally { this.renaming = false }
    },
    askDeleteFolder() {
      const f = this.folderMenu.folder
      this.closeFolderMenu()
      if (!f) return
      this.folderDelTarget = f
      this.folderDelError = ''
      this.folderDelOpen = true
    },
    async confirmDeleteFolder() {
      if (!this.folderDelTarget || this.deletingFolder) return
      const target = this.folderDelTarget
      this.deletingFolder = true; this.folderDelError = ''
      try {
        await api.delete('/folders/' + target.id)
        if (this.folderDelTarget === target) this.folderDelOpen = false
        if (this.activeFolder === 'f' + target.id) this.activeFolder = 'all'
        toast.success(t('文件夹已删除'))
        await this.loadFolders()
        await this.loadMyNotes()
      } catch (e) {
        // 失败留确认框和目标，点确认删除还能重试
        if (this.folderDelTarget === target) this.folderDelError = humanError(e, t('删除没成功，可能是网络不通')) + t('，可以重试')
        else toast.error(humanError(e, t('删除没成功，可能是网络不通')))
      } finally { this.deletingFolder = false }
    },
    async loadMyNotes() {
      const seq = ++this._notesSeq
      // 回前台静默刷新不闪「加载中」整页换空；只有第一次才显加载中
      if (!this.notesLoaded) this.loading = true
      try {
        const token = localStorage.getItem('kb_token') || ''
        const resp = await fetch('/api/docs?scope=mine&t=' + Date.now(), { headers: { 'Authorization': 'Bearer ' + token }, cache: 'no-store' })
        if (!resp.ok) throw new Error('http ' + resp.status)
        const data = await resp.json()
        if (seq !== this._notesSeq) return // 旧快照不盖刚做完的增删改
        if (!Array.isArray(data)) throw new Error('bad data')
        this.myNotes = data
        this.notesLoaded = true
        this.notesError = ''
      } catch (e) {
        if (seq !== this._notesSeq) return
        // 失败留旧列表并明说，不装「还没有笔记」、不摆假 0 篇
        this.notesError = this.myNotes.length
          ? t('没刷新成，下面还是之前的内容，可以重试。')
          : t('笔记没加载出来，可能是网络不通，可以重试。')
      }
      if (seq === this._notesSeq) this.loading = false
    },
    async loadFolders() {
      const seq = ++this._foldersSeq
      try {
        const res = await api.get('/folders')
        if (seq !== this._foldersSeq) return
        this.folders = Array.isArray(res.data) ? res.data : []
        this.foldersError = ''
        // 当前看的文件夹已被别处删掉：回全部笔记，别停在假空文件夹
        if (String(this.activeFolder).startsWith('f') &&
            !this.flatFolders.some(f => 'f' + f.id === this.activeFolder)) {
          this.activeFolder = 'all'
          if (this.searchText.trim()) this.doSearch()
        }
      } catch (e) {
        if (seq === this._foldersSeq && !this.folders.length) this.foldersError = t('文件夹没加载出来')
      }
    },
    openNewFolder() {
      this.newFolderOpen = true; this.newFolderError = ''
      this.$nextTick(() => this.$refs.newFolderInput?.focus())
    },
    async createFolder() {
      const name = this.newFolderName.trim()
      if (!name || this.creatingFolder) return
      this.creatingFolder = true; this.newFolderError = ''
      try {
        await api.post('/folders', { name })
        this.newFolderName = ''; this.newFolderError = ''
        this.newFolderOpen = false
        await this.loadFolders()
        toast.success(t('文件夹已创建'))
      } catch (e) {
        this.newFolderError = humanError(e, t('创建没成功，可能是网络不通')) + t('，改个名字或点创建重试')
      } finally {
        this.creatingFolder = false
      }
    },
    async loadFavorites() {
      const seq = ++this._favSeq
      if (!this.favSentences.length) this.favLoading = true
      try {
        const r = await api.get('/sentence-favorites')
        if (seq !== this._favSeq) return
        const list = Array.isArray(r.data) ? r.data : []
        this.favSentences = list.slice(0, 5)
        this.favError = ''
      } catch (e) {
        if (!this.favSentences.length) this.favError = t('收藏的句子没加载出来，可能是网络不通。')
      }
      if (seq === this._favSeq) this.favLoading = false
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
      if (!n) return
      const seq = ++this._sentenceSeq
      this.sentenceTarget = n
      this.sentenceOpen = true
      this.sentenceLoading = true
      this.sentenceOptions = []
      this.sentenceError = ''
      try {
        // 取全文（列表只给前 2000 字），句子从完整正文里挑
        const r = await api.get('/docs/' + n.id)
        if (seq !== this._sentenceSeq) return // 已切到另一篇，A 的句子不摆到 B 名下
        this.sentenceOptions = this.splitSentences(r.data && r.data.content)
      } catch (e) {
        if (seq !== this._sentenceSeq) return
        this.sentenceError = t('这篇笔记没加载出来，可能是网络不通，可以重试。')
      }
      if (seq === this._sentenceSeq) this.sentenceLoading = false
    },
    async favSentence(s) {
      if (!this.sentenceTarget || this.sentenceBusy) return
      const target = this.sentenceTarget
      this.sentenceBusy = true
      try {
        const r = await api.post('/sentence-favorites', { doc_id: target.id, sentence: s })
        toast.success(r.data && r.data.duplicated ? t('这句已经收藏过了') : t('已收藏'))
        this.sentenceOpen = false
        await this.loadFavorites()
      } catch (e) {
        toast.error(humanError(e, t('收藏失败')))
      } finally { this.sentenceBusy = false }
    },
    async unfavSentence(s) {
      try {
        await api.delete('/sentence-favorites/' + s.id)
        toast.success(t('已取消收藏'))
        await this.loadFavorites()
      } catch (e) {
        toast.error(humanError(e, t('取消失败')))
      }
    },
    // ── 字数与阅读进度（真实数据，不瞎编） ──
    // 字数：按列表返回的真实正文去 markdown 后计非空白字符；正文截到 2000 字，截断的标 2000+
    // 搜索结果行：正文只有摘要，字数用服务端按全文算好的 word_count
    wordCountText(n) {
      if (typeof n.word_count === 'number') return t('{n} 字', { n: n.word_count })
      const raw = (n.content || '').replace(/[#>*`~|\-]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
      if ((n.content || '').length >= 2000) return t('2000+ 字')
      return t('{n} 字', { n: raw.replace(/\s/g, '').length })
    },
    progressOf(n) {
      return this.progressMap[n.id] || null
    },
    progressText(n) {
      const p = this.progressOf(n)
      if (!p) return ''
      if (p.finished || (p.pct || 0) >= 98) return t('已读完')
      if ((p.pct || 0) > 0) return t('已读 {pct}%', { pct: p.pct })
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
      const seq = ++this._reviewSeq
      if (!this.reviewDue.length) this.reviewLoading = true
      try {
        const r = await api.get('/review/due')
        if (seq !== this._reviewSeq) return
        this.reviewDue = (r.data.list || []).slice(0, 5)
        this.reviewError = ''
      } catch (e) {
        if (!this.reviewDue.length) this.reviewError = t('待复习没加载出来，可能是网络不通。')
      }
      if (seq === this._reviewSeq) this.reviewLoading = false
    },
    openNote(id) { this.$router.push('/zhiyu/notes/' + id + '?from=study') },
    // 阅览室：把书房的笔记放进去（引用），定点学习
    async loadRoom() {
      const seq = ++this._roomSeq
      try {
        const res = await api.get('/reading-list', { params: { t: Date.now() } })
        if (seq !== this._roomSeq) return
        this.roomIds = new Set((res.data || []).map(d => d.id))
      } catch (e) { /* 忽略 */ }
    },
    async toggleRoom(n) {
      if (this.roomBusy[n.id]) return
      this.roomBusy = { ...this.roomBusy, [n.id]: true }
      const wasIn = this.roomIds.has(n.id)
      try {
        if (wasIn) await api.delete('/reading-list/' + n.id)
        else await api.post('/reading-list', { doc_id: n.id, source: 'study' })
        const s = new Set(this.roomIds)
        if (wasIn) s.delete(n.id); else s.add(n.id)
        this.roomIds = s
        toast.success(wasIn ? t('已移出阅览室') : t('已加入阅览室'))
      } catch (e) {
        // 失败不假成功：状态不动，明说可重试
        toast.error(humanError(e, wasIn ? t('移出没成，可能是网络不通，可以重试') : t('加入没成，可能是网络不通，可以重试')))
      } finally {
        const b = { ...this.roomBusy }; delete b[n.id]; this.roomBusy = b
      }
    },
    editNote(id) { this.$router.push('/zhiyu/edit/' + id + '?from=study') },
    newNote() { this.$router.push('/zhiyu/edit') },
    // ── 右键菜单：打开 / 编辑 / 移入文件夹 / 删除 ──
    openCtxMenu(e, doc) {
      this.folderMenu.show = false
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
      if (!localStorage.getItem('kb_token')) { toast.warning(t('请先登录')); this.$router.push('/login'); return }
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
        toast.success(t('已开始，去任务中心看进度'))
        this.$router.push('/zhiyu/tasks')
      } catch (e) {
        toast.error(humanError(e, t('没建起来，稍后再试')))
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
      // 孤儿（folder_id 指向已删文件夹）当前位按未分类算，与书架分组同口径
      this.moveFolderId = (doc.folder_id && this.flatFolders.some(f => f.id === doc.folder_id))
        ? doc.folder_id : null
      this.moveError = ''
      this.moveOpen = true
      this.$nextTick(() => document.querySelector('.move-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    },
    async confirmMove() {
      if (!this.moveTarget || this.moving) return
      const target = this.moveTarget
      const fid = this.moveFolderId
      this.moving = true; this.moveError = ''
      try {
        await api.post('/docs/' + target.id + '/move', { folder_id: fid })
        // 先立刻改本地状态：笔记当场换架、侧栏计数跟着变，不等重新拉取；
        // 搜索进行中时列表读的是搜索快照，那份也要同步改，否则书架不动
        const moved = this.myNotes.find((n) => n.id === target.id)
        if (moved) moved.folder_id = fid
        if (this.searchResults !== null) {
          const hit = this.searchResults.find((n) => n.id === target.id)
          if (hit) hit.folder_id = fid
        }
        if (this.moveTarget === target) { this.moveOpen = false; this.moveError = '' }
        toast.success(t('已移入{folder}', { folder: this.folderName(fid) }))
        await this.loadMyNotes()
        await this.loadFolders()
        // 搜索进行中时结果是移动前的快照，重新搜一次才跟得上这次移动
        if (this.searchResults !== null) this.doSearch()
      } catch (e) {
        // 失败留面板和目标，点确认移动还能重试
        if (this.moveTarget === target) this.moveError = humanError(e, t('移动没成功，可能是网络不通')) + t('，可以重试')
        else toast.error(humanError(e, t('移动没成功，可能是网络不通')))
      } finally {
        this.moving = false
      }
    },
    askDelete(doc) {
      this.delTarget = doc
      this.delOpen = true
      this.closeCtxMenu()
    },
    async confirmDelete() {
      if (!this.delTarget || this.deleting) return
      const target = this.delTarget
      this.deleting = true
      try {
        await api.delete('/docs/' + target.id)
        this.myNotes = this.myNotes.filter(n => n.id !== target.id)
        if (this.searchResults !== null) this.searchResults = this.searchResults.filter(n => n.id !== target.id)
        if (this.searchResults !== null) this.doSearch()
        toast.success(t('已移入回收站，30 天内能恢复'))
        if (this.delTarget === target) { this.delOpen = false; this.delTarget = null }
      } catch (err) {
        // 失败留弹窗，点移入回收站还能重试，不关掉装没事
        toast.error(t('删除失败：{msg}', { msg: humanError(err, t('网络异常，可以重试')) }))
      } finally {
        this.deleting = false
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
    window.addEventListener('zhiyu:net-recovered', this.onVisible)
    this.$nextTick(() => {
      document.addEventListener('click', this.closeCtxMenuGlobal)
      window.addEventListener('blur', this.closeCtxMenu)
      window.addEventListener('scroll', this.closeCtxMenu, true) // 滚动后菜单脱离目标，关掉免得误删
    })
  },
  beforeUnmount() {
    document.removeEventListener('visibilitychange', this.onVisible)
    window.removeEventListener('zhiyu:net-recovered', this.onVisible)
    document.removeEventListener('click', this.closeCtxMenuGlobal)
    window.removeEventListener('blur', this.closeCtxMenu)
    window.removeEventListener('scroll', this.closeCtxMenu, true)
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
  width: 40px; height: 40px; flex-shrink: 0; border-radius: var(--r-sm); cursor: pointer;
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
  padding: 14px 12px;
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
.side-head { display: flex; align-items: center; gap: var(--sp-2); padding: 0 6px 10px; }
.side-count { font-size: var(--fs-sm); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); padding: 2px 10px; border-radius: 999px; margin-right: auto; }
.side-empty { color: var(--text2); font-size: var(--fs-md); padding: 20px var(--sp-2); text-align: center; }
.side-nav { flex: 1; min-height: 0; overflow-y: auto; }
.side-group { margin-bottom: 2px; }
.side-type { min-height: 40px; box-sizing: border-box; display: flex; align-items: center; gap: 7px; padding: 6px 10px; border-radius: 10px; cursor: pointer; color: var(--text2); transition: all .15s; }
.side-type:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.side-type.on { color: var(--brand-1); font-weight: var(--fw-semi); background: color-mix(in srgb, var(--brand-1) 12%, transparent); }
.side-type[draggable="true"] { cursor: grab; }
.side-type.dragging { opacity: .45; }
.side-type.drop-before { box-shadow: inset 0 2px 0 var(--brand-1); }
.side-type.drop-after { box-shadow: inset 0 -2px 0 var(--brand-1); }
.side-hint { padding: var(--sp-2) 10px; font-size: 12px; color: var(--text3, var(--text2)); line-height: 1.5; }
.side-type .app-ic { width: 15px; height: 15px; flex-shrink: 0; }
.type-name { flex: 1; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.type-num { font-size: var(--fs-xs); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); border-radius: 999px; padding: 0 var(--sp-2); }
/* 文件夹管理按钮（···）：桌面右键的平替，手机上也能重命名/删除 */
.type-menu { min-width: 40px; min-height: 40px; display: inline-flex; align-items: center; justify-content: center; margin-left: auto; border: none; background: transparent; color: var(--text2); font-size: var(--fs-lg); line-height: 1; letter-spacing: 1px; padding: var(--sp-1) 6px; border-radius: 6px; cursor: pointer; }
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
.study-main { flex: 1; padding: var(--sp-4) 32px 40px; min-width: 0; }
.main-head { margin-bottom: var(--sp-2); padding-bottom: 10px; border-bottom: 1px solid var(--border); }
/* 标题行：☰（仅手机）+ 标题 + 唯一主按钮「+ 新建笔记」 */
.head-row { display: flex; align-items: center; gap: 10px; }
.head-row .main-title { flex: 1 1 auto; min-width: 0; }
.main-title { font-size: var(--title-md); font-weight: var(--fw-xbold); color: var(--text1); margin: 0; font-family: var(--font-display); }
/* 标题行下方小字行：篇数统计（小灰字）+ 导入/AI构建/上传（一行小字按钮，不摞墙） */
.head-meta { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-1) 14px; flex-wrap: wrap; margin-top: 4px; }
.main-sub { font-size: var(--fs-sm); color: var(--text2); margin: 0; }
.study-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.study-actions .act-btn { padding: 5px 11px; font-size: 12.5px; }
.act-btn { padding: 9px 18px; border-radius: 999px; cursor: pointer; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: 13.5px; transition: all .2s; display: inline-flex; align-items: center; gap: 5px; }
.act-btn .app-ic { width: 15px; height: 15px; }
.act-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.act-btn.primary { background: var(--brand-1); border-color: transparent; color: #fff; font-weight: var(--fw-bold); }
.act-btn.primary:hover { filter: brightness(1.08); color: #fff; }
.act-btn .plus { font-size: var(--fs-lg); line-height: 1; font-weight: 400; }

/* ── 工作台分区 ── */
.wb-section { margin-bottom: 20px; }
.section-head { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
/* 书房内搜索：标题/内容 */
.study-search { margin-left: auto; display: flex; align-items: center; gap: 6px; border: 1px solid var(--border); border-radius: 999px; background: var(--btn-bg); padding: 6px var(--sp-3); }
.study-search .app-ic { width: 14px; height: 14px; color: var(--text2); flex-shrink: 0; }
.study-search input { border: none; outline: none; background: transparent; font-size: var(--fs-md); color: var(--text1); width: 130px; }
.study-search input::placeholder { color: var(--text2); }
.section-title { font-size: var(--fs-lg); font-weight: var(--fw-xbold); color: var(--text1); margin: 0; font-family: var(--font-display); }
.section-num { font-size: var(--fs-sm); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); padding: 2px 10px; border-radius: 999px; }
.sort-select { font-size: var(--fs-sm); color: var(--text2); background: var(--btn-bg); border: 1px solid var(--border); padding: 4px 8px; border-radius: 999px; cursor: pointer; }
.more-link { margin-left: auto; font-size: 12.5px; color: var(--brand-1); text-decoration: none; white-space: nowrap; }
.list-empty { padding: 18px 0; text-align: center; color: var(--text2); font-size: var(--fs-md); line-height: 1.7; }
.empty-act { margin-top: 8px; padding: 8px 18px; border-radius: 999px; border: 1px solid var(--border); background: var(--brand-1); color: #fff; font-size: 13px; cursor: pointer; }
.empty-act.ghost { background: var(--btn-bg); color: var(--text2); }
.empty-hint { font-size: 11.5px; opacity: .8; }

/* 继续写 */
.resume-list { border-top: 1px solid var(--border); }
.resume-row {
  display: flex; align-items: center; gap: var(--sp-3);
  padding: 10px var(--sp-1); cursor: pointer;
  border-bottom: 1px solid var(--border);
}
.resume-row:hover .resume-title { color: var(--brand-1); }
.resume-info { flex: 1; min-width: 0; }
.resume-title { font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.unsaved-tag {
  font-size: 10.5px; font-weight: var(--fw-semi); color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent);
  padding: 1px 7px; border-radius: 999px; margin-left: var(--sp-2); vertical-align: middle; white-space: nowrap;
}
.resume-meta { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; }
.resume-go { font-size: var(--fs-md); color: var(--brand-1); font-weight: var(--fw-semi); white-space: nowrap; }

/* 书架：文件夹是一架书（架头：线图标 + 夹名 + 本数），笔记是一本本书
   （封面 + 标题，和“我的”页的书壳样式一致）；架与架之间只用细线分隔 */
.shelf-list { border-top: 1px solid var(--border); }
.shelf { padding: 12px 0 6px; border-bottom: 1px solid var(--border); }
.shelf-head { display: flex; align-items: center; gap: var(--sp-2); margin-bottom: 10px; }
.shelf-head .app-ic { width: 17px; height: 17px; color: var(--brand-1); flex-shrink: 0; }
.shelf-name { font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--text1); font-family: var(--font-display); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.shelf-count { font-size: var(--fs-sm); color: var(--text2); flex-shrink: 0; }
.book-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 14px var(--sp-3);
}
/* 宽屏书房（2026-12-29）：主区本就铺满，书格封顶免得 1920 下每格被 1fr 拉成大宽格、书封面小小一本居中 */
@media (min-width: 1760px) {
  .study-page { grid-template-columns: 288px minmax(0, 1fr); }
  .study-page.collapsed { grid-template-columns: 48px minmax(0, 1fr); }
  .book-grid { grid-template-columns: repeat(auto-fill, minmax(132px, 168px)); justify-content: start; }
}
.book-cell { cursor: pointer; text-align: center; min-width: 0; }
.book-cover-wrap { position: relative; display: inline-block; }
.book-cell .book-cover { margin: 0 auto; box-shadow: 0 4px 14px rgba(0, 0, 0, .16); }
.book-cell:active .book-cover { transform: scale(.97); }
.book-title {
  margin: 6px 0 0; font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1);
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
.book-cell:hover .book-more, .book-cell:focus-within .book-more { opacity: 1; }
.book-more:hover { color: var(--brand-1); }
/* 手写标识（P2-25）：铜棕描边小徽章 */
.ink-badge {
  display: inline-flex; align-items: center; gap: 3px;
  font-size: 10.5px; font-weight: var(--fw-semi); color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent);
  padding: 1px 7px; border-radius: 999px; margin-left: var(--sp-2); vertical-align: middle; white-space: nowrap;
}
.ink-badge .app-ic { width: 11px; height: 11px; }
.more-btn {
  display: block; margin: 10px auto 0; padding: 7px 16px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text2); font-size: var(--fs-md);
}
.more-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }

/* 底部两栏 */
.wb-bottom { display: grid; grid-template-columns: 1fr 1fr; gap: 32px; }
.wb-bottom .wb-section { margin-bottom: 0; }
.sentence-list, .review-list { border-top: 1px solid var(--border); }
.sentence-row { padding: 10px var(--sp-1); cursor: pointer; border-bottom: 1px solid var(--border); }
.sentence-row:hover .sentence-text { color: var(--brand-1); }
.sentence-text { font-size: 13.5px; line-height: 1.6; color: var(--text1); margin: 0 0 var(--sp-1); font-family: var(--font-display); }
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
.sentence-pick-list { max-height: min(52vh, 420px); overflow-y: auto; margin: var(--sp-3) 0 var(--sp-1); border-top: 1px solid var(--border); }
.sentence-pick {
  display: block; width: 100%; text-align: left; padding: 11px var(--sp-1); cursor: pointer;
  border: none; border-bottom: 1px solid var(--border); background: transparent;
  font-size: 13.5px; line-height: 1.7; color: var(--text1); font-family: var(--font-display);
}
.sentence-pick:hover { color: var(--brand-1); }
.review-row { display: flex; align-items: center; gap: var(--sp-3); padding: 10px var(--sp-1); cursor: pointer; border-bottom: 1px solid var(--border); }
.review-row:hover .review-title { color: var(--brand-1); }
.review-info { flex: 1; min-width: 0; }
.review-title { font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.review-meta { font-size: 11.5px; color: var(--text2); margin-top: 3px; }
.review-go { font-size: 12.5px; color: var(--brand-1); font-weight: var(--fw-semi); white-space: nowrap; }

/* 弹窗与右键菜单 */
.modal-mask { position: fixed; inset: 0; background: rgba(0,0,0,.45); backdrop-filter: blur(4px); z-index: 200; display: flex; align-items: center; justify-content: center; }
.modal { width: 460px; max-width: 92vw; max-height: 86vh; overflow-y: auto; background: var(--bg-soft); border: 1px solid var(--border); border-radius: 18px; padding: 26px 28px; }
@media (max-width: 560px) {
  .modal { max-width: 86vw; padding: 18px var(--sp-4); border-radius: 14px; }
}
.modal.wide { width: 640px; }
.modal h3 { margin: 0 0 var(--sp-2); font-size: 17px; color: var(--text1); }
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
.price-err { font-size: var(--fs-sm); color: var(--danger, #e5484d); font-weight: var(--fw-semi); flex-shrink: 0; }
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
  font-size: 13.5px; font-weight: var(--fw-bold); color: var(--text1); text-align: left;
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
  box-sizing: border-box;
  width: 380px; max-width: 92vw; background: var(--bg-soft, #fff);
  border: 1px solid var(--border); border-radius: var(--r-lg); padding: 22px var(--sp-6);
  box-shadow: var(--shadow-1); color: var(--text1);
}
.modal-card.wide { width: 520px; }
.modal-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); margin-bottom: 10px; display: flex; align-items: center; gap: 6px; }
.modal-title .app-ic, .modal h3 .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.modal h3 { display: flex; align-items: center; gap: 6px; }
.modal-desc { font-size: 13.5px; line-height: 1.8; color: var(--text2); margin: 0 0 var(--sp-1); }
.move-list { max-height: min(52vh, 420px); overflow-y: auto; margin: var(--sp-3) 0 var(--sp-1); border-top: 1px solid var(--border); }
.move-opt {
  display: flex; align-items: center; gap: var(--sp-2); width: 100%; text-align: left;
  padding: 8px 14px; border: none; border-bottom: 1px solid var(--border);
  background: transparent; font-size: 13.5px; color: var(--text1); cursor: pointer;
}
.move-opt .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.move-opt:hover { background: color-mix(in srgb, var(--brand-1) 7%, transparent); }
.move-opt.on { color: var(--brand-1); font-weight: var(--fw-bold); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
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
.ai-preview { border: 1px solid var(--border); border-radius: var(--r-md); padding: 12px; max-height: min(52dvh, 440px); overflow-y: auto; background: var(--btn-bg); }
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
  /* 列表标题行手机端不挤：标题/篇数不换行，搜索框收窄 */
  .section-head { flex-wrap: wrap; }
  .section-title, .section-num { white-space: nowrap; }
  .study-search { flex: 1 1 150px; margin-left: 0; }
  .study-search input { width: 100%; min-width: 0; }
  .study-main { padding: 12px var(--sp-4) 60px; }
  .wb-bottom { grid-template-columns: 1fr; gap: 0; }
  .wb-bottom .wb-section { margin-bottom: 20px; }
  /* 手机上书格更密：3 本一行 */
  .book-grid { grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 12px 10px; }
  .folder-items { padding-left: var(--sp-3); }
}

/* mobile390-touch：书房操作钮/更多/排序/搜索手机上够大 */
@media (max-width: 768px) {
  .act-btn { min-height: 44px; }
  .book-more { width: 40px; height: 40px; }
  .sort-select { min-height: 40px; padding: 8px 10px; }
  .sb-open { min-width: 44px; min-height: 44px; }
  .side-close { min-width: 40px; min-height: 40px; }
  .rail-new-btn { min-height: 44px; }
}


.folder-err { color: var(--danger, #cf3a3a); font-size: 12.5px; line-height: 1.55; margin: 0; overflow-wrap: anywhere; }
.folder-form-title { font-size: 13px; font-weight: var(--fw-bold); color: var(--text1); }
.folder-rename { margin-top: 14px; border-top: 1px solid var(--border); padding-top: 12px; }
.move-panel { border: 1px solid var(--border); border-radius: var(--r-lg, 14px); padding: 14px 16px; }
.move-list-page { max-height: min(52vh, 420px); }
.move-cur { margin-left: auto; font-size: 11.5px; color: var(--text2); }
.move-acts { margin-top: 10px; }
</style>

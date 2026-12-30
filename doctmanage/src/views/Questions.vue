<!-- 题库（网站版第二片对齐 App）：我的题目、错题本、抽题练习作答判分。
     出题在手机 App / AI 里，网站先能练、能看错题。 -->
<template>
  <div class="box-page" @touchstart.passive="swipeStart" @touchend.passive="swipeEnd">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" aria-label="返回">←</button>
      <h1 class="box-title">题库</h1>
      <span class="box-count">练过的题掌握度会涨，答错进错题本</span>
    </div>
    <div class="seg">
      <button type="button" :class="{ on: tab === 'practice' }" @click="switchTab('practice')">抽题练习</button>
      <button type="button" :class="{ on: tab === 'mine' }" @click="switchTab('mine')">我的题目</button>
      <button type="button" :class="{ on: tab === 'wrong' }" @click="switchTab('wrong')">错题本</button>
      <button type="button" :class="{ on: tab === 'history' }" @click="switchTab('history')">考试记录</button>
      <button type="button" :class="{ on: tab === 'generate' }" @click="switchTab('generate')">AI 出题</button>
    </div>

    <div v-if="loading" class="box-tip">加载中…</div>
    <div v-else-if="loadError && tab !== 'generate'" class="done">
      <p>{{ loadError }}，没加载出来，不代表没有题。</p>
      <button type="button" class="pill primary" @click="switchTab(tab)">重试</button>
    </div>

    <template v-else-if="tab === 'practice'">
      <EmptyState v-if="!queue.length" icon="target" title="没有可练的题"
        text="按主题让 AI 出几道，或从笔记出题到任务中心，确认入库后这里就能练"
        cta-text="去 AI 出题" secondary-cta-text="去任务中心"
        @cta="switchTab('generate')" @cta-secondary="$router.push('/zhiyu/tasks')" />
      <template v-else-if="idx < queue.length">
        <div class="q-nav">
          <button type="button" class="pill small" :disabled="idx === 0" @click="go(idx - 1)">← 上一题</button>
          <p class="q-progress">第 {{ idx + 1 }} / {{ queue.length }} 题 · {{ qtypeLabel(cur.qtype) }}<template v-if="redoingWrong"> · 错题重做</template></p>
          <button type="button" class="pill small" :disabled="idx + 1 >= queue.length" @click="go(idx + 1)">下一题 →</button>
        </div>
        <p v-if="cur.material" class="q-material">{{ cur.material }}</p>
        <p class="q-stem">{{ cur.stem }}</p>
        <p v-if="cur.basis?.label" class="hint">{{ cur.basis.label }}</p>
        <img v-if="cur.stem_image" class="q-img" :src="cur.stem_image" alt="" />
        <div v-if="cur.qtype === 'single' || cur.qtype === 'multiple'" class="opts">
          <button v-for="o in cur.options || []" :key="o.key" type="button" class="opt"
            :class="{ picked: picked.includes(o.key), right: result && answerKeys.includes(o.key), wrong: result && picked.includes(o.key) && !answerKeys.includes(o.key) }"
            :disabled="!!result" @click="togglePick(o.key)">
            <b>{{ o.key }}</b><span>{{ o.text }}</span>
          </button>
        </div>
        <input v-else-if="cur.qtype === 'blank'" v-model="text" class="q-input" aria-label="填你的答案" placeholder="填你的答案" :disabled="!!result" @keyup.enter="submit" />
        <div v-else-if="cur.qtype === 'judge'" class="opts">
          <button type="button" class="opt" :class="{ picked: judgePick === true, right: result && result.answer === true, wrong: result && judgePick === true && result.answer !== true }" :disabled="!!result" @click="judgePick = true"><b>对</b><span>这句话对</span></button>
          <button type="button" class="opt" :class="{ picked: judgePick === false, right: result && result.answer === false, wrong: result && judgePick === false && result.answer !== false }" :disabled="!!result" @click="judgePick = false"><b>错</b><span>这句话错</span></button>
        </div>
        <template v-else>
          <textarea v-model="text" class="q-textarea" rows="5" aria-label="写你的答案" placeholder="写你的答案，写完让 AI 按评分标准逐点判；也可以先看参考答案自评" :disabled="!!result" />
          <div v-if="!result" class="row-acts wrap">
            <button type="button" class="pill primary" :disabled="submitting || !text.trim()" @click="submitAiGrade">{{ submitting ? 'AI 判分中…' : '交卷，AI 判分' }}</button>
            <button type="button" class="pill" @click="openRubric(cur)">评分标准</button>
            <button v-if="!showAnswer" type="button" class="pill" @click="showAnswer = true">看参考答案自评</button>
          </div>
          <p v-if="!text.trim() && !result" class="hint">写了答案才能 AI 判分；没确认评分标准时 AI 不会黑箱给分，会先把标准给你确认。</p>
          <p v-if="showAnswer" class="q-answer">参考答案：{{ formatAnswer(cur.qtype, cur.answer) }}</p>
          <div v-if="showAnswer && !result" class="row-acts">
            <button type="button" class="pill primary" :disabled="submitting" @click="submitEssay(true)">我答对了</button>
            <button type="button" class="pill" :disabled="submitting" @click="submitEssay(false)">没答对</button>
          </div>
        </template>
        <div v-if="result" class="result" :class="{ ok: result.correct, bad: result.correct === false }">
          <b>{{ result.correct === null || result.correct === undefined ? '已交卷，还没判分' : (result.correct ? '答对了' : '答错了') }}</b>
          <span v-if="result.ai_score != null">AI 判分：{{ result.ai_score }} 分<span v-if="result.grading?.earned_score != null">（{{ result.grading.earned_score }} / {{ result.grading.full_score }}）</span></span>
          <span v-if="result.ai_comment" class="result-exp">AI 评语：{{ result.ai_comment }}</span>
          <template v-if="result.grading?.points?.length">
            <span v-for="(pt, pi) in result.grading.points" :key="pi" class="result-exp">{{ pt.text }}：{{ pt.earned ?? pt.score ?? 0 }} 分{{ pt.note ? ' · ' + pt.note : '' }}</span>
          </template>
          <template v-if="result.grading?.status === 'rubric_required'">
            <span class="result-exp">这道题还没有确认过的评分标准，AI 先拟了一份（下面），你确认后才按它逐点打分，不黑箱给分。</span>
            <span v-for="(pt, pi) in (result.grading.rubric?.points || [])" :key="'r' + pi" class="result-exp">{{ pi + 1 }}. {{ pt.text }}（{{ pt.score }} 分）</span>
            <button type="button" class="pill primary" :disabled="rubricBusy" @click="confirmRubricAndGrade">{{ rubricBusy ? '确认并打分中…' : '就按这份标准打分' }}</button>
          </template>
          <span>正确答案：{{ formatAnswer(cur.qtype, result.answer) }}</span>
          <div v-if="result.explanation" class="result-exp-block">
            <span class="result-exp-label">解析</span>
            <span class="result-exp">{{ result.explanation }}</span>
          </div>
          <div class="row-acts wrap">
            <button v-if="cur.source_quote" type="button" class="pill" @click="quoteOpen = true">原文依据</button>
            <button v-if="isSubjective(cur.qtype)" type="button" class="pill" @click="openRubric(cur)">评分标准</button>
            <button type="button" class="pill" @click="askAi(cur)">问 AI 这道题</button>
            <button type="button" class="pill primary" @click="next">{{ idx + 1 < queue.length ? '下一题' : '练完了，看成绩' }}</button>
          </div>
        </div>
        <div v-if="quoteOpen && cur.source_quote" class="quote-overlay" role="dialog" aria-modal="true" aria-label="原文依据" @click.self="quoteOpen = false">
          <div class="quote-panel" v-trap="() => quoteOpen = false">
            <div class="quote-head">
              <b>原文依据</b>
              <span class="row-acts">
                <button type="button" class="pill small" aria-label="缩小原文" @click="quoteZoom = Math.max(14, quoteZoom - 2)">A-</button>
                <button type="button" class="pill small" aria-label="放大原文" @click="quoteZoom = Math.min(28, quoteZoom + 2)">A+</button>
                <button type="button" class="pill small" @click="quoteOpen = false">关掉，回到这道题</button>
              </span>
            </div>
            <p class="quote-body" :style="{ fontSize: quoteZoom + 'px' }"><mark>{{ cur.source_quote }}</mark></p>
            <p v-if="cur.knowledge_tag" class="hint">知识点：{{ cur.knowledge_tag }}</p>
          </div>
        </div>
        <div v-if="rubricOpen" class="quote-overlay" role="dialog" aria-modal="true" aria-label="评分标准" @click.self="rubricOpen = false">
          <div class="quote-panel" v-trap="() => rubricOpen = false">
            <div class="quote-head"><b>评分标准</b>
              <button type="button" class="pill small" @click="rubricOpen = false">关掉，回到这道题</button></div>
            <p v-if="rubricLoading" class="hint">加载中…</p>
            <p v-else-if="rubricError" class="err">{{ rubricError }} <button type="button" class="pill small" @click="openRubric(cur)">重试</button></p>
            <template v-else>
              <template v-if="rubricConfirmed">
                <p class="hint">已确认，AI 打分按这份逐点给分：</p>
                <p v-for="(pt, pi) in rubricConfirmed.points" :key="'c' + pi" class="quote-body">{{ pi + 1 }}. {{ pt.text }}（{{ pt.score }} 分）</p>
              </template>
              <template v-else-if="rubricDraft">
                <p class="hint">草稿还没确认，确认后才生效打分：</p>
                <p v-for="(pt, pi) in rubricDraft.points" :key="'d' + pi" class="quote-body">{{ pi + 1 }}. {{ pt.text }}（{{ pt.score }} 分）</p>
                <button type="button" class="pill primary" :disabled="rubricBusy" @click="confirmRubricOnly">{{ rubricBusy ? '确认中…' : '确认这份标准' }}</button>
              </template>
              <p v-else class="hint">这道题还没有评分标准。让 AI 按题目和参考答案拟一份，或粘贴/上传你自己的，确认后生效。</p>
              <div class="row-acts wrap">
                <button type="button" class="pill" :disabled="rubricBusy" @click="generateRubric">{{ rubricBusy ? '处理中…' : '让 AI 拟一份' }}</button>
                <label class="pill file-pill">上传标准文件<input type="file" accept=".pdf,.doc,.docx,.ppt,.pptx,.txt,.md,image/*" hidden @change="uploadRubricFile" /></label>
              </div>
              <textarea v-model="rubricPaste" class="q-textarea" rows="3" aria-label="粘贴评分标准文本" placeholder="或把评分标准粘贴到这里，再点识别" />
              <button type="button" class="pill" :disabled="rubricBusy || !rubricPaste.trim()" @click="uploadRubricText">识别粘贴的标准</button>
            </template>
          </div>
        </div>
        <button v-if="!result && !isSubjective(cur.qtype)" type="button" class="pill primary submit" :disabled="submitting" @click="submit">{{ submitting ? '提交中…' : '提交' }}</button>
      </template>
      <div v-else class="done">
        <p>这一轮到头了：答对 {{ rightCount }} 题，已答 {{ answeredCount }} / {{ queue.length }} 题<template v-if="answeredCount < queue.length">，还有 {{ queue.length - answeredCount }} 题没答</template>。</p>
        <div class="row-acts" style="justify-content:center">
          <button v-if="answeredCount < queue.length" type="button" class="pill primary" @click="goFirstUnanswered">回到没答的题</button>
          <button v-if="redoingWrong" type="button" class="pill primary" @click="backToWrong">回到错题本</button>
          <button type="button" class="pill" :class="{ primary: answeredCount >= queue.length && !redoingWrong }" @click="loadPractice">再抽一轮</button>
        </div>
      </div>
    </template>

    <template v-else-if="tab === 'history'">
      <template v-if="histDetail">
        <button type="button" class="pill" @click="histDetail = null">← 回到考试记录</button>
        <p class="q-progress">{{ sessionWhen(histDetail) }} · {{ sessionSummary(histDetail) }}</p>
        <EmptyState v-if="!histItems.length" icon="target" title="这场没有作答记录" text="交卷时没答的题不会留作答" />
        <div v-for="(it, i) in histItems" :key="it.attempt_id" class="hist-item">
          <p class="q-progress">第 {{ i + 1 }} 题 · {{ qtypeLabel(it.qtype) }} · {{ verdictLabel(it) }}</p>
          <p class="q-stem">{{ it.stem || '这道题已经被删了，作答还留着' }}</p>
          <p v-for="o in it.options || []" :key="o.key" class="hist-opt"><b>{{ o.key }}</b> {{ o.text }}</p>
          <p>你的作答：{{ givenLabel(it) }}</p>
          <p>正确答案：{{ formatAnswer(it.qtype, it.answer) }}</p>
          <p v-if="it.ai_score != null">AI 判分：{{ it.ai_score }} 分</p>
          <p v-if="it.ai_comment" class="result-exp">AI 评语：{{ it.ai_comment }}</p>
          <p v-if="it.explanation" class="result-exp">解析：{{ it.explanation }}</p>
          <p v-if="inkNote(it)" class="hint">{{ inkNote(it) }}</p>
          <button type="button" class="pill small" @click="askAi(it)">问 AI 这道题</button>
        </div>
      </template>
      <template v-else>
        <div v-if="histError" class="done">
          <p>{{ histError }}</p>
          <button type="button" class="pill primary" @click="loadHistory">重试</button>
        </div>
        <EmptyState v-else-if="!sessions.length" icon="target" title="还没有考试记录"
          text="在 App 里考完一场交卷后，这里就能回看每一场" />
        <button v-for="s in sessions" :key="s.session_id" type="button" class="hist-row" @click="openSession(s)">
          <span class="hist-when">{{ sessionWhen(s) }}</span>
          <span>{{ sessionSummary(s) }}</span>
        </button>
      </template>
    </template>

    <template v-else-if="tab === 'generate'">
      <p class="gen-steps" aria-label="出题步骤">
        <b :class="{ on: genStep === 1 }">第 1 步 · 选范围</b><span aria-hidden="true">→</span>
        <b :class="{ on: genStep === 2 }">第 2 步 · 定题型和数量</b>
      </p>
      <div v-if="genStep === 1" class="seg small-seg" role="tablist" aria-label="出题方式">
        <button type="button" :class="{ on: genMode === 'notes' }" @click="genMode = 'notes'; genStep = 1; loadGenNotes()">按笔记出题</button>
        <button type="button" :class="{ on: genMode === 'topic' }" @click="genMode = 'topic'; genStep = 1">按主题出题</button>
      </div>
      <div class="form-col wide">
        <template v-if="genStep === 1">
        <template v-if="genMode === 'notes'">
          <label>选笔记（可多选，最多选 10 篇，已选 {{ pickedNotes.length }} 篇）
            <input v-model="noteQuery" aria-label="搜笔记标题" placeholder="搜笔记标题" /></label>
          <div v-if="pickedNoteChips.length" class="chips picked-chips" aria-label="已选笔记">
            <button v-for="n in pickedNoteChips" :key="n.id" type="button" class="chip on"
              :aria-label="'取消选择 ' + (n.title || '无标题')" @click="toggleNote(n.id)">{{ n.title || '无标题' }} ×</button>
          </div>
          <p v-if="notesLoading" class="hint">你的笔记加载中…</p>
          <p v-else-if="notesError" class="err">{{ notesError }}，没加载出来不代表没有笔记。 <button type="button" class="pill small" @click="loadGenNotes(true)">重试</button></p>
          <p v-else-if="!genNotes.length" class="hint">你还没有笔记，先写一篇，或改按主题出题。</p>
          <p v-else-if="!filteredNotes.length" class="hint">没有标题含「{{ noteQuery }}」的笔记，换个词或清空搜索。</p>
          <div v-else class="note-pick">
            <label v-for="n in filteredNotes" :key="n.id" class="note-row">
              <input type="checkbox" :checked="pickedNotes.includes(n.id)" :disabled="!pickedNotes.includes(n.id) && pickedNotes.length >= 10" @change="toggleNote(n.id)" />
              <span>{{ n.title || '无标题' }}</span>
            </label>
          </div>
          <p v-if="pickedNotes.length >= 10" class="hint">已选满 10 篇，要加别的先取消一篇。</p>
        </template>
        <template v-else>
          <label>主题 / 知识点<input v-model="genTopic" maxlength="60" aria-label="如 二次函数顶点式" placeholder="如 二次函数顶点式" /></label>
          <label>搜索范围
            <select v-model="genScope" aria-label="搜索范围" @change="onScopeChange">
              <option value="unlimited">不限范围（用模型知识，无原文依据）</option>
              <option value="my_notes">只在我的笔记里找依据</option>
              <option value="folder">只在某个文件夹里找依据</option>
              <option value="series">只在某个合集里找依据</option>
            </select></label>
          <p v-if="genScope === 'my_notes'" class="hint">在你的笔记里按主题找相关内容作依据；找不到会明说，不会偷偷用模型知识冒充。</p>
          <template v-if="genScope === 'folder' || genScope === 'series'">
            <div v-if="genScope === 'series'" class="seg small-seg" role="tablist" aria-label="合集来源">
              <button type="button" :class="{ on: seriesSource === 'mine' }" @click="setSeriesSource('mine')">我的合集</button>
              <button type="button" :class="{ on: seriesSource === 'public' }" @click="setSeriesSource('public')">公开合集</button>
            </div>
            <label v-if="genScope === 'series' && seriesSource === 'public'">挑一个公开合集
              <span class="scope-search"><input v-model="pubQuery" aria-label="搜公开合集名或作者"
                placeholder="搜公开合集名或作者" @keyup.enter="loadScopeList(true)" />
              <button type="button" class="pill small" :disabled="scopeLoading" @click="loadScopeList(true)">搜索</button></span></label>
            <label v-else>{{ genScope === 'folder' ? '挑一个文件夹（含子文件夹）' : '挑一个你的合集' }}
              <input v-model="scopeQuery" :aria-label="genScope === 'folder' ? '搜文件夹名' : '搜合集名'"
                :placeholder="genScope === 'folder' ? '搜文件夹名' : '搜合集名'" /></label>
            <p v-if="scopeLoading" class="hint">{{ genScope === 'folder' ? '文件夹' : '合集' }}加载中…</p>
            <p v-else-if="scopeError" class="err">{{ scopeError }}，没加载出来不代表没有。 <button type="button" class="pill small" @click="loadScopeList(true)">重试</button></p>
            <p v-else-if="!scopeItems.length && genScope === 'series' && seriesSource === 'public'" class="hint">{{ pubSearched ? '没有找到公开合集「' + pubSearched + '」，换个词再搜；私密合集不会出现在这里。' : '还没有公开合集可挑，换个搜索范围试试。' }}</p>
            <p v-else-if="!scopeItems.length" class="hint">{{ genScope === 'folder' ? '你还没有文件夹，先去书房建一个，或换个搜索范围。' : '你还没有合集，先去合集页建一个，或切到公开合集挑别人的。' }}</p>
            <p v-else-if="!filteredScopeItems.length" class="hint">没有名字含「{{ scopeQuery }}」的{{ genScope === 'folder' ? '文件夹' : '合集' }}，换个词或清空搜索。</p>
            <div v-else class="note-pick" role="radiogroup" :aria-label="genScope === 'folder' ? '选文件夹' : '选合集'">
              <label v-for="it in filteredScopeItems" :key="it.id" class="note-row">
                <input v-if="genScope === 'folder'" type="radio" name="gen-folder" :value="it.id" v-model.number="genFolderId" />
                <input v-else type="radio" name="gen-series" :value="it.id" v-model.number="genSeriesId" />
                <span :style="it.depth ? { paddingLeft: it.depth * 16 + 'px' } : null">{{ it.name }}<span v-if="it.meta" class="scope-meta"> · {{ it.meta }}</span></span>
              </label>
            </div>
            <p class="hint">只在这个{{ genScope === 'folder' ? '文件夹' : '合集' }}里按主题找依据；找不到会明说，不会偷偷扩大范围或用模型知识冒充。<template v-if="genScope === 'series' && seriesSource === 'public'">公开合集只用它的公开章节，私密章节不会进依据。</template></p>
          </template>
        </template>
        </template>
        <template v-if="genStep === 2">
        <p class="gen-src">{{ genSourceText }}<button type="button" class="link-btn" @click="genStep = 1">改范围</button></p>
        <label>补充描述（可空，最多 500 字）
          <textarea v-model="genDesc" rows="2" maxlength="500" aria-label="如 只考顶点式，避开交点式" placeholder="如 只考顶点式，避开交点式，多出易错点" /></label>
        <div class="field-block">
          <span class="field-label">题型（可多选，至少选一种）</span>
          <div class="chips">
            <button v-for="t in ALL_QTYPES" :key="t" type="button" class="chip" :class="{ on: genQtypes.includes(t) }" :aria-pressed="genQtypes.includes(t)" @click="toggleQtype(t)">{{ qtypeLabel(t) }}</button>
          </div>
        </div>
        <div class="form-row2">
          <label>出几道
            <select v-model.number="genCount"><option v-for="n in [3, 5, 10, 20]" :key="n" :value="n">{{ n }} 道</option></select>
          </label>
          <label>难度
            <select v-model.number="genDifficulty" aria-label="难度">
              <option :value="0">不限</option><option v-for="n in [1, 2, 3, 4, 5]" :key="n" :value="n">{{ n }}{{ n === 1 ? '（最简单）' : n === 5 ? '（最难）' : '' }}</option>
            </select></label>
        </div>
        <p v-if="!genQtypes.length" class="hint">至少选一种题型才能出题。草稿先给你看，确认才入库。</p>
        </template>
        <div class="gen-sticky">
          <template v-if="genStep === 1">
            <span class="gen-summary">{{ genStep1Hint }}</span>
            <button type="button" class="pill primary submit" :disabled="!genStep1Ready" @click="genStep = 2">下一步</button>
          </template>
          <template v-else>
            <button type="button" class="pill" @click="genStep = 1">上一步</button>
            <span class="gen-summary">{{ genSummary }}</span>
            <button type="button" class="pill primary submit" :disabled="generating || !genQtypes.length" @click="generate">
              {{ generating ? 'AI 出题中…' : '让 AI 出题' }}</button>
          </template>
        </div>
      </div>
      <p v-if="genError && !drafts.length" class="err">{{ genError }}</p>
      <template v-if="drafts.length">
        <p class="hint">{{ genBasis }}</p>
        <div class="q-nav">
          <button type="button" class="pill small" :disabled="draftIdx === 0" @click="draftIdx -= 1">← 上一题</button>
          <p class="q-progress">草稿第 {{ draftIdx + 1 }} / {{ drafts.length }} 道 · 还没入库 · 已勾选 {{ draftPicked.length }} 道</p>
          <button type="button" class="pill small" :disabled="draftIdx + 1 >= drafts.length" @click="draftIdx += 1">下一题 →</button>
        </div>
        <div v-if="drafts[draftIdx]" class="draft-one">
          <p class="q-stem"><span class="q-tag">{{ qtypeLabel(drafts[draftIdx].qtype) }}</span> {{ drafts[draftIdx].stem }}</p>
          <p v-if="drafts[draftIdx].material" class="q-material">{{ drafts[draftIdx].material }}</p>
          <p v-for="o in drafts[draftIdx].options || []" :key="o.key" class="draft-opt"><b>{{ o.key }}</b> {{ o.text }}</p>
          <div class="result-exp-block">
            <span class="result-exp-label">答案与解析</span>
            <span class="draft-ans">答案：{{ formatAnswer(drafts[draftIdx].qtype, drafts[draftIdx].answer) }}</span>
            <span v-if="drafts[draftIdx].explanation" class="draft-exp">解析：{{ drafts[draftIdx].explanation }}</span>
            <span v-if="drafts[draftIdx].source_quote" class="draft-exp">原文依据：{{ drafts[draftIdx].source_quote }}</span>
            <span v-if="drafts[draftIdx].source_note_title" class="draft-exp">出自《{{ drafts[draftIdx].source_note_title }}》</span>
          </div>
          <div class="row-acts wrap">
            <label class="keep-check"><input type="checkbox" :checked="draftPicked.includes(draftIdx) || draftSaved.includes(draftIdx)" :disabled="draftSaved.includes(draftIdx)" @change="toggleDraft(draftIdx)" /> {{ draftSaved.includes(draftIdx) ? '已入库' : '这道留下' }}</label>
            <button type="button" class="pill small" @click="askAi(drafts[draftIdx])">问 AI 这道题</button>
          </div>
        </div>
        <p v-if="genError" class="err">{{ genError }}</p>
        <button type="button" class="pill primary submit" :disabled="savingDrafts || !draftPicked.length" @click="saveDrafts">
          {{ savingDrafts ? '入库中…' : `确认入库（${draftPicked.length} 道）` }}</button>
      </template>
    </template>

    <template v-else>
      <div v-if="tab === 'wrong'" class="chips">
        <select v-model="wrongStatus" aria-label="错题状态" @change="refilterWrong">
          <option value="all">全部错题</option><option value="due">到期该重做</option><option value="upcoming">还没到期</option>
        </select>
        <select v-model="wrongQtype" aria-label="题型" @change="refilterWrong">
          <option value="">全部题型</option>
          <option v-for="t in ALL_QTYPES" :key="t" :value="t">{{ qtypeLabel(t) }}</option>
        </select>
      </div>
      <EmptyState v-if="!items.length" icon="target" :title="tab === 'wrong' ? '错题本是空的' : '还没有题目'"
        :text="tab === 'wrong' ? (wrongStatus !== 'all' || wrongQtype ? '这个筛选下没有错题，换个筛选看看' : '答错的题会自动收进来，练到掌握就消失') : '按主题让 AI 出几道，确认入库后这里就能看到'"
        :cta-text="tab === 'wrong' ? '去抽题练习' : '去 AI 出题'"
        @cta="switchTab(tab === 'wrong' ? 'practice' : 'generate')" />
      <div v-for="q in items" :key="q.id" class="q-row">
        <span class="q-tag">{{ qtypeLabel(q.qtype) }}</span>
        <span class="q-row-stem">{{ q.stem }}</span>
        <template v-if="tab === 'wrong'">
          <button type="button" class="pill small primary" @click="redoWrong(q)">重做</button>
          <button type="button" class="pill small" :disabled="busyId === q.id" @click="wrongAction(q, 'mastered')">标掌握</button>
          <button type="button" class="pill small" :disabled="busyId === q.id" @click="wrongAction(q, 'remove')">移出</button>
          <button type="button" class="pill small" :disabled="busyId === q.id" @click="deleteWrong(q)">删除</button>
        </template>
      </div>
      <p v-if="moreError" class="err">{{ moreError }} <button type="button" class="pill small" @click="loadMore">重试</button></p>
      <button v-else-if="hasMore" type="button" class="pill more" :disabled="loadingMore" @click="loadMore">
        {{ loadingMore ? '加载中…' : '加载更多' }}</button>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { confirmDialog } from '@/utils/confirm.js'
import { useRoute } from 'vue-router'
import toast from '@/utils/toast.js'
import api from '@/utils/api.js'
import { qtypeLabel, formatAnswer, buildGiven, SUBJECTIVE_QTYPES } from '@/utils/webSync2.js'
import { useRouter } from 'vue-router'
import { normalizeSessions, sessionSummary, sessionWhen, normalizeDetailItems, verdictLabel, givenLabel, inkNote, examHistoryErrorMsg } from '@/utils/webExamHistory.js'
import EmptyState from '@/components/EmptyState.vue'
import { flattenFolders } from '@/utils/webMcpScope.js'

const route = useRoute()
const router = useRouter()
const ALL_QTYPES = ['single', 'multiple', 'blank', 'judge', ...SUBJECTIVE_QTYPES]
const isSubjective = t => SUBJECTIVE_QTYPES.includes(t)
const tab = ref(['practice', 'mine', 'wrong', 'history', 'generate'].includes(route.query.tab) ? route.query.tab : 'practice')
const loading = ref(true)
const items = ref([])
const page = ref(1)
const hasMore = ref(false)
const queue = ref([])
const idx = ref(0)
// 每题作答单独存：横向翻上一题/下一题、看依据回来，都保留原样
const answers = ref({})
const blankAnswer = () => ({ picked: [], text: '', result: null, showAnswer: false, judge: null })
const curAns = computed(() => answers.value[idx.value] || blankAnswer())
const picked = computed({ get: () => curAns.value.picked, set: v => { ensureAns().picked = v } })
const text = computed({ get: () => curAns.value.text, set: v => { ensureAns().text = v } })
const result = computed({ get: () => curAns.value.result, set: v => { ensureAns().result = v } })
const showAnswer = computed({ get: () => curAns.value.showAnswer, set: v => { ensureAns().showAnswer = v } })
const judgePick = computed({ get: () => curAns.value.judge, set: v => { ensureAns().judge = v } })
function ensureAns() {
  if (!answers.value[idx.value]) answers.value[idx.value] = blankAnswer()
  return answers.value[idx.value]
}
const quoteOpen = ref(false)
const quoteZoom = ref(17)
// 答对/已答都从每题作答现算：AI 补打分、翻回去改判都不会重复计数
const answeredCount = computed(() => Object.values(answers.value).filter(a => a.result).length)
const rightCount = computed(() => Object.values(answers.value).filter(a => a.result?.correct).length)
function goFirstUnanswered() {
  const i = queue.value.findIndex((_, k) => !answers.value[k]?.result)
  if (i >= 0) go(i)
}
const sessions = ref([])
const histDetail = ref(null)
const histItems = ref([])
const histError = ref('')
const loadError = ref('')
const submitting = ref(false)
const loadingMore = ref(false)
const moreError = ref('')
const busyId = ref(null)
const wrongStatus = ref('all')
const wrongQtype = ref('')
const genStep = ref(1)
const genTopic = ref('')
const genMode = ref('notes')
const genNotes = ref([])
const noteQuery = ref('')
const pickedNotes = ref([])
const notesLoading = ref(false)
const notesError = ref('')
const genDesc = ref('')
const genScope = ref('unlimited')
// 文件夹/合集范围（后端 scope=folder/series 单选契约）：列表懒加载、可搜、
// 单选挑一个；没挑不许出题，加载失败明说可重试，不装空。
const genFolderId = ref(null)
const genSeriesId = ref(null)
const scopeQuery = ref('')
const scopeFolders = ref(null)
const scopeSeries = ref(null)
// 公开合集（别人的也能挑）：走 /series?q= 服务端搜索，后端只回有公开
// 章节的合集，私密合集/私密章节不进结果；出题依据同样只取公开章节。
const seriesSource = ref('mine')
const scopePublic = ref(null)
const pubQuery = ref('')
const pubSearched = ref('')
let scopeSeq = 0
const scopeLoading = ref(false)
const scopeError = ref('')
const scopeItems = computed(() => (genScope.value === 'folder' ? scopeFolders.value
  : seriesSource.value === 'public' ? scopePublic.value : scopeSeries.value) || [])
const filteredScopeItems = computed(() => {
  if (genScope.value === 'series' && seriesSource.value === 'public') return scopeItems.value
  const kw = scopeQuery.value.trim().toLowerCase()
  return scopeItems.value.filter(it => !kw || it.name.toLowerCase().includes(kw))
})
function setSeriesSource(src) {
  if (seriesSource.value === src) return
  seriesSource.value = src
  genSeriesId.value = null
  scopeError.value = ''
  loadScopeList()
}
const scopeReady = computed(() =>
  genScope.value === 'folder' ? genFolderId.value != null
    : genScope.value === 'series' ? genSeriesId.value != null : true)
function onScopeChange() {
  scopeQuery.value = ''
  if (genScope.value === 'folder' || genScope.value === 'series') loadScopeList()
}
async function loadScopeList(force = false) {
  const kind = genScope.value
  if (kind !== 'folder' && kind !== 'series') return
  const isPublic = kind === 'series' && seriesSource.value === 'public'
  if (!force && !scopeError.value &&
      (kind === 'folder' ? scopeFolders.value
        : isPublic ? scopePublic.value : scopeSeries.value)) return
  const seq = ++scopeSeq
  scopeLoading.value = true; scopeError.value = ''
  try {
    if (kind === 'folder') {
      const r = await api.get('/folders')
      if (seq !== scopeSeq) return
      scopeFolders.value = flattenFolders(Array.isArray(r.data) ? r.data : r.data?.folders || [])
    } else if (isPublic) {
      const q = pubQuery.value.trim()
      const r = await api.get('/series', { params: { q: q, limit: 20, page: 1 } })
      if (seq !== scopeSeq) return
      const items = r.data.data?.items || r.data?.items || []
      pubSearched.value = q
      scopePublic.value = items.map(s => ({
        id: s.id, name: s.title || '无标题合集', depth: 0,
        meta: [s.author_nickname || s.author_username || '',
          s.chapter_count != null ? `${s.chapter_count} 篇公开章节` : '']
          .filter(Boolean).join(' · '),
      }))
    } else {
      const r = await api.get('/series/mine', { params: { limit: 100, page: 1 } })
      if (seq !== scopeSeq) return
      const items = r.data.data?.items || r.data?.items || []
      scopeSeries.value = items.map(s => ({
        id: s.id, name: s.title || '无标题合集', depth: 0,
        meta: (s.chapter_count ?? s.item_count) != null ? `${s.chapter_count ?? s.item_count} 篇` : '',
      }))
    }
  } catch (e) {
    if (seq !== scopeSeq) return
    scopeError.value = errMsg(e, kind === 'folder' ? '文件夹没加载出来' : isPublic ? '公开合集没搜出来' : '合集没加载出来')
  }
  if (seq === scopeSeq) scopeLoading.value = false
}
const genDifficulty = ref(0)
const genQtypes = ref(['single', 'blank'])
const genBasis = ref('')
const draftIdx = ref(0)
const pickedNoteChips = computed(() =>
  pickedNotes.value.map(id => genNotes.value.find(n => n.id === id)).filter(Boolean))
const filteredNotes = computed(() => {
  const kw = noteQuery.value.trim().toLowerCase()
  return genNotes.value.filter(n => !kw || (n.title || '').toLowerCase().includes(kw))
})
const genCount = ref(5)
// 分步（2026-12-30 yao 定）：先选范围点下一步，再定题型/数量/难度；
// 第一步没选好不许进下一步，差什么在钉底栏说清
const genStep1Ready = computed(() => genMode.value === 'notes'
  ? pickedNotes.value.length > 0
  : !!genTopic.value.trim() && scopeReady.value)
const genStep1Hint = computed(() => {
  if (genMode.value === 'notes')
    return pickedNotes.value.length ? `已选 ${pickedNotes.value.length} 篇笔记` : '先选至少一篇笔记，再点下一步'
  if (!genTopic.value.trim()) return '先写个主题，再点下一步'
  if (!scopeReady.value) return `先挑一个${genScope.value === 'folder' ? '文件夹' : '合集'}，再点下一步`
  return `主题「${genTopic.value.trim()}」`
})
const genSourceText = computed(() => genMode.value === 'notes'
  ? `按 ${pickedNotes.value.length} 篇笔记出题`
  : `按主题「${genTopic.value.trim()}」出题`)
// 钉底栏摘要：滑到哪都看得见选了什么、还差什么
const genSummary = computed(() => {
  const src = genMode.value === 'notes'
    ? (pickedNotes.value.length ? `已选 ${pickedNotes.value.length} 篇笔记` : '还没选笔记')
    : (genTopic.value.trim() ? `主题「${genTopic.value.trim()}」` : '还没写主题')
  const qt = genQtypes.value.length ? `${genQtypes.value.length} 种题型` : '还没选题型'
  return `${src} · ${qt} · ${genCount.value} 道`
})
const generating = ref(false)
const drafts = ref([])
const draftPicked = ref([])
const draftSaved = ref([]) // 部分入库成功后已入库的草稿下标，不可再勾防重复
const savingDrafts = ref(false)
const genError = ref('')
const cur = computed(() => queue.value[idx.value] || {})
const answerKeys = computed(() => Array.isArray(result.value?.answer) ? result.value.answer : [result.value?.answer])
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d

async function loadPractice() {
  loading.value = true; loadError.value = ''
  try {
    const r = await api.get('/questions/draw', { params: { count: 10 } })
    queue.value = r.data.data?.items || []
    idx.value = 0; answers.value = {}; quoteOpen.value = false
    redoingWrong.value = false; savedPractice.value = null
  } catch (e) { loadError.value = errMsg(e, '抽题失败') }
  loading.value = false
}
async function loadList(more = false) {
  if (!more) { loading.value = true; loadError.value = '' }
  try {
    const path = tab.value === 'wrong' ? '/questions/wrong-book' : '/questions'
    const params = { page: more ? page.value + 1 : 1, limit: 20 }
    if (tab.value === 'wrong') {
      params.status = wrongStatus.value
      if (wrongQtype.value) params.qtype = wrongQtype.value
    }
    const r = await api.get(path, { params })
    const got = r.data.data?.items || []
    items.value = more ? [...items.value, ...got] : got
    if (more) page.value += 1; else page.value = 1
    hasMore.value = !!r.data.data?.has_more
    moreError.value = ''
  } catch (e) {
    if (more) moreError.value = errMsg(e, '更多题目没加载出来，已看到的还在')
    else loadError.value = errMsg(e, '题目加载失败')
  }
  loading.value = false; loadingMore.value = false
}
function refilterWrong() { loadList() }
function switchTab(t, fromRoute = false) {
  tab.value = t; page.value = 1; histDetail.value = null; loadError.value = ''
  // tab 进 URL：刷新/分享/从学习页深链进来都落在同一页
  if (!fromRoute && route.query.tab !== t)
    router.replace({ path: route.path, query: { ...route.query, tab: t } }).catch(() => {})
  // 切去别的 tab 再回来保留本轮队列与作答，不整轮重抽丢进度；
  // 只有没题可练（空队列）才重新抽，「再抽一轮」按钮照常重抽
  if (t === 'practice') { if (queue.value.length) { loading.value = false } else loadPractice() }
  else if (t === 'history') loadHistory()
  else if (t === 'generate') { loading.value = false; if (genMode.value === 'notes') loadGenNotes() }
  else loadList()
}
async function loadHistory() {
  loading.value = true; histError.value = ''
  try {
    const r = await api.get('/questions/exam-sessions')
    sessions.value = normalizeSessions(r.data.data)
  } catch (e) { histError.value = examHistoryErrorMsg(e?.response?.status, errMsg(e, '')) }
  loading.value = false
}
async function openSession(s) {
  loading.value = true
  try {
    const r = await api.get(`/questions/exam-sessions/${s.session_id}`)
    histDetail.value = { ...s, ...r.data.data }
    histItems.value = normalizeDetailItems(r.data.data)
  } catch (e) { toast.error(examHistoryErrorMsg(e?.response?.status, errMsg(e, ''))) }
  loading.value = false
}
function loadMore() { if (loadingMore.value) return; loadingMore.value = true; loadList(true) }
function go(i) { if (i >= 0 && i < queue.value.length) { idx.value = i; quoteOpen.value = false } }
function togglePick(k) {
  if (cur.value.qtype === 'single') picked.value = [k]
  else picked.value = picked.value.includes(k) ? picked.value.filter(x => x !== k) : [...picked.value, k]
}
async function postAttempt(body) {
  if (submitting.value || result.value) return
  submitting.value = true
  try {
    const r = await api.post(`/questions/${cur.value.id}/attempts`, body)
    result.value = r.data.data
  } catch (e) { toast.error(errMsg(e, '提交失败，答案还在，点一次重试')) }
  submitting.value = false
}
function submit() {
  if ((cur.value.qtype === 'single' || cur.value.qtype === 'multiple') && !picked.value.length) { toast.error('先选一个答案'); return }
  if (cur.value.qtype === 'blank' && !text.value.trim()) { toast.error('先填答案'); return }
  if (cur.value.qtype === 'judge' && judgePick.value === null) { toast.error('先选对还是错'); return }
  postAttempt(buildGiven(cur.value.qtype, { picked: cur.value.qtype === 'single' ? picked.value[0] : cur.value.qtype === 'judge' ? judgePick.value : picked.value, text: text.value }))
}
function submitAiGrade() {
  if (!text.value.trim()) { toast.error('先写你的答案'); return }
  postAttempt(buildGiven(cur.value.qtype, { text: text.value, aiGrade: true }))
}
function askAi(q) {
  const parts = ['我对这道题有疑问，请帮我核对题目、答案和解析对不对，错在哪：',
    `【${qtypeLabel(q.qtype)}】${q.stem || ''}`]
  if (q.material) parts.push('材料：' + q.material)
  for (const o of q.options || []) parts.push(`${o.key}. ${o.text}`)
  // 只有问的正是当前练习题时才回退到本轮判分结果，草稿/考试记录不串题
  const own = q.id != null && q.id === cur.value.id
  const ans = q.answer ?? (own ? result.value?.answer : null)
  if (ans != null && ans !== '') parts.push('给出的答案：' + formatAnswer(q.qtype, ans))
  const exp = q.explanation || (own ? result.value?.explanation : '')
  if (exp) parts.push('解析：' + exp)
  if (q.source_quote) parts.push('原文依据：' + q.source_quote)
  router.push('/zhiyu/ai?ask=' + encodeURIComponent(parts.join('\n')))
}
// ── 评分标准：看/生成/上传/确认，确认后给已交作答补打分 ──
const rubricOpen = ref(false)
const rubricLoading = ref(false)
const rubricError = ref('')
const rubricBusy = ref(false)
const rubricConfirmed = ref(null)
const rubricDraft = ref(null)
const rubricPaste = ref('')
async function openRubric(q) {
  rubricOpen.value = true; rubricLoading.value = true; rubricError.value = ''
  rubricPaste.value = ''; rubricConfirmed.value = null; rubricDraft.value = null
  try {
    const r = await api.get(`/questions/${q.id}/rubric`)
    rubricConfirmed.value = r.data.data?.confirmed || null
    rubricDraft.value = r.data.data?.draft || null
  } catch (e) { rubricError.value = errMsg(e, '评分标准没加载出来') }
  rubricLoading.value = false
}
async function generateRubric() {
  if (rubricBusy.value) return
  rubricBusy.value = true
  try {
    const r = await api.post(`/questions/${cur.value.id}/rubric/generate`, {})
    rubricDraft.value = r.data.data
    toast.success('标准草稿拟好了，确认后才生效')
  } catch (e) { toast.error(errMsg(e, 'AI 没拟出标准，题目还在，再试一次')) }
  rubricBusy.value = false
}
async function uploadRubricText() {
  if (rubricBusy.value || !rubricPaste.value.trim()) return
  rubricBusy.value = true
  try {
    const r = await api.post(`/questions/${cur.value.id}/rubric/upload`, { text: rubricPaste.value.trim() })
    rubricDraft.value = r.data.data; rubricPaste.value = ''
    toast.success('识别成标准草稿了，确认后才生效')
  } catch (e) { toast.error(errMsg(e, '没识别出来，粘贴内容还在，改好再试')) }
  rubricBusy.value = false
}
async function uploadRubricFile(ev) {
  const f = ev.target.files?.[0]
  ev.target.value = ''
  if (!f || rubricBusy.value) return
  rubricBusy.value = true
  try {
    const fd = new FormData(); fd.append('file', f)
    const r = await api.post(`/questions/${cur.value.id}/rubric/upload`, fd)
    rubricDraft.value = r.data.data
    toast.success('文件识别成标准草稿了，确认后才生效')
  } catch (e) { toast.error(errMsg(e, '文件没识别出来，换一份清晰的或粘贴文本')) }
  rubricBusy.value = false
}
async function confirmRubricOnly() {
  if (rubricBusy.value || !rubricDraft.value?.id) return
  rubricBusy.value = true
  try {
    const r = await api.post(`/rubrics/${rubricDraft.value.id}/confirm`, {})
    rubricConfirmed.value = r.data.data; rubricDraft.value = null
    toast.success('评分标准已确认，之后 AI 按它打分')
  } catch (e) { toast.error(errMsg(e, '确认没成功，草稿还在，再点一次')) }
  rubricBusy.value = false
}
async function confirmRubricAndGrade() {
  const rid = result.value?.grading?.rubric?.id
  const aid = result.value?.attempt_id
  if (rubricBusy.value || !rid || !aid) { toast.error('标准草稿没生成出来，点「评分标准」重新拟一份'); return }
  rubricBusy.value = true
  try {
    await api.post(`/rubrics/${rid}/confirm`, {})
    const r = await api.post(`/questions/attempts/${aid}/ai-grade`, {})
    const d = r.data.data || {}
    result.value = { ...result.value, correct: d.correct ?? result.value.correct,
      ai_score: d.ai_score ?? d.earned_score ?? result.value.ai_score,
      ai_comment: d.ai_comment || d.grading?.comment || result.value.ai_comment,
      grading: d.grading || result.value.grading }
    toast.success('已按确认的标准打完分')
  } catch (e) { toast.error(errMsg(e, '打分没成功，作答还在，再点一次')) }
  rubricBusy.value = false
}
const submitEssay = (ok) => postAttempt(buildGiven(cur.value.qtype, { selfRated: ok, text: text.value }))
function next() { idx.value += 1; quoteOpen.value = false }
const savedPractice = ref(null) // 重做错题前本轮练习的队列/位置/作答
const redoingWrong = ref(false)
function redoWrong(q) {
  if (!redoingWrong.value && queue.value.length)
    savedPractice.value = { queue: queue.value, idx: idx.value, answers: answers.value }
  queue.value = [q]; idx.value = 0; answers.value = {}; quoteOpen.value = false
  redoingWrong.value = true
  tab.value = 'practice'; loadError.value = ''; loading.value = false
  if (route.query.tab !== 'practice')
    router.replace({ path: route.path, query: { ...route.query, tab: 'practice' } }).catch(() => {})
}
function backToWrong() {
  if (savedPractice.value) {
    queue.value = savedPractice.value.queue; idx.value = savedPractice.value.idx
    answers.value = savedPractice.value.answers; savedPractice.value = null
  }
  redoingWrong.value = false
  switchTab('wrong')
}
// 错题移出/删除后分页错位：不补位「加载更多」会跳过边界上那道题
async function backfillWrongAfterRemove() {
  if (!hasMore.value) return
  try {
    const params = { page: page.value, limit: 20, status: wrongStatus.value }
    if (wrongQtype.value) params.qtype = wrongQtype.value
    const r = await api.get('/questions/wrong-book', { params })
    const known = new Set(items.value.map(x => x.id))
    const fresh = (r.data.data?.items || []).filter(x => !known.has(x.id))
    if (fresh.length) items.value = [...items.value, ...fresh]
    hasMore.value = !!r.data.data?.has_more
  } catch { moreError.value = '移出后下一道没补上，点重试或重新进错题本' }
}
async function wrongAction(q, action) {
  busyId.value = q.id
  try {
    await api.post(`/questions/${q.id}/wrong-book/action`, { action })
    items.value = items.value.filter(x => x.id !== q.id)
    toast.success(action === 'mastered' ? '标为掌握，题还在题库里' : '已移出错题本，题还在题库里')
    backfillWrongAfterRemove()
  } catch (e) { toast.error(errMsg(e, '没成功，这道题还在错题本里')) }
  busyId.value = null
}
async function deleteWrong(q) {
  try {
    await confirmDialog('删除这道题？题和作答记录一起删，找不回来。只想移出错题本请点「移出」。', '确认删除',
      { confirmButtonText: '删除', cancelButtonText: '再想想', type: 'warning' })
  } catch { return }
  busyId.value = q.id
  try { await api.post(`/questions/${q.id}/wrong-book/action`, { action: 'delete' }); items.value = items.value.filter(x => x.id !== q.id); toast.success('这道题删掉了'); backfillWrongAfterRemove() }
  catch (e) { toast.error(errMsg(e, '删除失败，这道题还在')) }
  busyId.value = null
}
async function loadGenNotes(force = false) {
  if (notesLoading.value || (genNotes.value.length && !force && !notesError.value)) return
  notesLoading.value = true; notesError.value = ''
  try {
    const r = await api.get('/docs', { params: { scope: 'mine' } })
    genNotes.value = Array.isArray(r.data) ? r.data : (r.data?.items || [])
  } catch (e) { notesError.value = errMsg(e, '你的笔记没加载出来') }
  notesLoading.value = false
}
function toggleNote(id) {
  pickedNotes.value = pickedNotes.value.includes(id)
    ? pickedNotes.value.filter(x => x !== id)
    : [...pickedNotes.value, id].slice(0, 10)
}
function toggleQtype(t) {
  genQtypes.value = genQtypes.value.includes(t)
    ? genQtypes.value.filter(x => x !== t) : [...genQtypes.value, t]
}
function toggleDraft(i) {
  if (draftSaved.value.includes(i)) return
  draftPicked.value = draftPicked.value.includes(i)
    ? draftPicked.value.filter(x => x !== i) : [...draftPicked.value, i]
}
async function generate() {
  if (generating.value || !genQtypes.value.length) return
  if (genMode.value === 'notes' && !pickedNotes.value.length) return
  if (genMode.value === 'topic' && (!genTopic.value.trim() || !scopeReady.value)) return
  generating.value = true; genError.value = ''
  const body = { count: genCount.value, qtypes: [...genQtypes.value] }
  if (genDesc.value.trim()) body.description = genDesc.value.trim()
  if (genDifficulty.value) body.difficulty = genDifficulty.value
  if (genMode.value === 'notes') body.note_ids = [...pickedNotes.value]
  else {
    body.topic = genTopic.value.trim(); body.scope = genScope.value
    if (genScope.value === 'folder') body.folder_id = genFolderId.value
    if (genScope.value === 'series') body.series_id = genSeriesId.value
  }
  try {
    const r = await api.post('/questions/generate', body)
    const d = r.data.data || {}
    drafts.value = d.items || []
    draftSaved.value = []
    draftPicked.value = drafts.value.map((_, i) => i)
    draftIdx.value = 0
    const src = (d.sources || []).map(x => `《${x.title || '无标题'}》`).join('、')
    genBasis.value = d.basis === 'notes'
      ? `依据：你的笔记${src ? ' ' + src : ''}，逐题看过再勾选入库。`
      : '依据：按主题用模型知识出题，没有原文依据，答案请自己核对（可就题问 AI）。'
    if (!drafts.value.length) genError.value = 'AI 这次没出出能用的题，换个范围或再试一次'
  } catch (e) { genError.value = errMsg(e, 'AI 出题失败，填的都还在，点一次重试') }
  generating.value = false
}
async function saveDrafts() {
  if (savingDrafts.value || !draftPicked.value.length) return
  savingDrafts.value = true; genError.value = ''
  const picked = [...draftPicked.value].sort((a, b) => a - b)
  const failed = []
  let saved = 0
  for (const i of picked) {
    const d = drafts.value[i]
    try {
      await api.post('/questions', {
        stem: d.stem, qtype: d.qtype, options: d.options, answer: d.answer,
        explanation: d.explanation, source_quote: d.source_quote,
        material: d.material, grading_points: d.grading_points,
        source_kind: d.source_kind,
        source_anchor: d.source_anchor, knowledge_tag: d.knowledge_tag,
        difficulty: d.difficulty, source_type: d.source_type, source_id: d.source_id,
      })
      saved += 1; draftSaved.value = [...draftSaved.value, i]
    } catch { failed.push(i) }
  }
  if (saved) toast.success(`入库 ${saved} 道题`)
  if (failed.length) {
    genError.value = `${failed.length} 道没入库，草稿还留着，只重试没成的`
    draftPicked.value = failed
  } else {
    drafts.value = []; draftPicked.value = []; draftSaved.value = []
    switchTab('mine')
  }
  savingDrafts.value = false
}
// 横向一题一页：横滑或方向键翻题（作答按题保留，翻回来原样）；
// 打字、浮窗打开、非练习页时不抢手势/按键。
let swipeX = null
let swipeY = null
function swipeStart(e) {
  swipeX = e.changedTouches?.[0]?.clientX ?? null
  swipeY = e.changedTouches?.[0]?.clientY ?? null
}
function swipeEnd(e) {
  if (swipeX == null || tab.value !== 'practice' || quoteOpen.value || rubricOpen.value) { swipeX = null; swipeY = null; return }
  const dx = (e.changedTouches?.[0]?.clientX ?? swipeX) - swipeX
  const dy = (e.changedTouches?.[0]?.clientY ?? swipeY ?? 0) - (swipeY ?? 0)
  swipeX = null; swipeY = null
  // 斜着滑多半是滚页面看长题，不是翻题：横向必须明显压过纵向
  if (Math.abs(dx) < 56 || Math.abs(dx) < Math.abs(dy) * 1.5) return
  if (dx < 0) go(idx.value + 1); else go(idx.value - 1)
}
function onKey(e) {
  if (tab.value !== 'practice' || quoteOpen.value || rubricOpen.value) return
  const tag = e.target?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return
  if (e.key === 'ArrowRight') go(idx.value + 1)
  else if (e.key === 'ArrowLeft') go(idx.value - 1)
}
watch(() => route.query.tab, (t) => {
  if (['practice', 'mine', 'wrong', 'history', 'generate'].includes(t) && t !== tab.value)
    switchTab(t, true)
})
onMounted(() => { switchTab(tab.value); window.addEventListener('keydown', onKey) })
onUnmounted(() => window.removeEventListener('keydown', onKey))
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-width: 40px; min-height: 40px; }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 24px 0; color: var(--text2); }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; margin-bottom: 10px; flex-wrap: wrap; }
.seg button { border: none; background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 14px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.seg button.on { background: var(--brand-1); color: #fff; }
.q-progress { color: var(--text2); font-size: var(--fs-sm); margin: 0; }
.q-nav { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.q-nav .pill:disabled { opacity: .4; }
.result-exp-block { border-top: 1px dashed var(--border); padding-top: 8px; margin-top: 2px; display: flex; flex-direction: column; gap: 4px; }
.result-exp-label { font-size: var(--fs-xs); font-weight: var(--fw-xbold); letter-spacing: .2em; color: var(--text2); }
.quote-overlay { position: fixed; inset: 0; z-index: 60; background: rgba(0,0,0,.45); display: flex; align-items: center; justify-content: center; padding: 18px; box-sizing: border-box; }
.quote-panel { background: var(--card-bg, #fff); color: var(--text1); border: 1px solid var(--border); border-radius: 16px; padding: 18px; max-width: 560px; width: 100%; max-height: 82dvh; overflow: auto; box-sizing: border-box; }
.quote-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.quote-body { line-height: 1.9; white-space: pre-wrap; margin: 0; }
.quote-body mark { background: rgba(255, 213, 79, .45); color: inherit; padding: 2px 4px; border-radius: 4px; }
.draft-opt { display: block; color: var(--text1); font-size: var(--fs-sm); }
.draft-exp { display: block; color: var(--text2); font-size: var(--fs-sm); }
.q-stem { font-size: var(--fs-lg); line-height: 1.65; margin: 8px 0; color: var(--text1); white-space: pre-wrap; }
.q-img { max-width: 100%; border-radius: 10px; }
.opts { display: flex; flex-direction: column; gap: 6px; margin: 10px 0; }
.opt { display: flex; gap: 12px; align-items: flex-start; text-align: left; padding: 10px 14px; min-height: 40px; border: 1px solid var(--border); border-radius: 12px; background: transparent; color: var(--text1); cursor: pointer; font-family: inherit; font-size: var(--fs-base); }
.opt.picked { border-color: var(--brand-1); }
.opt.right { border-color: #2e7d4f; background: rgba(46, 125, 79, .08); }
.opt.wrong { border-color: #cf3a3a; background: rgba(207, 58, 58, .08); }
.q-input { width: 100%; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 10px 14px; min-height: 40px; font-size: var(--fs-base); font-family: inherit; margin: 10px 0; }
.hint { color: var(--text2); font-size: var(--fs-sm); }
.q-answer { color: var(--text1); line-height: 1.7; white-space: pre-wrap; }
.pill { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 16px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pill.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.pill.small { padding: 3px 12px; min-height: 40px; flex-shrink: 0; }
.pill.submit { margin-top: 6px; }
.pill.more { margin-top: 16px; }
.row-acts { display: flex; gap: 8px; }
.result { display: flex; flex-direction: column; gap: 5px; margin-top: 12px; padding: 12px 14px; border-radius: 12px; color: var(--text1); }
.result.ok { background: rgba(46, 125, 79, .09); }
.result.bad { background: rgba(207, 58, 58, .09); }
.result-exp { color: var(--text2); line-height: 1.7; white-space: pre-wrap; }
.result .pill { align-self: flex-start; margin-top: 6px; }
.done { text-align: center; padding: 20px 0; color: var(--text1); }
.hist-row { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; width: 100%; text-align: left; padding: 10px var(--sp-1); min-height: 40px; border: none; border-bottom: 1px solid var(--border); background: transparent; color: var(--text1); cursor: pointer; font-family: inherit; font-size: var(--fs-base); }
.hist-when { font-weight: var(--fw-bold); }
.hist-item { padding: 10px 0; border-bottom: 1px solid var(--border); color: var(--text1); line-height: 1.7; }
.hist-opt { margin: 2px 0; color: var(--text2); }
.q-row { display: flex; align-items: center; gap: 8px; padding: 6px var(--sp-1); min-height: 40px; border-bottom: 1px solid var(--border); }
.q-tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 9px; flex-shrink: 0; }
.q-row-stem { flex: 1; color: var(--text1); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.pill:disabled { opacity: .55; cursor: default; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.chips select { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 14px; min-height: 40px; font-size: var(--fs-sm); font-family: inherit; }
.err { color: var(--text2); font-size: var(--fs-sm); }
.form-col { display: flex; flex-direction: column; gap: 10px; max-width: 560px; color: var(--text1); }
.form-col label { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-sm); }
.form-col input, .form-col select { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 10px; padding: 8px 12px; font-size: 14px; font-family: inherit; }
.draft { display: flex; gap: 10px; align-items: flex-start; padding: 9px var(--sp-1); border-bottom: 1px solid var(--border); color: var(--text1); line-height: 1.7; cursor: pointer; }
.draft input { margin-top: 5px; width: 18px; height: 18px; flex-shrink: 0; }
.draft-ans { display: block; color: var(--text2); font-size: var(--fs-sm); }
.q-row { flex-wrap: wrap; }
.form-col .pill { align-self: flex-start; }
.q-material { border-left: 3px solid var(--border); padding: 8px 14px; color: var(--text1); line-height: 1.8; white-space: pre-wrap; margin: 10px 0; }
.q-textarea { width: 100%; box-sizing: border-box; border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 12px; padding: 12px 16px; font-size: var(--fs-base); font-family: inherit; line-height: 1.7; margin: 10px 0; resize: vertical; }
.row-acts.wrap { flex-wrap: wrap; align-items: center; }
.file-pill { display: inline-flex; align-items: center; cursor: pointer; }
.small-seg { display: flex; width: max-content; max-width: 100%; margin-bottom: 12px; }
.form-col.wide { max-width: 720px; }
.form-col textarea { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 10px; padding: 8px 12px; font-size: 14px; font-family: inherit; line-height: 1.7; resize: vertical; }
.field-block { display: flex; flex-direction: column; gap: 6px; }
.field-label { font-size: var(--fs-sm); }
.chip { border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 999px; padding: 5px 12px; min-height: 40px; cursor: pointer; font-family: inherit; font-size: var(--fs-sm); }
.chip.on { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.form-row2 { display: flex; gap: 14px; flex-wrap: wrap; }
.form-row2 label { flex: 1; min-width: 160px; }
.note-pick { border: 1px solid var(--border); border-radius: 12px; max-height: min(52dvh, 520px); overflow-y: auto; padding: 2px 10px; }
.form-col .note-row { display: flex; flex-direction: row; align-items: center; justify-content: flex-start; text-align: left; gap: 10px; padding: 6px 2px; border-bottom: 1px solid var(--border); cursor: pointer; font-size: var(--fs-md) !important; }
.form-col .note-row:last-child { border-bottom: none; }
.form-col .note-row input { width: 18px; height: 18px; flex-shrink: 0; }
.draft-one { padding: 6px 0 14px; }
/* 出题设置钉底：笔记列表内部滑，摘要+出题按钮常驻底部不用滑到底 */
.gen-sticky { position: sticky; bottom: 12px; z-index: 5; display: flex; align-items: center; gap: 10px; flex-wrap: nowrap;
  padding: 8px 12px; border: 1px solid var(--border); border-radius: 14px;
  background: var(--card-bg, var(--bg)); box-shadow: 0 6px 20px rgba(0,0,0,.14); }
.gen-summary { flex: 1; min-width: 0; font-size: var(--fs-sm); color: var(--text2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gen-sticky .pill { flex-shrink: 0; min-height: 40px; }
.gen-steps { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; font-size: var(--fs-sm); color: var(--text2); }
.gen-steps b { font-weight: var(--fw-semi); padding: 3px 10px; border-radius: 999px; }
.gen-steps b.on { background: var(--brand-1); color: #fff; }
.gen-src { margin: 0; font-size: var(--fs-sm); color: var(--text2); display: flex; align-items: center; gap: 10px; }
.link-btn { border: none; background: transparent; color: var(--brand-1); cursor: pointer; font-size: var(--fs-sm); font-family: inherit; padding: 2px 4px; min-height: 40px; }
.keep-check { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; color: var(--text1); }
.keep-check input { width: 18px; height: 18px; }
.picked-chips .chip { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.scope-meta { color: var(--text2); font-size: var(--fs-sm); }
.scope-search { display: flex; gap: 8px; align-items: center; }
.scope-search input { flex: 1; min-width: 0; }
.scope-search .pill { flex-shrink: 0; min-height: 40px; }
@media (max-width: 600px) {
  .seg { display: flex; width: 100%; box-sizing: border-box; }
  .seg button { flex: 1; padding: 6px 2px; white-space: nowrap; }
  .q-row-stem { flex-basis: calc(100% - 70px); white-space: normal; }
}
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } .gen-sticky { bottom: 84px; } }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>

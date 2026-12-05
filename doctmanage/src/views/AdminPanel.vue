<template>
  <div class="admin-panel">
    <aside class="ap-side">
      <div class="ap-brand"><AppIcon name="settings" /> 知屿管理后台</div>
      <nav class="ap-nav">
        <button v-for="m in visibleMenus" :key="m.id" class="ap-nav-item" :class="{ on: mod === m.id }" @click="mod = m.id">
          <AppIcon :name="m.icon" /> {{ m.label }}
        </button>
      </nav>
      <div class="ap-foot">
        <button class="ap-back" aria-label="返回网站" @click="goBack">←</button>
      </div>
    </aside>

    <main class="ap-main">
      <!-- ── 仪表盘 ── -->
      <section v-if="mod === 'dash'">
        <div class="stat-grid">
          <div class="stat-card"><div class="sc-icon"><AppIcon name="users" /></div><b>{{ stats.users ?? '-' }}</b><span>用户总数</span></div>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="doc" /></div><b>{{ stats.docs ?? '-' }}</b><span>笔记总数</span></div>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="globe" /></div><b>{{ stats.docs_public ?? '-' }}</b><span>公开笔记</span></div>
          <div class="stat-card"><div class="sc-icon"><AppIcon name="bot" /></div><b>{{ stats.ai_usage ?? '-' }}</b><span>AI 使用次数</span></div>
          <div class="stat-card warn" @click="mod = 'audits'"><div class="sc-icon"><AppIcon name="search" /></div><b>{{ stats.audit_pending ?? '-' }}</b><span>待审笔记</span></div>
        </div>
        <div class="chart-pair" style="margin-bottom: 14px;">
          <div class="trend-card wide">
            <h3><AppIcon name="chart" /> 近 7 天增长</h3>
            <div ref="interactChartRef" class="echart-box tall"></div>
          </div>
          <div class="trend-card">
            <h3><AppIcon name="zap" /> 快捷入口</h3>
            <div class="quick-list">
              <button class="quick-item" @click="mod = 'audits'"><AppIcon name="search" /> 待审队列（{{ stats.audit_pending ?? 0 }}）</button>
              <button class="quick-item" @click="mod = 'users'"><AppIcon name="users" /> 用户管理</button>
              <button class="quick-item" @click="mod = 'docs'"><AppIcon name="doc" /> 笔记管理</button>
              <button class="quick-item" @click="mod = 'codes'"><AppIcon name="ticket" /> 生成兑换码</button>
              <button class="quick-item" @click="mod = 'notices'"><AppIcon name="megaphone" /> 发通知</button>
            </div>
          </div>
        </div>
        <div class="chart-pair">
          <div class="trend-card wide">
            <h3><AppIcon name="trending-up" /> 近 7 天趋势</h3>
            <div ref="lineChartRef" class="echart-box tall"></div>
          </div>
          <div class="trend-card">
            <h3><AppIcon name="pie" /> 数据分布</h3>
            <div ref="pieRef" class="echart-box tall"></div>
          </div>
        </div>
        <div class="dash-bottom">
          <div class="trend-card">
            <h3><AppIcon name="user-plus" /> 最新注册</h3>
            <div v-for="u in userList.slice(0, 6)" :key="u.id" class="dash-row">
              <span class="dr-name">{{ u.nickname || u.username }}</span>
              <span class="dr-role" :class="u.role">{{ roleLabel(u.role) }}</span>
              <span class="ap-meta">{{ u.created_at }}</span>
            </div>
          </div>
          <div class="trend-card">
            <h3><AppIcon name="doc" /> 最新笔记</h3>
            <div v-for="d in docList.slice(0, 6)" :key="d.id" class="dash-row">
              <span class="dr-name ellipsis">{{ d.title }}</span>
              <span class="ap-meta">{{ d.nickname || d.username || '系统' }} · {{ d.updated_at }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- ── 用户管理 ── -->
      <section v-else-if="mod === 'users'">
        <div class="toolbar">
          <input v-model="uQuery" class="ap-input" placeholder="搜索用户名/昵称/邮箱" @keyup.enter="loadUsers(1)" />
          <button class="ap-btn" @click="loadUsers(1)">搜索</button>
        </div>
        <div class="batch-bar" v-if="userList.length">
          <button class="ap-btn sm ghost" @click="selUsers.toggleAll(userList)">{{ userList.length > 0 && userList.every(u => selUsers.has(u.id)) ? '取消全选' : '全选本页' }}</button>
          <span class="batch-count">已选 {{ selUsers.count }} 项</span>
          <button class="ap-btn sm" :disabled="!selUsers.count" @click="batchBanUsers">批量封禁</button>
          <button class="ap-btn sm danger" :disabled="!selUsers.count" @click="batchDelUsers">批量删除</button>
          <button class="ap-btn sm ghost" v-if="selUsers.count" @click="selUsers.clear()">清除选择</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th class="sel-col"><input type="checkbox" :checked="userList.length > 0 && userList.every(u => selUsers.has(u.id))" @change="selUsers.toggleAll(userList)" aria-label="全选本页" /></th><th>ID</th><th>用户名</th><th>昵称</th><th>邮箱</th><th>角色</th><th>积分</th><th>状态</th><th>注册时间</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="u in userList" :key="u.id">
              <td class="sel-cell" data-label="选择"><input type="checkbox" :checked="selUsers.has(u.id)" :disabled="u.role === 'admin'" @change="selUsers.toggle(u.id, $event.target.checked)" /></td>
              <td data-label="ID">{{ u.id }}</td>
              <td data-label="用户名">{{ u.username }}</td>
              <td data-label="昵称">{{ u.nickname || '-' }}</td>
              <td data-label="邮箱" class="ellipsis">{{ u.email || '—' }}</td>
              <td data-label="角色"><span class="role-tag" :class="u.role">{{ roleLabel(u.role) }}</span></td>
              <td data-label="积分">{{ u.points }}</td>
              <td data-label="状态"><span :class="u.banned ? 'st-bad' : 'st-ok'"><AppIcon :name="u.banned ? 'x' : 'check'" /> {{ u.banned ? '已封禁' : '正常' }}</span></td>
              <td data-label="注册时间">{{ u.created_at }}</td>
              <td class="ops">
                <button v-if="!u.banned && u.role !== 'admin'" class="ap-btn sm danger" @click="banUser(u)">封禁</button>
                <button v-if="u.banned" class="ap-btn sm" @click="unbanUser(u)">解封</button>
                <button v-if="u.role !== 'admin'" class="ap-btn sm" @click="openCoinFor(u)">发币</button>
                <button v-if="u.role !== 'admin'" class="ap-btn sm danger" @click="delUser(u)">删除</button>
                <button v-if="u.role !== 'admin'" class="ap-btn sm" @click="openManager(u)">设管理员</button>
              </td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="userTotal > 20">
          <button class="ap-btn sm" :disabled="uPage <= 1" @click="loadUsers(uPage - 1)">上一页</button>
          <span>{{ uPage }} / {{ Math.ceil(userTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="uPage >= Math.ceil(userTotal / 20)" @click="loadUsers(uPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 笔记管理 ── -->
      <section v-else-if="mod === 'docs'">
        <div class="toolbar">
          <input v-model="dQuery" class="ap-input" placeholder="搜索标题/作者" @keyup.enter="loadDocs(1)" />
          <div class="filter-seg">
            <button :class="{ on: dVis === '' }" @click="dVis = ''; loadDocs(1)">全部</button>
            <button :class="{ on: dVis === 'public' }" @click="dVis = 'public'; loadDocs(1)">公开</button>
            <button :class="{ on: dVis === 'private' }" @click="dVis = 'private'; loadDocs(1)">私密</button>
          </div>
          <div class="filter-seg">
            <button :class="{ on: dAudit === '' }" @click="dAudit = ''; loadDocs(1)">全部审核</button>
            <button :class="{ on: dAudit === 'pending' }" @click="dAudit = 'pending'; loadDocs(1)">待审</button>
            <button :class="{ on: dAudit === 'approved' }" @click="dAudit = 'approved'; loadDocs(1)">通过</button>
            <button :class="{ on: dAudit === 'blocked' }" @click="dAudit = 'blocked'; loadDocs(1)">拒绝</button>
          </div>
          <button class="ap-btn" @click="loadDocs(1)">搜索</button>
        </div>
        <div class="batch-bar" v-if="docList.length">
          <button class="ap-btn sm ghost" @click="selDocs.toggleAll(docList)">{{ docList.length > 0 && docList.every(d => selDocs.has(d.id)) ? '取消全选' : '全选本页' }}</button>
          <span class="batch-count">已选 {{ selDocs.count }} 项</span>
          <button class="ap-btn sm" :disabled="!selDocs.count" @click="batchUnpublishDocs">批量下架</button>
          <button class="ap-btn sm danger" :disabled="!selDocs.count" @click="batchDelDocs">批量删除</button>
          <button class="ap-btn sm ghost" v-if="selDocs.count" @click="selDocs.clear()">清除选择</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th class="sel-col"><input type="checkbox" :checked="docList.length > 0 && docList.every(d => selDocs.has(d.id))" @change="selDocs.toggleAll(docList)" aria-label="全选本页" /></th><th>ID</th><th>标题</th><th>作者</th><th>可见性</th><th>审核</th><th>更新时间</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="d in docList" :key="d.id">
              <td class="sel-cell" data-label="选择"><input type="checkbox" :checked="selDocs.has(d.id)" @change="selDocs.toggle(d.id, $event.target.checked)" /></td>
              <td data-label="ID">{{ d.id }}</td>
              <td data-label="标题" class="ellipsis">{{ d.title }}</td>
              <td data-label="作者">{{ d.nickname || d.username || '系统' }}</td>
              <td data-label="可见性">{{ d.visibility === 'public' ? '公开' : '私密' }}</td>
              <td data-label="审核"><span class="audit-tag" :class="d.audit_status">{{ auditLabel(d.audit_status) }}</span></td>
              <td data-label="更新时间">{{ d.updated_at }}</td>
              <td class="ops">
                <button class="ap-btn sm" @click="previewDoc(d)">预览</button>
                <button v-if="d.visibility === 'public'" class="ap-btn sm" @click="unpublishDoc(d)">下架</button>
                <button class="ap-btn sm danger" @click="delDoc(d)">删除</button>
              </td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="docTotal > 20">
          <button class="ap-btn sm" :disabled="dPage <= 1" @click="loadDocs(dPage - 1)">上一页</button>
          <span>{{ dPage }} / {{ Math.ceil(docTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="dPage >= Math.ceil(docTotal / 20)" @click="loadDocs(dPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 审核队列 ── -->
      <section v-else-if="mod === 'audits'">
        <div class="audit-tip"><AppIcon name="hourglass" /> AI 不可用时先上架的笔记，人工复核</div>
        <div class="batch-bar" v-if="auditList.length">
          <button class="ap-btn sm ghost" @click="selAudits.toggleAll(auditList)">{{ auditList.length > 0 && auditList.every(a => selAudits.has(a.id)) ? '取消全选' : '全选本页' }}</button>
          <span class="batch-count">已选 {{ selAudits.count }} 项</span>
          <button class="ap-btn sm" :disabled="!selAudits.count" @click="batchApproveAudits">批量通过</button>
          <button class="ap-btn sm danger" :disabled="!selAudits.count" @click="batchRejectAudits">批量拒绝</button>
          <button class="ap-btn sm ghost" v-if="selAudits.count" @click="selAudits.clear()">清除选择</button>
        </div>
        <div v-if="!auditList.length" class="empty-tip"><AppIcon name="check" /> 暂无待审笔记</div>
        <div v-for="a in auditList" :key="a.id" class="audit-card">
          <div class="audit-head">
            <input type="checkbox" class="card-check" :checked="selAudits.has(a.id)" @change="selAudits.toggle(a.id, $event.target.checked)" aria-label="选择该笔记" />
            <b>{{ a.title }}</b>
            <span class="ap-meta">{{ a.nickname || a.username || '系统' }} · {{ a.updated_at }}</span>
          </div>
          <p class="audit-content">{{ a.content }}</p>
          <div class="audit-ops">
            <button class="ap-btn sm" @click="approveAudit(a)"><AppIcon name="check" /> 通过</button>
            <button class="ap-btn sm danger" @click="rejectAudit(a)"><AppIcon name="ban" /> 拒绝</button>
            <button class="ap-btn sm ghost" @click="previewDoc(a)">预览全文</button>
          </div>
        </div>
        <div class="page-bar" v-if="auditTotal > 20">
          <button class="ap-btn sm" :disabled="aPage <= 1" @click="loadAudits(aPage - 1)">上一页</button>
          <span>{{ aPage }} / {{ Math.ceil(auditTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="aPage >= Math.ceil(auditTotal / 20)" @click="loadAudits(aPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── AI 每日摘要 ── -->
      <section v-else-if="mod === 'digests'">
        <div class="audit-tip"><AppIcon name="calendar" /> 每日自动生成的站内摘要历史</div>
        <div v-for="dg in digestList" :key="dg.id" class="digest-card">
          <div class="digest-head"><b><AppIcon name="calendar" /> {{ dg.digest_date }}</b><span class="ap-meta">{{ dg.created_at }}</span></div>
          <p class="digest-body">{{ dg.summary }}</p>
        </div>
        <div v-if="!digestList.length" class="empty-tip">暂无每日摘要</div>
        <div class="page-bar" v-if="digestTotal > 20">
          <button class="ap-btn sm" :disabled="dgPage <= 1" @click="loadDigests(dgPage - 1)">上一页</button>
          <span>{{ dgPage }} / {{ Math.ceil(digestTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="dgPage >= Math.ceil(digestTotal / 20)" @click="loadDigests(dgPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 每日一问管理（P2-29）：题目列表 + 参考答案编辑 ── -->
      <section v-else-if="mod === 'daily'">
        <div class="audit-tip"><AppIcon name="help" /> 管理每日一问的参考答案；点“编辑”填写或修改，保存后前台立即展示。未填的题目前台诚实显示“暂无官方参考答案”。</div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>日期</th><th>题目</th><th>参考答案</th><th>回答数</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="q in dailyList" :key="q.id">
              <td data-label="日期">{{ q.qdate }}</td>
              <td data-label="题目">{{ q.title }}</td>
              <td data-label="参考答案"><span :class="q.has_reference ? 'st-ok' : 'st-miss'">{{ q.has_reference ? '已填' : '未填' }}</span></td>
              <td data-label="回答数">{{ q.answer_count || 0 }}</td>
              <td class="ops"><button class="ap-btn sm" @click="openDailyEdit(q)">编辑参考答案</button></td>
            </tr>
            <tr v-if="!dailyList.length"><td colspan="5" class="empty-tip">暂无每日一问</td></tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="dailyTotal > 20">
          <button class="ap-btn sm" :disabled="dailyPage <= 1" @click="loadDailyAdmin(dailyPage - 1)">上一页</button>
          <span>{{ dailyPage }} / {{ Math.ceil(dailyTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="dailyPage >= Math.ceil(dailyTotal / 20)" @click="loadDailyAdmin(dailyPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 评论管理 ── -->
      <section v-else-if="mod === 'comments'">
        <div class="toolbar">
          <input v-model="cQuery" class="ap-input" placeholder="搜索评论内容" @keyup.enter="loadComments(1)" />
          <button class="ap-btn" @click="loadComments(1)">搜索</button>
        </div>
        <div class="batch-bar" v-if="commentList.length">
          <button class="ap-btn sm ghost" @click="selComments.toggleAll(commentList)">{{ commentList.length > 0 && commentList.every(c => selComments.has(c.id)) ? '取消全选' : '全选本页' }}</button>
          <span class="batch-count">已选 {{ selComments.count }} 项</span>
          <button class="ap-btn sm danger" :disabled="!selComments.count" @click="batchDelComments">批量删除</button>
          <button class="ap-btn sm ghost" v-if="selComments.count" @click="selComments.clear()">清除选择</button>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th class="sel-col"><input type="checkbox" :checked="commentList.length > 0 && commentList.every(c => selComments.has(c.id))" @change="selComments.toggleAll(commentList)" aria-label="全选本页" /></th><th>ID</th><th>评论内容</th><th>用户</th><th>所属笔记</th><th>时间</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="c in commentList" :key="c.id">
              <td class="sel-cell" data-label="选择"><input type="checkbox" :checked="selComments.has(c.id)" @change="selComments.toggle(c.id, $event.target.checked)" /></td>
              <td data-label="ID">{{ c.id }}</td>
              <td data-label="评论内容" class="ellipsis">{{ c.content }}</td>
              <td data-label="用户">{{ c.nickname || c.username || '—' }}</td>
              <td data-label="所属笔记" class="ellipsis">{{ c.doc_title || '—' }}</td>
              <td data-label="时间">{{ c.created_at }}</td>
              <td class="ops"><button class="ap-btn sm danger" @click="delComment(c)">删除</button></td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="commentTotal > 20">
          <button class="ap-btn sm" :disabled="cPage <= 1" @click="loadComments(cPage - 1)">上一页</button>
          <span>{{ cPage }} / {{ Math.ceil(commentTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="cPage >= Math.ceil(commentTotal / 20)" @click="loadComments(cPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 知屿币 ── -->
      <section v-else-if="mod === 'coins'">
        <div class="form-card">
          <h3>给用户发放知屿币</h3>
          <div class="form-row">
            <div class="user-pick">
              <input v-model="coinUserQ" class="ap-input" placeholder="搜索用户（用户名/昵称）" @input="searchUsers('coin')" @focus="userSelOpen.coin = true" @blur="setTimeout(() => userSelOpen.coin = false, 200)" />
              <div v-if="userSelOpen.coin && coinUserResults.length" class="user-sel">
                <div v-for="u in coinUserResults" :key="u.id" class="user-sel-item" @mousedown.prevent="pickUser('coin', u)">{{ u.nickname || u.username }} · {{ u.username }}</div>
              </div>
            </div>
            <input v-model.number="coinAmount" class="ap-input" type="number" placeholder="数量（≥1）" />
            <input v-model="coinNote" class="ap-input" placeholder="备注（可选）" />
            <button class="ap-btn" @click="grantCoins">发放</button>
          </div>
        </div>
        <h3 class="ap-sec">发放记录</h3>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>用户</th><th>数量</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="l in coinLogs" :key="l.id">
              <td data-label="ID">{{ l.id }}</td>
              <td data-label="用户">{{ l.nickname || l.username || l.user_id }}</td>
              <td data-label="数量" style="color:#2f7d6d">+{{ l.delta }}</td>
              <td data-label="时间">{{ l.created_at }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="coinTotal > 20">
          <button class="ap-btn sm" :disabled="coinPage <= 1" @click="loadCoins(coinPage - 1)">上一页</button>
          <span>{{ coinPage }} / {{ Math.ceil(coinTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="coinPage >= Math.ceil(coinTotal / 20)" @click="loadCoins(coinPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 兑换码 ── -->
      <section v-else-if="mod === 'codes'">
        <div class="form-card">
          <h3>批量生成兑换码</h3>
          <div class="form-row">
            <input v-model.number="codeAmount" class="ap-input" type="number" placeholder="面值（知屿币）" />
            <input v-model.number="codeCount" class="ap-input" type="number" placeholder="数量（1-200）" />
            <input v-model.number="codeDays" class="ap-input" type="number" placeholder="有效期天数（0=永久）" />
            <button class="ap-btn" @click="genCodes">生成</button>
          </div>
          <div v-if="newCodes.length" class="code-box">
            <div class="code-box-head">新生成的兑换码（用户可在商城页兑换）</div>
            <div class="code-list">
              <span v-for="c in newCodes" :key="c" class="code-chip" @click="copyCode(c)">{{ c }}</span>
            </div>
            <button class="ap-btn sm ghost" @click="copyAllCodes">复制全部</button>
          </div>
        </div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>兑换码</th><th>面值</th><th>状态</th><th>使用者</th><th>生成时间</th></tr></thead>
          <tbody>
            <tr v-for="cd in codeList" :key="cd.id">
              <td data-label="ID">{{ cd.id }}</td>
              <td data-label="兑换码" class="mono">{{ cd.code }}</td>
              <td data-label="面值">{{ cd.amount }}</td>
              <td data-label="状态"><span :class="cd.used_by ? 'st-ok' : ''"><AppIcon v-if="cd.used_by" name="check" /> {{ cd.used_by ? '已使用' : '待使用' }}</span></td>
              <td data-label="使用者">{{ cd.used_username || '—' }}</td>
              <td data-label="生成时间">{{ cd.created_at }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="codeTotal > 20">
          <button class="ap-btn sm" :disabled="codePage <= 1" @click="loadCodes(codePage - 1)">上一页</button>
          <span>{{ codePage }} / {{ Math.ceil(codeTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="codePage >= Math.ceil(codeTotal / 20)" @click="loadCodes(codePage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 通知 ── -->
      <section v-else-if="mod === 'notices'">
        <div class="form-card">
          <div class="form-row">
            <VisibilitySelect v-model="noticeTarget" :options="noticeTargetOptions" class="ap-vis" />
            <div v-if="noticeTarget === 'one'" class="user-pick">
              <button class="ap-btn" @click="openUserPick">选择用户（已选 {{ noticeSelList.length }}）</button>
              <div v-if="noticeSelList.length" class="user-picked-list">
                <span v-for="s in noticeSelList" :key="s.id" class="user-picked">已选：{{ s.name }}<button class="up-clear" @click="noticeSelList = noticeSelList.filter(x => x.id !== s.id)">✕</button></span>
              </div>
            </div>
          </div>
          <div class="form-row">
            <input v-model="noticeTitle" class="ap-input" placeholder="标题（默认：系统通知）" />
          </div>
          <div class="form-row">
            <textarea v-model="noticeContent" class="ap-input ta" placeholder="通知内容"></textarea>
          </div>
          <button class="ap-btn" @click="sendNotice">发送通知</button>
        </div>
        <h3 class="ap-sec"><AppIcon name="list" /> 历史通知</h3>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>时间</th><th>标题</th><th>内容摘要</th><th>发给</th></tr></thead>
          <tbody>
            <tr v-for="h in noticeHistory" :key="h.id">
              <td data-label="时间" class="nowrap">{{ h.created_at }}</td>
              <td data-label="标题" class="ellipsis" style="max-width:180px">{{ h.title }}</td>
              <td data-label="内容摘要" class="ellipsis" style="max-width:320px">{{ h.content }}</td>
              <td data-label="发给">{{ h.target_id }}</td>
            </tr>
            <tr v-if="!noticeHistory.length"><td colspan="4" class="empty-tip">暂无历史通知</td></tr>
          </tbody>
        </table></div>
      </section>

      <!-- ── 管理员管理 ── -->
      <section v-else-if="mod === 'admins'">
        <div class="audit-tip"><AppIcon name="shield" /> 在「用户管理」里设置辅助管理员，这里调整权限/取消</div>
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>用户名</th><th>角色</th><th>权限点</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="m in mgrList" :key="m.id">
              <td data-label="ID">{{ m.id }}</td>
              <td data-label="用户名">{{ m.nickname || m.username }}</td>
              <td data-label="角色"><span class="role-tag" :class="m.role">{{ roleLabel(m.role) }}</span></td>
              <td data-label="权限点">
                <template v-if="m.role === 'admin'"><span class="ap-meta">全部权限</span></template>
                <template v-else>
                  <button class="ap-btn sm" @click="openPerm(m)">调整权限</button>
                </template>
              </td>
              <td class="ops">
                <button v-if="m.role === 'moderator'" class="ap-btn sm danger" @click="removeManager(m)">取消</button>
              </td>
            </tr>
          </tbody>
        </table></div>
      </section>

      <!-- ── 备案管理 ── -->
      <section v-else-if="mod === 'beian'">
        <div class="audit-tip"><AppIcon name="doc" /> 填写网站备案信息（ICP/公安），保存后主页页脚自动展示。公安备案只需填「备案号」，官方图标与查询链接会自动带上。</div>
        <div class="form-card">
          <div class="form-row">
            <label class="beian-label">ICP 备案号</label>
            <input v-model="beian.icp_no" class="ap-input" placeholder="如：粤ICP备2025000000号" />
          </div>
          <div class="form-row">
            <label class="beian-label">ICP 链接</label>
            <input v-model="beian.icp_link" class="ap-input" placeholder="如：https://beian.miit.gov.cn/（留空用默认）" />
          </div>
          <div class="form-row">
            <label class="beian-label">公安备案号</label>
            <input v-model="beian.gongan_no" class="ap-input" placeholder="如：粤公网安备 44030000000000号" />
          </div>
          <div class="form-row">
            <label class="beian-label">公安链接</label>
            <input v-model="beian.gongan_link" class="ap-input" placeholder="一般留空即可：自动用备案号跳官方查询页" />
          </div>
          <div class="form-row">
            <label class="beian-label">页脚预览</label>
            <div class="beian-preview">
              <a v-if="beian.icp_no" class="beian-preview-link" :href="beian.icp_link || 'https://beian.miit.gov.cn/'" target="_blank" rel="noopener">{{ beian.icp_no }}</a>
              <a v-if="beian.gongan_no" class="beian-preview-link" :href="adminGonganHref" target="_blank" rel="noopener">
                <img class="beian-icon" :src="gonganIcon" alt="公安备案" />{{ beian.gongan_no }}
              </a>
              <span v-if="!beian.icp_no && !beian.gongan_no" class="beian-preview-hint">填上面任意一项后，这里显示页脚实际效果</span>
            </div>
          </div>
          <button class="ap-btn" @click="saveBeian">保存备案信息</button>
        </div>
      </section>

      <!-- ── AI 日志 ── -->
      <section v-else-if="mod === 'ailogs'">
        <div class="ap-table-wrap"><table class="ap-table">
          <thead><tr><th>ID</th><th>用户</th><th>页面</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="l in aiLogs" :key="l.id">
              <td data-label="ID">{{ l.id }}</td>
              <td data-label="用户">{{ l.nickname || l.username || l.user_id }}</td>
              <td data-label="页面">{{ l.page || '—' }}</td>
              <td data-label="时间">{{ l.created_at }}</td>
            </tr>
          </tbody>
        </table></div>
        <div class="page-bar" v-if="aiLogTotal > 20">
          <button class="ap-btn sm" :disabled="aiPage <= 1" @click="loadAiLogs(aiPage - 1)">上一页</button>
          <span>{{ aiPage }} / {{ Math.ceil(aiLogTotal / 20) }}</span>
          <button class="ap-btn sm" :disabled="aiPage >= Math.ceil(aiLogTotal / 20)" @click="loadAiLogs(aiPage + 1)">下一页</button>
        </div>
      </section>

      <!-- ── 占位模块 ── -->
      <section v-else>
        <h2 class="ap-title"><AppIcon v-if="currentMenu" :name="currentMenu.icon" /> {{ currentMenu?.label }}</h2>
        <div class="empty-tip">该模块开发中，即将上线。</div>
      </section>

      <!-- 预览弹窗 -->
      <div v-if="previewDocData" class="modal-mask" @click.self="previewDocData = null">
        <div class="modal">
          <div class="modal-head">
            <b>{{ previewDocData.title }}</b>
            <button class="modal-close" @click="previewDocData = null">✕</button>
          </div>
          <div class="modal-body markdown-body">
            <div v-html="previewHtml"></div>
          </div>
          <div class="modal-foot">
            <button class="ap-btn sm ghost" @click="previewDocData = null">关闭</button>
          </div>
        </div>
      </div>

      <!-- 自研确认弹窗 -->
      <div v-if="confirmState" class="modal-mask" @click.self="confirmCancel">
        <div class="modal small">
          <div class="modal-head"><b>{{ confirmState.title }}</b><button class="modal-close" @click="confirmCancel">✕</button></div>
          <div class="modal-body">{{ confirmState.msg }}</div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="confirmCancel">取消</button>
            <button class="ap-btn" :class="{ danger: confirmState.danger }" @click="confirmOk">确定</button>
          </div>
        </div>
      </div>

      <!-- 自研输入弹窗 -->
      <div v-if="promptState" class="modal-mask" @click.self="promptCancel">
        <div class="modal small">
          <div class="modal-head"><b>{{ promptState.title }}</b><button class="modal-close" @click="promptCancel">✕</button></div>
          <div class="modal-body">
            <input v-model="promptState.value" class="ap-input w100" :placeholder="promptState.placeholder" @keyup.enter="promptOk" />
          </div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="promptCancel">取消</button>
            <button class="ap-btn" @click="promptOk">确定</button>
          </div>
        </div>
      </div>

      <!-- 选择通知用户弹窗（列表直接勾选） -->
      <div v-if="userPickModal" class="modal-mask" @click.self="userPickModal = false">
        <div class="modal mid">
          <div class="modal-head"><b>选择通知用户</b><button class="modal-close" @click="userPickModal = false">✕</button></div>
          <div class="modal-body">
            <input v-model="pickQ" class="ap-input w100" placeholder="搜索用户名/昵称（可选，不搜就翻列表）" @input="loadPickUsers(1)" />
            <div class="pick-list">
              <label v-for="u in pickUsers" :key="u.id" class="pick-item">
                <input type="checkbox" :value="u.id" v-model="pickedIds" @change="syncPick(u)" />
                <span>{{ u.nickname || u.username }} · {{ u.username }}</span>
              </label>
              <div v-if="!pickUsers.length" class="empty-tip">暂无用户</div>
            </div>
            <div class="page-bar">
              <button class="ap-btn sm" :disabled="pickPage <= 1" @click="loadPickUsers(pickPage - 1)">上一页</button>
              <span>{{ pickPage }} / {{ Math.max(1, Math.ceil(pickTotal / 20)) }}</span>
              <button class="ap-btn sm" :disabled="pickPage >= Math.max(1, Math.ceil(pickTotal / 20))" @click="loadPickUsers(pickPage + 1)">下一页</button>
            </div>
          </div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="userPickModal = false">取消</button>
            <button class="ap-btn" @click="confirmPick">确定（已选 {{ pickAll.length }}）</button>
          </div>
        </div>
      </div>

      <!-- 发币弹窗（用户管理里直接给某人发） -->
      <div v-if="coinForModal" class="modal-mask" @click.self="coinForModal = null">
        <div class="modal small">
          <div class="modal-head"><b><AppIcon name="coin" /> 给 {{ coinForModal.name }} 发知屿币</b><button class="modal-close" @click="coinForModal = null">✕</button></div>
          <div class="modal-body">
            <div class="form-row">
              <input v-model.number="coinForModal.amount" class="ap-input" type="number" placeholder="数量（≥1）" />
              <input v-model="coinForModal.note" class="ap-input" placeholder="留言备注（可选，会通知用户）" />
            </div>
          </div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="coinForModal = null">取消</button>
            <button class="ap-btn" @click="submitCoinFor">发放</button>
          </div>
        </div>
      </div>

      <!-- 权限设置弹窗 -->
      <div v-if="permModal" class="modal-mask" @click.self="permModal = null">
        <div class="modal small">
          <div class="modal-head"><b><AppIcon name="shield" /> {{ permModal.nickname || permModal.username }} · 权限设置</b><button class="modal-close" @click="permModal = null">✕</button></div>
          <div class="modal-body">
            <label v-for="p in permKeys" :key="p" class="perm-item big">
              <input type="checkbox" :value="p" v-model="permModal.perms" />
              <span>{{ permLabels[p] }}</span>
            </label>
          </div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="permModal = null">取消</button>
            <button class="ap-btn" @click="savePerm">保存</button>
          </div>
        </div>
      </div>

      <!-- 每日一问参考答案编辑弹窗（P2-29） -->
      <div v-if="dailyEdit" class="modal-mask" @click.self="dailyEdit = null">
        <div class="modal mid">
          <div class="modal-head"><b><AppIcon name="help" /> 参考答案 · {{ dailyEdit.qdate }}</b><button class="modal-close" @click="dailyEdit = null">✕</button></div>
          <div class="modal-body">
            <p class="daily-edit-q">{{ dailyEdit.title }}</p>
            <textarea v-model="dailyEditText" class="ap-input ta" rows="6" maxlength="2000" placeholder="写参考答案/解析（留空即清空，前台显示“暂无官方参考答案”）"></textarea>
            <div class="daily-edit-cnt">{{ dailyEditText.length }}/2000</div>
          </div>
          <div class="modal-foot">
            <button class="ap-btn ghost" @click="dailyEdit = null">取消</button>
            <button class="ap-btn" @click="saveDailyRef">保存</button>
          </div>
        </div>
      </div>

      <!-- 主题 toast -->
      <div class="ap-toasts">
        <TransitionGroup name="toast">
          <div v-for="t in toasts" :key="t.id" class="ap-toast" :class="t.type">{{ t.msg }}</div>
        </TransitionGroup>
      </div>
    </main>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import MarkdownIt from 'markdown-it'
import { full as emoji } from 'markdown-it-emoji'
import mdImgSize from '@/utils/mdImgSize.js'
import * as echarts from 'echarts/core'
import { PieChart, BarChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, GraphicComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import api from '@/utils/api.js'
import { useAuthStore } from '@/stores/auth.js'
import VisibilitySelect from '@/components/VisibilitySelect.vue'
import AppIcon from '@/design/AppIcon.vue'

echarts.use([PieChart, BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, GraphicComponent, CanvasRenderer])

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
// 预览用 markdown 渲染（与阅读页一致，图片走 /uploads 代理可显示）
const md = new MarkdownIt({ breaks: true, linkify: true, html: false }).use(emoji).use(mdImgSize)

const menus = [
  { id: 'dash', icon: 'chart', label: '仪表盘' },
  { id: 'users', icon: 'users', label: '用户管理', perm: 'users' },
  { id: 'docs', icon: 'doc', label: '笔记管理', perm: 'notes' },
  { id: 'audits', icon: 'search', label: '审核队列', perm: 'audit' },
  { id: 'comments', icon: 'chat', label: '评论管理', perm: 'comments' },
  { id: 'coins', icon: 'coin', label: '知屿币', perm: 'coins' },
  { id: 'codes', icon: 'ticket', label: '兑换码', perm: 'codes' },
  { id: 'notices', icon: 'megaphone', label: '通知', perm: 'notices' },
  { id: 'digests', icon: 'calendar', label: 'AI 摘要', perm: 'notes' },
  { id: 'daily', icon: 'help', label: '每日一问' },
  { id: 'ailogs', icon: 'bot', label: 'AI 日志', perm: 'notes' },
  { id: 'beian', icon: 'doc', label: '备案管理', perm: '__admin__' },
  { id: 'admins', icon: 'shield', label: '管理员', perm: 'admins' },
]
const mod = ref('dash')
// 侧边栏按角色/权限过滤：admin 全显示；moderator 只显示勾选权限的模块（备案管理仅 admin）
const visibleMenus = computed(() => {
  const u = auth.user
  if (!u) return [menus[0]]
  if (u.role === 'admin') return menus
  if (u.role === 'moderator') {
    let perms = []
    try { perms = JSON.parse(u.admin_perms || '[]') } catch (e) { perms = [] }
    return menus.filter(m => !m.perm || perms.includes(m.perm))
  }
  return [menus[0]]
})
const currentMenu = computed(() => menus.find(m => m.id === mod.value))
// 切到管理员模块时刷新列表（在用户管理里设置后能看到）
watch(mod, (v) => {
  if (v === 'dash') {
    // 切回仪表盘：图表容器可能被 v-if 重建，等 DOM 更新后重置实例并重新渲染
    nextTick(() => {
      if (lineChart) { lineChart.dispose(); lineChart = null }
      if (pieChart) { pieChart.dispose(); pieChart = null }
      if (interactChart) { interactChart.dispose(); interactChart = null }
      initCharts()
      renderCharts()
    })
  }
  if (v === 'admins') loadManagers()
  if (v === 'comments') loadComments(1)
  if (v === 'coins') loadCoins(1)
  if (v === 'codes') loadCodes(1)
  if (v === 'ailogs') loadAiLogs(1)
  if (v === 'notices') loadNoticeHistory()
  if (v === 'digests') loadDigests(1)
  if (v === 'daily') loadDailyAdmin(1)
  if (v === 'beian') loadBeian()
})

// ── 自研弹窗/提示（替换默认 alert/confirm/prompt） ──
const toasts = ref([])
let toastId = 0
const toast = (msg, type = 'ok') => {
  const id = ++toastId
  toasts.value.push({ id, msg, type })
  setTimeout(() => { toasts.value = toasts.value.filter(t => t.id !== id) }, 2600)
}
const confirmState = ref(null)
const confirmResolve = ref(null)
const askConfirm = ({ title, msg, danger = false }) => new Promise(res => {
  confirmResolve.value = res
  confirmState.value = { title, msg, danger }
})
const confirmOk = () => { const r = confirmResolve.value; confirmState.value = null; confirmResolve.value = null; r?.(true) }
const confirmCancel = () => { const r = confirmResolve.value; confirmState.value = null; confirmResolve.value = null; r?.(false) }
const promptState = ref(null)
const promptResolve = ref(null)
const askPrompt = ({ title, placeholder = '' }) => new Promise(res => {
  promptResolve.value = res
  promptState.value = { title, placeholder, value: '' }
})
const promptOk = () => { const r = promptResolve.value; const v = promptState.value?.value ?? ''; promptState.value = null; promptResolve.value = null; r?.(v) }
const promptCancel = () => { const r = promptResolve.value; promptState.value = null; promptResolve.value = null; r?.(null) }

const goBack = () => router.push('/')

// ── 仪表盘 ──
const stats = ref({})
const trendDays = computed(() => {
  const days = []
  for (let i = 6; i >= 0; i--) {
    const d = new Date(Date.now() - i * 86400000)
    days.push(d.toISOString().slice(0, 10))
  }
  return days
})
const dayCount = (arr, d) => (arr || []).find(x => String(x.date).startsWith(d))?.count || 0
// ECharts 图表
const lineChartRef = ref(null)
const pieRef = ref(null)
const interactChartRef = ref(null)
let lineChart = null
let pieChart = null
let interactChart = null
function initCharts() {
  if (!lineChartRef.value || lineChart) return
  lineChart = echarts.init(lineChartRef.value)
  pieChart = echarts.init(pieRef.value)
  interactChart = echarts.init(interactChartRef.value)
  window.addEventListener('resize', resizeCharts)
}
function resizeCharts() { lineChart?.resize(); pieChart?.resize(); interactChart?.resize() }
function renderCharts() {
  if (!lineChart) return
  try {
    const days = trendDays.value.map(d => d.slice(5))
  // 折线图：近 7 天 用户/笔记/AI 趋势
  // 注意：ECharts 跑在 canvas 里，不解析 CSS 变量——'var(--text2)' 会被当成非法色值丢掉，
  // 图例/坐标轴文字就按默认色画。暖纸主题下直接写真实色值（#8a7d6b 深棕灰、rgba 细线）。
  const hasTrend = trendDays.value.some(d => dayCount(stats.value.users_7, d) || dayCount(stats.value.docs_7, d) || dayCount(stats.value.ai_7_daily, d))
  lineChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['新增用户', '新增笔记', 'AI 使用次数'], textStyle: { color: '#8a7d6b' }, top: 0 },
    graphic: hasTrend ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: '近 7 天暂无新增数据', fill: '#8a7d6b', fontSize: 13 } }],
    grid: { left: 34, right: 12, top: 28, bottom: 4 },
    xAxis: { type: 'category', boundaryGap: false, data: days, axisLabel: { color: '#8a7d6b' }, axisLine: { lineStyle: { color: 'rgba(96, 74, 44, 0.14)' } } },
    yAxis: { type: 'value', minInterval: 1, axisLabel: { color: '#8a7d6b' }, splitLine: { lineStyle: { color: 'rgba(96, 74, 44, 0.14)' } } },
    series: [
      { name: '新增用户', type: 'line', smooth: true, data: trendDays.value.map(d => dayCount(stats.value.users_7, d)), itemStyle: { color: '#9a6a35' }, areaStyle: { opacity: .08, color: '#9a6a35' } },
      { name: '新增笔记', type: 'line', smooth: true, data: trendDays.value.map(d => dayCount(stats.value.docs_7, d)), itemStyle: { color: '#2f7d6d' }, areaStyle: { opacity: .08, color: '#2f7d6d' } },
      { name: 'AI 使用次数', type: 'line', smooth: true, data: trendDays.value.map(d => dayCount(stats.value.ai_7_daily, d)), itemStyle: { color: '#b4442c' }, areaStyle: { opacity: .08, color: '#b4442c' } },
    ],
  })
  // 柱状图：近 7 天 评论/点赞/收藏 堆叠增长（每天一根粗柱）
  // 全零时加空状态（照着趋势图的做法）：不然只剩三根 0 高柱子 + 空坐标轴，看着像图坏了。
  const hasInteract = trendDays.value.some(d => dayCount(stats.value.comments_7, d) || dayCount(stats.value.likes_7, d) || dayCount(stats.value.favorites_7, d))
  interactChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['新增评论', '新增点赞', '新增收藏'], textStyle: { color: '#8a7d6b' }, top: 0 },
    graphic: hasInteract ? [] : [{ type: 'text', left: 'center', top: 'middle', style: { text: '近 7 天暂无互动数据', fill: '#8a7d6b', fontSize: 13 } }],
    grid: { left: 34, right: 12, top: 28, bottom: 4 },
    xAxis: { type: 'category', data: days, axisLabel: { color: '#8a7d6b' }, axisLine: { lineStyle: { color: 'rgba(96, 74, 44, 0.14)' } } },
    yAxis: { type: 'value', minInterval: 1, axisLabel: { color: '#8a7d6b' }, splitLine: { lineStyle: { color: 'rgba(96, 74, 44, 0.14)' } } },
    series: [
      { name: '新增评论', type: 'bar', stack: 'total', data: trendDays.value.map(d => dayCount(stats.value.comments_7, d)), itemStyle: { color: '#c08a4e' }, barWidth: 22 },
      { name: '新增点赞', type: 'bar', stack: 'total', data: trendDays.value.map(d => dayCount(stats.value.likes_7, d)), itemStyle: { color: '#b4442c' }, barWidth: 22 },
      { name: '新增收藏', type: 'bar', stack: 'total', data: trendDays.value.map(d => dayCount(stats.value.favorites_7, d)), itemStyle: { color: '#7a7a3a' }, barWidth: 22 },
    ],
  })
  // 环形饼图：数据分布（公开/私密/待审/AI 使用次数）
  pieChart.setOption({
    tooltip: { trigger: 'item', formatter: '{b}: {c}（{d}%）' },
    legend: { bottom: 0, textStyle: { color: '#8a7d6b' } },
    series: [{
      type: 'pie',
      radius: ['42%', '68%'],
      center: ['50%', '44%'],
      itemStyle: { borderRadius: 6, borderColor: '#f5efe2', borderWidth: 2 },
      label: { show: false },
      emphasis: { scale: true, scaleSize: 8, label: { show: true, fontSize: 14, fontWeight: 700, formatter: '{b}\n{c}' } },
      data: [
        { value: stats.value.docs_public || 0, name: '公开笔记', itemStyle: { color: '#9a6a35' } },
        { value: stats.value.docs_private || 0, name: '私密笔记', itemStyle: { color: '#2f7d6d' } },
        { value: stats.value.audit_pending || 0, name: '待审笔记', itemStyle: { color: '#c08a4e' } },
        { value: stats.value.ai_usage || 0, name: 'AI 使用次数', itemStyle: { color: '#7a7a3a' } },
      ],
    }],
  })
  } catch (e) { console.error('图表渲染失败', e) }
}
// 柱状图高度（按最大值归一化）
const usersMax = computed(() => Math.max(1, ...((stats.value.users_7) || []).map(x => x.count || 0)))
const docsMax = computed(() => Math.max(1, ...((stats.value.docs_7) || []).map(x => x.count || 0)))
const barH = (v, max) => Math.max(3, Math.round((v / max) * 120))
const pct = (a, b) => (b ? Math.round(((a || 0) / b) * 100) : 0)

// ── 用户 ──
const uQuery = ref('')
const userList = ref([])
const userTotal = ref(0)
const uPage = ref(1)

// ── 笔记 ──
const dQuery = ref('')
const dVis = ref('public')
const dAudit = ref('')
const docList = ref([])
const docTotal = ref(0)
const dPage = ref(1)
const previewDocData = ref(null)
const previewHtml = ref('')

// ── 审核 ──
const auditList = ref([])
const auditTotal = ref(0)
const aPage = ref(1)

const roleLabel = r => ({ admin: '站长', moderator: '管理员', user: '用户' }[r] || r)
const auditLabel = s => ({ approved: '通过', pending: '待审', blocked: '拒绝' }[s] || '—')

// ── 批量操作 ──
// 后端没有批量接口：批量 = 前端多选 + 逐条调现有单条接口，最后汇总结果；不合规的行（站长/已封禁/
// 已是私密）在执行前过滤并计入“跳过”，不画点了没反应的假按钮。
function useSelection() {
  const sel = ref(new Set())
  const has = (id) => sel.value.has(id)
  const toggle = (id, checked) => {
    const s = new Set(sel.value)
    if (checked) s.add(id); else s.delete(id)
    sel.value = s
  }
  const toggleAll = (items) => {
    const ids = (items || []).map(i => i.id)
    const all = ids.length > 0 && ids.every(id => sel.value.has(id))
    sel.value = all ? new Set() : new Set(ids)
  }
  const clear = () => { sel.value = new Set() }
  const count = computed(() => sel.value.size)
  return { sel, has, toggle, toggleAll, clear, count }
}
const selUsers = useSelection()
const selDocs = useSelection()
const selAudits = useSelection()
const selComments = useSelection()
async function runBatch(items, label, fn, after) {
  let ok = 0, fail = 0
  for (const it of items) {
    try { await fn(it); ok++ } catch (e) { fail++ }
  }
  toast(fail ? `${label}完成 ${ok} 项，失败 ${fail} 项` : `${label}已完成 ${ok} 项`, fail ? 'err' : 'ok')
  after()
}
async function batchBanUsers() {
  const list = userList.value.filter(u => selUsers.has(u.id) && u.role !== 'admin' && !u.banned)
  const skip = selUsers.count.value - list.length
  if (!list.length) { toast(skip ? '所选用户均不可封禁（站长或已封禁）' : '请先勾选用户', 'err'); return }
  if (!(await askConfirm({ title: '批量封禁', msg: `确认封禁所选 ${list.length} 位用户？${skip ? `（${skip} 位不可封禁，已跳过）` : ''}封禁后其公开笔记会隐藏。`, danger: true }))) return
  await runBatch(list, '批量封禁', u => api.post(`/admin/users/${u.id}/ban`), () => { selUsers.clear(); loadUsers(uPage.value) })
}
async function batchDelUsers() {
  const list = userList.value.filter(u => selUsers.has(u.id) && u.role !== 'admin')
  const skip = selUsers.count.value - list.length
  if (!list.length) { toast(skip ? '所选用户均为站长，不可删除' : '请先勾选用户', 'err'); return }
  if (!(await askConfirm({ title: '批量删除用户', msg: `确认删除所选 ${list.length} 位用户？${skip ? `（${skip} 位站长，已跳过）` : ''}其全部笔记/评论/数据将被清除，不可恢复！`, danger: true }))) return
  await runBatch(list, '批量删除用户', u => api.delete(`/admin/users/${u.id}`), () => { selUsers.clear(); loadUsers(uPage.value) })
}
async function batchUnpublishDocs() {
  const list = docList.value.filter(d => selDocs.has(d.id) && d.visibility === 'public')
  const skip = selDocs.count.value - list.length
  if (!list.length) { toast(skip ? '所选笔记均已是私密，无需下架' : '请先勾选笔记', 'err'); return }
  if (!(await askConfirm({ title: '批量下架', msg: `确认下架所选 ${list.length} 篇公开笔记？${skip ? `（${skip} 篇已是私密，已跳过）` : ''}转为私密。`, danger: true }))) return
  await runBatch(list, '批量下架', d => api.post(`/admin/docs/${d.id}/unpublish`), () => { selDocs.clear(); loadDocs(dPage.value) })
}
async function batchDelDocs() {
  const list = docList.value.filter(d => selDocs.has(d.id))
  if (!list.length) { toast('请先勾选笔记', 'err'); return }
  if (!(await askConfirm({ title: '批量删除笔记', msg: `确认删除所选 ${list.length} 篇笔记？不可恢复！`, danger: true }))) return
  await runBatch(list, '批量删除笔记', d => api.delete(`/admin/docs/${d.id}`), () => { selDocs.clear(); loadDocs(dPage.value) })
}
async function batchApproveAudits() {
  const list = auditList.value.filter(a => selAudits.has(a.id))
  if (!list.length) { toast('请先勾选待审笔记', 'err'); return }
  if (!(await askConfirm({ title: '批量通过', msg: `确认通过所选 ${list.length} 篇待审笔记？` }))) return
  await runBatch(list, '批量通过', a => api.post(`/admin/audits/${a.id}/approve`), () => { selAudits.clear(); loadAudits(aPage.value) })
}
async function batchRejectAudits() {
  const list = auditList.value.filter(a => selAudits.has(a.id))
  if (!list.length) { toast('请先勾选待审笔记', 'err'); return }
  const reason = await askPrompt({ title: '批量拒绝', placeholder: '拒绝原因（将记录并通知，应用于全部所选）' })
  if (reason === null || !reason.trim()) return
  await runBatch(list, '批量拒绝', a => api.post(`/admin/audits/${a.id}/reject`, { reason }), () => { selAudits.clear(); loadAudits(aPage.value) })
}
async function batchDelComments() {
  const list = commentList.value.filter(c => selComments.has(c.id))
  if (!list.length) { toast('请先勾选评论', 'err'); return }
  if (!(await askConfirm({ title: '批量删除评论', msg: `确认删除所选 ${list.length} 条评论？`, danger: true }))) return
  await runBatch(list, '批量删除评论', c => api.delete(`/admin/comments/${c.id}`), () => { selComments.clear(); loadComments(cPage.value) })
}

async function loadStats() {
  try { stats.value = (await api.get('/admin/stats')).data } catch (e) { /* 权限不足 */ }
}
// 数据就绪后初始化/渲染图表
watch(stats, (s) => {
  if (s && s.users !== undefined) {
    initCharts()
    renderCharts()
  }
})
async function loadUsers(page) {
  uPage.value = page || 1
  try {
    const r = (await api.get('/admin/users', { params: { q: uQuery.value, page: uPage.value, size: 20 } })).data
    userList.value = r.items || []
    userTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}
async function loadDocs(page) {
  dPage.value = page || 1
  try {
    const r = (await api.get('/admin/docs', { params: { q: dQuery.value, vis: dVis.value, audit: dAudit.value, page: dPage.value, size: 20 } })).data
    docList.value = r.items || []
    docTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}
async function loadAudits(page) {
  aPage.value = page || 1
  try {
    const r = (await api.get('/admin/audits', { params: { page: aPage.value, size: 20 } })).data
    auditList.value = r.items || []
    auditTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}

async function previewDoc(d) {
  try {
    const r = (await api.get('/docs/' + d.id)).data
    previewDocData.value = { ...d, ...r }
    previewHtml.value = md.render(r.content || '')
  } catch (e) {
    previewDocData.value = d
    previewHtml.value = '<p style="color:#999">（无法加载正文）</p>'
  }
}

async function banUser(u) { if (!(await askConfirm({ title: '封禁用户', msg: `确认封禁 ${u.username}？封禁后其公开笔记会隐藏。`, danger: true }))) return; try { await api.post(`/admin/users/${u.id}/ban`); toast('已封禁 ' + u.username); loadUsers(uPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') } }
async function unbanUser(u) { try { await api.post(`/admin/users/${u.id}/unban`); toast('已解封 ' + u.username); loadUsers(uPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') } }
async function delUser(u) { if (!(await askConfirm({ title: '删除用户', msg: `确认删除用户 ${u.username}？其全部笔记/评论/数据将被清除，不可恢复！`, danger: true }))) return; try { await api.delete(`/admin/users/${u.id}`); toast('已删除用户'); loadUsers(uPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') } }
async function openManager(u) {
  // 用户列表一键设为辅助管理员（默认：审核/笔记/评论），精细权限在「管理员」模块调整
  if (!(await askConfirm({ title: '设为辅助管理员', msg: `确认将 ${u.username} 设为辅助管理员？（默认权限：审核/笔记/评论）` }))) return
  try {
    await api.post('/admin/managers', { user_id: u.id, role: 'moderator', perms: ['audit', 'notes', 'comments'] })
    toast('已设为辅助管理员，可在「管理员」模块调整权限')
    loadUsers(uPage.value)
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}

async function unpublishDoc(d) { if (!(await askConfirm({ title: '下架笔记', msg: `确认下架「${d.title}」？（转为私密）`, danger: true }))) return; try { await api.post(`/admin/docs/${d.id}/unpublish`); toast('已下架'); loadDocs(dPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') } }
async function delDoc(d) { if (!(await askConfirm({ title: '删除笔记', msg: `确认删除笔记「${d.title}」？不可恢复！`, danger: true }))) return; try { await api.delete(`/admin/docs/${d.id}`); toast('已删除笔记'); loadDocs(dPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') } }

async function approveAudit(a) { try { await api.post(`/admin/audits/${a.id}/approve`); toast('已通过审核'); loadAudits(aPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') } }
async function rejectAudit(a) {
  const reason = await askPrompt({ title: '拒绝原因', placeholder: '违规内容（将记录并通知）' })
  if (reason === null || !reason.trim()) return
  try { await api.post(`/admin/audits/${a.id}/reject`, { reason }); toast('已拒绝并下架'); loadAudits(aPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}

// ── 评论管理 ──
const cQuery = ref('')
const commentList = ref([])
const commentTotal = ref(0)
const cPage = ref(1)
async function loadComments(page) {
  cPage.value = page || 1
  try {
    const r = (await api.get('/admin/comments', { params: { q: cQuery.value, page: cPage.value, size: 20 } })).data
    commentList.value = r.items || []
    commentTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}
async function delComment(c) {
  if (!(await askConfirm({ title: '删除评论', msg: '确认删除该评论？', danger: true }))) return
  try { await api.delete(`/admin/comments/${c.id}`); toast('已删除评论'); loadComments(cPage.value) } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}

// ── 知屿币 ──
const coinUserQ = ref('')
const coinUserResults = ref([])
const coinSel = ref(null)
const noticeUserQ = ref('')
const noticeUserResults = ref([])
const noticeSelList = ref([])
const userSelOpen = ref({ coin: false, notice: false })
async function searchUsers(which) {
  const q = which === 'coin' ? coinUserQ.value : noticeUserQ.value
  if (!q.trim()) {
    if (which === 'coin') coinUserResults.value = []
    else noticeUserResults.value = []
    return
  }
  try {
    const r = (await api.get('/admin/users', { params: { q: q.trim(), size: 8 } })).data
    const items = r.items || []
    if (which === 'coin') coinUserResults.value = items
    else noticeUserResults.value = items
  } catch (e) {
    if (which === 'coin') coinUserResults.value = []
    else noticeUserResults.value = []
  }
}
function pickUser(which, u) {
  if (which === 'coin') {
    coinSel.value = { id: u.id, name: u.nickname || u.username }
    coinUserQ.value = u.nickname || u.username
  } else {
    // 通知：支持多选（去重）
    if (!noticeSelList.value.some(x => x.id === u.id)) {
      noticeSelList.value.push({ id: u.id, name: u.nickname || u.username })
    }
    noticeUserQ.value = ''
  }
  userSelOpen.value[which] = false
}
const coinAmount = ref(100)
const coinNote = ref('')
const coinLogs = ref([])
const coinTotal = ref(0)
const coinPage = ref(1)
async function grantCoins() {
  if (!coinSel.value || !coinAmount.value || coinAmount.value <= 0) { toast('请先选择用户并填写数量', 'err'); return }
  try {
    await api.post('/admin/coins/grant', { user_id: coinSel.value.id, amount: coinAmount.value, note: coinNote.value })
    toast(`已给 ${coinSel.value.name} 发放 ${coinAmount.value} 知屿币`)
    coinNote.value = ''
    coinSel.value = null
    coinUserQ.value = ''
    loadCoins(1)
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}
async function loadCoins(page) {
  coinPage.value = page || 1
  try {
    const r = (await api.get('/admin/coins/logs', { params: { page: coinPage.value, size: 20 } })).data
    coinLogs.value = r.items || []
    coinTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}

// ── 兑换码 ──
const codeAmount = ref(100)
const codeCount = ref(10)
const codeDays = ref(0)
const newCodes = ref([])
const codeList = ref([])
const codeTotal = ref(0)
const codePage = ref(1)
async function genCodes() {
  if (!codeAmount.value || codeAmount.value <= 0) { toast('请填写面值', 'err'); return }
  try {
    const r = (await api.post('/admin/codes/generate', { amount: codeAmount.value, count: codeCount.value, days: codeDays.value })).data
    newCodes.value = r.codes || []
    toast(`已生成 ${newCodes.value.length} 个兑换码`)
    loadCodes(1)
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}
async function loadCodes(page) {
  codePage.value = page || 1
  try {
    const r = (await api.get('/admin/codes', { params: { page: codePage.value, size: 20 } })).data
    codeList.value = r.items || []
    codeTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}
function copyCode(c) { navigator.clipboard?.writeText(c).then(() => toast('已复制：' + c)) }
function copyAllCodes() {
  const all = newCodes.value.join('\n')
  navigator.clipboard?.writeText(all).then(() => toast(`已复制全部 ${newCodes.value.length} 个兑换码`))
}

// ── 通知 ──
const noticeTarget = ref('all')
const noticeTargetOptions = [
  { value: 'all', label: '全站用户' },
  { value: 'one', label: '指定用户' },
]
const noticeUid = ref('')
// 通知：选择用户弹窗（列表直接勾选，搜索可选）
const userPickModal = ref(false)
const pickQ = ref('')
const pickUsers = ref([])
const pickTotal = ref(0)
const pickPage = ref(1)
const pickAll = ref([])
const pickedIds = ref([])
async function loadPickUsers(page) {
  pickPage.value = page || 1
  try {
    const r = (await api.get('/admin/users', { params: { q: pickQ.value, page: pickPage.value, size: 20 } })).data
    pickUsers.value = r.items || []
    pickTotal.value = r.total || 0
  } catch (e) { pickUsers.value = [] }
}
function openUserPick() {
  pickAll.value = [...noticeSelList.value]
  pickedIds.value = pickAll.value.map(x => x.id)
  pickQ.value = ''
  userPickModal.value = true
  loadPickUsers(1)
}
function syncPick(u) {
  const has = pickedIds.value.includes(u.id)
  if (has) {
    if (!pickAll.value.some(x => x.id === u.id)) pickAll.value.push({ id: u.id, name: u.nickname || u.username })
  } else {
    pickAll.value = pickAll.value.filter(x => x.id !== u.id)
  }
}
function confirmPick() {
  noticeSelList.value = [...pickAll.value]
  userPickModal.value = false
}

const noticeHistory = ref([])
async function loadNoticeHistory() {
  try { noticeHistory.value = ((await api.get('/admin/notices/history', { params: { size: 20 } })).data?.items) || [] } catch (e) { /* 权限不足 */ }
}

const noticeTitle = ref('')
const noticeContent = ref('')
async function sendNotice() {
  if (!noticeContent.value.trim()) { toast('通知内容不能为空', 'err'); return }
  if (noticeTarget.value === 'one' && !noticeSelList.value.length) { toast('请至少选择一个用户', 'err'); return }
  try {
    const target = noticeTarget.value === 'all' ? 'all' : noticeSelList.value.map(x => x.id)
    const r = (await api.post('/admin/notices', { target, title: noticeTitle.value, content: noticeContent.value })).data
    toast(`已发送给 ${r.sent} 位用户`)
    noticeContent.value = ''
    noticeSelList.value = []
    noticeUserQ.value = ''
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}

// ── 管理员管理 ──
const permKeys = ['audit', 'notes', 'comments', 'coins', 'codes', 'users', 'notices', 'admins']
const permLabels = { audit: '审核', notes: '笔记', comments: '评论', coins: '知屿币', codes: '兑换码', users: '用户', notices: '通知', admins: '管理员' }
const mgrUid = ref('')
const mgrList = ref([])
async function loadManagers() {
  try { mgrList.value = ((await api.get('/admin/managers')).data?.items) || [] } catch (e) { /* 权限不足 */ }
}
async function setManager(role, uid) {
  const target = uid || Number(mgrUid.value)
  if (!target) { toast('请填写用户 ID 或用户名', 'err'); return }
  const perms = role === 'moderator' ? ['audit', 'notes', 'comments'] : []
  try {
    await api.post('/admin/managers', { user_id: target, role, perms })
    toast(role === 'moderator' ? '已设为辅助管理员（默认：审核/笔记/评论）' : '已取消管理员')
    loadManagers()
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}
async function togglePerm(m, p) {
  const perms = new Set(m.perms || [])
  perms.has(p) ? perms.delete(p) : perms.add(p)
  try { await api.post('/admin/managers', { user_id: m.id, role: 'moderator', perms: [...perms] }); toast('权限已更新'); loadManagers() } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}
// 发币弹窗（用户管理行内直接发，不用搜人）
const coinForModal = ref(null)
function openCoinFor(u) {
  coinForModal.value = { id: u.id, name: u.nickname || u.username, amount: 100, note: '' }
}
async function submitCoinFor() {
  const m = coinForModal.value
  if (!m || !m.amount || m.amount <= 0) { toast('请填写数量', 'err'); return }
  try {
    await api.post('/admin/coins/grant', { user_id: m.id, amount: m.amount, note: m.note })
    toast(`已给 ${m.name} 发放 ${m.amount} 知屿币`)
    coinForModal.value = null
    loadCoins(1)
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}

// 权限设置弹窗
const permModal = ref(null)
function openPerm(m) {
  permModal.value = { id: m.id, username: m.username, nickname: m.nickname, perms: [...(m.perms || [])] }
}
async function savePerm() {
  try {
    await api.post('/admin/managers', { user_id: permModal.value.id, role: 'moderator', perms: permModal.value.perms })
    toast('权限已保存')
    permModal.value = null
    loadManagers()
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}
// 取消管理员（带确认弹窗）
async function removeManager(m) {
  if (!(await askConfirm({ title: '取消管理员', msg: `确认取消 ${m.nickname || m.username} 的辅助管理员身份？`, danger: true }))) return
  try {
    await api.post('/admin/managers', { user_id: m.id, role: 'user', perms: [] })
    toast('已取消管理员')
    loadManagers()
  } catch (e) { toast(e.response?.data?.error || '操作失败', 'err') }
}

// ── AI 每日摘要 ──
const digestList = ref([])
const digestTotal = ref(0)
const dgPage = ref(1)
async function loadDigests(page) {
  dgPage.value = page || 1
  try {
    const r = (await api.get('/admin/digests', { params: { page: dgPage.value, size: 20 } })).data
    digestList.value = r.items || []
    digestTotal.value = r.total || 0
  } catch (e) { digestList.value = [] }
}

// ── 每日一问管理（P2-29） ──
const dailyList = ref([])
const dailyTotal = ref(0)
const dailyPage = ref(1)
const dailyEdit = ref(null)
const dailyEditText = ref('')
async function loadDailyAdmin(page) {
  dailyPage.value = page || 1
  try {
    const r = (await api.get('/admin/daily', { params: { page: dailyPage.value, size: 20 } })).data
    dailyList.value = r.items || []
    dailyTotal.value = r.total || 0
  } catch (e) { dailyList.value = [] }
}
async function openDailyEdit(q) {
  try {
    const r = (await api.get(`/daily/${q.id}`)).data
    dailyEditText.value = r.question?.reference_answer || ''
  } catch (e) { dailyEditText.value = '' }
  dailyEdit.value = q
}
async function saveDailyRef() {
  if (!dailyEdit.value) return
  try {
    await api.post(`/daily/${dailyEdit.value.id}/reference`, { reference_answer: dailyEditText.value.trim() })
    toast(dailyEditText.value.trim() ? '参考答案已保存' : '参考答案已清空')
    dailyEdit.value = null
    loadDailyAdmin(dailyPage.value)
  } catch (e) { toast(e.response?.data?.error || '保存失败', 'err') }
}

// ── 备案管理 ──
const beian = ref({ icp_no: '', icp_link: '', gongan_no: '', gongan_link: '' })
// 页脚预览：图标随前端打包（官方图标本地化），链接留空时按备案号自动拼官方查询地址
const gonganIcon = '/gongan-beian.png'
const adminGonganHref = computed(() => {
  if (beian.value.gongan_link) return beian.value.gongan_link
  const code = String(beian.value.gongan_no || '').replace(/\D/g, '')
  return code ? `https://beian.mps.gov.cn/#/query/webSearch?code=${code}` : 'https://beian.mps.gov.cn/'
})
async function loadBeian() {
  try { Object.assign(beian.value, (await api.get('/admin/site-config')).data) } catch (e) { /* 权限不足 */ }
}
async function saveBeian() {
  try {
    await api.post('/admin/site-config', beian.value)
    toast('备案信息已保存，主页页脚将展示')
  } catch (e) { toast(e.response?.data?.error || '保存失败', 'err') }
}

// ── AI 日志 ──
const aiLogs = ref([])
const aiLogTotal = ref(0)
const aiPage = ref(1)
async function loadAiLogs(page) {
  aiPage.value = page || 1
  try {
    const r = (await api.get('/admin/ai-logs', { params: { page: aiPage.value, size: 20 } })).data
    aiLogs.value = r.items || []
    aiLogTotal.value = r.total || 0
  } catch (e) { /* 权限不足 */ }
}

onMounted(async () => {
  // 非管理员/辅助管理员禁止进入
  if (!auth.isLogin || !['admin', 'moderator'].includes(auth.user?.role)) {
    toast('无权限访问管理后台', 'err')
    router.replace('/')
    return
  }
  // 支持 /admin-panel?mod=xxx 直达模块
  const qm = route.query.mod
  if (qm && menus.some(m => m.id === qm)) mod.value = qm
  loadStats()
  loadUsers(1)
  loadDocs(1)
  loadAudits(1)
  loadComments(1)
  loadCoins(1)
  loadCodes(1)
  loadManagers()
  loadAiLogs(1)
})

onUnmounted(() => {
  window.removeEventListener('resize', resizeCharts)
  lineChart?.dispose()
  pieChart?.dispose()
  interactChart?.dispose()
})
</script>

<style scoped>
/* 批次 12：管理后台已脱离应用壳全屏（App.vue isAdminFull），页内不再有 60px 顶栏——
   侧栏从顶部起，内容顶部只留正常留白，不再双倍顶出。 */
.admin-panel { display: flex; min-height: 100vh; max-width: 1680px; margin: 0 auto; padding: var(--sp-6) var(--sp-6) 40px; gap: 20px; }
.ap-side {
  width: 232px; flex-shrink: 0;
  position: fixed; left: 0; top: 0; bottom: 0;
  overflow-y: auto;
  background: transparent;
  padding: 18px 14px;
  z-index: 50;
  border-radius: 0;
  border: none;
}
.ap-brand { font-weight: 700; font-size: 14px; padding: 6px 10px 14px; color: var(--text1); border-bottom: 1px solid var(--border); margin-bottom: var(--sp-2); display: flex; align-items: center; gap: var(--sp-2); }
.ap-brand .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.ap-nav-item .app-ic { width: 15px; height: 15px; }
.ap-nav { display: flex; flex-direction: column; gap: 6px; }
.ap-nav-item { display: flex; align-items: center; gap: 10px; padding: var(--sp-3) 14px; border: none; background: transparent; color: var(--text2); font-size: 14px; cursor: pointer; border-radius: 10px; text-align: left; line-height: 1.4; }
.ap-nav-item:hover { background: color-mix(in srgb, var(--text2) 10%, transparent); color: var(--text1); }
.ap-nav-item.on { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); font-weight: 600; }
.ap-foot { margin-top: var(--sp-3); padding-top: 10px; border-top: 1px solid var(--border); }
.ap-back { width: 100%; padding: var(--sp-2); border: 1px solid var(--border); background: transparent; color: var(--text2); border-radius: 9px; cursor: pointer; font-size: 12.5px; }
.ap-back:hover { color: var(--text1); }
.ap-main { flex: 1; min-width: 0; margin-top: 0; margin-left: 240px; }
/* 去掉模块大标题后，内容顶部保留间距（与侧边栏同高，不贴导航栏） */
.ap-main > section { padding-top: 14px; }
.ap-title { font-size: 18px; font-weight: 700; color: var(--text1); margin: var(--sp-1) 0 var(--sp-4); display: flex; align-items: center; gap: var(--sp-2); }
.ap-title .app-ic { width: 18px; height: 18px; color: var(--brand-1); }
.ap-sub { font-size: 12.5px; color: var(--text2); font-weight: 400; }
/* 统计卡片铺平：内容直接铺暖纸底，不再是白卡片墙；整排下面只留一条细分隔线 */
.stat-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; margin-bottom: 18px; border-bottom: 1px solid var(--border); padding-bottom: 6px; }
.stat-card { padding: 18px var(--sp-2) 14px; border: none; border-radius: 0; background: transparent; position: relative; overflow: hidden; }
.sc-icon { font-size: 22px; margin-bottom: var(--sp-2); display: flex; color: var(--brand-1); }
.sc-icon .app-ic { width: 22px; height: 22px; }
.st-ok { color: #16a34a; display: inline-flex; align-items: center; gap: var(--sp-1); }
.st-bad { color: #dc2626; display: inline-flex; align-items: center; gap: var(--sp-1); }
.st-miss { color: var(--text2); display: inline-flex; align-items: center; gap: var(--sp-1); }
/* 每日一问参考答案编辑（P2-29） */
.daily-edit-q { margin: 0 0 10px; font-weight: 700; color: var(--text1); font-size: 14px; line-height: 1.6; }
.daily-edit-cnt { margin-top: 6px; font-size: var(--fs-xs); color: var(--text2); text-align: right; font-variant-numeric: tabular-nums; }
.st-ok .app-ic, .st-bad .app-ic { width: 13px; height: 13px; }
.stat-card b { display: block; font-size: 26px; color: var(--text1); margin-bottom: var(--sp-1); }
.stat-card span { font-size: 12.5px; color: var(--text2); }
.stat-card.warn { cursor: pointer; }
.stat-card.warn b { color: #f59e0b; }
/* 仪表盘看板 */
.dash-grid { display: grid; grid-template-columns: 1.6fr 1fr; gap: 14px; }
.chart-row { display: flex; gap: var(--sp-6); }
.chart-col { flex: 1; }
.chart-label { font-size: 12.5px; color: var(--text2); margin-bottom: 10px; }
.bars { display: flex; align-items: flex-end; gap: 6px; height: 130px; }
.bar-wrap { flex: 1; display: flex; flex-direction: column; align-items: center; gap: var(--sp-1); }
.bar { width: 60%; max-width: 26px; min-height: 2px; border-radius: var(--r-xs) 4px 0 0; background: linear-gradient(180deg, var(--brand-1), var(--brand-2)); transition: height .3s; }
.bar.note { background: var(--brand-1); }
.bar-day { font-size: 10.5px; color: var(--text2); }
.quick-list { display: flex; flex-direction: column; gap: 6px; }
.quick-item { display: flex; align-items: center; gap: var(--sp-2); padding: 11px 14px; border-radius: 10px; border: 1px solid var(--border); background: transparent; color: var(--text1); font-size: 13.5px; cursor: pointer; text-align: left; }
.quick-item .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.quick-item:hover { background: color-mix(in srgb, var(--brand-1) 12%, transparent); border-color: color-mix(in srgb, var(--brand-1) 40%, transparent); }
/* 仪表盘底部：最新注册 / 最新笔记 */
.dash-bottom { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 14px; }
/* 圆环图 */
.echart-box { width: 100%; height: 240px; }
.echart-box.tall { height: 280px; }
.chart-pair { display: grid; grid-template-columns: 1.6fr 1fr; gap: 14px; margin-top: 14px; }
.rings-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 14px; }
.ring-card { border: 1px solid var(--border); border-radius: 14px; background: var(--btn-bg); padding: var(--sp-4); display: flex; flex-direction: column; align-items: center; gap: var(--sp-2); }
.ring-wrap { position: relative; width: 84px; height: 84px; }
.ring-wrap svg { width: 100%; height: 100%; transform: rotate(-90deg); }
.ring-bg { fill: none; stroke: color-mix(in srgb, var(--text2) 14%, transparent); stroke-width: 9; }
.ring-val { fill: none; stroke-width: 9; stroke-linecap: round; transition: stroke-dasharray .4s; }
.ring-num { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: var(--fs-lg); font-weight: 700; color: var(--text1); }
.ring-label { font-size: 12.5px; color: var(--text2); }
.dash-row { display: flex; align-items: center; gap: 10px; padding: var(--sp-2) 2px; border-bottom: 1px solid color-mix(in srgb, var(--border) 55%, transparent); font-size: var(--fs-md); }
.dash-row:last-child { border-bottom: none; }
.dr-name { flex: 1; min-width: 0; color: var(--text1); }
.dr-role { font-size: var(--fs-xs); padding: 1px 7px; border-radius: 999px; background: color-mix(in srgb, var(--text2) 16%, transparent); color: var(--text2); }
.dr-role.admin { background: color-mix(in srgb, #f59e0b 20%, transparent); color: #f59e0b; }
.dr-role.moderator { background: color-mix(in srgb, var(--brand-1) 20%, transparent); color: var(--brand-1); }
/* 模块提示小字（替代标题） */
.audit-tip { font-size: 12.5px; color: var(--text2); margin: 2px 0 14px; display: flex; align-items: flex-start; gap: 6px; }
.audit-tip .app-ic { width: 14px; height: 14px; flex: none; margin-top: 1px; }
/* AI 摘要卡片 */
.digest-card { border: 1px solid var(--border); border-radius: var(--r-md); background: var(--btn-bg); padding: 14px var(--sp-4); margin-bottom: 10px; }
.digest-head { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.digest-head b { color: var(--text1); font-size: 13.5px; }
.digest-body { margin: 0; color: var(--text2); font-size: var(--fs-md); line-height: 1.7; white-space: pre-wrap; }
.trend-card, .audit-card { border: 1px solid var(--border); border-radius: 14px; background: var(--btn-bg); padding: var(--sp-4); margin-bottom: var(--sp-3); }
.trend-card h3 { font-size: 14px; margin: 0 0 10px; color: var(--text1); display: flex; align-items: center; gap: 6px; }
.trend-card h3 .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.toolbar { display: flex; gap: var(--sp-2); margin-bottom: 14px; flex-wrap: wrap; align-items: center; }
/* 主题风格分段筛选（替代原生 select） */
.filter-seg { display: inline-flex; padding: 3px; border-radius: 999px; background: var(--btn-bg); border: 1px solid var(--border); }
.filter-seg button { border: none; background: transparent; color: var(--text2); font-size: 12.5px; padding: 5px var(--sp-3); border-radius: 999px; cursor: pointer; transition: background .2s, color .2s; }
.filter-seg button:hover { color: var(--text1); background: color-mix(in srgb, var(--text2) 10%, transparent); }
.filter-seg button.on { background: color-mix(in srgb, var(--brand-1) 16%, transparent); color: var(--brand-1); font-weight: 600; }
.ap-input { padding: var(--sp-2) var(--sp-3); border-radius: 9px; border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1); font-size: var(--fs-md); outline: none; min-width: 180px; }
.ap-input.sel { min-width: 120px; }
.ap-btn { padding: var(--sp-2) var(--sp-4); border: none; border-radius: 9px; cursor: pointer; font-size: var(--fs-md); background: var(--brand-1); color: #fff; font-weight: 600; transition: background .15s, transform .1s; display: inline-flex; align-items: center; gap: 5px; }
.ap-btn .app-ic { width: 13px; height: 13px; }
.ap-btn:hover { background: color-mix(in srgb, var(--brand-1) 82%, #000); }
.ap-btn:active { transform: scale(.97); }
.ap-btn.sm { padding: 5px 10px; font-size: var(--fs-sm); }
.ap-btn.danger { background: #e5484d; }
.ap-btn.ghost { background: transparent; border: 1px solid var(--border); color: var(--text2); }
.ap-btn:disabled { opacity: .5; cursor: not-allowed; }
/* 批量操作栏 */
.batch-bar { display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; margin-bottom: var(--sp-3); padding: 10px var(--sp-3); border: 1px solid var(--border); border-radius: var(--r-md); background: var(--btn-bg); }
.batch-count { font-size: 12.5px; color: var(--text2); margin-right: 2px; white-space: nowrap; }
.batch-bar .ap-btn:disabled { opacity: .45; cursor: not-allowed; }
/* 多选列 */
.sel-col { width: 34px; }
.sel-col input, .sel-cell input, .card-check { width: 16px; height: 16px; accent-color: var(--brand-1); cursor: pointer; }
.card-check { flex: none; margin-top: 2px; }
/* 表格横向滚动容器：窄屏上表格保持自然列宽、横向滚，不把字压成竖排 */
.ap-table-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.ap-table { width: 100%; border-collapse: collapse; font-size: var(--fs-md); }
.ap-table th { text-align: left; padding: 9px 10px; color: var(--text2); font-weight: 600; border-bottom: 1px solid var(--border); white-space: nowrap; }
.ap-table td { padding: 9px 10px; color: var(--text1); border-bottom: 1px solid color-mix(in srgb, var(--border) 60%, transparent); }
.ap-table .ellipsis { max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ops { display: flex; gap: 6px; flex-wrap: wrap; }
/* 表格操作列按钮：淡雅描边风（不再用大红块/大蓝块） */
.ops .ap-btn.sm {
  background: transparent;
  border: 1px solid color-mix(in srgb, var(--text2) 32%, transparent);
  color: var(--text2);
  padding: 3px 10px;
  font-size: var(--fs-sm);
  border-radius: var(--r-sm);
  transition: all .15s;
}
.ops .ap-btn.sm:hover { color: var(--text1); border-color: var(--text1); background: color-mix(in srgb, var(--text2) 8%, transparent); }
.ops .ap-btn.sm.danger { color: #e5484d; border-color: color-mix(in srgb, #e5484d 45%, transparent); }
.ops .ap-btn.sm.danger:hover { background: color-mix(in srgb, #e5484d 12%, transparent); border-color: #e5484d; }
.role-tag { padding: 2px var(--sp-2); border-radius: 999px; font-size: 11.5px; }
.role-tag.admin { background: color-mix(in srgb, #f59e0b 20%, transparent); color: #f59e0b; }
.role-tag.moderator { background: color-mix(in srgb, var(--brand-1) 20%, transparent); color: var(--brand-1); }
.role-tag.user { background: color-mix(in srgb, var(--text2) 16%, transparent); color: var(--text2); }
.audit-tag { padding: 2px var(--sp-2); border-radius: 999px; font-size: 11.5px; }
.audit-tag.approved { background: color-mix(in srgb, #22c55e 18%, transparent); color: #22c55e; }
.audit-tag.pending { background: color-mix(in srgb, #f59e0b 18%, transparent); color: #f59e0b; }
.audit-tag.blocked { background: color-mix(in srgb, #e5484d 18%, transparent); color: #e5484d; }
.page-bar { display: flex; gap: var(--sp-3); align-items: center; justify-content: center; margin-top: var(--sp-4); color: var(--text2); font-size: var(--fs-md); }
.form-card { border: 1px solid var(--border); border-radius: 14px; background: var(--btn-bg); padding: var(--sp-4); margin-bottom: 18px; }
.form-card h3 { font-size: 14px; margin: 0 0 var(--sp-3); color: var(--text1); }
.form-row { display: flex; gap: var(--sp-2); flex-wrap: wrap; margin-bottom: 10px; }
.form-row .ap-input { flex: 1; min-width: 140px; }
.ap-input.ta { min-height: 140px; resize: vertical; width: 100%; font-size: 14px; line-height: 1.7; }
.nowrap { white-space: nowrap; }
.beian-label { width: 90px; flex-shrink: 0; font-size: var(--fs-md); color: var(--text2); display: flex; align-items: center; }
.beian-preview { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-4); min-height: 24px; }
.beian-preview-link { color: var(--text2); font-size: var(--fs-sm); text-decoration: none; display: inline-flex; align-items: center; gap: var(--sp-1); }
.beian-preview-link:hover { color: var(--text1); }
.beian-preview-hint { color: var(--text2); font-size: var(--fs-sm); opacity: .7; }
.beian-icon { height: 16px; width: auto; display: block; flex-shrink: 0; }
.ap-sec { font-size: 14px; margin: var(--sp-4) 0 10px; color: var(--text1); display: flex; align-items: center; gap: 6px; }
.ap-sec .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.empty-tip .app-ic { width: 16px; height: 16px; color: var(--brand-1); }
.digest-head b { display: inline-flex; align-items: center; gap: 5px; }
.digest-head b .app-ic { width: 14px; height: 14px; color: var(--brand-1); }
.modal-head b { display: inline-flex; align-items: center; gap: 6px; }
.modal-head b .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.mono { font-family: Consolas, monospace; letter-spacing: .5px; }
.code-box { margin-top: var(--sp-3); padding: var(--sp-3); border-radius: 10px; background: color-mix(in srgb, var(--brand-1) 8%, transparent); border: 1px dashed color-mix(in srgb, var(--brand-1) 40%, transparent); }
.code-box-head { font-size: 12.5px; color: var(--text2); margin-bottom: var(--sp-2); }
.code-list { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-bottom: 10px; }
.code-chip { padding: var(--sp-1) 10px; border-radius: var(--r-sm); background: var(--bg); border: 1px solid var(--border); font-family: Consolas, monospace; font-size: 12.5px; color: var(--text1); cursor: pointer; }
.code-chip:hover { border-color: var(--brand-1); color: var(--brand-1); }
.perm-cell { display: flex; flex-wrap: wrap; gap: var(--sp-1) 10px; }
.perm-item { display: inline-flex; align-items: center; gap: 3px; font-size: var(--fs-sm); color: var(--text2); cursor: pointer; }
.perm-item input { accent-color: var(--brand-1); }
.perm-item.big { display: flex; align-items: center; gap: 10px; padding: 10px var(--sp-3); border-radius: 10px; margin-bottom: 6px; font-size: 14px; color: var(--text1); background: var(--btn-bg); border: 1px solid var(--border); }
.perm-item.big input { width: 16px; height: 16px; }
/* 用户选择器（搜索下拉） */
.user-pick { position: relative; flex: 1; min-width: 160px; }
.user-pick .ap-input { width: 100%; box-sizing: border-box; }
.user-sel {
  position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 60;
  background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
  max-height: 220px; overflow-y: auto; box-shadow: 0 10px 30px rgba(0, 0, 0, .3);
}
.user-sel-item { padding: 9px var(--sp-3); font-size: var(--fs-md); color: var(--text1); cursor: pointer; }
.user-sel-item:hover { background: color-mix(in srgb, var(--brand-1) 14%, transparent); }
.user-picked { display: inline-flex; align-items: center; gap: 6px; margin-top: 6px; font-size: 12.5px; color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 14%, transparent); padding: var(--sp-1) 10px; border-radius: 999px; }
.user-picked-list { display: flex; flex-wrap: wrap; gap: 6px; }
/* 选择用户弹窗列表 */
.modal.mid { width: min(520px, 94vw); }
.pick-list { margin-top: var(--sp-3); max-height: 340px; overflow-y: auto; display: flex; flex-direction: column; gap: var(--sp-1); }
.pick-item { display: flex; align-items: center; gap: 10px; padding: 9px var(--sp-3); border-radius: 9px; font-size: 13.5px; color: var(--text1); cursor: pointer; }
.pick-item:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.pick-item input { width: 15px; height: 15px; accent-color: var(--brand-1); }
.up-clear { border: none; background: transparent; color: inherit; cursor: pointer; font-size: var(--fs-sm); }
.empty-tip { color: var(--text2); font-size: 13.5px; padding: 30px; text-align: center; }
.audit-head { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.audit-head b { color: var(--text1); }
.ap-meta { color: var(--text2); font-size: var(--fs-sm); white-space: nowrap; }
.audit-content { color: var(--text2); font-size: var(--fs-md); margin: 0 0 10px; max-height: 90px; overflow: hidden; white-space: pre-line; }
.audit-ops { display: flex; gap: var(--sp-2); }
.modal-mask { position: fixed; inset: 0; z-index: 300; background: rgba(0,0,0,.55); display: flex; align-items: center; justify-content: center; padding: 20px; }
.modal { width: min(680px, 94vw); max-height: 86vh; display: flex; flex-direction: column; border-radius: 14px; background: var(--bg); border: 1px solid var(--border); overflow: hidden; }
.modal-head { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; border-bottom: 1px solid var(--border); color: var(--text1); }
.modal-close { border: none; background: transparent; color: var(--text2); font-size: var(--fs-lg); cursor: pointer; }
.modal-body { padding: var(--sp-4) 18px; overflow-y: auto; color: var(--text1); font-size: 13.5px; line-height: 1.7; }
.preview-raw { margin: 0; white-space: pre-wrap; word-break: break-word; font-family: inherit; color: var(--text1); }
.modal-foot { padding: var(--sp-3) 18px; border-top: 1px solid var(--border); display: flex; justify-content: flex-end; gap: var(--sp-2); }
.modal.small { width: min(420px, 92vw); }
.ap-input.w100 { width: 100%; box-sizing: border-box; }
/* 主题 toast */
.ap-toasts { position: fixed; top: 74px; right: 20px; z-index: 400; display: flex; flex-direction: column; gap: var(--sp-2); }
.ap-toast {
  padding: 10px 18px; border-radius: var(--r-md); font-size: var(--fs-md); font-weight: 600;
  background: var(--bg); border: 1px solid var(--border); color: var(--text1);
  box-shadow: 0 8px 30px rgba(0, 0, 0, .3);
  max-width: 360px;
}
.ap-toast.err { border-color: #e5484d; color: #e5484d; }
.toast-enter-active, .toast-leave-active { transition: opacity .25s, transform .25s; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateX(16px); }

@media (max-width: 900px) {
  .admin-panel { flex-direction: column; padding: var(--sp-4) var(--sp-3) var(--sp-8); }
  .ap-side { width: 100%; position: static; margin-top: 0; max-height: none; overflow-y: visible; padding: 0 0 var(--sp-2); }
  .ap-brand { display: none; }
  /* 顶部导航：单行横向滚动，不换行成格子（格子会把按钮压成竖排字） */
  .ap-nav { flex-direction: row; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; -webkit-overflow-scrolling: touch; padding-bottom: var(--sp-1); }
  .ap-nav::-webkit-scrollbar { display: none; }
  .ap-nav-item { flex-shrink: 0; white-space: nowrap; padding: 9px var(--sp-3); }
  .ap-main { margin-top: 10px; margin-left: 0; }
  /* 数据卡：5 列 → 2 列，最后一张跨两列；标签永不竖排 */
  .stat-grid { grid-template-columns: repeat(2, 1fr); gap: 10px; }
  .stat-card:last-child { grid-column: span 2; }
  .stat-card { padding: 14px; }
  .stat-card b { font-size: 22px; }
  .stat-card span { white-space: nowrap; }
  /* 图表 + 快捷入口 + 底部两栏：上下堆叠，按钮全宽不竖排 */
  .chart-pair { grid-template-columns: 1fr; }
  .dash-bottom { grid-template-columns: 1fr; }
  .quick-item { white-space: nowrap; }
  /* 表格 → 卡片：每行一张卡，字段按“标签：值”排布，操作按钮成行；不再横向滚动 */
  .ap-table-wrap { overflow-x: visible; margin: 0; }
  .ap-table { font-size: var(--fs-md); min-width: 0; }
  .ap-table thead { display: none; }
  .ap-table, .ap-table tbody, .ap-table tr, .ap-table td { display: block; width: 100%; box-sizing: border-box; }
  .ap-table tr { border: 1px solid var(--border); border-radius: var(--r-md); background: var(--btn-bg); padding: 10px 14px; margin-bottom: 10px; }
  .ap-table td { display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-3); padding: var(--sp-1) 0; border-bottom: 1px solid color-mix(in srgb, var(--border) 45%, transparent); overflow-wrap: anywhere; }
  .ap-table td:last-child { border-bottom: none; }
  .ap-table td::before { content: attr(data-label); flex: none; font-size: var(--fs-sm); color: var(--text2); }
  .ap-table td .ellipsis, .ap-table .ellipsis { max-width: none; white-space: normal; }
  .ap-table td.ops { display: flex; flex-wrap: wrap; gap: 6px; padding-top: var(--sp-2); }
  .ap-table td.ops::before { display: none; }
  .ops { flex-direction: row; }
  .sel-col input, .sel-cell input, .card-check { width: 18px; height: 18px; }
  /* 批量栏在手机端贴紧内容 */
  .batch-bar { padding: var(--sp-2) 10px; gap: 6px; }
}
</style>

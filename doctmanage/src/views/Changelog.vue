<!-- 更新日志：左侧竖轨时间线，版本节点连到右侧详情卡 -->
<template>
  <div class="kb-site changelog-page">
    <div class="st-grain" aria-hidden="true"></div>
    <div class="st-wrap">
    <div class="st-head reveal">
      <p class="st-kicker">CHANGELOG · 版本档案</p>
      <h1 class="st-title">更新日志</h1>
      <p class="st-desc">知屿知识库的每一次迭代，都记录在这里。</p>

      <div class="cl-subscribe">
        <div class="sub-info">
          <AppIcon name="bell" class="sub-icon" />
          <div>
            <p class="sub-title">订阅更新 · 当前版本 v{{ canonicalVersion }}</p>
            <p class="sub-desc">新版本发布时，用 RSS 阅读器订阅本页，第一时间看到更新。</p>
          </div>
        </div>
        <div class="sub-actions">
          <a class="st-btn solid" href="/changelog.xml" target="_blank" rel="noopener">RSS 订阅</a>
          <button type="button" class="st-btn" @click="copyRss"><AppIcon name="copy" />复制 RSS 链接</button>
        </div>
        <p v-if="rssCopied" class="sub-copied">RSS 链接已复制：{{ rssUrl }}</p>
        <p v-if="loadError" class="sub-warn" role="alert">最新版本信息没拉到，下方是已记录的日志，可能还不是最新。
          <button type="button" class="sub-retry" :disabled="loading" @click="loadVersion">{{ loading ? '正在重新加载…' : '重新加载' }}</button>
        </p>
      </div>
    </div>

    <div class="cl-timeline">
      <div
        v-for="(v, idx) in visibleVersions"
        :key="v.version"
        :id="'v' + v.version"
        class="tl-item"
        :class="{ on: activeVersion === v.version, last: idx === visibleVersions.length - 1 }"
      >
        <div class="tl-meta">
          <button type="button" class="tl-ver" @click="goVersion(v.version)">
            v{{ v.version }}
            <span v-if="v.latest" class="tl-latest">最新</span>
          </button>
          <div class="tl-date">{{ v.date }}</div>
        </div>

        <div class="tl-body">
          <span class="tl-dot" :class="{ latest: !!v.latest }" aria-hidden="true"></span>
          <span class="tl-connector" aria-hidden="true"></span>

          <article class="detail-card">
            <div class="detail-head">
              <h2 class="detail-version">v{{ v.version }}</h2>
              <span class="detail-date">{{ v.date }}</span>
            </div>
            <p class="detail-summary">{{ v.summary }}</p>

            <div class="detail-section" v-for="(items, cat) in v.sections" :key="cat">
              <h3 class="section-title">
                <span class="section-badge" :class="'badge-' + cat">{{ catLabel(cat) }}</span>
              </h3>
              <div class="section-item" v-for="(item, i) in items" :key="i">
                <span class="item-no">{{ String(i + 1).padStart(2, '0') }}</span>
                <div class="item-body">
                  <h4>{{ item.title }}</h4>
                  <p v-if="item.desc">{{ item.desc }}</p>
                </div>
              </div>
            </div>
          </article>
        </div>
      </div>
    </div>
    <div v-if="!showAllVersions && displayVersions.length > 6" class="cl-more">
      <button type="button" class="st-btn" @click="showAllVersions = true">展开更早的 {{ displayVersions.length - 6 }} 个版本</button>
    </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import '@/design/site.css'
import { useSiteReveal } from '@/design/siteReveal.js'
import AppIcon from '@/design/AppIcon.vue'
import { openExternal } from '@/utils/openExternal.js'
import pkg from '../../package.json'
import { fetchVersionInfo } from '@/utils/downloads.js'

useSiteReveal()

// 当前版本以服务器 downloads/version.json 为准（与下载页/应用内更新同一来源），
// package.json 只作离线兜底。服务器版比下方静态日志新时，顶部自动补一条精简条目，
// 不再出现「当前版本尚未写入日志」；静态条目保持短句（yao 定案：日志精简、别几千字）。
const canonicalVersion = ref(pkg.version)
const serverBuild = ref(null)
const serverNotes = ref([])
const loading = ref(false)
const loadError = ref(false)
async function loadVersion() {
  loading.value = true
  try {
    const j = await fetchVersionInfo()
    if (j.version) canonicalVersion.value = j.version
    if (j.androidBuild) serverBuild.value = j.androidBuild
    // notes 每条是整批长说明，日志页只取前三条的首句精简展示（几条短句）
    serverNotes.value = j.notes.slice(0, 3).map((n) => {
      const first = String(n || '').split('。')[0]
      return first.length > 140 ? first.slice(0, 140) + '…' : first
    }).filter(Boolean)
    loadError.value = false
  } catch { loadError.value = true }
  loading.value = false
}
onMounted(loadVersion)

const rssUrl = ref('')
const rssCopied = ref(false)
const copyRss = async () => {
  rssUrl.value = window.location.origin + '/changelog.xml'
  try {
    await navigator.clipboard.writeText(rssUrl.value)
    rssCopied.value = true
  } catch {
    rssCopied.value = false
    openExternal(rssUrl.value)
  }
}

const activeVersion = ref('')

const CAT = { feat: '新功能', new: '新功能', fixed: '修复', improved: '改进' }
const catLabel = (k) => CAT[k] || k

const goVersion = (ver) => {
  activeVersion.value = ver
  if (window.location.hash !== '#v' + ver) {
    history.replaceState(null, '', '#v' + ver)
  }
  const el = document.getElementById('v' + ver)
  if (!el) return
  const y = el.getBoundingClientRect().top + window.scrollY - 72
  window.scrollTo({ top: y, behavior: 'smooth' })
}

// 滚动时高亮当前版本节点
let ticking = false
const onScroll = () => {
  if (ticking) return
  ticking = true
  requestAnimationFrame(() => {
    ticking = false
    const cards = document.querySelectorAll('.tl-item')
    let current = activeVersion.value
    for (const card of cards) {
      if (card.getBoundingClientRect().top <= 120) {
        current = card.id.replace(/^v/, '')
      }
    }
    if (current) activeVersion.value = current
  })
}
onMounted(() => {
  if (versions[0]) activeVersion.value = versions[0].version
  window.addEventListener('scroll', onScroll, { passive: true })
  onScroll()
})
onUnmounted(() => window.removeEventListener('scroll', onScroll))

const versions = [
  {
    version: '1.17.6', date: '2026-12-29', latest: true,
    summary: '好友能设备注了，备注名在好友列表、消息列表和聊天顶栏都显示；单聊能搜全部聊天记录，消息页能一键全部已读。',
    sections: {
      feat: [
        { title: '好友备注与搜记录', desc: '好友备注在好友列表、消息列表和聊天顶栏都显示，广场「关注」动态修好了；单聊能搜全部聊天记录，点结果直接回到那条消息，消息页能一键全部已读。' },
      ],
      fixed: [
        { title: '平板收拢', desc: '平板上消息、群聊、书房文件夹和回收站都收拢对齐了，不再拉满整屏。' },
      ],
    },
  },
  {
    version: '1.17.5', date: '2026-12-29',
    summary: '平板上学习闪卡、专注和计划、AI 对话和搜索都收拢对齐了，不再拉满整屏；任务中心、商城、阅览室换了新样子，导出选篇一页搞定，AI 出题能多选笔记、也能按主题出。',
    sections: {
      feat: [
        { title: '出题与导出', desc: 'AI 出题能多选笔记、也能按主题出；导出选篇一页就能搞定。' },
      ],
      fixed: [
        { title: '平板与页面', desc: '平板上学习闪卡、专注和计划、AI 对话和搜索收拢对齐不再拉满整屏，设置、广场喂养记录更整齐；任务中心、商城、阅览室换了新样子。' },
      ],
    },
  },
  {
    version: '1.17.4', date: '2026-12-29',
    summary: '导入文件修好了，PPT、PDF、Word 能读成笔记；群聊不再加载失败；商城、任务中心、阅览室重做了；AI 出题题型补齐。',
    sections: {
      feat: [
        { title: '导入与出题', desc: 'PPT、PDF、Word 能读成笔记；AI 出题题型补齐，判断和主观题也能出，知屿 AI 更会自己判断该做什么。' },
      ],
      fixed: [
        { title: '群聊与页面', desc: '群聊不再加载失败；商城、任务中心、阅览室重做了；聊天长按菜单变小了，不再冲出屏幕。' },
      ],
    },
  },
  {
    version: '1.17.3', date: '2026-12-29',
    summary: '手写大笔记更跟手，缩放和橡皮不卡；编辑器表格英文数字不再变黑块；问 AI「你会做什么」不再误弹存笔记卡。',
    sections: {
      feat: [
        { title: '手写跟手', desc: '大笔记缩放和橡皮不卡，书写更跟手。' },
      ],
      fixed: [
        { title: '编辑器与 AI', desc: '表格里的英文数字不再变黑块；问 AI「你会做什么」不再误弹存笔记卡；今日闪卡平板不拉满屏，商城余额查不到会明说。' },
      ],
    },
  },
  {
    version: '1.17.2', date: '2026-12-29',
    summary: '手写大笔记打开和书写更流畅，几万笔不卡；评论打 @ 能选到作者，点通知能定位到那条评论；群里 @ 提醒不再漏。',
    sections: {
      feat: [
        { title: '手写性能', desc: '大笔记打开和书写更流畅，几万笔不卡。' },
      ],
      fixed: [
        { title: '@提醒补齐', desc: '评论打 @ 能选到作者，点通知定位到那条评论；群里 @ 提醒不再漏；平板消息页和宠物位置顺了。' },
      ],
    },
  },
  {
    version: '1.17.1', date: '2026-12-28',
    summary: '有人 @ 你，通知点开直接定位到那条群消息或评论；评论和群聊打 @ 能选人；通知未读不再重复算；崩溃自动上报。',
    sections: {
      feat: [
        { title: '@提醒定位', desc: '群聊与评论里 @ 人会提醒对方，通知点开直达那条消息/评论并高亮，找不到会明说。' },
      ],
      fixed: [
        { title: '未读与崩溃', desc: '通知未读数不再重复计算；崩溃会自动上报方便修问题。' },
      ],
    },
  },
  {
    version: '1.17.0', date: '2026-12-28',
    summary: '文件上传修好；手写页能收工具栏、缩放、局部擦；AI 出题一题一页、能按主题出题；聊天能发语音；合集整本导出/整包导入；徽章可卸下重戴。',
    sections: {
      feat: [
        { title: '手写与出题', desc: '手写页工具栏可收起、画布可缩放、橡皮局部擦，几万笔不卡；AI 出题横向一题一页，原文依据点开高亮，能按主题出题。' },
        { title: '消息与合集', desc: '聊天能发语音消息；合集整本导出、整包导入，广场只占一个入口。' },
      ],
      fixed: [
        { title: '上传与宠物', desc: '各种文件都能正常上传；宠物气泡跟随宠物，深色主题下「已喂食」看得清；平板返回不再跳。' },
      ],
    },
  },
  {
    version: '1.16.0', date: '2026-12-15',
    summary: '宠物全站统一（大小位置不跳、单击拖动/双击摸摸/长按五项菜单）；切页不闪不透；广场合集大横幅轮播；AI 记忆自动记；外部接入发链接即可配对。',
    sections: {
      feat: [
        { title: '宠物与主页', desc: '宠物大小位置全站统一、切页不跳；主页快捷与合集对齐，签名毛玻璃框回来。' },
        { title: '广场与消息', desc: '合集改大横幅轮播两边露头；消息菜单收建群与消息设置，广场右上只留搜索。' },
        { title: 'AI 与外部接入', desc: 'AI 自己记长期偏好不用逐条确认；外部接入发 skill 链接就能配对。' },
      ],
      fixed: [
        { title: '切页与主题', desc: '切页面不再闪、不透上一页；深色主题下二维码白底黑点能扫；改了东西相关页面自动刷新。' },
      ],
    },
  },
  {
    version: '1.15.0', date: '2026-12-02',
    summary: '主题定案墨白（默认）/玄黑/蓝天/暖纸；商城与宠物上线，买的东西真生效；导出收成一个入口进任务中心。',
    sections: {
      feat: [
        { title: '主题与商城', desc: '四主题顺序定案，墨白为默认；知屿币商城与宠物上线，解锁按稀有度定价。' },
        { title: '导出与任务中心', desc: '一个导出入口选格式进队列，AI 出题、导入、OCR 等长任务统一在任务中心看。' },
      ],
    },
  },
  {
    version: '1.14.11', date: '2026-11-30',
    summary: '提示不再叠加（检查更新连点也只有一条）；安卓检查更新走真流程（有新版直接弹更新弹窗）；PC 侧栏迁移补完。',
    sections: {
      feat: [
        { title: '安卓检查更新走真流程', desc: '安卓在设置里点检查更新，现在直接读服务器 version.json：有新版就弹出更新弹窗（和开机自动检查同一张），点立即更新下安装包；没新版才说“已是最新版本”。之前走的是桌面版通道，有新版也只弹一句 toast、没法下载。' },
      ],
      fixed: [
        { title: '提示单例', desc: '同一条提示 3 秒内只弹一次，弹新提示前先清掉旧的；全局最多同时显示 1 条，相同内容自动合并。设置里连点 5 次检查更新，也只有 1 条“已是最新版本”，不再满屏叠十几个。' },
        { title: 'PC 侧栏迁移补完', desc: '桌面端切侧栏的 Rust 部分补完（标题栏条带可拖拽、最小窗口宽提到 1080px）；灰度开关仍默认关，桌面行为不变。' },
      ],
    },
  },
  {
    version: '1.14.10', date: '2026-11-30',
    summary: '引导与功能页文案按当前产品重写；收藏可取消（先确认）；学习统计零数据有引导、热力图加图例；我页笔记 tab 可切格子/列表；安卓平板顶栏不再空出 140px。',
    sections: {
      feat: [
        { title: '引导与功能页文案重写', desc: '按当前产品（左侧栏 + 暖纸 + 全屏阅读 + 每日简报）重写引导页与功能页，去掉三套主题、修改记录、右上角 AI、右侧大纲、学习落地页这些过时说法。' },
        { title: '我页笔记 tab 视图切换', desc: '我的页面笔记 tab 可以切格子/列表：默认封面文件夹格子，列表逐条看标题、摘要、日期与计数，选择会被记住。' },
        { title: '学习统计空态与图例', desc: '零数据时不再是一页 0：显示“还没有学习记录”引导 + 去读一篇笔记；热力图下方加少/多图例（5 级色块）。' },
      ],
      fixed: [
        { title: '收藏取消确认', desc: '收藏页每行加 × 按钮，点后先弹确认（带笔记标题），确认后才取消收藏，不怕手滑误删。' },
        { title: '默认 token 改暖纸', desc: ':root 默认从 Vite 蓝紫改成暖纸，漏加主题属性的页面不再掉回蓝紫。' },
        { title: '安卓平板顶栏死区', desc: '顶栏 140px 窗口按钮区只在桌面端留，安卓上不再空出一段空白。' },
      ],
    },
  },
  {
    version: '1.14.9', date: '2026-11-30',
    summary: '阅读进度存云端（换设备也带走），读到 98% 自动标记读完；阅览室云端优先、本地兜底。',
    sections: {
      feat: [
        { title: '云端阅读进度', desc: '阅读进度（读到百分之几、读到哪章、是否读完）存到服务器，换手机、换电脑也带走；阅读器滚动时同步，失败只留本地不打扰阅读。' },
        { title: '阅览室云端优先', desc: '阅览室的“已读至…”与百分比优先读云端，清掉本地缓存后仍能显示，本地只作兜底。' },
      ],
      fixed: [
        { title: '读完自动标记', desc: '读到 98% 自动标记读完，进档案，不用手动记。' },
      ],
    },
  },
  {
    version: '1.14.8', date: '2026-11-30',
    summary: '登录页加「忘记密码？」：邮箱验证码 + 新密码，无需登录就能重置。',
    sections: {
      feat: [
        { title: '忘记密码', desc: '密码登录页加“忘记密码？”入口：填邮箱、收验证码、设新密码，不用登录就能重置；重置成功后自动回填邮箱，切回密码登录。' },
      ],
    },
  },
  {
    version: '1.14.7', date: '2026-11-30',
    summary: '商城兑换先弹确认，积分不足按钮置灰；书房页内搜索标题与内容，文件夹行加「···」菜单（手机可重命名/删除）。',
    sections: {
      feat: [
        { title: '书房页内搜索', desc: '书房顶部加搜索框，搜标题或内容，跨文件夹；没有命中时提示“没有找到「X」相关的笔记”。' },
        { title: '文件夹「···」菜单', desc: '每个文件夹行加「···」按钮，手机上也能重命名/删除文件夹（之前只能桌面右键）。' },
      ],
      fixed: [
        { title: '商城兑换确认', desc: '兑换前先弹确认（商品名 + 消耗 + 当前积分）；积分不足时按钮置灰显示“积分不足”，点不下去。' },
      ],
    },
  },
  {
    version: '1.14.6', date: '2026-11-30',
    summary: '首页加载改成骨架屏，加载失败可重试；待复习条带显示今日已读与连续天数。',
    sections: {
      feat: [
        { title: '首页骨架屏', desc: '首页加载时先显示 3 组灰块占位（和真实简报同高），数据到了直接换成文字，不再是一片空白。' },
        { title: '加载失败可重试', desc: '简报加载失败时显示“简报加载失败，重新加载”，不再静默假装空数据。' },
        { title: '今日已读与连续天数', desc: '待复习条带显示“今日已读 X 篇 · 连续 Y 天”，每天的坚持看得见。' },
      ],
    },
  },
  {
    version: '1.14.5', date: '2026-11-30',
    summary: '应用层去渐变/去蓝紫（阅读器、消息、话题、编辑器统一铜棕扁平）；验证码自动填只在开发构建里生效。',
    sections: {
      fixed: [
        { title: '去渐变/去蓝紫', desc: '阅读器橙色星/雷达、消息 AI 蓝紫头像气泡、话题与编辑器品牌渐变、编辑器 AI 青紫工具条与绿色接受按钮，全部改成扁平铜棕。' },
        { title: '验证码自动填隔离', desc: '开发模式自动填验证码只在开发构建里生效，生产包里永远不会自动填。' },
      ],
    },
  },
  {
    version: '1.14.4', date: '2026-11-30',
    summary: '广场加载改成骨架屏（先占位再出字），标签栏下滑吸顶；下载页安卓体积改成实测 43MB，安装包去掉 debug 文件名；更新日志补上 1.14.1–1.14.3。',
    sections: {
      feat: [
        { title: '广场骨架屏', desc: '信息流加载时不再是一句“加载中…”：先显示 3 组灰块占位（头像、标题、正文行），和真实卡片同高同宽，数据到了直接换成文字，像牛客/力扣那样。' },
        { title: '广场标签栏吸顶', desc: '下滑时推荐/关注/最新/热门标签栏贴在顶栏下方常驻，不用滑回顶部就能切换；话题行随内容正常滚走。' },
      ],
      fixed: [
        { title: '下载页体积改成实测值', desc: '安卓安装包标注从“约 9MB”改成实测“约 43MB”；安装包文件名去掉 debug（zhiyu-android.apk），应用内更新弹窗同步指向新地址。' },
        { title: '更新日志补齐', desc: '补上 1.14.1、1.14.2、1.14.3 三版记录，最新标记移到当前版。' },
      ],
    },
  },
  {
    version: '1.14.3', date: '2026-11-30',
    summary: '笔记封面、用户等级、应用内更新弹窗、开屏海报、我页文件夹格子、管理后台移动端、设置排版；收藏页与动态页重做。',
    sections: {
      feat: [
        { title: '笔记封面', desc: '编辑器可以设封面（上传图片）；阅览室按封面展示，没有封面的按科目配色生成书脊封面，像书店一样。' },
        { title: '用户等级', desc: '写笔记、被点赞、被收藏都会涨经验，Lv.1 见习笔者到 Lv.5 泰山北斗；头像旁和广场作者名旁显示 LV 徽章与称号。' },
        { title: '应用内更新', desc: '安卓打开时查服务器 version.json，有新版弹牛客式更新弹窗，点立即更新直接下安装包，不用再等我发文件。' },
        { title: '开屏海报', desc: '打开软件先是一张暖纸开屏（屿印 + 记录与思考 + 加载条），第一屏就绪后淡出，全端通用。' },
        { title: '我页文件夹格子', desc: '我的页面笔记 tab 不再一页列完全部笔记，改成封面文件夹格子（全部笔记/各文件夹/未分类），点进书房对应文件夹。' },
      ],
      fixed: [
        { title: '管理后台移动端', desc: '侧栏变顶部横向导航，数据卡 5 列变 2 列，表格横向滚动，标签不再竖排成一字一行。' },
        { title: '设置排版', desc: '加入时间只显年月（2026年8月），数值永不换行成两排。' },
        { title: '底栏改名', desc: '简报改名首页，我的改名我（对标抖音/小红书）；广场新增热门 tab，标签栏牛客式单行滚动。' },
      ],
    },
  },
  {
    version: '1.14.2', date: '2026-11-30',
    summary: '手机端修复：底栏改版、屿印图标、阅读器防溢出、星空背景只留官网、书房新建入口改回页内。',
    sections: {
      feat: [
        { title: '底栏改版', desc: '收藏从底栏收进我的页面，私信改名消息、占原来收藏的位置；应用图标换成朱红屿印。' },
        { title: '阅读器防溢出', desc: '手机上阅读器标题不再被工具栏遮住，正文卡片不再超宽，表格横向滚动。' },
      ],
      fixed: [
        { title: '星空背景只留官网', desc: '应用内强制暖纸，手动切深色也会被拉回；星空与流星只在官网展示；新建笔记按钮的蓝色就是星空主题带来的，改回铜棕。' },
        { title: '书房新建入口', desc: '新建笔记回到书房页头（铜色按钮，点开即空白编辑器），侧栏全局按钮整个删掉，全应用只剩这一个入口。' },
      ],
    },
  },
  {
    version: '1.14.1', date: '2026-11-30',
    summary: '安卓黑屏修复：本地服务器改读内嵌资源，登录页不再 404。',
    sections: {
      fixed: [
        { title: '手机黑屏 Not Found', desc: '根因是应用窗口加载本地服务器的 /login，但服务器只从磁盘 dist 文件夹读文件，手机上没有这个文件夹；改成磁盘优先、没有就读内嵌资源，未知路由兜底回首页，/login 不再 404。' },
      ],
    },
  },
  {
    version: '1.14.0', date: '2026-11-29',
    summary: '真重做一轮：AI 面板改为右侧停靠、阅读器与简报按报纸排版、弹窗下拉等默认件统一成纸的语言；翻页与作者卡片去卡片化。',
    sections: {
      feat: [
        { title: 'AI 面板改为右侧停靠', desc: '不再是悬浮在内容上的小卡片：面板停靠在页面右侧、全高、纸底、左侧细线分隔，顶栏淡蓝底色去掉；消息取消聊天气泡，用户提问排成衬线引用块，AI 回答排成疏朗正文；推荐卡片改成细线分隔的索引行，摘要里的公式不再显示 LaTeX 原文。' },
        { title: '阅读器按报纸排版', desc: '正文行宽收窄、行距放宽、标题全衬线、二级标题带 01/02/03 编号；大纲改成页边索引；阅读进度改成顶部一条铜棕细线；翻页与作者卡片不再是白圆角卡片，改成细线分隔的纯文字行。' },
        { title: '简报改成头版式', desc: '今日一问的实心问号徽章改成细线圆圈衬线「问」字；三区块按 kicker 小标题加细线分隔，行间不再用阴影卡片。' },
        { title: '纸感组件语言', desc: '弹窗、确认框、下拉、输入框、按钮、分页、提示、开关等 Element Plus 默认件全部统一成纸的语言（纸底、细线边框、铜棕主色、衬线标题）。' },
      ],
      fixed: [
        { title: '删掉阅读器悬浮翻页按钮', desc: '页面右侧边缘那两个没有文字说明的 ↑ ↓ 圆形按钮已去掉，翻页只走文末的上一篇/下一篇。' },
        { title: 'AI 面板打开时悬浮球不再遮挡输入框', desc: '面板打开后入口小球自动淡出，关闭后淡回。' },
      ],
    },
  },
  {
    version: '1.13.0', date: '2026-11-29',
    summary: '暖纸视觉全面重构：官网与应用统一成报纸式暖纸风；登录后应用改为左侧栏 + 每日简报首页；笔记支持文件夹整理；图标与衬线字体全站统一自托管；默认主题改为暖纸。',
    sections: {
      feat: [
        { title: '暖纸视觉重构', desc: '全站统一成暖纸底、棕墨字、铜棕点缀、衬线标题的视觉语言：官网介绍页按报纸式重做（巨衬线刊头 + 朱红「屿」印章），功能、下载、使用引导、联系我们、更新日志、用户协议六个页面同步统一；登录后应用改用左侧栏壳，导航不再像后台管理系统。' },
        { title: '每日简报首页', desc: '登录后直达每日简报：今日一问、继续阅读、最近更新、今日待复习，替代原来的总览统计页；点左上角「知屿」随时回到简报。' },
        { title: '笔记文件夹', desc: '笔记按文件夹整理（替代原来扁平的分类），支持新建、重命名、删除、拖入移动；未分类与他人的笔记单独成组，空文件夹也会显示。' },
        { title: '图标与字体全站统一', desc: '应用内残留的 emoji 图标全部换成暖纸风细线图标（含管理后台与 404 页）；衬线字体改为本地自托管，全端渲染一致，不再依赖外部字体请求。' },
      ],
      fixed: [
        { title: '默认主题改为暖纸', desc: '首次打开默认就是暖纸主题，导航栏蓝渐变 logo 改为铜棕；仍可在导航栏或设置里切换蓝天、深空星际、纯色简约。' },
      ],
    },
  },
  {
    version: '1.12.2', date: '2026-09-10',
    summary: '修复桌面版点击备案号/外链时终端黑框闪一下，以及点卸载、自动更新过程中的同类闪现。',
    sections: {
      fixed: [
        { title: '修复桌面版检测不到新版本', desc: '「启动自动检测更新」此前其实一直取不到数据：桌面端的网络库为了安卓交叉编译关掉了 TLS 支持，而更新清单地址用的是 https 域名，请求必然失败、错误又被静默吞掉，所以右下角的更新卡片从来不会出现（线上日志里该清单的访问次数为 0）。现已让更新清单与安装包都改走明文 HTTP 直连，更新提示恢复正常。注意：已经装上的旧版本自身不会收到这个修复，需要手动下载本版安装一次，之后就能自动检测了。' },
        { title: '修复桌面版终端黑框闪现', desc: '软件版点页脚「黔ICP备…」「贵公网安备…」、官网等外链时，会闪出一个黑色命令行窗口。原因是桌面壳用 cmd 启动浏览器时没有声明"不要控制台窗口"，Windows 就给这个临时进程新建了一个，而它干完活立刻退出——于是只闪一瞬间。现已统一加上隐藏标志，并顺带修掉点卸载时连闪 4~5 下、自动更新解压/重启时的同类闪现（网页版、手机版不受影响）。' },
      ],
    },
  },
  {
    version: '1.12.1', date: '2026-09-10',
    summary: '桌面版自动更新正式可用（启动自动检测、断点续传、可暂停取消、下载完自动替换重启）；公安备案官方图标自动展示；修复软件版点备案号/外链打不开浏览器。',
    sections: {
      feat: [
        { title: '桌面版自动更新', desc: '启动即自动检测新版本，之后每 6 小时复查一次；发现新版本弹出提示卡片，一键下载（支持断点续传、暂停/继续/取消），下载完成后自动替换并重启，无需手动下载安装包。' },
        { title: '公安备案官方图标', desc: '页脚备案号左侧自动带上官方公安备案徽标（图标已随程序本地打包，断网/离线也能显示），站长在管理后台只需填备案号，跳转链接会按官方规则自动生成。' },
        { title: '管理后台备案预览', desc: '「备案管理」里填完备案号即可实时预览页脚效果，不用保存后再回首页确认。' },
      ],
      fixed: [
        { title: '修复软件版外链打不开', desc: '桌面端点击备案号、官网等外部链接毫无反应：命令权限白名单漏掉了 open_external，调用被拦下且错误被静默吞掉，表现为"点了没反应"。现已补上（自动更新的下载按钮是同一个问题，一并修复）。' },
        { title: '修复安装器构建脚本静默失败', desc: 'build.bat 为 LF 换行，cmd 解析时会吞掉行首字符（windres resource.rc 被当成 source.rc），脚本照常打印 DONE 却根本没生成 exe。已改为 CRLF 并加 .gitattributes 防回归。' },
      ],
    },
  },
  {
    version: '1.12.0', date: '2026-08-15',
    summary: '批注升级为文档块 + AI 体验集中修复：AI 真流式不吞字、diff 红绿渲染、LaTeX 公式转义、图片可删可移、托盘菜单完善。',
    sections: {
      feat: [
        { title: '批注成为文档块', desc: '批注、图片、手绘统一为文档块模型（正文只留锚点，内容独立保存），Markdown 重渲染时会复用原有批注节点——textarea、画布、光标和输入状态不再被刷新销毁。' },
        { title: '批注内可加图片', desc: '批注里点「图片」直接插入图片，与文字、手绘同框共存；图片存到批注记录，不污染正文 Markdown。' },
        { title: '阅读页批注可见', desc: '笔记阅读页 / 阅览室中批注默认展开显示（文字、图片、手绘），不再只剩一个 ① 角标。' },
        { title: '批注块可移动', desc: '批注框提供 ↑↓ 按钮，把批注与其相邻正文块交换位置，随时调整批注在笔记里的顺序。' },
        { title: '公开笔记手绘层公开', desc: '公开笔记的手绘/批注随笔记一起公开，任何人在阅读页 / 阅览室都能看到作者的字迹；私密笔记仍仅自己可见。' },
      ],
      improved: [
        { title: '批注手绘不再断触', desc: '每个批注块拥有独立的笔迹会话：已有笔迹与新笔迹叠加绘制，不再被「全页手绘」状态覆盖清空；触控绘制锁定手势，笔迹连续不断点。' },
        { title: '批注涂鸦边界裁剪', desc: '手绘严格限制在批注可视边框内，pointer 移出框外也不落笔出界。' },
        { title: '正文图片等比缩放', desc: '阅览室 / 阅读页正文图片自动等比缩放适配宽度，大图不再撑破版面（平板同样生效）。' },
        { title: '批注统一保存', desc: '保存笔记时先把所有批注文字落库再保存正文，防抖没跑完也不会丢字。' },
        { title: '批注撤销 / 重做（Ctrl+Z / Ctrl+Y）', desc: '批注的新增、删除、移动、加图、手绘都可撤销/重做；保存笔记后撤销历史清空（保存即提交）。' },
        { title: '涂鸦增量绘制', desc: '画笔画到哪只追加新线段，不再每帧清屏重画全部笔迹——笔画多、点数多也不卡。' },
        { title: '触控笔 / 手指 / 鼠标区分', desc: '触控笔与鼠标默认书写；手指默认用于滚动/平移页面，不再一碰就画脏；涂鸦面板可开启「手指也绘制」用手指画。' },
      ],
      fixed: [
        { title: '修复 AI 流式最后才一次性输出', desc: 'AI 回复改为真正的逐字打字机输出，思考过程也逐字滚动，不再「三个点转半天、最后整段瞬间吐出」。' },
        { title: '修复 AI diff 顶部显示 N 处但编辑区看不到红绿', desc: '编辑器整页重渲染会抹掉已内嵌的 AI 修改块，导致只显示「已找到 N 处修改」却看不到红绿 diff；现在重渲染后自动重新内嵌。' },
        { title: '修复「去编辑页查看修改」不跳转', desc: '笔记阅读页点击 AI 修改入口不再无反应；同时 AI 助手在阅读页能正确拿到当前笔记上下文。' },
        { title: '修复 LaTeX 公式显示为代码', desc: 'AI 写入的 LaTeX 反斜杠转义错乱（如 \\cdot 被当成非法 JSON、\\frac 被吞反斜杠）导致公式不渲染；已做双反斜杠规范化 + 工具参数宽松解析。' },
        { title: 'AI 修改后不再重复输出全文', desc: 'AI 用工具改完笔记只简短说明改了什么、到编辑器确认，不再把整篇内容再输出一遍。' },
        { title: '图片插入后可下移/回车/选中删除', desc: '编辑区图片插入后光标可移到图片下方、回车换行、Backspace/Delete 删除、点击选中整张图。' },
        { title: '修复 PC 端批注图片上传报错', desc: '后端补上 img_path 更新分支，PC 端上传批注图片不再报 nothing_to_update。' },
        { title: '修复批注手绘被覆盖丢失', desc: '多次分批在手绘后保存，旧笔迹与新笔迹正确合并累积，不再被后一次保存覆盖。' },
      ],
    },
  },
  {
    version: '1.11.0', date: '2026-08-15', latest: false,
    summary: '安装器/卸载器全面改用 C++：体积 180MB → 26MB，双击秒开，卸载独立化。',
    sections: {
      new: [
        { title: '全新 C++ 安装器', desc: '用 C++ + Direct2D 重写安装向导，单文件 exe 仅 26MB（原 180MB），双击秒开、无需安装 .NET；毛玻璃界面、功能预览、主题选择、进度条、条款弹窗 100% 复刻原版。' },
        { title: '独立 C++ 卸载器', desc: '安装目录下生成「知屿卸载.exe」，双击直接进入卸载流程（无需重开安装器）；四页流程：卸载确认 → 挽留页（再想想 / 改用网页版 / 仍要卸载）→ 进度条 → 完成。' },
      ],
      improved: [
        { title: '卸载进度条', desc: '卸载过程显示与安装一致的进度条（结束进程 → 删快捷方式 → 清注册表 → 删程序文件），不再弹窗。' },
      ],
      fixed: [
        { title: '卸载更彻底', desc: '卸载范围覆盖程序文件、桌面快捷方式、注册表卸载项、开机自启；可选同时删除本地个人数据。' },
      ],
    },
  },
  {
    version: '1.10.0', date: '2026-08-14', latest: false,
    summary: '安装器单文件化 + 全新毛玻璃卸载器：下载即装、卸载不再掉价。',
    sections: {
      new: [
        { title: '全新毛玻璃卸载器', desc: '卸载入口改为 Electron 自绘窗口（星空背景 + 毛玻璃 + 自绘标题栏），与安装器同款风格；含挽留页（再想想 / 改用网页版 / 仍要卸载）与本地个人数据删除勾选。' },
        { title: '安装器单文件化', desc: '自绘安装器改用 electron-builder 打成单文件 exe（约 160MB），双击即装无需解压；修复此前下载后双击无反应的问题。' },
      ],
      improved: [
        { title: '卸载更彻底', desc: '卸载范围覆盖程序文件、桌面快捷方式、注册表卸载项、开机自启；可选同时删除本地个人数据（登录状态、主题设置）。' },
        { title: '卸载入口零额外体积', desc: '卸载入口改为硬链接主程序 exe，不再额外复制一份 200MB 的卸载程序。' },
      ],
      fixed: [
        { title: '下载安装包打不开', desc: '修复服务器分发残缺单 exe（缺 Electron 运行时）导致双击无响应的问题，改为真正的单文件安装包。' },
      ],
    },
  },
  {
    version: '1.9.0', date: '2026-08-14', latest: false,
    summary: '桌面端体验大升级：全新自绘安装器、登录态持久、聊天可清空。',
    sections: {
      new: [
        { title: '全新自绘安装器', desc: 'Electron 自绘安装向导：毛玻璃界面、功能预览、主题选择（深空星际/晴空/简约）、安装目录可浏览、服务条款可读、流动进度条、开机自启勾选——告别传统安装器。' },
        { title: '桌面端登录态持久', desc: '修复桌面版重开掉登录：本地服务固定端口，登录一次长期保持。' },
        { title: '清空聊天记录', desc: '私信会话与 AI 助手均可一键清空对话（弹窗确认，不可恢复）。' },
        { title: '桌面端开机自启动', desc: '设置页新增「开机自启动」开关；安装器安装时可勾选。' },
      ],
      improved: [
        { title: '消息通知更及时', desc: '登录后立即加载未读数（不再要点开铃铛才显示）；点通知改路由跳转，不再整页刷新卡顿。' },
        { title: '私信会话头部优化', desc: '点头像即进主页，PC 头像靠左、移动端居中，右上角清空按钮。' },
        { title: '管理后台侧边栏按权限过滤', desc: '协管员只显示有权限的模块，备案管理仅站长可见（后端同步拦截）。' },
        { title: '用户主页跳转兼容', desc: '关注/粉丝列表进主页修复：兼容数字 id / 用户名链接。' },
      ],
    },
  },
  {
    version: '1.8.0', date: '2026-08-12', latest: false,
    summary: '桌面版体验升级：应用内自动更新、一键安装包、官网域名上线。',
    sections: {
      new: [
        { title: '桌面版自动更新', desc: '应用内检查更新：发现新版本一键下载，支持下载进度、暂停/继续/取消（断点续传），下载完成后自动替换并重启。' },
        { title: '一键安装包', desc: 'Windows 提供「安装版」（setup.exe，含桌面图标/开始菜单/卸载）与「绿色版」（zip 解压即用）两种下载方式。' },
        { title: '自定义深色标题栏', desc: '桌面版改用深色窗口标题栏，窗口控制按钮融入导航栏，与星空主题融为一体。' },
      ],
      improved: [
        { title: '下载页升级', desc: '下载页提供安装版/绿色版双选择，附未签名软件提示说明；客户端自动隐藏下载入口（已安装状态）。' },
        { title: '官网域名上线', desc: '网站启用正式域名 www.zhiyur.cn，API 与静态资源同域部署。' },
      ],
      fixed: [
        { title: '桌面版黑屏', desc: '修复打包产物模块循环引用导致的白屏/黑屏，桌面版页面正常渲染。' },
      ],
    },
  },
  {
    version: '1.7.0', date: '2026-08-12', latest: false,
    summary: '管理后台上线：用户、笔记、审核、评论、知屿币、兑换码、通知一站式管理。',
    sections: {
      new: [
        { title: '管理后台', desc: '管理员/协管员专属后台（/admin-panel），仪表盘展示用户/笔记/AI 使用量与近 7 天增长/互动趋势。' },
        { title: '用户管理', desc: '封禁/解封/删除用户、设为管理员、直接给用户发知屿币，支持按用户名/昵称/邮箱搜索。' },
        { title: '笔记管理', desc: '全文搜索笔记，支持编辑、置顶、删除；公开笔记自动进入审核。' },
        { title: '审核队列', desc: 'AI + 敏感词预检公开笔记，可一键通过/驳回（切换可见性）。' },
        { title: '评论管理', desc: '查看全站评论并删除不当内容。' },
        { title: '知屿币与兑换码', desc: '给指定用户发币/扣币（附备注通知）；批量生成兑换码、导出、作废，查看兑换记录。' },
        { title: '站内通知', desc: '向指定用户或全站推送通知公告。' },
        { title: '管理员权限细分', desc: '协管员可按模块勾选权限（仪表盘/用户/笔记/审核/评论/知屿币/兑换码/通知/管理员管理），只授予需要的权限。' },
      ],
      improved: [
        { title: '公开笔记自动审核', desc: '发布/更新公开笔记时自动做敏感词与 AI 审查，命中高风险自动转为待审，降低违规内容曝光。' },
      ],
      fixed: [
        { title: '仪表盘图表', desc: '修复图表不显示、重复卡片等问题；近 7 天增长以堆叠柱状图展示评论/点赞/收藏。' },
      ],
    },
  },
  {
    version: '1.6.0', date: '2026-08-12', latest: false,
    summary: '阅读滚动流畅、编辑区图片可拉伸、Markdown 能力对齐。',
    sections: {
      improved: [
        { title: '阅读页快速滚动不再白屏', desc: 'Docs 阅览室卡片去掉毛玻璃（82% 实色，观感基本不变），笔记阅读页滚动处理器节流 + 大纲位置缓存——快速拖动滚动条不再空白卡顿。' },
        { title: '编辑区图片可拉伸', desc: '粘贴/附件/复制的普通图片也自动带 8 个拉伸手柄，与「插入图片」一致；四边上下左右、四角斜向拉伸光标稳定（拉伸期间全局保持，鼠标移出图片也不变回 I 形）；图片本体为移动箭头光标。' },
        { title: '无语言代码块自动高亮', desc: '阅览室对未标注语言的代码块自动检测高亮（与笔记阅读页一致），星空主题下不再显示看不清的白色文字。' },
        { title: 'Markdown 能力对齐', desc: '笔记阅读页与编辑区补齐 Docs 已有能力：代码组 ::: code-group（tabs 切换）、代码块行高亮 {n}、行号 :line-numbers；编辑区保存时容器/警报/代码组语法完整还原。' },
        { title: '自定义容器与警报深色适配', desc: '深空星际主题下代码高亮改用 GitHub Dark 配色、GitHub 警报深色化，容器/警报/代码块在星空背景下清晰可读。' },
        { title: '笔记广场置顶补齐', desc: '热门榜/最新收录/收藏列表置顶笔记排最前并显示置顶标记。' },
      ],
      fixed: [
        { title: '笔记广场快速下滑空白', desc: '列表图片去掉懒加载并加占位背景，快速滚动不再白屏。' },
        { title: '带尺寸参数的图片不显示', desc: '修复提取图片链接时被「=宽x高」尺寸参数打断的问题，带尺寸的图片（如编辑区插入后复制的图）在广场/预览正常显示；加载失败的坏图自动隐藏。' },
        { title: '文档更新', desc: 'docs/markdownSE.md 重写为「知屿 Markdown 语法说明」，只记录知屿实际支持的语法并明确列出不支持的 VitePress 特性。' },
      ],
    },
  },
  {
    version: '1.5.0', date: '2026-08-12', latest: false,
    summary: '安全加固与体验完善：上传/价格/限流修复、附件下载补全、消息通知可删除。',
    sections: {
      improved: [
        { title: '消息通知支持删除', desc: '通知铃铛下拉每条右侧新增「✕」删除按钮（悬停显示），也支持右键直接删除该条；删除后即时从列表移除并同步未读数。' },
        { title: '笔记阅读页附件下载', desc: '笔记广场打开笔记的阅读页新增「附件」按钮：上传过附件的笔记可直接下载/查看附件（此前仅在阅览室可下载）。' },
        { title: '验证码发送更安全', desc: '验证码不再无条件随接口返回：仅本地开发且未配置邮箱时才回显 dev_code，一旦配置了 SMTP（生产环境）即使开发模式也严格不返回，杜绝「任意邮箱注册任意账号」的漏洞。' },
        { title: 'AI 额度统一', desc: 'AI 私信与 AI 助手共用同一免费额度，超限提示可去知屿币商城兑换，防止开放注册后被刷 API 额度。' },
      ],
      fixed: [
        { title: 'CORS 白名单修复', desc: '修复第二次 CORS(app) 调用覆盖白名单、实际允许所有来源的问题，现在仅放行前端站点跨域。' },
        { title: '笔记价格与上传限制', desc: '笔记价格禁止为负（创建/修改/购买三端校验，堵住负价刷知屿币）；上传改用真实大小校验 + 附件扩展名白名单 + 请求体上限，头像限 2MB、封面限 5MB。' },
        { title: '登录与验证码防护', desc: '密码登录失败 5 次锁定 10 分钟、验证码发送同 IP 限流；验证码比较改常量时间比较；大写用户名可正常登录。' },
        { title: '知屿币每日上限', desc: '点赞/收藏/转发给作者的知屿币收益增加每日上限（30/30/20），防小号互刷。' },
        { title: '其他安全项', desc: '批注贴图校验真实图片格式、下载笔记需登录、删除过期 token、安全响应头（防内容嗅探/点击劫持）、笔记计数列名白名单。' },
      ],
    },
  },
  {
    version: '1.4.0', date: '2026-08-12', latest: false,
    summary: '登录页改版：邮箱验证码登录即注册（无独立注册流程），密码登录保留。',
    sections: {
      improved: [
        { title: '邮箱验证码登录即注册', desc: '登录页新增「邮箱登录」：输入邮箱收验证码即可登录，首次使用自动创建账号（昵称默认取邮箱前缀），无需单独注册流程；老用户可切换「密码登录」（邮箱或原用户名）。' },
        { title: '登录流程精简', desc: '注册字段从 6 项减到 2 项；首次建号须勾选《服务条款》和《隐私协议》（默认不勾选，未勾选会被拦截），老用户登录不受影响。' },
      ],
    },
  },
  {
    version: '1.3.0', date: '2026-08-12', latest: false,
    summary: '协议入口完善：条款链接直达首页页脚、协议页返回按钮、更新日志移动端修复。',
    sections: {
      improved: [
        { title: '协议页面返回按钮', desc: '服务条款 / 隐私协议页面新增「← BACK」返回按钮（与设置页同款），点击返回上一页，不再固定跳回登录页。' },
        { title: '首页页脚新增条款链接', desc: '首页底部新增「服务条款」「隐私协议」链接，直达 /terms 与 /privacy 页面。' },
      ],
      fixed: [
        { title: '修复更新日志移动端文字溢出', desc: '更新日志详情条目在窄屏下长文本撑破卡片边框、页面横向溢出；修复 flex 子项收缩与长文本断行（min-width/overflow-wrap），移动端卡片与页面间距同步适配。' },
      ],
    },
  },
  {
    version: '1.2.0', date: '2026-08-12', latest: false,
    summary: '后端架构拆分 + 阅览室侧栏平滑 + 平板首页布局修复。',
    sections: {
      improved: [
        { title: '侧栏收起/展开平滑化', desc: '阅览室左右侧栏收起/展开不再跳变：grid 列宽改为显式尺寸并由 grid-template-columns 过渡驱动，收起为窄条、展开恢复 280px 全程平滑伸缩，与右侧大纲栏体验一致。' },
        { title: '后端代码按功能拆分', desc: '单文件 app.py（约 3600 行）拆分为共享层（config/db/auth/utils/shared）+ routes/ 九个蓝图（auth/docs/notes/users/social/messages/ai/misc/annotations），入口与启动方式不变，接口行为经全链路回归保持一致。' },
        { title: '积分体系更名「知屿币」', desc: '积分商城改为知屿币商城，全站「积分」统一更名「知屿币」（首页今日概览、个人主页、好友列表、商城余额/明细/兑换、AI 额度提示等）；内部数据结构与接口字段保持不变，余额自动沿用原积分。' },
        { title: '首页最近更新改双行跑马灯', desc: '笔记较多时「最近更新」升级为精选笔记同款卡片墙：双行反向循环滚动（第一行向右、第二行向左）、持续滚动不因悬停暂停、左右淡出遮罩、速度随卡片数自适应（偏慢）；卡片不足 8 篇时保留原列表。' },
        { title: '首页移动端改版', desc: '手机端 hero 精简：删除搜索框与统计卡，改为「开始探索知屿」按钮（未登录跳登录页、已登录直达笔记广场）；副标题加长文案；最近更新跑马灯上移到 hero 文字下方；桌面端布局保持不变。' },
        { title: '登录页新增条款勾选与协议页面', desc: '注册时需勾选「我已阅读并同意《服务条款》和《隐私协议》」，条款文字加粗高亮；移动端点按弹出全屏条款弹窗，PC 端跳转独立页面（/terms 与 /privacy），正文完整丰富，覆盖账号、内容、AI 助手、知屿币、隐私等条款。' },
      ],
      fixed: [
        { title: '修复平板端科目图谱与能力版图间距过大', desc: '平板宽度下科目图谱仍占用桌面版 280vh 滚动漫游空间，导致与下方能力版图之间隔出大片空白；平板断点改为普通区块，图谱与能力版图紧邻，桌面端下滑漫游不受影响。' },
      ],
    },
  },
  {
    version: '1.1.0', date: '2026-08-12', latest: false,
    summary: '移动端体验集中优化：阅览室平板大纲、编辑器顶部精简、书房布局、广场搜索、更新日志档案交互。',
    sections: {
      improved: [
        { title: '阅览室平板端大纲栏与 PC 一致', desc: '平板宽度（≥960px）右侧大纲栏直接显示，不再替换为顶部大纲按钮；默认展开、收起为窄条，刷新后不残留窄条。' },
        { title: '左侧栏收起窄条精简为图标', desc: '收起后窄条只留侧栏图标、去掉竖排文字，与右侧窄条保持一致的干净样式。' },
        { title: '编辑器移动端顶部精简', desc: '移动端隐藏全局导航（页面自带「← 返回」）；顶部改为「返回 + 标题 + 保存」一行、分类 + 私密/公开一行；工具栏单行横滑不再换行错位，块公式按钮精简为「块公式」，源码按钮固定同行。' },
        { title: '书房移动端布局优化', desc: '关注 / 私信 / 商城移到「我的书房」标题右侧（右上小字、右下三链接）；☰ 抽屉按钮与「新建笔记」对齐、打开/关闭同款按钮；侧边栏抽屉毛玻璃半透明。' },
        { title: '笔记广场移动端搜索同一排', desc: '搜索框与「刷新」按钮同行，搜索框弹性占满剩余宽度，不再换行。' },
        { title: '更新日志移动端档案交互', desc: '选中版本后档案面板自动收起；面板紧贴「版本档案」按钮下方。' },
        { title: '首页科目图谱移动端横移不滚页', desc: '触摸左右滑动图谱时锁定页面上下滚动、图谱跟手；桌面下滑漫游保持不变。' },
      ],
      fixed: [
        { title: '修复左侧栏展开/收起跳变与文字残影', desc: '左侧栏改为与右侧栏同构：内容 v-if 切换、sticky 内容 + 宽度过渡，展开不再上下跳动、收起不再残留文字残影。' },
      ],
    },
  },
  {
    version: '1.0.0', date: '2026-08-12', latest: false,
    summary: '品牌焕新：知屿正式定名 + 葫芦图标 + 手机端首页 App 化 + 分享链接脱敏。',
    sections: {
      feat: [
        { title: '品牌焕新：站名「知屿」+ 全新图标', desc: '网站标题正式定为「知屿」；葫芦线条图标（8 字去右上弧 + 底胖 + 蒂右弯）作为 favicon 与导航栏 logo 统一使用，深蓝渐变背景、居中完整显示。' },
        { title: '首页手机端 App 化改版', desc: '紧凑 hero（徽章 + 标题 + 搜索 + 今日概览 + 统计卡）、2×2 功能宫格（图标 + 标题居中）、精选笔记移至下滑可见，胶囊收窄、间距透气。' },
        { title: '分享链接脱敏', desc: '文档 / 笔记 / 用户页 URL 改用短 public_id 标识，不再暴露数字 id 与中文 slug；旧数字 id / 用户名链接不再兼容。' },
      ],
      improved: [
        { title: '统计卡居中微调', desc: '手机端统计卡整体左移 10px，视觉更居中。' },
      ],
      fixed: [
        { title: '修复 favicon 被裁切只剩左上角', desc: 'SVG 缺 width/height 导致浏览器按默认尺寸渲染取左上角；ico 路径坐标未按尺寸缩放导致线条画在画布外——均已修复，三端（favicon / ico / 导航栏）图形统一完整。' },
      ],
    },
  },
  {
    version: '0.9.0', date: '2026-08-12', latest: false,
    summary: '沉浸式阅读全面丝滑：一帧切换、只隐藏必要元素、导航栏固定置顶。',
    sections: {
      feat: [
        { title: '沉浸切换一帧完成', desc: '笔记广场 / 笔记阅读页 / 阅览室移除过渡动画，点沉浸直接瞬切，与 docs 页一致的轻量体验。' },
        { title: '沉浸只隐藏必要元素', desc: '阅读页沉浸仅隐藏右侧大纲栏，头部/操作栏/评论区保留；导航栏隐藏后内容自动向上补齐原空位。' },
      ],
      improved: [
        { title: '全局导航栏固定置顶', desc: '所有页面下滑时导航栏保持置顶不动，仅沉浸模式隐藏。' },
      ],
      fixed: [
        { title: '修复阅读页沉浸卡顿', desc: '移除 .reader-page 的 padding 过渡动画，沉浸切换从 0.3s 动画变为一帧完成。' },
      ],
    },
  },
  {
    version: '0.9.1', date: '2026-08-12', latest: false,
    summary: '侧栏与导航体验打磨 + 首页图谱横移回归：抽屉式丝滑动画、导航高亮修复、平板图谱左右滑动探索、悬浮球跨平台统一。',
    sections: {
      improved: [
        { title: '阅览室侧栏抽屉式丝滑', desc: '左右侧栏收起/展开不再跳变、不卡顿：内容常驻 DOM（连续点击不重建）、头部固定高度防止卡片上下跳动、动画启动不再停顿一帧；平板收起两侧栏后正文保持居中、展开不再遮挡侧栏。' },
        { title: '平板/手机首页科目图谱改为普通区块', desc: '触摸设备上图谱不再占用 280vh 滚动空间：下滑正常滚动直达下方内容，图谱区左右滑动探索，进度条随滑动同步；与精选笔记间距拉开。' },
        { title: '悬浮球与 AI 助手头像统一线条机器人图标', desc: '用内联 SVG 线条机器人图标替代原表情符号，消除 Android 平板把机器人渲染成方块的差异，全平台图标一致。' },
      ],
      fixed: [
        { title: '修复首页「下滑仅横移」失效', desc: '某次改动给首页容器加的 overflow-x:hidden 会破坏内部 sticky 定位，导致 PC 下滑时图谱不固定、页面跟着滚；改用 overflow-x:clip 后恢复：PC 端下滑驱动图谱横向平移，图谱不再随页面滚走。' },
        { title: '修复导航栏高亮不亮', desc: '阅览室（/docs/:key）、笔记广场（/notes/:key）等带参数子路由下，父入口导航项因路由 name 不匹配不显示高亮；改为按路径匹配，子路由下父入口正常点亮。' },
        { title: '修复侧栏收起后窄条消失', desc: '侧栏内容常驻后窄条按钮被 flex 排列挤出视口，改为绝对定位覆盖，收起后窄条始终可见可点。' },
        { title: '修复点击侧栏按钮闪现蓝色高亮', desc: '收起/展开按钮点击瞬间闪现浏览器默认焦点框与触屏高亮，统一去掉 outline 并禁用 tap-highlight。' },
      ],
      feat: [
        { title: '左侧窄条加「导航」文字', desc: '与右侧窄条「大纲」一致，收起后竖排文字标识。' },
        { title: '笔记广场移除多余沉浸按钮', desc: '广场列表页不再显示沉浸按钮（阅读页 / 阅览室保留）。' },
      ],
    },
  },
  {
    version: '0.8.0', date: '2026-08-11', latest: false,
    summary: '阅览室体验优化：大纲自绘面板、加载态简洁、移动端正文铺满。',
    sections: {
      feat: [
        { title: '大纲改为自绘固定面板', desc: '替代 el-popover：fixed 定位不跳出屏幕、滚动自动关闭，不再错位。' },
        { title: '上一篇/下一篇等正文就绪再显示', desc: '加载中只显示「加载中…」，正文渲染完成才出现前后翻页，与笔记页时序一致。' },
      ],
      improved: [
        { title: '加载态简洁化', desc: '去掉骨架屏占位条的跳动，统一为「加载中…」文字。' },
        { title: '移动端正文铺满', desc: '手机端去掉卡片围边与边框，正文铺满屏幕。' },
      ],
    },
  },
  {
    version: '0.7.0', date: '2026-08-11', latest: false,
    summary: '阅读页体验升级：代码块深色高亮、选中文字定位评论、自定义删除确认。',
    sections: {
      feat: [
        { title: '代码块深色高亮', desc: 'github-dark 主题 + 深色代码块背景，长代码不再白底浅字看不清。' },
        { title: '选中文字定位评论', desc: '选中正文文字弹出「定位到评论」浮层，直接定位评论锚点，替代评论区按钮。' },
        { title: '删除评论自定义确认框', desc: '删除评论改用站内主题确认弹窗，不再使用浏览器原生弹窗。' },
        { title: '一键回到顶部 / 底部', desc: '右下角悬浮按钮，点击平滑跳转到页面顶部或底部。' },
      ],
    },
  },
  {
    version: '0.6.0', date: '2026-08-11', latest: false,
    summary: 'AI 修改全面 Cursor 化：内嵌红绿 diff 逐个确认、真流式 + 思考可见、所有 AI 写入都先预览后生效。',
    sections: {
      feat: [
        { title: 'AI 修改建议内嵌 diff（Cursor 式）', desc: '工具栏 AI 不选中文字时，AI 自己定位全文中的多处修改点，每处直接内嵌到正文对应位置显示红绿 diff，逐个接受/拒绝，也可全部接受/拒绝；选中文字时同样内嵌定点修改。' },
        { title: 'AI 流式输出 + 思考过程可见', desc: 'AI 回答改为真正的逐 token 打字机输出；DeepSeek 的思考过程单独以「查看思考过程」折叠块展示，可展开查看。' },
        { title: '所有 AI 写入统一先预览 diff', desc: 'AI 修改/插入/重写笔记一律先存草稿并跳编辑器弹红绿 diff，你确认后才保存；write_note 工具不再直接覆盖正式笔记。' },
        { title: 'AI 按标题搜笔记跳转', desc: '说「打开《数据结构大纲》」AI 会先按标题搜索到笔记 ID 再跳转，不用再手动提供链接。' },
        { title: 'AI 上下文扩容', desc: '当前笔记全文上限提升到 10 万字符（约 3-4 万 token），长笔记也能完整理解。' },
      ],
      improved: [
        { title: '插入内容按章节定位', desc: 'AI 插入的新内容（如「3.3 代码实现」）自动插到对应章节末尾，并剥离「用户要求…」等思考前缀，不再误插到全文末尾。' },
        { title: '多轮 AI 修改累积', desc: '未接受的 diff 不会因新一轮修改被覆盖，新旧修改点累积展示，可分批接受。' },
        { title: 'AI 修改后自动定位', desc: '生成 diff 后自动滚动到第一个修改点并高亮，编辑区直接看到改在哪。' },
      ],
      fixed: [
        { title: '修复表格保存后被拆成竖排文本', desc: '所见即所得编辑器保存时 turndown 不支持表格，导致表格内容被拆成逐行文本的根因问题已修复：新增表格还原规则，<table> 正确还原为 markdown 表格（含单元格内公式）。' },
        { title: '修复 AI 回复重复气泡', desc: '流式输出期间不再同时显示空的气泡与打字指示器。' },
      ],
    },
  },
  {
    version: '0.5.0', date: '2026-08-11', latest: false,
    summary: '社交升级：单向关注 + 私信上线；AI 助手按页面给动作；个人主页改版。',
    sections: {
      feat: [
        { title: '单向关注系统', desc: '好友改为关注/粉丝模式：主页一键关注/取关，粉丝与关注列表可回关/取关，支持按 ID（@用户名）或昵称搜索用户。' },
        { title: '私信上线', desc: '站内信对话：会话列表（未读角标）+ 对话窗口，Enter 发送、自动刷新新消息；在个人主页点「私信」直达对方会话。' },
        { title: 'AI 助手页面感知', desc: 'AI 知道你在哪个页面：阅览室回答后可「插入笔记」直接写进当前笔记，编辑器可「插入正文」，广场/阅读页可「存为笔记」「写评论」。' },
        { title: 'AI 章节结构规则', desc: '给笔记加新主题时按教材章节体系插入独立章节并自动重排后续编号，不再塞进现有章节当子小节（如「串」作为独立第四章）。' },
        { title: '个人主页改版', desc: '两栏布局：右侧「TA 的关注 / TA 的粉丝」卡片；资料卡右上角关注/私信按钮；统计改为关注/粉丝/笔记/获赞/积分/阅读。' },
        { title: '关注页重做', desc: '「我的关注 / 我的粉丝 / 发现用户」三个 Tab，一键取关/回关，搜索用户直接关注。' },
      ],
      improved: [
        { title: '编辑器可见性切换简化', desc: '私密/公开改为简洁小按钮，选中态低饱和不刺眼。' },
        { title: '星空主题适配', desc: '个人主页背景图在星空主题下自动淡化（透明度调高），文字自动对比（亮底黑字/暗底白字）；关注/私信按钮毛玻璃底，任何背景下清晰可读。' },
        { title: '私信页体验', desc: '会话列表 + 对话窗口，消息按日期分组、显示相对时间，标题栏可直达对方主页。' },
      ],
      fixed: [
        { title: '修复页面顶部被导航遮挡', desc: '关注页等页面顶部留白对齐固定导航高度，内容不再被压住。' },
      ],
    },
  },
  {
    version: '0.4.0', date: '2026-08-10', latest: false,
    summary: '广场三栏化 + 主题评分 + 首页搜索直达 + 隐私与体验全面升级。',
    sections: {
      feat: [
        { title: '主题评分系统', desc: '笔记末尾可评专业/实用/易读/感悟四维星级 + 五个主题评价标签；参与评分得 2 知屿币（每日 3 次）；综合得分（10 分制）、四维星级与评价占比雷达图展示。' },
        { title: '个人主页：修改密码 + 复制我的 ID', desc: '主页资料区可修改密码、一键复制自己的 ID（加好友用）。' },
        { title: '首页能力版图全部上线', desc: 'AI 助手 / 图片转笔记 / 多格式上传 / 全文检索均标为已上线，点卡片直达使用。' },
        { title: '首页匿名社区数据', desc: '原「最新动态」涉及隐私已移除，改为匿名聚合统计（篇数/点赞/评论/下载），不暴露个人行为。' },
        { title: '精选轮播持续自动播放', desc: '移除鼠标悬停暂停，卡片 2.5 秒自动轮换，更流畅的展示效果。' },
        { title: '笔记广场三栏布局', desc: '左栏科目导航 / 排序 / 快捷入口，右栏热门榜 TOP5 / 最新收录 / 社区数据，中间笔记时间线收窄居中。' },
        { title: '广场预览公式可读化', desc: 'LaTeX 公式转成可读文字：sin²α + cos²α = 1、√((x₁-x₂)² + (y₁-y₂)²)、Σᵢ₌₁ⁿ 等。' },
        { title: '广场预览多图展示', desc: '正文图片最多提取 5 张，一行横排缩略图，单张靠左顺延。' },
      ],
      improved: [
        { title: '首页搜索直达广场', desc: '搜索支持标题/内容/科目分类，回车直达笔记广场展示结果列表；科目图谱卡片直达广场对应科目。' },
        { title: '阅览室「添加笔记」只列自己的笔记', desc: '不再掺入广场/他人的笔记；想用广场笔记请先「加入书房」。' },
        { title: '广场预览统一两行', desc: '第一行满 + 第二行文字到中间接省略号，卡片高度整齐。' },
        { title: '后端搜索支持分类匹配', desc: '搜「高等数学」能命中高等数学分类的笔记，不再误跳。' },
      ],
      fixed: [
        { title: '修复头像不显示', desc: 'dev 代理补上 /uploads 静态资源转发，登录与 /me 接口返回 avatar 字段。' },
        { title: '修复后端进程不稳定', desc: 'Windows 下关闭自动重载改用稳定模式，避免进程反复崩溃。' },
      ],
    },
  },
  {
    version: '0.3.0', date: '2026-08', latest: false,
    summary: '社区化一期 + 全站打磨：多用户、互动、好友、积分、笔记广场、AI 检索问答、在线创作与阅读体验全面升级。',
    sections: {
      feat: [
        { title: '多用户系统', desc: '邮箱验证码注册 + 登录鉴权；首个注册用户为管理员；笔记公开/私密切换，各用户数据隔离。' },
        { title: '笔记广场与在线阅读', desc: '公开笔记流：搜索、分类筛选、最新/最热/收藏排序、分页加载；在线阅读支持点赞/收藏/转发/下载/评论。' },
        { title: '评论区楼中楼', desc: '@ 回复、子评论缩进、emoji 快捷插入、段落定位评论。' },
        { title: '好友系统', desc: '申请/同意/拒绝/删除，阅读页作者卡一键加好友。' },
        { title: '积分商城', desc: '互动得积分；真实兑换：AI 额度（100 分/5 次）、笔记置顶 24h（200 分）、学霸徽章（500 分）。' },
        { title: '个人主页', desc: '抖音式标签页（笔记/收藏/点赞/私密/动态）+ 91 格学习热力图 + 资料/头像编辑。' },
        { title: 'DeepSeek AI 助手', desc: '基于自己笔记的检索问答，免费 20 次基础额度；流式打字机、多轮对话记忆。' },
        { title: '在线编辑器', desc: 'Markdown 实时预览 + ∑ 数学符号面板（49 个 LaTeX 符号）+ AI 一键起稿。' },
        { title: '涂鸦式批注', desc: '荧光笔手绘（5 色/细中粗/橡皮擦），持久化保存，可隐藏收起。' },
        { title: '消息通知', desc: '铃铛实时提醒：点赞/收藏/评论/好友申请/每日摘要，未读红点 + 60 秒轮询。' },
        { title: '首页升级', desc: '社区动态流、登录用户今日概览（阅读时长/AI 用量/积分）、科目笔记数徽章。' },
        { title: '阅读体验', desc: '☰ 四级阅读大纲（滚动高亮）、上一篇/下一篇、顶部阅读进度条、沉浸模式。' },
      ],
      improved: [
        { title: '公式渲染三处统一', desc: '文库/在线阅读/编辑器全部接入 MathJax，数学笔记公式正确显示。' },
        { title: '打印友好', desc: '打印时隐藏交互元素，正文白底，公式可打印。' },
        { title: '移动端适配', desc: '广场/阅读/主页/商城/好友/编辑器在窄屏均无溢出。' },
        { title: '搜索高亮', desc: '文库搜索词在侧栏标题与正文中高亮，自动展开全部分组。' },
      ],
      fixed: [
        { title: '修复登录 500 与旧进程残留', desc: '清除过期后端进程，登录恢复稳定。' },
        { title: '修复首页统计、通知缓存、组件复用不刷新等问题' },
      ],
    },
  },
  {
    version: '0.2.0', date: '2026-08', latest: false,
    summary: '知识库首页全面改版：三套全局主题、精选轮播、科目图谱、AI 助手入口。',
    sections: {
      feat: [
        { title: '三套全局主题（深空星际 / 蓝天大气 / 纯色简约）', desc: '右上角下拉一键切换，全站统一，刷新后记忆选择。' },
        { title: '精选笔记轮播', desc: '最近收录的优质内容自动轮播，点击直达阅读。' },
        { title: '科目图谱横移漫游', desc: '408 四科、数学、英语、政治九大科目下滑横向探索。' },
        { title: 'AI 助手入口', desc: '界面与交互已就绪，模型接入将在下一阶段上线。' },
        { title: '全局导航与更新日志 / 修改记录 / 使用引导', desc: '站点结构更完整。' },
      ],
      improved: [
        { title: '星空背景：流星斜飞、鼠标光晕、渐变流动标题' },
        { title: '文档页统一主题与布局，与首页审美对齐' },
      ],
      fixed: [
        { title: '修复旧版黑夜白天按钮与主题系统不一致的问题' },
        { title: '修复页脚品牌名重复显示' },
      ],
    },
  },
  {
    version: '0.1.0', date: '2026-05', latest: false,
    summary: '考研笔记平台初版：Markdown 文档上传、分类管理与在线预览。',
    sections: {
      feat: [
        { title: '文档上传 / 删除 / 更新', desc: 'Markdown 笔记入库，自动解析章节。' },
        { title: '分类聚合展示', desc: '按科目分类浏览，侧边栏快速定位。' },
        { title: 'Markdown 渲染', desc: '公式、代码高亮、目录大纲支持。' },
        { title: '管理后台', desc: '登录后可上传与管理笔记。' },
      ],
    },
  },
]

const canonicalInLog = computed(() => versions.some((v) => v.version === canonicalVersion.value))
// 「最新」徽标按服务器当前版本现算：以前只在 setup 按 package.json 算一次，
// 服务器版更新后静态条目和顶部补条目各挂一个「最新」（截图实证两个）。
// 服务器版不在静态日志里时，顶部补一条精简条目（版本号+构建号+首句说明）
const displayVersions = computed(() => {
  const list = canonicalInLog.value ? versions : [{
    version: canonicalVersion.value,
    date: serverBuild.value ? `build ${serverBuild.value}` : '',
    summary: serverNotes.value[0] || '新版本已发布，下载页可获取最新安装包。',
    sections: serverNotes.value.length > 1
      ? { feat: serverNotes.value.slice(1).map((t) => ({ title: t, desc: '' })) }
      : {},
  }, ...versions]
  return list.map((v) => ({ ...v, latest: v.version === canonicalVersion.value }))
})
// 40 个版本整页全展开是几十屏的墙：默认只看最近 6 版，旧版点开再看
const showAllVersions = ref(false)
const visibleVersions = computed(() => showAllVersions.value ? displayVersions.value : displayVersions.value.slice(0, 6))
// 带 #v版本号 进页（RSS/分享链接）：旧版不在默认 6 版里，先展开再定位，
// 不然点开链接只看到日志顶部、找不到那一版。
onMounted(() => {
  const m = /^#v(.+)$/.exec(window.location.hash || '')
  if (!m) return
  const idx = displayVersions.value.findIndex((v) => v.version === m[1])
  if (idx < 0) return
  if (idx >= 6) showAllVersions.value = true
  activeVersion.value = m[1]
  requestAnimationFrame(() => goVersion(m[1]))
})
</script>

<style scoped>
.changelog-page { background: var(--st-bg); }
.cl-more { text-align: center; padding: 18px 0 8px; }
.changelog-page .st-wrap { max-width: 1020px; }

/* ── 订阅 ── */
.cl-subscribe {
  margin-top: 22px;
  padding: 18px 20px;
  border-radius: var(--r-lg);
  border: 1px solid var(--st-line);
  background: var(--st-card);
  display: flex; flex-direction: column; gap: 14px;
  text-align: left;
}
.sub-info { display: flex; gap: var(--sp-3); align-items: flex-start; }
.sub-icon { width: 20px; height: 20px; color: var(--st-copper); flex-shrink: 0; margin-top: 2px; }
.sub-title { margin: 0 0 var(--sp-1); font-size: var(--fs-base); font-weight: var(--fw-bold); font-family: var(--st-serif); }
.sub-desc { margin: 0; font-size: 13.5px; color: var(--st-mute); line-height: 1.7; }
.sub-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.sub-actions .st-btn { display: inline-flex; align-items: center; gap: 6px; }
.sub-actions .st-btn :deep(svg) { width: 15px; height: 15px; }
.sub-retry {
  margin-left: 8px; padding: 3px 12px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--st-copper); background: transparent;
  color: var(--st-copper); font: inherit; font-weight: var(--fw-bold);
}
.sub-retry:disabled { opacity: .5; cursor: wait; }
.sub-copied { margin: 0; font-size: 12.5px; color: var(--st-copper); overflow-wrap: break-word; }
.sub-warn { margin: 0; font-size: 12.5px; color: var(--st-seal); }

/* ── 竖轨时间线 ── */
.cl-timeline { position: relative; }

.tl-item {
  display: grid;
  grid-template-columns: 118px minmax(0, 1fr);
  gap: 0 var(--sp-2);
  position: relative;
  padding-bottom: 36px;
}
.tl-item:not(.last)::before {
  content: '';
  position: absolute;
  left: 118px;
  top: 30px;
  bottom: 0;
  width: 2px;
  background: var(--st-line);
  transform: translateX(-1px);
  z-index: 0;
}

.tl-meta {
  text-align: right;
  padding: 20px 18px 0 0;
  min-width: 0;
}
.tl-ver {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  font-family: var(--st-serif);
  font-size: var(--fs-lg);
  font-weight: var(--fw-bold);
  color: var(--st-mute);
  font-variant-numeric: tabular-nums;
  transition: color .2s;
}
.tl-ver:hover,
.tl-item.on .tl-ver { color: var(--st-copper); }
.tl-latest {
  font-size: 10px;
  font-weight: var(--fw-bold);
  color: #fffdf6;
  background: var(--st-copper2);
  padding: 2px 7px;
  border-radius: 999px;
  font-family: inherit;
}
.tl-date {
  margin-top: 6px;
  font-size: var(--fs-sm);
  color: var(--st-mute);
  font-variant-numeric: tabular-nums;
}

.tl-body {
  position: relative;
  padding-left: 28px;
  min-width: 0;
}
.tl-dot {
  position: absolute;
  left: -7px;
  top: 24px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid rgba(154, 106, 53, .55);
  background: var(--st-bg);
  z-index: 2;
  transition: background .2s, border-color .2s, box-shadow .2s, transform .2s;
}
.tl-item.on .tl-dot {
  border-color: var(--st-copper);
  background: var(--st-copper);
  box-shadow: 0 0 0 4px rgba(154, 106, 53, .18);
  transform: scale(1.08);
}
.tl-dot.latest {
  border-color: var(--st-seal);
  background: var(--st-seal);
  box-shadow: 0 0 0 4px rgba(180, 68, 44, .16);
}
.tl-connector {
  position: absolute;
  left: 8px;
  top: 30px;
  width: 20px;
  height: 2px;
  background: var(--st-line);
  z-index: 1;
}
.tl-item.on .tl-connector {
  background: rgba(154, 106, 53, .55);
}

.detail-card {
  border-radius: 18px;
  border: 1px solid var(--st-line);
  background: var(--st-card);
  padding: 28px 30px;
  transition: border-color .2s, box-shadow .2s;
}
.tl-item.on .detail-card {
  border-color: rgba(154, 106, 53, .4);
  box-shadow: 0 14px 40px rgba(72, 52, 28, .1);
}
.detail-head {
  display: flex; align-items: center; justify-content: space-between;
  gap: var(--sp-3); flex-wrap: wrap;
}
.detail-version {
  font-family: var(--st-serif);
  font-size: var(--fs-xxl); font-weight: var(--fw-bold); margin: 0;
  display: flex; align-items: center; gap: 10px;
}
.detail-date { font-size: var(--fs-md); color: var(--st-mute); font-variant-numeric: tabular-nums; }
.detail-summary {
  color: var(--st-mute); line-height: 1.8;
  margin: 14px 0 var(--sp-6); padding-bottom: 18px;
  border-bottom: 1px solid var(--st-line);
}

.detail-section { margin-bottom: var(--sp-6); }
.detail-section:last-child { margin-bottom: 0; }
.section-title { margin: 0 0 var(--sp-3); }
.section-badge {
  font-size: var(--fs-sm); font-weight: var(--fw-bold); letter-spacing: 1px;
  padding: 5px 13px; border-radius: 999px;
}
.badge-feat, .badge-new {
  color: var(--st-copper);
  background: color-mix(in srgb, var(--st-copper) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--st-copper) 30%, transparent);
}
.badge-fixed {
  color: #fffdf6;
  background: var(--st-seal);
  border: 1px solid var(--st-seal);
}
.badge-improved {
  color: var(--st-bg);
  background: var(--st-ink);
  border: 1px solid var(--st-ink);
}

.section-item {
  display: flex; gap: var(--sp-4); padding: var(--sp-3) 14px;
  border-radius: 14px;
  transition: background .2s;
  min-width: 0;
}
.section-item:hover { background: var(--st-bg-soft); }
.item-no {
  font-family: var(--st-serif);
  font-size: var(--fs-md); font-weight: var(--fw-bold); color: var(--st-copper);
  padding-top: 3px; flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}
.item-body { min-width: 0; flex: 1; }
.item-body h4 { font-size: var(--fs-base); margin: 0 0 5px; }
.item-body p {
  font-size: 13.5px; color: var(--st-mute); margin: 0; line-height: 1.7;
  overflow-wrap: break-word; word-break: break-word;
}

@media (max-width: 720px) {
  .tl-item {
    grid-template-columns: 72px minmax(0, 1fr);
    padding-bottom: 28px;
  }
  .tl-item:not(.last)::before { left: 72px; top: 26px; }
  .tl-meta { padding: var(--sp-4) 10px 0 0; }
  .tl-ver { font-size: var(--fs-md); flex-wrap: wrap; justify-content: flex-end; }
  .tl-date { font-size: var(--fs-xs); }
  .tl-dot { top: 18px; left: -6px; width: 12px; height: 12px; }
  .tl-connector { top: 23px; width: 14px; left: 6px; }
  .tl-body { padding-left: 20px; }
  .detail-card { padding: 20px var(--sp-4); border-radius: var(--r-lg); }
  .detail-version { font-size: var(--fs-xl); }
  .section-item { gap: 10px; padding: 10px 10px; }
}
</style>

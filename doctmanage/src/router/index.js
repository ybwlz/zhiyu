import { createRouter, createWebHistory } from 'vue-router'
import { t } from '@/i18n/index.js'
// 路由级懒加载（2026-12-27 性能批）：此前 49 个 view 全静态导入，首屏要拉全站
// 1.1MB 入口 + echarts/pdfjs/highlight/katex 等用不到的大包；改动态 import 后
// 只拉当前页，编辑器/图表/管理员等大包进各自 chunk。

// 分层：官网层在根路径（/），应用层统一挂在 /zhiyu/ 下。
// 本地与线上一致：localhost:5173/ = 官网，localhost:5173/zhiyu/learn = 应用。
const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes: [
        // ── 官网层（公开，只存在于网页版；客户端由守卫直接送进应用）──
        { path: '/', component: () => import('@/views/Home.vue') },
        { path: '/features', component: () => import('@/views/Features.vue') },
        { path: '/download', component: () => import('@/views/Download.vue') },
        { path: '/changelog', component: () => import('@/views/Changelog.vue') },
        { path: '/guide', component: () => import('@/views/Guide.vue') },
        { path: '/contact', component: () => import('@/views/Contact.vue') },
        { path: '/terms', component: () => import('@/views/LegalPage.vue') },
        { path: '/privacy', component: () => import('@/views/LegalPage.vue') },
        { path: '/login', component: () => import('@/views/Login.vue') },

        // ── 应用层（/zhiyu/*，桌面/手机/网页登录后同一套）──
        //    「我的」= 自己的 /user/:key（Profile.vue 本来就按 isMe 分了自己/他人两种形态）。
        //    见 docs/移动端与官网分层设计.md §2
        { path: '/zhiyu', redirect: '/zhiyu/learn' },
        { path: '/zhiyu/learn', component: () => import('@/views/Learn.vue') },
        // 话题后端 2026-12-12 已下线：旧链落广场，不再挂死页装空态
        { path: '/zhiyu/topics', redirect: '/zhiyu/notes' },
        { path: '/zhiyu/review', component: () => import('@/views/Review.vue') },
        { path: '/zhiyu/ai', component: () => import('@/views/AiPage.vue') },
        { path: '/zhiyu/user/favorites', component: () => import('@/views/MeFavorites.vue') },
        { path: '/zhiyu/user/stats', component: () => import('@/views/MeStats.vue') },
        { path: '/zhiyu/docs', component: () => import('@/views/Docs.vue') },
        { path: '/zhiyu/docs/:key', component: () => import('@/views/Docs.vue') },
        { path: '/zhiyu/activity', component: () => import('@/views/Activity.vue') },
        { path: '/zhiyu/admin-panel', component: () => import('@/views/AdminPanel.vue') },
        { path: '/zhiyu/notes', component: () => import('@/views/NotesSquare.vue') },
        { path: '/zhiyu/rankings', component: () => import('@/views/Rankings.vue') },
        { path: '/zhiyu/notes/:key', component: () => import('@/views/NoteReader.vue') },
        { path: '/zhiyu/user/:key', component: () => import('@/views/Profile.vue') },
        { path: '/zhiyu/follows', component: () => import('@/views/Follows.vue') },
        { path: '/zhiyu/edit-profile', component: () => import('@/views/EditProfile.vue') },
        { path: '/zhiyu/friends', component: () => import('@/views/Friends.vue') },
        { path: '/zhiyu/friends/remark/:rid', component: () => import('@/views/FriendRemark.vue') },
        { path: '/zhiyu/messages', component: () => import('@/views/Messages.vue') },
        { path: '/zhiyu/mall', component: () => import('@/views/Mall.vue') },
        { path: '/zhiyu/edit', component: () => import('@/views/EditNote.vue') },
        { path: '/zhiyu/settings', component: () => import('@/views/Settings.vue') },
        { path: '/zhiyu/settings/:section', component: () => import('@/views/Settings.vue') },
        { path: '/zhiyu/drafts', component: () => import('@/views/DraftBox.vue') },
        { path: '/zhiyu/recycle-bin', component: () => import('@/views/RecycleBin.vue') },
        { path: '/zhiyu/notifications', component: () => import('@/views/Notifications.vue') },
        { path: '/zhiyu/series', component: () => import('@/views/Series.vue') },
        { path: '/zhiyu/series/new', component: () => import('@/views/SeriesEdit.vue') },
        { path: '/zhiyu/series/:id', component: () => import('@/views/Series.vue') },
        { path: '/zhiyu/series/:id/edit', component: () => import('@/views/SeriesEdit.vue') },
        { path: '/zhiyu/pet', component: () => import('@/views/Pet.vue') },
        { path: '/zhiyu/questions', component: () => import('@/views/Questions.vue') },
        { path: '/zhiyu/mcp', component: () => import('@/views/McpManage.vue') },
        { path: '/zhiyu/mcp-pair', component: () => import('@/views/McpManage.vue') },
        { path: '/zhiyu/ai-memory', component: () => import('@/views/AiMemory.vue') },
        { path: '/zhiyu/ai-settings', component: () => import('@/views/AiSettings.vue') },
        { path: '/zhiyu/tasks', component: () => import('@/views/TaskCenter.vue') },
        { path: '/zhiyu/backup-restore', component: () => import('@/views/BackupRestore.vue') },
        { path: '/zhiyu/achievements', component: () => import('@/views/Achievements.vue') },
        { path: '/zhiyu/help-feedback', component: () => import('@/views/HelpFeedback.vue') },
        { path: '/zhiyu/tags', component: () => import('@/views/TagManage.vue') },
        { path: '/zhiyu/focus', component: () => import('@/views/Focus.vue') },
        { path: '/zhiyu/flashcards', component: () => import('@/views/Flashcards.vue') },
        { path: '/zhiyu/plans', component: () => import('@/views/Plans.vue') },
        { path: '/zhiyu/mastery', component: () => import('@/views/Mastery.vue') },
        { path: '/zhiyu/edit/:id', component: () => import('@/views/EditNote.vue') },
        { path: '/zhiyu/technical-document', redirect: '/zhiyu/docs' },
        { path: '/zhiyu/technical-document/:slug', redirect: to => ({ path: `/zhiyu/docs/${to.params.slug}` }) },
        { path: '/zhiyu/admin', component: () => import('@/views/Admin.vue') },
        { path: '/zhiyu/admin/batch', component: () => import('@/views/StudyBatch.vue') },
        { path: '/zhiyu/admin/import', component: () => import('@/views/StudyImport.vue') },

        // 旧路径兼容（改分层前的书签/外链）
        { path: '/learn', redirect: '/zhiyu/learn' },
        { path: '/review', redirect: '/zhiyu/review' },
        { path: '/notes', redirect: '/zhiyu/notes' },
        { path: '/notes/:key', redirect: to => ({ path: `/zhiyu/notes/${to.params.key}` }) },
        { path: '/docs', redirect: '/zhiyu/docs' },
        { path: '/docs/:key', redirect: to => ({ path: `/zhiyu/docs/${to.params.key}` }) },
        { path: '/admin', redirect: '/zhiyu/admin' },
        { path: '/edit', redirect: '/zhiyu/edit' },
        { path: '/edit/:id', redirect: to => ({ path: `/zhiyu/edit/${to.params.id}` }) },
        { path: '/settings', redirect: '/zhiyu/settings' },
        { path: '/mall', redirect: '/zhiyu/mall' },
        { path: '/messages', redirect: '/zhiyu/messages' },
        { path: '/friends', redirect: '/zhiyu/friends' },
        { path: '/user/:key', redirect: to => ({ path: `/zhiyu/user/${to.params.key}` }) },
        { path: '/ai', redirect: '/zhiyu/ai' },

        { path: '/:pathMatch(.*)*', component: () => import('@/views/NotFound.vue') },
    ],
    // 路由切换默认回顶；带 #hash 时平滑滚到锚点（避开固定导航栏）
    scrollBehavior(to, from, savedPosition) {
        if (savedPosition) return savedPosition
        if (to.hash) {
            return new Promise((resolve) => {
                setTimeout(() => {
                    const el = document.querySelector(to.hash)
                    if (el) {
                        const y = el.getBoundingClientRect().top + window.scrollY - 64
                        window.scrollTo({ top: y, behavior: 'smooth' })
                    }
                    resolve(false)
                }, 50)
            })
        }
        return { top: 0 }
    },
})

import { useAuthStore } from "@/stores/auth.js";
import { isAppShell } from "@/utils/env.js";
import { safeRedirect } from "@/utils/webAuth.js";

router.beforeEach((to, from, next) => {
    const auth = useAuthStore()
    const path = to.path
    // 需要登录的页面（应用层）
    const need = [
        '/zhiyu/admin', '/zhiyu/admin-panel', '/zhiyu/edit', '/zhiyu/messages', '/zhiyu/friends',
        '/zhiyu/follows', '/zhiyu/edit-profile',
        '/zhiyu/settings', '/zhiyu/learn', '/zhiyu/review', // 商城游客可逛，购买等动作在页内唤起登录带回跳
        '/zhiyu/ai', '/zhiyu/user/favorites', '/zhiyu/user/stats',
        '/zhiyu/drafts', '/zhiyu/recycle-bin', '/zhiyu/pet', '/zhiyu/questions',
        '/zhiyu/mcp', '/zhiyu/mcp-pair', '/zhiyu/ai-memory', '/zhiyu/ai-settings', '/zhiyu/tasks', '/zhiyu/backup-restore', '/zhiyu/achievements', '/zhiyu/focus',
        '/zhiyu/flashcards', '/zhiyu/plans', '/zhiyu/mastery',
    ].some(p => path === p || path.startsWith(p + '/'))
    if (need) {
        if (auth.isLogin) next()
        else next({ path: '/login', query: { redirect: to.fullPath } })
        return
    }
    if (path === '/login') {
        // 登录成功后进应用；官网层保留（不再从官网首页强跳）
        // 带 redirect 参数时去原想访问的页（见 Login.vue 的 goAfterLogin）
        if (auth.isLogin) {
            next(safeRedirect(to.query.redirect))
        }
        else next()
        return
    }
    // 根路径永远是官网首页（2026-12-01 用户定）：
    // 网页端不论登录与否都留在官网，登录后顶栏现头像下拉，点“进入应用”才进工作台；
    // 客户端（桌面/手机 App）本来就不承载官网，登录后直进工作台、未登录去登录页。
    if (path === '/') {
        if (isAppShell()) {
            if (auth.isLogin) { next('/zhiyu/learn'); return }
            next('/login'); return
        }
        next(); return
    }
    next()
})

// 各页标题：以前全站共用首页 title，分享 /download、/changelog 出去标题全是首页那套
const PAGE_TITLES = {
    '/': '知屿 · 个人知识库', '/features': '功能 · 知屿', '/download': '下载 · 知屿',
    '/changelog': '更新日志 · 知屿', '/guide': '使用指南 · 知屿', '/contact': '联系我们 · 知屿',
    '/terms': '服务条款 · 知屿', '/privacy': '隐私政策 · 知屿', '/login': '登录 · 知屿',
    '/zhiyu/learn': '学习 · 知屿', '/zhiyu/notes': '笔记广场 · 知屿', '/zhiyu/docs': '书房 · 知屿',
    '/zhiyu/messages': '消息 · 知屿', '/zhiyu/mall': '商城 · 知屿', '/zhiyu/settings': '设置 · 知屿',
    '/zhiyu/admin-panel': '管理后台 · 知屿', '/zhiyu/ai': 'AI 助手 · 知屿', '/zhiyu/ai-settings': 'AI 设置 · 知屿', '/zhiyu/ai-memory': 'AI 记忆 · 知屿', '/zhiyu/pet': '宠物 · 知屿',
    '/zhiyu/tasks': '任务中心 · 知屿', '/zhiyu/rankings': '排行榜 · 知屿',
}
router.afterEach((to) => {
    document.title = t(PAGE_TITLES[to.path] || '知屿 · 个人知识库')
})

export default router

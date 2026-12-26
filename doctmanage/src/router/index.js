import { createRouter, createWebHistory } from 'vue-router'
import Admin from "@/views/Admin.vue";
import Docs from "@/views/Docs.vue";
import Login from "@/views/Login.vue";
import Home from "@/views/Home.vue";
import Changelog from "@/views/Changelog.vue";
import Activity from "@/views/Activity.vue";
import Guide from "@/views/Guide.vue";
import NotesSquare from "@/views/NotesSquare.vue";
import Rankings from "@/views/Rankings.vue";
import NoteReader from "@/views/NoteReader.vue";
import Profile from "@/views/Profile.vue";
import Follows from "@/views/Follows.vue";
import EditProfile from "@/views/EditProfile.vue";
import Friends from "@/views/Friends.vue";
import Messages from "@/views/Messages.vue";
import Mall from "@/views/Mall.vue";
import EditNote from "@/views/EditNote.vue";
import Settings from "@/views/Settings.vue";
import LegalPage from "@/views/LegalPage.vue";
import Download from "@/views/Download.vue";
import AdminPanel from "@/views/AdminPanel.vue";
import Learn from "@/views/Learn.vue";
import Review from "@/views/Review.vue";
import MeFavorites from "@/views/MeFavorites.vue";
import MeStats from "@/views/MeStats.vue";
import AiPage from "@/views/AiPage.vue";
import AiMemory from "@/views/AiMemory.vue";
import Features from "@/views/Features.vue";
import Contact from "@/views/Contact.vue";
import Topics from "@/views/Topics.vue";
import DraftBox from "@/views/DraftBox.vue";
import RecycleBin from "@/views/RecycleBin.vue";
import Notifications from "@/views/Notifications.vue";
import Series from "@/views/Series.vue";
import SeriesEdit from "@/views/SeriesEdit.vue";
import Pet from "@/views/Pet.vue";
import Questions from "@/views/Questions.vue";
import McpManage from "@/views/McpManage.vue";
import TaskCenter from "@/views/TaskCenter.vue";
import Achievements from "@/views/Achievements.vue";
import HelpFeedback from "@/views/HelpFeedback.vue";
import TagManage from "@/views/TagManage.vue";
import Focus from "@/views/Focus.vue";
import Flashcards from "@/views/Flashcards.vue";
import Plans from "@/views/Plans.vue";
import Mastery from "@/views/Mastery.vue";
import StudyBatch from "@/views/StudyBatch.vue";
import StudyImport from "@/views/StudyImport.vue";

// 分层：官网层在根路径（/），应用层统一挂在 /zhiyu/ 下。
// 本地与线上一致：localhost:5173/ = 官网，localhost:5173/zhiyu/learn = 应用。
const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes: [
        // ── 官网层（公开，只存在于网页版；客户端由守卫直接送进应用）──
        { path: '/', component: Home },
        { path: '/features', component: Features },
        { path: '/download', component: Download },
        { path: '/changelog', component: Changelog },
        { path: '/guide', component: Guide },
        { path: '/contact', component: Contact },
        { path: '/terms', component: LegalPage },
        { path: '/privacy', component: LegalPage },
        { path: '/login', component: Login },

        // ── 应用层（/zhiyu/*，桌面/手机/网页登录后同一套）──
        //    「我的」= 自己的 /user/:key（Profile.vue 本来就按 isMe 分了自己/他人两种形态）。
        //    见 docs/移动端与官网分层设计.md §2
        { path: '/zhiyu', redirect: '/zhiyu/learn' },
        { path: '/zhiyu/learn', component: Learn },
        { path: '/zhiyu/topics', component: Topics },
        { path: '/zhiyu/review', component: Review },
        { path: '/zhiyu/ai', component: AiPage },
        { path: '/zhiyu/user/favorites', component: MeFavorites },
        { path: '/zhiyu/user/stats', component: MeStats },
        { path: '/zhiyu/docs', component: Docs },
        { path: '/zhiyu/docs/:key', component: Docs },
        { path: '/zhiyu/activity', component: Activity },
        { path: '/zhiyu/admin-panel', component: AdminPanel },
        { path: '/zhiyu/notes', component: NotesSquare },
        { path: '/zhiyu/rankings', component: Rankings },
        { path: '/zhiyu/notes/:key', component: NoteReader },
        { path: '/zhiyu/user/:key', component: Profile },
        { path: '/zhiyu/follows', component: Follows },
        { path: '/zhiyu/edit-profile', component: EditProfile },
        { path: '/zhiyu/friends', component: Friends },
        { path: '/zhiyu/messages', component: Messages },
        { path: '/zhiyu/mall', component: Mall },
        { path: '/zhiyu/edit', component: EditNote },
        { path: '/zhiyu/settings', component: Settings },
        { path: '/zhiyu/settings/:section', component: Settings },
        { path: '/zhiyu/drafts', component: DraftBox },
        { path: '/zhiyu/recycle-bin', component: RecycleBin },
        { path: '/zhiyu/notifications', component: Notifications },
        { path: '/zhiyu/series', component: Series },
        { path: '/zhiyu/series/new', component: SeriesEdit },
        { path: '/zhiyu/series/:id', component: Series },
        { path: '/zhiyu/series/:id/edit', component: SeriesEdit },
        { path: '/zhiyu/pet', component: Pet },
        { path: '/zhiyu/questions', component: Questions },
        { path: '/zhiyu/mcp', component: McpManage },
        { path: '/zhiyu/mcp-pair', component: McpManage },
        { path: '/zhiyu/ai-memory', component: AiMemory },
        { path: '/zhiyu/tasks', component: TaskCenter },
        { path: '/zhiyu/achievements', component: Achievements },
        { path: '/zhiyu/help-feedback', component: HelpFeedback },
        { path: '/zhiyu/tags', component: TagManage },
        { path: '/zhiyu/focus', component: Focus },
        { path: '/zhiyu/flashcards', component: Flashcards },
        { path: '/zhiyu/plans', component: Plans },
        { path: '/zhiyu/mastery', component: Mastery },
        { path: '/zhiyu/edit/:id', component: EditNote },
        { path: '/zhiyu/technical-document', redirect: '/zhiyu/docs' },
        { path: '/zhiyu/technical-document/:slug', redirect: to => ({ path: `/zhiyu/docs/${to.params.slug}` }) },
        { path: '/zhiyu/admin', component: Admin },
        { path: '/zhiyu/admin/batch', component: StudyBatch },
        { path: '/zhiyu/admin/import', component: StudyImport },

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
        '/zhiyu/mcp', '/zhiyu/mcp-pair', '/zhiyu/ai-memory', '/zhiyu/tasks', '/zhiyu/achievements', '/zhiyu/focus',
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

export default router

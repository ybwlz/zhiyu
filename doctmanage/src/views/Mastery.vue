<!-- 掌握度（网页补页，与 App 同接口 mastery-summary）：按知识点与来源看弱项。
     加载失败明说可重试不摆假0；没练过的明说没练过。 -->
<template>
  <div class="box-page">
    <div class="box-head">
      <button class="box-back" type="button" @click="$router.back()" :aria-label="$t('返回')">←</button>
      <h1 class="box-title">{{ $t('掌握度') }}</h1>
      <span v-if="data" class="box-count">{{ $t('共 {a} 题 · 练过 {b} 题', { a: data.total_questions, b: data.practiced_questions }) }}</span>
    </div>

    <div v-if="loading" class="box-tip">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="done">
      <p>{{ $t('{a}，没加载出来，不代表掌握度是 0。', { a: loadError }) }}</p>
      <button type="button" class="pill primary" @click="load">{{ $t('重试') }}</button>
    </div>
    <template v-else-if="data">
      <EmptyState v-if="!data.total_questions" icon="chart" :title="$t('还没有题目，算不出掌握度')"
        :text="$t('先去题库出几道题练一练，这里就会按知识点显示强弱')"
        :cta-text="$t('去题库')" @cta="$router.push('/zhiyu/questions')" />
      <template v-else>
        <h2 class="sec">{{ $t('按知识点（最弱在前）') }}</h2>
        <div v-for="g in data.knowledge_groups" :key="g.knowledge_tag || '__none'" class="row">
          <div class="row-main">
            <span>{{g.knowledge_tag || $t('未分类')}}
              <span v-if="g.weak" class="tag bad">{{ $t('待加强') }}</span>
              <span v-if="!g.practiced" class="tag">{{ $t('还没练过') }}</span></span>
            <span class="meta">{{ $t('练过 {a} / {b} 题', { a: g.practiced, b: g.total }) }}<span v-if="g.source_note_title"> {{ $t('· 主要来自《{a}》', { a: g.source_note_title }) }}</span></span>
            <div class="bar"><div class="bar-fill" :class="{ weak: g.weak }"
              :style="{ width: Math.round((g.mastery || 0) * 100) + '%' }"></div></div>
          </div>
          <b class="pct">{{ Math.round((g.mastery || 0) * 100) }}%</b>
        </div>
        <h2 class="sec">{{ $t('按来源') }}</h2>
        <div v-for="(g, i) in data.groups" :key="i" class="row">
          <div class="row-main">
            <span>{{g.title || $t('未关联笔记的题')}}
              <span v-if="g.weak" class="tag bad">{{ $t('待加强') }}</span>
              <span v-if="!g.practiced" class="tag">{{ $t('还没练过') }}</span></span>
            <span class="meta">{{ $t('练过 {a} / {b} 题', { a: g.practiced, b: g.total }) }}</span>
            <div class="bar"><div class="bar-fill" :class="{ weak: g.weak }"
              :style="{ width: Math.round((g.mastery || 0) * 100) + '%' }"></div></div>
          </div>
          <b class="pct">{{ Math.round((g.mastery || 0) * 100) }}%</b>
        </div>
        <div class="row-acts">
          <button type="button" class="pill primary" @click="$router.push('/zhiyu/questions')">{{ $t('去抽题练习') }}</button>
          <button type="button" class="pill" @click="$router.push('/zhiyu/questions?tab=wrong')">{{ $t('看错题本') }}</button>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
import { t as tr } from '@/i18n/index.js'
import { ref, onMounted } from 'vue'
import api from '@/utils/api.js'
import EmptyState from '@/components/EmptyState.vue'

const loading = ref(true)
const loadError = ref('')
const data = ref(null)
const errMsg = (e, d) => e?.response?.data?.error?.message || e?.response?.data?.error || d

async function load() {
  loading.value = true; loadError.value = ''
  try {
    const r = await api.get('/questions/mastery-summary')
    data.value = r.data.data
  } catch (e) { loadError.value = errMsg(e, tr('掌握度加载失败')) }
  loading.value = false
}
onMounted(load)
</script>

<style scoped>
.box-page { padding: var(--page-pad-top) 32px 40px; max-width: 860px; margin: 0 auto; box-sizing: border-box; }
.box-head { display: flex; align-items: center; gap: 10px; margin-bottom: var(--sp-4); }
.box-back { border: none; background: transparent; font-size: 18px; color: var(--text1); cursor: pointer; padding: 2px var(--sp-1); min-height: 44px; }
.box-title { margin: 0; font-size: 17px; font-weight: var(--fw-xbold); color: var(--text1); flex: 1; font-family: var(--font-display); }
.box-count { font-size: var(--fs-sm); color: var(--text2); }
.box-tip { text-align: center; padding: 28px 0; color: var(--text2); }
.sec { font-family: var(--font-display); font-size: var(--fs-lg); color: var(--text1); margin: var(--sp-4) 0 var(--sp-2); }
.row { display: flex; align-items: center; gap: 14px; padding: 10px var(--sp-1); border-bottom: 1px solid var(--border); color: var(--text1); }
.row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 5px; overflow-wrap: anywhere; }
.meta { font-size: var(--fs-sm); color: var(--text2); }
.tag { font-size: var(--fs-xs); color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 1px 9px; margin-left: 6px; }
.tag.bad { color: #cf3a3a; border-color: #cf3a3a; }
.bar { height: 6px; border-radius: 999px; background: color-mix(in srgb, var(--border) 70%, transparent); overflow: hidden; }
.bar-fill { height: 100%; background: var(--brand-1); border-radius: 999px; }
.bar-fill.weak { background: #cf3a3a; }
.pct { font-family: var(--font-display); min-width: 48px; text-align: right; }
.row-acts { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 18px; }
.pill { border: 1px solid var(--border); background: transparent; color: var(--text1); border-radius: 999px; padding: 7px 18px; min-height: 40px; cursor: pointer; font-size: var(--fs-sm); font-family: inherit; }
.pill.primary { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.done { text-align: center; padding: 24px 0; color: var(--text1); }
@media (max-width: 900px) { .box-page { padding-left: var(--sp-3); padding-right: var(--sp-3); } .box-count { display: none; } }

/* 桌面宽屏放宽一档（2026-12-29）：860 在 1920 只占半屏 */
@media (min-width: 1440px) { .box-page { max-width: 1060px; } }
@media (min-width: 1760px) { .box-page { max-width: 1240px; } }
</style>

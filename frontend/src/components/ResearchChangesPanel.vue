<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown } from 'lucide-vue-next'
import type { ResearchChanges } from '../research'

const props = defineProps<{ changes: ResearchChanges, open?: boolean }>()
const fields: Record<string, string> = {
  title: '标题', authors: '作者', abstract: '摘要', date: '发表日期', venue: '发表来源',
  doi: 'DOI', arxiv: 'arXiv', kind: '论文类型', pdfs: '开放全文位置',
}
const groups = computed(() => [
  { label: '新入选的优先阅读论文', rows: props.changes.new_important },
  { label: '加入项目的论文', rows: props.changes.new_papers },
  { label: '新获取的全文', rows: props.changes.new_full_text },
])
</script>

<template>
  <details id="research-changes" class="research-disclosure research-project-changes" :open="open || undefined">
    <summary>
      <ChevronDown :size="16" aria-hidden="true" /> 本轮变更
      <span class="muted research-caption">{{ changes.new_papers.length }} 篇新入选 · {{ changes.new_full_text.length }} 篇新获取全文 · {{ changes.metadata.length }} 篇题录更新</span>
    </summary>
    <div class="research-change-content">
      <section v-for="group in groups.filter(item => item.rows.length)" :key="group.label">
        <h3>{{ group.label }}</h3><ul><li v-for="item in group.rows" :key="item.work_id">{{ item.title }}</li></ul>
      </section>
      <section v-if="changes.metadata.length">
        <h3>题录更新</h3><ul><li v-for="item in changes.metadata" :key="item.work_id">{{ item.title }} · {{ item.fields.map(field => fields[field] || field).join('、') }}</li></ul>
      </section>
      <section v-if="changes.priorities.length">
        <h3>自动推荐优先级变化</h3><ul><li v-for="item in changes.priorities" :key="item.work_id">{{ item.title }} · {{ item.from }} → {{ item.to }}</li></ul>
      </section>
      <section v-if="changes.versions.length">
        <h3>题录报告的正式版本</h3>
        <ul><li v-for="item in changes.versions" :key="item.work_id">{{ item.title }} · <a class="research-link" :href="'https://doi.org/' + encodeURIComponent(item.doi).replace(/%2F/i, '/')" target="_blank" rel="noopener noreferrer">{{ item.doi }}</a></li></ul>
      </section>
      <p v-if="changes.directions.length">新增研究方向 · {{ changes.directions.join('、') }}</p>
      <details v-if="changes.new_discoveries?.length" class="research-disclosure">
        <summary><ChevronDown :size="14" aria-hidden="true" /> {{ changes.new_discoveries.length }} 条新发现的候选题录</summary>
        <ul><li v-for="item in changes.new_discoveries" :key="item.identity">
          <a class="research-link" :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.title }}</a>
        </li></ul>
      </details>
      <section>
        <h3>覆盖范围</h3>
        <p>{{ changes.coverage.year_from ?? '不限' }} 至 {{ changes.coverage.year_to ?? '不限' }} · {{ changes.coverage.candidates }} 条候选 · {{ changes.coverage.rule }}</p>
        <p v-if="changes.coverage.since">上轮调研起点 {{ changes.coverage.since.slice(0, 10) }}，日期不完整的记录按年份保留。</p>
        <p>检索词 · {{ changes.coverage.queries.join('；') }}</p>
        <p class="muted">结果受数据源收录及本轮预算限制。候选中未入选的论文可能在后续调研中补充。</p>
        <ul v-if="Object.keys(changes.coverage.warnings).length">
          <li v-for="(warning, source) in changes.coverage.warnings" :key="source">{{ source }} · {{ warning }}</li>
        </ul>
      </section>
    </div>
  </details>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, Check, ChevronDown } from 'lucide-vue-next'
import { sizeLabel } from '../api'
import type { ResearchRun } from '../research'
import { taskActive } from '../tasks'

const props = defineProps<{ run: ResearchRun, pending: boolean }>()
const emit = defineEmits<{ action: [action: 'cancel' | 'retry'] }>()
const active = computed(() => taskActive(props.run))
const phase = computed(() => props.run.status === 'queued' ? '等待执行' :
  props.run.stages[props.run.completed] || '正在提交成果')
const issue = computed(() => props.run.stage_error?.message || props.run.error)
const warnings = computed(() => Object.entries(props.run.warnings))
const stats = computed(() => [
  { label: '已发现候选', value: `${props.run.usage.candidates} 篇` },
  { label: '学术请求', value: `${props.run.usage.requests} / ${props.run.budgets.requests}` },
  ...(props.run.budgets.downloads ? [
    { label: '全文获取尝试', value: `${props.run.usage.download_attempts} / ${props.run.budgets.downloads}` },
    { label: '下载用量', value: `${props.run.usage.download_bytes ? sizeLabel(props.run.usage.download_bytes) : '0 MB'} / ${sizeLabel(props.run.budgets.download_bytes)}` },
  ] : []),
])
</script>

<template>
  <section class="research-process" aria-label="调研过程">
    <div v-if="active || issue || run.can_retry" class="research-process-current">
      <div v-if="active" class="research-process-head">
        <div>
          <h2>调研进度</h2>
          <p role="status">{{ phase }} · {{ run.completed }} / {{ run.stages.length }} 阶段</p>
        </div>
        <button type="button" class="button" :disabled="pending" @click="emit('action', 'cancel')">取消调研</button>
      </div>
      <progress v-if="active" :value="run.completed" :max="run.stages.length" aria-label="已完成调研阶段" />
      <dl v-if="active" class="research-stats">
        <div v-for="stat in stats" :key="stat.label"><dt>{{ stat.label }}</dt><dd>{{ stat.value }}</dd></div>
      </dl>
      <p v-if="issue" :class="run.status === 'failed' ? 'error' : 'research-notice'" role="status">
        <template v-if="run.stage_error">{{ run.stages[run.stage_error.stage - 1] }} · </template>{{ issue }}
      </p>
      <div v-if="run.can_retry && !active" class="research-retry">
        <p id="research-retry-consent" class="muted research-caption">沿用已保存的进度。继续即授权使用相同的单次检索与下载预算。</p>
        <button type="button" class="button" :disabled="pending" aria-describedby="research-retry-consent" @click="emit('action', 'retry')">授权并继续调研</button>
      </div>
    </div>

    <ul v-if="active && warnings.length" class="research-warnings" aria-label="数据源提示">
      <li v-for="[source, warning] in warnings" :key="source">{{ source }} · {{ warning }}</li>
    </ul>

    <details :key="String(active)" class="research-disclosure research-process-details" :open="active || undefined">
      <summary>
        <ChevronDown :size="16" aria-hidden="true" /> <span>{{ active ? '执行阶段与检索范围' : '调研过程与资源用量' }}</span>
        <span v-if="!active && warnings.length" class="research-caption muted">{{ warnings.length }} 条提示</span>
      </summary>
      <div class="research-process-body">
        <ol class="research-stages">
          <li v-for="(stage, index) in run.stages" :key="stage" :aria-current="active && run.status === 'running' && index === run.completed ? 'step' : undefined">
            <Check v-if="index < run.completed" :size="14" aria-hidden="true" />
            <span v-else class="research-stage-number" aria-hidden="true">{{ index + 1 }}</span>
            <span>{{ stage }}</span><span v-if="index < run.completed" class="sr-only">已完成</span>
          </li>
        </ol>
        <dl v-if="!active" class="research-stats">
          <div v-for="stat in stats" :key="stat.label"><dt>{{ stat.label }}</dt><dd>{{ stat.value }}</dd></div>
        </dl>
        <dl class="research-process-scope">
          <div v-if="run.scope.goal"><dt>研究目标</dt><dd>{{ run.scope.goal }}</dd></div>
          <div v-if="run.scope.focus"><dt>研究重点</dt><dd>{{ run.scope.focus }}</dd></div>
          <div><dt>发表年份</dt><dd>{{ run.scope.year_from ?? '不限' }} 至 {{ run.scope.year_to ?? '不限' }}</dd></div>
          <div v-if="run.normalized !== null"><dt>论文筛选</dt><dd>去重后 {{ run.normalized }} 篇<template v-if="run.relevant !== null"> · {{ run.relevant }} 篇通过相关性筛选</template></dd></div>
          <div v-if="run.plan.queries.length"><dt>检索词</dt><dd>{{ run.plan.queries.join('；') }}</dd></div>
          <div><dt>本轮预算</dt><dd>{{ run.budgets.candidates }} 条候选 · {{ run.budgets.graph_depth }} 层引用扩展 · {{ run.budgets.seconds }} 秒<template v-if="run.budgets.downloads"> · {{ run.budgets.downloads }} 篇全文 · 单篇 {{ sizeLabel(run.budgets.file_bytes) }}</template></dd></div>
          <div><dt>累计用量</dt><dd>{{ run.totals.requests }} 次请求 · {{ run.totals.download_attempts }} 次全文获取 · {{ run.totals.download_bytes ? sizeLabel(run.totals.download_bytes) : '0 MB' }} · 第 {{ run.attempts }} / {{ run.budgets.attempts }} 次执行</dd></div>
        </dl>
        <ul v-if="!active && warnings.length" class="research-warnings" aria-label="数据源提示">
          <li v-for="[source, warning] in warnings" :key="source">{{ source }} · {{ warning }}</li>
        </ul>
        <RouterLink class="research-link" :to="{ name: 'tasks', query: { selected: run.task_id } }">查看活动 <ArrowUpRight :size="14" aria-hidden="true" /></RouterLink>
      </div>
    </details>
  </section>
</template>

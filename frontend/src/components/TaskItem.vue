<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, Download } from 'lucide-vue-next'
import { artifactUrl, dateLabel, sizeLabel } from '../api'
import type { ProcessingTask } from '../api'
import { useWorkspace } from '../store'
import { taskDetailLink, taskSources } from '../tasks'
import { taskTool } from '../tools'
import TaskStatus from './TaskStatus.vue'
import TaskProgress from './TaskProgress.vue'

const props = defineProps<{ task: ProcessingTask; compact?: boolean }>()
const store = useWorkspace()
const tool = computed(() => taskTool(props.task.operation))
const originals = computed(() => taskSources(props.task, store.documents))
const sources = computed(() => originals.value.filter(({ available }) => available))
const detail = computed(() => taskDetailLink(props.task.id))
const canRetry = computed(() => originals.value.length > 0 && originals.value.every(({ available }) => available) &&
  (props.task.status === 'failed' || props.task.status === 'cancelled'))
const resultWorkspace = computed(() => {
  const { operation, status, id } = props.task
  if (status !== 'succeeded' || operation === 'ocr' || operation === 'index') return undefined
  return { name: 'tools', query: { op: operation, task: id, document: sources.value.map((item) => item.id) } }
})
const recovery = computed(() => {
  const doc = sources.value[0]
  if (!doc) return undefined
  if (props.task.operation === 'ocr' || props.task.operation === 'index') {
    return { name: 'reader', params: { id: doc.id }, query: { assistant: 'question' } }
  }
  const document = props.task.operation === 'merge' ? sources.value.map((item) => item.id) : doc.id
  return { name: 'tools', query: { op: props.task.operation, document } }
})
const recoveryLabel = computed(() => props.task.operation === 'ocr' || props.task.operation === 'index' ? '打开研究助手' : '重新配置任务')
</script>

<template>
  <article :id="`task-${task.id}`" class="task-entry">
    <div class="task-entry-main">
      <component :is="tool.icon" :size="16" aria-hidden="true" />
      <h3 v-if="compact" :title="tool.name"><RouterLink :to="detail">{{ tool.name }}</RouterLink></h3>
      <h3 v-else>{{ tool.name }}</h3>
    </div>
    <div class="task-sources">
      <template v-for="source in (compact ? originals.slice(0, 1) : originals)" :key="source.id">
        <RouterLink v-if="source.available" :title="source.document?.name" :to="{ name: 'reader', params: { id: source.id } }">{{ source.document?.name }}</RouterLink>
        <span v-else :title="source.document?.name">{{ source.document ? `${source.document.name}（已删除）` : '原件已删除' }}</span>
      </template>
      <span v-if="compact && !originals.length">—</span>
      <RouterLink v-if="compact && originals.length > 1" :to="detail" :aria-label="`另有 ${originals.length - 1} 份原件`">+{{ originals.length - 1 }}</RouterLink>
    </div>
    <div class="task-state">
      <TaskStatus :status="task.status" />
      <TaskProgress v-if="compact && task.status === 'running'" :task="task" />
    </div>
    <time :datetime="task.created_at" title="提交时间">{{ dateLabel(task.created_at) }}</time>
    <div class="task-artifacts">
      <a v-for="item in (compact ? task.artifacts.slice(0, 1) : task.artifacts)" :key="item.id" :download="item.name"
        :href="artifactUrl(item.id)" :title="'下载 ' + item.name" :aria-label="'下载 ' + item.name">
        <Download :size="15" aria-hidden="true" /><span>{{ item.name }}</span><small v-if="!compact">{{ sizeLabel(item.size) }}</small>
      </a>
      <RouterLink v-if="compact && task.artifacts.length > 1" :to="detail" :aria-label="`全部 ${task.artifacts.length} 个产物`">+{{ task.artifacts.length - 1 }}</RouterLink>
      <span v-if="compact && !task.artifacts.length" class="task-no-artifact" aria-label="无下载产物">—</span>
      <RouterLink v-if="!compact && resultWorkspace" :to="resultWorkspace" class="text-link">查看处理结果 <ArrowUpRight :size="14" /></RouterLink>
    </div>
    <div v-if="task.error || (compact && canRetry) || (task.status === 'failed' && recovery)" class="task-failure">
      <p v-if="task.error">{{ task.error }}</p>
      <RouterLink v-if="compact && canRetry" :to="detail" class="text-link">查看详情并重试 <ArrowUpRight :size="13" /></RouterLink>
      <RouterLink v-if="task.status === 'failed' && recovery" :to="recovery" class="text-link">{{ recoveryLabel }} <ArrowUpRight :size="13" /></RouterLink>
    </div>
  </article>
</template>

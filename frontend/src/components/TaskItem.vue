<script setup lang="ts">
import { computed } from 'vue'
import { ArrowUpRight, Download } from 'lucide-vue-next'
import { artifactUrl, dateLabel, sizeLabel } from '../api'
import type { ProcessingTask } from '../api'
import { useWorkspace } from '../store'
import { taskTool } from '../tools'
import TaskStatus from './TaskStatus.vue'

const props = defineProps<{ task: ProcessingTask; compact?: boolean }>()
const store = useWorkspace()
const tool = computed(() => taskTool(props.task.operation))
const ids = computed(() => props.task.source_ids ?? (props.task.document_id ? [props.task.document_id] : []))
const sources = computed(() => ids.value.flatMap((id) => store.documents.find((doc) => doc.id === id) ?? []))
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
</script>

<template>
  <article :id="`task-${task.id}`" class="task-entry">
    <div class="task-entry-main">
      <component :is="tool.icon" :size="16" aria-hidden="true" />
      <h3 v-if="compact" :title="tool.name"><RouterLink :to="{ name: 'tasks', query: { selected: task.id } }">{{ tool.name }}</RouterLink></h3>
      <h3 v-else>{{ tool.name }}</h3>
    </div>
    <div class="task-sources">
      <RouterLink v-for="doc in (compact ? sources.slice(0, 1) : sources)" :key="doc.id" :title="doc.name" :to="{ name: 'reader', params: { id: doc.id } }">{{ doc.name }}</RouterLink>
      <span v-if="ids.length > sources.length">{{ ids.length - sources.length }} 份原件已删除</span>
      <RouterLink v-if="compact && sources.length > 1" :to="{ name: 'tasks', query: { selected: task.id } }" :aria-label="`另有 ${sources.length - 1} 份原件`">+{{ sources.length - 1 }}</RouterLink>
    </div>
    <TaskStatus :status="task.status" />
    <time :datetime="task.created_at" title="提交时间">{{ dateLabel(task.created_at) }}</time>
    <div class="task-artifacts">
      <a v-for="item in (compact ? task.artifacts.slice(0, 1) : task.artifacts)" :key="item.id" download :href="artifactUrl(item.id)" :title="item.name">
        <Download :size="15" /><span>{{ item.name }}</span><small v-if="!compact">{{ sizeLabel(item.size) }}</small>
      </a>
      <RouterLink v-if="compact && task.artifacts.length > 1" :to="{ name: 'tasks', query: { selected: task.id } }" :aria-label="`全部 ${task.artifacts.length} 个产物`">+{{ task.artifacts.length - 1 }}</RouterLink>
      <RouterLink v-if="!compact && resultWorkspace" :to="resultWorkspace" class="text-link">查看处理结果 <ArrowUpRight :size="14" /></RouterLink>
    </div>
    <div v-if="task.error || task.status === 'failed' && recovery" class="task-failure">
      <p v-if="task.error">{{ task.error }}</p>
      <RouterLink v-if="task.status === 'failed' && recovery" :to="recovery" class="text-link">{{ task.document_id ? '打开文档助手' : '重新配置任务' }} <ArrowUpRight :size="13" /></RouterLink>
    </div>
  </article>
</template>

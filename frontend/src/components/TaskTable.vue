<script setup lang="ts">
import { ChevronRight, Download } from 'lucide-vue-next'
import { artifactUrl, dateLabel } from '../api'
import type { ProcessingTask } from '../api'
import { useWorkspace } from '../store'
import { taskActive, taskSources } from '../tasks'
import { taskTool } from '../tools'
import TaskProgress from './TaskProgress.vue'
import TaskStatus from './TaskStatus.vue'

defineProps<{ tasks: ProcessingTask[]; label: string; active?: boolean; selected?: string }>()
const emit = defineEmits<{ open: [id: string] }>()
const store = useWorkspace()

function openRow(event: MouseEvent, id: string) {
  if (!(event.target as Element).closest('button, a')) emit('open', id)
}
</script>

<template>
  <div class="card task-center-table">
    <table :aria-label="label">
      <colgroup><col class="task-col-type" /><col /><col class="task-col-status" /><col class="task-col-time" /><col class="task-col-actions" /></colgroup>
      <thead><tr><th scope="col">任务</th><th scope="col">关联文档</th><th scope="col">状态</th><th scope="col" class="task-time">提交时间</th><th scope="col" class="task-actions-heading">操作</th></tr></thead>
      <tbody>
        <tr v-for="task in tasks" :key="task.id" :class="{ 'task-row-selected': selected === task.id }" @click="openRow($event, task.id)">
          <th scope="row">
            <span class="task-row-name"><span class="task-type-icon"><component :is="taskTool(task.operation).icon" :size="19" /></span>
              <span>{{ taskTool(task.operation).name }}</span></span>
          </th>
          <td class="task-row-source">
            <span v-if="task.research_field" :title="task.research_field">{{ task.research_field }}</span>
            <template v-for="source in taskSources(task, store.documents).slice(0, 1)" :key="source.id">
              <RouterLink v-if="source.available" :to="{ name: 'reader', params: { id: source.id } }" :title="source.document?.name">{{ source.document?.name }}</RouterLink>
              <span v-else class="muted" :title="source.document?.name">{{ source.document?.name || '原件已删除' }}</span>
            </template>
            <small v-if="(task.source_ids?.length ?? 0) > 1" class="muted">另有 {{ task.source_ids!.length - 1 }} 份文档</small>
            <small class="task-mobile-time"><time :datetime="task.created_at">{{ dateLabel(task.created_at) }}</time></small>
          </td>
          <td>
            <TaskStatus :status="task.status" />
            <TaskProgress v-if="active && taskActive(task) && task.status === 'running'" :task="task" />
            <small v-else-if="task.result?.index_chunks != null" class="task-result-hint">{{ task.result.index_chunks }} 个片段</small>
          </td>
          <td class="task-time"><time :datetime="task.created_at">{{ dateLabel(task.created_at) }}</time></td>
          <td>
            <div class="task-row-actions">
              <a v-if="task.artifacts.length === 1" class="icon-btn task-row-download" :href="artifactUrl(task.artifacts[0].id)"
                download :aria-label="'下载 ' + task.artifacts[0].name" :title="'下载 ' + task.artifacts[0].name"><Download :size="16" /></a>
              <button type="button" class="icon-btn task-row-open" :aria-label="'查看' + taskTool(task.operation).name + '详情'"
                title="查看详情" @click="emit('open', task.id)"><span>详情</span><ChevronRight :size="15" /></button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

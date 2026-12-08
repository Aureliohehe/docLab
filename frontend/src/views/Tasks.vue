<script setup lang="ts">
import { computed, ref } from 'vue'
import { Activity, Download } from 'lucide-vue-next'
import { useRoute } from 'vue-router'
import { artifactUrl, dateLabel, sizeLabel } from '../api'
import { useTaskPolling } from '../taskPolling'
import { useWorkspace } from '../store'
import { taskTool } from '../tools'
import TaskStatus from '../components/TaskStatus.vue'

const store = useWorkspace()
const route = useRoute()
const error = useTaskPolling()
const filter = ref('')
const visible = computed(() => filter.value ? store.tasks.filter((task) => task.status === filter.value) : store.tasks)
const names = computed(() => new Map(store.documents.map((doc) => [doc.id, doc.name])))
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>任务记录</h1><p>查看文档处理、索引及 OCR 的运行情况。</p></div>
      <label class="task-filter"><select v-model="filter" aria-label="筛选任务状态"><option value="">所有状态</option><option value="queued">排队中</option><option value="running">处理中</option><option value="succeeded">已完成</option><option value="failed">失败</option></select></label>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div v-if="!store.tasks.length" class="card empty"><span class="empty-icon"><Activity :size="24" /></span><strong>暂无处理任务</strong><RouterLink class="button" to="/tools">打开文档工具</RouterLink></div>
    <div v-else-if="!visible.length" class="empty card"><strong>没有符合条件的任务</strong><button class="button" @click="filter = ''">清除筛选</button></div>
    <div v-else class="task-list">
      <article v-for="task in visible" :key="task.id" :class="['card task-card', { 'selected-tool': route.query.selected === task.id }]">
        <div class="section-head">
          <div class="task-title"><span :class="['metric-icon', taskTool(task.operation).color]"><component :is="taskTool(task.operation).icon" :size="19" /></span><div><h2>{{ taskTool(task.operation).name }}</h2><p class="muted">{{ dateLabel(task.created_at) }}</p></div></div>
          <TaskStatus :status="task.status" />
        </div>
        <RouterLink v-if="task.document_id && names.has(task.document_id)" class="text-link" :to="{ name: 'reader', params: { id: task.document_id } }">{{ names.get(task.document_id) }}</RouterLink>
        <p v-if="task.error" class="error">{{ task.error }}</p>
        <a v-for="item in task.artifacts" :key="item.id" download :href="artifactUrl(item.id)" class="download-row"><Download :size="17" /><strong>{{ item.name }}</strong><span class="muted">{{ sizeLabel(item.size) }}</span></a>
      </article>
    </div>
  </div>
</template>

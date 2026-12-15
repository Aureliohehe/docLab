<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, CheckCircle2, ChevronLeft, ChevronRight, RefreshCw, Search, X } from 'lucide-vue-next'
import type { ProcessingTask, TaskStatus } from '../api'
import { useWorkspace } from '../store'
import { taskActive, taskSources, taskStatusNames } from '../tasks'
import { operations, taskTool } from '../tools'
import TaskDetails from '../components/TaskDetails.vue'
import TaskTable from '../components/TaskTable.vue'

const store = useWorkspace()
const route = useRoute()
const router = useRouter()
const search = ref('')
const type = ref<ProcessingTask['operation'] | ''>('')
const filter = ref<TaskStatus | ''>('')
const page = ref(1)
const pageSize = 12
const types = [...operations, 'index', 'ocr', 'research'] as const
const selected = computed(() => typeof route.query.selected === 'string' ? route.query.selected : undefined)
const filtered = computed(() => {
  const query = search.value.trim().toLowerCase()
  return store.tasks.filter((task) => {
    if (type.value && task.operation !== type.value || filter.value && task.status !== filter.value) return false
    if (!query) return true
    return [
      taskTool(task.operation).name, task.research_field ?? "",
      ...taskSources(task, store.documents).map(({ document }) => document?.name || ''),
      ...task.artifacts.map(({ name }) => name),
    ].some((value) => value.toLowerCase().includes(query))
  })
})
const active = computed(() => filtered.value.filter(taskActive))
const history = computed(() => filtered.value.filter((task) => !taskActive(task)))
const pageCount = computed(() => Math.max(1, Math.ceil(history.value.length / pageSize)))
const rows = computed(() => history.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const filtering = computed(() => Boolean(search.value.trim() || type.value || filter.value))

watch([search, type, filter], () => { page.value = 1 })
watch(pageCount, (value) => { page.value = Math.min(page.value, value) })

function clearFilters() {
  search.value = ''
  type.value = ''
  filter.value = ''
}

function open(id?: string) {
  void router.replace({ query: { ...route.query, selected: id } })
}

function refresh() {
  void store.refreshTasks().catch(() => {})
}
</script>

<template>
  <div class="page task-center">
    <div class="page-head task-center-heading">
      <div><h1>活动</h1><p>可搜索最近 100 条任务，以及较早的进行中任务。</p></div>
    </div>
    <div class="task-center-toolbar" aria-label="任务筛选">
      <label class="input-icon task-search"><Search :size="16" />
        <input v-model="search" type="search" placeholder="搜索任务、文档或产物" aria-label="搜索任务、文档或产物" />
      </label>
      <select v-model="type" class="task-type-filter" aria-label="筛选任务类型">
        <option value="">所有类型</option><option v-for="item in types" :key="item" :value="item">{{ taskTool(item).name }}</option>
      </select>
      <select v-model="filter" aria-label="筛选任务状态">
        <option value="">所有状态</option><option v-for="(label, status) in taskStatusNames" :key="status" :value="status">{{ label }}</option>
      </select>
      <button v-if="filtering" type="button" class="icon-btn" aria-label="清除任务筛选" title="清除筛选" @click="clearFilters"><X :size="16" /></button>
      <button type="button" class="button task-refresh" :disabled="store.tasksLoading" @click="refresh"><RefreshCw :size="15" /> 刷新</button>
    </div>
    <p v-if="store.tasksError" class="error task-center-error" role="alert">{{ store.tasksError }} <button type="button" class="text-link" @click="refresh">重试</button></p>
    <p v-else-if="!store.tasksReady && !store.tasks.length" class="loading" role="status">正在读取任务…</p>

    <template v-if="store.tasksReady || store.tasks.length">
    <section class="task-center-group" aria-labelledby="active-task-heading">
      <div class="task-group-heading"><h2 id="active-task-heading">进行中的任务</h2><span v-if="active.length">{{ active.length }} 项</span></div>
      <TaskTable v-if="active.length" :tasks="active" label="进行中的任务" :selected="selected" active @open="open" />
      <div v-else class="card task-active-empty"><CheckCircle2 :size="18" /> {{ filtering ? '没有符合筛选条件的进行中任务' : '暂无进行中的任务' }}</div>
    </section>

    <section class="task-center-group" aria-labelledby="task-history-heading">
      <div class="task-group-heading"><h2 id="task-history-heading">历史记录</h2><span v-if="history.length">{{ history.length }} 项</span></div>
      <template v-if="rows.length">
        <TaskTable :tasks="rows" label="历史任务" :selected="selected" @open="open" />
        <div v-if="pageCount > 1" class="task-pagination" aria-label="历史记录分页">
          <span>第 {{ page }} / {{ pageCount }} 页</span>
          <button type="button" class="icon-btn" aria-label="上一页历史任务" :disabled="page === 1" @click="page--"><ChevronLeft :size="17" /></button>
          <button type="button" class="icon-btn" aria-label="下一页历史任务" :disabled="page === pageCount" @click="page++"><ChevronRight :size="17" /></button>
        </div>
      </template>
      <div v-else class="card task-history-empty">
        <strong>{{ filtering ? '没有符合条件的历史任务' : '暂无历史任务' }}</strong>
        <button v-if="filtering" type="button" class="button" @click="clearFilters">清除筛选</button>
        <RouterLink v-else-if="!active.length" class="button" :to="{ name: 'tools' }">打开工具 <ArrowRight :size="15" /></RouterLink>
      </div>
    </section>
    </template>
    <TaskDetails :selected="selected" @open="open" @close="open()" />
  </div>
</template>

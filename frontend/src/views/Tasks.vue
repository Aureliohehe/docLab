<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useTaskPolling } from '../taskPolling'
import { useWorkspace } from '../store'
import TaskItem from '../components/TaskItem.vue'

const store = useWorkspace()
const route = useRoute()
const error = useTaskPolling()
const filter = ref('')
const visible = computed(() => filter.value ? store.tasks.filter((task) => task.status === filter.value) : store.tasks)
const active = computed(() => visible.value.filter((task) => task.status === 'running' || task.status === 'queued'))
const history = computed(() => visible.value.filter((task) => task.status !== 'running' && task.status !== 'queued'))
watch(() => [route.query.selected, visible.value] as const, ([id]) => {
  if (typeof id === 'string') document.getElementById(`task-${id}`)?.scrollIntoView({ block: 'nearest' })
}, { flush: 'post', immediate: true })
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>任务记录</h1></div>
      <label class="task-filter"><select v-model="filter" aria-label="筛选任务状态"><option value="">所有状态</option><option value="queued">排队中</option><option value="running">处理中</option><option value="succeeded">已完成</option><option value="failed">失败</option></select></label>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div v-if="!store.tasks.length" class="empty inline-empty"><strong>暂无处理任务</strong><RouterLink class="button" to="/tools">打开文档工具</RouterLink></div>
    <div v-else-if="!visible.length" class="empty inline-empty"><strong>没有符合条件的任务</strong><button class="button" @click="filter = ''">清除筛选</button></div>
    <div v-else class="task-list">
      <template v-for="group in [{ label: '正在处理', items: active }, { label: '历史记录', items: history }]" :key="group.label">
        <section v-if="group.items.length" class="task-group" :aria-label="group.label">
          <h2>{{ group.label }} <small>{{ group.items.length }}</small></h2>
          <div class="task-rows">
            <TaskItem v-for="task in group.items" :key="task.id" :task="task" :class="{ 'is-selected': route.query.selected === task.id }" />
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

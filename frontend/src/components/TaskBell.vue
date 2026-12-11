<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Activity, ArrowRight } from 'lucide-vue-next'
import { NPopover } from 'naive-ui'
import { useWorkspace } from '../store'
import { taskActive, taskDetailLink, taskSources } from '../tasks'
import { taskTool } from '../tools'
import TaskStatus from './TaskStatus.vue'
import TaskProgress from './TaskProgress.vue'

const route = useRoute()
const store = useWorkspace()
const open = ref(false)
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLElement>()
const active = computed(() => store.tasks.filter(taskActive))

watch(() => route.fullPath, () => { open.value = false })
watch(open, async (value) => {
  if (!value) return
  await nextTick()
  panel.value?.querySelector('a')?.focus()
})
function close() {
  if (!open.value) return
  open.value = false
  trigger.value?.focus()
}
</script>

<template>
  <NPopover v-model:show="open" trigger="click" placement="bottom-end" :show-arrow="false" class="task-bell-panel">
    <template #trigger>
      <button ref="trigger" type="button" class="icon-btn task-bell" :aria-expanded="open" aria-label="任务进度" title="任务进度" @keydown.esc.stop="close">
        <Activity :size="17" /><span v-if="active.length" class="task-bell-count" aria-live="polite">{{ active.length }}</span>
      </button>
    </template>
    <section ref="panel" aria-label="正在处理的任务" @keydown.esc.stop="close">
      <header><h2>任务进度</h2><small v-if="active.length">{{ active.length }} 项任务</small></header>
      <p v-if="store.tasksError" class="error" role="alert">{{ store.tasksError }}</p>
      <p v-else-if="!store.tasksReady && !store.tasks.length" class="muted task-bell-empty" role="status">正在读取任务…</p>
      <p v-else-if="!active.length" class="muted task-bell-empty">暂无进行中的任务。</p>
      <ul v-if="active.length">
        <li v-for="task in active" :key="task.id">
          <RouterLink :to="taskDetailLink(task.id)" @click="open = false">
            <strong>{{ taskTool(task.operation).name }}</strong><TaskStatus :status="task.status" />
            <small v-if="taskSources(task, store.documents)[0]?.document">{{ taskSources(task, store.documents)[0]?.document?.name }}</small>
            <TaskProgress v-if="task.status === 'running'" :task="task" />
          </RouterLink>
        </li>
      </ul>
      <RouterLink class="text-link" :to="{ name: 'tasks' }" @click="open = false">查看全部任务 <ArrowRight :size="14" /></RouterLink>
    </section>
  </NPopover>
</template>

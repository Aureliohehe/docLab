<script setup lang="ts">
import type { ProcessingTask } from '../api'
import { taskProgressText } from '../tasks'

defineProps<{ task: ProcessingTask }>()
</script>

<template>
  <div class="task-progress-control">
    <span>{{ taskProgressText(task) }}</span>
    <progress v-if="task.status === 'running'" :value="task.progress?.completed" :max="task.progress?.total ?? 1"
      aria-label="任务处理进度" :aria-valuetext="taskProgressText(task)" />
  </div>
</template>

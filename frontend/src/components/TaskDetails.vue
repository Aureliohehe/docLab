<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, ExternalLink, FileText, RotateCw, X } from 'lucide-vue-next'
import { NDrawer, NDrawerContent } from 'naive-ui'
import { api, dateLabel, message, ocrNames, sizeLabel } from '../api'
import type { ProcessingTaskDetails } from '../api'
import { useWorkspace } from '../store'
import { formatPages } from '../toolPages'
import { taskActive, taskResultLink, taskSources, taskStatusNames } from '../tasks'
import { taskTool } from '../tools'
import TaskStatus from './TaskStatus.vue'
import TaskProgress from './TaskProgress.vue'
import ToolResults from './ToolResults.vue'
import '../toolWorkspace.css'

const props = defineProps<{ selected?: string }>()
const emit = defineEmits<{ open: [id: string]; close: [] }>()
const store = useWorkspace()
const loaded = ref<ProcessingTaskDetails>()
const loading = ref(false)
const loadError = ref('')
const actionError = ref('')
const acting = ref(false)
const refresh = ref(0)
const executionTime = new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' })

const brief = computed(() => store.tasks.find(({ id }) => id === props.selected))
const task = computed(() => {
  const data = loaded.value?.id === props.selected ? loaded.value : undefined
  if (!data) return brief.value
  const live = brief.value
  if (!live || !taskActive(data) && taskActive(live)) return data
  return { ...data, ...live, result: live.result ?? data.result,
    source_documents: live.source_documents?.length ? live.source_documents : data.source_documents }
})
const title = computed(() => task.value ? taskTool(task.value.operation).name : '任务详情')
const sources = computed(() => task.value ? taskSources(task.value, store.documents) : [])
const indexTask = computed(() => task.value?.operation === 'index' || task.value?.operation === 'ocr')
const openAssistant = computed(() => indexTask.value && sources.value[0]?.available ?
  { name: 'reader', params: { id: sources.value[0].id }, query: { assistant: 'question' } } : undefined)
const resultLink = computed(() => task.value && taskResultLink(task.value, store.documents))
const canRetry = computed(() => Boolean(task.value) && sources.value.length > 0 && sources.value.every(({ available }) => available) &&
  (task.value?.status === 'failed' || task.value?.status === 'cancelled' || indexTask.value && task.value?.status === 'succeeded'))
const details = computed(() => loaded.value?.id === props.selected ? loaded.value?.details : undefined)
const selection = computed(() => details.value?.groups.map(formatPages).filter(Boolean).join('、'))
const timeline = computed(() => {
  const item = task.value
  if (!item) return []
  const entries = [{ label: '提交任务', at: item.created_at }]
  if (item.started_at) entries.push({ label: '开始处理', at: item.started_at })
  if (item.finished_at) entries.push({ label: taskStatusNames[item.status], at: item.finished_at })
  return entries
})

watch(brief, (current, previous) => {
  if (current && previous?.id === current.id && taskActive(previous) && !taskActive(current) &&
    loaded.value?.status !== current.status) refresh.value++
})

watch([() => props.selected, refresh], async ([id], old, cleanup) => {
  if (id !== old?.[0]) {
    loaded.value = undefined
    actionError.value = ''
  }
  loadError.value = ''
  if (!id) {
    loading.value = false
    return
  }
  const controller = new AbortController()
  cleanup(() => controller.abort())
  loading.value = true
  try {
    const result = await api<ProcessingTaskDetails>('/tasks/' + encodeURIComponent(id) + '/details', { signal: controller.signal })
    if (!controller.signal.aborted) loaded.value = result
  } catch (cause) {
    if (!controller.signal.aborted) loadError.value = message(cause)
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })

async function act(action: 'cancel' | 'retry') {
  const id = task.value?.id
  if (acting.value || !id) return
  acting.value = true
  actionError.value = ''
  try {
    const result = await store.actOnTask(id, action)
    if (props.selected === id && action === 'retry') emit('open', result.id)
  } catch (cause) {
    if (props.selected === id) actionError.value = message(cause)
    void store.refreshTasks().catch(() => {})
  } finally { acting.value = false }
}
</script>

<template>
  <NDrawer :show="Boolean(selected)" placement="right" width="min(432px, 100vw)" aria-label="任务详情" @update:show="!$event && emit('close')">
    <NDrawerContent title="任务详情" closable class="task-details">
      <p v-if="loading && !task" class="loading" role="status">正在读取任务详情…</p>
      <p v-if="loadError" class="error" role="alert">{{ loadError }} <button type="button" class="text-link" @click="refresh++">重试</button></p>
      <template v-if="task">
        <header class="task-detail-title">
          <span class="task-type-icon"><component :is="taskTool(task.operation).icon" :size="21" /></span>
          <div><h2>{{ title }}</h2><time :datetime="task.created_at">{{ dateLabel(task.created_at) }}</time></div>
          <TaskStatus :status="task.status" />
        </header>
        <TaskProgress v-if="taskActive(task)" :task="task" />
        <p v-if="task.error" class="error" role="alert">{{ task.error }}</p>
        <section class="task-detail-section" aria-label="关联文档">
          <h3>关联文档</h3>
          <ul class="task-detail-sources">
            <li v-for="source in sources" :key="source.id">
              <FileText :size="17" />
              <div>
                <RouterLink v-if="source.available" :to="{ name: 'reader', params: { id: source.id } }">{{ source.document?.name }}</RouterLink>
                <strong v-else>{{ source.document?.name || '原件已删除' }}</strong>
                <p v-if="source.document">{{ source.document.pages }} 页 · {{ sizeLabel(source.document.size) }}<template v-if="!source.available"> · 原件已删除</template></p>
              </div>
              <ExternalLink v-if="source.available" :size="14" class="muted" />
            </li>
          </ul>
        </section>
        <section v-if="task.status === 'succeeded' && (task.result || indexTask) || details?.language || details?.angle || selection"
          class="task-detail-section" aria-label="处理信息">
          <h3>{{ task.status === 'succeeded' ? '处理信息' : '执行参数' }}</h3>
          <dl class="task-detail-values">
            <div v-if="task.result?.papers != null"><dt>入选论文</dt><dd>{{ task.result.papers }} 篇</dd></div>
            <div v-if="task.result?.imported != null"><dt>已关联 PDF</dt><dd>{{ task.result.imported }} 篇</dd></div>
            <div v-if="task.operation === 'merge'"><dt>合并文件</dt><dd>{{ sources.length }} 份</dd></div>
            <div v-if="task.result?.processed_pages != null"><dt>处理页数</dt><dd>{{ task.result.processed_pages }} 页</dd></div>
            <div v-if="task.result?.index_chunks != null"><dt>索引片段</dt><dd>{{ task.result.index_chunks }} 个</dd></div>
            <div v-if="task.result?.ocr_pages != null"><dt>OCR 处理页</dt><dd>{{ task.result.ocr_pages }} 页</dd></div>
            <div v-if="task.result?.text_pages != null"><dt>含文本页数</dt><dd>{{ task.result.text_pages }} 页</dd></div>
            <div v-if="task.result?.output_pages?.length"><dt>输出页数</dt><dd>{{ task.result.output_pages.reduce((sum, page) => sum + page, 0) }} 页</dd></div>
            <div v-if="details?.language"><dt>识别语言</dt><dd>{{ ocrNames[details.language] || details.language }}</dd></div>
            <div v-if="details?.angle"><dt>顺时针旋转</dt><dd>{{ details.angle }}°</dd></div>
            <div v-if="selection"><dt>页码范围</dt><dd>{{ selection }}</dd></div>
          </dl>
          <p v-if="task.status === 'succeeded' && indexTask && task.result?.index_chunks == null" class="muted">此条历史索引未保留片段统计。</p>
          <ul v-if="task.operation === 'split' && task.artifacts.length > 1 && task.result?.output_pages" class="task-split-pages">
            <li v-for="(file, index) in task.artifacts" :key="file.id"><span>{{ file.name }}</span><span>{{ task.result.output_pages[index] }} 页</span></li>
          </ul>
        </section>
        <ToolResults v-if="task.artifacts.length" :files="task.artifacts" embedded />
        <section class="task-detail-section" aria-label="执行记录">
          <h3>执行记录</h3>
          <ol class="task-timeline">
            <li v-for="entry in timeline" :key="entry.label"><span>{{ entry.label }}</span><time :datetime="entry.at">{{ executionTime.format(new Date(entry.at)) }}</time></li>
          </ol>
          <button v-if="details?.retry_of" class="text-link" type="button" @click="emit('open', details.retry_of)">查看原任务</button>
        </section>
        <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
      </template>
      <template v-if="task" #footer>
        <div class="task-detail-actions">
          <RouterLink v-if="openAssistant" class="button" :to="openAssistant">打开研究助手 <ArrowUpRight :size="14" /></RouterLink>
          <RouterLink v-else-if="resultLink" class="button" :to="resultLink">{{ task.operation === 'research' ? '打开调研' : '在工具中打开' }} <ArrowUpRight :size="14" /></RouterLink>
          <button v-if="task.status === 'queued' || task.operation === 'research' && task.status === 'running'" type="button" class="button" :disabled="acting" @click="act('cancel')"><X :size="15" /> 取消任务</button>
          <button v-if="canRetry" type="button" class="button" :disabled="acting" @click="act('retry')">
            <RotateCw :size="15" /> {{ task.status === 'succeeded' ? task.operation === 'ocr' ? '重新识别' : '重建索引' : '重新执行' }}
          </button>
        </div>
      </template>
    </NDrawerContent>
  </NDrawer>
</template>

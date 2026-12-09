<script setup lang="ts">
import { computed, inject, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown, ArrowRight, ArrowUp, Download, GripVertical, Plus, X } from 'lucide-vue-next'
import { api, artifactUrl, json, message, sizeLabel } from '../api'
import type { Operation, ProcessingTask, WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { conversions, operations, pageOperations, tools } from '../tools'
import TaskStatus from '../components/TaskStatus.vue'
import DocumentCover from '../components/DocumentCover.vue'
import { useTaskPolling } from '../taskPolling'

const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const upload = inject<() => void>('open-upload')!
const operation = computed<Operation>(() => operations.includes(route.query.op as Operation) ? route.query.op as Operation : 'merge')
const documents = ref<string[]>([])
const picker = ref('')
const ranges = ref('')
const angle = ref(90)
const current = ref<string>()
const error = ref('')
const busy = ref(false)
const pngAvailable = ref<boolean | null>(null)
const dragIndex = ref<number>()
const optionalRange = computed(() => ['rotate', 'text', 'markdown'].includes(operation.value))
const rangeHint = computed(() => {
  if (operation.value === 'png') return 'PNG 每次导出一页，例如 2。'
  if (operation.value === 'split') return '每个逗号分隔的范围生成一份 PDF。'
  if (operation.value === 'text' || operation.value === 'markdown') return '留空导出全部页面。多个范围用英文逗号分隔。'
  return '页码从 1 开始，多个范围用英文逗号分隔。'
})
onMounted(() => {
  void api<WorkspaceSettings>('/settings').then((value) => { pngAvailable.value = value.png }).catch(() => {})
})
const selected = computed(() => documents.value.flatMap((id) => store.documents.find((doc) => doc.id === id) || []))
const task = computed(() => store.tasks.find((item) => item.id === current.value))
const pollError = useTaskPolling(() => Boolean(task.value && ['queued', 'running'].includes(task.value.status)))

watch([operation, () => route.query.document], reset, { immediate: true })

function reset() {
  const value = route.query.document
  const ids = Array.isArray(value) ? value : [value]
  documents.value = [...new Set(ids)].filter((id): id is string => !!id && store.documents.some((doc) => doc.id === id))
    .slice(0, operation.value === 'merge' ? 10 : 1)
  ranges.value = ''
  picker.value = ''
  current.value = undefined
  error.value = ''
}

function add() {
  if (!picker.value) return
  documents.value = operation.value === 'merge' ? [...documents.value, picker.value] : [picker.value]
  picker.value = ''
}

function move(index: number, delta: number) {
  const next = index + delta
  if (next < 0 || next >= documents.value.length) return
  const [id] = documents.value.splice(index, 1)
  documents.value.splice(next, 0, id)
}

function startDrag(event: DragEvent, index: number) {
  if (!event.dataTransfer || operation.value !== 'merge') return
  event.dataTransfer.setData('text/plain', 'DocLab PDF')
  event.dataTransfer.effectAllowed = 'move'
  dragIndex.value = index
}

async function run() {
  const activeOperation = operation.value
  busy.value = true
  error.value = ''
  try {
    const result = await api<ProcessingTask>('/tasks', json('POST', {
      operation: activeOperation, documents: selected.value.map((doc) => doc.id), ranges: ranges.value, angle: angle.value,
    }))
    store.tasks.unshift(result)
    if (operation.value === activeOperation) current.value = result.id
  } catch (cause) {
    if (operation.value === activeOperation) error.value = message(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page">
    <div class="page-head"><div><h1>文档工具</h1></div><RouterLink class="button" to="/tasks">任务记录 <ArrowRight :size="16" /></RouterLink></div>
    <div class="tool-commands"><section v-for="group in [{ name: '页面管理', items: pageOperations }, { name: '格式转换', items: conversions }]" :key="group.name" class="tool-group">
      <h2>{{ group.name }}</h2>
      <div class="tool-switch">
        <button v-for="op in group.items" :key="op" class="quiet-control" :class="{ 'selected-tool': operation === op }"
          :aria-pressed="operation === op" @click="router.replace({ query: { ...route.query, op } })">
          <component :is="tools[op].icon" :size="16" /> {{ tools[op].name }}
        </button>
      </div>
    </section></div>
    <div class="tool-work">
      <form class="tool-form" @submit.prevent="run">
        <h2>{{ tools[operation].name }}</h2>
        <p class="muted">{{ operation === 'merge' ? '选择 2 至 10 份 PDF，可调整合并顺序。' : '从文档库选择一份 PDF。' }}</p>
        <div class="pick-file">
          <label class="sr-only" for="tool-source">源文件</label>
          <select id="tool-source" v-model="picker" :disabled="!store.documents.length">
            <option value="">{{ store.documents.length ? '从文档库选择' : '文档库中暂无 PDF' }}</option>
            <option v-for="doc in store.documents.filter((item) => !documents.includes(item.id))" :key="doc.id" :value="doc.id">{{ doc.name }}</option>
          </select>
          <button type="button" class="button" :disabled="!picker || documents.length >= 10" @click="add"><Plus :size="17" /> 添加</button>
        </div>
        <button v-if="!store.documents.length" type="button" class="button" @click="upload()">先上传 PDF</button>
        <ol v-if="selected.length" class="picked-list">
          <li v-for="(doc, index) in selected" :key="doc.id" :class="{ 'drag-source': dragIndex === index }"
            :draggable="operation === 'merge'" @dragstart="startDrag($event, index)" @dragend="dragIndex = undefined"
            @dragover="dragIndex !== undefined && $event.preventDefault()"
            @drop.prevent="dragIndex !== undefined && move(dragIndex, index - dragIndex); dragIndex = undefined">
            <GripVertical v-if="operation === 'merge'" :size="16" aria-hidden="true" />
            <RouterLink class="library-cover" :to="{ name: 'reader', params: { id: doc.id } }" :aria-label="'预览 ' + doc.name" :draggable="false"><DocumentCover :id="doc.id" /></RouterLink>
            <span>{{ doc.name }} <small>{{ doc.pages }} 页</small></span>
            <template v-if="operation === 'merge'">
              <button type="button" class="icon-btn" :disabled="index === 0" :aria-label="'上移 ' + doc.name" @click="move(index, -1)"><ArrowUp :size="16" /></button>
              <button type="button" class="icon-btn" :disabled="index === selected.length - 1" :aria-label="'下移 ' + doc.name" @click="move(index, 1)"><ArrowDown :size="16" /></button>
            </template>
            <button type="button" class="icon-btn" :aria-label="'移除 ' + doc.name" @click="documents.splice(index, 1)"><X :size="17" /></button>
          </li>
        </ol>
        <label v-if="operation !== 'merge'" class="field">页码范围
          <input v-model="ranges" maxlength="256" :required="!optionalRange" :placeholder="operation === 'png' ? '例如 2' : optionalRange ? '留空使用全部页面' : '例如 1-3,5'" />
          <small class="muted">{{ rangeHint }}</small>
        </label>
        <label v-if="operation === 'rotate'" class="field">顺时针旋转<select v-model.number="angle" aria-label="顺时针旋转"><option :value="90">90°</option><option :value="180">180°</option><option :value="270">270°</option></select></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="operation === 'png' && pngAvailable === false" class="muted">服务器需要安装 Poppler 才能导出 PNG。</p>
        <button class="button primary" :disabled="busy || operation === 'png' && pngAvailable === false || selected.length < (operation === 'merge' ? 2 : 1)">{{ busy ? '正在提交…' : '开始处理' }} <ArrowRight :size="16" /></button>
      </form>
      <section v-if="task || pollError" class="tool-form tool-results" aria-live="polite">
        <div class="section-head"><h2>处理结果</h2><TaskStatus v-if="task" :status="task.status" /></div>
        <p v-if="task?.error" class="error" role="alert">{{ task.error }}</p>
        <p v-else-if="task && !task.artifacts.length" class="muted">正在等待任务完成…</p>
        <p v-if="pollError" class="error">{{ pollError }}</p>
        <a v-for="file in task?.artifacts" :key="file.id" class="download-row" download :href="artifactUrl(file.id)">
          <Download :size="18" /><strong>{{ file.name }}</strong><span class="muted">{{ sizeLabel(file.size) }}</span>
        </a>
      </section>
    </div>
  </div>
</template>

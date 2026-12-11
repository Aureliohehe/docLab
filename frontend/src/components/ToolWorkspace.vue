<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ArrowUpRight, ChevronLeft, ChevronRight, FileUp, GripVertical, History, LibraryBig, Plus, X } from 'lucide-vue-next'
import { NModal } from 'naive-ui'
import { api, json, message, sizeLabel, uploadDocument } from '../api'
import type { DocumentRecord, Operation, ProcessingTask, WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { operations, outputFormats, tools } from '../tools'
import { formatPages, MAX_FILE_BYTES, MAX_TASK_BYTES, MAX_TOOL_FILES, MAX_TOOL_PAGES, range, readGroups } from '../toolPages'
import { useTaskPolling } from '../taskPolling'
import DocumentCover from './DocumentCover.vue'
import TaskStatus from './TaskStatus.vue'
import TaskProgress from './TaskProgress.vue'
import BrandArt from './BrandArt.vue'
import ToolLibraryPicker from './ToolLibraryPicker.vue'
import ToolPageEditor from './ToolPageEditor.vue'
import ToolResults from './ToolResults.vue'

const props = defineProps<{ operation: Operation }>()
const route = useRoute()
const store = useWorkspace()
const merge = computed(() => props.operation === 'merge')
const tool = computed(() => tools[props.operation])
const limit = computed(() => merge.value ? MAX_TOOL_FILES : 1)
const preselected = Array.isArray(route.query.document) ? route.query.document : [route.query.document]
const documents = ref([...new Set(preselected)].filter((id): id is string => typeof id === 'string' &&
  store.documents.some((doc) => doc.id === id)).slice(0, limit.value))
const selected = computed(() => documents.value.flatMap((id) => store.documents.find((doc) => doc.id === id) ?? []))
const doc = computed(() => selected.value[0])
const sourcePages = computed(() => selected.value.reduce((total, item) => total + item.pages, 0))
const sourceBytes = computed(() => selected.value.reduce((total, item) => total + item.size, 0))
const ranges = ref('')
const pickedPages = ref<number[]>()
const angle = ref(90)
const outputName = ref('merge.pdf')
const filePicker = ref<HTMLInputElement>()
const libraryOpen = ref(false)
const draggingFiles = ref(false)
const dragId = ref<string>()
const dragTarget = ref<number>()
const uploadStep = ref('')
const uploadError = ref('')
const taskError = ref('')
const current = ref<ProcessingTask>()
const submitting = ref(false)
const restoring = ref(false)
const showResults = ref(false)
const importing = ref(false)
const nextDocument = ref<DocumentRecord>()
const previewDocument = ref<DocumentRecord>()
const previewPage = ref(1)
const pngAvailable = ref<boolean>()
const capabilityError = ref('')
const active = computed(() => current.value?.status === 'queued' || current.value?.status === 'running')
const locked = computed(() => Boolean(submitting.value || restoring.value || active.value || uploadStep.value || importing.value))
const addDisabled = computed(() => locked.value || merge.value && documents.value.length >= limit.value)
const optionalRanges = computed(() => ['rotate', 'text', 'markdown'].includes(props.operation))
const rangeHint = computed(() => {
  if (props.operation === 'split') return '每个逗号分隔的范围生成一份 PDF。'
  if (props.operation === 'png') return '点击缩略图或输入页码，每次导出一页。'
  if (props.operation === 'rotate') return pickedPages.value ? '点击缩略图调整选页，或直接输入范围。' : '留空旋转全部页面。'
  if (props.operation === 'extract') return '输入顺序即为输出顺序，例如 3,1-2。'
  return '留空转换全部页面。'
})
const preview = computed<{ groups: number[][]; error?: string }>(() => {
  if (merge.value || !doc.value) return { groups: [] }
  if (pickedPages.value) return { groups: pickedPages.value.length ? [pickedPages.value] : [] }
  if (!ranges.value.trim()) return { groups: optionalRanges.value ? [range(1, doc.value.pages)] : [] }
  try {
    const groups = readGroups(ranges.value, doc.value.pages)
    return props.operation === 'png' && (groups.length !== 1 || groups[0].length !== 1)
      ? { groups: [], error: 'PNG 导出每次请选择一页。' }
      : { groups }
  } catch (cause) { return { groups: [], error: message(cause) } }
})
const summaryPages = computed(() => new Set(preview.value.groups.flat()).size)
const pageCount = computed(() => preview.value.groups.flat().length)
const resultCount = computed(() => props.operation === 'split' ? preview.value.groups.length : 1)
const reason = computed(() => {
  if (props.operation === 'png' && pngAvailable.value !== true) {
    return capabilityError.value || (pngAvailable.value === false ? '当前服务器未启用 PNG 导出，需要安装 Poppler。' : '正在检查 PNG 导出能力…')
  }
  if (merge.value && selected.value.length < 2) return '至少添加 2 份不同的 PDF 后才能合并。'
  if (!selected.value.length) return '添加一份 PDF 后即可配置页面。'
  if (sourcePages.value > MAX_TOOL_PAGES || sourceBytes.value > MAX_TASK_BYTES) return '单次任务最多 500 页、80 MB，请移除部分文件。'
  const name = outputName.value.trim()
  if (merge.value && (!/^[^/\\\u0000-\u001F\u007F]+\.pdf$/i.test(name) || !name.slice(0, -4).replace(/[. ]/g, ''))) {
    return '请输入以 .pdf 结尾的文件名。'
  }
  if (preview.value.error) return preview.value.error
  if (!merge.value && !preview.value.groups.length) {
    if (props.operation === 'split') return '请设置至少一个输出范围或添加分割点。'
    return props.operation === 'png' ? '请输入要导出的页码。' : '请选择至少一页。'
  }
  return ''
})
let closed = false

function clearPageSettings() {
  ranges.value = ''
  pickedPages.value = undefined
}

function addDocuments(ids: string[]) {
  if (merge.value) {
    documents.value = [...new Set([...documents.value, ...ids])].slice(0, limit.value)
  } else if (ids[0] && ids[0] !== documents.value[0]) {
    documents.value = [ids[0]]
    clearPageSettings()
  }
  libraryOpen.value = false
}

function removeDocument(id: string) {
  documents.value = documents.value.filter((item) => item !== id)
  if (!merge.value) clearPageSettings()
}

function openSourcePreview(document: DocumentRecord) {
  previewPage.value = 1
  previewDocument.value = document
}

function move(id: string, index: number) {
  const from = documents.value.indexOf(id)
  if (from === -1 || index < 0 || index >= documents.value.length || from === index) return
  documents.value.splice(from, 1)
  documents.value.splice(index, 0, id)
}

function startDrag(event: DragEvent, id: string) {
  if (!event.dataTransfer || !merge.value || locked.value) return
  event.dataTransfer.setData('text/plain', 'Noema PDF')
  event.dataTransfer.effectAllowed = 'move'
  dragId.value = id
}

function dragOverOrder(event: DragEvent, index: number) {
  if (!dragId.value) return
  event.preventDefault()
  dragTarget.value = index
}

function clearOrderDrag() {
  dragId.value = undefined
  dragTarget.value = undefined
}

function dropOrder(event: DragEvent, index: number) {
  if (!dragId.value) return
  event.preventDefault()
  move(dragId.value, index)
  clearOrderDrag()
}

async function importFiles(files: FileList | null | undefined) {
  if (addDisabled.value || !files?.length) return
  const slots = merge.value ? limit.value - documents.value.length : 1
  const chosen = Array.from(files).slice(0, slots)
  const problems: string[] = []
  if (files.length > slots) problems.push(merge.value ? '一次最多添加 10 份 PDF，已处理可用名额内的文件。' : '此工具仅使用第一份 PDF。')
  uploadError.value = ''
  for (const [index, file] of chosen.entries()) {
    if (closed) break
    if (!/\.pdf$/i.test(file.name) || file.size > MAX_FILE_BYTES) {
      problems.push(file.name + '：请选择不超过 40 MB 的 PDF。')
      continue
    }
    const label = (index + 1) + ' / ' + chosen.length + ' · ' + file.name
    uploadStep.value = '正在上传 ' + label
    try {
      const document = await uploadDocument(file, (percent) => {
        uploadStep.value = (percent === 100 ? '正在校验 ' : '正在上传 ' + percent + '% · ') + label
      })
      store.rememberDocument(document)
      if (!closed) addDocuments([document.id])
    } catch (cause) { problems.push(file.name + '：' + message(cause)) }
  }
  uploadStep.value = ''
  uploadError.value = problems.join('\n')
  if (filePicker.value) filePicker.value.value = ''
}

function dropFiles(event: DragEvent) {
  draggingFiles.value = false
  void importFiles(event.dataTransfer?.files)
}

function dragLeaveFiles(event: DragEvent) {
  const target = event.currentTarget as HTMLElement
  if (!(event.relatedTarget instanceof Node) || !target.contains(event.relatedTarget)) draggingFiles.value = false
}

function dragOverFiles(event: DragEvent) {
  if (addDisabled.value || !event.dataTransfer?.types.includes('Files')) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
  draggingFiles.value = true
}

function setPages(pages: number[]) {
  pickedPages.value = pages
  ranges.value = formatPages(pages)
}

function setRanges(value: string) {
  pickedPages.value = undefined
  ranges.value = value
}

async function loadPngCapability() {
  capabilityError.value = ''
  try { pngAvailable.value = (await api<WorkspaceSettings>('/settings')).png }
  catch (cause) { capabilityError.value = message(cause) }
}

function rememberTask(task: ProcessingTask) {
  store.rememberTask(task)
  if (!closed) current.value = task
}

async function refreshTask() {
  const id = current.value?.id
  if (id) rememberTask(await api<ProcessingTask>('/tasks/' + id))
}

const pollError = useTaskPolling(() => active.value, refreshTask)
watch(() => current.value?.status, (status) => { if (status === 'succeeded') showResults.value = true }, { immediate: true })

onMounted(async () => {
  if (props.operation === 'png') void loadPngCapability()
  if (typeof route.query.task !== 'string') return
  restoring.value = true
  try {
    const job = await api<ProcessingTask>('/tasks/' + route.query.task)
    if (job.operation === props.operation) rememberTask(job)
    else taskError.value = '这条任务与当前工具不匹配。'
  } catch (cause) { taskError.value = message(cause) }
  finally { restoring.value = false }
})
onUnmounted(() => { closed = true })

async function run() {
  if (reason.value || locked.value) return
  submitting.value = true
  taskError.value = ''
  showResults.value = false
  current.value = undefined
  try {
    rememberTask(await api<ProcessingTask>('/tasks', json('POST', {
      operation: props.operation,
      documents: selected.value.map((item) => item.id),
      ranges: merge.value || pickedPages.value ? '' : ranges.value.trim().replace(/，/g, ','),
      page_numbers: pickedPages.value,
      angle: angle.value,
      output_name: merge.value ? outputName.value.trim() : undefined,
    })))
  } catch (cause) { taskError.value = message(cause) }
  finally { submitting.value = false }
}

async function continueWith(file: ProcessingTask['artifacts'][number]) {
  if (importing.value) return
  importing.value = true
  taskError.value = ''
  try {
    const document = await api<DocumentRecord>('/artifacts/' + file.id + '/document', { method: 'POST' })
    store.rememberDocument(document)
    if (!closed) nextDocument.value = document
  } catch (cause) { taskError.value = message(cause) }
  finally { importing.value = false }
}
</script>

<template>
  <div class="page document-studio tool-workspace" :data-operation="operation">
    <nav class="tool-breadcrumb" aria-label="工具位置">
      <RouterLink :to="{ name: 'tools', query: { document: doc?.id } }"><ArrowLeft :size="15" /> 工具中心</RouterLink><ChevronRight :size="13" /><span aria-current="page">{{ tool.name }}</span>
    </nav>
    <div class="page-head tool-page-head">
      <div class="tool-workspace-title"><span class="tool-symbol"><component :is="tool.icon" :size="24" /></span><div><h1>{{ tool.name }}</h1><p>{{ tool.description }}</p></div></div>
      <RouterLink class="button" :to="{ name: 'tasks' }"><History :size="16" /> 活动</RouterLink>
    </div>

    <form class="tool-workspace-layout" @submit.prevent="run">
      <div class="tool-workspace-main">
        <ToolResults v-if="showResults && current?.status === 'succeeded'" :key="current.id"
          :files="current.artifacts" :importing="importing" @continue="continueWith" />
        <section v-else class="tool-input-panel" aria-labelledby="tool-input-heading">
          <div class="tool-editor-heading tool-source-heading">
            <div><h2 id="tool-input-heading">{{ merge ? '源文件与顺序' : '源文档' }}</h2>
              <p>{{ merge ? '从上到下合并，拖拽文件或使用箭头调整顺序。' : selected.length ? '可拖入另一份 PDF 替换当前源文件。' : '从本地或资料库添加一份 PDF。' }}</p></div>
            <div v-if="selected.length" class="tool-source-actions">
              <button class="button" type="button" :disabled="addDisabled" @click="libraryOpen = true"><Plus :size="15" /> {{ merge ? '添加文件' : '从资料库更换' }}</button>
              <button v-if="!merge" class="button" type="button" :disabled="addDisabled" @click="filePicker?.click()"><FileUp :size="15" /> 选择本地 PDF</button>
            </div>
          </div>
          <TransitionGroup v-if="selected.length" tag="ol" name="tool-order" class="tool-source-list picked-list"
            :class="{ 'tool-drop-over': !merge && draggingFiles }"
            @dragover="!merge && dragOverFiles($event)" @dragleave="!merge && dragLeaveFiles($event)"
            @drop.prevent="!merge && dropFiles($event)">
            <li v-for="(item, index) in selected" :key="item.id" :class="{ 'tool-drag-source': dragId === item.id, 'tool-drop-target': dragId !== item.id && dragTarget === index }"
              :draggable="merge && !locked" @dragstart="startDrag($event, item.id)" @dragend="clearOrderDrag"
              @dragover="dragOverOrder($event, index)" @drop="dropOrder($event, index)">
              <span v-if="merge" class="tool-order-position" aria-hidden="true"><GripVertical :size="15" class="tool-grip" />{{ index + 1 }}</span>
              <button type="button" class="tool-file-cover" :aria-label="'预览 ' + item.name" @click="openSourcePreview(item)"><DocumentCover :id="item.id" /></button>
              <div class="tool-file-identity"><strong :title="item.name">{{ item.name }}</strong>
                <small>{{ merge ? '顺序 ' + (index + 1) + ' · ' : '' }}{{ item.pages }} 页 · {{ sizeLabel(item.size) }}</small></div>
              <div class="tool-file-controls">
                <template v-if="merge">
                  <button class="icon-btn" type="button" :disabled="locked || index === 0" :aria-label="'上移 ' + item.name" @click="move(item.id, index - 1)"><ArrowUp :size="16" /></button>
                  <button class="icon-btn" type="button" :disabled="locked || index === selected.length - 1" :aria-label="'下移 ' + item.name" @click="move(item.id, index + 1)"><ArrowDown :size="16" /></button>
                </template>
                <button class="icon-btn" type="button" :disabled="locked" :aria-label="'移除 ' + item.name" @click="removeDocument(item.id)"><X :size="16" /></button>
              </div>
            </li>
          </TransitionGroup>
          <div v-if="merge || !selected.length" class="tool-drop" :class="{ 'tool-drop-over': draggingFiles, 'tool-drop-compact': selected.length }"
            @dragover="dragOverFiles" @dragleave="dragLeaveFiles" @drop.prevent="dropFiles">
            <span class="tool-upload-icon">
              <BrandArt v-if="!selected.length" :kind="merge ? 'merge' : 'index'"><FileUp :size="22" /></BrandArt>
              <FileUp v-else :size="20" />
            </span>
            <div><strong>{{ selected.length ? '拖入 PDF 或从本地选择' : '拖入需要处理的 PDF' }}</strong>
              <p>{{ uploadStep || (merge ? '支持批量导入，单份 PDF 最大 40 MB。' : '单份 PDF 最大 40 MB、500 页。') }}</p></div>
            <div class="tool-drop-actions">
              <button class="button" type="button" :disabled="addDisabled" @click="filePicker?.click()">选择本地 PDF</button>
              <button v-if="!selected.length" class="button" type="button" :disabled="addDisabled" @click="libraryOpen = true"><LibraryBig :size="15" /> 从资料库添加</button>
            </div>
          </div>
          <input ref="filePicker" class="sr-only" type="file" accept="application/pdf,.pdf" :multiple="merge"
            tabindex="-1" aria-label="导入本地 PDF" data-testid="tool-pdf-import" @change="importFiles(($event.target as HTMLInputElement).files)" />
          <p v-if="uploadStep" :class="!merge && selected.length ? 'muted tool-preview-loading' : 'sr-only'" role="status">{{ uploadStep }}</p>
          <p v-if="uploadError" class="error tool-upload-error" role="alert">{{ uploadError }}</p>
          <ToolPageEditor v-if="!merge && doc" :key="doc.id" :doc="doc" :operation="operation" :groups="preview.groups"
            :angle="angle" :disabled="locked" @pages="setPages" @ranges="setRanges" />
        </section>
      </div>

      <aside class="tool-run-panel" aria-labelledby="tool-run-heading">
        <h2 id="tool-run-heading">{{ showResults ? '任务状态' : '输出设置' }}</h2>
        <template v-if="!showResults">
          <label v-if="merge" class="field">输出文件名
            <input v-model="outputName" maxlength="180" :disabled="locked" spellcheck="false" />
          </label>
          <label v-else class="field">页码范围
            <input :value="ranges" maxlength="256" :disabled="locked || !doc" :aria-invalid="Boolean(preview.error)"
              aria-describedby="tool-range-hint" :placeholder="pickedPages?.length === 0 ? '点击缩略图选页' : optionalRanges ? '留空使用全部页面' : operation === 'png' ? '例如 2' : '例如 1-3,5'"
              @input="setRanges(($event.target as HTMLInputElement).value)" />
            <small id="tool-range-hint">{{ rangeHint }}</small>
          </label>
          <fieldset v-if="operation === 'rotate'" class="tool-angle-field">
            <legend>顺时针旋转</legend>
            <div class="tool-angle-options">
              <label v-for="value in [90, 180, 270]" :key="value">
                <input v-model="angle" type="radio" name="tool-angle" :value="value" :disabled="locked" /><span>{{ value }}°</span>
              </label>
            </div>
          </fieldset>
          <dl class="tool-facts">
            <div v-if="merge"><dt>源文件</dt><dd>{{ selected.length }} 份</dd></div>
            <div><dt>{{ merge || operation === 'rotate' ? '输出页数' : '所选页数' }}</dt><dd>{{ merge || operation === 'rotate' ? sourcePages : pageCount }} 页</dd></div>
            <div v-if="operation === 'rotate'"><dt>旋转页数</dt><dd>{{ summaryPages }} 页</dd></div>
            <div v-if="merge"><dt>源文件总大小</dt><dd>{{ sourceBytes ? sizeLabel(sourceBytes) : '—' }}</dd></div>
            <div><dt>输出格式</dt><dd>{{ outputFormats[operation] }}</dd></div>
            <div><dt>输出文件</dt><dd>{{ selected.length && !reason ? resultCount + ' 个' : '—' }}</dd></div>
          </dl>
          <ol v-if="operation === 'split' && preview.groups.length" class="tool-split-summary" aria-label="拆分输出预览">
            <li v-for="(group, index) in preview.groups" :key="index"><span>第 {{ index + 1 }} 份</span><strong>第 {{ formatPages(group) }} 页</strong></li>
          </ol>
        </template>

        <div v-if="current" class="tool-task-status" role="status">
          <TaskStatus :status="current.status" />
          <p v-if="current.status === 'queued'">任务已提交，正在等待处理。</p>
          <TaskProgress v-else-if="current.status === 'running'" :task="current" />
          <p v-else-if="current.status === 'succeeded'">已生成 {{ current.artifacts.length }} 个产物。</p>
          <p v-else>可调整参数后重试。</p>
        </div>
        <p v-if="current?.error || taskError" class="error" role="alert">{{ taskError || current?.error }}</p>
        <p v-if="pollError" class="error" role="alert">{{ pollError }} 正在重试读取任务状态。</p>
        <p v-if="restoring" class="muted" role="status">正在读取任务…</p>
        <template v-if="!showResults">
          <p v-if="reason" id="tool-run-hint" class="tool-run-hint">{{ reason }}
            <button v-if="capabilityError" type="button" class="text-link" @click="loadPngCapability">重试</button>
          </p>
          <button class="button primary tool-run" type="submit" :disabled="locked || Boolean(reason)" :aria-describedby="reason ? 'tool-run-hint' : undefined">
            {{ submitting ? '正在提交…' : active ? '等待处理完成' : current?.status === 'failed' ? '重试处理' : '开始处理' }} <ArrowRight :size="17" />
          </button>
        </template>
        <template v-else>
          <button v-if="selected.length" type="button" class="button tool-run" @click="showResults = false">修改源文件或参数</button>
          <RouterLink v-else class="button tool-run" :to="{ name: 'tools' }">返回工具中心</RouterLink>
        </template>
        <button v-if="!showResults && current?.status === 'succeeded'" type="button" class="text-link" @click="showResults = true">查看上次结果</button>
        <RouterLink v-if="current" class="text-link tool-task-link" :to="{ name: 'tasks', query: { selected: current.id } }">在活动中查看 <ArrowUpRight :size="14" /></RouterLink>
      </aside>
    </form>
    <ToolLibraryPicker v-if="libraryOpen" :multiple="merge" :exclude="merge ? documents : []"
      :limit="merge ? limit - documents.length : 1" @close="libraryOpen = false" @add="addDocuments" />
    <NModal :show="Boolean(previewDocument)" @update:show="!$event && (previewDocument = undefined)">
      <div v-if="previewDocument" class="modal card tool-next-dialog tool-source-dialog" role="dialog" aria-modal="true" aria-labelledby="tool-preview-title">
        <div class="section-head"><h2 id="tool-preview-title">{{ previewDocument.name }}</h2>
          <button type="button" class="icon-btn" aria-label="关闭源文件预览" @click="previewDocument = undefined"><X :size="19" /></button>
        </div>
        <ToolPageEditor :doc="previewDocument" operation="text" :groups="[[previewPage]]" :angle="0" :disabled="false" :browse="false" />
        <div class="tool-preview-paging">
          <button class="icon-btn" type="button" :disabled="previewPage <= 1" aria-label="预览上一页" @click="previewPage--"><ChevronLeft :size="18" /></button>
          <button class="icon-btn" type="button" :disabled="previewPage >= previewDocument.pages" aria-label="预览下一页" @click="previewPage++"><ChevronRight :size="18" /></button>
          <RouterLink class="text-link" :to="{ name: 'reader', params: { id: previewDocument.id }, query: { page: previewPage } }"
            target="_blank" rel="noopener">在阅读器打开 <ArrowUpRight :size="14" /></RouterLink>
        </div>
      </div>
    </NModal>
    <NModal :show="Boolean(nextDocument)" @update:show="!$event && (nextDocument = undefined)">
      <div class="modal card tool-next-dialog" role="dialog" aria-modal="true" aria-labelledby="tool-next-title">
        <div class="section-head"><h2 id="tool-next-title">选择下一项工具</h2>
          <button type="button" class="icon-btn" aria-label="关闭工具选择" @click="nextDocument = undefined"><X :size="19" /></button></div>
        <p class="muted">「{{ nextDocument?.name }}」已添加到资料库。</p>
        <div class="tool-next-actions">
          <RouterLink v-for="item in operations" :key="item" class="button" :to="{ name: 'tools', query: { op: item, document: nextDocument?.id } }">
            <component :is="tools[item].icon" :size="15" /> {{ tools[item].name }}
          </RouterLink>
        </div>
        <RouterLink v-if="nextDocument" class="text-link" :to="{ name: 'reader', params: { id: nextDocument.id } }">在阅读空间打开 <ArrowUpRight :size="14" /></RouterLink>
      </div>
    </NModal>
  </div>
</template>

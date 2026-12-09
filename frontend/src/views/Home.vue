<script setup lang="ts">
import { computed, inject, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, ArrowUpRight, BookOpen, Database, Download, Ellipsis, FileUp, Languages, MessageSquare, NotebookPen, ScanText, Sparkles, Star, Text } from 'lucide-vue-next'
import { NModal, useMessage } from 'naive-ui'
import { api, dateLabel, fileUrl, message } from '../api'
import type { DocumentRecord, IndexStatus, WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { pageOperations, tools } from '../tools'
import { readingPosition } from '../reading'
import { useTaskPolling } from '../taskPolling'
import DocumentCover from '../components/DocumentCover.vue'
import TaskItem from '../components/TaskItem.vue'

const store = useWorkspace()
const router = useRouter()
const notify = useMessage()
const upload = inject<(file?: File) => void>('open-upload')!
const dragging = ref(false)
const model = ref<{ available: boolean }>()
const settings = ref<WorkspaceSettings>()
const chooseDocument = ref(false)
const selectedDocument = ref('')
const mode = ref<'question' | 'index' | 'ocr'>('question')
const pendingFavorites = ref(new Set<string>())
const indexes = ref<Record<string, IndexStatus | undefined>>({})
const questionLabel = computed(() => model.value?.available ? '向文档提问' : '查找原文')
const pickerLabel = computed(() => mode.value === 'question' ? questionLabel.value : mode.value === 'ocr' ? 'OCR 识别' : '文档索引')
const ocrDocuments = computed(() => {
  const current = settings.value
  return current?.ocr_language ? store.documents.filter((doc) => doc.pages <= current.ocr_max_pages) : []
})
const pickerDocuments = computed(() => mode.value === 'ocr' ? ocrDocuments.value : store.documents)
const recent = computed(() => store.documents.map((doc) => {
  const { opened, page } = readingPosition(doc.id)
  return { ...doc, opened, page: page && page <= doc.pages ? page : null, date: opened ? new Date(opened).toISOString() : doc.created_at }
}).sort((a, b) => b.opened - a.opened || Number(Boolean(b.page)) - Number(Boolean(a.page))).slice(0, 4))
const active = computed(() => store.tasks.some((task) => task.status === 'queued' || task.status === 'running'))
const taskOrder = { running: 0, queued: 0, failed: 1, succeeded: 1 }
const tasks = computed(() => [...store.tasks].sort((a, b) => taskOrder[a.status] - taskOrder[b.status]).slice(0, 4))
const pollingError = useTaskPolling(() => active.value)
const indexTasks = computed(() => recent.value.map(({ id }) => {
  const task = store.tasks.find((item) => (item.operation === 'index' || item.operation === 'ocr') && item.document_id === id)
  return [id, task?.id, task?.status].join(':')
}).join('|'))

onMounted(() => {
  void api<{ available: boolean }>('/assistant/config').then((value) => { model.value = value }).catch(() => {})
  void api<WorkspaceSettings>('/settings').then((value) => { settings.value = value }).catch(() => {})
})

watch(indexTasks, async (_, __, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  const entries = await Promise.all(recent.value.map(async ({ id }) => {
    const result = await api<IndexStatus>(`/documents/${id}/index`, { signal: controller.signal }).catch(() => undefined)
    return [id, result] as const
  }))
  if (!controller.signal.aborted) indexes.value = Object.fromEntries(entries)
}, { immediate: true })

function indexLabel(index?: IndexStatus) {
  if (!index) return ''
  if (index.status === 'running' || index.status === 'queued') return '索引处理中'
  if (index.status === 'failed') return '索引失败'
  if (index.chunk_count) return index.method === 'ocr' ? 'OCR 已索引' : '已建立索引'
  return index.status === 'succeeded' ? '未发现可检索文本' : '未建立索引'
}

function openDocumentPicker(action: typeof mode.value) {
  mode.value = action
  selectedDocument.value = pickerDocuments.value.length === 1 ? pickerDocuments.value[0].id : ''
  chooseDocument.value = true
}

async function openAssistant() {
  const id = selectedDocument.value
  if (!pickerDocuments.value.some((doc) => doc.id === id)) return
  chooseDocument.value = false
  await router.push({ name: 'reader', params: { id }, query: { assistant: mode.value } })
}

async function toggleFavorite(doc: DocumentRecord) {
  if (pendingFavorites.value.has(doc.id)) return
  pendingFavorites.value.add(doc.id)
  try {
    await store.updateDocument(doc.id, { favorite: !doc.favorite })
    notify.success(doc.favorite ? '已取消收藏' : '已添加收藏')
  } catch (cause) { notify.error(message(cause)) }
  finally { pendingFavorites.value.delete(doc.id) }
}

function drop(event: DragEvent) {
  dragging.value = false
  const file = event.dataTransfer?.files[0]
  if (file) upload(file)
}

function closeMenu(event: FocusEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  if (!menu.contains(event.relatedTarget as Node | null)) menu.open = false
}

function dismissMenu(event: KeyboardEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  menu.open = false
  menu.querySelector('summary')?.focus()
}
</script>

<template>
  <div class="page workspace-home">
    <div class="page-head workspace-heading">
      <h1>文档工作台</h1>
    </div>
    <div class="workspace-start">
      <section class="home-import" aria-labelledby="home-import-title"
        :class="{ 'drop-active': dragging }" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="drop">
        <span class="import-mark"><FileUp :size="25" aria-hidden="true" /></span>
        <div class="import-content">
          <h2 id="home-import-title">导入文档</h2>
          <p>可将 PDF 拖到这里。单份最多 40 MB、500 页。</p>
        </div>
        <button type="button" class="button primary import-button" @click="upload()">上传 PDF <ArrowRight :size="16" /></button>
      </section>

      <section class="smart-panel" aria-labelledby="smart-title">
        <h2 id="smart-title">智能文档</h2>
        <div class="smart-actions">
          <button type="button" class="smart-action" :disabled="!recent.length" @click="openDocumentPicker('question')">
            <Sparkles :size="17" /><span><strong>{{ questionLabel }}</strong><small>{{ model?.available ? '基于文档证据回答' : '在本地索引里查找证据' }}</small></span>
          </button>
          <button type="button" class="smart-action" :disabled="!recent.length" @click="openDocumentPicker('index')">
            <Database :size="17" /><span><strong>文档索引</strong><small>按页提取正文</small></span>
          </button>
          <button type="button" class="smart-action" :disabled="!ocrDocuments.length" @click="openDocumentPicker('ocr')">
            <ScanText :size="17" /><span><strong>OCR 识别</strong><small>{{ settings?.ocr_language ? `提取扫描文字，最多 ${settings.ocr_max_pages} 页` : '需要服务器 OCR 支持' }}</small></span>
          </button>
          <RouterLink class="smart-action" to="/notes">
            <NotebookPen :size="17" /><span><strong>知识笔记</strong><small>整理笔记与原文引用</small></span>
          </RouterLink>
        </div>
      </section>
    </div>

    <section class="workspace-files" aria-labelledby="recent-files">
      <div class="workspace-section-head">
        <h2 id="recent-files">最近文档</h2>
        <RouterLink class="text-link" to="/library">全部文档 <ArrowRight :size="14" /></RouterLink>
      </div>
      <p v-if="!recent.length" class="file-empty">导入 PDF 后，可以在这里继续阅读。</p>
      <ul v-else class="recent-files">
        <li v-for="doc in recent" :key="doc.id" class="recent-document">
          <div class="recent-file-main">
            <span class="recent-cover"><DocumentCover :id="doc.id" /></span>
            <div class="recent-file-details">
              <RouterLink class="doc-name recent-file-link" :to="{ name: 'reader', params: { id: doc.id } }" :title="doc.name">{{ doc.name }}</RouterLink>
              <p class="recent-meta">
                <span>{{ doc.pages }} 页</span>
                <time :datetime="doc.date" :title="doc.opened ? '最近打开时间' : '导入时间'">
                  <span class="recent-date-prefix">{{ doc.opened ? '最近打开 ' : '导入于 ' }}</span>{{ dateLabel(doc.date) }}
                </time>
              </p>
              <span v-if="indexes[doc.id]" class="recent-index" :class="{ 'index-ready': indexes[doc.id]?.status === 'succeeded' && indexes[doc.id]?.chunk_count, 'index-failed': indexes[doc.id]?.status === 'failed' }">{{ indexLabel(indexes[doc.id]) }}</span>
            </div>
          </div>
          <div class="recent-document-actions">
            <div v-if="doc.page" class="reading-position">
              <RouterLink class="continue-reading" :to="{ name: 'reader', params: { id: doc.id } }" :aria-label="`继续阅读 ${doc.name}`" :aria-describedby="`recent-page-${doc.id}`">
                继续阅读 <ArrowUpRight :size="13" />
              </RouterLink>
              <small :id="`recent-page-${doc.id}`">第 {{ doc.page }} / {{ doc.pages }} 页</small>
            </div>
            <details class="file-actions" @focusout="closeMenu" @keydown.esc.stop="dismissMenu">
              <summary class="icon-btn" :title="'操作 ' + doc.name" :aria-label="'操作 ' + doc.name"><Ellipsis :size="18" /></summary>
              <div class="file-action-list">
                <RouterLink :to="{ name: 'reader', params: { id: doc.id } }"><BookOpen :size="15" /> 打开文档</RouterLink>
                <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'question' } }"><MessageSquare :size="15" /> {{ model?.available ? '文档问答' : '打开文档助手' }}</RouterLink>
                <template v-if="model?.available">
                  <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'summary' } }"><Text :size="15" /> 生成摘要</RouterLink>
                  <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'translate' } }"><Languages :size="15" /> 翻译选区</RouterLink>
                </template>
                <button type="button" :aria-disabled="pendingFavorites.has(doc.id)" @click="toggleFavorite(doc)"><Star :size="15" :fill="doc.favorite ? 'currentColor' : 'none'" /> {{ doc.favorite ? '取消收藏' : '添加收藏' }}</button>
                <a :href="fileUrl(doc.id, true)" download><Download :size="15" /> 下载原件</a>
              </div>
            </details>
          </div>
        </li>
      </ul>
    </section>

    <section class="workspace-tools" aria-labelledby="workspace-tools-title">
      <div class="workspace-section-head">
        <h2 id="workspace-tools-title">PDF 工具</h2>
        <RouterLink class="text-link" to="/tools">全部工具 <ArrowRight :size="14" /></RouterLink>
      </div>
      <nav class="command-bar" aria-label="快捷操作">
        <RouterLink v-for="op in pageOperations" :key="op" :title="tools[op].name" :to="{ name: 'tools', query: { op } }">
          <component :is="tools[op].icon" :size="17" /> {{ tools[op].name }} <ArrowRight :size="14" class="tool-arrow" />
        </RouterLink>
      </nav>
    </section>

    <section v-if="tasks.length" class="workspace-activity" aria-labelledby="recent-activity">
      <div class="workspace-section-head">
        <h2 id="recent-activity">{{ active ? '处理队列与活动' : '最近活动' }}</h2>
        <RouterLink class="text-link" to="/tasks">全部任务 <ArrowRight :size="14" /></RouterLink>
      </div>
      <p v-if="pollingError" class="error" role="alert">{{ pollingError }}</p>
      <div class="task-rows"><TaskItem v-for="task in tasks" :key="task.id" :task="task" compact /></div>
    </section>

    <NModal v-model:show="chooseDocument" auto-focus>
      <form class="modal card" role="dialog" aria-modal="true" aria-labelledby="question-title" @submit.prevent="openAssistant">
        <h2 id="question-title">{{ pickerLabel }}</h2>
        <label class="field">文档
          <select v-model="selectedDocument" required>
            <option value="" disabled>选择一份 PDF</option>
            <option v-for="doc in pickerDocuments" :key="doc.id" :value="doc.id">{{ doc.name }}</option>
          </select>
        </label>
        <div class="dialog-actions">
          <button type="button" class="button" @click="chooseDocument = false">取消</button>
          <button type="submit" class="button primary" :disabled="!selectedDocument">打开文档助手</button>
        </div>
      </form>
    </NModal>
  </div>
</template>

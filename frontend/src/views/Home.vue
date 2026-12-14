<script setup lang="ts">
import { computed, inject, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, ArrowUpRight, BookOpen, Database, Download, Ellipsis, FileText, Languages, MessageSquare, Plus, ScanText, Sparkles, Star, Text } from 'lucide-vue-next'
import { NModal, useMessage } from 'naive-ui'
import { api, dateLabel, fileUrl, message } from '../api'
import type { DocumentRecord, IndexStatus, NoteSummary, WorkspaceSettings } from '../api'
import { useWorkspace } from '../store'
import { pageOperations, tools } from '../tools'
import { readingPosition } from '../reading'
import { brandAsset } from '../brand'
import '../workbench.css'
import DocumentCover from '../components/DocumentCover.vue'
import DocumentIndexStatus from '../components/DocumentIndexStatus.vue'
import TaskItem from '../components/TaskItem.vue'

const store = useWorkspace()
const router = useRouter()
const notify = useMessage()
const upload = inject<(file?: File) => void>('open-upload')!
const dragging = ref(false)
const latestNotes = ref<NoteSummary[]>([])
const notesState = ref<'loading' | 'ready' | 'error'>('loading')
const noteRequest = new AbortController()
async function loadRecentNotes() {
  notesState.value = 'loading'
  try {
    const notes = await api<NoteSummary[]>('/notes', { signal: noteRequest.signal })
    latestNotes.value = notes.slice(0, 3)
    notesState.value = 'ready'
  } catch {
    if (!noteRequest.signal.aborted) notesState.value = 'error'
  }
}
const importArt = brandAsset('import')
const importArtSmall = brandAsset('import-small')
const importSources = importArtSmall && importArt ? `${importArtSmall} 520w, ${importArt} 960w` : undefined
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
  return { ...doc, opened, page: page && page <= doc.pages ? page : null }
}).sort((a, b) => b.opened - a.opened || Number(Boolean(b.page)) - Number(Boolean(a.page))).slice(0, 4))
const taskOrder = { running: 0, queued: 0, failed: 1, succeeded: 1, cancelled: 1 }
const tasks = computed(() => [...store.tasks].sort((a, b) => taskOrder[a.status] - taskOrder[b.status]).slice(0, 3))
const lead = computed(() => recent.value[0])
const leadIndexTask = computed(() => {
  const id = lead.value?.id
  const task = store.tasks.find((item) => (item.operation === 'index' || item.operation === 'ocr') && item.document_id === id)
  return [id, task?.id, task?.status].join(':')
})

onMounted(() => {
  void loadRecentNotes()
  void api<{ available: boolean }>('/assistant/config').then((value) => { model.value = value }).catch(() => {})
  void api<WorkspaceSettings>('/settings').then((value) => { settings.value = value }).catch(() => {})
})

onUnmounted(() => noteRequest.abort())

watch(leadIndexTask, async (_, previous, onCleanup) => {
  const doc = lead.value
  if (!doc || (previous === undefined && doc.index !== undefined)) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  const result = await api<IndexStatus>(`/documents/${doc.id}/index`, { signal: controller.signal }).catch(() => undefined)
  if (!controller.signal.aborted) indexes.value = result ? { [doc.id]: result } : {}
}, { immediate: true })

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

function noteDocument(item: NoteSummary) {
  return store.documents.find((doc) => doc.id === item.document_id)
}

function noteTitle(item: NoteSummary) {
  if (!item.title) return '无标题笔记'
  if (item.origin !== 'excerpt') return item.title
  return item.title.match(/^第\s*\d+\s*页摘录/)?.[0] ?? item.title
}

function noteSource(item: NoteSummary) {
  return noteDocument(item)?.name ?? (item.document_id ? '来源文档已移除' : '个人笔记')
}

function dragLeave(event: DragEvent) {
  const panel = event.currentTarget as HTMLElement
  if (!panel.contains(event.relatedTarget as Node | null)) dragging.value = false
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
    <div class="page-head workspace-heading" :class="{ 'drop-active': recent.length && dragging }"
      @dragover.prevent="recent.length && (dragging = true)" @dragleave="dragLeave" @drop.prevent="drop">
      <h1>你的空间</h1>
      <div v-if="recent.length" class="home-heading-actions">
        <span v-if="dragging" role="status">松开即可导入 PDF</span>
      </div>
    </div>
    <section v-if="!recent.length" class="home-import" aria-labelledby="home-import-title"
      :class="{ 'drop-active': dragging }" @dragover.prevent="dragging = true" @dragleave="dragLeave" @drop.prevent="drop">
      <img v-if="importArt" class="import-art" :src="importArt" :srcset="importSources"
        sizes="(max-width: 570px) 260px, 435px" width="960" height="640" alt="" fetchpriority="high" decoding="async" />
      <div class="import-content">
        <h2 id="home-import-title">让阅读成为思考。</h2>
        <p>理解复杂的知识，记录属于自己的洞见。</p>
        <div class="import-actions">
          <button type="button" class="button import-button" @click="upload()">导入文档 <ArrowRight :size="16" /></button>
          <RouterLink class="button import-library" to="/library">打开资料库</RouterLink>
        </div>
        <p class="import-limits">{{ dragging ? '松开即可导入 PDF' : '可拖入 PDF · 单份最多 40 MB、500 页' }}</p>
      </div>
    </section>

    <div class="home-content-grid">
      <section class="workspace-files" aria-labelledby="recent-files">
        <div class="workspace-section-head">
          <h2 id="recent-files">{{ recent.some((doc) => doc.page) ? '继续阅读' : '最近导入' }}</h2>
          <RouterLink class="home-section-link" to="/library">全部文档 <ArrowRight :size="14" /></RouterLink>
        </div>
        <p v-if="!recent.length" class="home-section-message">导入 PDF 后，可以在这里继续阅读。</p>
        <ul v-else class="recent-files">
          <li v-for="(doc, index) in recent" :key="doc.id" class="recent-document" :class="{ 'home-lead': index === 0 }">
            <span class="recent-cover"><DocumentCover :id="doc.id" :page="doc.page ?? 1" /></span>
            <div class="recent-file-details">
              <RouterLink class="doc-name recent-file-link" :title="doc.name" translate="no"
                :to="{ name: 'reader', params: { id: doc.id }, query: doc.page ? { page: doc.page } : {} }">
                {{ doc.name }}
              </RouterLink>
              <div v-if="doc.page" class="home-reading-progress">
                <span :id="`recent-page-${doc.id}`">第 {{ doc.page }} / {{ doc.pages }} 页</span>
                <progress class="reading-progress" :value="doc.page" :max="doc.pages" aria-hidden="true" />
              </div>
              <p v-else class="recent-meta">{{ doc.pages }} 页 · 尚未阅读</p>
              <RouterLink v-if="index === 0" class="button primary continue-reading"
                :to="{ name: 'reader', params: { id: doc.id }, query: doc.page ? { page: doc.page } : {} }"
                :title="doc.name" :aria-label="`${doc.page ? '继续阅读' : '开始阅读'} ${doc.name}`"
                :aria-describedby="doc.page ? `recent-page-${doc.id}` : undefined">
                {{ doc.page ? '继续阅读' : '开始阅读' }} <ArrowUpRight :size="14" aria-hidden="true" />
              </RouterLink>
              <DocumentIndexStatus v-if="index === 0" :index="indexes[doc.id] ?? doc.index" />
            </div>
            <div class="recent-document-actions">
              <RouterLink v-if="index !== 0" class="continue-reading"
                :to="{ name: 'reader', params: { id: doc.id }, query: doc.page ? { page: doc.page } : {} }"
                :title="doc.name" :aria-label="`${doc.page ? '继续阅读' : '开始阅读'} ${doc.name}`"
                :aria-describedby="doc.page ? `recent-page-${doc.id}` : undefined">
                {{ doc.page ? '继续阅读' : '开始阅读' }} <ArrowUpRight :size="14" aria-hidden="true" />
              </RouterLink>
              <details class="file-actions" @focusout="closeMenu" @keydown.esc.stop="dismissMenu">
                <summary class="icon-btn" :title="'操作 ' + doc.name" :aria-label="'操作 ' + doc.name"><Ellipsis :size="18" /></summary>
                <div class="file-action-list">
                  <RouterLink :to="{ name: 'reader', params: { id: doc.id } }"><BookOpen :size="15" /> 打开文档</RouterLink>
                  <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'question' } }"><MessageSquare :size="15" /> {{ model?.available ? '文档问答' : '打开研究助手' }}</RouterLink>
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

      <section class="home-notes" aria-labelledby="home-notes-title">
        <div class="workspace-section-head">
          <h2 id="home-notes-title">最近笔记</h2>
          <RouterLink class="home-section-link" :to="{ name: 'notes', query: { draft: '1' } }"><Plus :size="15" /> 新建笔记</RouterLink>
        </div>
        <p v-if="notesState === 'loading'" class="home-section-message" role="status">正在读取笔记…</p>
        <p v-else-if="notesState === 'error'" class="home-section-message" role="status">无法读取笔记。 <button type="button" class="text-link" @click="loadRecentNotes">重试</button></p>
        <p v-else-if="!latestNotes.length" class="home-section-message">还没有笔记。</p>
        <ul v-else class="home-note-list">
          <li v-for="item in latestNotes" :key="item.id">
            <RouterLink :to="{ name: 'notes', query: { id: item.id } }" class="home-note-row">
              <span class="home-note-topline">
                <span class="home-note-title" :title="noteTitle(item)">{{ noteTitle(item) }}</span>
                <time :datetime="item.updated_at">{{ dateLabel(item.updated_at) }}</time>
              </span>
              <span v-if="item.excerpt" class="home-note-excerpt">{{ item.excerpt }}</span>
              <span class="home-note-source" :title="noteSource(item)"><FileText :size="13" aria-hidden="true" /><span>{{ noteSource(item) }}</span></span>
            </RouterLink>
          </li>
        </ul>
      </section>
    </div>

    <section class="workspace-tools" aria-labelledby="workspace-tools-title">
      <div class="workspace-section-head">
        <h2 id="workspace-tools-title">快捷操作</h2>
        <RouterLink class="home-section-link" to="/tools">全部工具 <ArrowRight :size="14" /></RouterLink>
      </div>
      <nav class="home-quick-actions" aria-label="PDF 快捷工具">
        <button type="button" :disabled="!recent.length" @click="openDocumentPicker('question')"><Sparkles :size="17" /> {{ questionLabel }}</button>
        <button type="button" :disabled="!recent.length" @click="openDocumentPicker('index')"><Database :size="17" /> 文档索引</button>
        <button v-if="settings?.ocr_language" type="button" :disabled="!ocrDocuments.length" @click="openDocumentPicker('ocr')"><ScanText :size="17" /> OCR 识别</button>
        <RouterLink v-for="op in pageOperations" :key="op" :to="{ name: 'tools', query: { op } }">
          <component :is="tools[op].icon" :size="17" /> {{ tools[op].name }}
        </RouterLink>
      </nav>
    </section>

    <section class="workspace-activity" aria-labelledby="recent-activity">
      <div class="workspace-section-head">
        <h2 id="recent-activity">最近活动</h2>
        <RouterLink class="home-section-link" to="/tasks">全部任务 <ArrowRight :size="14" /></RouterLink>
      </div>
      <p v-if="store.tasksError" class="home-section-message" role="alert">
        {{ store.tasksError }} <button class="text-link" type="button" :disabled="store.tasksLoading" @click="store.refreshTasks().catch(() => {})">重试</button>
      </p>
      <p v-else-if="!store.tasksReady && !tasks.length" class="home-section-message" role="status">正在读取活动…</p>
      <p v-else-if="!tasks.length" class="home-section-message">暂无处理记录。</p>
      <div v-if="tasks.length" class="home-activity-list">
        <div class="home-activity-head" aria-hidden="true"><span>操作类型</span><span>文档</span><span>状态</span><span>时间</span><span>下载</span></div>
        <div class="task-rows"><TaskItem v-for="task in tasks" :key="task.id" :task="task" compact /></div>
      </div>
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
          <button type="submit" class="button primary" :disabled="!selectedDocument">打开研究助手</button>
        </div>
      </form>
    </NModal>
  </div>
</template>

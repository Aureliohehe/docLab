<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowLeft, ChevronLeft, ChevronRight, Download, ListTree, Languages, Maximize, Minus, NotebookPen, PanelLeft, Plus, ScanLine, Search, Sparkles } from 'lucide-vue-next'
import { AnnotationMode, TextLayer } from 'pdfjs-dist/legacy/build/pdf.mjs'
import type { PDFDocumentProxy, PDFDocumentLoadingTask, RenderTask } from 'pdfjs-dist/legacy/build/pdf.mjs'
import 'pdfjs-dist/web/pdf_viewer.css'
import DocumentAssistant from '../components/DocumentAssistant.vue'
import { api, fileUrl, message, sizeLabel } from '../api'
import type { DocumentRecord } from '../api'
import { openPdf } from '../pdf'
import { readingPosition, rememberReading } from '../reading'

const route = useRoute()
const id = String(route.params.id)
const record = ref<DocumentRecord>()
const pdf = shallowRef<PDFDocumentProxy>()
const canvas = ref<HTMLCanvasElement>()
const textContainer = ref<HTMLDivElement>()
const scrollArea = ref<HTMLDivElement>()
const sheet = ref<HTMLDivElement>()
const page = ref(1)
const pageInput = ref('1')
const zoom = ref<number | null>(null)
const shownZoom = ref(100)
const width = ref(0)
const loadingError = ref('')
const renderError = ref('')
const loading = ref(true)
const rendering = ref(true)
const side = ref(true)
const assistantOpen = ref(false)
const assistantToggle = ref<HTMLButtonElement>()
const outlineToggle = ref<HTMLButtonElement>()
const assistantFocus = computed(() => typeof route.query.assistant === 'string' ? route.query.assistant : '')
const layout = ref<HTMLElement>()
const outlineWidth = ref(195)
const assistantWidth = ref(323)
const selected = ref('')
const selection = ref<{ text: string; page: number; action: 'explain' | 'translate' }>()
let drag: { panel: 'outline' | 'assistant'; start: number; width: number } | undefined

function setWidth(panel: 'outline' | 'assistant', value: number) {
  const other = panel === 'outline' ? (assistantOpen.value ? assistantWidth.value : 0) : (side.value ? outlineWidth.value : 0)
  const maximum = Math.max(180, Math.min(panel === 'outline' ? 410 : 490, (layout.value?.clientWidth ?? 1120) - other - 260))
  const field = panel === 'outline' ? outlineWidth : assistantWidth
  field.value = Math.round(Math.min(maximum, Math.max(180, value)))
}

function startDrag(event: PointerEvent, panel: 'outline' | 'assistant') {
  if (event.button !== 0) return
  drag = { panel, start: event.clientX, width: panel === 'outline' ? outlineWidth.value : assistantWidth.value }
  const handle = event.currentTarget as HTMLElement
  handle.setPointerCapture(event.pointerId)
}

function moveDrag(event: PointerEvent) {
  if (!drag) return
  const delta = (event.clientX - drag.start) * (drag.panel === 'outline' ? 1 : -1)
  setWidth(drag.panel, drag.width + delta)
}

function resizeKey(event: KeyboardEvent, panel: 'outline' | 'assistant') {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  const delta = (event.key === 'ArrowRight' ? 16 : -16) * (panel === 'outline' ? 1 : -1)
  setWidth(panel, (panel === 'outline' ? outlineWidth.value : assistantWidth.value) + delta)
}

function captureSelection() {
  const value = document.getSelection()
  const layer = textContainer.value
  if (!layer || !value?.anchorNode || !value.focusNode || !layer.contains(value.anchorNode) || !layer.contains(value.focusNode)) {
    selected.value = ''
    return
  }
  selected.value = value.toString().trim()
}

function prepareSelection(action: 'explain' | 'translate') {
  if (!selected.value || selected.value.length > 500) return
  selection.value = { text: selected.value, page: page.value, action }
  if (!assistantOpen.value) togglePanel('assistant')
}
const bookmarks = ref<{ title: string; depth: number; dest: string | unknown[] | null }[]>([])
const outlineError = ref('')
const query = ref('')
const hits = ref<{ page: number; before: string; match: string; after: string }[]>([])
const searched = ref('')
const searching = ref(false)
const searchError = ref('')
const cachedText = new Map<number, string>()
const pages = computed(() => pdf.value?.numPages || 0)
let loadTask: PDFDocumentLoadingTask | undefined
let activeRender: RenderTask | undefined
let textLayer: TextLayer | undefined
let resize: ResizeObserver | undefined
let renderGeneration = 0
let searchGeneration = 0
let closed = false

watch([page, zoom, width], () => { void render() })
watch(page, (value) => { selected.value = ''; pageInput.value = String(value); scrollArea.value?.scrollTo(0, 0) })
watch(() => route.query.page, (value) => { if (value && pdf.value) jump(value) })
watch(assistantFocus, (value) => {
  if (value && !assistantOpen.value) togglePanel('assistant')
}, { immediate: true })

function jump(value: unknown) {
  const number = typeof value === 'number' || typeof value === 'string' ? Number(value) : NaN
  const valid = Number.isInteger(number) && number >= 1 && number <= pages.value
  if (valid) {
    page.value = number
    rememberReading(id, number)
  }
  pageInput.value = String(page.value)
  return valid
}

function restorePage() {
  if (jump(route.query.page)) return
  if (!jump(readingPosition(id).page)) rememberReading(id, 1)
}

function togglePanel(panel: 'outline' | 'assistant') {
  const narrow = window.matchMedia('(max-width: 1100px)').matches
  if (panel === 'outline') {
    side.value = !side.value
    if (narrow && side.value) assistantOpen.value = false
  } else {
    assistantOpen.value = !assistantOpen.value
    if (narrow && assistantOpen.value) side.value = false
  }
}

function jumpToEvidence(number: number) {
  jump(number)
  if (window.matchMedia('(max-width: 1100px)').matches) {
    assistantOpen.value = false
    scrollArea.value?.focus({ preventScroll: true })
  }
}

function closePanel(panel: 'outline' | 'assistant') {
  togglePanel(panel)
  const trigger = panel === 'outline' ? outlineToggle.value : assistantToggle.value
  trigger?.focus()
}

function zoomBy(amount: number) {
  zoom.value = Math.min(2.5, Math.max(0.2, (zoom.value ?? shownZoom.value / 100) + amount))
}

async function openBookmark(dest: string | unknown[] | null) {
  if (!dest || !pdf.value) return
  outlineError.value = ''
  try {
    const target = typeof dest === 'string' ? await pdf.value.getDestination(dest) : dest
    if (!target?.length) throw new Error('目录目标缺失')
    const reference = target[0]
    const index = typeof reference === 'number' ? reference : await pdf.value.getPageIndex(reference)
    jump(index + 1)
  } catch {
    outlineError.value = '这条目录无法定位到页面。'
  }
}

async function render() {
  if (!pdf.value || !canvas.value || !textContainer.value || !sheet.value) return
  const generation = ++renderGeneration
  activeRender?.cancel()
  textLayer?.cancel()
  rendering.value = true
  renderError.value = ''
  const layer = textContainer.value
  const element = canvas.value
  layer.replaceChildren()
  try {
    const pdfPage = await pdf.value.getPage(page.value)
    if (generation !== renderGeneration || closed) return
    const original = pdfPage.getViewport({ scale: 1 })
    const scale = zoom.value ?? Math.min(1.35, Math.max(0.1, (width.value - 48) / original.width))
    const viewport = pdfPage.getViewport({ scale })
    const ratio = Math.min(window.devicePixelRatio || 1, 2, 4096 / viewport.width, 4096 / viewport.height)
    shownZoom.value = Math.round(scale * 100)
    sheet.value.style.width = `${viewport.width}px`
    sheet.value.style.height = `${viewport.height}px`
    sheet.value.style.setProperty('--total-scale-factor', String(scale * pdfPage.userUnit))
    sheet.value.style.setProperty('--scale-round-x', '1px')
    sheet.value.style.setProperty('--scale-round-y', '1px')
    element.width = Math.max(1, Math.floor(viewport.width * ratio))
    element.height = Math.max(1, Math.floor(viewport.height * ratio))
    const job = pdfPage.render({ canvas: element, viewport, transform: [ratio, 0, 0, ratio, 0, 0], annotationMode: AnnotationMode.DISABLE })
    activeRender = job
    await job.promise
    if (generation !== renderGeneration || closed) return
    rendering.value = false
    textLayer = new TextLayer({ textContentSource: pdfPage.streamTextContent(), container: layer, viewport })
    try {
      await textLayer.render()
    } catch {
      if (generation === renderGeneration) layer.replaceChildren()
    }
  } catch {
    if (generation === renderGeneration && !closed) {
      renderError.value = '此页无法渲染，请尝试其他页面或下载原件。'
      rendering.value = false
    }
  }
}

function clearSearch() {
  searchGeneration++
  searching.value = false
  searched.value = ''
  hits.value = []
  searchError.value = ''
}

async function readPageText(document: PDFDocumentProxy, number: number, generation: number) {
  // WebKit releases without async stream iteration still support getReader().
  const reader = (await document.getPage(number)).streamTextContent().getReader()
  const parts: string[] = []
  try {
    while (generation === searchGeneration && !closed) {
      const { value, done } = await reader.read()
      if (done) break
      for (const item of value.items) {
        if ('str' in item) parts.push(item.str)
      }
    }
    return parts.join(' ').replace(/\s+/g, ' ').trim()
  } finally {
    if (generation !== searchGeneration || closed) await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

async function find() {
  clearSearch()
  const keyword = query.value.trim().replace(/\s+/g, ' ').toLowerCase()
  if (!keyword || !pdf.value) return
  const generation = searchGeneration
  const document = pdf.value
  searched.value = query.value.trim()
  searching.value = true
  const matches: typeof hits.value = []
  let unreadable = 0
  for (let number = 1; number <= document.numPages; number++) {
    if (generation !== searchGeneration || closed) return
    try {
      let text = cachedText.get(number)
      if (text === undefined) {
        text = await readPageText(document, number, generation)
        if (generation !== searchGeneration || closed) return
        if (text.length <= 200_000) cachedText.set(number, text)
      }
      const index = text.toLowerCase().indexOf(keyword)
      if (index !== -1) {
        const end = index + keyword.length
        matches.push({ page: number, before: text.slice(Math.max(0, index - 28), index), match: text.slice(index, end), after: text.slice(end, end + 48) })
      }
    } catch {
      unreadable++
    }
  }
  if (generation !== searchGeneration || closed) return
  hits.value = matches
  searching.value = false
  if (unreadable) searchError.value = `${unreadable} 页无法提取文本。`
  if (matches.length) jump(matches[0].page)
}

onMounted(async () => {
  document.addEventListener('selectionchange', captureSelection)
  if (window.matchMedia('(max-width: 750px)').matches) side.value = false
  try {
    record.value = await api<DocumentRecord>(`/documents/${id}`)
    if (closed) return
    loadTask = openPdf(id)
    const opened = await loadTask.promise
    if (closed) return
    pdf.value = opened
    restorePage()
    loading.value = false
    await nextTick()
    if (closed || !scrollArea.value) return
    resize = new ResizeObserver(([entry]) => { width.value = Math.round(entry.contentRect.width) })
    width.value = scrollArea.value.clientWidth
    resize.observe(scrollArea.value)
    void render()
    try {
      const tree = await opened.getOutline()
      type Item = NonNullable<typeof tree>[number]
      function append(items: Item[], depth: number) {
        for (const item of items) {
          if (bookmarks.value.length >= 1000) return
          bookmarks.value.push({ title: item.title, dest: item.dest, depth })
          if (depth < 12) append(item.items, depth + 1)
        }
      }
      if (tree && !closed) append(tree, 0)
    } catch {
      if (!closed) outlineError.value = '无法读取该 PDF 的目录。'
    }
  } catch (cause) {
    if (!closed) {
      loadingError.value = message(cause)
      loading.value = false
    }
  }
})

onUnmounted(() => {
  closed = true
  document.removeEventListener('selectionchange', captureSelection)
  resize?.disconnect()
  activeRender?.cancel()
  textLayer?.cancel()
  void loadTask?.destroy().catch(() => {})
})
</script>

<template>
  <div class="reader">
    <div class="reader-heading">
      <RouterLink class="icon-btn" to="/library" aria-label="返回文档库"><ArrowLeft :size="21" /></RouterLink>
      <div><h1 :title="record?.name">{{ record?.name || '文档阅读器' }}</h1><p v-if="record">{{ record.pages }} 页 · {{ sizeLabel(record.size) }}</p></div>
      <div v-if="record" class="reader-actions">
        <RouterLink class="icon-btn" :to="{ name: 'notes', query: { document: id } }" title="文档笔记" aria-label="文档笔记"><NotebookPen :size="19" /></RouterLink>
        <RouterLink class="button" :to="{ name: 'tools', query: { op: 'extract', document: id } }"><ScanLine :size="16" /> 提取页面</RouterLink>
        <a class="icon-btn" download :href="fileUrl(id, true)" title="下载原件" aria-label="下载原件"><Download :size="20" /></a>
      </div>
    </div>
    <div v-if="loadingError" class="empty card"><h2>无法打开文档</h2><p role="alert">{{ loadingError }}</p><RouterLink class="button" to="/library">返回文档库</RouterLink></div>
    <p v-else-if="loading" class="loading" role="status">正在加载 PDF…</p>
    <div v-else class="reader-frame">
      <div class="reader-toolbar">
        <button ref="outlineToggle" class="icon-btn" aria-label="切换目录侧栏" title="切换目录侧栏" :aria-expanded="side" @click="togglePanel('outline')"><PanelLeft :size="18" /></button>
        <div class="reader-commands">
          <button class="icon-btn" aria-label="上一页" :disabled="page <= 1" @click="jump(page - 1)"><ChevronLeft :size="19" /></button>
          <form class="page-counter" @submit.prevent="jump(pageInput)"><input v-model="pageInput" aria-label="页码" inputmode="numeric" @blur="jump(pageInput)" /><span>/ {{ pages }}</span></form>
          <button class="icon-btn" aria-label="下一页" :disabled="page >= pages" @click="jump(page + 1)"><ChevronRight :size="19" /></button>
        </div>
        <div class="reader-commands">
          <button class="icon-btn" aria-label="缩小" @click="zoomBy(-0.15)"><Minus :size="18" /></button>
          <span class="zoom-label">{{ shownZoom }}%</span>
          <button class="icon-btn" aria-label="放大" @click="zoomBy(0.15)"><Plus :size="18" /></button>
          <button class="icon-btn" aria-label="适应宽度" title="适应宽度" @click="zoom = null"><Maximize :size="17" /></button>
        </div>
        <button ref="assistantToggle" class="button assistant-toggle" :class="{ selected: assistantOpen }" aria-label="文档助手" :aria-expanded="assistantOpen" @click="togglePanel('assistant')"><Sparkles :size="16" /><span>文档助手</span></button>
      </div>
      <div v-if="selected" class="selection-bar">
        <span>{{ selected.length > 500 ? '请选择最多 500 个字符' : `已选中 ${selected.length} 个字符` }}</span>
        <button class="button" :disabled="selected.length > 500" @pointerdown.prevent @click="prepareSelection('explain')"><Sparkles :size="14" /> 解释</button>
        <button class="button" :disabled="selected.length > 500" @pointerdown.prevent @click="prepareSelection('translate')"><Languages :size="14" /> 翻译</button>
      </div>
      <div ref="layout" class="reader-layout" :style="{ '--outline-width': `${outlineWidth}px`, '--assistant-width': `${assistantWidth}px` }">
        <aside v-if="side" class="reader-outline" aria-label="文档目录与搜索" @keydown.esc="closePanel('outline')">
          <form class="reader-search" @submit.prevent="find">
            <input v-model="query" type="search" maxlength="100" aria-label="搜索 PDF 文本" placeholder="搜索文内文本" @input="clearSearch" />
            <button class="icon-btn" aria-label="开始文内搜索" :disabled="!query.trim()"><Search :size="17" /></button>
          </form>
          <div v-if="searched" class="outline-section" aria-live="polite">
            <h2>搜索结果</h2>
            <p v-if="searching" class="muted">正在搜索…</p>
            <template v-else>
              <p class="muted">{{ hits.length ? `在 ${hits.length} 页找到结果` : '没有找到匹配文本' }}</p>
              <p v-if="searchError" class="error">{{ searchError }}</p>
              <button v-for="hit in hits" :key="hit.page" class="outline-link search-hit" :class="{ 'current-page': page === hit.page }" @click="jump(hit.page)"><strong>第 {{ hit.page }} 页</strong><span>{{ hit.before }}<mark>{{ hit.match }}</mark>{{ hit.after }}</span></button>
            </template>
          </div>
          <div v-else class="outline-section">
            <h2><ListTree :size="17" /> 文档目录</h2>
            <p v-if="outlineError" class="error">{{ outlineError }}</p>
            <p v-else-if="!bookmarks.length" class="muted">这份 PDF 没有内置目录。</p>
            <button v-for="(entry, index) in bookmarks" :key="index" class="outline-link" :disabled="!entry.dest"
              :style="{ paddingInlineStart: 10 + Math.min(entry.depth, 6) * 10 + 'px' }" @click="openBookmark(entry.dest)">{{ entry.title }}</button>
          </div>
        </aside>
        <div v-if="side" class="panel-divider" role="separator" tabindex="0" aria-label="调整目录宽度" aria-orientation="vertical" :aria-valuenow="outlineWidth"
          @pointerdown="startDrag($event, 'outline')" @pointermove="moveDrag" @lostpointercapture="drag = undefined" @keydown="resizeKey($event, 'outline')"></div>
        <section ref="scrollArea" class="pdf-surface" aria-label="PDF 页面" tabindex="0">
          <p v-if="renderError" class="error pdf-message" role="alert">{{ renderError }}</p>
          <p v-else-if="rendering" class="pdf-message" role="status">正在渲染第 {{ page }} 页…</p>
          <div ref="sheet" class="pdf-sheet" :class="{ 'pdf-hidden': Boolean(renderError) || rendering }">
            <canvas ref="canvas" :aria-label="'PDF 第 ' + page + ' 页'"></canvas>
            <div ref="textContainer" class="textLayer"></div>
          </div>
        </section>
        <div v-if="assistantOpen" class="panel-divider assistant-divider" role="separator" tabindex="0" aria-label="调整文档助手宽度" aria-orientation="vertical" :aria-valuenow="assistantWidth"
          @pointerdown="startDrag($event, 'assistant')" @pointermove="moveDrag" @lostpointercapture="drag = undefined" @keydown="resizeKey($event, 'assistant')"></div>
        <DocumentAssistant v-show="assistantOpen" :id="id" :page="page" :pages="pages" :selection="selection" :focus-mode="assistantFocus" @jump="jumpToEvidence" @keydown.esc="closePanel('assistant')" />
      </div>
    </div>
  </div>
</template>

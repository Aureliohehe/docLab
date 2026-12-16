<script setup lang="ts">
import { computed, inject, nextTick, onMounted, onUnmounted, reactive, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { researchReturn } from '../research'
import { ArrowLeft, Bookmark, ChevronDown, ChevronLeft, ChevronRight, Download, Ellipsis, GripHorizontal, Highlighter, Languages, Maximize, MessageCircle, Minus, NotebookPen, PanelLeftClose, PanelLeftOpen, Plus, ScanLine, Search, Sparkles } from 'lucide-vue-next'
import { useMessage } from 'naive-ui'
import type { PDFDocumentProxy, PDFDocumentLoadingTask } from 'pdfjs-dist/legacy/build/pdf.mjs'
import 'pdfjs-dist/web/pdf_viewer.css'
import '../reader.css'
import DocumentAssistant from '../components/DocumentAssistant.vue'
import PageThumbnail from '../components/PageThumbnail.vue'
import ReaderPage from '../components/ReaderPage.vue'
import { api, fileUrl, json, message } from '../api'
import type { DocumentRecord, NoteRecord } from '../api'
import { openPdf } from '../pdf'
import { readingPosition, rememberReading } from '../reading'
import { readerZoom, resumeReading } from '../browserPreferences'
import TaskBell from '../components/TaskBell.vue'
import { loadReaderMarks, saveReaderMarks } from '../readerMarks'
import type { PageRect } from '../readerMarks'

const route = useRoute()
const openCommands = inject<() => void>('open-commands')!
const notify = useMessage()
const id = String(route.params.id)
const record = ref<DocumentRecord>()
const pdf = shallowRef<PDFDocumentProxy>()
const scrollArea = ref<HTMLDivElement>()
const page = ref(1)
const pageInput = ref('1')
const zoom = ref<number | null>(readerZoom.value === 'fit' ? null : Number(readerZoom.value) / 100)
const width = ref(0)
const loadingError = ref('')
const loading = ref(true)
const side = ref(true)
const assistantOpen = ref(false)
const assistantVisited = ref(false)
const dockElement = ref<HTMLElement>()
let dockMotion: Animation | undefined
const floating = ref(false)
const floatPosition = ref<{ x: number; y: number }>()
const floatWidth = ref(380)
const floatHeight = ref(620)
const layoutSize = ref({ width: 0, height: 0 })
const floatMargin = 8
const floatLimits = computed(() => {
  const width = Math.max(1, layoutSize.value.width - 2 * floatMargin)
  const height = Math.max(1, layoutSize.value.height - 2 * floatMargin)
  const minWidth = Math.min(300, width)
  const minHeight = Math.min(280, height)
  return {
    minWidth,
    minHeight,
    // Leave room to move even when the requested size would fill the workspace.
    maxWidth: Math.max(minWidth, Math.min(600, width - Math.min(72, Math.round(width * .2)))),
    maxHeight: Math.max(minHeight, Math.min(900, height - Math.min(180, Math.round(height * .28)))),
  }
})
const floatGeometry = computed(() => {
  const size = layoutSize.value
  const panelWidth = Math.min(floatWidth.value, floatLimits.value.maxWidth)
  const panelHeight = Math.min(floatHeight.value, floatLimits.value.maxHeight)
  const maxX = Math.max(floatMargin, size.width - panelWidth - floatMargin)
  const maxY = Math.max(floatMargin, size.height - panelHeight - floatMargin)
  return {
    width: panelWidth,
    height: panelHeight,
    x: Math.max(floatMargin, Math.min(floatPosition.value?.x ?? maxX - Math.min(32, (maxX - floatMargin) / 3), maxX)),
    y: Math.max(floatMargin, Math.min(floatPosition.value?.y ?? floatMargin + Math.min(32, (maxY - floatMargin) / 3), maxY)),
  }
})
let floatDrag: { mode: 'move' | 'resize'; pointerId: number; x: number; y: number; geometry: typeof floatGeometry.value } | undefined
const assistantToggle = ref<HTMLButtonElement>()
const outlineToggle = ref<HTMLButtonElement>()
const assistantFocus = computed(() => typeof route.query.assistant === 'string' ? route.query.assistant : '')
const returnToResearch = computed(() => researchReturn(route.query.research, route.query.researchProject))
const returnLabel = computed(() => returnToResearch.value ? '返回调研' : '返回资料库')
const layout = ref<HTMLElement>()
const outlineWidth = ref(238)
const assistantWidth = ref(380)
const navigation = ref<'outline' | 'thumbnails' | 'bookmarks'>('outline')
const marks = ref(loadReaderMarks(id))
const savedNote = ref<NoteRecord>()
const savingQuote = ref(false)
const contextMenu = ref<HTMLElement>()
const selected = ref<{ text: string; page: number; rects: PageRect[]; x: number; y: number; below: boolean }>()
const selection = ref<{ text: string; page: number; action: 'explain' | 'translate' | 'question' }>()
let drag: { panel: 'outline' | 'assistant'; start: number; width: number } | undefined

function setWidth(panel: 'outline' | 'assistant', value: number) {
  const other = panel === 'outline' ? (assistantOpen.value && !floating.value ? assistantWidth.value : 0) : (side.value ? outlineWidth.value : 0)
  const minimum = panel === 'outline' ? 190 : 300
  const maximum = Math.max(minimum, Math.min(panel === 'outline' ? 410 : 600, (layout.value?.clientWidth ?? 1120) - other - 260))
  const field = panel === 'outline' ? outlineWidth : assistantWidth
  field.value = Math.round(Math.min(maximum, Math.max(minimum, value)))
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

function startFloatDrag(event: PointerEvent, mode: 'move' | 'resize') {
  if (event.button !== 0 || floatDrag) return
  dockMotion?.cancel()
  floatDrag = { mode, pointerId: event.pointerId, x: event.clientX, y: event.clientY, geometry: floatGeometry.value }
  const handle = event.currentTarget as HTMLElement
  handle.setPointerCapture(event.pointerId)
}

function changeFloat(mode: 'move' | 'resize', geometry: typeof floatGeometry.value, dx: number, dy: number) {
  if (mode === 'move') {
    floatPosition.value = {
      x: Math.max(floatMargin, Math.min(geometry.x + dx, layoutSize.value.width - geometry.width - floatMargin)),
      y: Math.max(floatMargin, Math.min(geometry.y + dy, layoutSize.value.height - geometry.height - floatMargin)),
    }
  } else {
    floatPosition.value = { x: geometry.x, y: geometry.y }
    const { minWidth, minHeight, maxWidth, maxHeight } = floatLimits.value
    floatWidth.value = Math.max(minWidth, Math.min(maxWidth, geometry.width + dx, layoutSize.value.width - geometry.x - floatMargin))
    floatHeight.value = Math.max(minHeight, Math.min(maxHeight, geometry.height + dy, layoutSize.value.height - geometry.y - floatMargin))
  }
}

function moveFloat(event: PointerEvent) {
  if (!floatDrag || floatDrag.pointerId !== event.pointerId) return
  changeFloat(floatDrag.mode, floatDrag.geometry, event.clientX - floatDrag.x, event.clientY - floatDrag.y)
}

function floatKey(event: KeyboardEvent, mode: 'move' | 'resize') {
  const vectors: Record<string, [number, number]> = { ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16] }
  const delta = vectors[event.key]
  if (!delta) return
  event.preventDefault()
  changeFloat(mode, floatGeometry.value, ...delta)
}

async function toggleFloating() {
  dockMotion?.cancel()
  const dock = dockElement.value
  const before = dock?.getBoundingClientRect()
  floating.value = !floating.value
  if (!floating.value && window.matchMedia('(max-width: 1100px)').matches) side.value = false
  if (!dock || !before || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  await nextTick()
  if (!dock.isConnected) return
  const after = dock.getBoundingClientRect()
  const css = getComputedStyle(dock)
  const dx = Math.max(-18, Math.min(18, before.left - after.left))
  const dy = Math.max(-12, Math.min(12, before.top - after.top))
  dockMotion = dock.animate([{ translate: `${dx}px ${dy}px`, opacity: .87 }, { translate: '0 0', opacity: 1 }], {
    duration: parseFloat(css.getPropertyValue('--motion-normal')),
    easing: css.getPropertyValue('--motion-ease-out').trim(),
  })
}

function captureSelection() {
  const value = document.getSelection()
  const anchorElement = value?.anchorNode instanceof Element ? value.anchorNode : value?.anchorNode?.parentElement
  const layer = anchorElement?.closest('.textLayer')
  const sheet = layer?.closest<HTMLElement>('.pdf-slot')
  const number = Number(sheet?.dataset.pageNumber)
  if (!layout.value || !scrollArea.value || !sheet || !layer || !value?.rangeCount || value.isCollapsed ||
      !scrollArea.value.contains(sheet) || !layer.contains(value.focusNode)) {
    if (!contextMenu.value?.contains(document.activeElement)) selected.value = undefined
    return
  }
  const text = value.toString().trim()
  const range = value.getRangeAt(0)
  const sheetBounds = sheet.getBoundingClientRect()
  const layoutBounds = layout.value.getBoundingClientRect()
  const viewport = scrollArea.value.getBoundingClientRect()
  const lines = [...range.getClientRects()].filter((rect) => rect.width > 0 && rect.height > 0 &&
    rect.left >= sheetBounds.left - 1 && rect.right <= sheetBounds.right + 1)
  const anchor = lines.find((rect) => rect.bottom >= viewport.top && rect.top <= viewport.bottom)
  if (!text || !anchor) {
    selected.value = undefined
    return
  }
  const below = anchor.top - viewport.top < 68
  selected.value = {
    text, below, page: number,
    rects: lines.slice(0, 180).map((rect) => ({
      x: (rect.left - sheetBounds.left) / sheetBounds.width, y: (rect.top - sheetBounds.top) / sheetBounds.height,
      width: rect.width / sheetBounds.width, height: rect.height / sheetBounds.height,
    })),
    x: Math.max(8, Math.min(anchor.left - layoutBounds.left, layoutBounds.width - 334)),
    y: below ? anchor.bottom - layoutBounds.top + 7 : anchor.top - layoutBounds.top - 7,
  }
}

function clearSelection() {
  selected.value = undefined
  document.getSelection()?.removeAllRanges()
}

function prepareSelection(action: 'explain' | 'translate' | 'question') {
  if (!selected.value || selected.value.text.length > 500) return
  selection.value = { text: selected.value.text.replace(/\s+/g, ' '), page: selected.value.page, action }
  clearSelection()
  if (!assistantOpen.value) togglePanel('assistant')
}

function updateMarks(next: typeof marks.value) {
  try {
    saveReaderMarks(id, next)
    marks.value = next
  } catch { notify.error('浏览器存储空间不足或不可用。') }
}

function toggleBookmark(number: number) {
  const list = marks.value.bookmarks
  updateMarks({ ...marks.value, bookmarks: list.includes(number)
    ? list.filter((entry) => entry !== number) : [...list, number].sort((a, b) => a - b) })
}

function highlightSelection() {
  if (!selected.value) return
  const { text, rects, page: number } = selected.value
  if (!rects.length || text.length > 500) return
  updateMarks({ ...marks.value, highlights: [...marks.value.highlights, { id: crypto.randomUUID(), page: number, text, rects }] })
  clearSelection()
}

async function noteSelection() {
  if (!selected.value || savingQuote.value || selected.value.text.length > 500) return
  const { text, rects, page: number } = selected.value
  savingQuote.value = true
  clearSelection()
  try {
    savedNote.value = await api<NoteRecord>('/notes', json('POST', {
      title: `第 ${number} 页摘录 · ${record.value?.name || 'PDF'}`.slice(0, 120),
      document_id: id,
      source: { page: number, text, rects: rects.slice(0, 150).map((rect) => {
        const x = Math.max(0, Math.min(rect.x, 1))
        const y = Math.max(0, Math.min(rect.y, 1))
        return { x, y, width: Math.min(rect.width, 1 - x), height: Math.min(rect.height, 1 - y) }
      }), chapter: chapterAt(number)?.title.slice(0, 240) },
    }))
  } catch (cause) { notify.error(message(cause)) }
  finally { savingQuote.value = false }
}

interface Chapter {
  id: number
  title: string
  depth: number
  parent?: number
  hasChildren: boolean
  page?: number
}
const chapters = ref<Chapter[]>([])
const outlineLoading = ref(true)
const collapsed = ref(new Set<number>())
function chapterAt(number: number) {
  let best: Chapter | undefined
  for (const entry of chapters.value) {
    if (entry.page && entry.page <= number && (!best?.page || entry.page >= best.page)) best = entry
  }
  return best
}
const activeChapter = computed(() => chapterAt(page.value))
const visibleChapters = computed(() => chapters.value.filter((entry) => {
  let parent = entry.parent
  while (parent !== undefined) {
    if (collapsed.value.has(parent)) return false
    parent = chapters.value[parent].parent
  }
  return true
}))
const outlinePanel = ref<HTMLElement>()
const visibleActiveChapter = computed(() => {
  let entry = activeChapter.value
  for (let parent = entry?.parent; parent !== undefined; parent = chapters.value[parent].parent) {
    if (collapsed.value.has(parent)) entry = chapters.value[parent]
  }
  return entry
})

function toggleChapter(id: number) {
  if (collapsed.value.has(id)) collapsed.value.delete(id)
  else collapsed.value.add(id)
}

watch([navigation, page, side], async ([tab, , opened]) => {
  if (!opened || tab !== 'thumbnails') return
  await nextTick()
  outlinePanel.value?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest' })
})

function openReaderCommands(event: MouseEvent) {
  const menu = (event.currentTarget as HTMLElement).closest('details')
  menu?.querySelector('summary')?.focus()
  if (menu) menu.open = false
  openCommands()
}

function closeReaderMenu(event: FocusEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  if (!menu.contains(event.relatedTarget as Node | null)) menu.open = false
}

function dismissReaderMenu(event: KeyboardEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  menu.open = false
  menu.querySelector('summary')?.focus()
}
watch([activeChapter, navigation, side], async ([entry, tab, opened], [previous]) => {
  if (!opened || tab !== 'outline' || !entry) return
  if (entry.id !== previous?.id) {
    let parent = entry.parent
    while (parent !== undefined) {
      collapsed.value.delete(parent)
      parent = chapters.value[parent].parent
    }
  }
  await nextTick()
  outlinePanel.value?.querySelector('[aria-current="location"]')?.scrollIntoView({ block: 'nearest' })
})
const outlineError = ref('')
const query = ref('')
const hits = ref<{ page: number; before: string; match: string; after: string }[]>([])
const searched = ref('')
const searching = ref(false)
const searchError = ref('')
const cachedText = new Map<number, string>()
const pages = computed(() => pdf.value?.numPages || 0)
let loadTask: PDFDocumentLoadingTask | undefined
let resize: ResizeObserver | undefined
let resizeFrame = 0
let scrollFrame = 0
let searchGeneration = 0
let closed = false
let pendingJump = 0
let jumpSequence = 0
const scrollTop = ref(0)
const surfaceHeight = ref(0)
const surfacePadding = ref(20)
const naturalSizes = reactive(new Map<number, { width: number; height: number }>())
const fallbackSize = shallowRef({ width: 612, height: 792 })
const pageGap = 20
const pageSizes = computed(() => {
  let top = 0
  return Array.from({ length: pages.value }, (_, index) => {
    const number = index + 1
    const natural = naturalSizes.get(number) ?? fallbackSize.value
    const scale = zoom.value ?? Math.min(1.35, Math.max(.1, (width.value - 2 * surfacePadding.value) / natural.width))
    const size = { number, top, scale, width: natural.width * scale, height: natural.height * scale }
    top += size.height + pageGap
    return size
  })
})
const shownZoom = computed(() => Math.round((pageSizes.value[page.value - 1]?.scale ?? zoom.value ?? 1) * 100))
const bottomSpace = computed(() => Math.max(0, surfaceHeight.value - (pageSizes.value.at(-1)?.height ?? 0) - 2 * surfacePadding.value))
const highlights = computed(() => {
  const byPage = new Map<number, PageRect[]>()
  for (const mark of marks.value.highlights) {
    const existing = byPage.get(mark.page) ?? []
    existing.push(...mark.rects)
    byPage.set(mark.page, existing)
  }
  return byPage
})

function pageAt(offset: number) {
  let low = 0
  let high = pageSizes.value.length - 1
  while (low < high) {
    const middle = Math.ceil((low + high) / 2)
    if (pageSizes.value[middle].top <= offset) low = middle
    else high = middle - 1
  }
  return low + 1
}

const renderWindow = computed(() => {
  const first = Math.max(1, pageAt(scrollTop.value) - 1)
  const last = pageAt(scrollTop.value + surfaceHeight.value) + 1
  return { first, last: Math.min(first + 11, last) }
})

function measurePage(number: number, width: number, height: number) {
  if (!naturalSizes.has(number)) naturalSizes.set(number, { width, height })
}

function setScrollTop(top: number) {
  const surface = scrollArea.value
  if (!surface) return
  surface.scrollTop = top
  scrollTop.value = surface.scrollTop
}

function onScroll() {
  if (scrollFrame) return
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    const surface = scrollArea.value
    if (!surface || pendingJump) return
    scrollTop.value = surface.scrollTop
    const number = pageAt(surface.scrollTop + Math.min(64, surface.clientHeight * .12) - surfacePadding.value)
    if (page.value !== number) {
      page.value = number
      rememberReading(id, number)
    }
    if (selected.value) captureSelection()
  })
}

// Preserve the same page and reading position while zoom or placeholder sizes change.
watch(pageSizes, (sizes, previous) => {
  const surface = scrollArea.value
  const before = previous[page.value - 1]
  const after = sizes[page.value - 1]
  if (!surface || pendingJump || !before || !after || before.top === after.top && before.height === after.height) return
  const sequence = jumpSequence
  const fraction = Math.max(0, Math.min(1, (surface.scrollTop - before.top) / before.height))
  void nextTick(() => {
    if (sequence === jumpSequence) setScrollTop(after.top + fraction * after.height)
  })
})
watch(page, (value) => { pageInput.value = String(value) })
watch(() => route.query.page, (value) => { if (value && pdf.value) jump(value) })
const noteSource = ref<NoteRecord['sources'][number]>()
watch(() => [route.query.note, route.query.source], async ([note, source], _, cleanup) => {
  noteSource.value = undefined
  if (typeof note !== 'string' || typeof source !== 'string' || !/^[a-f0-9]{32}$/.test(note)) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  try {
    const record = await api<NoteRecord>(`/notes/${note}`, { signal: controller.signal })
    if (!controller.signal.aborted) noteSource.value = record.sources.find((entry) => entry.id === source && entry.document_id === id)
  } catch { /* The requested PDF page is still available. */ }
}, { immediate: true })
watch([noteSource, pdf], ([source, document]) => {
  if (document && source?.rects.length) jump(source.page, source.rects[0].y)
}, { flush: 'post' })
watch(assistantFocus, (value) => {
  if (value && !assistantOpen.value) togglePanel('assistant')
}, { immediate: true })

function jump(value: unknown, fraction?: number) {
  const number = typeof value === 'number' || typeof value === 'string' ? Number(value) : NaN
  const valid = Number.isInteger(number) && number >= 1 && number <= pages.value
  if (valid) {
    clearSelection()
    page.value = number
    rememberReading(id, number)
    const sequence = ++jumpSequence
    pendingJump = sequence
    scrollTop.value = pageSizes.value[number - 1].top
    void nextTick(() => {
      if (pendingJump !== sequence) return
      const size = pageSizes.value[number - 1]
      const center = fraction === undefined ? 0 : Math.max(0, size.height * fraction - surfaceHeight.value / 2)
      setScrollTop(size.top + center)
      pendingJump = 0
    })
  }
  pageInput.value = String(page.value)
  return valid
}

function submitPage() {
  if (pageInput.value !== String(page.value)) jump(pageInput.value)
}

function restorePage() {
  if (jump(route.query.page)) return
  if (resumeReading.value === 'on' && jump(readingPosition(id).page)) return
  rememberReading(id, 1)
}

function togglePanel(panel: 'outline' | 'assistant') {
  const narrow = window.matchMedia('(max-width: 1100px)').matches
  if (panel === 'outline') {
    side.value = !side.value
    if (narrow && side.value && !floating.value) assistantOpen.value = false
  } else {
    assistantOpen.value = !assistantOpen.value
    if (assistantOpen.value) {
      assistantVisited.value = true
      if (narrow && !floating.value) side.value = false
    }
  }
}

function jumpToEvidence(number: number) {
  jump(number)
  if (!floating.value && window.matchMedia('(max-width: 1100px)').matches) {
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

async function resolveChapter(document: PDFDocumentProxy, dest: string | unknown[]) {
  try {
    const target = typeof dest === 'string' ? await document.getDestination(dest) : dest
    if (!target?.length) return undefined
    const reference = target[0]
    const index = typeof reference === 'number' ? reference : await document.getPageIndex(reference)
    return index >= 0 && index < document.numPages ? index + 1 : undefined
  } catch { return undefined }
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

async function loadDocument() {
  loading.value = true
  loadingError.value = ''
  try {
    await loadTask?.destroy().catch(() => {})
    if (closed) return
    record.value = await api<DocumentRecord>(`/documents/${id}`)
    if (closed) return
    loadTask = openPdf(id)
    const opened = await loadTask.promise
    if (closed) return
    const requested = Number(route.query.page || (resumeReading.value === 'on' ? readingPosition(id).page : 1))
    const initialNumber = Number.isInteger(requested) && requested >= 1 && requested <= opened.numPages ? requested : 1
    const initial = await opened.getPage(initialNumber).catch(() => undefined)
    if (closed) return
    if (initial) {
      const natural = initial.getViewport({ scale: 1 })
      fallbackSize.value = { width: natural.width, height: natural.height }
      measurePage(initialNumber, natural.width, natural.height)
    }
    pdf.value = opened
    loading.value = false
    restorePage()
    await nextTick()
    const surface = scrollArea.value
    const workspace = layout.value
    if (closed || !surface || !workspace) return
    const measure = () => {
      width.value = surface.clientWidth
      surfaceHeight.value = surface.clientHeight
      surfacePadding.value = parseFloat(getComputedStyle(surface).paddingTop)
      const { clientWidth, clientHeight } = workspace
      if (clientWidth !== layoutSize.value.width || clientHeight !== layoutSize.value.height) {
        layoutSize.value = { width: clientWidth, height: clientHeight }
      }
    }
    resize = new ResizeObserver(() => {
      cancelAnimationFrame(resizeFrame)
      resizeFrame = requestAnimationFrame(measure)
    })
    resize.observe(surface)
    resize.observe(workspace)
    measure()
    try {
      const tree = await opened.getOutline()
      type Item = NonNullable<typeof tree>[number]
      const entries: { chapter: Chapter; dest: Item['dest'] }[] = []
      function append(items: Item[], depth: number, parent?: number) {
        for (const item of items) {
          if (entries.length >= 1000) return
          const chapter = { id: entries.length, title: item.title, depth, parent, hasChildren: depth < 12 && item.items.length > 0 }
          entries.push({ chapter, dest: item.dest })
          if (chapter.hasChildren) append(item.items, depth + 1, chapter.id)
        }
      }
      if (tree && !closed) append(tree, 0)
      for (let offset = 0; offset < entries.length && !closed; offset += 12) {
        const group = await Promise.all(entries.slice(offset, offset + 12).map(async ({ chapter, dest }) => ({
          ...chapter, page: dest ? await resolveChapter(opened, dest) : undefined,
        })))
        if (!closed) chapters.value.push(...group)
      }
    } catch {
      if (!closed) outlineError.value = '无法读取该 PDF 的目录。'
    } finally {
      outlineLoading.value = false
    }
  } catch (cause) {
    if (!closed) {
      loadingError.value = message(cause)
      loading.value = false
    }
  }
}

onMounted(() => {
  document.addEventListener('selectionchange', captureSelection)
  if (window.matchMedia('(max-width: 750px)').matches) side.value = false
  void loadDocument()
})

onUnmounted(() => {
  closed = true
  dockMotion?.cancel()
  document.removeEventListener('selectionchange', captureSelection)
  resize?.disconnect()
  cancelAnimationFrame(resizeFrame)
  cancelAnimationFrame(scrollFrame)
  void loadTask?.destroy().catch(() => {})
})
</script>

<template>
  <div class="reader">
    <header class="reader-toolbar" aria-label="阅读工具栏">
      <RouterLink class="icon-btn reader-back" :to="returnToResearch || '/library'" :title="returnLabel" :aria-label="returnLabel"><ArrowLeft :size="18" /></RouterLink>
      <button v-if="!loading && !loadingError" ref="outlineToggle" class="icon-btn reader-outline-toggle" type="button"
        :aria-label="side ? '收起文档导航' : '展开文档导航'" :title="side ? '收起文档导航' : '展开文档导航'"
        :aria-expanded="side" @click="togglePanel('outline')">
        <PanelLeftClose v-if="side" :size="18" /><PanelLeftOpen v-else :size="18" />
      </button>
      <h1 :title="record?.name" :translate="record ? 'no' : undefined">{{ record?.name || '阅读空间' }}</h1>
      <template v-if="!loading && !loadingError">
        <div class="reader-commands reader-paging">
          <button class="icon-btn" aria-label="上一页" title="上一页" :disabled="page <= 1" @click="jump(page - 1)"><ChevronLeft :size="18" /></button>
          <form class="page-counter" @submit.prevent="submitPage"><input v-model="pageInput" aria-label="页码" inputmode="numeric" @blur="submitPage" /><span>/ {{ pages }}</span></form>
          <button class="icon-btn" aria-label="下一页" title="下一页" :disabled="page >= pages" @click="jump(page + 1)"><ChevronRight :size="18" /></button>
        </div>
        <div class="reader-commands reader-zoom">
          <button class="icon-btn" aria-label="缩小" title="缩小" @click="zoomBy(-0.15)"><Minus :size="16" /></button>
          <span class="zoom-label">{{ shownZoom }}%</span>
          <button class="icon-btn" aria-label="放大" title="放大" @click="zoomBy(0.15)"><Plus :size="16" /></button>
          <button class="icon-btn" aria-label="适应宽度" title="适应宽度" @click="zoom = null"><Maximize :size="16" /></button>
        </div>
        <div class="reader-utilities">
          <TaskBell />
          <button class="icon-btn reader-save-page" title="书签" :aria-pressed="marks.bookmarks.includes(page)" aria-label="收藏当前页为书签" @click="toggleBookmark(page)"><Bookmark :size="17" :fill="marks.bookmarks.includes(page) ? 'currentColor' : 'none'" /></button>
          <details class="file-actions reader-menu" @focusout="closeReaderMenu" @keydown.esc.stop.prevent="dismissReaderMenu">
            <summary class="icon-btn" aria-label="更多阅读操作" title="更多阅读操作"><Ellipsis :size="18" /></summary>
            <div class="file-action-list">
              <div class="reader-menu-zoom">
                <button type="button" @click="zoomBy(-0.15)"><Minus :size="15" /> 缩小</button>
                <button type="button" @click="zoomBy(0.15)"><Plus :size="15" /> 放大</button>
                <button type="button" @click="zoom = null"><Maximize :size="15" /> 适应宽度</button>
              </div>
              <button type="button" @click="openReaderCommands"><Search :size="15" /> 打开命令面板</button>
              <RouterLink :to="{ name: 'notes', query: { document: id } }"><NotebookPen :size="15" /> 文档笔记</RouterLink>
              <RouterLink :to="{ name: 'tools', query: { op: 'extract', document: id } }"><ScanLine :size="15" /> 提取页面</RouterLink>
              <a download :href="fileUrl(id, true)"><Download :size="15" /> 下载原件</a>
            </div>
          </details>
          <button ref="assistantToggle" class="button assistant-toggle" :class="{ selected: assistantOpen }" aria-label="研究助手"
            :title="assistantOpen ? '收起研究助手' : '展开研究助手'" :aria-expanded="assistantOpen" @click="togglePanel('assistant')"><Sparkles :size="16" /><span>研究助手</span></button>
        </div>
      </template>
    </header>
    <div v-if="loadingError" class="empty reader-error">
      <h2>无法打开文档</h2>
      <p role="alert">{{ loadingError }}</p>
      <div class="reader-recovery">
        <button type="button" class="button" @click="loadDocument">重新加载 PDF</button>
        <RouterLink class="button" :to="returnToResearch || '/library'">{{ returnLabel }}</RouterLink>
      </div>
    </div>
    <p v-else-if="loading" class="loading" role="status">正在加载 PDF…</p>
    <div v-else ref="layout" class="reader-layout" :style="{ '--outline-width': outlineWidth + 'px', '--assistant-width': assistantWidth + 'px' }">
      <aside v-if="side" ref="outlinePanel" class="reader-outline" aria-label="文档导航" @keydown.esc.stop="closePanel('outline')">
        <div class="reader-nav-header">
          <div class="reader-nav-heading">
            <h2>文档导航</h2>
            <button type="button" class="text-link" aria-label="收起文档导航" @click="closePanel('outline')"><PanelLeftClose :size="15" /> 收起</button>
          </div>
          <div class="reader-nav-tabs" translate="no" role="group" aria-label="文档导航视图">
            <button type="button" :aria-pressed="navigation === 'outline'" @click="navigation = 'outline'">目录</button>
            <button type="button" :aria-pressed="navigation === 'thumbnails'" @click="navigation = 'thumbnails'">缩略图</button>
            <button type="button" :aria-pressed="navigation === 'bookmarks'" @click="navigation = 'bookmarks'">书签</button>
          </div>
          <form v-if="navigation === 'outline'" class="reader-search" @submit.prevent="find">
            <input v-model="query" type="search" maxlength="100" aria-label="搜索 PDF 文本" placeholder="搜索正文" @input="clearSearch" />
            <button class="icon-btn" aria-label="开始文内搜索" :disabled="!query.trim()"><Search :size="16" /></button>
          </form>
        </div>
        <div v-if="navigation === 'outline' && searched" class="outline-section" aria-live="polite">
          <h2>搜索结果</h2>
          <p v-if="searching" class="muted">正在搜索…</p>
          <template v-else>
            <p class="muted">{{ hits.length ? '在 ' + hits.length + ' 页找到结果' : '没有找到匹配文本' }}</p>
            <p v-if="searchError" class="error">{{ searchError }}</p>
            <button v-for="hit in hits" :key="hit.page" class="outline-link search-hit" :class="{ 'current-page': page === hit.page }"
              @click="jump(hit.page)"><strong>第 {{ hit.page }} 页</strong><span>{{ hit.before }}<mark>{{ hit.match }}</mark>{{ hit.after }}</span></button>
          </template>
        </div>
        <div v-else-if="navigation === 'outline'" class="outline-section reader-chapters">
          <p v-if="outlineError" class="error">{{ outlineError }}</p>
          <p v-else-if="outlineLoading && !chapters.length" class="muted" role="status">正在读取目录…</p>
          <p v-else-if="!chapters.length" class="muted">这份 PDF 没有内置目录。</p>
          <ul v-else class="chapter-list" aria-label="章节目录">
            <li v-for="entry in visibleChapters" :key="entry.id" class="chapter-row"
              :class="{ 'chapter-current': visibleActiveChapter?.id === entry.id }" :style="{ '--chapter-depth': Math.min(entry.depth, 7) }">
              <button v-if="entry.hasChildren" class="chapter-expand" type="button" :aria-expanded="!collapsed.has(entry.id)"
                :aria-label="(collapsed.has(entry.id) ? '展开 ' : '折叠 ') + entry.title" @click="toggleChapter(entry.id)">
                <ChevronRight v-if="collapsed.has(entry.id)" :size="14" /><ChevronDown v-else :size="14" />
              </button>
              <span v-else class="chapter-spacer"></span>
              <button class="chapter-title" translate="no" type="button" :title="entry.title" :disabled="!entry.page"
                :aria-current="activeChapter?.id === entry.id ? 'location' : undefined" @click="jump(entry.page)">{{ entry.title }}</button>
            </li>
          </ul>
        </div>
        <ul v-else-if="navigation === 'thumbnails' && pdf" class="thumbnail-list" aria-label="页面缩略图">
          <li v-for="number in pages" :key="number">
            <button type="button" :aria-current="page === number ? 'page' : undefined" @click="jump(number)">
              <PageThumbnail :pdf="pdf" :page="number" /><span>第 {{ number }} 页</span>
            </button>
          </li>
        </ul>
        <div v-else class="outline-section reader-bookmarks">
          <button class="button" type="button" @click="toggleBookmark(page)">{{ marks.bookmarks.includes(page) ? '移除当前页书签' : '为当前页添加书签' }}</button>
          <p v-if="!marks.bookmarks.length" class="muted">还没有页码书签。</p>
          <div v-for="number in marks.bookmarks" :key="number" class="reader-mark-row">
            <button type="button" class="outline-link" :aria-current="number === page ? 'page' : undefined" @click="jump(number)">第 {{ number }} 页</button>
            <button type="button" class="text-link" :aria-label="'移除第 ' + number + ' 页书签'" @click="toggleBookmark(number)">移除</button>
          </div>
          <template v-if="marks.highlights.length">
            <h2>高亮</h2>
            <div v-for="mark in marks.highlights" :key="mark.id" class="reader-mark-row">
              <button type="button" class="outline-link reader-highlight-link" :title="mark.text" @click="jump(mark.page)">
                <small>第 {{ mark.page }} 页</small><span>{{ mark.text }}</span>
              </button>
              <button type="button" class="text-link" :aria-label="'移除高亮 ' + mark.text"
                @click="updateMarks({ ...marks, highlights: marks.highlights.filter((item) => item.id !== mark.id) })">移除</button>
            </div>
          </template>
        </div>
      </aside>
      <div v-if="side" class="panel-divider" role="separator" tabindex="0" aria-label="调整目录宽度" aria-orientation="vertical" :aria-valuenow="outlineWidth"
        @pointerdown="startDrag($event, 'outline')" @pointermove="moveDrag" @lostpointercapture="drag = undefined" @keydown="resizeKey($event, 'outline')"></div>
      <section ref="scrollArea" class="pdf-surface" aria-label="PDF 页面" tabindex="0" @scroll.passive="onScroll" @keydown.esc="selected && clearSelection()">
        <div v-if="pdf" class="pdf-pages" :style="{ gap: pageGap + 'px', paddingBottom: bottomSpace + 'px' }">
          <div v-for="size in pageSizes" :key="size.number" class="pdf-slot" :data-page-number="size.number"
            :aria-current="page === size.number ? 'page' : undefined"
            :style="{ width: size.width + 'px', height: size.height + 'px' }">
            <ReaderPage v-if="size.number >= renderWindow.first && size.number <= renderWindow.last" :pdf="pdf"
              :number="size.number" :scale="size.scale" :current="page === size.number"
              :highlights="highlights.get(size.number) ?? []" :citation="noteSource?.page === size.number ? noteSource.rects : []"
              @measure="measurePage" />
          </div>
        </div>
      </section>
      <div v-if="selected" ref="contextMenu" class="selection-bar" role="group" aria-label="选中文本操作"
        :class="{ 'selection-below': selected.below }" :style="{ left: selected.x + 'px', top: selected.y + 'px' }"
        @pointerdown.prevent @keydown.esc.stop="clearSelection(); scrollArea?.focus()">
        <span v-if="selected.text.length > 500" role="status">请选择最多 500 个字符</span>
        <template v-else>
          <button class="button" @click="prepareSelection('explain')"><Sparkles :size="14" /> AI 解释</button>
          <button class="button" @click="prepareSelection('translate')"><Languages :size="14" /> 翻译</button>
          <button class="button" @click="highlightSelection"><Highlighter :size="14" /> 高亮</button>
          <button class="button" :disabled="savingQuote" @click="noteSelection"><NotebookPen :size="14" /> 笔记</button>
          <button class="button" @click="prepareSelection('question')"><MessageCircle :size="14" /> 提问</button>
        </template>
      </div>
      <div v-if="savedNote" class="reader-note-notice" role="status">
        摘录已保存 <RouterLink class="text-link" :to="{ name: 'notes', query: { id: savedNote.id, document: id } }">查看笔记</RouterLink>
        <button class="icon-btn" type="button" aria-label="关闭笔记提示" @click="savedNote = undefined">×</button>
      </div>
      <div v-if="assistantOpen && !floating" class="panel-divider assistant-divider" role="separator" tabindex="0" aria-label="调整研究助手宽度"
        aria-orientation="vertical" :aria-valuenow="assistantWidth" @pointerdown="startDrag($event, 'assistant')"
        @pointermove="moveDrag" @lostpointercapture="drag = undefined" @keydown="resizeKey($event, 'assistant')"></div>
      <Transition name="assistant-panel">
      <div v-if="assistantVisited" v-show="assistantOpen" ref="dockElement" class="assistant-dock" :class="{ 'assistant-floating': floating }" :inert="!assistantOpen"
        :style="floating ? { left: floatGeometry.x + 'px', top: floatGeometry.y + 'px', width: floatGeometry.width + 'px', height: floatGeometry.height + 'px' } : undefined"
        @keydown.esc.stop="closePanel('assistant')">
        <DocumentAssistant :id="id" :page="page" :pages="pages" :selection="selection" :focus-mode="assistantFocus" :floating="floating"
          @jump="jumpToEvidence" @float="toggleFloating" @close="closePanel('assistant')">
          <template v-if="floating" #handle>
            <button class="icon-btn float-move" type="button" aria-label="移动研究助手（方向键）" title="拖动研究助手"
              @pointerdown="startFloatDrag($event, 'move')" @pointermove="moveFloat" @lostpointercapture="floatDrag = undefined"
              @keydown="floatKey($event, 'move')"><GripHorizontal :size="17" /></button>
          </template>
        </DocumentAssistant>
        <button v-if="floating" class="float-resize" type="button" aria-label="调整悬浮窗大小（方向键）" title="调整悬浮窗大小"
          @pointerdown="startFloatDrag($event, 'resize')" @pointermove="moveFloat" @lostpointercapture="floatDrag = undefined"
          @keydown="floatKey($event, 'resize')"></button>
      </div>
      </Transition>
    </div>
  </div>
</template>

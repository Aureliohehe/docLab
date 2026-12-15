<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import {
  ArrowUpRight, Bold, BookOpen, Check, ChevronDown, Code2, Download, Ellipsis, FileText, Focus, FolderOpen, Heading2, Image,
  Italic, List, ListChecks, NotebookPen, PanelLeft, Plus, Quote, Search, Star, Table2, Trash2,
} from 'lucide-vue-next'
import { api, dateLabel, json, message } from '../api'
import type { NoteRecord, NoteSource, NoteSummary } from '../api'
import { useWorkspace } from '../store'
import NotePdfPane from '../components/NotePdfPane.vue'
import NoteWriting from '../components/NoteWriting.vue'
import BrandArt from '../components/BrandArt.vue'
import '../notes.css'

interface Draft {
  title: string
  body: string
  document_id: string | null
  favorite: boolean
  tags: string[]
}
interface LocalDraft { draft: Draft, base: string | null, createId?: string }

const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const notes = ref<NoteSummary[]>([])
const record = ref<NoteRecord>()
const draft = ref<Draft>()
const baseline = ref('')
const conflict = ref<LocalDraft>()
const loading = ref(true)
const saving = ref(false)
const loadError = ref('')
const saveError = ref('')
const search = ref('')
const searchField = ref<HTMLInputElement>()
const searchTerm = computed(() => search.value.trim())
const bodyMatches = ref(new Set<string>())
const bodySearchState = ref<'idle' | 'loading' | 'error'>('idle')
const bodySearchRetry = ref(0)
const category = ref<'all' | 'document' | 'independent' | 'favorite'>('all')
const sort = ref('recent')
const tag = ref('')
const editingTags = ref(false)
const tagInput = ref('')
const nav = ref(true)
const navWidth = ref(256)
const focusedWriting = ref(false)
const insertMenu = ref<HTMLDetailsElement>()

async function toggleWritingFocus() {
  const position = scroll.value?.scrollTop ?? 0
  focusedWriting.value = !focusedWriting.value
  await nextTick()
  scroll.value?.scrollTo({ top: position })
}

function applyFormat(format: typeof formats[number]) {
  if (insertMenu.value) insertMenu.value.open = false
  void writer.value?.insert(format.prefix, format.suffix, format.sample)
}

function dismissInsertMenu(event: KeyboardEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  menu.open = false
  menu.querySelector('summary')?.focus()
}

function closeInsertMenu(event: FocusEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  if (!menu.contains(event.relatedTarget as Node | null)) menu.open = false
}
const mode = ref<'live' | 'source' | 'split'>('live')
const writer = ref<InstanceType<typeof NoteWriting>>()
const scroll = ref<HTMLElement>()
const titleInput = ref<HTMLInputElement>()
const imageInput = ref<HTMLInputElement>()
const pdf = ref<{ id: string, page: number, source?: NoteSource }>()
const toolError = ref('')
const documentFilter = computed(() => typeof route.query.document === 'string' ? route.query.document : '')
const docById = computed(() => new Map(store.documents.map((doc) => [doc.id, doc])))
const linkedDocument = computed(() => draft.value?.document_id ? docById.value.get(draft.value.document_id) : undefined)
const pdfDocument = computed(() => pdf.value ? docById.value.get(pdf.value.id) : undefined)
const dirty = computed(() => !!draft.value && JSON.stringify(draft.value) !== baseline.value)
const tags = computed(() => [...new Set(notes.value.flatMap((item) => item.tags))].sort((a, b) => a.localeCompare(b, 'zh')))
const visibleNotes = computed(() => {
  const needle = searchTerm.value.toLocaleLowerCase()
  return notes.value.filter((item) => {
    if (documentFilter.value && item.document_id !== documentFilter.value) return false
    const associated = item.document_id || item.origin !== 'personal'
    if (category.value === 'document' && !associated || category.value === 'independent' && associated ||
        category.value === 'favorite' && !item.favorite || tag.value && !item.tags.includes(tag.value)) return false
    const name = item.document_id ? docById.value.get(item.document_id)?.name : ''
    return bodyMatches.value.has(item.id) ||
      [item.title, item.excerpt, name, ...item.tags].some((value) => value?.toLocaleLowerCase().includes(needle))
  }).sort((a, b) => sort.value === 'title' ? a.title.localeCompare(b.title, 'zh') : b.updated_at.localeCompare(a.updated_at))
})
watch([searchTerm, notes, bodySearchRetry], ([needle], _, cleanup) => {
  bodyMatches.value = new Set()
  bodySearchState.value = needle ? 'loading' : 'idle'
  if (!needle) return
  const controller = new AbortController()
  const delay = window.setTimeout(async () => {
    try {
      const ids = await api<string[]>('/notes/body-matches?' + new URLSearchParams({ q: needle }), { signal: controller.signal })
      if (!controller.signal.aborted) {
        bodyMatches.value = new Set(ids)
        bodySearchState.value = 'idle'
      }
    } catch {
      if (!controller.signal.aborted) bodySearchState.value = 'error'
    }
  }, 160)
  cleanup(() => {
    window.clearTimeout(delay)
    controller.abort()
  })
})
const categories = [
  { id: 'all', label: '全部笔记' }, { id: 'document', label: '文档笔记' },
  { id: 'independent', label: '独立笔记' }, { id: 'favorite', label: '收藏' },
] as const
const formats = [
  { label: '二级标题', icon: Heading2, prefix: '## ', suffix: '', sample: '小标题' },
  { label: '粗体', icon: Bold, prefix: '**', suffix: '**', sample: '粗体文字' },
  { label: '斜体', icon: Italic, prefix: '*', suffix: '*', sample: '斜体文字' },
  { label: '列表', icon: List, prefix: '- ', suffix: '', sample: '列表项' },
  { label: '任务清单', icon: ListChecks, prefix: '- [ ] ', suffix: '', sample: '待办事项' },
  { label: '引用', icon: Quote, prefix: '> ', suffix: '', sample: '引用内容' },
  { label: '代码块', icon: Code2, prefix: '```\n', suffix: '\n```', sample: '代码' },
  { label: '插入表格', icon: Table2, prefix: '| ', suffix: ' | 列 2 |\n| --- | --- |\n| 内容 | 内容 |', sample: '列 1' },
  { label: '数学公式', icon: null, prefix: '$', suffix: '$', sample: 'E=mc^2' },
]

let draftKey = ''
let createId: string | undefined
let focusNew = false
let timer: number | undefined
let request: Promise<void> | undefined
let generation = 0
let leaving = false
let disposed = false
let ignoringRoute = false

function key(id?: string) {
  return `doclab:note-draft:${store.draftScope}:${id ?? 'new:' + documentFilter.value}`
}
function fromRecord(item?: NoteRecord): Draft {
  return { title: item?.title ?? '', body: item?.body ?? '', document_id: item?.document_id ?? (item ? null : documentFilter.value || null),
    favorite: item?.favorite ?? false, tags: item?.tags ?? [] }
}
function persist() {
  if (!draftKey || !draft.value) return true
  try {
    if (dirty.value) localStorage.setItem(draftKey, JSON.stringify({ draft: draft.value, base: record.value?.updated_at ?? null, createId }))
    else if (!conflict.value) localStorage.removeItem(draftKey)
    return true
  } catch { return false }
}
function clearDraft(key: string) {
  try { localStorage.removeItem(key) } catch { /* Storage may be unavailable. */ }
}
function restoreLocal() {
  try {
    const saved = JSON.parse(localStorage.getItem(draftKey) ?? 'null') as LocalDraft | null
    if (!saved?.draft || typeof saved.draft.body !== 'string' || typeof saved.draft.title !== 'string' ||
        !Array.isArray(saved.draft.tags) || !saved.draft.tags.every((item) => typeof item === 'string')) return
    if (saved.base === (record.value?.updated_at ?? null)) {
      draft.value = saved.draft
      if (saved.createId && /^[a-f0-9]{32}$/.test(saved.createId)) createId = saved.createId
    }
    else conflict.value = saved
  } catch { /* An invalid cache cannot replace the server note. */ }
}
function updateList(item: NoteRecord) {
  const { body, sources, ...metadata } = item
  const summary = { ...metadata, excerpt: (body || sources[0]?.text || '').slice(0, 600).replace(/\[([^\]]+)\]\([^\s)]+\)/g, '$1')
    .replace(/^[>#*-]+\s*/gm, '').replace(/\s+/g, ' ').trim().slice(0, 160) }
  notes.value = [summary, ...notes.value.filter(({ id }) => id !== item.id)]
}

async function load() {
  const run = ++generation
  window.clearTimeout(timer)
  loadError.value = ''
  saveError.value = ''
  toolError.value = ''
  loading.value = true
  editingTags.value = false
  pdf.value = undefined
  draft.value = undefined
  conflict.value = undefined
  record.value = undefined
  draftKey = ''
  createId = undefined
  try {
    const items = await api<NoteSummary[]>('/notes')
    if (run !== generation) return
    notes.value = items
    const chosen = typeof route.query.id === 'string' ? route.query.id
      : route.query.draft ? undefined : items.find((item) => !documentFilter.value || item.document_id === documentFilter.value)?.id
    const item = chosen ? await api<NoteRecord>(`/notes/${chosen}`) : undefined
    if (run !== generation) return
    record.value = item
    if (item || route.query.draft || localStorageDraftExists(key())) {
      draftKey = key(item?.id)
      draft.value = fromRecord(item)
      baseline.value = JSON.stringify(draft.value)
      restoreLocal()
    } else {
      baseline.value = ''
    }
    scroll.value?.scrollTo(0, 0)
  } catch (cause) {
    if (run === generation) loadError.value = message(cause)
  } finally {
    if (run === generation) {
      loading.value = false
      if ((focusNew || route.query.draft) && draft.value) await focusTitle()
    }
  }
}

function localStorageDraftExists(key: string) {
  try { return !!localStorage.getItem(key) } catch { return false }
}

function save() {
  window.clearTimeout(timer)
  if (request) return request
  if (!draft.value || !dirty.value || conflict.value) return Promise.resolve()
  if (!record.value && !draft.value.title.trim() && !draft.value.body.trim() && !draft.value.tags.length && !draft.value.favorite) return Promise.resolve()
  const snapshot = JSON.stringify(draft.value)
  const payload = { ...draft.value, title: draft.value.title.trim() || '无标题笔记' }
  const id = record.value?.id
  if (!id) {
    createId ??= Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
    persist()
  }
  const oldKey = draftKey
  saving.value = true
  saveError.value = ''
  request = (async () => {
    try {
      const result = await api<NoteRecord>(id ? `/notes/${id}` : '/notes', json(id ? 'PATCH' : 'POST', id ? payload : { ...payload, client_id: createId }))
      if (disposed) {
        if (snapshot === JSON.stringify(draft.value)) clearDraft(oldKey)
        else {
          draftKey = key(result.id)
          baseline.value = JSON.stringify(fromRecord(result))
          record.value = result
          if (persist() && oldKey !== draftKey) clearDraft(oldKey)
        }
        return
      }
      updateList(result)
      record.value = result
      baseline.value = JSON.stringify(fromRecord(result))
      if (JSON.stringify(draft.value) === snapshot && baseline.value === JSON.stringify(payload)) draft.value = fromRecord(result)
      draftKey = key(result.id)
      if (persist() && oldKey !== draftKey) clearDraft(oldKey)
      if (!id && !leaving) {
        ignoringRoute = true
        try { await router.replace({ name: 'notes', query: { id: result.id, document: documentFilter.value || undefined } }) }
        finally { ignoringRoute = false }
      }
    } catch (cause) { saveError.value = message(cause) }
    finally {
      saving.value = false
      request = undefined
      if (!disposed && !leaving && !saveError.value && dirty.value) schedule()
    }
  })()
  return request
}

function schedule() {
  window.clearTimeout(timer)
  timer = window.setTimeout(() => { void save() }, 700)
}
watch(draft, () => {
  if (!dirty.value || loading.value || conflict.value) return
  persist()
  if (!leaving) schedule()
}, { deep: true, flush: 'post' })

async function beforeSwitch() {
  if (ignoringRoute) return true
  leaving = true
  window.clearTimeout(timer)
  try {
    if (request) await request
    if (dirty.value && !saveError.value) await save()
    return !dirty.value || !!conflict.value || persist() || window.confirm('浏览器无法保留未同步的修改。仍要离开这篇笔记吗？')
  } finally { leaving = false }
}
onBeforeRouteLeave(beforeSwitch)
onBeforeRouteUpdate(beforeSwitch)
watch(() => [route.query.id, route.query.document, route.query.draft], () => {
  if (!ignoringRoute) void load()
}, { immediate: true })

function beforeUnload(event: BeforeUnloadEvent) {
  if (!dirty.value || conflict.value) return
  if (persist()) return
  event.preventDefault()
  event.returnValue = ''
}

function shortcuts(event: KeyboardEvent) {
  if (draft.value && event.altKey && event.shiftKey && !event.ctrlKey && !event.metaKey && event.key.toLowerCase() === 'f') {
    event.preventDefault()
    if (!event.repeat) void toggleWritingFocus()
    return
  }
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    void save()
  }
}
const windowSmall = () => window.matchMedia('(max-width: 720px)').matches
onMounted(() => {
  nav.value = !windowSmall()
  window.addEventListener('keydown', shortcuts)
  window.addEventListener('beforeunload', beforeUnload)
})
onUnmounted(() => {
  disposed = true
  if (!conflict.value) persist()
  window.clearTimeout(timer)
  window.removeEventListener('keydown', shortcuts)
  window.removeEventListener('beforeunload', beforeUnload)
})

async function focusTitle() {
  focusNew = false
  if (windowSmall()) nav.value = false
  await nextTick()
  titleInput.value?.focus()
}

async function newNote() {
  focusNew = true
  if (!route.query.draft || record.value) {
    const failure = await router.push({ name: 'notes', query: { draft: '1', document: documentFilter.value || undefined } })
    if (failure) focusNew = false
  }
  if (!loading.value && focusNew && draft.value) await focusTitle()
}
function resolveConflict(useDraft: boolean) {
  if (!conflict.value) return
  if (useDraft) draft.value = conflict.value.draft
  else clearDraft(draftKey)
  conflict.value = undefined
}

async function remove() {
  if (!record.value || !window.confirm('删除这篇笔记？')) return
  window.clearTimeout(timer)
  try {
    if (request) await request
    window.clearTimeout(timer)
    await api(`/notes/${record.value.id}`, { method: 'DELETE' })
    clearDraft(draftKey)
    draft.value = undefined
    await router.replace({ name: 'notes', query: { document: documentFilter.value || undefined } })
  } catch (cause) { toolError.value = message(cause) }
}

function exportNote() {
  if (!draft.value) return
  const sources = (record.value?.sources ?? []).map((source) => {
    const document = docById.value.get(source.document_id)
    const name = document?.name || '原文档案'
    const label = `第 ${source.page} 页`
    const page = document ? `[${label}](/reader/${source.document_id}?page=${source.page})` : label
    return `- ${name} · ${page}${source.chapter ? ' · ' + source.chapter : ''}\n\n`
      + source.text.split('\n').map((line) => '> ' + line).join('\n')
  })
  const references = sources.length ? '\n\n## 原文引用\n\n' + sources.join('\n\n') : ''
  const url = URL.createObjectURL(new Blob([draft.value.body + references], { type: 'text/markdown;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${draft.value.title.trim().replace(/[\\/:*?"<>|]/g, '-') || '笔记'}.md`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function addTags() {
  if (!draft.value) return
  const incoming = tagInput.value.split(/[,，]/).map((item) => item.trim().slice(0, 24)).filter(Boolean)
  draft.value.tags = [...new Set([...draft.value.tags, ...incoming])].slice(0, 12)
  tagInput.value = ''
  editingTags.value = false
}
function showPdf(documentId: string, source?: NoteSource) {
  if (!docById.value.has(documentId)) return
  pdf.value = { id: documentId, page: source?.page ?? 1, source }
}
function resizeLeft(event: PointerEvent) {
  if (!(event.buttons & 1)) return
  const container = (event.currentTarget as HTMLElement).parentElement
  if (container) navWidth.value = Math.max(220, Math.min(340, event.clientX - container.getBoundingClientRect().left))
}
function resizeKey(event: KeyboardEvent) {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  navWidth.value = Math.min(340, Math.max(220, navWidth.value + (event.key === 'ArrowLeft' ? -12 : 12)))
}

function insertImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  toolError.value = ''
  if (file.size > 24_000 || !/^image\/(png|jpeg|gif|webp)$/.test(file.type)) {
    toolError.value = '请选择不超过 24 KB 的 PNG、JPEG、GIF 或 WebP 图片。'
    return
  }
  const reader = new FileReader()
  const startingNote = draftKey
  reader.onload = () => {
    if (startingNote !== draftKey || typeof reader.result !== 'string') return
    if ((draft.value?.body.length ?? 0) + reader.result.length + 12 > 50_000) {
      toolError.value = '笔记空间不足，无法插入图片。'
      return
    }
    void writer.value?.insert('![', `](${reader.result})`, '图片说明')
  }
  reader.onerror = () => { toolError.value = '无法读取图片。' }
  reader.readAsDataURL(file)
}
</script>

<template>
  <div class="notes-workspace" :class="{ 'notes-focus': focusedWriting && draft }" :style="{ '--notes-width': navWidth + 'px' }">
    <aside v-show="nav" class="notes-nav" aria-label="笔记列表">
      <div class="notes-nav-head">
        <div><h1>笔记</h1>
          <button type="button" class="icon-btn" aria-label="新建笔记" title="新建笔记" @click="newNote"><Plus :size="17" /></button>
          <button type="button" class="icon-btn" aria-label="收起笔记列表" title="收起笔记列表" @click="nav = false"><PanelLeft :size="17" /></button>
        </div>
      </div>
      <div class="notes-nav-controls">
        <label class="input-icon"><Search :size="15" /><input ref="searchField" v-model="search" type="search" maxlength="500" placeholder="搜索笔记标题或正文" aria-label="搜索笔记" /></label>
        <div class="notes-categories" role="group" aria-label="笔记分类">
          <button v-for="item in categories" :key="item.id" type="button" :aria-pressed="category === item.id" @click="category = item.id">{{ item.label }}</button>
        </div>
        <RouterLink v-if="documentFilter" class="text-link" :to="{ name: 'notes' }">清除文档筛选</RouterLink>
        <div class="notes-list-meta">
          <span>{{ visibleNotes.length }} 条笔记</span>
          <select v-if="tags.length" v-model="tag" aria-label="筛选笔记标签">
            <option value="">全部标签</option><option v-for="item in tags" :key="item" :value="item">{{ item }}</option>
          </select>
          <select v-model="sort" aria-label="笔记排序"><option value="recent">最近更新</option><option value="title">按标题</option></select>
        </div>
      </div>
      <div class="notes-nav-list">
        <p v-if="bodySearchState === 'loading'" class="muted" role="status">正在搜索正文…</p>
        <p v-else-if="bodySearchState === 'error'" class="muted" role="status">暂时无法搜索正文。
          <button type="button" class="text-link" @click="searchField?.focus(); bodySearchRetry++">重试</button>
        </p>
        <p v-else-if="!visibleNotes.length && !loading" class="muted">{{ searchTerm || category !== 'all' || tag ? '没有匹配的笔记。' : '在这里浏览你的笔记与文档摘录。' }}</p>
        <RouterLink v-for="item in visibleNotes" :key="item.id" class="notes-entry" :class="{ selected: record?.id === item.id }"
          :aria-current="record?.id === item.id ? 'page' : undefined"
          @click="windowSmall() && (nav = false)"
          :to="{ name: 'notes', query: { id: item.id, document: documentFilter || undefined } }">
          <div class="notes-entry-title"><strong :title="item.title">{{ item.title }}</strong><Star v-if="item.favorite" :size="13" fill="currentColor" /></div>
          <p v-if="item.excerpt">{{ item.excerpt }}</p>
          <div class="notes-entry-meta">
            <span :title="item.document_id ? docById.get(item.document_id)?.name : undefined">{{ item.document_id ? docById.get(item.document_id)?.name ?? '文档笔记' : item.origin === 'personal' ? '独立笔记' : '来源文档已移除' }}</span>
            <time :datetime="item.updated_at">{{ dateLabel(item.updated_at) }}</time>
          </div>
          <div v-if="item.tags.length" class="notes-entry-tags"><span v-for="label in item.tags" :key="label">{{ label }}</span></div>
        </RouterLink>
      </div>
    </aside>
    <div v-show="nav" class="notes-divider" role="separator" tabindex="0" aria-label="调整笔记列表宽度"
      aria-orientation="vertical" :aria-valuenow="navWidth" :aria-valuemin="220" :aria-valuemax="340"
      @pointerdown="($event.currentTarget as HTMLElement).setPointerCapture($event.pointerId)" @pointermove="resizeLeft" @keydown="resizeKey"></div>
    <section class="notes-writing" aria-label="笔记工作区">
      <header class="notes-toolbar">
        <button v-if="!nav" type="button" class="icon-btn" aria-label="展开笔记列表" title="展开笔记列表" @click="nav = true"><PanelLeft :size="17" /></button>
        <h1 v-if="!nav && !draft" class="notes-toolbar-title">笔记</h1>
        <template v-if="draft">
          <label class="notes-mode"><select v-model="mode" aria-label="笔记编辑模式">
            <option value="live">实时编辑</option><option value="source">Markdown 源码</option><option value="split">双栏预览</option>
          </select><ChevronDown :size="13" /></label>
          <div class="notes-format" role="group" aria-label="正文格式">
            <button v-for="format in formats.slice(0, 4)" :key="format.label" type="button" class="icon-btn" :aria-label="format.label" :title="format.label"
              @pointerdown.prevent @click="applyFormat(format)">
              <component :is="format.icon" v-if="format.icon" :size="16" /><span v-else>∑</span>
            </button>
            <details ref="insertMenu" class="file-actions notes-insert-menu" @keydown.esc.stop="dismissInsertMenu" @focusout="closeInsertMenu">
              <summary class="icon-btn" aria-label="更多写作工具" title="更多写作工具" @pointerdown.prevent><Ellipsis :size="18" /></summary>
              <div class="file-action-list">
                <button v-for="format in formats.slice(4)" :key="format.label" type="button" @pointerdown.prevent @click="applyFormat(format)">
                  <component :is="format.icon" v-if="format.icon" :size="15" /><span v-else aria-hidden="true">∑</span>{{ format.label }}
                </button>
                <button type="button" @pointerdown.prevent @click="imageInput?.click()"><Image :size="15" /> 插入图片</button>
              </div>
            </details>
            <input ref="imageInput" type="file" accept="image/png,image/jpeg,image/gif,image/webp" hidden @change="insertImage" />
          </div>
          <div class="notes-tools">
            <button type="button" class="icon-btn notes-focus-toggle" :aria-label="focusedWriting ? '退出专注写作' : '专注写作'"
              :title="focusedWriting ? '退出专注写作' : '专注写作'" :aria-pressed="focusedWriting"
              aria-keyshortcuts="Alt+Shift+F"
              @pointerdown.prevent @click="toggleWritingFocus"><Focus :size="17" /></button>
            <span class="notes-save-state" role="status">
              <template v-if="saveError">保存失败</template>
              <template v-else-if="saving">正在保存…</template>
              <template v-else-if="dirty">待保存</template>
              <template v-else-if="record"><Check :size="14" /> 已保存</template>
            </span>
            <button type="button" class="icon-btn" aria-label="导出 Markdown" title="导出 Markdown" :disabled="!draft.body && !record?.sources.length" @click="exportNote"><Download :size="17" /></button>
            <button v-if="record" type="button" class="icon-btn danger-icon" aria-label="删除笔记" title="删除笔记" @click="remove"><Trash2 :size="16" /></button>
          </div>
        </template>
      </header>

      <div ref="scroll" class="notes-scroll">
        <div v-if="loading" class="notes-empty muted" role="status">正在读取笔记…</div>
        <div v-else-if="loadError" class="notes-empty"><p class="error" role="alert">{{ loadError }}</p><button class="button" @click="load">重新加载</button></div>
        <div v-else-if="!draft" class="notes-empty">
          <span class="notes-empty-icon"><BrandArt kind="notes"><NotebookPen :size="25" /></BrandArt></span>
          <h2>开启一篇笔记</h2><p class="muted">记录阅读心得，或在 PDF 阅读器中摘录原文。</p>
          <button type="button" class="button primary" @click="newNote"><Plus :size="16" /> 新建笔记</button>
        </div>
        <article v-else class="notes-article" :class="{ 'notes-article-split': mode === 'split' }">
          <p v-if="saveError" class="error note-feedback" role="alert">{{ saveError }} <button class="text-link" type="button" @click="save">重试保存</button></p>
          <p v-if="toolError" class="error note-feedback" role="alert">{{ toolError }}</p>
          <div v-if="conflict" class="note-feedback" role="status">
            有一份本地草稿，工作区内的笔记已更新。
            <button class="text-link" type="button" @click="resolveConflict(true)">恢复本地草稿</button>
            <button class="text-link" type="button" @click="resolveConflict(false)">保留工作区版本</button>
          </div>
          <input ref="titleInput" v-model="draft.title" class="notes-title" maxlength="120" aria-label="笔记标题" :title="draft.title" placeholder="无标题笔记" />
          <div class="notes-properties">
            <span v-if="record?.origin === 'assistant'" class="note-kind">包含 AI 生成内容</span>
            <span v-else-if="record?.origin === 'research'" class="note-kind">领域导读</span>
            <span v-else-if="record?.origin === 'excerpt'" class="note-kind">文档摘录</span>
            <RouterLink v-if="linkedDocument" class="notes-property-link" :to="{ name: 'reader', params: { id: linkedDocument.id } }">
              <FileText :size="15" /><span>{{ linkedDocument.name }}</span><ArrowUpRight :size="13" />
            </RouterLink>
            <RouterLink v-if="linkedDocument" class="notes-property-edit" :to="{ name: 'library', query: { document: linkedDocument.id } }"
              aria-label="在资料库查看关联文档" title="在资料库查看关联文档"><FolderOpen :size="15" /></RouterLink>
            <label class="notes-property-edit">
              <span>{{ linkedDocument ? '更换关联' : '关联文档' }}</span>
              <select v-model="draft.document_id" aria-label="关联文档"><option :value="null">无关联文档</option>
                <option v-for="doc in store.documents" :key="doc.id" :value="doc.id">{{ doc.name }}</option></select>
              <ChevronDown :size="12" />
            </label>
            <button v-if="linkedDocument" type="button" class="notes-property-edit" @click="showPdf(linkedDocument.id, record?.sources.find((source) => source.document_id === linkedDocument?.id))">
              <BookOpen :size="15" /> 对照原文
            </button>
            <button type="button" class="notes-property-edit notes-favorite" :aria-pressed="draft.favorite" @click="draft.favorite = !draft.favorite">
              <Star :size="15" :fill="draft.favorite ? 'currentColor' : 'none'" /> 收藏
            </button>
            <time v-if="record" class="notes-updated" :datetime="record.updated_at" title="最后编辑时间">{{ dateLabel(record.updated_at) }}</time>
          </div>
          <div class="notes-tags">
            <button v-for="label in draft.tags" :key="label" type="button" :aria-label="'移除标签 ' + label"
              @click="draft.tags = draft.tags.filter((item) => item !== label)">{{ label }} <span aria-hidden="true">×</span></button>
            <form v-if="editingTags" @submit.prevent="addTags">
              <input v-model="tagInput" maxlength="120" aria-label="笔记标签" placeholder="输入标签，逗号分隔" />
              <button type="submit">添加</button><button type="button" @click="editingTags = false">取消</button>
            </form>
            <button v-else-if="draft.tags.length < 12" type="button" class="notes-add-tag" @click="editingTags = true"><Plus :size="13" /> 添加标签</button>
          </div>
          <NoteWriting ref="writer" v-model="draft.body" :mode="mode" />
          <section v-if="record?.sources.length" class="note-sources" aria-label="原文引用">
            <h2>原文引用</h2>
            <div v-for="source in record.sources" :key="source.id" class="note-source-card">
              <header><span><FileText :size="16" />{{ docById.get(source.document_id)?.name ?? '来源文档已移除' }}</span><span>第 {{ source.page }} 页</span></header>
              <blockquote>{{ source.text }}</blockquote>
              <footer><span>{{ source.chapter }}</span><div v-if="docById.has(source.document_id)">
                <button type="button" class="text-link" @click="showPdf(source.document_id, source)">对照此页</button>
                <RouterLink class="text-link" :to="{ name: 'reader', params: { id: source.document_id }, query: { page: source.page, note: record.id, source: source.id } }">
                  定位原文 <ArrowUpRight :size="14" /></RouterLink>
              </div></footer>
            </div>
          </section>
        </article>
      </div>
    </section>
    <NotePdfPane v-if="pdf && pdfDocument" :document-id="pdf.id" :document-name="pdfDocument.name" :page="pdf.page"
      :source="pdf.source" :note-id="record?.id" @page="pdf && (pdf.page = $event)" @close="pdf = undefined" />
  </div>
</template>

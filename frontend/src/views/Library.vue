<script setup lang="ts">
import { computed, inject, nextTick, onBeforeUnmount, onMounted, onUnmounted, ref, toRefs, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDownWideNarrow, Clock3, Folder, FolderOpen, FolderPlus, LayoutGrid, Library, List, PanelLeftClose, PanelLeftOpen, PanelRight, Search, Star, Tags, X } from 'lucide-vue-next'
import { NModal, useMessage } from 'naive-ui'
import { api, json, message } from '../api'
import type { DocumentRecord, FolderRecord } from '../api'
import { useWorkspace } from '../store'
import LibraryDocumentRow from '../components/LibraryDocumentRow.vue'
import LibraryInspector from '../components/LibraryInspector.vue'
import '../library.css'
import BrandArt from '../components/BrandArt.vue'
import { readingPosition } from '../reading'
import { browserPreference } from '../browserPreferences'

const store = useWorkspace()
const route = useRoute()
const notify = useMessage()
const upload = inject<() => void>('open-upload')!
const { search, tag, collection, order } = toRefs(store.libraryBrowse)
const folderPrefix = 'folder:'
const navBreakpoint = window.matchMedia('(min-width: 1000px)')
const navigationOpen = ref(navBreakpoint.matches)
const navigationToggle = ref<HTMLButtonElement>()
const inspectorToggle = ref<HTMLButtonElement>()
const inspectorPanel = ref<InstanceType<typeof LibraryInspector>>()
const inspectorSetting = browserPreference('doclab-library-inspector', ['open', 'closed'], 'closed')
const inspectorOpen = ref(navBreakpoint.matches && inspectorSetting.value === 'open')
const previewId = ref('')
const dragging = ref<string[]>([])
const dropFolder = ref('')
let detailTrigger: HTMLElement | undefined
const statusError = ref('')
const refreshingStatus = ref(false)
let statusTimer: ReturnType<typeof setTimeout> | undefined
let closed = false
const collections = [
  { id: 'all', label: '全部文档', icon: Library },
  { id: 'recent', label: '最近阅读', icon: Clock3 },
  { id: 'favorites', label: '我的收藏', icon: Star },
  { id: 'unfiled', label: '未分类', icon: FolderOpen },
]
const layout = browserPreference('doclab-library-layout', ['list', 'grid'], 'list')
const fileScroll = ref<HTMLElement>()
const batch = ref<string[]>([])
const searchInput = ref<HTMLInputElement>()
const dialog = ref<'edit' | 'delete' | 'folder' | 'move' | null>(null)
const selected = ref<DocumentRecord>()
const name = ref('')
const tagsText = ref('')
const selectedFolder = ref('')
const error = ref('')
const saving = ref(false)
const pendingFavorites = ref(new Set<string>())
const allTags = computed(() => [...new Set(store.documents.flatMap((doc) => doc.tags))].sort())
const reading = computed(() => new Map(store.documents.map((doc) => [doc.id, readingPosition(doc.id)])))
const sortedFolders = computed(() => [...store.folders].sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true })))
const collectionName = computed(() => collections.find((item) => item.id === collection.value)?.label
  ?? store.folders.find((item) => folderPrefix + item.id === collection.value)?.name ?? '全部文档')
const visible = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  const current = collection.value
  return store.documents.filter((doc) => {
    if (current === 'favorites' && !doc.favorite) return false
    if (current === 'unfiled' && doc.folder_id) return false
    if (current === 'recent' && !reading.value.get(doc.id)?.page) return false
    if (current.startsWith(folderPrefix) && folderPrefix + doc.folder_id !== current) return false
    return (!tag.value || doc.tags.includes(tag.value))
      && (!query || [doc.name, ...doc.tags].some((value) => value.toLocaleLowerCase().includes(query)))
  }).sort((a, b) => {
    if (order.value === 'name') return a.name.localeCompare(b.name, 'zh-CN', { numeric: true })
    if (order.value === 'pages') return b.pages - a.pages
    if (order.value === 'opened') return (reading.value.get(b.id)?.opened ?? 0) - (reading.value.get(a.id)?.opened ?? 0)
      || b.created_at.localeCompare(a.created_at)
    return b.created_at.localeCompare(a.created_at)
  })
})
watch([search, tag, collection, order, layout], () => fileScroll.value?.scrollTo(0, 0))

const batchIds = computed(() => new Set(batch.value))
const checked = computed(() => visible.value.filter((doc) => batchIds.value.has(doc.id)))
const inspected = computed(() => {
  if (checked.value.length === 1) return checked.value[0]
  return visible.value.find((doc) => doc.id === previewId.value)
})

watch(() => route.query.document, (id) => {
  if (route.name !== 'library' || typeof id !== 'string' || !store.documents.some((doc) => doc.id === id)) return
  if (!visible.value.some((doc) => doc.id === id)) clearFilters()
  previewId.value = id
  inspectorOpen.value = true
}, { immediate: true })

watch([() => route.query.folder, () => store.folders], ([id, folders]) => {
  if (route.name !== 'library' || typeof id !== 'string' || !folders.some((folder) => folder.id === id)) return
  clearFilters()
  collection.value = folderPrefix + id
}, { immediate: true })

function clearFilters() {
  search.value = ''
  tag.value = ''
  collection.value = 'all'
  if (order.value === 'opened') order.value = 'recent'
}

async function showDetails(id?: string, trigger?: HTMLElement) {
  if (id) previewId.value = id
  if (id && checked.value.length === 1 && checked.value[0].id !== id) batch.value = []
  detailTrigger = trigger
  inspectorOpen.value = true
  inspectorSetting.value = 'open'
  if (window.matchMedia('(max-width: 1179px)').matches) {
    navigationOpen.value = false
    await nextTick()
    inspectorPanel.value?.focusClose()
  }
}

async function closeDetails() {
  inspectorOpen.value = false
  inspectorSetting.value = 'closed'
  await nextTick()
  if (detailTrigger?.isConnected) detailTrigger.focus()
  else inspectorToggle.value?.focus()
}
const allChecked = computed(() => visible.value.length > 0 && checked.value.length === visible.value.length)
const partialChecked = computed(() => checked.value.length > 0 && !allChecked.value)
const dialogTitle = computed(() => ({ folder: '新建文件夹', edit: '编辑文档', move: '批量移动文档', delete: '删除文档' })[dialog.value ?? 'edit'])

function chooseCollection(id: string) {
  collection.value = id
  order.value = id === 'recent' ? 'opened' : order.value === 'opened' ? 'recent' : order.value
  batch.value = []
  if (!navBreakpoint.matches) {
    navigationOpen.value = false
    navigationToggle.value?.focus()
  }
}

function syncNavigation(event: MediaQueryListEvent) {
  navigationOpen.value = event.matches
}

function selectDocument(id: string, checked: boolean) {
  batch.value = checked ? [...new Set([...batch.value, id])] : batch.value.filter((item) => item !== id)
}

function selectVisible(checked: boolean) {
  const visibleIds = new Set(visible.value.map((doc) => doc.id))
  const hiddenIds = batch.value.filter((id) => !visibleIds.has(id))
  batch.value = checked ? [...hiddenIds, ...visibleIds] : hiddenIds
}

function currentPage(doc: DocumentRecord) {
  const page = reading.value.get(doc.id)?.page
  return page && page <= doc.pages ? page : null
}

async function refreshIndexStates() {
  if (refreshingStatus.value) return
  refreshingStatus.value = true
  clearTimeout(statusTimer)
  try {
    await store.refreshDocuments()
    statusError.value = ''
  } catch {
    statusError.value = '无法刷新索引状态。'
  } finally {
    refreshingStatus.value = false
    if (!closed && store.documents.some(({ index }) => index?.status === 'queued' || index?.status === 'running')) {
      statusTimer = setTimeout(refreshIndexStates, 2000)
    }
  }
}

function changeLayout(value: 'grid' | 'list') {
  layout.value = value
}

async function moveDocuments(ids: string[], folderId: string) {
  const failed = new Set<string>()
  for (const id of ids) {
    try {
      await store.updateDocument(id, { folder_id: folderId || null })
    } catch {
      failed.add(id)
    }
  }
  batch.value = batch.value.filter((id) => !ids.includes(id) || failed.has(id))
  if (failed.size) throw new Error(`已移动 ${ids.length - failed.size} 份，${failed.size} 份失败，可重试。`)
  notify.success(`已移动 ${ids.length} 份文档`)
}

function startDocumentDrag(event: DragEvent, id: string) {
  if (!event.dataTransfer || saving.value) return
  dragging.value = checked.value.some((doc) => doc.id === id) ? checked.value.map((doc) => doc.id) : [id]
  event.dataTransfer.setData('text/plain', 'Noema PDF')
  event.dataTransfer.effectAllowed = 'move'
}
function endDocumentDrag() {
  dragging.value = []
  dropFolder.value = ''
}
function overFolder(event: DragEvent, folder: string) {
  if (!dragging.value.length || saving.value) return
  event.preventDefault()
  dropFolder.value = folder
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
}
async function moveToFolder(event: DragEvent, folder: string) {
  if (!dragging.value.length || saving.value) return
  event.preventDefault()
  const ids = dragging.value
  endDocumentDrag()
  saving.value = true
  try { await moveDocuments(ids, folder) }
  catch (cause) { notify.error(message(cause)) }
  finally { saving.value = false }
}

onMounted(() => {
  navBreakpoint.addEventListener('change', syncNavigation)
  void refreshIndexStates()
  if (route.query.focus !== 'search' && !route.query.document) fileScroll.value?.scrollTo(0, store.libraryBrowse.scrollTop)
})

watch([() => route.query.focus, () => route.query.q, searchInput], ([focus, query, input]) => {
  if (route.name !== 'library' || focus !== 'search' || !input) return
  clearFilters()
  search.value = typeof query === 'string' ? query : ''
  input.focus()
}, { flush: 'post' })

onBeforeUnmount(() => { store.libraryBrowse.scrollTop = fileScroll.value?.scrollTop ?? 0 })
onUnmounted(() => {
  closed = true
  clearTimeout(statusTimer)
  navBreakpoint.removeEventListener('change', syncNavigation)
})

function open(kind: typeof dialog.value, doc?: DocumentRecord) {
  error.value = ''
  selected.value = doc
  name.value = doc?.name || ''
  tagsText.value = doc?.tags.join('，') || ''
  selectedFolder.value = doc?.folder_id || ''
  dialog.value = kind
}

async function favorite(doc: DocumentRecord) {
  if (pendingFavorites.value.has(doc.id)) return
  pendingFavorites.value.add(doc.id)
  try {
    await store.updateDocument(doc.id, { favorite: !doc.favorite })
  } catch (cause) {
    notify.error(message(cause))
  } finally {
    pendingFavorites.value.delete(doc.id)
  }
}

async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    if (dialog.value === 'move') await moveDocuments(checked.value.map((doc) => doc.id), selectedFolder.value)
    if (dialog.value === 'folder') {
      const result = await api<FolderRecord>('/folders', json('POST', { name: name.value.trim() }))
      store.folders.push(result)
      notify.success('已创建文件夹')
    }
    if (selected.value && dialog.value === 'edit') {
      const tags = tagsText.value.split(/[,，]/).map((value) => value.trim()).filter(Boolean)
      if (tags.length > 12 || tags.some((value) => value.length > 32)) throw new Error('最多 12 个标签，每个最多 32 个字符。')
      await store.updateDocument(selected.value.id, { name: name.value.trim(), folder_id: selectedFolder.value || null, tags })
      if (tag.value && !allTags.value.includes(tag.value)) tag.value = ''
      notify.success('已保存文档信息')
    }
    if (selected.value && dialog.value === 'delete') {
      await store.removeDocument(selected.value.id)
      if (tag.value && !allTags.value.includes(tag.value)) tag.value = ''
      notify.success('已删除文档')
    }
    dialog.value = null
  } catch (cause) {
    error.value = message(cause)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="page library-page">
    <div class="library-browser" :class="{ 'library-nav-open': navigationOpen, 'library-inspector-open': inspectorOpen }"
      @keydown.esc="inspectorOpen && closeDetails()">
      <aside id="library-navigation" v-show="navigationOpen" class="library-navigation">
        <nav aria-label="资料库分类">
          <button v-for="item in collections" :key="item.id" type="button" :aria-pressed="collection === item.id" @click="chooseCollection(item.id)">
            <component :is="item.icon" :size="16" /><span>{{ item.label }}</span>
          </button>
          <div v-if="sortedFolders.length" class="library-folder-group">
            <h2>文件夹</h2>
            <button v-for="group in sortedFolders" :key="group.id" type="button" :title="group.name"
              :class="{ 'library-folder-target': dropFolder === group.id }"
              :aria-pressed="collection === folderPrefix + group.id" @click="chooseCollection(folderPrefix + group.id)"
              @dragover="overFolder($event, group.id)" @dragleave="dropFolder = ''" @drop="moveToFolder($event, group.id)">
              <Folder :size="16" /><span>{{ group.name }}</span>
            </button>
          </div>
          <div v-if="allTags.length" class="library-folder-group">
            <h2>标签</h2>
            <button v-for="item in allTags" :key="item" type="button" :title="item" :aria-pressed="tag === item"
              @click="tag = tag === item ? '' : item; !navBreakpoint.matches && (navigationOpen = false)">
              <Tags :size="14" /><span>{{ item }}</span>
            </button>
          </div>
        </nav>
      </aside>
      <section class="library-content" aria-labelledby="library-current">
        <div class="library-controls-head">
          <div class="library-location">
            <button ref="navigationToggle" type="button" class="icon-btn" aria-controls="library-navigation" :aria-expanded="navigationOpen"
              :aria-label="navigationOpen ? '收起文档分类' : '展开文档分类'" :title="navigationOpen ? '收起文档分类' : '展开文档分类'" @click="navigationOpen = !navigationOpen">
              <component :is="navigationOpen ? PanelLeftClose : PanelLeftOpen" :size="17" />
            </button>
            <h2 id="library-current" :title="collectionName">{{ collectionName }}</h2><span>{{ visible.length }} 份文档</span>
            <div class="library-location-actions">
              <button class="icon-btn" type="button" aria-label="新建文件夹" title="新建文件夹" @click="open('folder')"><FolderPlus :size="17" /></button>
              <button ref="inspectorToggle" class="icon-btn" type="button" :aria-expanded="inspectorOpen"
                :aria-label="inspectorOpen ? '收起文档详情' : '展开文档详情'" :title="inspectorOpen ? '收起文档详情' : '展开文档详情'"
                @click="inspectorOpen ? closeDetails() : showDetails()"><PanelRight :size="17" /></button>
            </div>
          </div>
          <div class="library-toolbar" aria-label="资料库工具">
            <label class="input-icon library-search"><Search :size="16" />
              <input id="library-search" ref="searchInput" v-model="search" type="search" placeholder="搜索文件名或标签" aria-label="搜索文件名或标签" />
            </label>
            <div class="library-controls">
              <label class="library-select" title="筛选标签"><Tags :size="15" /><select v-model="tag" aria-label="筛选标签">
                <option value="">全部标签</option><option v-for="item in allTags" :key="item">{{ item }}</option>
              </select></label>
              <label class="library-select" title="排序"><ArrowDownWideNarrow :size="15" /><select v-model="order" aria-label="排序">
                <option value="recent">最近上传</option><option value="opened">最近阅读</option><option value="name">按文件名</option><option value="pages">页数从多到少</option>
              </select></label>
              <div class="view-switch" role="group" aria-label="文档视图">
                <button class="icon-btn" type="button" aria-label="列表视图" title="列表视图" :aria-pressed="layout === 'list'" @click="changeLayout('list')"><List :size="17" /></button>
                <button class="icon-btn" type="button" aria-label="网格视图" title="网格视图" :aria-pressed="layout === 'grid'" @click="changeLayout('grid')"><LayoutGrid :size="16" /></button>
              </div>
            </div>
          </div>
          <p v-if="statusError" class="library-status-error" role="status">{{ statusError }} <button type="button" class="text-link" :disabled="refreshingStatus" @click="refreshIndexStates">重试</button></p>
        </div>
        <div ref="fileScroll" class="library-file-scroll" tabindex="0" role="region" aria-label="文档列表区域">
          <div v-if="visible.length" class="library-results" :class="layout === 'grid' ? 'document-grid' : 'document-list'">
            <div class="library-selection-bar">
              <label><input type="checkbox" class="library-checkbox" aria-label="选择当前结果" :checked="allChecked" :indeterminate.prop="partialChecked"
                @change="selectVisible(($event.target as HTMLInputElement).checked)" />
                <span v-if="checked.length" aria-live="polite">已选 {{ checked.length }} 份</span>
                <span v-else>{{ layout === 'list' ? '名称' : '选择当前结果' }}</span>
              </label>
              <div v-if="checked.length" class="library-batch">
                <button type="button" class="button" @click="open('move')">移动到文件夹</button>
                <button type="button" class="icon-btn" aria-label="清除选择" @click="batch = []"><X :size="16" /></button>
              </div>
              <span v-else-if="layout === 'list'" class="library-state-heading">阅读与索引</span>
            </div>
            <ul class="library-items" aria-label="文件列表">
              <LibraryDocumentRow v-for="doc in visible" :key="doc.id" :doc="doc" :page="currentPage(doc)"
                :checked="batchIds.has(doc.id)" :inspecting="inspectorOpen && checked.length < 2 && inspected?.id === doc.id" :saving-favorite="pendingFavorites.has(doc.id)" :active-tag="tag"
                @details="showDetails(doc.id, $event)" @drag="startDocumentDrag($event, doc.id)" @drag-end="endDocumentDrag"
                @select="selectDocument(doc.id, $event)" @favorite="favorite(doc)" @edit="open('edit', doc)"
                @remove="open('delete', doc)" @tag="tag = tag === $event ? '' : $event" />
            </ul>
          </div>
          <div v-else class="empty library-empty">
            <span class="empty-icon library-empty-art"><BrandArt kind="index"><FolderOpen :size="23" /></BrandArt></span>
            <strong>{{ !store.documents.length ? '还没有文档' : search || tag ? '没有符合条件的文档' : `「${collectionName}」暂无文档` }}</strong>
            <button v-if="!store.documents.length" class="button primary" type="button" @click="upload()">上传第一份 PDF</button>
            <button v-else-if="search || tag" class="button" type="button" @click="search = ''; tag = ''">清除筛选</button>
            <button v-else-if="collection !== 'all'" class="button" type="button" @click="chooseCollection('all')">查看全部文档</button>
          </div>
        </div>
      </section>
      <LibraryInspector v-if="inspectorOpen" ref="inspectorPanel" :doc="inspected" :page="inspected ? currentPage(inspected) : null"
        :opened="inspected ? reading.get(inspected.id)?.opened ?? 0 : 0"
        :folder="store.folders.find((folder) => folder.id === inspected?.folder_id)?.name"
        :batch-count="checked.length" :saving-favorite="Boolean(inspected && pendingFavorites.has(inspected.id))"
        @close="closeDetails" @favorite="inspected && favorite(inspected)" @move="open('move')" @clear="batch = []" />
    </div>
    <NModal :show="Boolean(dialog)" :mask-closable="!saving" :close-on-esc="!saving" @update:show="!$event && (dialog = null)">
      <div class="modal card" role="dialog" aria-modal="true" aria-labelledby="library-dialog-title">
        <form class="modal-form" @submit.prevent="save">
          <div class="section-head">
            <h2 id="library-dialog-title">{{ dialogTitle }}</h2>
            <button type="button" class="icon-btn" aria-label="关闭" :disabled="saving" @click="dialog = null"><X :size="20" /></button>
          </div>
          <label v-if="dialog === 'edit' || dialog === 'folder'" class="field">{{ dialog === 'folder' ? '文件夹名称' : '文件名' }}<input v-model="name" required :maxlength="dialog === 'folder' ? 60 : 180" /></label>
          <template v-if="dialog === 'edit' || dialog === 'move'">
            <label class="field">文件夹<select v-model="selectedFolder" aria-label="文件夹"><option value="">未分类</option><option v-for="group in store.folders" :key="group.id" :value="group.id">{{ group.name }}</option></select></label>
            <label v-if="dialog === 'edit'" class="field">标签<input v-model="tagsText" maxlength="400" placeholder="用逗号分隔多个标签" /></label>
          </template>
          <template v-if="dialog === 'delete'">
            <p>将永久删除「{{ selected?.name }}」的 PDF 原件、索引和研究会话。</p>
            <p class="muted">已保存的笔记正文和处理产物会保留。笔记中的引用将无法打开这份原文。</p>
          </template>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div class="dialog-actions"><button type="button" class="button" :disabled="saving" @click="dialog = null">取消</button><button class="button" :class="dialog === 'delete' ? 'danger' : 'primary'" :disabled="saving">{{ saving ? '正在保存…' : dialog === 'delete' ? '确认删除' : '保存' }}</button></div>
        </form>
      </div>
    </NModal>
  </div>
</template>

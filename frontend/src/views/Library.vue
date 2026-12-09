<script setup lang="ts">
import { computed, inject, nextTick, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Download, FolderOpen, FolderPlus, LayoutGrid, List, Pencil, Search, Star, Trash2, X } from 'lucide-vue-next'
import { NModal, useMessage } from 'naive-ui'
import { api, dateLabel, fileUrl, json, message, sizeLabel } from '../api'
import type { DocumentRecord, FolderRecord } from '../api'
import { useWorkspace } from '../store'
import DocumentCover from '../components/DocumentCover.vue'

const store = useWorkspace()
const route = useRoute()
const notify = useMessage()
const upload = inject<() => void>('open-upload')!
const search = ref('')
const folder = ref('')
const tag = ref('')
const favorites = ref(false)
const order = ref('recent')
const layout = ref(localStorage.getItem('doclab-library-layout') === 'grid' ? 'grid' : 'list')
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
const visible = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  return store.documents.filter((doc) => (!folder.value || doc.folder_id === folder.value)
    && (!tag.value || doc.tags.includes(tag.value)) && (!favorites.value || doc.favorite)
    && (!query || [doc.name, ...doc.tags].some((value) => value.toLocaleLowerCase().includes(query))))
    .sort((a, b) => order.value === 'name' ? a.name.localeCompare(b.name, 'zh-CN', { numeric: true })
      : order.value === 'pages' ? b.pages - a.pages : b.created_at.localeCompare(a.created_at))
})
const checked = computed(() => visible.value.filter((doc) => batch.value.includes(doc.id)))
const dialogTitle = computed(() => ({ folder: '新建文件夹', edit: '编辑文档', move: '批量移动文档', delete: '删除文档' })[dialog.value ?? 'edit'])

function changeLayout(value: 'grid' | 'list') {
  layout.value = value
  localStorage.setItem('doclab-library-layout', value)
}

async function moveSelected() {
  const ids = checked.value.map((doc) => doc.id)
  const failed = new Set<string>()
  for (const id of ids) {
    try {
      await store.updateDocument(id, { folder_id: selectedFolder.value || null })
    } catch {
      failed.add(id)
    }
  }
  batch.value = batch.value.filter((id) => !ids.includes(id) || failed.has(id))
  if (failed.size) throw new Error(`已移动 ${ids.length - failed.size} 份，${failed.size} 份失败，可重试。`)
  notify.success(`已移动 ${ids.length} 份文档`)
}

onMounted(async () => {
  if (route.query.focus === 'search') {
    await nextTick()
    searchInput.value?.focus()
  }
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
    if (dialog.value === 'move') await moveSelected()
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
  <div class="page">
    <div class="page-head"><div><h1>文档库</h1></div>
      <button class="button" @click="open('folder')"><FolderPlus :size="17" /> 新建文件夹</button>
    </div>
    <div class="library-filter">
      <label class="input-icon"><Search :size="17" /><input id="library-search" ref="searchInput" v-model="search" type="search" placeholder="搜索文件名或标签" aria-label="搜索文件名或标签" /></label>
      <select v-model="folder" aria-label="筛选文件夹"><option value="">所有文件夹</option><option v-for="group in store.folders" :key="group.id" :value="group.id">{{ group.name }}</option></select>
      <select v-model="tag" aria-label="筛选标签"><option value="">所有标签</option><option v-for="item in allTags" :key="item">{{ item }}</option></select>
      <button class="button" :class="{ selected: favorites }" :aria-pressed="favorites" @click="favorites = !favorites"><Star :size="16" /> 收藏</button>
    </div>
    <div class="library-toolbar">
      <span class="muted">{{ visible.length }} 份文档</span>
      <div v-if="checked.length" class="library-batch">
        <span aria-live="polite">已选 {{ checked.length }} 份</span>
        <button class="button" @click="open('move')">移动到文件夹</button>
        <button class="icon-btn" aria-label="清除选择" @click="batch = []"><X :size="16" /></button>
      </div>
      <select v-model="order" aria-label="排序"><option value="recent">最近上传</option><option value="name">按文件名</option><option value="pages">页数从多到少</option></select>
      <div class="view-switch" role="group" aria-label="文档视图">
        <button class="icon-btn" aria-label="列表视图" title="列表视图" :aria-pressed="layout === 'list'" @click="changeLayout('list')"><List :size="17" /></button>
        <button class="icon-btn" aria-label="网格视图" title="网格视图" :aria-pressed="layout === 'grid'" @click="changeLayout('grid')"><LayoutGrid :size="16" /></button>
      </div>
    </div>
    <div class="library-results" :class="layout === 'grid' && visible.length ? 'document-grid' : 'document-list'">
      <div v-if="visible.length && layout === 'list'" class="list-heading"><span>文件名</span><span>文件大小</span><span>上传时间</span><span>操作</span></div>
      <div v-if="!visible.length" class="empty">
        <span class="empty-icon"><FolderOpen :size="25" /></span>
        <strong>{{ store.documents.length ? '没有符合条件的文档' : '还没有文档' }}</strong>
        <button v-if="!store.documents.length" class="button primary" @click="upload()">上传第一份 PDF</button>
        <button v-else class="button" @click="search = ''; folder = ''; tag = ''; favorites = false">清除筛选</button>
      </div>
      <div v-for="doc in visible" :key="doc.id" class="list-row">
        <div class="file-cell">
          <input v-model="batch" :value="doc.id" type="checkbox" :aria-label="'选择 ' + doc.name" />
          <RouterLink class="library-cover" :to="{ name: 'reader', params: { id: doc.id } }" :aria-label="`打开 ${doc.name} 的封面`"><DocumentCover :id="doc.id" /></RouterLink>
          <div class="library-file-info">
            <RouterLink class="doc-name" :title="doc.name" :to="{ name: 'reader', params: { id: doc.id } }">{{ doc.name }}</RouterLink>
            <div class="metadata"><span>{{ doc.pages }} 页</span><span v-if="doc.folder_id">{{ store.folders.find((group) => group.id === doc.folder_id)?.name }}</span><button v-for="value in doc.tags" :key="value" class="tag" @click="tag = value">{{ value }}</button></div>
          </div>
        </div>
        <span class="muted file-size">{{ sizeLabel(doc.size) }}</span>
        <span class="muted file-date">{{ dateLabel(doc.created_at) }}</span>
        <div class="row-actions">
          <button class="icon-btn" :class="{ starred: doc.favorite }" :title="doc.favorite ? '取消收藏' : '收藏'"
            :aria-label="(doc.favorite ? '取消收藏 ' : '收藏 ') + doc.name" :disabled="pendingFavorites.has(doc.id)" @click="favorite(doc)"><Star :size="17" :fill="doc.favorite ? 'currentColor' : 'none'" /></button>
          <button class="icon-btn" title="编辑" :aria-label="'编辑 ' + doc.name" @click="open('edit', doc)"><Pencil :size="16" /></button>
          <a class="icon-btn" title="下载" :aria-label="'下载 ' + doc.name" download :href="fileUrl(doc.id, true)"><Download :size="17" /></a>
          <button class="icon-btn danger-icon" title="删除" :aria-label="'删除 ' + doc.name" @click="open('delete', doc)"><Trash2 :size="17" /></button>
        </div>
      </div>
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
          <p v-if="dialog === 'delete'">将永久删除「{{ selected?.name }}」及其文档库记录。</p>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <div class="dialog-actions"><button type="button" class="button" :disabled="saving" @click="dialog = null">取消</button><button class="button" :class="dialog === 'delete' ? 'danger' : 'primary'" :disabled="saving">{{ saving ? '正在保存…' : dialog === 'delete' ? '确认删除' : '保存' }}</button></div>
        </form>
      </div>
    </NModal>
  </div>
</template>

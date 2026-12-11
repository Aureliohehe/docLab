<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download, Ellipsis, Pencil, Star, Trash2 } from 'lucide-vue-next'
import { dateLabel, fileUrl, sizeLabel } from '../api'
import type { DocumentRecord } from '../api'
import DocumentCover from './DocumentCover.vue'
import DocumentIndexStatus from './DocumentIndexStatus.vue'

const props = defineProps<{ doc: DocumentRecord; page: number | null; checked: boolean; savingFavorite: boolean; activeTag: string; inspecting: boolean }>()
const emit = defineEmits<{ select: [checked: boolean]; favorite: []; edit: []; remove: []; tag: [name: string]; details: [trigger: HTMLElement]; drag: [event: DragEvent]; dragEnd: [] }>()
const reader = computed(() => ({ name: 'reader', params: { id: props.doc.id } }))
const details = ref<HTMLButtonElement>()
function inspectRow(event: MouseEvent) {
  if (details.value && !(event.target as Element).closest('button, a, input, summary, label, details')) {
    emit('details', details.value)
  }
}
const download = computed(() => fileUrl(props.doc.id, true))
function closeOutside(event: FocusEvent) {
  const menu = event.currentTarget as HTMLDetailsElement
  if (!menu.contains(event.relatedTarget as Node | null)) menu.open = false
}

function closeMenu(element: Element | null) {
  const menu = element?.closest('details')
  if (!menu) return
  menu.open = false
  menu.querySelector('summary')?.focus()
}

function edit(event: MouseEvent) {
  closeMenu(event.currentTarget as Element)
  emit('edit')
}

function remove(event: MouseEvent) {
  closeMenu(event.currentTarget as Element)
  emit('remove')
}
</script>

<template>
  <li class="library-document" :class="{ 'document-selected': checked, 'document-inspecting': inspecting }" @click="inspectRow">
    <input class="library-checkbox" type="checkbox" :checked="checked" :aria-label="'选择 ' + doc.name"
      @change="emit('select', ($event.target as HTMLInputElement).checked)" />
    <div class="library-file-core">
      <button ref="details" type="button" class="library-cover" :aria-label="'查看详情 ' + doc.name"
        :aria-expanded="inspecting" title="查看文档详情；也可拖到文件夹" draggable="true"
        @dragstart="emit('drag', $event)" @dragend="emit('dragEnd')" @click="details && emit('details', details)">
        <DocumentCover :id="doc.id" />
      </button>
      <div class="library-file-info">
        <RouterLink class="doc-name library-file-name" :title="doc.name" translate="no" :to="reader">{{ doc.name }}</RouterLink>
        <div class="library-file-meta">
          <span>PDF · {{ doc.pages }} 页 · {{ sizeLabel(doc.size) }}</span>
          <span v-for="value in doc.tags.slice(0, 2)" :key="value" class="library-tag">
            <button type="button" :aria-pressed="activeTag === value" :title="value" @click="emit('tag', value)">{{ value }}</button>
          </span>
          <span v-if="doc.tags.length > 2" class="library-more-tags" :title="doc.tags.slice(2).join('、')">+{{ doc.tags.length - 2 }}</span>
        </div>
      </div>
    </div>
    <div class="library-row-state">
      <RouterLink v-if="page" class="library-position" :to="{ ...reader, query: { page } }"
        title="上次打开的位置" :aria-label="`继续阅读 ${doc.name}，第 ${page} / ${doc.pages} 页`">
        第 {{ page }} / {{ doc.pages }} 页
        <span class="library-position-track" aria-hidden="true"><i :style="{ inlineSize: `${page / doc.pages * 100}%` }"></i></span>
      </RouterLink>
      <span v-else class="library-unread">未阅读</span>
      <DocumentIndexStatus :index="doc.index" />
      <time class="library-uploaded" :datetime="doc.created_at" title="上传时间">{{ dateLabel(doc.created_at) }}</time>
    </div>
    <div class="library-row-actions">
      <div class="library-quick-actions">
        <button class="icon-btn" type="button" title="快速编辑文档" :aria-label="'快速编辑 ' + doc.name" @click="emit('edit')"><Pencil :size="16" /></button>
        <a class="icon-btn" title="快速下载原件" :aria-label="'快速下载 ' + doc.name" download :href="download"><Download :size="16" /></a>
      </div>
      <button class="icon-btn" :class="{ 'library-starred': doc.favorite }" type="button" :title="doc.favorite ? '取消收藏' : '收藏'"
        :aria-label="(doc.favorite ? '取消收藏 ' : '收藏 ') + doc.name" :aria-pressed="doc.favorite" :disabled="savingFavorite" @click="emit('favorite')"><Star :size="17" :fill="doc.favorite ? 'currentColor' : 'none'" /></button>
      <details class="file-actions" @focusout="closeOutside" @keydown.esc.prevent.stop="closeMenu($event.currentTarget as Element)">
        <summary class="icon-btn" :aria-label="'更多操作 ' + doc.name" title="更多操作"><Ellipsis :size="18" /></summary>
        <div class="file-action-list">
          <button type="button" :aria-label="'编辑文档 ' + doc.name" @click="edit"><Pencil :size="15" /> 编辑文档</button>
          <a :href="download" :aria-label="'下载原件 ' + doc.name" download><Download :size="15" /> 下载原件</a>
          <button type="button" class="library-danger" :aria-label="'删除文档 ' + doc.name" @click="remove"><Trash2 :size="15" /> 删除文档</button>
        </div>
      </details>
    </div>
  </li>
</template>

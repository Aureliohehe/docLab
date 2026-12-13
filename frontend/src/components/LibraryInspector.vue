<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, BookOpen, FileText, Plus, Sparkles, Star, Wrench, X } from 'lucide-vue-next'
import { api, dateLabel, sizeLabel } from '../api'
import type { DocumentRecord, NoteSummary } from '../api'
import DocumentCover from './DocumentCover.vue'
import DocumentIndexStatus from './DocumentIndexStatus.vue'

const props = defineProps<{ doc?: DocumentRecord; page: number | null; opened: number; folder?: string; batchCount: number; savingFavorite: boolean }>()
const emit = defineEmits<{ close: []; favorite: []; move: []; clear: [] }>()
const notes = ref<NoteSummary[]>([])
const phase = ref<'loading' | 'ready' | 'error'>('loading')
const reload = ref(0)
const closeButton = ref<HTMLButtonElement>()
defineExpose({ focusClose: () => closeButton.value?.focus() })
const id = computed(() => props.batchCount > 1 ? undefined : props.doc?.id)
const reader = computed(() => ({ name: 'reader', params: { id: id.value } }))

watch([id, reload], async ([document], _, onCleanup) => {
  notes.value = []
  if (!document) return
  phase.value = 'loading'
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  try {
    const list = await api<NoteSummary[]>('/notes?document_id=' + encodeURIComponent(document), { signal: controller.signal })
    if (controller.signal.aborted) return
    notes.value = list
    phase.value = 'ready'
  } catch {
    if (!controller.signal.aborted) phase.value = 'error'
  }
}, { immediate: true })
</script>

<template>
  <aside id="library-inspector" class="library-inspector" aria-label="文档详情" @keydown.esc.stop="emit('close')">
    <header class="library-inspector-head">
      <h2>文档详情</h2>
      <button ref="closeButton" class="icon-btn" type="button" aria-label="关闭文档详情" title="关闭文档详情" @click="emit('close')"><X :size="17" /></button>
    </header>
    <div class="library-inspector-scroll">
      <section v-if="batchCount > 1" class="library-inspector-empty">
        <FileText :size="23" aria-hidden="true" />
        <p>已选择 {{ batchCount }} 份文档</p>
        <button class="button" type="button" @click="emit('move')">移动所选文档</button>
        <button class="text-link" type="button" @click="emit('clear')">取消当前勾选</button>
      </section>
      <p v-else-if="!doc" class="library-inspector-empty muted">选择一份文档查看详情与关联笔记。</p>
      <template v-else>
        <figure class="library-inspector-preview">
          <DocumentCover :id="doc.id" :page="page ?? 1" />
          <figcaption>{{ page ? `上次读到第 ${page} 页` : '文档首页' }}</figcaption>
        </figure>
        <div class="library-inspector-title">
          <h3 :title="doc.name" translate="no">{{ doc.name }}</h3>
          <button type="button" class="icon-btn" :aria-pressed="doc.favorite" :disabled="savingFavorite"
            :aria-label="doc.favorite ? '取消收藏当前文档' : '收藏当前文档'" @click="emit('favorite')">
            <Star :size="17" :fill="doc.favorite ? 'currentColor' : 'none'" />
          </button>
        </div>
        <div class="library-inspector-actions">
          <RouterLink class="button primary" :to="{ ...reader, query: page ? { page } : undefined }">
            <BookOpen :size="15" /> {{ page ? '继续阅读' : '打开文档' }}
          </RouterLink>
          <RouterLink class="button" :to="{ ...reader, query: { assistant: 'question', page: page ?? undefined } }">
            <Sparkles :size="15" /> 研究助手
          </RouterLink>
          <RouterLink class="button" :to="{ name: 'tools', query: { document: doc.id } }">
            <Wrench :size="15" /> 处理 PDF
          </RouterLink>
        </div>
        <dl class="library-inspector-facts">
          <div><dt>文件</dt><dd>PDF · {{ doc.pages }} 页 · {{ sizeLabel(doc.size) }}</dd></div>
          <div><dt>阅读位置</dt><dd>{{ page ? `第 ${page} / ${doc.pages} 页` : '未阅读' }}</dd></div>
          <div><dt>索引</dt><dd><DocumentIndexStatus :index="doc.index" /></dd></div>
          <div><dt>文件夹</dt><dd>{{ folder ?? '未分类' }}</dd></div>
          <div v-if="doc.tags.length"><dt>标签</dt><dd>{{ doc.tags.join('、') }}</dd></div>
          <div><dt>上传时间</dt><dd><time :datetime="doc.created_at">{{ dateLabel(doc.created_at) }}</time></dd></div>
          <div v-if="opened"><dt>最近访问</dt><dd><time :datetime="new Date(opened).toISOString()">{{ dateLabel(new Date(opened).toISOString()) }}</time></dd></div>
        </dl>
        <section class="library-linked-notes" aria-labelledby="library-linked-title">
          <header>
            <h3 id="library-linked-title">关联笔记</h3>
            <RouterLink class="icon-btn" :to="{ name: 'notes', query: { draft: '1', document: doc.id } }"
              aria-label="创建关联笔记" title="创建关联笔记"><Plus :size="17" /></RouterLink>
          </header>
          <p v-if="phase === 'loading'" class="muted" role="status">正在读取关联笔记…</p>
          <p v-else-if="phase === 'error'" class="muted" role="status">无法读取关联笔记。<button class="text-link" type="button" @click="reload++">重试</button></p>
          <p v-else-if="!notes.length" class="muted">这份文档还没有关联笔记。</p>
          <ul v-else>
            <li v-for="note in notes.slice(0, 4)" :key="note.id">
              <RouterLink :to="{ name: 'notes', query: { id: note.id, document: doc.id } }">
                <span :title="note.title">{{ note.title }}</span><ArrowUpRight :size="13" aria-hidden="true" />
              </RouterLink>
            </li>
          </ul>
          <RouterLink v-if="notes.length > 4" class="text-link" :to="{ name: 'notes', query: { document: doc.id } }">查看全部 {{ notes.length }} 条</RouterLink>
        </section>
      </template>
    </div>
  </aside>
</template>

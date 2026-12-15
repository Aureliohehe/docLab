<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, FileUp, FolderOpen, History, X } from 'lucide-vue-next'
import { dateLabel } from '../api'
import type { DocumentRecord, Operation } from '../api'
import { conversions, operations, outputFormats, pageOperations, tools } from '../tools'
import { useWorkspace } from '../store'
import ToolWorkspace from '../components/ToolWorkspace.vue'
import ToolLibraryPicker from '../components/ToolLibraryPicker.vue'
import UploadDialog from '../components/UploadDialog.vue'
import DocumentCover from '../components/DocumentCover.vue'
import BrandArt from '../components/BrandArt.vue'
import TaskStatus from '../components/TaskStatus.vue'
import type { BrandIllustration } from '../brand'
import '../toolWorkspace.css'

const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const operation = computed(() => operations.find((item) => item === route.query.op))
const workspaceKey = computed(() => JSON.stringify([operation.value, route.query.document, route.query.task]))
const libraryOpen = ref(false)
const uploading = ref(false)
const selected = computed(() => store.documents.find((doc) => doc.id === route.query.document))
const recentTasks = computed(() => store.tasks.flatMap((task) =>
  task.operation === 'index' || task.operation === 'ocr' || task.operation === 'research' ? [] : [{ task, operation: task.operation }]
).slice(0, 3))

const toolArt: Partial<Record<Operation, BrandIllustration>> = {
  merge: 'merge', split: 'split', rotate: 'rotate', extract: 'extract',
}

function selectDocument(id?: string) {
  libraryOpen.value = false
  void router.replace({ name: 'tools', query: { document: id } })
}

function selectUpload(document: DocumentRecord) {
  store.rememberDocument(document)
  selectDocument(document.id)
}

function toolLink(op: Operation) {
  return { name: 'tools', query: { op, document: selected.value?.id } }
}
</script>

<template>
  <ToolWorkspace v-if="operation" :key="workspaceKey" :operation="operation" />
  <div v-else class="page document-studio tool-center">
    <div class="page-head tool-page-head">
      <div><h1>工具</h1><p>整理 PDF 页面，或将文档转换为可继续使用的内容。</p></div>
    </div>

    <section class="studio-source" aria-labelledby="studio-source-title">
      <span class="studio-source-cover">
        <DocumentCover v-if="selected" :id="selected.id" />
        <FolderOpen v-else :size="22" aria-hidden="true" />
      </span>
      <div class="studio-source-copy" aria-live="polite">
        <h2 id="studio-source-title" :title="selected?.name">{{ selected?.name ?? '从一份 PDF 开始' }}</h2>
        <p>{{ selected ? `${selected.pages} 页 · 下方工具会使用这份 PDF` : '先选文档，再选择要进行的操作。' }}</p>
      </div>
      <div class="studio-source-actions">
        <button v-if="selected" type="button" class="icon-btn" aria-label="清除所选文档" title="清除所选文档" @click="selectDocument()"><X :size="17" /></button>
        <button type="button" class="button" @click="libraryOpen = true"><FolderOpen :size="15" /> {{ selected ? '更换文档' : '从资料库选择' }}</button>
        <button type="button" class="button" @click="uploading = true"><FileUp :size="15" /> 导入 PDF</button>
      </div>
    </section>

    <section class="tool-collection" aria-labelledby="studio-page-tools">
      <h2 id="studio-page-tools">页面管理</h2>
      <div class="tool-card-grid">
        <RouterLink v-for="op in pageOperations" :key="op" class="tool-card" :to="toolLink(op)">
          <span class="tool-illustration"><BrandArt v-if="toolArt[op]" :kind="toolArt[op]" /></span>
          <div class="tool-card-copy"><h3>{{ tools[op].name }}</h3><p>{{ tools[op].description }}</p></div>
          <ArrowRight class="tool-card-arrow" :size="16" aria-hidden="true" />
        </RouterLink>
      </div>
    </section>

    <div class="studio-secondary" :class="{ 'studio-with-history': recentTasks.length }">
      <section class="tool-collection" aria-labelledby="studio-conversions">
        <h2 id="studio-conversions">格式转换</h2>
        <ul class="studio-conversions">
          <li v-for="op in conversions" :key="op">
            <RouterLink class="studio-conversion" :to="toolLink(op)">
              <span class="studio-conversion-symbol"><component :is="tools[op].icon" :size="19" aria-hidden="true" /></span>
              <span class="studio-conversion-copy"><strong>{{ tools[op].name }}</strong><small>{{ tools[op].description }}</small></span>
              <span class="studio-format" aria-hidden="true">PDF <ArrowRight :size="12" /> {{ outputFormats[op] }}</span>
              <ArrowRight class="studio-conversion-arrow" :size="15" aria-hidden="true" />
            </RouterLink>
          </li>
        </ul>
      </section>

      <section v-if="recentTasks.length" class="tool-collection" aria-labelledby="studio-history">
        <div class="studio-section-head">
          <h2 id="studio-history">最近处理</h2>
          <RouterLink class="studio-history-link" :to="{ name: 'tasks' }"><History :size="14" /> 全部活动</RouterLink>
        </div>
        <ul class="studio-history">
          <li v-for="{ task, operation: op } in recentTasks" :key="task.id">
            <RouterLink :to="task.status === 'succeeded'
              ? { name: 'tools', query: { op, task: task.id, document: task.source_ids } }
              : { name: 'tasks', query: { selected: task.id } }">
              <span><strong>{{ tools[op].name }}</strong><time :datetime="task.created_at">{{ dateLabel(task.created_at) }}</time></span>
              <TaskStatus :status="task.status" />
            </RouterLink>
          </li>
        </ul>
      </section>
    </div>

    <ToolLibraryPicker v-if="libraryOpen" :multiple="false" :exclude="[]" :limit="1"
      @close="libraryOpen = false" @add="selectDocument($event[0])" />
    <UploadDialog v-model:open="uploading" @uploaded="selectUpload" />
  </div>
</template>

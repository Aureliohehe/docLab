<script setup lang="ts">
import { computed, inject, onMounted, ref } from 'vue'
import { ArrowRight, Download, Ellipsis, FileUp, Languages, ListChecks, MessageSquare, Text } from 'lucide-vue-next'
import { api, dateLabel, fileUrl } from '../api'
import { useWorkspace } from '../store'
import { pageOperations, tools } from '../tools'
import { readingPosition } from '../reading'
import { useTaskPolling } from '../taskPolling'
import DocumentCover from '../components/DocumentCover.vue'
import TaskItem from '../components/TaskItem.vue'

const store = useWorkspace()
const upload = inject<(file?: File) => void>('open-upload')!
const dragging = ref(false)
const model = ref<{ available: boolean }>()
const recent = computed(() => store.documents.map((doc) => {
  const { opened, page } = readingPosition(doc.id)
  return { ...doc, opened, page: page && page <= doc.pages ? page : null, date: opened ? new Date(opened).toISOString() : doc.created_at }
}).sort((a, b) => b.opened - a.opened || Number(Boolean(b.page)) - Number(Boolean(a.page))).slice(0, 5))
const active = computed(() => store.tasks.some((task) => task.status === 'queued' || task.status === 'running'))
const taskOrder = { running: 0, queued: 0, failed: 1, succeeded: 1 }
const tasks = computed(() => [...store.tasks].sort((a, b) => taskOrder[a.status] - taskOrder[b.status]).slice(0, 4))
const pollingError = useTaskPolling(() => active.value)

onMounted(async () => {
  model.value = await api<{ available: boolean }>('/assistant/config').catch(() => undefined)
})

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
    <div class="page-head"><h1>文档工作台</h1></div>
    <nav class="command-bar" aria-label="快捷操作">
      <RouterLink v-for="op in pageOperations" :key="op" class="quiet-control" :to="{ name: 'tools', query: { op } }">
        <component :is="tools[op].icon" :size="16" /> {{ tools[op].name }}
      </RouterLink>
    </nav>

    <section class="workspace-files" aria-labelledby="recent-files">
      <div class="workspace-section-head">
        <h2 id="recent-files">最近文档</h2>
        <RouterLink class="text-link" to="/library">全部文档 <ArrowRight :size="14" /></RouterLink>
      </div>
      <div v-if="!recent.length" class="file-empty" :class="{ 'drop-active': dragging }" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="drop">
        <FileUp :size="20" aria-hidden="true" />
        <div><h3>还没有文档</h3><p>可从顶部上传，也可将单份 PDF 拖到这里。上限为 40 MB、500 页。</p></div>
      </div>
      <table v-else class="recent-files">
        <caption class="sr-only">最近文档与阅读位置</caption>
        <colgroup><col /><col class="recent-pages" /><col class="recent-time" /><col class="recent-actions" /></colgroup>
        <thead><tr><th scope="col">名称</th><th scope="col" class="recent-pages">页数</th><th scope="col" class="recent-time">最近打开 / 导入</th><th scope="col" class="recent-actions"><span class="sr-only">操作</span></th></tr></thead>
        <tbody>
          <tr v-for="doc in recent" :key="doc.id">
            <td>
              <div class="recent-file-name">
                <DocumentCover :id="doc.id" />
                <div>
                  <RouterLink class="doc-name" :to="{ name: 'reader', params: { id: doc.id } }" :title="doc.name">{{ doc.name }}</RouterLink>
                  <small v-if="doc.page" class="muted">上次读到第 {{ doc.page }} 页</small>
                  <small v-else class="muted recent-mobile-pages">{{ doc.pages }} 页</small>
                </div>
              </div>
            </td>
            <td class="recent-pages">{{ doc.pages }} 页</td>
            <td class="recent-time"><time :datetime="doc.date" :title="doc.opened ? '最近打开时间' : '导入时间'">{{ dateLabel(doc.date) }}</time></td>
            <td class="recent-actions">
              <details class="file-actions" @focusout="closeMenu" @keydown.esc.stop="dismissMenu">
                <summary class="icon-btn" :title="'操作 ' + doc.name" :aria-label="'操作 ' + doc.name"><Ellipsis :size="18" /></summary>
                <div class="file-action-list">
                  <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'question' } }"><MessageSquare :size="15" /> {{ model?.available ? '文档问答' : '打开文档助手' }}</RouterLink>
                  <template v-if="model?.available">
                    <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'summary' } }"><Text :size="15" /> 生成摘要</RouterLink>
                    <RouterLink :to="{ name: 'reader', params: { id: doc.id }, query: { assistant: 'translate' } }"><Languages :size="15" /> 翻译选区</RouterLink>
                  </template>
                  <a :href="fileUrl(doc.id, true)" download><Download :size="15" /> 下载原件</a>
                </div>
              </details>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-if="tasks.length" class="workspace-activity" aria-labelledby="recent-activity">
      <div class="workspace-section-head">
        <h2 id="recent-activity">{{ active ? '处理队列与活动' : '最近活动' }}</h2>
        <RouterLink class="text-link" to="/tasks"><ListChecks :size="15" /> 全部任务</RouterLink>
      </div>
      <p v-if="pollingError" class="error" role="alert">{{ pollingError }}</p>
      <div class="task-rows"><TaskItem v-for="task in tasks" :key="task.id" :task="task" compact /></div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ArrowLeft, ArrowUpRight, FileText, FolderOpen, Search, X } from 'lucide-vue-next'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { api, dateLabel, json, message } from '../api'
import type { ProcessingTask } from '../api'
import ResearchPaperRow from '../components/ResearchPaperRow.vue'
import ResearchProcess from '../components/ResearchProcess.vue'
import ResearchSetup from '../components/ResearchSetup.vue'
import { readingPriorities, researchStatus } from '../research'
import type { PaperDraft, PaperEdits, ResearchPaper, ResearchRun, ResearchSummary } from '../research'
import { researchBrowse } from '../researchBrowse'
import { taskActive } from '../tasks'
import { useWorkspace } from '../store'
import '../research.css'

const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const selected = typeof route.params.id === 'string' ? route.params.id : ''
const browse = researchBrowse(selected)
const page = ref<HTMLElement>()
const runs = ref<ResearchSummary[]>([])
const run = ref<ResearchRun>()
const loading = ref(true)
const error = ref('')
const actionError = ref('')
const taskPending = ref(false)
const paperPending = ref(false)
const editing = ref<{ id: string, draft: PaperDraft }>()
const paperError = ref('')
const importing = ref('')
const acquisitionErrors = ref<Record<string, string>>({})
const announcement = ref('')
const controller = new AbortController()
let timer: ReturnType<typeof setTimeout> | undefined
let pollVersion = 0

const status = computed(() => {
  const current = run.value
  if (!current) return undefined
  const label = researchStatus(current,
    current.papers.some((paper) => paper.acquisition.status === 'failed' || acquisitionErrors.value[paper.id]))
  return { label, tone: label === '部分成功' ? 'warning'
    : current.status === 'failed' ? 'danger' : current.status === 'succeeded' ? 'success' : 'neutral' }
})
const active = computed(() => Boolean(run.value && taskActive(run.value)))
const rows = computed(() => (run.value?.papers ?? []).map((paper, index) => ({
  paper, order: index + 1, category: paper.overrides.category ?? paper.evaluation.category,
  priority: paper.overrides.priority ?? paper.evaluation.priority,
})))
const categories = computed(() => Array.from(new Set(rows.value.map((row) => row.category))))
const linked = computed(() => rows.value.filter(({ paper }) => paper.document_id).length)
const indexes = computed(() => new Map(store.documents.map((document) => [document.id, document.index])))
const filtering = computed(() => Boolean(browse.search.trim() || browse.category || browse.priority || browse.fullText !== 'all'))
const filtered = computed(() => {
  const query = browse.search.trim().normalize('NFKC').toLowerCase()
  return rows.value.filter(({ paper, category, priority }) => {
    if (query && !paper.work.title.normalize('NFKC').toLowerCase().includes(query)) return false
    if (browse.category && browse.category !== category || browse.priority && browse.priority !== priority) return false
    const linked = Boolean(paper.document_id)
    const failed = paper.acquisition.status === 'failed' || Boolean(acquisitionErrors.value[paper.id])
    return browse.fullText === 'all' || (browse.fullText === 'pdf' && linked)
      || (browse.fullText === 'missing' && !linked) || (browse.fullText === 'available' && !linked && paper.can_download && !failed)
      || (browse.fullText === 'failed' && !linked && failed)
  })
})
const groups = computed(() => {
  if (browse.view === 'route') return [{ title: '', rows: filtered.value }]
  const grouped = new Map<string, typeof filtered.value>()
  for (const row of filtered.value) {
    const category = grouped.get(row.category) ?? []
    category.push(row)
    grouped.set(row.category, category)
  }
  return [...grouped].map(([title, rows]) => ({ title, rows }))
})

function clearFilters() {
  browse.search = ''
  browse.category = ''
  browse.priority = ''
  browse.fullText = 'all'
  void nextTick(() => page.value?.querySelector<HTMLElement>('.research-search input')?.focus({ preventScroll: true }))
}

function keepScroll() {
  if (selected && run.value) browse.scroll = page.value?.closest('#main-content')?.scrollTop ?? 0
}

onBeforeRouteLeave(keepScroll)
onBeforeRouteUpdate((to, from) => {
  if (to.path !== from.path) keepScroll()
})

onMounted(() => { void (selected ? refreshRun(true) : refreshList()) })
onUnmounted(() => { controller.abort(); clearTimeout(timer) })

async function refreshList() {
  loading.value = true
  error.value = ''
  try { runs.value = await api<ResearchSummary[]>('/research', { signal: controller.signal }) }
  catch (cause) { if (!controller.signal.aborted) error.value = message(cause) }
  finally { loading.value = false }
}

async function refreshRun(restore = false) {
  clearTimeout(timer)
  const version = ++pollVersion
  try {
    const next = await api<ResearchRun>('/research/' + selected, { signal: controller.signal })
    if (controller.signal.aborted || version !== pollVersion) return
    const previous = run.value
    run.value = next
    error.value = ''
    if (taskActive(next)) timer = setTimeout(refreshRun, 1200)
    else if (!previous || taskActive(previous)) {
      void store.refreshTasks().catch(() => {})
      if (next.papers.some((paper) => paper.document_id)) void store.refreshLibrary().catch(() => {})
    }
  } catch (cause) {
    if (controller.signal.aborted || version !== pollVersion) return
    error.value = message(cause)
    if (active.value) timer = setTimeout(refreshRun, 3000)
  } finally {
    if (!controller.signal.aborted && version === pollVersion) loading.value = false
  }
  if (restore && run.value) {
    await nextTick()
    if (controller.signal.aborted) return
    page.value?.closest('#main-content')?.scrollTo({ top: browse.scroll })
    if (browse.focus) {
      page.value?.querySelector<HTMLElement>(browse.focus)?.focus({ preventScroll: true })
      browse.focus = ''
    }
  }
}

async function created(item: ResearchRun) {
  void store.refreshTasks().catch(() => {})
  await router.push({ name: 'research', params: { id: item.id } })
}

async function taskAction(action: 'cancel' | 'retry') {
  const current = run.value
  if (!current || taskPending.value) return
  taskPending.value = true
  actionError.value = ''
  clearTimeout(timer)
  pollVersion++
  try {
    const task = await api<ProcessingTask>('/tasks/' + current.task_id + '/' + action, { method: 'POST' })
    store.rememberTask(task)
    if (action === 'retry') acquisitionErrors.value = {}
  } catch (cause) {
    actionError.value = message(cause)
  } finally {
    if (!controller.signal.aborted) await refreshRun()
    taskPending.value = false
  }
}

function paperControl(id: string, action: string) {
  return '#paper-' + CSS.escape(id) + ' [data-research-action="' + action + '"]'
}

function editPaper(id: string, draft?: PaperDraft) {
  paperError.value = ''
  editing.value = draft ? { id, draft } : undefined
}

async function acquirePaper(paper: ResearchPaper) {
  if (!run.value || importing.value || paperPending.value) return
  const focused = document.activeElement === page.value?.querySelector(paperControl(paper.id, 'acquire'))
  importing.value = paper.id
  acquisitionErrors.value[paper.id] = ''
  announcement.value = '正在获取 ' + paper.work.title
  try {
    const { document_id } = await api<{ document_id: string }>(
      '/research/' + selected + '/papers/' + paper.id + '/acquire', json('POST', { consent: true }))
    if (controller.signal.aborted) return
    paper.document_id = document_id
    paper.acquisition = { ...paper.acquisition, status: 'imported', reason: '已导入 Noema 资料库' }
    announcement.value = '已导入资料库 · ' + paper.work.title
    void store.refreshLibrary().catch(() => {})
    await nextTick()
    if (focused && document.activeElement === document.body) {
      const target = page.value?.querySelector<HTMLElement>(paperControl(paper.id, 'read'))
        ?? page.value?.querySelector<HTMLElement>('#research-results')
      target?.focus({ preventScroll: true })
    }
  } catch (cause) {
    if (!controller.signal.aborted) acquisitionErrors.value[paper.id] = message(cause)
    announcement.value = ''
  } finally {
    importing.value = ''
  }
}

async function savePaper(paper: ResearchPaper, edits: PaperEdits | null) {
  if (!run.value || paperPending.value || importing.value) return
  paperPending.value = true
  paperError.value = ''
  try {
    const changes = edits ?? { category: null, priority: null, position: null, tags: null }
    const updated = await api<ResearchRun>('/research/' + selected + '/papers/' + paper.id, json('PATCH', changes))
    if (controller.signal.aborted) return
    run.value = updated
    editing.value = undefined
    announcement.value = edits ? '已保存分类和阅读顺序。' : '已恢复推荐分类和阅读顺序。'
    paperPending.value = false
    await nextTick()
    const target = page.value?.querySelector<HTMLElement>(paperControl(paper.id, 'edit'))
      ?? page.value?.querySelector<HTMLElement>('#research-results')
    target?.focus()
  } catch (cause) {
    if (!controller.signal.aborted) paperError.value = message(cause)
  } finally {
    paperPending.value = false
  }
}
</script>

<template>
  <div ref="page" class="page research-page" :class="{ 'research-home': !selected }">
    <header class="research-heading">
      <div class="research-heading-main">
        <RouterLink v-if="selected" class="research-link research-back" to="/research">
          <ArrowLeft :size="15" aria-hidden="true" /> 调研记录
        </RouterLink>
        <h1>{{ selected ? run?.field || '领域调研' : '研究' }}</h1>
        <div v-if="run && status" class="research-run-meta">
          <span class="research-run-status" :data-tone="status.tone">{{ status.label }}</span>
          <time v-if="run.finished_at" :datetime="run.finished_at">{{ dateLabel(run.finished_at) }}{{ run.status === 'succeeded' ? '完成' : '结束' }}</time>
          <time v-else :datetime="run.created_at">{{ dateLabel(run.created_at) }}提交</time>
          <span v-if="run.can_retry && !active" class="research-caption muted">可从检查点继续</span>
        </div>
      </div>
      <div v-if="run" class="research-actions research-destinations">
        <RouterLink v-if="run.note_id" id="research-guide-link" class="button" :to="{ name: 'notes', query: { id: run.note_id, research: run.id } }"
          @click="browse.focus = '#research-guide-link'"><FileText :size="16" aria-hidden="true" /> 领域导读</RouterLink>
        <RouterLink v-if="run.folder_id" id="research-library-link" class="button" :to="{ name: 'library', query: { folder: run.folder_id, research: run.id } }"
          @click="browse.focus = '#research-library-link'"><FolderOpen :size="16" aria-hidden="true" /> 资料库文件夹</RouterLink>
      </div>
    </header>

    <div v-if="!selected" class="research-home-layout">
      <ResearchSetup @created="created" />
      <section class="research-history" aria-labelledby="research-history">
        <h2 id="research-history">调研记录</h2>
        <p v-if="loading" role="status" class="muted">正在读取调研记录…</p>
        <p v-else-if="error" class="error" role="alert">{{ error }} <button class="research-link" type="button" @click="refreshList">重新读取</button></p>
        <p v-else-if="!runs.length" class="muted">当前工作区暂无调研记录。</p>
        <ul v-else>
          <li v-for="item in runs" :key="item.id">
            <RouterLink class="research-record" :to="{ name: 'research', params: { id: item.id } }">
              <strong>{{ item.field }}</strong><ArrowUpRight :size="15" aria-hidden="true" />
              <span>{{ researchStatus(item) }} · {{ dateLabel(item.finished_at || item.created_at) }}</span>
            </RouterLink>
          </li>
        </ul>
      </section>
    </div>

    <template v-else>
      <p v-if="loading" role="status" class="muted">正在读取调研…</p>
      <p v-if="error" role="alert" class="error">{{ error }} <button class="research-link" type="button" @click="refreshRun()">重新读取</button></p>
      <p v-if="actionError" role="alert" class="error">{{ actionError }}</p>
      <p class="sr-only" role="status">{{ announcement }}</p>
      <template v-if="run">
        <ResearchProcess v-if="active || run.completed < 7" :run="run" :pending="taskPending" @action="taskAction" />
        <section v-if="run.completed >= 7" class="research-results" aria-labelledby="research-results">
          <div class="research-collection-head">
            <div>
              <h2 id="research-results" tabindex="-1">论文集合</h2>
              <p class="muted"><strong>{{ rows.length }}</strong> 篇入选 <span aria-hidden="true">·</span> <strong>{{ linked }}</strong> 篇已关联全文</p>
            </div>
            <div v-if="rows.length" class="research-mode" role="group" aria-label="论文浏览方式">
              <button type="button" :aria-pressed="browse.view === 'route'" @click="browse.view = 'route'">阅读路线</button>
              <button type="button" :aria-pressed="browse.view === 'category'" @click="browse.view = 'category'">按分类</button>
            </div>
          </div>
          <ResearchProcess v-if="!active" :run="run" :pending="taskPending" @action="taskAction" />
          <template v-if="rows.length">
            <div class="research-toolbar" role="group" aria-label="论文筛选">
              <label class="input-icon research-search"><Search :size="16" aria-hidden="true" />
                <input v-model="browse.search" type="search" placeholder="搜索论文标题" aria-label="搜索论文标题" />
              </label>
              <select v-model="browse.category" aria-label="研究方向">
                <option value="">全部研究方向</option><option v-for="category in categories" :key="category">{{ category }}</option>
              </select>
              <select v-model="browse.priority" aria-label="阅读优先级筛选">
                <option value="">全部优先级</option><option v-for="priority in readingPriorities" :key="priority">{{ priority }}</option>
              </select>
              <select v-model="browse.fullText" aria-label="全文筛选">
                <option value="all">全部全文状态</option><option value="pdf">已关联 PDF</option><option value="missing">未关联 PDF</option>
                <option value="available">可获取开放全文</option><option value="failed">全文获取失败</option>
              </select>
              <button v-if="filtering" type="button" class="icon-btn" title="清除筛选" aria-label="清除论文筛选" @click="clearFilters"><X :size="16" aria-hidden="true" /></button>
            </div>
            <p v-if="filtering" role="status" class="muted research-filter-count">{{ filtered.length }} / {{ rows.length }} 篇</p>
            <div v-if="!filtered.length" class="research-empty">
              <p>没有符合筛选条件的论文。</p><button type="button" class="button" @click="clearFilters">清除筛选</button>
            </div>
            <section v-for="group in filtered.length ? groups : []" :key="group.title" class="research-group" :aria-label="group.title || '阅读路线'">
              <h3 v-if="group.title" class="research-group-head">{{ group.title }} <span>{{ group.rows.length }} 篇</span></h3>
              <ol class="research-papers">
                <ResearchPaperRow v-for="{ paper, order } in group.rows" :key="paper.id" :paper="paper" :run-id="run.id" :order="order"
                  :expanded="browse.expanded.has(paper.id)" :draft="editing?.id === paper.id ? editing.draft : undefined"
                  :active="active" :pending="paperPending || taskPending || Boolean(importing)"
                  :importing="importing === paper.id" :download-busy="Boolean(importing)" :acquisition-error="acquisitionErrors[paper.id]"
                  :save-error="editing?.id === paper.id ? paperError : undefined"
                  :document-index="paper.document_id ? indexes.get(paper.document_id) : undefined"
                  @expand="$event ? browse.expanded.add(paper.id) : browse.expanded.delete(paper.id)"
                  @edit="editPaper(paper.id, $event)" @acquire="acquirePaper(paper)"
                  @save="savePaper(paper, $event)" @navigate="browse.focus = paperControl(paper.id, $event)" />
              </ol>
            </section>
          </template>
          <div v-else class="research-empty"><p>当前范围内没有入选论文。</p><RouterLink class="button" to="/research">调整范围，开始新调研</RouterLink></div>
        </section>
      </template>
    </template>
  </div>
</template>

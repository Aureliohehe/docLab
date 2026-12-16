<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ArrowLeft, ArrowUpRight, FileText, FolderOpen, Search, X } from 'lucide-vue-next'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { api, dateLabel, json, message } from '../api'
import type { NoteSummary, ProcessingTask } from '../api'
import ResearchChangesPanel from '../components/ResearchChangesPanel.vue'
import ResearchPaperRow from '../components/ResearchPaperRow.vue'
import ResearchProcess from '../components/ResearchProcess.vue'
import ResearchSetup from '../components/ResearchSetup.vue'
import { readingPriorities, readingStates, researchStatus, researchStrategies } from '../research'
import type { PaperDraft, PaperEdits, ReadingState, ResearchPaper, ResearchProject, ResearchProjectSummary, ResearchRun, ResearchSummary } from '../research'
import { researchBrowse } from '../researchBrowse'
import { taskActive } from '../tasks'
import { useWorkspace } from '../store'
import '../research.css'

const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const selected = typeof route.params.id === 'string' ? route.params.id : ''
const projectId = typeof route.params.projectId === 'string' ? route.params.projectId : ''
const browse = researchBrowse(projectId ? 'project-' + projectId : selected)
const home = !selected && !projectId
const page = ref<HTMLElement>()
const runs = ref<ResearchSummary[]>([])
const projects = ref<ResearchProjectSummary[]>([])
const project = ref<ResearchProject>()
const showSetup = ref(false)
const notes = ref<NoteSummary[]>([])
const noteSelection = ref('')
const notesError = ref('')
const notePending = ref(false)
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
const guideId = computed(() => project.value?.guide_id ?? run.value?.note_id)
const folderId = computed(() => project.value?.folder_id ?? run.value?.folder_id)
const contextQuery = computed(() => projectId ? { researchProject: projectId } : { research: selected })
const rows = computed(() => (project.value?.papers ?? run.value?.papers ?? []).map((paper, index) => ({
  paper, order: index + 1, category: paper.overrides.category ?? paper.evaluation.category,
  priority: paper.overrides.priority ?? paper.evaluation.priority,
})))
const categories = computed(() => Array.from(new Set(rows.value.map((row) => row.category))))
const linked = computed(() => rows.value.filter(({ paper }) => paper.document_id).length)
const indexes = computed(() => new Map(store.documents.map((document) => [document.id, document.index])))
const filtering = computed(() => Boolean(browse.search.trim() || browse.category || browse.priority || browse.reading || browse.fullText !== 'all'))
const filtered = computed(() => {
  const query = browse.search.trim().normalize('NFKC').toLowerCase()
  return rows.value.filter(({ paper, category, priority }) => {
    if (query && !paper.work.title.normalize('NFKC').toLowerCase().includes(query)) return false
    if (browse.category && browse.category !== category || browse.priority && browse.priority !== priority) return false
    if (browse.reading && browse.reading !== paper.reading_state) return false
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
  browse.reading = ''
  browse.fullText = 'all'
  void nextTick(() => page.value?.querySelector<HTMLElement>('.research-search input')?.focus({ preventScroll: true }))
}

function keepScroll() {
  if (run.value || project.value) browse.scroll = page.value?.closest('#main-content')?.scrollTop ?? 0
}

onBeforeRouteLeave(keepScroll)
onBeforeRouteUpdate((to, from) => {
  if (to.path !== from.path) keepScroll()
})

onMounted(() => { void (projectId ? refreshProject(true) : selected ? refreshRun(true) : refreshList()) })
onUnmounted(() => { controller.abort(); clearTimeout(timer) })

async function refreshList() {
  loading.value = true
  error.value = ''
  try {
    [projects.value, runs.value] = await Promise.all([
      api<ResearchProjectSummary[]>('/research/projects', { signal: controller.signal }),
      api<ResearchSummary[]>('/research', { signal: controller.signal }),
    ])
  }
  catch (cause) { if (!controller.signal.aborted) error.value = message(cause) }
  finally { loading.value = false }
}

async function restoreBrowse() {
  await nextTick()
  if (controller.signal.aborted) return
  if (route.hash === '#research-changes') {
    page.value?.querySelector('#research-changes')?.scrollIntoView()
    return
  }
  page.value?.closest('#main-content')?.scrollTo({ top: browse.scroll })
  if (browse.focus) {
    page.value?.querySelector<HTMLElement>(browse.focus)?.focus({ preventScroll: true })
    browse.focus = ''
  }
}

async function refreshProject(restore = false) {
  try {
    project.value = await api<ResearchProject>('/research/projects/' + projectId, { signal: controller.signal })
    error.value = ''
  } catch (cause) {
    if (!controller.signal.aborted) error.value = message(cause)
  } finally {
    loading.value = false
  }
  if (restore && project.value) await restoreBrowse()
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
    await restoreBrowse()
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
  const sourceRun = paper.run_id || selected
  if (!sourceRun || importing.value || paperPending.value) return
  const focused = document.activeElement === page.value?.querySelector(paperControl(paper.id, 'acquire'))
  importing.value = paper.id
  acquisitionErrors.value[paper.id] = ''
  announcement.value = '正在获取 ' + paper.work.title
  try {
    const { document_id } = await api<{ document_id: string }>(
      '/research/' + sourceRun + '/papers/' + paper.id + '/acquire', json('POST', { consent: true }))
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
  if ((!run.value && !project.value) || paperPending.value || importing.value) return
  paperPending.value = true
  paperError.value = ''
  try {
    const changes = edits ?? { category: null, priority: null, position: null, tags: null }
    if (projectId) {
      await api('/research/projects/' + projectId + '/papers/' + paper.id, json('PATCH', changes))
      if (!controller.signal.aborted) await refreshProject()
    } else {
      const updated = await api<ResearchRun>('/research/' + selected + '/papers/' + paper.id, json('PATCH', changes))
      if (!controller.signal.aborted) run.value = updated
    }
    if (controller.signal.aborted) return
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

async function setReading(paper: ResearchPaper, reading: ReadingState) {
  if (!projectId || paperPending.value) return
  paperPending.value = true
  actionError.value = ''
  const previous = paper.reading_state
  paper.reading_state = reading
  try {
    await api('/research/projects/' + projectId + '/papers/' + paper.id, json('PATCH', { reading_state: reading }))
    announcement.value = '已更新阅读状态。'
  } catch (cause) {
    paper.reading_state = previous
    actionError.value = message(cause)
  } finally {
    paperPending.value = false
  }
}

async function loadNotes(event: Event) {
  if (!(event.currentTarget as HTMLDetailsElement).open || notePending.value) return
  notePending.value = true
  notesError.value = ''
  try { notes.value = await api<NoteSummary[]>('/notes', { signal: controller.signal }) }
  catch (cause) { if (!controller.signal.aborted) notesError.value = message(cause) }
  finally { notePending.value = false }
}

async function changeNote(id: string, method: 'PUT' | 'DELETE') {
  if (!id || notePending.value) return
  notePending.value = true
  notesError.value = ''
  try {
    await api('/research/projects/' + projectId + '/notes/' + id, { method })
    noteSelection.value = ''
    if (!controller.signal.aborted) await refreshProject()
  } catch (cause) {
    if (!controller.signal.aborted) notesError.value = message(cause)
  } finally {
    notePending.value = false
  }
}
</script>

<template>
  <div ref="page" class="page research-page" :class="{ 'research-home': home }">
    <header class="research-heading">
      <div class="research-heading-main">
        <RouterLink v-if="!home" class="research-link research-back" :to="run?.project_id ? { name: 'research-project', params: { projectId: run.project_id } } : '/research'">
          <ArrowLeft :size="15" aria-hidden="true" /> {{ run?.project_id ? '返回研究项目' : projectId ? '研究项目' : '调研记录' }}
        </RouterLink>
        <h1>{{ projectId ? project?.scope.field || '研究项目' : selected ? run?.field || '领域调研' : '研究' }}</h1>
        <p v-if="project?.scope.goal" class="muted research-project-goal">{{ project.scope.goal }}</p>
        <div v-if="run && status" class="research-run-meta">
          <span class="research-run-status" :data-tone="status.tone">{{ status.label }}</span>
          <time v-if="run.finished_at" :datetime="run.finished_at">{{ dateLabel(run.finished_at) }}{{ run.status === 'succeeded' ? '完成' : '结束' }}</time>
          <time v-else :datetime="run.created_at">{{ dateLabel(run.created_at) }}提交</time>
          <span v-if="run.can_retry && !active" class="research-caption muted">可从检查点继续</span>
        </div>
      </div>
      <div v-if="run || project" class="research-actions research-destinations">
        <button v-if="project" type="button" class="button primary" :aria-expanded="showSetup" aria-controls="research-next-run"
          @click="showSetup = !showSetup">{{ showSetup ? '收起调研设置' : '继续调研' }}</button>
        <RouterLink v-if="guideId" id="research-guide-link" class="button" :to="{ name: 'notes', query: { id: guideId, ...contextQuery } }"
          @click="browse.focus = '#research-guide-link'"><FileText :size="16" aria-hidden="true" /> 领域导读</RouterLink>
        <RouterLink v-if="folderId" id="research-library-link" class="button" :to="{ name: 'library', query: { folder: folderId, ...contextQuery } }"
          @click="browse.focus = '#research-library-link'"><FolderOpen :size="16" aria-hidden="true" /> 资料库文件夹</RouterLink>
      </div>
    </header>

    <div v-if="home" class="research-home-layout">
      <ResearchSetup @created="created" />
      <section class="research-history" aria-labelledby="research-history">
        <h2 id="research-history">{{ projects.length ? '研究项目' : '调研记录' }}</h2>
        <p v-if="loading" role="status" class="muted">正在读取调研记录…</p>
        <p v-else-if="error" class="error" role="alert">{{ error }} <button class="research-link" type="button" @click="refreshList">重新读取</button></p>
        <p v-else-if="!runs.length && !projects.length" class="muted">当前工作区暂无调研记录。</p>
        <ul v-else-if="projects.length">
          <li v-for="item in projects" :key="item.id">
            <RouterLink class="research-record" :to="{ name: 'research-project', params: { projectId: item.id } }">
              <strong>{{ item.scope.field }}</strong><ArrowUpRight :size="15" aria-hidden="true" />
              <span>{{ dateLabel(item.updated_at) }} 更新</span>
            </RouterLink>
          </li>
        </ul>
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
      <p v-if="error" role="alert" class="error">{{ error }} <button class="research-link" type="button" @click="projectId ? refreshProject() : refreshRun()">重新读取</button></p>
      <p v-if="actionError" role="alert" class="error">{{ actionError }}</p>
      <p class="sr-only" role="status">{{ announcement }}</p>
      <section v-if="project && showSetup" id="research-next-run" class="research-project-setup">
        <ResearchSetup :project="project" @created="created" />
      </section>
      <template v-if="run || project">
        <ResearchProcess v-if="run && (active || run.completed < 7)" :run="run" :pending="taskPending" @action="taskAction" />
        <ResearchChangesPanel v-if="run?.changes" :changes="run.changes" :open="route.hash === '#research-changes'" />
        <section v-if="project || (run && run.completed >= 7)" class="research-results" aria-labelledby="research-results">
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
          <ResearchProcess v-if="run && !active" :run="run" :pending="taskPending" @action="taskAction" />
          <div v-if="project?.last_change_run_id" class="research-project-latest">
            <RouterLink class="research-link" :to="{ name: 'research', params: { id: project.last_change_run_id }, hash: '#research-changes' }">查看最近一次调研变更</RouterLink>
          </div>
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
            <label v-if="project" class="research-reading-filter muted">阅读状态
              <select v-model="browse.reading" aria-label="阅读状态筛选">
                <option value="">全部</option><option v-for="(label, value) in readingStates" :key="value" :value="value">{{ label }}</option>
              </select>
            </label>
            <p v-if="filtering" role="status" class="muted research-filter-count">{{ filtered.length }} / {{ rows.length }} 篇</p>
            <div v-if="!filtered.length" class="research-empty">
              <p>没有符合筛选条件的论文。</p><button type="button" class="button" @click="clearFilters">清除筛选</button>
            </div>
            <section v-for="group in filtered.length ? groups : []" :key="group.title" class="research-group" :aria-label="group.title || '阅读路线'">
              <h3 v-if="group.title" class="research-group-head">{{ group.title }} <span>{{ group.rows.length }} 篇</span></h3>
              <ol class="research-papers">
                <ResearchPaperRow v-for="{ paper, order } in group.rows" :key="paper.id" :paper="paper" :run-id="run?.id" :project-id="project?.id" :order="order"
                  :expanded="browse.expanded.has(paper.id)" :draft="editing?.id === paper.id ? editing.draft : undefined"
                  :active="active" :pending="paperPending || taskPending || Boolean(importing)"
                  :importing="importing === paper.id" :download-busy="Boolean(importing)" :acquisition-error="acquisitionErrors[paper.id]"
                  :save-error="editing?.id === paper.id ? paperError : undefined"
                  :document-index="paper.document_id ? indexes.get(paper.document_id) : undefined"
                  @expand="$event ? browse.expanded.add(paper.id) : browse.expanded.delete(paper.id)"
                  @edit="editPaper(paper.id, $event)" @acquire="acquirePaper(paper)"
                  @save="savePaper(paper, $event)" @reading="setReading(paper, $event)"
                  @navigate="browse.focus = paperControl(paper.id, $event)" />
              </ol>
            </section>
          </template>
          <div v-else class="research-empty">
            <p>{{ project ? '项目还没有入选论文。' : '当前范围内没有入选论文。' }}</p>
            <button v-if="project && !showSetup" type="button" class="button" @click="showSetup = true">调整范围，继续调研</button>
            <RouterLink v-if="!project" class="button" :to="run?.project_id ? { name: 'research-project', params: { projectId: run.project_id } } : '/research'">调整范围，开始新调研</RouterLink>
          </div>
        </section>
        <div v-if="project" class="research-project-archive">
          <section class="research-history" aria-labelledby="research-project-runs">
            <h2 id="research-project-runs">历史调研</h2>
            <p v-if="!project.runs.length" class="muted">暂无调研记录。</p>
            <ul v-else>
              <li v-for="item in project.runs" :key="item.id">
                <RouterLink class="research-record" :to="{ name: 'research', params: { id: item.id } }">
                  <strong>{{ researchStrategies[item.strategy || 'discovery'] }}</strong><ArrowUpRight :size="15" aria-hidden="true" />
                  <span>{{ researchStatus(item) }} · {{ dateLabel(item.finished_at || item.created_at) }}</span>
                </RouterLink>
              </li>
            </ul>
          </section>
          <section class="research-history" aria-labelledby="research-project-notes">
            <h2 id="research-project-notes">关联笔记</h2>
            <p v-if="!project.notes.length" class="muted">暂无关联笔记。</p>
            <ul v-else class="research-project-notes">
              <li v-for="note in project.notes" :key="note.id">
                <RouterLink class="research-link" :to="{ name: 'notes', query: { id: note.id, ...contextQuery } }">{{ note.title }}</RouterLink>
                <button class="research-link" type="button" :disabled="notePending" @click="changeNote(note.id, 'DELETE')">取消关联</button>
              </li>
            </ul>
            <details class="research-disclosure" @toggle="loadNotes">
              <summary>关联已有笔记</summary>
              <div class="research-actions">
                <select v-model="noteSelection" aria-label="选择要关联的笔记" :disabled="notePending">
                  <option value="">选择笔记</option>
                  <option v-for="note in notes.filter(item => item.id !== project?.guide_id && !project?.notes.some(link => link.id === item.id))"
                    :key="note.id" :value="note.id">{{ note.title }}</option>
                </select>
                <button class="button" type="button" :disabled="!noteSelection || notePending" @click="changeNote(noteSelection, 'PUT')">关联笔记</button>
              </div>
              <p v-if="notesError" class="error" role="alert">{{ notesError }}</p>
            </details>
          </section>
        </div>
      </template>
    </template>
  </div>
</template>

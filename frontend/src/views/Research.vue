<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ArrowLeft, ArrowUpRight, BookOpen, Download, FileText, FolderOpen, Plus, Telescope } from 'lucide-vue-next'
import { useRoute, useRouter } from 'vue-router'
import { api, dateLabel, fileUrl, json, message, sizeLabel } from '../api'
import type { ProcessingTask } from '../api'
import { readingPriorities } from '../research'
import type { PaperEdits, ResearchBudget, ResearchPaper, ResearchPlan, ResearchRun, ResearchScope, ResearchSummary } from '../research'
import { taskActive, taskStatusNames } from '../tasks'
import { useWorkspace } from '../store'
import '../research.css'

const route = useRoute()
const router = useRouter()
const store = useWorkspace()
const runs = ref<ResearchSummary[]>([])
const run = ref<ResearchRun>()
const loading = ref(true)
const listLoading = ref(true)
const error = ref('')
const liveError = ref('')
const acting = ref(false)
const reload = ref(0)
const queryText = ref('')
const preview = ref<(ResearchPlan & { budgets: ResearchBudget })>()
const form = reactive<ResearchScope>({
  field: '', goal: '', focus: '', year_from: null, year_to: null, depth: 'standard', paper_limit: 16,
  request_limit: null, download_policy: 'metadata', download_limit: 5, download_mb: 48, index: false, queries: [],
})
const selected = computed(() => typeof route.params.id === 'string' ? route.params.id : '')
const active = computed(() => run.value && taskActive(run.value))
const filters = ref<'all' | 'pdf' | 'missing'>('all')
const papers = computed(() => run.value?.papers.filter((paper) => filters.value === 'all' ||
  (filters.value === 'pdf' ? Boolean(paper.document_id) : !paper.document_id)) ?? [])
const editing = ref('')
const downloading = ref('')
const downloadFeedback = ref('')
const edit = reactive({ category: '', priority: readingPriorities[0] as PaperEdits['priority'], position: 1, tags: '' })

function requestScope(): ResearchScope {
  return { ...form, year_from: form.year_from || null, year_to: form.year_to || null,
    request_limit: form.request_limit || null, queries: queryText.value.split('\n').map((value) => value.trim()).filter(Boolean) }
}

function numberText(label: number) {
  return label ? sizeLabel(label) : '0 MB'
}

function remember(item: ResearchRun) {
  const index = runs.value.findIndex(({ id }) => id === item.id)
  if (index < 0) runs.value.unshift(item)
  else runs.value[index] = item
}

async function refreshList() {
  listLoading.value = true
  liveError.value = ''
  try { runs.value = await api<ResearchSummary[]>('/research') }
  catch (cause) { liveError.value = message(cause) }
  finally { listLoading.value = false }
}

onMounted(refreshList)
watch([selected, reload], ([id], _, cleanup) => {
  run.value = undefined
  error.value = ''
  editing.value = ''
  downloadFeedback.value = ''
  filters.value = 'all'
  loading.value = Boolean(id)
  if (!id) return
  const controller = new AbortController()
  let timer: ReturnType<typeof setTimeout> | undefined
  cleanup(() => { controller.abort(); clearTimeout(timer) })
  async function poll() {
    try {
      const next = await api<ResearchRun>('/research/' + encodeURIComponent(id), { signal: controller.signal })
      if (controller.signal.aborted) return
      const previous = run.value
      run.value = next
      remember(next)
      error.value = ''
      if (taskActive(next)) timer = setTimeout(poll, 1200)
      else if (!previous || taskActive(previous)) {
        void store.refreshTasks().catch(() => {})
        if (next.papers.some((paper) => paper.document_id)) void store.refreshLibrary().catch(() => {})
      }
    } catch (cause) {
      if (controller.signal.aborted) return
      error.value = message(cause)
      if (run.value && taskActive(run.value)) timer = setTimeout(poll, 3000)
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }
  void poll()
}, { immediate: true })

watch(() => [form.field, form.goal, form.focus, form.depth, form.year_from, form.year_to, form.request_limit,
  form.download_policy, form.download_limit, form.download_mb], () => { preview.value = undefined })

async function perform(action: () => Promise<void>) {
  if (acting.value) return
  acting.value = true
  liveError.value = ''
  try { await action() }
  catch (cause) { liveError.value = message(cause) }
  finally { acting.value = false }
}

function plan() {
  if (!form.field.trim()) return
  void perform(async () => {
    const result = await api<ResearchPlan & { budgets: ResearchBudget }>('/research/plan', json('POST', requestScope()))
    preview.value = result
    if (!queryText.value.trim()) queryText.value = result.queries.join('\n')
  })
}

function start() {
  void perform(async () => {
    const created = await api<ResearchRun>('/research', json('POST', { ...requestScope(), consent: true }))
    remember(created)
    void store.refreshTasks().catch(() => {})
    await router.push({ name: 'research', params: { id: created.id } })
  })
}

function taskAction(action: 'cancel' | 'retry') {
  const current = run.value
  if (!current) return
  void perform(async () => {
    const task = await api<ProcessingTask>('/tasks/' + current.task_id + '/' + action, { method: 'POST' })
    store.rememberTask(task)
    if (run.value?.id === current.id) reload.value++
  })
}

async function downloadPaper(paper: ResearchPaper) {
  const current = run.value
  if (!current || downloading.value || acting.value) return
  downloading.value = paper.id
  liveError.value = ''
  downloadFeedback.value = ''
  try {
    const { document_id } = await api<{ document_id: string }>(
      '/research/' + current.id + '/papers/' + paper.id + '/acquire', json('POST', { consent: true }))
    if (run.value?.id !== current.id) return
    paper.document_id = document_id
    paper.acquisition = { ...paper.acquisition, status: 'imported', reason: '开放 PDF 已关联到资料库' }
    window.location.assign(fileUrl(document_id, true))
    downloadFeedback.value = 'PDF 已保存到当前工作区的资料库，浏览器已收到下载请求。'
    void store.refreshLibrary().catch(() => {})
  } catch (cause) {
    if (run.value?.id === current.id) liveError.value = message(cause)
  } finally {
    downloading.value = ''
  }
}

function beginEdit(paper: ResearchPaper) {
  editing.value = paper.id
  edit.category = paper.overrides.category ?? paper.evaluation.category
  edit.priority = paper.overrides.priority ?? paper.evaluation.priority
  edit.position = paper.overrides.position ?? paper.position
  edit.tags = (paper.overrides.tags ?? paper.evaluation.tags).join('、')
}

function saveEdit(paper: ResearchPaper, reset = false) {
  const current = run.value
  if (!current) return
  void perform(async () => {
    const changes = reset ? { category: null, priority: null, position: null, tags: null } : {
      category: edit.category.trim(), priority: edit.priority, position: edit.position,
      tags: [...new Set(edit.tags.split(/[,，、]/).map((value) => value.trim()).filter(Boolean))],
    }
    const updated = await api<ResearchRun>('/research/' + current.id + '/papers/' + paper.id, json('PATCH', changes))
    if (run.value?.id === current.id) {
      run.value = updated
      editing.value = ''
    }
  })
}
</script>

<template>
  <div class="page research-page">
    <header class="page-head research-heading">
      <div>
        <RouterLink v-if="selected" class="text-link research-back" to="/research"><ArrowLeft :size="15" /> 研究</RouterLink>
        <h1>{{ selected ? run?.field || '领域调研' : '研究' }}</h1>
        <p v-if="!selected">从一个研究领域开始，建立可追溯的论文集合与阅读路线。</p>
        <p v-else-if="run">{{ taskStatusNames[run.status] }} · {{ dateLabel(run.created_at) }}</p>
      </div>
      <RouterLink v-if="selected" class="button" to="/research"><Plus :size="16" /> 新建调研</RouterLink>
    </header>

    <p v-if="liveError" class="error" role="alert">{{ liveError }} <button v-if="!selected" class="text-link" type="button" @click="refreshList">刷新记录</button></p>

    <template v-if="!selected">
      <form class="card research-form" @submit.prevent="start">
        <h2><Telescope :size="19" /> 领域调研</h2>
        <label class="field">研究领域<input v-model="form.field" required maxlength="200" placeholder="例如 KV Cache Management" /></label>
        <fieldset class="research-download-choice">
          <legend>全文获取</legend>
          <label class="research-check"><input v-model="form.download_policy" type="radio" name="download-policy" value="metadata" /> 仅收集论文题录</label>
          <label class="research-check"><input v-model="form.download_policy" type="radio" name="download-policy" value="open_access" /> 自动获取开放 PDF 并导入资料库</label>
          <p class="muted">获取的 PDF 会保存在当前工作区的资料库，可按调研文件夹和论文分类标签查找。调研结束后也可以逐篇下载到电脑。</p>
        </fieldset>
        <details class="research-options">
          <summary>范围与资源设置</summary>
          <div class="research-fields">
            <label class="field">研究目标<input v-model="form.goal" maxlength="500" /></label>
            <label class="field">研究重点<input v-model="form.focus" maxlength="300" placeholder="多个重点可用顿号分隔" /></label>
            <label class="field">起始年份<input v-model="form.year_from" type="number" min="1500" max="2100" placeholder="不限" /></label>
            <label class="field">结束年份<input v-model="form.year_to" type="number" min="1500" max="2100" placeholder="不限" /></label>
            <label class="field">调研深度<select v-model="form.depth"><option value="quick">快速</option><option value="standard">标准</option><option value="deep">深入</option></select></label>
            <label class="field">集合论文数上限<input v-model="form.paper_limit" required type="number" min="3" max="36" /></label>
            <label class="field">学术 API 请求上限<input v-model="form.request_limit" type="number" min="4" max="36" placeholder="按调研深度设置" /></label>
            <template v-if="form.download_policy === 'open_access'">
              <label class="field">尝试下载的论文数上限<input v-model="form.download_limit" required type="number" min="0" max="12" /></label>
              <label class="field">下载总量上限（MB）<input v-model="form.download_mb" required type="number" min="4" max="128" /></label>
            </template>
            <label class="field research-query-field">自定义检索词<textarea v-model="queryText" rows="4" maxlength="1205" placeholder="每行一条，留空时自动生成" /></label>
          </div>
          <button type="button" class="button" :disabled="acting || !form.field.trim()" @click="plan">生成并预览检索词</button>
          <p v-if="preview" class="muted">概念 {{ preview.concepts.join('、') }}。每次最多 {{ preview.budgets.requests }} 次学术请求、{{ preview.budgets.candidates }} 条候选记录，在 {{ preview.budgets.seconds }} 秒内执行。</p>
        </details>
        <label v-if="form.download_policy === 'open_access'" class="research-check"><input v-model="form.index" type="checkbox" /> 为已关联的 PDF 建立本地文本索引</label>
        <p class="muted">提交即授权将检索词和年份发送给 OpenAlex、Crossref 和 arXiv。标准调研最多执行 24 次学术请求。<template v-if="form.download_policy === 'open_access'">本次最多尝试获取 {{ form.download_limit }} 篇开放 PDF，累计 {{ form.download_mb }} MB。</template></p>
        <button class="button primary" :disabled="acting || !form.field.trim()"><Telescope :size="16" /> {{ acting ? '正在提交…' : '授权并开始调研' }}</button>
      </form>

      <section class="research-history" aria-labelledby="research-history">
        <h2 id="research-history">调研记录</h2>
        <p v-if="listLoading" role="status" class="muted">正在读取调研记录…</p>
        <p v-else-if="!runs.length && !liveError" class="muted">当前工作区暂无调研记录。要查看之前的调研，请用原来的浏览器和访问地址打开 Noema。</p>
        <RouterLink v-for="item in runs" :key="item.id" class="research-record"
          :to="{ name: 'research', params: { id: item.id } }">
          <BookOpen :size="17" /><strong>{{ item.field }}</strong><span>{{ taskStatusNames[item.status] }} · {{ dateLabel(item.created_at) }}</span><ArrowUpRight :size="15" />
        </RouterLink>
      </section>
    </template>

    <template v-else>
      <p v-if="loading" role="status" class="muted">正在读取调研…</p>
      <p v-if="error" role="alert" class="error">{{ error }} <button class="text-link" type="button" @click="reload++">重新加载</button></p>
      <template v-if="run">
        <section class="card research-progress" aria-labelledby="research-progress">
          <div class="research-section-head">
            <h2 id="research-progress">调研进度</h2>
            <div class="research-actions">
              <RouterLink class="text-link" :to="{ name: 'tasks', query: { selected: run.task_id } }">查看活动 <ArrowUpRight :size="14" /></RouterLink>
              <button v-if="active" type="button" class="button" :disabled="acting" @click="taskAction('cancel')">取消任务</button>
              <button v-if="run.can_retry" type="button" class="button" :disabled="acting" @click="taskAction('retry')">授权并继续调研</button>
            </div>
          </div>
          <p v-if="run.error" class="error" role="alert">{{ run.error }}</p>
          <p v-if="active" role="status" class="muted">{{ run.status === 'queued' ? '等待执行' : run.stages[run.completed] }} · {{ run.completed }}/{{ run.stages.length }} 阶段完成</p>
          <progress :value="run.completed" :max="run.stages.length" aria-label="已完成调研阶段" />
          <ol class="research-stages">
            <li v-for="(stage, index) in run.stages" :key="stage" :aria-current="index === run.completed && active ? 'step' : undefined">
              <span>{{ index < run.completed ? '✓' : index + 1 }}</span>{{ stage }}
            </li>
          </ol>
          <details class="research-options">
            <summary>研究范围、检索式与资源用量</summary>
            <p v-if="run.scope.goal">{{ run.scope.goal }}</p><p v-if="run.scope.focus">{{ run.scope.focus }}</p>
            <p>{{ run.scope.year_from ?? '不限' }} 至 {{ run.scope.year_to ?? '不限' }} · {{ run.plan.concepts.join('、') }}</p>
            <ul><li v-for="query in run.plan.queries" :key="query">{{ query }}</li></ul>
            <p>本次执行已使用 {{ run.usage.requests }} / {{ run.budgets.requests }} 次学术请求，
              下载 {{ numberText(run.usage.download_bytes) }} / {{ numberText(run.budgets.download_bytes) }}，
              第 {{ run.attempts }} / {{ run.budgets.attempts }} 次执行。</p>
            <p>候选上限 {{ run.budgets.candidates }} 条，引用扩展 {{ run.budgets.graph_depth }} 层，
              每次执行最多 {{ run.budgets.seconds }} 秒，单篇 PDF 上限 {{ sizeLabel(run.budgets.file_bytes) }}。</p>
            <p v-if="run.can_retry" class="muted">继续调研会沿用当前范围和检查点，并重新授权同等的单次执行预算。</p>
            <p v-if="Object.keys(run.warnings).length" role="status" class="muted">
              <span v-for="(warning, source) in run.warnings" :key="source" class="research-warning">{{ source }} · {{ warning }}</span>
            </p>
          </details>
        </section>

        <section v-if="run.completed >= 7" aria-labelledby="research-results" class="research-results">
          <div class="research-section-head">
            <div><h2 id="research-results">论文集合</h2><p class="muted">{{ run.normalized ?? 0 }} 篇去重后记录，{{ run.papers.length }} 篇入选</p></div>
            <div class="research-actions">
              <RouterLink v-if="run.note_id" class="button" :to="{ name: 'notes', query: { id: run.note_id } }"><FileText :size="15" /> 领域导读</RouterLink>
              <RouterLink v-if="run.folder_id" class="button" :to="{ name: 'library', query: { folder: run.folder_id } }"><FolderOpen :size="16" /> 资料库文件夹</RouterLink>
            </div>
          </div>
          <p v-if="downloadFeedback" role="status">{{ downloadFeedback }}</p>
          <label v-if="run.papers.length" class="research-filter">全文筛选
            <select v-model="filters"><option value="all">全部论文</option><option value="pdf">已关联 PDF</option><option value="missing">未关联 PDF</option></select>
          </label>
          <p v-if="!papers.length" class="muted">{{ run.papers.length ? '没有符合筛选条件的论文。' : '在当前范围和预算内未发现足够相关的论文。' }}</p>
          <ol v-else class="research-papers">
            <li v-for="(paper, index) in papers" :key="paper.id" class="card research-paper">
              <div class="research-paper-top">
                <span class="research-reading-order" :aria-label="'阅读顺序 ' + (run.papers.indexOf(paper) + 1)">{{ filters === 'all' ? index + 1 : run.papers.indexOf(paper) + 1 }}</span>
                <div>
                  <h3><a :href="paper.work.url" target="_blank" rel="noopener noreferrer">{{ paper.work.title }} <ArrowUpRight :size="14" /></a></h3>
                  <p class="muted">{{ [paper.work.authors.slice(0, 4).join('、'), paper.work.date, paper.work.venue].filter(Boolean).join(' · ') }}</p>
                </div>
                <span class="research-priority">{{ paper.overrides.priority ?? paper.evaluation.priority }}</span>
              </div>
              <div class="research-paper-body">
                <p class="research-tags"><span>{{ paper.overrides.category ?? paper.evaluation.category }}</span><span v-for="tag in (paper.overrides.tags ?? paper.evaluation.tags)" :key="tag">{{ tag }}</span></p>
                <p>{{ paper.evaluation.reason }}。</p>
                <p v-if="paper.acquisition.reason" class="muted">{{ paper.acquisition.reason }}</p>
                <details class="research-paper-evidence">
                  <summary>摘要与评价依据</summary>
                  <p class="muted">{{ paper.work.abstract || '数据源未提供摘要。' }}</p>
                  <p>评价版本 {{ paper.evaluation.rule }} · 综合分 {{ paper.evaluation.score }} · 主题匹配 {{ paper.evaluation.relevance }} · 目标匹配 {{ paper.evaluation.goal }} · 候选集被引 {{ paper.evaluation.inbound }}</p>
                  <p>影响分 {{ paper.evaluation.impact }} · 方向代表性 {{ paper.evaluation.representative }} · 时效分 {{ paper.evaluation.recency }} · 分类覆盖加分 {{ paper.evaluation.coverage_bonus }}</p>
                  <p v-if="paper.acquisition.version">已获取版本 {{ paper.acquisition.version }}<span v-if="paper.acquisition.license"> · {{ paper.acquisition.license }}</span></p>
                  <ul><li v-for="record in paper.work.records" :key="record.source + record.id"><a class="text-link" :href="record.url" target="_blank" rel="noopener noreferrer">{{ record.source }} · {{ record.id }}</a></li></ul>
                  <details v-if="paper.evaluation.alternate_records?.length">
                    <summary>同名相关记录</summary>
                    <ul><li v-for="record in paper.evaluation.alternate_records" :key="record.source + record.id"><a class="text-link" :href="record.url" target="_blank" rel="noopener noreferrer">{{ record.source }} · {{ record.id }} · {{ record.version }}</a></li></ul>
                  </details>
                  <p class="muted">{{ paper.work.discoveries.join('；') }}</p>
                </details>
                <div class="research-actions">
                  <template v-if="paper.document_id">
                    <RouterLink class="text-link" :to="{ name: 'reader', params: { id: paper.document_id } }">阅读 PDF <ArrowUpRight :size="14" /></RouterLink>
                    <a class="text-link" :href="fileUrl(paper.document_id, true)" download><Download :size="14" /> 下载 PDF</a>
                  </template>
                  <button v-else-if="!active && paper.can_download" class="text-link" type="button"
                    :disabled="Boolean(downloading) || acting" @click="downloadPaper(paper)">
                    <Download :size="14" /> {{ downloading === paper.id ? '正在获取 PDF…' : '获取并下载 PDF' }}
                  </button>
                  <button v-if="!active && editing !== paper.id" class="text-link" type="button" @click="beginEdit(paper)">编辑分类与顺序</button>
                </div>
                <form v-if="editing === paper.id" class="research-edit" @submit.prevent="saveEdit(paper)">
                  <div class="research-fields">
                    <label class="field">主分类<input v-model="edit.category" required maxlength="80" /></label>
                    <label class="field">阅读优先级<select v-model="edit.priority"><option v-for="priority in readingPriorities" :key="priority">{{ priority }}</option></select></label>
                    <label class="field">同优先级内的顺序<input v-model="edit.position" type="number" required min="1" max="36" /></label>
                    <label class="field">标签<input v-model="edit.tags" placeholder="用顿号分隔，最多 8 个" /></label>
                  </div>
                  <div class="research-actions">
                    <button class="button primary" :disabled="acting">保存</button>
                    <button class="button" type="button" :disabled="acting" @click="saveEdit(paper, true)">恢复推荐</button>
                    <button class="text-link" type="button" @click="editing = ''">取消编辑</button>
                  </div>
                </form>
              </div>
            </li>
          </ol>
        </section>
      </template>
    </template>
  </div>
</template>

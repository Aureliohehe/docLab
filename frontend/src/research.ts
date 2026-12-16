import type { TaskStatus } from './api'

export const readingPriorities = ['优先阅读', '随后阅读', '按需阅读'] as const
type Priority = typeof readingPriorities[number]

export interface ResearchScope {
  field: string
  goal: string
  focus: string
  year_from: number | null
  year_to: number | null
  depth: 'quick' | 'standard' | 'deep'
  paper_limit: number
  request_limit: number | null
  download_policy: 'open_access' | 'metadata'
  download_limit: number
  download_mb: number
  index: boolean
  queries: string[]
}

export interface ResearchBudget {
  requests: number
  candidates: number
  graph_depth: number
  seconds: number
  downloads: number
  download_bytes: number
  file_bytes: number
  model_calls: number
  model_tokens: number
  concurrency: number
  attempts: number
}

export interface ResearchPlan {
  concepts: string[]
  queries: string[]
}

export interface ResearchSummary {
  id: string
  field: string
  status: TaskStatus
  error: string | null
  task_id: string
  created_at: string
  finished_at: string | null
  attempts: number
  completed: number
  warning_count: number
  folder_id: string | null
  note_id: string | null
  project_id?: string | null
  strategy?: ResearchStrategy
}

export type ResearchStrategy = 'discovery' | 'new' | 'directions' | 'citations' | 'refresh'
export type ReadingState = 'unread' | 'reading' | 'read'
export const readingStates = { unread: '未读', reading: '阅读中', read: '已读' } as const
export const researchStrategies: Record<ResearchStrategy, string> = {
  discovery: '补充遗漏论文', new: '搜索上次调研之后的论文', directions: '扩展研究方向',
  citations: '从核心论文扩展引文', refresh: '更新题录、正式版本和开放全文',
}

export interface PaperEdits {
  category: string
  priority: Priority
  position: number
  tags: string[]
}

export type PaperDraft = Omit<PaperEdits, 'tags'> & { tagsText: string }

export interface ResearchPaper {
  id: string
  position: number
  work: {
    title: string
    url: string
    authors: string[]
    abstract: string
    venue: string
    date: string
    doi: string
    arxiv: string
    kind: string
    records: { source: string; id: string; url: string; version: string }[]
    discoveries: string[]
    citation_counts: Record<string, number>
    publication?: { doi: string, url: string, source: string, kind: string }
  }
  evaluation: {
    category: string
    priority: Priority
    tags: string[]
    kind: string
    reason: string
    score: number
    relevance: number
    goal: number
    impact: number
    inbound: number
    representative: number
    recency: number
    coverage_bonus: number
    alternate_records?: { source: string; id: string; url: string; version: string }[]
    rule: string
  }
  overrides: Partial<PaperEdits>
  acquisition: {
    status?: 'pending' | 'failed' | 'unavailable' | 'reused' | 'imported' | 'skipped' | 'budget'
    reason?: string
    url?: string
    version?: string
    license?: string
  }
  document_id: string | null
  can_download: boolean
  run_id?: string
  reading_state?: ReadingState
  first_run_id?: string
}

interface ResearchUsage {
  requests: number
  candidates: number
  download_attempts: number
  download_bytes: number
}

export interface ResearchRun extends ResearchSummary {
  scope: ResearchScope
  plan: ResearchPlan
  stages: string[]
  rule: string
  budgets: ResearchBudget
  usage: ResearchUsage
  totals: ResearchUsage
  normalized: number | null
  relevant: number | null
  warnings: Record<string, string>
  stage_error: { stage: number; message: string } | null
  can_retry: boolean
  papers: ResearchPaper[]
  changes?: ResearchChanges | null
}

interface ChangePaper { work_id: string, title: string }

export interface ResearchChanges {
  new_discoveries?: { identity: string, title: string, url: string }[]
  new_papers: ChangePaper[]
  new_important: ChangePaper[]
  new_full_text: ChangePaper[]
  metadata: (ChangePaper & { fields: string[] })[]
  priorities: (ChangePaper & { from: string, to: string })[]
  directions: string[]
  versions: (ChangePaper & { doi: string })[]
  coverage: { queries: string[], year_from: number | null, year_to: number | null, since: string | null,
    candidates: number, normalized: number | null, relevant: number | null, warnings: Record<string, string>, rule: string }
}

export interface ResearchProjectSummary {
  id: string
  scope: ResearchScope
  folder_id: string | null
  guide_id: string | null
  created_at: string
  updated_at: string
}

export interface ResearchProject extends ResearchProjectSummary {
  papers: ResearchPaper[]
  runs: ResearchSummary[]
  last_change_run_id: string | null
  notes: { id: string, title: string }[]
}

export function researchReturn(run: unknown, project?: unknown) {
  if (typeof project === 'string' && /^[a-f0-9]{32}$/.test(project)) {
    return { name: 'research-project', params: { projectId: project } }
  }
  return typeof run === 'string' && /^[a-f0-9]{32}$/.test(run) ? { name: 'research', params: { id: run } } : undefined
}

export function researchStatus(run: Pick<ResearchSummary, 'status' | 'warning_count'>, failedFullText = false) {
  if (run.status === 'succeeded' && (run.warning_count || failedFullText)) return '部分成功'
  return { queued: '待启动', running: '正在执行', succeeded: '已完成', failed: '失败', cancelled: '已取消' }[run.status]
}

const publicationVenues = new Map([
  ['arxiv', 'arXiv'],
  ['neural information processing systems', 'Neural Information Processing Systems'],
  ['transactions on machine learning research', 'Transactions on Machine Learning Research'],
  ['international conference on machine learning', 'International Conference on Machine Learning'],
])

export function publicationLine(work: ResearchPaper['work']) {
  const authors = work.authors.map((author) => author.trim()).filter(Boolean)
  const byline = authors.slice(0, 3).join('、') + (authors.length > 3 ? ' 等' : '')
  const date = work.date.trim()
  const parts = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/.exec(date)
  let publicationDate = date
  if (parts) {
    const [, year, month, day] = parts
    // Aggregated venue records can use January 1 for year-only dates.
    const yearOnly = month === '01' && day === '01'
      && work.records.some((record) => record.source === 'OpenAlex')
    publicationDate = year + '年'
      + (month && !yearOnly ? Number(month) + '月' : '')
      + (day && !yearOnly ? Number(day) + '日' : '')
  }
  const venue = work.venue.trim().replace(/\s+/g, ' ')
  return [byline, publicationVenues.get(venue.toLowerCase()) ?? venue, publicationDate].filter(Boolean).join(' · ')
}

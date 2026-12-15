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
  attempts: number
  completed: number
  folder_id: string | null
  note_id: string | null
}

export interface PaperEdits {
  category: string
  priority: Priority
  position: number
  tags: string[]
}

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
}

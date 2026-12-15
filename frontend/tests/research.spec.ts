import { expect, test } from '@playwright/test'
import type { ResearchRun, ResearchSummary } from '../src/research'

const source = 'https://doi.org/10.1234/test'
const id = 'a'.repeat(32)
const paperId = 'b'.repeat(32)
const taskId = 'c'.repeat(32)
const common: ResearchSummary = {
  id, field: 'KV Cache Management', status: 'succeeded', error: null, task_id: taskId,
  created_at: '2026-12-15T08:00:00Z', completed: 10, attempts: 1, folder_id: 'd'.repeat(32), note_id: 'e'.repeat(32),
}
const usage = { requests: 8, candidates: 20, download_attempts: 1, download_bytes: 0 }
const run: ResearchRun = {
  ...common,
  scope: { field: common.field, goal: '', focus: '', year_from: null, year_to: null, depth: 'standard', paper_limit: 16,
    request_limit: null, download_policy: 'open_access', download_limit: 5, download_mb: 48, index: false, queries: [] },
  plan: { concepts: ['KV cache'], queries: ['KV cache', 'KV cache eviction'] },
  stages: ['确定范围', '生成检索计划', '发现论文', '规范化与去重', '筛选相关论文', '分析引用与代表性',
    '编排阅读集合', '检查开放获取位置', '下载、校验与导入', '生成领域导读'],
  rule: 'noema-discovery-4',
  budgets: { requests: 24, candidates: 300, seconds: 150, graph_depth: 1, downloads: 5,
    download_bytes: 48 * 1024 ** 2, file_bytes: 16 * 1024 ** 2, model_tokens: 0, model_calls: 0,
    concurrency: 1, attempts: 3 },
  usage, totals: usage, warnings: { OpenAlex: '请求受限（429）' }, normalized: 18, relevant: 6, stage_error: null, can_retry: false,
  papers: [{
    id: paperId, position: 1, document_id: null, can_download: false, overrides: {},
    work: { title: 'Generated Cache Study', date: '2024', doi: '10.1234/test', arxiv: '', kind: 'article',
      url: source, authors: ['Q. Example'], abstract: 'A generated text fixture for the research interface.',
      venue: 'Test Record', discoveries: ['Crossref · KV cache'], citation_counts: {},
      records: [{ source: 'Crossref', id: '10.1234/test', url: source, version: 'article' }] },
    evaluation: { category: '缓存复用', tags: ['复用'], priority: '随后阅读', kind: '重要技术路线论文', reason: '匹配缓存复用',
      score: .68, relevance: .72, goal: 0, impact: .1, inbound: 0, representative: .5, recency: .8,
      coverage_bonus: .045, rule: 'noema-discovery-4' },
    acquisition: { status: 'unavailable', reason: '数据源未提供受支持的开放 PDF 位置' },
  }],
}

test('研究页支持授权、检索词预览、证据与集合编辑', async ({ page }) => {
  await page.route('**/api/research', async (route) => {
    if (route.request().method() === 'POST') {
      expect(route.request().postDataJSON()).toMatchObject({ field: common.field, consent: true, download_policy: 'metadata',
        queries: ['KV cache', 'KV cache eviction'] })
      await route.fulfill({ status: 202, json: { data: run } })
    } else await route.fulfill({ json: { data: [] } })
  })
  await page.route('**/api/research/plan', (route) => route.fulfill({ json: { data: { ...run.plan, budgets: run.budgets } } }))
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: run } }))
  await page.route('**/api/research/' + id + '/papers/' + paperId, async (route) => {
    const override = route.request().postDataJSON()
    expect(override.category).toBe('系统设计')
    await route.fulfill({ json: { data: { ...run, papers: [{ ...run.papers[0], overrides: override }] } } })
  })
  await page.goto('/')
  await page.getByRole('link', { name: '研究', exact: true }).click()
  await page.getByLabel('研究领域').fill(common.field)
  await expect(page.getByRole('radio', { name: '仅收集论文题录' })).toBeChecked()
  await page.getByRole('radio', { name: '自动获取开放 PDF 并导入资料库' }).check()
  await expect(page.getByText('本次最多尝试获取 5 篇开放 PDF', { exact: false })).toBeVisible()
  await page.getByRole('radio', { name: '仅收集论文题录' }).check()
  await page.getByText('范围与资源设置').click()
  await page.getByRole('button', { name: '生成并预览检索词' }).click()
  await expect(page.getByLabel('自定义检索词')).toHaveValue('KV cache\nKV cache eviction')
  await page.getByRole('button', { name: '授权并开始调研' }).click()
  await expect(page.getByRole('heading', { name: common.field })).toBeVisible()
  await expect(page.getByRole('link', { name: '领域导读' })).toHaveAttribute('href', '/notes?id=' + common.note_id)
  await expect(page.getByRole('link', { name: '资料库文件夹' })).toHaveAttribute('href', '/library?folder=' + common.folder_id)
  await page.getByLabel('全文筛选').selectOption('missing')
  await expect(page.getByText('数据源未提供受支持的开放 PDF 位置')).toBeVisible()
  await page.getByText('摘要与评价依据').click()
  await expect(page.getByRole('link', { name: 'Crossref · 10.1234/test' })).toHaveAttribute('href', source)
  await page.getByRole('button', { name: '编辑分类与顺序' }).click()
  await page.getByLabel('主分类').fill('系统设计')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByText('系统设计', { exact: true })).toBeVisible()
})

test('用户可逐篇获取开放 PDF 并由浏览器保存', async ({ page }) => {
  const documentId = 'f'.repeat(32)
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: {
    ...run, papers: [{ ...run.papers[0], can_download: true }],
  } } }))
  let acquisitions = 0
  await page.route('**/api/research/' + id + '/papers/' + paperId + '/acquire', async (route) => {
    acquisitions++
    expect(route.request().postDataJSON()).toEqual({ consent: true })
    await route.fulfill({ json: { data: { document_id: documentId } } })
  })
  await page.route('**/api/documents/' + documentId + '/file?download=true', (route) => route.fulfill({
    contentType: 'application/pdf',
    headers: { 'Content-Disposition': 'attachment; filename="paper.pdf"' },
    body: '%PDF-1.7',
  }))
  await page.goto('/research/' + id)
  const button = page.getByRole('button', { name: '获取并下载 PDF' })
  await expect(button).toBeVisible()
  expect(acquisitions).toBe(0)
  const downloaded = page.waitForEvent('download')
  await button.click()
  expect((await downloaded).suggestedFilename()).toBe('paper.pdf')
  expect(acquisitions).toBe(1)
  await expect(page.getByRole('link', { name: '下载 PDF' })).toHaveAttribute(
    'href', '/api/documents/' + documentId + '/file?download=true')
})

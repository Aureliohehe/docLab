import { expect, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { ResearchRun, ResearchSummary } from '../src/research'

const source = 'https://doi.org/10.1234/test'
const id = 'a'.repeat(32)
const paperId = 'b'.repeat(32)
const taskId = 'c'.repeat(32)
const common: ResearchSummary = {
  id, field: 'KV Cache Management', status: 'succeeded', error: null, task_id: taskId,
  created_at: '2026-12-15T08:00:00Z', finished_at: '2026-12-15T08:02:00Z',
  completed: 10, warning_count: 1, attempts: 1, folder_id: 'd'.repeat(32), note_id: 'e'.repeat(32),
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
  await expect(page.getByRole('link', { name: '领域导读' })).toHaveAttribute('href', '/notes?id=' + common.note_id + '&research=' + id)
  await expect(page.getByRole('link', { name: '资料库文件夹' })).toHaveAttribute('href', '/library?folder=' + common.folder_id + '&research=' + id)
  await page.getByLabel('全文筛选').selectOption('missing')
  await expect(page.getByText('无可获取的开放全文')).toBeVisible()
  await page.getByText('摘要与评价依据').click()
  await expect(page.getByText('数据源未提供受支持的开放 PDF 位置')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Crossref · 10.1234/test' })).toHaveAttribute('href', source)
  await page.getByRole('button', { name: '编辑分类与顺序' }).click()
  await page.getByLabel('主分类').fill('系统设计')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.locator('.research-category')).toContainText('系统设计')
})

test('开放 PDF 获取失败后可重试，导入与下载各自操作', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('paper.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Research download fixture'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const source = await page.request.post('/api/documents', {
    multipart: { file: { name: 'paper.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) } },
  })
  expect(source.ok()).toBe(true)
  const documentId = (await source.json()).data.id
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: {
    ...run, papers: [{ ...run.papers[0], can_download: true }],
  } } }))
  let acquisitions = 0
  await page.route('**/api/research/' + id + '/papers/' + paperId + '/acquire', async (route) => {
    acquisitions++
    expect(route.request().postDataJSON()).toEqual({ consent: true })
    if (acquisitions === 1) {
      await route.fulfill({ status: 502, json: { error: { code: 'open_pdf_failed', message: '开放地址超时。' } } })
      return
    }
    await route.fulfill({ json: { data: { document_id: documentId } } })
  })
  await page.goto('/research/' + id)
  const button = page.getByRole('button', { name: '获取并导入 PDF' })
  await expect(button).toBeVisible()
  expect(acquisitions).toBe(0)
  await button.click()
  await expect(page.getByRole('alert').filter({ hasText: '开放地址超时。' })).toBeVisible()
  await page.getByLabel('全文筛选').selectOption('failed')
  await expect(page.getByRole('button', { name: '重试获取 PDF' })).toBeVisible()
  await page.getByLabel('全文筛选').selectOption('all')
  const downloads: string[] = []
  page.on('download', (download) => downloads.push(download.suggestedFilename()))
  await page.getByRole('button', { name: '重试获取 PDF' }).click()
  await expect(page.getByText('已关联本地 PDF')).toBeVisible()
  await expect(page.getByRole('link', { name: '阅读 PDF' })).toHaveAttribute('href', '/reader/' + documentId + '?research=' + id)
  expect(downloads).toEqual([])
  const downloaded = page.waitForEvent('download')
  await page.getByRole('link', { name: '下载 PDF' }).click()
  expect((await downloaded).suggestedFilename()).toBe('paper.pdf')
  expect(acquisitions).toBe(2)
  await expect(page.getByRole('link', { name: '下载 PDF' })).toHaveAttribute(
    'href', '/api/documents/' + documentId + '/file?download=true')
})

test('调研状态轮询保留焦点，展示降级和可恢复的失败及取消', async ({ page }) => {
  let next: ResearchRun = { ...run, status: 'queued', completed: 0, finished_at: null, papers: [], warnings: {} }
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: next } }))
  await page.route('**/api/tasks/' + taskId + '/retry', async (route) => {
    next = { ...next, status: 'running', finished_at: null, error: null, stage_error: null, can_retry: false }
    await route.fulfill({ json: { data: { id: taskId, status: 'running', operation: 'research', progress: null } } })
  })
  await page.route('**/api/tasks/' + taskId + '/cancel', async (route) => {
    next = { ...next, status: 'cancelled', can_retry: true }
    await route.fulfill({ json: { data: { id: taskId, status: 'cancelled', operation: 'research', progress: null } } })
  })
  await page.goto('/research/' + id)
  await expect(page.getByText('待启动', { exact: true })).toBeVisible()
  const cancel = page.getByRole('button', { name: '取消调研' })
  await cancel.focus()
  next = { ...run, status: 'running', completed: 7, finished_at: null }
  await expect(page.getByText('正在执行', { exact: true })).toBeVisible()
  await expect(page.getByRole('progressbar')).toHaveAttribute('value', '7')
  await expect(cancel).toBeFocused()
  await expect(page.getByText('OpenAlex · 请求受限（429）')).toBeVisible()
  await expect(page.getByText('已发现候选')).toBeVisible()
  next = { ...next, status: 'running', completed: 8, usage: { ...usage, candidates: 26 } }
  await expect(page.getByRole('progressbar')).toHaveAttribute('value', '8')
  await expect(cancel).toBeFocused()
  next = { ...next, status: 'failed', can_retry: true,
    stage_error: { stage: 9, message: '达到本次执行预算。' } }
  await expect(page.getByText('失败', { exact: true })).toBeVisible()
  await expect(page.getByText(/达到本次执行预算/)).toBeVisible()
  await page.getByRole('button', { name: '授权并继续调研' }).click()
  await expect(cancel).toBeVisible()
  await cancel.click()
  await expect(page.getByText('已取消', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '授权并继续调研' }).click()
  await expect(cancel).toBeVisible()
  next = run
  await expect(page.getByText('部分成功', { exact: true })).toBeVisible()
  await expect(page.locator('.research-process-details')).not.toHaveAttribute('open', '')
})

test('移动窄窗可浏览长集合，保留年份精度并按分类和标题筛选', async ({ page }) => {
  const longTitle = 'LongTitleWithoutWhitespace'.repeat(16)
  const large = Array.from({ length: 108 }, (_, index) => ({
    ...run.papers[0], id: index.toString(16).padStart(32, '0'), position: index + 1,
    work: { ...run.papers[0].work, title: index ? 'Paper ' + index : longTitle, authors: [], venue: '',
      date: !index ? '2024' : index === 1 ? '2025-01-01' : '',
      records: [{ source: 'OpenAlex', id: 'W' + index, url: source, version: 'article' }],
    },
    evaluation: { ...run.papers[0].evaluation, category: index % 2 ? '分层与卸载' : '缓存复用',
      tags: ['缓存复用', '缓存复用', '重要技术路线论文', '复用'] },
  }))
  await page.setViewportSize({ width: 375, height: 812 })
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' })
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: { ...run, papers: large, warnings: {}, warning_count: 0 } } }))
  await page.goto('/research/' + id)
  await expect(page.locator('.research-run-status')).toHaveText('已完成')
  await expect(page.locator('.research-paper')).toHaveCount(108)
  await expect(page.getByText('2024年')).toBeVisible()
  await expect(page.getByText('2025年', { exact: true })).toBeVisible()
  await expect(page.locator('.research-paper').first().locator('.research-tags li')).toHaveText(['复用'])
  await expect(page.getByRole('heading', { name: longTitle })).toBeVisible()
  expect(await page.locator('#main-content').evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1)
  await page.getByRole('button', { name: '按分类', exact: true }).click()
  await expect(page.getByRole('heading', { name: '分层与卸载 54 篇' })).toBeVisible()
  await page.getByLabel('研究方向').selectOption('分层与卸载')
  await expect(page.locator('.research-paper')).toHaveCount(54)
  await page.getByLabel('阅读优先级筛选').selectOption('优先阅读')
  await expect(page.getByText('没有符合筛选条件的论文。')).toBeVisible()
  await page.getByRole('button', { name: '清除筛选', exact: true }).click()
  await page.getByRole('searchbox', { name: '搜索论文标题' }).fill('Paper 107')
  await expect(page.locator('.research-paper')).toHaveCount(1)
  const evidence = page.getByRole('button', { name: '摘要与评价依据' })
  await evidence.focus()
  await expect(evidence).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(evidence).toHaveAttribute('aria-expanded', 'true')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true)
  expect(await evidence.evaluate((element) => getComputedStyle(element).animationName)).toBe('none')
  const result = await new AxeBuilder({ page }).include('.research-page').withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
  expect(result.violations).toEqual([])
})

test('结果页返回时恢复筛选、展开内容与原焦点', async ({ page }) => {
  const papers = Array.from({ length: 24 }, (_, index) => ({
    ...run.papers[0], id: index.toString(16).padStart(32, '0'), position: index + 1,
    work: { ...run.papers[0].work, title: 'Return paper ' + index },
    document_id: 'f'.repeat(32),
  }))
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: { ...run, papers } } }))
  await page.goto('/research/' + id)
  await page.getByLabel('全文筛选').selectOption('pdf')
  const row = page.locator('.research-paper').nth(14)
  const evidence = row.getByRole('button', { name: '摘要与评价依据' })
  await evidence.click()
  const read = row.getByRole('link', { name: '阅读 PDF' })
  await read.scrollIntoViewIfNeeded()
  const scroll = await page.locator('#main-content').evaluate((element) => element.scrollTop)
  await read.click()
  await page.getByRole('link', { name: '返回调研' }).first().click()
  await expect(page.getByLabel('全文筛选')).toHaveValue('pdf')
  await expect(evidence).toHaveAttribute('aria-expanded', 'true')
  await expect(read).toBeFocused()
  expect(Math.abs(await page.locator('#main-content').evaluate((element) => element.scrollTop) - scroll)).toBeLessThan(100)
  for (const name of ['领域导读', '资料库文件夹']) {
    await page.getByRole('link', { name, exact: true }).click()
    await page.getByRole('link', { name: '返回调研' }).click()
    await expect(page.getByLabel('全文筛选')).toHaveValue('pdf')
  }
})

test('新工作区和零入选有独立的空状态', async ({ page }) => {
  await page.route('**/api/research', (route) => route.fulfill({ json: { data: [] } }))
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: { ...run, papers: [], warnings: {} } } }))
  await page.goto('/research')
  await expect(page.getByText('当前工作区暂无调研记录。')).toBeVisible()
  await expect(page.getByRole('button', { name: '授权并开始调研' })).toBeDisabled()
  await expect(page.getByLabel('研究目标')).toBeHidden()
  await page.goto('/research/' + id)
  await expect(page.getByText('当前范围内没有入选论文。')).toBeVisible()
  await expect(page.getByRole('searchbox', { name: '搜索论文标题' })).toHaveCount(0)
})

test('研究项目继续调研、保存阅读状态和笔记关联', async ({ page }) => {
  const projectId = '9'.repeat(32)
  const projectPath = '/research/projects/' + projectId
  const paper = { ...run.papers[0], reading_state: 'unread', run_id: id }
  const note = { id: '8'.repeat(32), title: '项目笔记' }
  const project = { id: projectId, scope: run.scope, guide_id: common.note_id, folder_id: common.folder_id,
    created_at: common.created_at, updated_at: common.finished_at, papers: [paper], notes: [] as typeof note[],
    runs: [{ ...common, project_id: projectId }], last_change_run_id: id }
  await page.route('**/api/research/projects', (route) => route.fulfill({ json: { data: [project] } }))
  await page.route('**/api/research/projects/' + projectId, (route) => route.fulfill({ json: { data: project } }))
  await page.route('**/api/notes', (route) => route.fulfill({ json: { data: [note] } }))
  await page.route('**/api/research/projects/' + projectId + '/notes/' + note.id, (route) => {
    expect(route.request().method()).toBe('PUT')
    project.notes = [note]
    return route.fulfill({ json: { data: note } })
  })
  await page.route('**/api/research/projects/' + projectId + '/papers/' + paperId, (route) => {
    expect(route.request().postDataJSON()).toEqual({ reading_state: 'read' })
    paper.reading_state = 'read'
    return route.fulfill({ json: { data: { id: paperId, reading_state: 'read', overrides: {} } } })
  })
  await page.route('**/api/research/' + id, (route) => route.fulfill({ json: { data: { ...run, project_id: projectId } } }))
  await page.route('**/api/research', (route) => {
    if (route.request().method() === 'POST') {
      expect(route.request().postDataJSON()).toMatchObject({ project_id: projectId, strategy: 'citations', seed_id: paperId, consent: true,
        request_id: expect.stringMatching(/^[0-9a-f]{32}$/) })
      return route.fulfill({ status: 202, json: { data: { ...run, project_id: projectId } } })
    }
    return route.fulfill({ json: { data: [] } })
  })
  await page.goto('/research')
  await page.getByRole('link', { name: /KV Cache Management/ }).click()
  await expect(page).toHaveURL(projectPath)
  await expect(page.getByRole('heading', { name: '历史调研' })).toBeVisible()
  await page.getByLabel(/^阅读状态 · /).selectOption('read')
  await page.reload()
  await expect(page.getByLabel(/^阅读状态 · /)).toHaveValue('read')
  await page.getByLabel('阅读状态筛选').selectOption('unread')
  await expect(page.getByText('没有符合筛选条件的论文。')).toBeVisible()
  await page.getByLabel('阅读状态筛选').selectOption('')
  await page.getByText('关联已有笔记', { exact: true }).click()
  await page.getByLabel('选择要关联的笔记').selectOption(note.id)
  await page.getByRole('button', { name: '关联笔记', exact: true }).click()
  await expect(page.getByRole('link', { name: note.title })).toHaveAttribute('href', '/notes?id=' + note.id + '&researchProject=' + projectId)
  await page.getByRole('button', { name: '继续调研', exact: true }).click()
  await page.getByLabel('本轮目标').selectOption('citations')
  await page.getByLabel('核心论文').selectOption(paperId)
  await page.getByRole('button', { name: '授权并开始调研' }).click()
  await expect(page.getByRole('link', { name: '返回研究项目' })).toHaveAttribute('href', projectPath)
})

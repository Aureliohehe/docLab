import { mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

async function capture(page: Page, name: string) {
  const directory = process.env.DOCLAB_REPORT_SCREENSHOTS
  if (directory && test.info().project.name === 'chromium') {
    mkdirSync(directory, { recursive: true })
    await page.screenshot({ path: join(directory, name + '.png'), animations: 'disabled' })
  }
}

async function selectPdfText(page: Page, text: string) {
  await page.locator('.pdf-slot[aria-current="page"] .textLayer').getByText(text, { exact: true }).evaluate((element) => {
    const range = document.createRange()
    range.selectNodeContents(element)
    const selection = window.getSelection()!
    selection.removeAllRanges()
    selection.addRange(range)
  })
}

async function openReadingActions(page: Page) {
  await page.getByLabel('更多阅读操作', { exact: true }).click()
}

test('活动暂不可用时仍能打开工作区，恢复后能读取任务', async ({ page }) => {
  await page.route('**/api/tasks', async (route) => {
    await route.fulfill({ status: 503, json: { error: { code: 'test_unavailable', message: '暂时无法读取任务。' } } })
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '你的空间' })).toBeVisible()
  const homeActivity = page.getByRole('region', { name: '最近活动' })
  await expect(homeActivity.getByRole('alert')).toContainText('暂时无法读取任务。')
  await expect(homeActivity.getByRole('button', { name: '重试' })).toBeEnabled()
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '资料库' }).click()
  await expect(page.getByText('还没有文档')).toBeVisible()
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '活动' }).click()
  const error = page.getByRole('alert').filter({ hasText: '暂时无法读取任务。' })
  await expect(error).toBeVisible()
  await expect(page.getByText('暂无历史任务')).toHaveCount(0)
  await page.unroute('**/api/tasks')
  await error.getByRole('button', { name: '重试' }).click()
  await expect(page.getByText('暂无历史任务')).toBeVisible()
  await expect(error).toHaveCount(0)
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '首页' }).click()
  await expect(homeActivity.getByText('暂无处理记录。')).toBeVisible()
})

test('管理、阅读并提取真实 PDF', async ({ page }, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const pdf = testInfo.outputPath('course-research.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Course Research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  if (process.env.DOCLAB_E2E_PRODUCTION === '1') {
    const font = await page.request.get('/pdfjs/standard_fonts/LiberationSans-Bold.ttf')
    expect(font.ok()).toBe(true)
  }
  await expect(page.getByRole('heading', { name: '你的空间' })).toBeVisible()
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await expect(page.getByRole('link', { name: 'course-research.pdf', exact: true })).toBeVisible()
  const cover = page.locator('.recent-document .document-cover img').first()
  await expect(cover).toHaveAttribute('src', /^data:image\/(webp|png);/)
  expect(await cover.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true)
  await capture(page, 'workspace')
  await page.getByRole('navigation').getByRole('link', { name: '资料库' }).click()
  await page.getByRole('button', { name: '新建文件夹' }).click()
  await page.getByLabel('文件夹名称').fill('课程论文')
  await expect(page.getByLabel('文件夹名称')).toHaveValue('课程论文')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  const actions = page.getByLabel('更多操作 course-research.pdf')
  await actions.focus()
  await page.keyboard.press('Enter')
  const edit = page.getByRole('button', { name: '编辑文档 course-research.pdf' })
  await page.keyboard.press('Tab')
  await expect(edit).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(actions).toBeFocused()
  await actions.click()
  await edit.click()
  await page.getByLabel('文件夹', { exact: true }).selectOption({ label: '课程论文' })
  await page.getByLabel('标签', { exact: true }).fill('证据，Web')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await page.getByRole('button', { name: '收藏 course-research.pdf' }).click()
  await expect(page.getByRole('button', { name: '取消收藏 course-research.pdf' })).toBeVisible()
  await expect(page.getByText(/PDF · 3 页 · .* KB/)).toBeVisible()
  await page.getByRole('list', { name: '文件列表' }).getByRole('button', { name: '证据', exact: true }).click()
  await expect(page.getByRole('combobox', { name: '筛选标签' })).toHaveValue('证据')
  await capture(page, 'library-list')
  await page.getByRole('navigation', { name: '资料库分类' }).getByRole('button', { name: '我的收藏', exact: true }).click()
  await page.getByRole('searchbox').fill('证据')
  await page.getByRole('link', { name: 'course-research.pdf', exact: true }).click()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '上传 PDF', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /搜索文档.*Ctrl/ })).toHaveCount(0)
  expect(await page.getByLabel('PDF 第 1 页', { exact: true }).evaluate((canvas: HTMLCanvasElement) => {
    const pixels = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data
    return pixels.some((value, index) => index % 4 === 0 && value < 50)
  })).toBe(true)
  await page.getByRole('button', { name: '折叠 Methods and evidence' }).click()
  await expect(page.getByRole('button', { name: 'Reference notes' })).toBeHidden()
  await page.getByRole('button', { name: '展开 Methods and evidence' }).click()
  const chapter = page.getByRole('button', { name: 'Reference notes' })
  await chapter.click()
  await expect(chapter).toHaveAttribute('aria-current', 'location')
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  const zoom = await page.locator('.zoom-label').textContent()
  await page.getByRole('button', { name: '放大' }).click()
  await expect(page.locator('.zoom-label')).not.toHaveText(zoom!)
  await page.getByRole('searchbox', { name: '搜索 PDF 文本' }).fill('Final conclusion')
  await page.getByRole('button', { name: '开始文内搜索' }).click()
  await expect(page.getByText('在 1 页找到结果')).toBeVisible()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('3')
  await expect(page.locator('.search-hit mark')).toHaveText('Final conclusion')
  await page.reload()
  await expect(page.getByLabel('PDF 第 3 页', { exact: true })).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '首页' }).click()
  const continueReading = page.getByRole('link', { name: '继续阅读 course-research.pdf' })
  await expect(continueReading).toHaveAccessibleDescription('第 3 / 3 页')
  await continueReading.click()
  await expect(page.getByLabel('PDF 第 3 页', { exact: true })).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '资料库' }).click()
  await page.getByRole('navigation', { name: '资料库分类' }).getByRole('button', { name: '最近阅读' }).click()
  await expect(page.getByRole('link', { name: '继续阅读 course-research.pdf，第 3 / 3 页' })).toBeVisible()
  await page.getByRole('link', { name: 'course-research.pdf', exact: true }).click()
  await expect(page.getByLabel('PDF 第 3 页', { exact: true })).toBeVisible()
  await openReadingActions(page)
  await page.getByRole('link', { name: '提取页面' }).click()
  await page.getByLabel('页码范围').fill('3')
  await page.getByRole('button', { name: '开始处理' }).click()
  await expect(page.getByText('已完成')).toBeVisible()
  await capture(page, 'result')
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: /extract.pdf/ }).click()
  expect((await download).suggestedFilename()).toBe('course-research-extract.pdf')
  await page.getByRole('navigation').getByRole('link', { name: '首页' }).click()
  const homeArtifact = page.locator('.workspace-activity').getByRole('link', { name: /course-research-extract.pdf/ })
  await expect(homeArtifact).toBeVisible()
  const renamedDownload = page.waitForEvent('download')
  await homeArtifact.click()
  expect((await renamedDownload).suggestedFilename()).toBe('course-research-extract.pdf')
  await page.getByRole('navigation').getByRole('link', { name: '活动' }).click()
  await expect(page).toHaveURL(/\/tasks(?:\?|$)/)
  const history = page.getByRole('table', { name: '历史任务' })
  await expect(history.getByText('已完成', { exact: true })).toBeVisible()
  await expect(history.getByRole('link', { name: 'course-research.pdf' })).toBeVisible()
  await page.getByRole('combobox', { name: '筛选任务类型' }).selectOption('extract')
  await page.getByRole('searchbox', { name: '搜索任务、文档或产物' }).fill('course-research')
  await expect(history.getByRole('columnheader', { name: '关联文档' })).toBeVisible()
  await capture(page, 'task-center')
  await history.getByRole('button', { name: '查看提取页面详情' }).click()
  await expect(page.getByRole('heading', { name: '执行记录' })).toBeVisible()
  await expect(page.getByText('页码范围', { exact: true })).toBeVisible()
  await capture(page, 'task-details')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('heading', { name: '执行记录' })).toBeHidden()
  await page.reload()
  await expect(page.getByRole('link', { name: /extract.pdf/ })).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '资料库' }).click()
  await actions.click()
  await page.getByRole('button', { name: '删除文档 course-research.pdf' }).click()
  await page.getByRole('button', { name: '确认删除' }).click()
  await expect(page.getByText('还没有文档')).toBeVisible()
  expect(errors).toEqual([])
})

test('PDF 鼠标滚轮可跨页连续阅读并恢复上次页码', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('continuous-reading.pdf')
  execFileSync('uv', ['run', 'python', '-c', `
from reportlab.pdfgen.canvas import Canvas
import sys
pdf = Canvas(sys.argv[1])
for number in range(1, 17):
    width, height = (780, 490) if number % 2 == 0 else (612, 792)
    pdf.setPageSize((width, height))
    pdf.drawString(50, height - 55, f"Continuous reading page {number}")
    pdf.showPage()
pdf.save()
`, pdf], { cwd: fileURLToPath(new URL('../../backend/', import.meta.url)) })
  await page.setViewportSize({ width: 1280, height: 850 })
  await page.goto('/')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await page.getByRole('link', { name: 'continuous-reading.pdf', exact: true }).click()

  const surface = page.getByRole('region', { name: 'PDF 页面' })
  const counter = page.getByLabel('页码', { exact: true })
  const second = page.locator('.pdf-slot[data-page-number="2"]')
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeAttached()
  const secondOffset = await second.evaluate((element) =>
    element.getBoundingClientRect().top - element.closest('.pdf-surface')!.getBoundingClientRect().top)
  await surface.hover()
  await page.mouse.wheel(0, Math.floor(secondOffset) + 20)
  await expect(counter).toHaveValue('2')
  await expect(second).toHaveAttribute('aria-current', 'page')
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeInViewport()

  await page.mouse.wheel(0, -Math.ceil(secondOffset))
  await expect(counter).toHaveValue('1')
  await page.mouse.wheel(0, Math.ceil(secondOffset) + 20)
  await expect(counter).toHaveValue('2')
  await page.reload()
  await expect(counter).toHaveValue('2')
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeInViewport()

  await counter.fill('16')
  await counter.press('Enter')
  await expect(counter).toHaveValue('16')
  await expect(page.getByLabel('PDF 第 16 页', { exact: true })).toBeInViewport()
  expect(await page.locator('.pdf-surface canvas').count()).toBeLessThanOrEqual(12)
  await page.getByRole('button', { name: '上一页', exact: true }).click()
  await expect(counter).toHaveValue('15')
  await expect(page.getByLabel('PDF 第 15 页', { exact: true })).toBeInViewport()
})

test('网格、批量移动、公式预览与模型连接使用真实工作区数据', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('workspace-grid.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Grid Research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.goto('/')
  await page.getByRole('heading', { name: '你的空间' }).waitFor()
  const data = await page.evaluateHandle((content) => {
    const transfer = new DataTransfer()
    transfer.items.add(new File([Uint8Array.from(content)], 'workspace-grid.pdf', { type: 'application/pdf' }))
    return transfer
  }, [...readFileSync(pdf)])
  await page.locator('.home-import').dispatchEvent('drop', { dataTransfer: data })
  await expect(page.getByRole('link', { name: 'workspace-grid.pdf', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '上传 PDF', exact: true })).toHaveCount(1)
  const fileActions = page.locator('.file-actions summary')
  await fileActions.focus()
  await page.keyboard.press('Enter')
  const question = page.getByRole('link', { name: '文档问答', exact: true })
  await expect(question).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: '打开文档', exact: true })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(question).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(fileActions).toBeFocused()
  await expect(question).toBeHidden()
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: '添加收藏' }).click()
  await expect(page.getByRole('button', { name: '取消收藏' })).toBeVisible()
  await page.getByRole('button', { name: /^向文档提问/ }).click()
  const picker = page.getByRole('dialog', { name: '向文档提问' })
  await expect(picker.getByRole('combobox', { name: '文档' })).toHaveValue(/.+/)
  await picker.getByRole('button', { name: '打开研究助手' }).click()
  await expect(page).toHaveURL(/\/reader\/[^?]+\?assistant=question$/)
  await expect(page.getByRole('complementary', { name: '研究助手' })).toBeVisible()
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '首页' }).click()
  await expect(page.getByText('未建立索引', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: /^文档索引/ }).click()
  await page.getByRole('dialog', { name: '文档索引' }).getByRole('button', { name: '打开研究助手' }).click()
  await expect(page.getByRole('button', { name: '建立索引' })).toBeFocused()
  await page.getByRole('navigation').getByRole('link', { name: '资料库' }).click()
  await page.getByRole('button', { name: '网格视图' }).click()
  await expect(page.locator('.document-grid .document-cover img')).toBeVisible()
  await page.getByRole('button', { name: '新建文件夹' }).click()
  await page.getByLabel('文件夹名称').fill('阅读研究')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await page.getByText('选择当前结果', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '选择 workspace-grid.pdf' })).toBeChecked()
  await page.getByRole('button', { name: '移动到文件夹' }).click()
  await page.getByLabel('文件夹', { exact: true }).selectOption({ label: '阅读研究' })
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await page.getByRole('navigation', { name: '资料库分类' }).getByRole('button', { name: '阅读研究' }).click()
  await expect(page.getByRole('link', { name: 'workspace-grid.pdf', exact: true })).toBeVisible()
  await capture(page, 'library-grid')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles({
    name: 'merge-order.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf),
  })
  await expect(page.getByRole('dialog')).toBeHidden()
  await page.getByRole('navigation').getByRole('link', { name: '工具' }).click()
  await expect(page.getByRole('heading', { name: '页面管理' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '格式转换' })).toBeVisible()
  await capture(page, 'tool-center')
  await page.getByRole('link', { name: /^合并 PDF/ }).click()
  await page.getByRole('button', { name: '从资料库添加' }).click()
  for (const name of ['workspace-grid.pdf', 'merge-order.pdf']) {
    await page.getByRole('checkbox', { name: '选择 ' + name }).check()
  }
  await page.getByRole('button', { name: '添加所选文件' }).click()
  const picked = page.locator('.picked-list li')
  await picked.first().locator('.lucide-grip-vertical').dragTo(picked.last().locator('.lucide-grip-vertical'))
  await expect(picked.first()).toContainText('merge-order.pdf')
  await capture(page, 'tool-merge')
  await page.getByRole('navigation').getByRole('link', { name: '笔记' }).click()
  await page.getByRole('complementary', { name: '笔记列表' }).getByRole('button', { name: '新建笔记' }).click()
  await page.getByLabel('笔记编辑模式').selectOption('split')
  const markdown = page.getByRole('textbox', { name: 'Markdown 正文' })
  await markdown.click()
  await expect(markdown).toHaveCSS('outline-width', '1px')
  await expect(markdown).toHaveCSS('outline-offset', '-1px')
  await expect(markdown).toHaveCSS('border-top-right-radius', '0px')
  await markdown.fill('能量公式 $E=mc^2$\n\n<script>sample</script>')
  await expect(page.locator('.markdown-preview .katex')).toBeVisible()
  await expect(page.locator('.markdown-preview script')).toHaveCount(0)
  await page.getByRole('textbox', { name: 'Markdown 正文' }).clear()
  await page.getByRole('navigation').getByRole('link', { name: '偏好设置' }).click()
  await page.route('**/api/settings/model-test', (route) => route.fulfill({
    status: 502, json: { error: { code: 'model_test_failed', message: '测试模型暂时无法连接。' } },
  }), { times: 1 })
  await page.getByRole('button', { name: '测试连接' }).click()
  await expect(page.getByText('连接失败', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '重试连接' }).click()
  await expect(page.getByText('连接成功，模型已返回完整响应。')).toBeVisible()
  await page.getByRole('radio', { name: '深色', exact: true }).check()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})

test('工具工作空间支持批量导入、可视化选页和产物接力', async ({ page }, testInfo) => {
  test.setTimeout(50000)
  const pdf = testInfo.outputPath('visual-tool.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Visual Tools'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  const buffer = readFileSync(pdf)
  await page.goto('/tools')
  await page.getByRole('link', { name: /^合并 PDF/ }).click()
  const run = page.getByRole('button', { name: '开始处理', exact: true })
  await expect(run).toBeDisabled()
  await expect(page.getByText('至少添加 2 份不同的 PDF 后才能合并。')).toBeVisible()
  const drop = await page.evaluateHandle((bytes) => {
    const transfer = new DataTransfer()
    for (const name of ['tool-one.pdf', 'tool-two.pdf']) {
      transfer.items.add(new File([Uint8Array.from(bytes)], name, { type: 'application/pdf' }))
    }
    return transfer
  }, [...buffer])
  await page.locator('.tool-drop').dispatchEvent('drop', { dataTransfer: drop })
  await expect(run).toBeEnabled()
  const sourceRows = page.locator('.tool-source-list li')
  await sourceRows.first().dragTo(sourceRows.last())
  await expect(sourceRows.first()).toContainText('tool-two.pdf')
  await page.getByRole('button', { name: '上移 tool-one.pdf' }).click()
  await expect(sourceRows.first()).toContainText('tool-one.pdf')
  await page.getByRole('button', { name: '预览 tool-one.pdf' }).click()
  const preview = page.getByRole('dialog', { name: 'tool-one.pdf' })
  await expect(preview.locator('.thumbnail-ready')).toBeVisible()
  await preview.getByRole('button', { name: '预览下一页' }).click()
  await expect(preview.getByText('第 2 / 3 页')).toBeVisible()
  await preview.getByRole('button', { name: '关闭源文件预览' }).click()
  await page.getByLabel('输出文件名').fill('工具合并.pdf')
  await run.click()
  await expect(page.getByRole('link', { name: '下载 工具合并.pdf' })).toBeVisible()
  await expect(page.getByRole('link', { name: '打开文档' })).toHaveAttribute('href', /download=false/)
  await page.getByRole('button', { name: '继续处理' }).click()
  const next = page.getByRole('dialog', { name: '选择下一项工具' })
  await next.getByRole('link', { name: '拆分 PDF', exact: true }).click()
  await expect(page.getByRole('button', { name: '移除 工具合并.pdf' })).toBeVisible()
  await page.getByRole('button', { name: '在第 2 页后分割' }).click()
  await expect(page.getByLabel('页码范围')).toHaveValue('1-2,3-6')
  await expect(page.getByRole('list', { name: '拆分输出预览' }).getByRole('listitem')).toHaveCount(2)
  await run.click()
  await expect(page.getByRole('link', { name: '下载 工具合并-split-2.pdf' })).toBeVisible()
  const result = page.getByRole('region', { name: '处理结果' })
  const leadPreview = result.locator('.tool-result-paper img')
  await expect(leadPreview).toBeVisible()
  const firstImage = await leadPreview.getAttribute('src')
  await result.getByRole('button', { name: /split-2.pdf/ }).click()
  await expect(leadPreview).toBeVisible()
  await expect(leadPreview).not.toHaveAttribute('src', firstImage!)
  await result.getByRole('button', { name: /split-1.pdf/ }).click()
  await page.getByRole('button', { name: '继续处理' }).click()
  await next.getByRole('link', { name: '旋转页面', exact: true }).click()
  await page.getByRole('radio', { name: '180°' }).check()
  const secondPage = page.getByRole('button', { name: '第 2 页', exact: true })
  await expect(secondPage.locator('.page-thumbnail')).toHaveCSS('transform', 'matrix(-1, 0, 0, -1, 0, 0)')
  await page.getByRole('button', { name: '反选', exact: true }).click()
  await expect(run).toBeDisabled()
  await secondPage.click()
  await expect(secondPage).toHaveAttribute('aria-pressed', 'true')
  await run.click()
  await expect(page.getByRole('link', { name: '下载 工具合并-split-1-rotate.pdf' })).toBeVisible()
  await page.getByRole('button', { name: '继续处理' }).click()
  await next.getByRole('link', { name: 'PDF 转 Markdown', exact: true }).click()
  await page.getByLabel('页码范围').fill('2')
  await run.click()
  await expect(page.getByRole('region', { name: 'Markdown 源文' }).locator('pre')).toContainText('Reference notes')
  await expect(page.getByRole('region', { name: 'Markdown 预览' }).getByRole('heading', { name: '第 2 页' })).toBeVisible()
  await capture(page, 'tool-markdown')
  const settings = await page.request.get('/api/settings')
  if ((await settings.json()).data.png) {
    const png = new URL(page.url())
    png.searchParams.set('op', 'png')
    await page.goto(png.toString())
    await page.getByRole('button', { name: '第 2 页', exact: true }).click()
    await expect(page.getByLabel('页码范围')).toHaveValue('2')
    await run.click()
    const image = page.getByRole('img', { name: 'page.png 预览' })
    await expect(image).toBeVisible()
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0)
  }
})

test('工具中心传递源文档、连续提取页面并还原真实结果', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('studio-source.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Studio source evidence', '52'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.goto('/tools')
  const source = page.getByRole('region', { name: '从一份 PDF 开始' })
  await source.getByRole('button', { name: '导入 PDF' }).click()
  await page.getByRole('dialog', { name: '上传 PDF' }).getByTestId('pdf-upload').setInputFiles(pdf)
  const selected = page.getByRole('region', { name: 'studio-source.pdf' })
  await expect(selected).toBeVisible()
  await selected.getByRole('button', { name: '清除所选文档' }).click()
  await source.getByRole('button', { name: '从资料库选择' }).click()
  const picker = page.getByRole('dialog', { name: '从资料库添加' })
  await picker.getByRole('radio', { name: '选择 studio-source.pdf' }).check()
  await picker.getByRole('button', { name: '添加所选文件' }).click()
  await expect(selected).toBeVisible()
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '资料库' }).click()
  await page.getByRole('button', { name: '查看详情 studio-source.pdf', exact: true }).click()
  await page.getByRole('complementary', { name: '文档详情' }).getByRole('link', { name: '处理 PDF', exact: true }).click()
  await expect(selected).toBeVisible()
  await page.getByRole('region', { name: '页面管理' }).getByRole('link', { name: /^提取页面/ }).click()
  await expect(page.getByRole('button', { name: '移除 studio-source.pdf' })).toBeVisible()
  await page.getByRole('button', { name: '第 3 页', exact: true }).click()
  const first = page.getByRole('button', { name: '第 1 页', exact: true })
  await first.click({ modifiers: ['Shift'] })
  await expect(page.getByLabel('页码范围')).toHaveValue('3,2,1')
  await expect(first.locator('.tool-selection-index')).toHaveText('3')
  const thumbnails = page.getByRole('list', { name: '页面缩略图选择' })
  await expect(thumbnails.getByRole('listitem')).toHaveCount(48)
  await page.getByRole('button', { name: '下一组页面' }).click()
  await expect(thumbnails.getByRole('button', { name: '第 49 页', exact: true })).toBeVisible()
  await expect(thumbnails.getByRole('listitem')).toHaveCount(4)
  await page.getByRole('button', { name: '上一组页面' }).click()
  await expect(first).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByLabel('页码范围')).toHaveValue('3,2,1')
  await page.getByRole('button', { name: '开始处理', exact: true }).click()
  await expect(page.locator('.tool-result-paper img')).toBeVisible()
  await page.getByRole('navigation', { name: '工具位置' }).getByRole('link', { name: '工具中心' }).click()
  await expect(selected).toBeVisible()
  await page.getByRole('region', { name: '最近处理' }).getByRole('link', { name: /提取页面/ }).click()
  await expect(page.getByRole('region', { name: '处理结果' }).getByRole('link', { name: '打开文档' })).toBeVisible()
})

test('全局任务浮层显示实际阶段并在完成后提供后续入口', async ({ page }) => {
  const id = 'd'.repeat(32)
  const submitted = new Date().toISOString()
  let finished = false
  await page.route('**/api/tasks', (route) => route.fulfill({ json: { data: [{
    id, operation: 'index', document_id: null, source_ids: [], status: finished ? 'succeeded' : 'running',
    created_at: submitted, started_at: submitted, finished_at: finished ? new Date().toISOString() : null,
    result: finished ? { processed_pages: 4, index_chunks: 7 } : null,
    progress: finished ? null : { completed: 2, total: 4 }, artifacts: [], error: null,
  }] } }))
  await page.goto('/tasks')
  const trigger = page.getByRole('button', { name: '任务进度', exact: true })
  await expect(trigger).toContainText('1')
  await trigger.click()
  const panel = page.getByRole('region', { name: '正在处理的任务' })
  await expect(panel.getByRole('progressbar')).toHaveAttribute('value', '2')
  await expect(panel.getByRole('link', { name: '查看全部任务' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(panel).toBeHidden()
  finished = true
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.getByRole('table', { name: '历史任务' }).getByText('7 个片段')).toBeVisible()
  await expect(page.locator('.task-toast').getByRole('link', { name: '查看详情' })).toBeVisible()
})

test('窄屏可导航且没有横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '你的空间' })).toBeVisible()
  const navigation = page.getByRole('navigation', { name: '主导航' })
  await expect(navigation.getByText('资料库', { exact: true })).toBeVisible()
  await expect(navigation.getByText('设置', { exact: true })).toBeVisible()
  await expect(navigation.getByRole('link', { name: '首页' })).toHaveAttribute('aria-current', 'page')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  expect(await navigation.evaluate((element) => element.scrollWidth === element.clientWidth)).toBe(true)
  await capture(page, 'mobile-home-320')
  const searchTrigger = page.getByRole('button', { name: '搜索或执行命令' })
  await searchTrigger.click()
  const commandPanel = page.getByRole('dialog', { name: '全局命令面板' })
  const query = commandPanel.getByRole('combobox')
  await query.fill('资料库')
  await expect(commandPanel.getByRole('button', { name: '清空' })).toBeInViewport()
  await commandPanel.getByRole('button', { name: '关闭命令面板' }).click()
  await expect(searchTrigger).toBeFocused()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('link', { name: /拆分 PDF/ }).click()
  await expect(page.getByRole('heading', { name: '拆分 PDF' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '资料库' }).click()
  const toggle = page.getByRole('button', { name: '展开文档分类' })
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await toggle.click()
  await page.getByRole('navigation', { name: '资料库分类' }).getByRole('button', { name: '最近阅读' }).click()
  await expect(toggle).toBeFocused()
  await expect(page.getByRole('heading', { name: '最近阅读' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '笔记' }).click()
  await page.getByRole('button', { name: '展开笔记列表' }).click()
  const notes = page.getByRole('complementary', { name: '笔记列表' })
  await notes.getByRole('button', { name: '新建笔记' }).click()
  await expect(notes).toBeHidden()
  await expect(page.getByRole('textbox', { name: '笔记标题' })).toBeFocused()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})

test('窄屏阅读器在模型未配置时仍可检索原文', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('mobile-reading.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Mobile Reading'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.route('**/api/assistant/config', (route) => route.fulfill({
    json: { data: { available: false, destination: null } },
  }))
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await page.getByRole('link', { name: 'mobile-reading.pdf', exact: true }).click()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await openReadingActions(page)
  await expect(page.getByRole('button', { name: '适应宽度', exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await expect(assistant.getByRole('link', { name: '配置 AI 模型' })).toBeVisible()
  await assistant.getByRole('button', { name: '建立索引', exact: true }).click()
  await assistant.getByRole('button', { name: '原文检索', exact: true }).click()
  await page.route('**/api/documents/*/evidence', (route) => route.fulfill({
    status: 503, json: { error: { code: 'temporary_failure', message: '原文检索暂时不可用。' } },
  }), { times: 1 })
  await assistant.getByRole('textbox', { name: '问题或关键词' }).fill('Reference notes')
  await assistant.getByRole('button', { name: '查找原文' }).click()
  await expect(assistant.getByRole('alert')).toContainText('原文检索暂时不可用。')
  await assistant.getByRole('button', { name: '重试本次请求' }).click()
  await assistant.getByRole('button', { name: '第 2 页', exact: true }).click()
  await expect(assistant).toBeHidden()
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  await assistant.getByRole('button', { name: '文档摘要', exact: true }).click()
  await assistant.getByRole('link', { name: '配置 AI 模型' }).click()
  const modelSettings = page.getByRole('region', { name: 'AI 模型服务' })
  await modelSettings.getByRole('link', { name: '返回阅读器' }).click()
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeVisible()
  await expect(assistant.getByRole('button', { name: '文档摘要', exact: true })).toHaveAttribute('aria-pressed', 'true')
})

test('在阅读器内建立索引、查找原文并流式显示经校验的引用', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('assistant-research.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Assistant Research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })

  await page.goto('/')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await page.getByRole('link', { name: 'assistant-research.pdf', exact: true }).click()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await assistant.getByRole('button', { name: '建立索引', exact: true }).click()
  await expect(assistant.getByText('文档已就绪', { exact: true })).toBeVisible({ timeout: 10000 })
  await capture(page, 'reader-overview')

  await assistant.getByRole('button', { name: '原文检索', exact: true }).click()
  await assistant.getByRole('textbox', { name: '问题或关键词' }).fill('Reference notes')
  await assistant.getByRole('button', { name: '查找原文' }).click()
  await assistant.getByRole('button', { name: '第 2 页', exact: true }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')

  await assistant.getByRole('button', { name: '智能问答', exact: true }).click()
  const question = assistant.getByRole('textbox', { name: '问题或关键词' })
  const scope = assistant.getByRole('combobox', { name: '检索范围' })
  const composer = assistant.locator('.assistant-input')
  await scope.selectOption('page')
  await question.press('Tab')
  await expect(scope).toBeFocused()
  await expect(scope).toHaveCSS('outline-style', 'solid')
  await expect(composer).toHaveCSS('outline-style', 'none')
  await page.keyboard.press('Shift+Tab')
  await expect(question).toBeFocused()
  await expect(question).toHaveCSS('outline-style', 'none')
  await expect(composer).toHaveCSS('outline-width', '2px')
  await expect(assistant.getByRole('button', { name: '向 AI 提问' })).toBeDisabled()
  await assistant.getByRole('checkbox').check()
  await assistant.getByRole('button', { name: '向 AI 提问' }).click()
  await expect(assistant.getByText(/证据包含：.*Reference notes/)).toBeVisible()
  await expect(assistant.getByRole('button', { name: '查看引用 S1，第 2 页' })).toBeVisible()
  await expect(assistant.getByText('S99', { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '上一页', exact: true }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('1')
  await assistant.getByRole('button', { name: '查看引用 S1，第 2 页' }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  if (process.env.DOCLAB_REPORT_SCREENSHOTS) {
    await assistant.getByRole('button', { name: '查看引用 S1，第 2 页' }).scrollIntoViewIfNeeded()
    await capture(page, 'core-feature')
  }
  await assistant.getByRole('textbox', { name: '问题或关键词' }).fill('What is the voltage in Reference notes?')
  await assistant.getByRole('button', { name: '向 AI 提问' }).click()
  await expect(assistant.getByText(/片段不足以回答这个问题，未调用模型/)).toBeVisible()
  await expect(assistant.getByRole('button', { name: '保存为笔记' })).toHaveCount(0)
  await assistant.getByRole('button', { name: '原文检索', exact: true }).click()
  await assistant.getByRole('button', { name: '查找原文' }).click()
  await expect(assistant.getByRole('button', { name: '第 2 页', exact: true })).toBeVisible()
  await assistant.getByRole('button', { name: '文档摘要', exact: true }).click()
  await assistant.getByRole('combobox', { name: '检索范围' }).selectOption('all')
  await assistant.getByRole('button', { name: '总结', exact: true }).click()
  await expect(assistant.getByRole('heading', { name: '文档总结' })).toBeVisible()
  await expect(assistant.getByText(/证据包含：.*Methods and evidence/)).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '活动' }).click()
  await expect(page).toHaveURL(/\/tasks(?:\?|$)/)
  const history = page.getByRole('table', { name: '历史任务' })
  await expect(history.getByRole('rowheader', { name: '文档索引' })).toBeVisible()
  await expect(history.getByText('已完成', { exact: true })).toBeVisible()
  await history.getByRole('button', { name: '查看文档索引详情' }).click()
  await expect(page.getByText('索引片段', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '重建索引', exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '资料库' }).click()
  await expect(page.getByText('已建立索引', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: '继续阅读 assistant-research.pdf，第 2 / 3 页' })).toBeVisible()
})

test('复合问答提示指定页证据不足，并能分别跳到两页引用', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('cross-page-evidence.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, '--cross-page'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await page.getByRole('link', { name: 'cross-page-evidence.pdf', exact: true }).click()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await assistant.getByRole('button', { name: '建立索引', exact: true }).click()
  await assistant.getByRole('textbox', { name: '问题或关键词' }).fill(
    'How often are the workshop filters inspected and who signed the commissioning report?',
  )
  const scope = assistant.getByRole('combobox', { name: '检索范围' })
  const ask = assistant.getByRole('button', { name: '向 AI 提问' })
  await scope.selectOption('page')
  await assistant.getByRole('checkbox').check()
  await ask.click()
  await expect(assistant.getByRole('status').filter({ hasText: '只能回答部分问题' })).toBeVisible()

  await scope.selectOption('all')
  await ask.click()
  const first = assistant.getByRole('button', { name: '查看引用 S1，第 1 页' })
  const second = assistant.getByRole('button', { name: '查看引用 S2，第 2 页' })
  await second.click()
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeVisible()
  await first.click()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
})

test('回放会话、整理 Markdown 笔记、跳回原文并下载提取页', async ({ page }, testInfo) => {
  test.setTimeout(45000)
  const pdf = testInfo.outputPath('knowledge-research.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Knowledge Research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.goto('/')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await page.getByRole('link', { name: 'knowledge-research.pdf', exact: true }).click()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await assistant.getByRole('button', { name: '建立索引', exact: true }).click()
  await expect(assistant.getByText('文档已就绪', { exact: true })).toBeVisible({ timeout: 10000 })
  const divider = page.getByRole('separator', { name: '调整研究助手宽度' })
  const previousWidth = Number(await divider.getAttribute('aria-valuenow'))
  await divider.focus()
  await divider.press('ArrowLeft')
  await expect(divider).toHaveAttribute('aria-valuenow', String(previousWidth + 16))

  await page.getByRole('button', { name: 'Reference notes', exact: true }).click()
  await page.getByRole('button', { name: '收藏当前页为书签' }).click()
  await page.getByRole('button', { name: '缩略图', exact: true }).click()
  await expect(page.getByRole('list', { name: '页面缩略图' }).getByRole('button', { name: '第 2 页' })).toHaveAttribute('aria-current', 'page')
  await expect(page.locator('.thumbnail-ready').first()).toBeVisible()
  await selectPdfText(page, 'Reference notes')
  await page.getByRole('button', { name: '高亮', exact: true }).click()
  await expect(page.locator('.reader-highlights span').first()).toBeVisible()
  await selectPdfText(page, 'Reference notes')
  await page.getByRole('button', { name: '笔记', exact: true }).click()
  await expect(page.getByRole('link', { name: '查看笔记' })).toBeVisible()
  await selectPdfText(page, 'Reference notes')
  await page.getByRole('button', { name: '翻译', exact: true }).click()
  await expect(assistant.getByText('第 2 页选区', { exact: true })).toBeVisible()
  await assistant.getByRole('checkbox').check()
  await assistant.getByRole('button', { name: '翻译选区', exact: true }).click()
  await expect(assistant.getByRole('button', { name: '保存为笔记' })).toBeVisible()
  await page.reload()
  await expect(page.locator('.reader-highlights span').first()).toBeVisible()
  await page.getByRole('button', { name: '书签', exact: true }).click()
  await expect(page.getByRole('button', { name: '移除第 2 页书签' })).toBeVisible()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  await assistant.getByRole('button', { name: '悬浮研究助手' }).click()
  const moveHandle = assistant.getByRole('button', { name: /移动研究助手/ })
  const originalPosition = (await assistant.boundingBox())!
  await moveHandle.press('ArrowLeft')
  expect((await assistant.boundingBox())!.x).toBeLessThan(originalPosition.x)
  const resizeHandle = page.getByRole('button', { name: /调整悬浮窗大小/ })
  await resizeHandle.press('ArrowLeft')
  expect((await assistant.boundingBox())!.width).toBeLessThan(originalPosition.width)
  await assistant.getByRole('button', { name: '停靠研究助手' }).click()
  await assistant.getByText('会话历史', { exact: true }).click()
  const history = assistant.getByRole('combobox', { name: '选择会话' })
  await history.selectOption({ label: '将选中文字翻译为 中文' })
  await expect(assistant.getByRole('heading', { name: '选区翻译', exact: true })).toBeVisible()
  await expect(assistant.getByRole('button', { name: '查看引用 S1，第 2 页' })).toBeVisible()
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('3')
  await assistant.getByRole('button', { name: '保存为笔记' }).click()
  await expect(page.getByRole('textbox', { name: '笔记标题' })).toBeVisible()
  await expect(page.getByText('包含 AI 生成内容')).toBeVisible()
  await expect(page.getByRole('region', { name: '原文引用' })).toContainText('Reference notes')
  await page.getByLabel('笔记编辑模式').selectOption('source')
  const editor = page.getByRole('textbox', { name: 'Markdown 正文' })
  await expect(editor).toHaveValue(/研究助手生成/)
  await editor.fill(await editor.inputValue() + '\n\n## 我的整理\n\n重读第二页。')
  await expect(page.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '我的整理', exact: true })).toBeVisible()
  await capture(page, 'notes')
  await page.getByRole('region', { name: '原文引用' }).getByRole('button', { name: '对照此页' }).first().click()
  await expect(page.getByLabel('原文第 2 页')).toBeVisible()
  await page.getByRole('region', { name: '原文引用' }).getByRole('link', { name: '定位原文' }).first().click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  await openReadingActions(page)
  await page.getByRole('link', { name: '提取页面', exact: true }).click()
  await page.getByLabel('页码范围').fill('2')
  await page.getByRole('button', { name: '开始处理' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: /extract.pdf/ }).click()
  expect((await download).suggestedFilename()).toBe('knowledge-research-extract.pdf')
})

test('OCR 在页数上限内可用，超限时可跳到预选原件的拆分工具', async ({ page }, testInfo) => {
  await page.route('**/api/settings', (route) => route.fulfill({ json: { data: {
    ocr_language: 'eng', ocr_max_pages: 20,
  } } }))
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  for (const pages of [20, 21]) {
    const name = `ocr-${pages}.pdf`
    const pdf = testInfo.outputPath(name)
    execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'OCR page limit', String(pages)], {
      cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
    })
    await page.goto('/')
    await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
    await page.getByTestId('pdf-upload').setInputFiles(pdf)
    const uploaded = page.getByRole('link', { name, exact: true })
    await expect(uploaded).toBeVisible()
    await page.getByRole('button', { name: 'OCR 识别', exact: true }).click()
    const picker = page.getByRole('dialog', { name: 'OCR 识别' })
    await expect(picker.getByRole('combobox').getByRole('option', { name: 'ocr-21.pdf' })).toHaveCount(0)
    if (pages === 20) {
      await picker.getByRole('button', { name: '打开研究助手' }).click()
      await expect(assistant.getByRole('button', { name: 'OCR 识别扫描页' })).toBeFocused()
    } else {
      await picker.getByRole('button', { name: '取消' }).click()
      await uploaded.click()
      await page.getByRole('button', { name: '研究助手', exact: true }).click()
      await assistant.getByText('尚未建立索引', { exact: true }).click()
    }
    await expect(assistant.getByText('英语 · 最多 20 页')).toBeVisible()
  }
  await expect(assistant.getByText(/有 21 页，超出 OCR 页数限制/)).toBeVisible()
  await expect(assistant.getByRole('button', { name: 'OCR 识别扫描页' })).toHaveCount(0)
  await assistant.getByRole('link', { name: '拆分 PDF' }).click()
  await expect(page.getByRole('heading', { name: '拆分 PDF' })).toBeVisible()
  await expect(page.getByRole('button', { name: '移除 ocr-21.pdf' })).toBeVisible()
})

test('工作区模型配置须测试后保存，重新打开时只显示密钥状态', async ({ page, browser }) => {
  await page.goto('/settings#model-service')
  const section = page.getByRole('region', { name: 'AI 模型服务' })
  const key = section.getByLabel('API Key', { exact: true })
  const save = section.getByRole('button', { name: '保存配置', exact: true })
  await expect(section.getByText('部署默认模型', { exact: true })).toBeVisible()
  await section.getByRole('button', { name: '编辑配置' }).click()
  await expect(section.getByLabel('API Base URL')).toHaveValue('http://127.0.0.1:9005/v1')
  await key.fill('doclab-test-only')
  await expect(key).toHaveAttribute('type', 'password')
  await expect(save).toBeDisabled()
  await section.getByRole('button', { name: '测试连接', exact: true }).click()
  await expect(save).toBeEnabled()
  await expect(section.getByText('已测试 · 待保存')).toBeVisible()
  await save.click()
  await expect(section.getByText('模型配置已保存到当前工作区。')).toBeVisible()
  await expect(key).toHaveCount(0)
  await page.reload()
  await expect(section.getByRole('button', { name: '编辑配置' })).toBeVisible()
  await expect(key).toHaveCount(0)
  await section.getByRole('button', { name: '编辑配置' }).click()
  await expect(key).toHaveValue('')
  await expect(key).toHaveAttribute('placeholder', '已保存，留空沿用')
  await section.getByLabel('移除已保存的 API Key').check()
  await expect(key).toBeDisabled()
  await section.getByLabel('API Base URL').fill('https://model.example/v1')
  await expect(key).toBeEnabled()
  const isolated = await browser.newContext()
  try {
    const other = await isolated.newPage()
    await other.goto(new URL('/settings', page.url()).toString())
    await expect(other.getByText('部署默认模型', { exact: true })).toBeVisible()
    await other.getByRole('button', { name: '编辑配置' }).click()
    await expect(other.getByLabel('API Key', { exact: true })).not.toHaveAttribute('placeholder', '已保存，留空沿用')
  } finally { await isolated.close() }
  await section.getByRole('button', { name: '停用模型', exact: true }).click()
  await section.getByRole('button', { name: '确认停用', exact: true }).click()
  await expect(section.getByText('已停用', { exact: true })).toBeVisible()
  await expect(section.getByRole('combobox', { name: '模型服务', exact: true })).toHaveValue('deepseek')
  await expect(section.getByLabel('API Base URL')).toHaveCount(0)
  const testConnection = section.getByRole('button', { name: '测试连接', exact: true })
  await expect(testConnection).toBeDisabled()
  await page.route('**/api/settings/model/test', (route) =>
    route.fulfill({ status: 200, json: { data: { receipt: 'test-receipt' } } }))
  await key.fill('deepseek-test-only')
  const request = page.waitForRequest((request) => request.url().endsWith('/api/settings/model/test'))
  await testConnection.click()
  expect((await request).postDataJSON()).toEqual({
    base_url: 'https://api.deepseek.com', model: 'deepseek-flash', api_key: 'deepseek-test-only',
  })
  await expect(save).toBeEnabled()
  await section.getByRole('combobox', { name: '模型服务', exact: true }).selectOption('custom')
  await expect(section.getByLabel('API Base URL')).toBeVisible()
  await expect(key).toBeEmpty()
  await expect(save).toBeDisabled()
})

test('设置会保存浏览器与 OCR 偏好，阅读器按新偏好打开', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('settings-reading.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Settings Reading'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  let language = 'eng'
  let failNext = true
  await page.route('**/api/settings', async (route) => {
    const data = { version: '0.1.0', storage: 'local', model: null, destination: null, ocr_language: language, ocr_languages: ['eng', 'chi_sim'], ocr_max_pages: 20 }
    if (route.request().method() === 'PATCH') {
      if (failNext) {
        failNext = false
        return route.fulfill({ status: 422, json: { error: { code: 'ocr_unavailable', message: '识别语言暂时不可用。' } } })
      }
      language = route.request().postDataJSON().ocr_language
      data.ocr_language = language
    }
    await route.fulfill({ json: { data } })
  })
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.goto('/settings#model-service')
  await expect(page.getByRole('region', { name: 'AI 模型服务' })).toBeFocused()
  await expect(page.getByText('未配置', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: '模型配置指南' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.emulateMedia({ colorScheme: 'light' })
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await capture(page, 'settings')
  await page.getByRole('radio', { name: '深色', exact: true }).check()
  await page.getByRole('switch', { name: '紧凑布局' }).check()
  await page.getByRole('switch', { name: '恢复上次页码' }).uncheck()
  await page.getByLabel('默认 PDF 缩放').selectOption('125')
  await expect(page.getByText('偏好已保存到当前浏览器。')).toBeVisible()
  const ocr = page.getByLabel('默认识别语言')
  await ocr.selectOption('chi_sim')
  await expect(page.getByRole('alert')).toHaveText('识别语言暂时不可用。')
  await expect(ocr).toHaveValue('eng')
  await ocr.selectOption('chi_sim')
  await expect(page.getByText('识别语言已保存。')).toBeVisible()
  await page.reload()
  await expect(ocr).toHaveValue('chi_sim')
  await expect(page.getByRole('switch', { name: '恢复上次页码' })).not.toBeChecked()
  await expect(page.locator('html')).toHaveAttribute('data-density', 'compact')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('region', { name: '存储与数据' }).getByText('0 份文档', { exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: '关于 Noema' }).getByText('v0.1.0', { exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('button', { name: '上传 PDF', exact: true }).click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await expect(page.getByRole('dialog')).toBeHidden()
  await expect(page.getByRole('region', { name: '存储与数据' }).getByText('1 份文档', { exact: true })).toBeVisible()
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '资料库' }).click()
  await page.getByRole('link', { name: 'settings-reading.pdf', exact: true }).click()
  await expect(page.locator('.zoom-label')).toHaveText('125%')
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  const citation = new URL(page.url())
  citation.searchParams.set('page', '3')
  await page.goto(citation.toString())
  await expect(page.getByLabel('PDF 第 3 页', { exact: true })).toBeVisible()
})

test('键盘可打开文档搜索，主要页面通过自动无障碍检查', async ({ page }) => {
  async function audit() {
    const result = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(result.violations.map(({ id, nodes }) => ({ id, elements: nodes.map((node) => node.target) }))).toEqual([])
  }
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '你的空间' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: '跳到主要内容' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('main')).toBeFocused()
  await audit()
  await page.keyboard.press('Control+k')
  const commandInput = page.getByRole('combobox', { name: '搜索文档、笔记和命令' })
  await expect(commandInput).toBeFocused()
  await audit()
  await commandInput.press('Enter')
  const librarySearch = page.getByRole('searchbox', { name: '搜索文件名或标签' })
  await expect(librarySearch).toBeFocused()
  await page.getByRole('button', { name: '搜索或执行命令' }).click()
  await commandInput.press('Enter')
  await expect(librarySearch).toBeFocused()
  await page.getByRole('navigation').getByRole('link', { name: '笔记' }).click()
  await page.getByRole('complementary', { name: '笔记列表' }).getByRole('button', { name: '新建笔记' }).click()
  const liveEditor = page.getByRole('textbox', { name: '笔记正文' })
  await page.getByRole('button', { name: '添加标签' }).press('Tab')
  await expect(liveEditor).toBeFocused()
  await expect(liveEditor).toHaveCSS('outline-offset', '-1px')
  await audit()
  await page.getByRole('navigation').getByRole('link', { name: '偏好设置' }).click()
  await expect(page.getByRole('radio', { name: '浅色', exact: true })).toBeVisible()
  await audit()
  await page.getByRole('radio', { name: '深色', exact: true }).check()
  await audit()
})

test('笔记自动保存、本地草稿与 PDF 选区引用贯通', async ({ page }, testInfo) => {
  test.setTimeout(40_000)
  const pdf = testInfo.outputPath('note-citations.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab Citation Research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.goto('/')
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await page.getByRole('link', { name: 'note-citations.pdf', exact: true }).click()
  await page.getByRole('button', { name: 'Reference notes', exact: true }).click()
  await selectPdfText(page, 'Reference notes')
  await page.getByRole('button', { name: '笔记', exact: true }).click()
  await page.getByRole('link', { name: '查看笔记' }).click()

  const references = page.getByRole('region', { name: '原文引用' })
  await expect(references).toContainText('Reference notes')
  await references.getByRole('button', { name: '对照此页' }).click()
  await expect(page.getByLabel('原文第 2 页')).toBeVisible()
  await expect(page.locator('.note-pdf-sheet span').first()).toBeVisible()
  await page.getByRole('button', { name: '关闭原文对照' }).click()

  const title = page.getByRole('textbox', { name: '笔记标题' })
  await title.fill('方法摘录')
  await page.getByRole('textbox', { name: '笔记正文' }).fill('## 方法总结\n\n用原文支持判断。')
  await title.focus()
  await expect(page.getByRole('heading', { name: '方法总结' })).toBeVisible()
  await page.getByRole('button', { name: '收藏', exact: true }).last().click()
  await page.getByRole('button', { name: '添加标签' }).click()
  await page.getByRole('textbox', { name: '笔记标签' }).fill('论文')
  await page.getByRole('textbox', { name: '笔记标签' }).press('Enter')
  await page.keyboard.press('Control+s')
  await expect(page.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()

  await page.route('**/api/notes/*', (route) => route.request().method() === 'PATCH'
    ? route.fulfill({ status: 503, json: { error: { code: 'test_offline', message: '保存服务暂时不可用。' } } })
    : route.continue())
  await title.fill('断线时的草稿')
  await page.keyboard.press('Control+s')
  await expect(page.getByText('保存服务暂时不可用。')).toBeVisible()
  await page.reload()
  await expect(title).toHaveValue('断线时的草稿')
  await expect(page.getByText('保存服务暂时不可用。')).toBeVisible()
  await page.unroute('**/api/notes/*')
  await page.getByRole('button', { name: '重试保存' }).click()
  await expect(page.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()

  const sidebar = page.getByRole('complementary', { name: '笔记列表' })
  await sidebar.getByRole('button', { name: '收藏', exact: true }).click()
  await sidebar.getByLabel('筛选笔记标签').selectOption('论文')
  await expect(sidebar.getByRole('link', { name: /断线时的草稿/ })).toHaveAttribute('aria-current', 'page')
  await references.getByRole('link', { name: '定位原文' }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  await expect(page.locator('.note-source-highlight').first()).toBeVisible()
})

test('资料详情、拖拽归档与专注写作保留真实文档关联', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('knowledge.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Knowledge Studio Research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const folder = await page.request.post('/api/folders', { data: { name: '实地研究' } })
  expect(folder.status()).toBe(201)
  const docs: string[] = []
  for (const name of ['knowledge.pdf', 'related.pdf']) {
    const upload = await page.request.post('/api/documents', { multipart: {
      file: { name, mimeType: 'application/pdf', buffer: readFileSync(pdf) },
    } })
    expect(upload.status()).toBe(201)
    docs.push((await upload.json()).data.id)
  }

  await page.goto('/library')
  const info = page.getByRole('complementary', { name: '文档详情' })
  const details = page.getByRole('button', { name: '查看详情 knowledge.pdf', exact: true })
  await details.click()
  await expect(info.locator('.document-cover img')).toBeVisible()
  await expect(info.getByRole('link', { name: '研究助手' })).toHaveAttribute('href', /assistant=question/)
  await info.getByRole('button', { name: '关闭文档详情' }).press('Escape')
  await expect(details).toBeFocused()
  await expect(info).toHaveCount(0)
  await page.getByRole('checkbox', { name: '选择 knowledge.pdf' }).check()
  await page.getByRole('checkbox', { name: '选择 related.pdf' }).check()
  await page.getByRole('button', { name: '展开文档详情' }).click()
  await expect(info.getByText('已选择 2 份文档')).toBeVisible()
  await page.getByRole('button', { name: '网格视图' }).click()
  await expect(info.getByText('已选择 2 份文档')).toBeVisible()
  await page.getByRole('button', { name: '列表视图' }).click()
  const category = page.getByRole('navigation', { name: '资料库分类' })
  await details.dragTo(category.getByRole('button', { name: '实地研究' }))
  await expect.poll(async () => (await (await page.request.get('/api/documents')).json()).data
    .filter((item: { folder_id: string | null }) => item.folder_id).length).toBe(2)
  await details.click()
  await info.getByRole('link', { name: '创建关联笔记' }).click()
  await expect(page).toHaveURL(new RegExp('document=' + docs[0]))

  await page.getByRole('textbox', { name: '笔记标题' }).fill('实地研究与原文')
  const body = page.getByRole('textbox', { name: '笔记正文' })
  await body.fill('## 方法')
  await body.press('End')
  await body.press('Enter')
  await body.press('Enter')
  await body.pressSequentially('Evidence')
  const caret = await body.evaluate((element: HTMLTextAreaElement) => element.selectionEnd)
  await page.getByRole('button', { name: '专注写作', exact: true }).click()
  await expect(page.getByRole('navigation', { name: '主导航' })).toBeHidden()
  await expect(body).toBeFocused()
  expect(await body.evaluate((element: HTMLTextAreaElement) => element.selectionEnd)).toBe(caret)
  await body.pressSequentially(' continues.')
  await page.getByRole('button', { name: '退出专注写作' }).click()
  await expect(body).toHaveValue('## 方法\n\nEvidence continues.')
  await page.keyboard.press('Control+s')
  await expect(page.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()
  await page.getByRole('link', { name: '在资料库查看关联文档' }).click()
  await expect(info.getByRole('link', { name: '实地研究与原文' })).toBeVisible()
  await info.getByRole('link', { name: '实地研究与原文' }).click()
  await expect(page.getByRole('heading', { name: '方法' })).toBeVisible()
  await body.press('ArrowLeft')
  await expect(body).toHaveValue('Evidence continues.')
  await body.press('Alt+Shift+F')
  await expect(page.getByRole('button', { name: '退出专注写作' })).toBeVisible()
  await body.press('Alt+Shift+F')
  await expect(body).toHaveValue('Evidence continues.')

  await body.press('Control+Enter')
  await body.fill('| 项目 | 内容 |\n| --- | --- |\n| 分类 | 观察 |\n\n`代码`与 $E=mc^2$')
  await page.getByLabel('笔记编辑模式').selectOption('split')
  const preview = page.locator('.note-preview')
  await expect(preview.getByRole('table')).toBeVisible()
  await expect(preview.locator('code')).toHaveText('代码')
  await expect(preview.locator('.katex')).toBeVisible()
  const markdown = page.getByRole('textbox', { name: 'Markdown 正文' })
  await markdown.press('Control+End')
  await markdown.press('Enter')
  await markdown.press('Enter')
  await page.getByLabel('更多写作工具', { exact: true }).click()
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: '插入图片' }).click()
  await (await chooser).setFiles({
    name: 'study-pixel.png', mimeType: 'image/png',
    buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNo3r8UAAOwAehbUP9GAAAAAElFTkSuQmCC', 'base64'),
  })
  await expect.poll(() => preview.getByRole('img', { name: '图片说明' }).evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(1)
})

test('新建笔记遇到响应丢失时重试同一篇笔记', async ({ page }) => {
  await page.goto('/notes')
  const sidebar = page.getByRole('complementary', { name: '笔记列表' })
  await sidebar.getByRole('button', { name: '新建笔记' }).click()
  const title = page.getByRole('textbox', { name: '笔记标题' })
  await expect(title).toBeFocused()
  await page.route('**/api/notes', async (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    expect((await route.fetch()).status()).toBe(201)
    await route.fulfill({ status: 503, json: { error: { code: 'lost_response', message: '创建响应已丢失。' } } })
  })
  await title.fill('第一次保存')
  await page.keyboard.press('Control+s')
  await expect(page.getByText('创建响应已丢失。')).toBeVisible()
  await page.unroute('**/api/notes')
  await title.fill('恢复后的笔记')
  await page.reload()
  await expect(title).toHaveValue('恢复后的笔记')
  await expect(page.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()
  await expect(sidebar.getByText('1 条笔记')).toBeVisible()
  await expect(sidebar.getByRole('link', { name: /恢复后的笔记/ })).toBeVisible()
})

test('活动轮询时保留已完成的 OCR 文本预览与滚动位置', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('ocr-preview.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'OCR preview research', '16'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const upload = await page.request.post('/api/documents', { multipart: {
    file: { name: 'ocr-preview.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) },
  } })
  expect(upload.status()).toBe(201)
  const { data: document } = await upload.json()
  const start = await page.request.post(`/api/documents/${document.id}/index?method=ocr`)
  expect(start.status()).toBe(202)
  const task = async () => {
    const { data } = await (await page.request.get('/api/tasks')).json()
    return data.find((item: { operation: string, document_id: string }) => item.operation === 'ocr' && item.document_id === document.id)
  }
  await expect.poll(async () => (await task())?.status, { timeout: 10_000 }).toBe('succeeded')
  const { id, artifacts } = await task()

  let listRequests = 0
  let detailRequests = 0
  let previewRequests = 0
  page.on('request', (request) => {
    const { pathname } = new URL(request.url())
    if (pathname === '/api/tasks') listRequests++
    if (pathname === `/api/tasks/${id}/details`) detailRequests++
    if (pathname === `/api/artifacts/${artifacts[0].id}/file`) previewRequests++
  })
  await page.goto(`/tasks?selected=${id}`)
  const preview = page.getByRole('region', { name: '纯文本预览' }).locator('pre')
  await expect(preview).toContainText('Reference notes')
  const scroll = await preview.evaluate((element) => {
    element.dataset.previewStable = 'true'
    element.scrollTop = 150
    return element.scrollTop
  })
  expect(scroll).toBeGreaterThan(0)
  const initialLists = listRequests
  await expect.poll(() => listRequests, { timeout: 12_000 }).toBeGreaterThanOrEqual(initialLists + 2)
  await expect(preview).toHaveAttribute('data-preview-stable', 'true', { timeout: 1000 })
  await expect.poll(() => preview.evaluate((element) => element.scrollTop)).toBe(scroll)
  expect(detailRequests).toBe(1)
  expect(previewRequests).toBe(1)
})

test('从资料库添加弹窗在单选和多选时完整显示文件行', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('picker.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Document picker layout'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  const names = ['picker-first.pdf', 'picker-' + 'long-research-document-title-'.repeat(4) + '.pdf']
  await page.request.post('/api/workspace')
  for (const name of names) {
    const response = await page.request.post('/api/documents', { multipart: {
      file: { name, mimeType: 'application/pdf', buffer: readFileSync(pdf) },
    } })
    expect(response.status()).toBe(201)
  }

  for (const { op, width, multiple } of [
    { op: 'split', width: 1280, multiple: false },
    { op: 'split', width: 390, multiple: false },
    { op: 'merge', width: 390, multiple: true },
  ]) {
    await page.setViewportSize({ width, height: 800 })
    await page.goto('/tools?op=' + op)
    await page.getByRole('button', { name: '从资料库添加' }).click()
    const picker = page.getByRole('dialog', { name: '从资料库添加' })
    const list = picker.locator('.tool-picker-list')
    await expect(picker.getByText(names[0], { exact: true })).toBeVisible()
    const layout = await list.evaluate((element) => {
      const bounds = element.getBoundingClientRect()
      return {
        scrollWidth: element.scrollWidth,
        clientWidth: element.clientWidth,
        rows: [...element.querySelectorAll('label')].map((row) => {
          const control = row.querySelector('input')!.getBoundingClientRect()
          const text = row.querySelector('strong')!.getBoundingClientRect()
          return { controlWidth: control.width, controlHeight: control.height,
            textFits: text.width > 75 && text.left >= control.right && text.right <= bounds.right }
        }),
      }
    })
    expect(layout.scrollWidth).toBe(layout.clientWidth)
    expect(layout.rows).toHaveLength(2)
    for (const row of layout.rows) {
      expect(row.controlWidth).toBeLessThanOrEqual(20)
      expect(row.controlHeight).toBeLessThanOrEqual(20)
      expect(row.textFits).toBe(true)
    }

    if (multiple) {
      for (const name of names) await picker.getByText(name, { exact: true }).click()
      await expect(picker.getByRole('status')).toHaveText('已选 2 份')
    } else {
      const search = picker.getByRole('searchbox')
      await search.fill('first')
      await expect(picker.getByRole('radio')).toHaveCount(1)
      const choice = picker.getByRole('radio', { name: '选择 ' + names[0] })
      await search.press('Tab')
      await expect(choice).toBeFocused()
      await page.keyboard.press('Space')
      await expect(choice).toBeChecked()
      await expect(picker.getByRole('status')).toHaveText('已选 1 份')
    }
    await picker.getByRole('button', { name: '添加所选文件' }).click()
    await expect(picker).toBeHidden()
    await expect(page.locator('.picked-list li')).toHaveCount(multiple ? 2 : 1)
  }
})

test('桌面布局对齐，文档与笔记长列表独立滚动', async ({ page }, testInfo) => {
  test.setTimeout(70_000)
  const pdf = testInfo.outputPath('layout-research.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab layout research'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  const buffer = readFileSync(pdf)
  await page.request.post('/api/workspace')
  const longName = 'DocLab-' + 'long-research-document-title-'.repeat(4) + '.pdf'
  let primary = ''
  for (let i = 0; i < 18; i++) {
    const response = await page.request.post('/api/documents', { multipart: {
      file: { name: i === 17 ? longName : `layout-document-${i}.pdf`, mimeType: 'application/pdf', buffer },
    } })
    expect(response.status()).toBe(201)
    primary = (await response.json()).data.id
    const note = await page.request.post('/api/notes', { data: {
      title: `阅读笔记 ${i + 1}`, body: '## 研究方法\n\n比较不同样本的实验结果。\n\n| 样本 | 测量值 |\n| --- | --- |\n| A | $E=mc^2$ |', document_id: primary,
    } })
    expect(note.status()).toBe(201)
  }

  const layouts = [
    { path: '/', heading: '你的空间', mode: 'standard', image: 'round2-home' },
    { path: '/library', heading: '资料库', mode: 'workspace', image: 'round2-library' },
    { path: '/tools', heading: '工具', mode: 'standard', image: 'round2-tools' },
    { path: '/tools?op=split', heading: '拆分 PDF', mode: 'workspace' },
    { path: '/tasks', heading: '活动', mode: 'standard', image: 'round2-tasks' },
    { path: '/notes', heading: '笔记', mode: 'workspace', image: 'round2-notes' },
    { path: '/settings', heading: '偏好设置', mode: 'focused', image: 'round2-settings' },
  ]
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080], [2560, 1440]]) {
    await page.setViewportSize({ width, height })
    await page.emulateMedia({ colorScheme: width === 1920 ? 'dark' : 'light' })
    let standardBounds: { x: number; width: number } | undefined
    for (const layout of layouts) {
      await page.goto(layout.path)
      await expect(page.getByRole('heading', { name: layout.heading, exact: true })).toBeVisible()
      const main = page.getByRole('main')
      await expect(main).toHaveClass(new RegExp('layout-' + layout.mode))
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
      const bounds = layout.mode === 'workspace' ? null : await main.evaluate((element) => {
        const bounds = element.querySelector('.page')?.getBoundingClientRect()
        return bounds ? { x: bounds.x, width: bounds.width } : null
      })
      if (layout.mode !== 'workspace') expect(bounds).not.toBeNull()
      if (['/', '/tools'].includes(layout.path) && bounds) {
        const surface = await main.boundingBox()
        expect(bounds.width).toBeLessThanOrEqual(layout.path === '/' ? 1240 : 1104)
        expect(bounds.x + bounds.width / 2).toBeCloseTo(surface!.x + surface!.width / 2, 0)
      } else if (layout.mode === 'standard' && bounds) {
        const geometry = { x: bounds.x, width: bounds.width }
        if (standardBounds) expect(geometry).toEqual(standardBounds)
        standardBounds = geometry
        expect(bounds.width).toBeLessThanOrEqual(1440)
      }
      if (layout.mode === 'focused' && bounds) expect(bounds.width).toBeLessThanOrEqual(940)
      if (width === 1440 && layout.image) await capture(page, layout.image)
      if (width === 1920 && ['round2-library', 'round2-settings'].includes(layout.image || '')) {
        await capture(page, layout.image + '-dark')
      }
    }
  }

  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto('/library')
  const files = page.getByRole('region', { name: '文档列表区域' })
  const nav = page.getByRole('navigation', { name: '资料库分类' })
  const toolbar = page.getByRole('searchbox', { name: '搜索文件名或标签' })
  const toggle = page.getByRole('button', { name: '收起文档分类' })
  await expect(nav).toBeVisible()
  await expect(files.getByRole('link', { name: longName, exact: true })).toHaveAttribute('title', longName)
  const before = await toolbar.boundingBox()
  const metrics = await files.evaluate((element) => {
    element.scrollTop = 250
    return { scrollTop: element.scrollTop, viewportEnd: element.getBoundingClientRect().bottom, pageScroll: window.scrollY }
  })
  expect(metrics.scrollTop).toBe(250)
  const workspaceFrame = await page.locator('.main-shell').boundingBox()
  expect(metrics.viewportEnd).toBeCloseTo(workspaceFrame!.y + workspaceFrame!.height - 1, 0)
  expect(metrics.pageScroll).toBe(0)
  expect(await toolbar.boundingBox()).toEqual(before)
  await expect(files.getByText('未阅读').first()).toBeAttached()
  await toggle.click()
  await expect(nav).toBeHidden()
  await page.getByRole('button', { name: '收起主导航' }).click()
  await expect(page.getByRole('button', { name: '展开主导航' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('button', { name: '展开主导航' })).toBeVisible()

  await page.goto('/notes')
  await expect(page.getByRole('heading', { name: '研究方法' })).toBeVisible()
  const notes = page.getByRole('complementary', { name: '笔记列表' }).locator('.notes-nav-list')
  const noteScroll = await notes.evaluate((element) => { element.scrollTop = 200; return element.scrollTop })
  expect(noteScroll).toBeGreaterThan(0)

  await page.route(`**/api/documents/${primary}/file`, (route) => route.fulfill({ status: 503 }), { times: 1 })
  await page.goto(`/reader/${primary}`)
  await expect(page.getByRole('heading', { name: '无法打开文档' })).toBeVisible()
  await page.getByRole('button', { name: '重新加载 PDF' }).click()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  const surface = page.locator('.pdf-surface')
  await page.getByRole('button', { name: '放大', exact: true }).click()
  await expect(page.locator('.pdf-slot[aria-current="page"] .pdf-sheet')).not.toHaveClass(/pdf-rendering/)
  const top = await surface.evaluate((element) => { element.scrollTop = 180; return element.scrollTop })
  expect(top).toBeGreaterThan(80)
  await page.getByRole('button', { name: '放大', exact: true }).click()
  await expect(page.locator('.pdf-slot[aria-current="page"] .pdf-sheet')).not.toHaveClass(/pdf-rendering/)
  expect(await surface.evaluate((element) => element.scrollTop)).toBeGreaterThan(top)
  await page.getByRole('button', { name: '适应宽度', exact: true }).click()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await expect(assistant).toBeVisible()
  await assistant.getByRole('button', { name: '悬浮研究助手' }).click()
  await expect(page.locator('.assistant-floating')).toBeVisible()
  const frame = await page.locator('.assistant-floating').boundingBox()
  expect(frame!.x + frame!.width).toBeLessThanOrEqual(1280)
  expect(frame!.y + frame!.height).toBeLessThanOrEqual(720)
  await assistant.getByRole('button', { name: '停靠研究助手' }).click()
  await expect(page.locator('.assistant-floating')).toHaveCount(0)
  await capture(page, 'round2-reader')
  expect(errors).toEqual([])
})

test('任务历史分页、类型筛选和详情展示实际处理产物', async ({ page }, testInfo) => {
  test.setTimeout(55_000)
  const pdf = testInfo.outputPath('task-history.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'DocLab task history'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const response = await page.request.post('/api/documents', { multipart: {
    file: { name: 'task-history.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) },
  } })
  expect(response.status()).toBe(201)
  const { data: doc } = await response.json()
  const taskRecords = async () => (await (await page.request.get('/api/tasks')).json()).data as { status: string }[]
  for (const count of [5, 10, 13]) {
    const existing = (await taskRecords()).length
    for (let i = existing; i < count; i++) {
      const task = await page.request.post('/api/tasks', { data: {
        operation: i % 2 ? 'markdown' : 'text', documents: [doc.id],
      } })
      expect(task.status()).toBe(202)
    }
    await expect.poll(async () => (await taskRecords()).filter(({ status }) => status === 'succeeded').length,
      { timeout: 15_000 }).toBe(count)
  }
  await page.goto('/tasks')
  const history = page.getByRole('table', { name: '历史任务' })
  await expect(history.locator('tbody tr')).toHaveCount(12)
  await page.getByRole('button', { name: '下一页历史任务' }).click()
  await expect(history.locator('tbody tr')).toHaveCount(1)
  await page.getByLabel('筛选任务类型').selectOption('markdown')
  await expect(history.locator('tbody tr')).toHaveCount(6)
  await expect(history.getByText('PDF 转 Markdown', { exact: true })).toHaveCount(6)
  await capture(page, 'round2-task-history')
  await history.getByRole('button', { name: '查看PDF 转 Markdown详情', exact: true }).first().click()
  await expect(page.getByRole('region', { name: 'Markdown 源文' })).toContainText('Reference notes')
})

test('较矮的阅读区内可以连续拖动悬浮研究助手', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('floating-assistant.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Floating assistant drag'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.setViewportSize({ width: 1000, height: 720 })
  await page.request.post('/api/workspace')
  const upload = await page.request.post('/api/documents', { multipart: {
    file: { name: 'floating-assistant.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) },
  } })
  expect(upload.status()).toBe(201)
  const { data } = await upload.json()
  await page.goto(`/reader/${data.id}`)
  await page.getByLabel('PDF 第 1 页', { exact: true }).waitFor()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await assistant.getByRole('button', { name: '悬浮研究助手' }).click()
  const frame = page.locator('.assistant-floating')
  const handle = assistant.getByRole('button', { name: /移动研究助手/ })
  await expect(handle).toBeVisible()
  const original = (await frame.boundingBox())!
  const grab = (await handle.boundingBox())!
  const x = grab.x + grab.width / 2
  const y = grab.y + grab.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x - 80, y + 60, { steps: 6 })
  await expect.poll(async () => (await frame.boundingBox())!.y - original.y).toBeGreaterThan(55)
  await page.mouse.move(x - 160, y + 125, { steps: 6 })
  await expect.poll(async () => (await frame.boundingBox())!.y - original.y).toBeGreaterThan(120)
  await page.mouse.up()
  const moved = (await frame.boundingBox())!
  const workspace = (await page.locator('.reader-layout').boundingBox())!
  expect(original.x - moved.x).toBeGreaterThan(150)
  expect(moved.y + moved.height).toBeLessThanOrEqual(workspace.y + workspace.height)
})

test('品牌素材、阅读器悬浮动效与减少动态效果', async ({ page }, testInfo) => {
  test.setTimeout(45_000)
  const pdf = testInfo.outputPath('visual-research.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'A study of paper interfaces'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' })
  await page.goto('/')
  const hero = page.locator('.import-art')
  await expect.poll(() => hero.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true)
  const bounds = await page.getByRole('region', { name: '让阅读成为思考。' }).boundingBox()
  expect(bounds!.height).toBeLessThan(285)
  await capture(page, 'shell-home-empty')
  const upload = await page.request.post('/api/documents', { multipart: {
    file: { name: 'visual-research.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) },
  } })
  expect(upload.status()).toBe(201)
  const { data: record } = await upload.json()
  await page.reload()
  await expect(hero).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: 'PDF 快捷工具' }).getByRole('link')).toHaveCount(4)
  await expect(page.locator('.recent-cover img')).toBeVisible()
  await capture(page, 'motion-home')

  const cdp = testInfo.project.name === 'chromium' && process.env.DOCLAB_REPORT_SCREENSHOTS
    ? await page.context().newCDPSession(page) : undefined
  await cdp?.send('Performance.enable')
  const start = await cdp?.send('Performance.getMetrics')

  await page.getByRole('button', { name: '收起主导航' }).click()
  await expect(page.getByRole('button', { name: '展开主导航' })).toBeVisible()
  await page.getByRole('button', { name: '展开主导航' }).click()
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '工具' }).click()
  await expect(page.locator('.tool-illustration img')).toHaveCount(4)
  await expect(page.getByRole('region', { name: '格式转换' }).getByRole('link')).toHaveCount(3)
  const end = await cdp?.send('Performance.getMetrics')
  if (start && end) {
    const metrics = Object.fromEntries(start.metrics.map((entry) => [entry.name, entry.value]))
    const observed = ['LayoutCount', 'LayoutDuration', 'RecalcStyleCount', 'ScriptDuration', 'TaskDuration']
    console.log('Visual interaction CDP delta', Object.fromEntries(end.metrics
      .filter(({ name }) => observed.includes(name))
      .map(({ name, value }) => [name, Number((value - metrics[name]).toFixed(4))])))
    await cdp?.detach()
  }
  await capture(page, 'motion-tools')

  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '首页' }).click()
  const preview = await page.locator('.home-lead .recent-cover img').boundingBox()
  expect(preview).not.toBeNull()
  await page.mouse.click(preview!.x + preview!.width / 2, preview!.y + preview!.height / 2)
  await expect(page).toHaveURL(new RegExp(`/reader/${record.id}$`))
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '研究助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '研究助手' })
  await expect(assistant.locator('.assistant-welcome img')).toBeVisible()
  const visibleFrames = page.evaluate(async () => {
    function hasInk() {
      const canvas = document.querySelector<HTMLCanvasElement>('.pdf-sheet canvas')
      const context = canvas?.getContext('2d')
      if (!canvas || !context || !canvas.width) return false
      const row = context.getImageData(0, Math.floor(canvas.height * .06), Math.floor(canvas.width * .85), Math.ceil(canvas.height * .1)).data
      return row.some((value, i) => i % 4 === 0 && value < 110 && row[i + 3] === 255)
    }
    for (let sample = 0; sample < 24; sample++) {
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))
      if (!hasInk()) return false
    }
    return true
  })
  await assistant.getByRole('button', { name: '悬浮研究助手' }).click()
  await expect(page.locator('.assistant-floating')).toBeVisible()
  expect(await visibleFrames).toBe(true)
  await capture(page, 'motion-reader-floating')
  await assistant.getByRole('button', { name: '停靠研究助手' }).click()
  await expect(page.locator('.assistant-floating')).toHaveCount(0)

  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.locator('.recent-cover img')).toBeVisible()
  expect(await page.locator('.shell').evaluate((element) => parseFloat(getComputedStyle(element).getPropertyValue('--motion-normal')))).toBe(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await capture(page, 'motion-home-dark-mobile')
  expect(errors).toEqual([])
})

test('Noema 品牌、旧阅读位置、真实封面和窄目录兼容', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('noema-reading.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Noema reading workspace'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const addPdf = async (name: string) => {
    const upload = await page.request.post('/api/documents', { multipart: {
      file: { name, mimeType: 'application/pdf', buffer: readFileSync(pdf) },
    } })
    expect(upload.status()).toBe(201)
    return (await upload.json()).data.id as string
  }
  const first = await addPdf('Noema 第 2 页阅读记录.pdf')
  const second = await addPdf('Noema cover request failure.pdf')
  await page.addInitScript((id) => {
    localStorage.setItem('doclab-reading-page:' + id, '2')
    localStorage.setItem('doclab-reading-time:' + id, '1733788800000')
  }, first)
  await page.route('**/api/documents/' + second + '/file', (route) => route.abort())
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto('/')
  await expect(page).toHaveTitle('Noema · 智能阅读与知识空间')
  const brand = page.getByRole('link', { name: 'Noema 首页' })
  await expect(brand).toHaveCount(1)
  await expect(brand.locator('.brand-wordmark')).toBeVisible()
  const favicon = await page.request.get('/noema.svg')
  expect(favicon.headers()['content-type']).toContain('image/svg+xml')
  const covers = page.locator('.recent-document')
  const recent = covers.filter({ hasText: 'Noema 第 2 页阅读记录.pdf' })
  const broken = covers.filter({ hasText: 'Noema cover request failure.pdf' })
  await expect(recent).toHaveClass(/home-lead/)
  await expect(recent.locator('.document-cover img')).toBeVisible()
  await expect(broken.locator('.cover-unavailable')).toBeVisible()
  await expect(recent.getByText('第 2 / 3 页')).toBeVisible()
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(nav.getByRole('link', { name: '打开最近阅读：Noema 第 2 页阅读记录.pdf' })).toBeVisible()
  await expect(nav.locator('[aria-current]')).toHaveCount(1)
  await page.unrouteAll()
  const firstImage = await recent.locator('.document-cover img').getAttribute('src')
  await recent.getByRole('link', { name: /继续阅读/ }).click()
  await expect(page.getByLabel('PDF 第 2 页', { exact: true })).toBeVisible()
  await expect(nav.getByRole('link', { name: '资料库' })).toHaveAttribute('aria-current', 'location')
  await expect(nav.locator('[aria-current]')).toHaveCount(1)
  await expect(brand.locator('.brand-wordmark')).toBeHidden()
  const outline = page.locator('.reader-outline')
  await outline.getByRole('button', { name: '收起文档导航' }).press('Enter')
  await expect(outline).toBeHidden()
  const outlineToggle = page.getByRole('button', { name: '展开文档导航' })
  await expect(outlineToggle).toBeFocused()
  await expect(outlineToggle).toHaveAttribute('aria-expanded', 'false')
  await outlineToggle.press('Enter')
  await expect(outline).toBeVisible()
  await expect(page.getByRole('button', { name: '收起文档导航' }).first()).toHaveAttribute('aria-expanded', 'true')
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  const divider = page.getByRole('separator', { name: '调整目录宽度' })
  await divider.focus()
  for (let i = 0; i < 5; i++) await divider.press('ArrowLeft')
  const search = outline.getByRole('searchbox')
  await expect(search).toBeVisible()
  await search.fill('Noema')
  await search.press('Enter')
  await expect(outline.getByRole('heading', { name: '搜索结果' })).toBeVisible()
  expect(await outline.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0)
  await page.goto('/library')
  await expect(page.locator('.document-cover img').first()).toBeVisible()
  const paper = page.locator('.library-document').filter({ hasText: 'Noema 第 2 页阅读记录.pdf' }).locator('.document-cover img')
  await expect(paper).toBeVisible()
  expect(await paper.getAttribute('src')).not.toBe(firstImage)
})

test('从阅读器返回资料库时保留浏览位置和筛选条件', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('library-return.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Audit return to library'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const upload = await page.request.post('/api/documents', { multipart: {
    file: { name: 'library-return.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) },
  } })
  expect(upload.status()).toBe(201)
  const { data } = await upload.json()
  expect((await page.request.patch(`/api/documents/${data.id}`, { data: { tags: ['审查样本'] } })).ok()).toBe(true)

  await page.goto('/library')
  const search = page.getByRole('searchbox', { name: '搜索文件名或标签' })
  await search.fill('library-return')
  const tags = page.getByRole('combobox', { name: '筛选标签' })
  const order = page.getByRole('combobox', { name: '排序' })
  await tags.selectOption('审查样本')
  await order.selectOption('name')
  await page.getByRole('link', { name: 'library-return.pdf', exact: true }).click()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '返回资料库' }).click()
  await expect(search).toHaveValue('library-return')
  await expect(tags).toHaveValue('审查样本')
  await expect(order).toHaveValue('name')
})

test('命令面板使用真实工作区数据，支持键盘和连续导航', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('command-sample.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Reading workspace commands'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const doc = await page.request.post('/api/documents', { multipart: {
    file: { name: 'command-sample.pdf', mimeType: 'application/pdf', buffer: readFileSync(pdf) },
  } })
  expect(doc.status()).toBe(201)
  const note = await page.request.post('/api/notes', { data: { title: '研究摘录', body: '资料库中可搜索的混合检索线索' } })
  expect(note.status()).toBe(201)
  await page.goto('/')
  await expect(page.getByRole('region', { name: '最近笔记' }).getByRole('link', { name: /研究摘录/ })).toBeVisible()
  await expect(page.getByRole('region', { name: '让阅读成为思考。' })).toHaveCount(0)
  const trigger = page.getByRole('button', { name: '搜索或执行命令' })
  const dialog = page.getByRole('dialog', { name: '全局命令面板' })
  const query = dialog.getByRole('combobox')
  await trigger.click()
  await expect(query).toBeFocused()
  await query.press('ArrowDown')
  await expect(dialog.getByRole('option', { name: '导入 PDF', selected: true })).toBeVisible()
  await query.press('Escape')
  await expect(trigger).toBeFocused()
  let finishNotes!: () => void
  const pendingNotes = new Promise<void>((resolve) => { finishNotes = resolve })
  await page.route('**/api/notes', async (route) => {
    const response = await route.fetch()
    await pendingNotes
    await route.fulfill({ response })
  }, { times: 1 })
  await page.keyboard.press('Control+k')
  await query.fill('资料库')
  await query.press('ArrowDown')
  const libraryCommand = dialog.getByRole('option', { name: '资料库 前往', exact: true, selected: true })
  try {
    await expect(libraryCommand).toBeVisible()
    await expect(dialog.getByRole('status')).toHaveText('正在搜索笔记…')
  } finally {
    finishNotes()
  }
  await expect(dialog.getByRole('option', { name: /研究摘录/ })).toBeVisible()
  await expect(libraryCommand).toBeVisible()
  await query.fill('无匹配的检索词')
  await expect(dialog.getByRole('status')).toHaveText('没有匹配的文档、笔记或命令。')
  const clear = dialog.getByRole('button', { name: '清空', exact: true })
  await query.press('Tab')
  await expect(clear).toBeFocused()
  await clear.press('Enter')
  await expect(query).toHaveValue('')
  await expect(query).toBeFocused()
  await expect(dialog.getByRole('option', { name: '搜索资料库', selected: true })).toBeVisible()
  await query.press('Escape')
  await page.locator('.main-shell').evaluate((el) => el.setAttribute('data-shell-identity', 'original'))
  await page.keyboard.press('Control+k')
  await query.fill('混合检索')
  await expect(dialog.getByRole('option', { name: /研究摘录/ })).toBeVisible()
  await capture(page, 'shell-command-search')
  await query.press('Enter')
  await expect(page).toHaveURL(/\/notes\?id=/)
  await expect(page.locator('.main-shell')).toHaveAttribute('data-shell-identity', 'original')
  await page.keyboard.press('Control+k')
  await query.fill('command-sample')
  await query.press('Enter')
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  await page.keyboard.press('Control+k')
  await expect(dialog.getByRole('option', { name: /command-sample.pdf/ })).toBeVisible()
  await query.fill('拆分')
  await query.press('Enter')
  await expect(page.getByRole('heading', { name: '拆分 PDF', exact: true })).toBeVisible()
  await page.keyboard.press('Control+k')
  await query.fill('主题')
  await query.press('Enter')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.keyboard.press('Control+k')
  await query.fill('新建笔记')
  await query.press('Enter')
  await expect(page).toHaveURL(/\/notes\?draft=1/)
  await expect(page.getByRole('textbox', { name: '笔记标题' })).toBeFocused()
  await page.keyboard.press('Control+k')
  await query.fill('导入')
  await query.press('Enter')
  await expect(page.getByRole('dialog', { name: '上传 PDF' })).toBeVisible()
  await expect(dialog).toBeHidden()
})

test('命令面板笔记查询失败时可继续导航并用键盘重试', async ({ page }) => {
  const workspace = await page.request.post('/api/workspace')
  expect(workspace.ok()).toBeTruthy()
  const created = await page.request.post('/api/notes', { data: { title: '重试验证笔记', body: '重新连接后显示这条记录' } })
  expect(created.status()).toBe(201)
  await page.goto('/')
  await expect(page.getByRole('link', { name: /重试验证笔记/ })).toBeVisible()
  await page.route('**/api/notes', (route) => route.fulfill({
    status: 503,
    json: { error: { code: 'test_unavailable', message: '暂时无法读取笔记。' } },
  }), { times: 1 })
  await page.getByRole('button', { name: '搜索或执行命令' }).click()
  const dialog = page.getByRole('dialog', { name: '全局命令面板' })
  const query = dialog.getByRole('combobox')
  await query.fill('资料库')
  await expect(dialog.getByRole('option', { name: '资料库 前往', exact: true })).toBeVisible()
  await expect(dialog.getByRole('status')).toHaveText('暂时无法搜索笔记。')
  await query.fill('重新连接')
  await expect(dialog.getByRole('option')).toHaveCount(0)
  await expect(dialog.getByRole('status')).toHaveText('暂时无法搜索笔记。')
  await query.press('Tab')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  const retry = dialog.getByRole('button', { name: '重试' })
  await expect(retry).toBeFocused()
  await retry.press('Enter')
  await expect(query).toBeFocused()
  await expect(query).toHaveValue('重新连接')
  await expect(dialog.getByRole('option', { name: /重试验证笔记/, selected: true })).toBeVisible()
  await expect(dialog.getByRole('status')).toBeEmpty()
})

test('笔记列表能搜索摘要之外的正文并在查询失败后重试', async ({ page }) => {
  await page.request.post('/api/workspace')
  const created = await page.request.post('/api/notes', { data: {
    title: '论文复查摘录', body: '复查论文原文和实验安排。'.repeat(45) + '\n\n最后一段包含 ZetaEvidence804。',
  } })
  expect(created.status()).toBe(201)
  await page.goto('/notes')
  const list = page.getByRole('complementary', { name: '笔记列表' })
  const entry = list.getByRole('link', { name: /论文复查摘录/ })
  await expect(entry).toBeVisible()
  await expect(entry).not.toContainText('ZetaEvidence804')
  await page.route('**/api/notes/body-matches?*', (route) => route.fulfill({
    status: 503, json: { error: { code: 'test_unavailable', message: '暂时无法搜索正文。' } },
  }), { times: 1 })
  const search = list.getByRole('searchbox', { name: '搜索笔记' })
  await search.fill('zetaevidence804')
  await expect(list.getByRole('status')).toContainText('暂时无法搜索正文。')
  await list.getByRole('button', { name: '重试' }).click()
  await expect(search).toBeFocused()
  await expect(entry).toBeVisible()
  await search.fill('完全不同的关键词')
  await expect(list.getByText('没有匹配的笔记。')).toBeVisible()
  await search.clear()
  await expect(entry).toBeVisible()
})

test('首页在真实文档与长内容下保持统一层级和响应式布局', async ({ page }, testInfo) => {
  const pdf = testInfo.outputPath('home-layout.pdf')
  execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'Noema Home Layout'], {
    cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
  })
  await page.request.post('/api/workspace')
  const names = [
    '首页主文档.pdf',
    '研究方法与证据-' + '超长文件名用于检查截断与扫读-'.repeat(4) + '.pdf',
    '研究样本三.pdf',
    '研究样本四.pdf',
  ]
  const documents = []
  for (const name of names) {
    const response = await page.request.post('/api/documents', { multipart: {
      file: { name, mimeType: 'application/pdf', buffer: readFileSync(pdf) },
    } })
    expect(response.status()).toBe(201)
    documents.push((await response.json()).data)
  }
  await page.addInitScript((items) => {
    items.forEach(({ id }, index) => {
      localStorage.setItem('doclab-reading-time:' + id, String(400 - index * 100))
      if (index < 3) localStorage.setItem('doclab-reading-page:' + id, String(index + 1))
    })
  }, documents)
  for (const [title, documentId] of [
    [`第 2 页摘录 · ${names[1]}`, documents[1].id],
    ['研究结论与后续问题', documents[0].id],
    ['没有关联文档的笔记', null],
  ]) {
    const response = await page.request.post('/api/notes', { data: {
      title, document_id: documentId,
      body: '摘要需要稳定地限制在两行之内，同时保留足够清晰的阅读层级。'.repeat(12),
      ...(title.startsWith('第 2 页摘录') ? { source: { page: 2, text: '真实摘录内容', rects: [] } } : {}),
    } })
    expect(response.status()).toBe(201)
  }

  const submitted = new Date().toISOString()
  const source = (index: number) => ({
    id: documents[index].id, name: documents[index].name, pages: 3, size: documents[index].size,
  })
  const running = {
    id: 'home-running', operation: 'ocr', document_id: documents[0].id, source_ids: [documents[0].id],
    source_documents: [source(0)], status: 'running', error: null, created_at: submitted,
    started_at: submitted, finished_at: null, progress: { completed: 1, total: 3 }, result: null, artifacts: [],
  }
  const failed = {
    id: 'home-failed', operation: 'rotate', document_id: documents[1].id, source_ids: [documents[1].id],
    source_documents: [source(1)], status: 'failed', error: '测试失败状态', created_at: submitted,
    started_at: submitted, finished_at: submitted, progress: null, result: null, artifacts: [],
  }
  const succeeded = {
    id: 'home-succeeded', operation: 'extract', document_id: documents[0].id, source_ids: [documents[0].id],
    source_documents: [source(0)], status: 'succeeded', error: null, created_at: submitted,
    started_at: submitted, finished_at: submitted, progress: null, result: { output_pages: [2] },
    artifacts: [{ id: 'home-artifact', name: '首页主文档-extract.pdf', size: 1280 }],
  }
  const cancelled = { ...failed, id: 'home-cancelled', status: 'cancelled', error: null }
  let currentTasks = [running, failed, succeeded]
  await page.route('**/api/tasks', (route) => route.fulfill({ json: { data: currentTasks } }))
  await page.route('**/api/assistant/config', (route) => route.fulfill({ json: { data: { available: true } } }))
  await page.route('**/api/settings', (route) => route.fulfill({ json: { data: {
    png: true, ocr_languages: ['eng'], ocr_language: 'eng', ocr_max_pages: 20, storage: 'local', version: 'test',
    model: 'test-model', destination: 'https://example.com', model_base_url: 'https://example.com',
    model_source: 'workspace', model_key_saved: true,
  } } }))

  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/')
  const quick = page.locator('.home-quick-actions')
  await expect(quick).toHaveCount(1)
  const quickItems = quick.locator(':scope > *')
  await expect(quickItems).toHaveCount(7)
  await expect(quickItems.nth(0)).toHaveText(/向文档提问/)
  await expect(quickItems.nth(1)).toHaveText(/文档索引/)
  await expect(quickItems.nth(2)).toHaveText(/OCR 识别/)
  await expect(quickItems.nth(3)).toHaveText(/合并 PDF/)
  expect(await quick.evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(' ').length)).toBe(4)
  const controlSizes = await quickItems.evaluateAll((elements) => elements.map((element) => ({
    width: element.getBoundingClientRect().width, height: element.getBoundingClientRect().height,
  })))
  for (const size of controlSizes) {
    expect(size.width).toBeCloseTo(controlSizes[0].width, 0)
    expect(size.height).toBeCloseTo(controlSizes[0].height, 0)
  }
  await quickItems.first().focus()
  await expect(quickItems.first()).toHaveCSS('outline-width', '2px')
  const search = page.getByRole('button', { name: '搜索或执行命令' })
  expect((await search.boundingBox())!.width).toBeGreaterThanOrEqual(240)
  await expect(search).toHaveAttribute('title', /Ctrl K|⌘ K/)

  const recentDocuments = page.locator('.recent-document')
  await expect(recentDocuments).toHaveCount(4)
  const longTitle = recentDocuments.nth(1).locator('.recent-file-link')
  await expect(longTitle).toHaveAttribute('title', names[1])
  await expect(longTitle).toHaveCSS('text-overflow', 'ellipsis')
  const listBounds = await recentDocuments.evaluateAll((elements) => elements.slice(1).map((element) => ({
    x: element.getBoundingClientRect().x, width: element.getBoundingClientRect().width,
  })))
  expect(listBounds[1].x).toBeCloseTo(listBounds[0].x, 0)
  expect(listBounds[1].width).toBeCloseTo(listBounds[0].width, 0)

  const excerptNote = page.locator('.home-note-row').filter({ hasText: '第 2 页摘录' })
  await expect(excerptNote.locator('.home-note-title')).toHaveText('第 2 页摘录')
  await expect(excerptNote.locator('.home-note-source')).toHaveText(names[1])
  await expect(excerptNote.locator('.home-note-source')).toHaveAttribute('title', names[1])
  await expect(excerptNote.locator('.home-note-excerpt')).toHaveCSS('-webkit-line-clamp', '2')
  await expect(page.locator('.home-note-row')).toHaveCount(3)

  const activity = page.locator('.workspace-activity')
  await expect(activity.locator('.home-activity-head')).toHaveText(/操作类型.*文档.*状态.*时间.*下载/)
  await expect(activity.getByText('处理中', { exact: true })).toBeVisible()
  await expect(activity.getByRole('progressbar')).toHaveAttribute('value', '1')
  await expect(activity.getByText('失败', { exact: true })).toBeVisible()
  await expect(activity.getByRole('link', { name: /重新配置任务/ })).toBeVisible()
  await expect(activity.getByRole('link', { name: /查看详情并重试/ })).toHaveAttribute('href', '/tasks?selected=home-failed')
  const homeDownload = activity.getByRole('link', { name: /extract.pdf/ })
  await expect(homeDownload).toHaveAttribute('download', '首页主文档-extract.pdf')
  const headerColumns = await activity.locator('.home-activity-head > span').evaluateAll(
    (elements) => elements.map((element) => element.getBoundingClientRect().left),
  )
  const rowColumns = await activity.locator('.task-entry').first().locator(':scope > :nth-child(-n+5)').evaluateAll(
    (elements) => elements.map((element) => element.getBoundingClientRect().left),
  )
  expect(rowColumns).toEqual(headerColumns)
  await capture(page, 'home-refined-1440')

  for (const width of [2560, 1440, 1024, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
    await expect(page.getByRole('heading', { name: '你的空间' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    expect(await page.locator('.workspace-home').evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true)
    expect(await activity.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true)
    const columns = width === 390 ? 2 : 4
    await expect.poll(() => quick.evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(' ').length)).toBe(columns)
    const contentColumns = await page.locator('.home-content-grid').evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(' ').length)
    expect(contentColumns).toBe(width === 390 ? 1 : 2)
    if (width === 2560) await capture(page, 'home-refined-2560')
    if (width === 1024) await capture(page, 'home-refined-1024')
    if (width === 390) {
      await capture(page, 'home-refined-mobile')
      await activity.scrollIntoViewIfNeeded()
      await capture(page, 'home-refined-mobile-activity')
    }
  }

  const cover = recentDocuments.nth(1).locator('.recent-cover')
  await cover.scrollIntoViewIfNeeded()
  const secondCover = await cover.boundingBox()
  expect(secondCover).not.toBeNull()
  await page.mouse.click(secondCover!.x + secondCover!.width / 2, secondCover!.y + secondCover!.height / 2)
  await expect(page).toHaveURL(new RegExp(`/reader/${documents[1].id}\\?page=2`))
  await page.goto('/')
  await excerptNote.press('Enter')
  await expect(page).toHaveURL(/\/notes\?id=/)

  currentTasks = [cancelled]
  await page.goto('/')
  await expect(page.locator('.workspace-activity').getByText('已取消', { exact: true })).toBeVisible()
  const accessibility = await new AxeBuilder({ page }).analyze()
  expect(accessibility.violations).toEqual([])
})

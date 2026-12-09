import { mkdirSync } from 'node:fs'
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
  await expect(page.getByRole('heading', { name: '文档工作台' })).toBeVisible()
  await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
  await page.getByTestId('pdf-upload').setInputFiles(pdf)
  await expect(page.getByRole('link', { name: 'course-research.pdf', exact: true })).toBeVisible()
  await capture(page, 'workspace')
  await page.getByRole('navigation').getByRole('link', { name: '文档库' }).click()
  await page.getByRole('button', { name: '新建文件夹' }).click()
  await page.getByLabel('文件夹名称').fill('课程论文')
  await expect(page.getByLabel('文件夹名称')).toHaveValue('课程论文')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await page.getByRole('button', { name: '编辑 course-research.pdf' }).click()
  await page.getByLabel('文件夹', { exact: true }).selectOption({ label: '课程论文' })
  await page.getByLabel('标签', { exact: true }).fill('证据，Web')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await page.getByRole('button', { name: '收藏 course-research.pdf' }).click()
  await expect(page.getByRole('button', { name: '取消收藏 course-research.pdf' })).toBeVisible()
  await page.getByRole('button', { name: '收藏', exact: true }).click()
  await page.getByRole('searchbox').fill('证据')
  await page.getByRole('link', { name: 'course-research.pdf', exact: true }).click()
  await expect(page.getByLabel('PDF 第 1 页', { exact: true })).toBeVisible()
  expect(await page.getByLabel('PDF 第 1 页', { exact: true }).evaluate((canvas: HTMLCanvasElement) => {
    const pixels = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data
    return pixels.some((value, index) => index % 4 === 0 && value < 50)
  })).toBe(true)
  await page.getByRole('button', { name: 'Reference notes' }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  const zoom = await page.locator('.zoom-label').textContent()
  await page.getByRole('button', { name: '放大' }).click()
  await expect(page.locator('.zoom-label')).not.toHaveText(zoom!)
  await page.getByRole('searchbox', { name: '搜索 PDF 文本' }).fill('Final conclusion')
  await page.getByRole('button', { name: '开始文内搜索' }).click()
  await expect(page.getByText('在 1 页找到结果')).toBeVisible()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('3')
  await page.reload()
  await expect(page.getByLabel('PDF 第 3 页', { exact: true })).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '文档库' }).click()
  await page.getByRole('link', { name: 'course-research.pdf', exact: true }).click()
  await expect(page.getByLabel('PDF 第 3 页', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '提取页面' }).click()
  await page.getByLabel('页码范围').fill('3')
  await page.getByRole('button', { name: '开始处理' }).click()
  await expect(page.getByText('已完成')).toBeVisible()
  await capture(page, 'result')
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: /extract.pdf/ }).click()
  expect((await download).suggestedFilename()).toBe('extract.pdf')
  await page.getByRole('navigation').getByRole('link', { name: '任务记录' }).click()
  await expect(page).toHaveURL(/\/tasks(?:\?|$)/)
  await expect(page.getByRole('article').getByText('已完成')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('link', { name: /extract.pdf/ })).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '文档库' }).click()
  await page.getByRole('button', { name: '删除 course-research.pdf' }).click()
  await page.getByRole('button', { name: '确认删除' }).click()
  await expect(page.getByText('还没有文档')).toBeVisible()
  expect(errors).toEqual([])
})

test('窄屏可导航且没有横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '文档工作台' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('link', { name: /拆分 PDF/ }).click()
  await expect(page.getByRole('heading', { name: '拆分 PDF' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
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
  await page.getByRole('button', { name: '文档助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '文档助手' })
  await assistant.getByRole('button', { name: '建立索引', exact: true }).click()
  await expect(assistant.getByText('3 个片段', { exact: true })).toBeVisible({ timeout: 10000 })

  await assistant.getByRole('textbox', { name: '问题或关键词' }).fill('Reference notes')
  await assistant.getByRole('button', { name: '查找原文' }).click()
  await assistant.getByRole('button', { name: '第 2 页', exact: true }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')

  await assistant.getByRole('combobox', { name: '检索范围' }).selectOption('page')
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
  await assistant.getByRole('button', { name: '查找原文' }).click()
  await expect(assistant.getByRole('button', { name: '第 2 页', exact: true })).toBeVisible()
  await assistant.getByRole('combobox', { name: '检索范围' }).selectOption('all')
  await assistant.getByRole('button', { name: '总结', exact: true }).click()
  await expect(assistant.getByRole('heading', { name: '文档总结' })).toBeVisible()
  await expect(assistant.getByText(/证据包含：.*Methods and evidence/)).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: '任务记录' }).click()
  await expect(page).toHaveURL(/\/tasks(?:\?|$)/)
  await expect(page.getByRole('heading', { name: '文档索引' })).toBeVisible()
  await expect(page.getByRole('article').getByText('已完成')).toBeVisible()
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
  await page.getByRole('button', { name: '文档助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '文档助手' })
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
  await page.getByRole('button', { name: '文档助手', exact: true }).click()
  const assistant = page.getByRole('complementary', { name: '文档助手' })
  await assistant.getByRole('button', { name: '建立索引', exact: true }).click()
  await expect(assistant.getByText('3 个片段', { exact: true })).toBeVisible({ timeout: 10000 })
  const divider = page.getByRole('separator', { name: '调整文档助手宽度' })
  const previousWidth = Number(await divider.getAttribute('aria-valuenow'))
  await divider.focus()
  await divider.press('ArrowLeft')
  await expect(divider).toHaveAttribute('aria-valuenow', String(previousWidth + 16))

  await page.getByRole('button', { name: 'Reference notes', exact: true }).click()
  const line = page.locator('.textLayer').getByText('Reference notes', { exact: true })
  await line.evaluate((element) => {
    const range = document.createRange()
    range.selectNodeContents(element)
    const selection = window.getSelection()!
    selection.removeAllRanges()
    selection.addRange(range)
  })
  await page.getByRole('button', { name: '翻译', exact: true }).click()
  await expect(assistant.getByText('第 2 页选区', { exact: true })).toBeVisible()
  await assistant.getByRole('checkbox').check()
  await assistant.getByRole('button', { name: '翻译选区', exact: true }).click()
  await expect(assistant.getByRole('button', { name: '保存为笔记' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: '文档助手', exact: true }).click()
  await assistant.getByText('会话历史', { exact: true }).click()
  const history = assistant.getByRole('combobox', { name: '选择会话' })
  await history.selectOption({ label: '将选中文字翻译为 中文' })
  await expect(assistant.getByRole('heading', { name: '选区翻译', exact: true })).toBeVisible()
  await expect(assistant.getByRole('button', { name: '查看引用 S1，第 2 页' })).toBeVisible()
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('3')
  await assistant.getByRole('button', { name: '保存为笔记' }).click()
  await expect(page.getByRole('heading', { name: '知识笔记' })).toBeVisible()
  const editor = page.getByRole('textbox', { name: 'Markdown 正文' })
  await expect(editor).toHaveValue(/Reference notes/)
  await editor.fill(await editor.inputValue() + '\n\n## 我的整理\n\n重读第二页。')
  await page.getByRole('button', { name: '保存笔记', exact: true }).click()
  await expect(page.getByText('笔记已保存。')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '我的整理', exact: true })).toBeVisible()
  await capture(page, 'notes')
  await page.getByRole('link', { name: '第 2 页', exact: true }).click()
  await expect(page.getByLabel('页码', { exact: true })).toHaveValue('2')
  await page.getByRole('link', { name: '提取页面', exact: true }).click()
  await page.getByLabel('页码范围').fill('2')
  await page.getByRole('button', { name: '开始处理' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: /extract.pdf/ }).click()
  expect((await download).suggestedFilename()).toBe('extract.pdf')
})

test('OCR 在页数上限内可用，超限时可跳到预选原件的拆分工具', async ({ page }, testInfo) => {
  await page.route('**/api/settings', (route) => route.fulfill({ json: { data: {
    ocr_language: 'eng', ocr_max_pages: 20,
  } } }))
  const assistant = page.getByRole('complementary', { name: '文档助手' })
  for (const pages of [20, 21]) {
    const name = `ocr-${pages}.pdf`
    const pdf = testInfo.outputPath(name)
    execFileSync('uv', ['run', 'python', 'tests/pdf_fixture.py', pdf, 'OCR page limit', String(pages)], {
      cwd: fileURLToPath(new URL('../../backend/', import.meta.url)),
    })
    await page.goto('/')
    await page.getByRole('button', { name: '上传 PDF', exact: true }).first().click()
    await page.getByTestId('pdf-upload').setInputFiles(pdf)
    await page.getByRole('link', { name, exact: true }).click()
    await page.getByRole('button', { name: '文档助手', exact: true }).click()
    await expect(assistant.getByText('英语 · 最多 20 页')).toBeVisible()
    if (pages === 20) await expect(assistant.getByRole('button', { name: 'OCR 识别扫描页' })).toBeEnabled()
  }
  await expect(assistant.getByText(/有 21 页，超出 OCR 页数限制/)).toBeVisible()
  await expect(assistant.getByRole('button', { name: 'OCR 识别扫描页' })).toHaveCount(0)
  await assistant.getByRole('link', { name: '拆分 PDF' }).click()
  await expect(page.getByRole('heading', { name: '拆分 PDF' })).toBeVisible()
  await expect(page.getByRole('button', { name: '移除 ocr-21.pdf' })).toBeVisible()
})

test('键盘可打开文档搜索，主要页面通过自动无障碍检查', async ({ page }) => {
  async function audit() {
    const result = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(result.violations.map(({ id, nodes }) => ({ id, elements: nodes.map((node) => node.target) }))).toEqual([])
  }
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '文档工作台' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: '跳到主要内容' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('main')).toBeFocused()
  await audit()
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('searchbox', { name: '搜索文件名或标签' })).toBeFocused()
  await audit()
  await page.getByRole('navigation').getByRole('link', { name: '知识笔记' }).click()
  await expect(page.getByRole('textbox', { name: 'Markdown 正文' })).toBeVisible()
  await audit()
  await page.getByRole('navigation').getByRole('link', { name: '设置' }).click()
  await expect(page.getByRole('combobox', { name: '主题' })).toBeVisible()
  await audit()
})

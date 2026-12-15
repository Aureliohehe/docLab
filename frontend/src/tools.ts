import { BookOpenCheck, Combine, FileCode2, FileText, Image, RotateCw, ScanLine, ScanText, Scissors, Telescope } from 'lucide-vue-next'
import type { Operation, ProcessingTask } from './api'

export const tools = {
  merge: { name: '合并 PDF', icon: Combine, description: '按指定顺序将多份 PDF 合为一份。' },
  split: { name: '拆分 PDF', icon: Scissors, description: '按分割点或页码范围生成多份 PDF。' },
  rotate: { name: '旋转页面', icon: RotateCw, description: '调整指定页面或整份文档的方向。' },
  extract: { name: '提取页面', icon: ScanLine, description: '选取需要的页面，生成一份新 PDF。' },
  text: { name: 'PDF 转文本', icon: FileText, description: '将可提取的正文导出为纯文本。' },
  markdown: { name: 'PDF 转 Markdown', icon: FileCode2, description: '按页整理正文，导出为 Markdown。' },
  png: { name: 'PDF 转 PNG', icon: Image, description: '将指定页面导出为 PNG 图片。' },
}

export const pageOperations: Operation[] = ['merge', 'split', 'rotate', 'extract']
export const conversions: Operation[] = ['text', 'markdown', 'png']
export const outputFormats: Record<Operation, string> = {
  merge: 'PDF', split: 'PDF', rotate: 'PDF', extract: 'PDF', text: 'TXT', markdown: 'MD', png: 'PNG',
}
export const operations = [...pageOperations, ...conversions]

export function taskTool(operation: ProcessingTask['operation']) {
  if (operation === 'research') return { name: '领域调研', icon: Telescope }
  if (operation === 'index') return { name: '文档索引', icon: BookOpenCheck }
  if (operation === 'ocr') return { name: 'OCR 识别', icon: ScanText }
  return tools[operation]
}

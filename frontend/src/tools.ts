import { BookOpenCheck, Combine, FileCode2, FileText, Image, RotateCw, ScanLine, ScanText, Scissors } from 'lucide-vue-next'
import type { Operation, ProcessingTask } from './api'

export const tools = {
  merge: { name: '合并 PDF', icon: Combine },
  split: { name: '拆分 PDF', icon: Scissors },
  rotate: { name: '旋转页面', icon: RotateCw },
  extract: { name: '提取页面', icon: ScanLine },
  text: { name: 'PDF 转文本', icon: FileText },
  markdown: { name: 'PDF 转 Markdown', icon: FileCode2 },
  png: { name: 'PDF 转 PNG', icon: Image },
}

export const pageOperations: Operation[] = ['merge', 'split', 'rotate', 'extract']
export const conversions: Operation[] = ['text', 'markdown', 'png']
export const operations = [...pageOperations, ...conversions]

export function taskTool(operation: ProcessingTask['operation']) {
  if (operation === 'index') return { name: '文档索引', icon: BookOpenCheck }
  if (operation === 'ocr') return { name: 'OCR 识别', icon: ScanText }
  return tools[operation]
}

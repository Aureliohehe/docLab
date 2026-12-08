import { BookOpenCheck, Combine, FileCode2, FileText, Image, RotateCw, ScanLine, ScanText, Scissors } from 'lucide-vue-next'
import type { Operation, ProcessingTask } from './api'

export const tools = {
  merge: { name: '合并 PDF', description: '按指定顺序组合多份文档', icon: Combine, color: 'mint' },
  split: { name: '拆分 PDF', description: '按页码范围拆成多个文件', icon: Scissors, color: 'peach' },
  rotate: { name: '旋转页面', description: '调整指定页面的方向', icon: RotateCw, color: 'iris' },
  extract: { name: '提取页面', description: '将选定页面导出为新文件', icon: ScanLine, color: 'sky' },
  text: { name: 'PDF 转文本', description: '提取文本为 UTF-8 文件', icon: FileText, color: 'mint' },
  markdown: { name: 'PDF 转 Markdown', description: '按页整理可提取的文本', icon: FileCode2, color: 'iris' },
  png: { name: 'PDF 转 PNG', description: '将单页渲染为图片', icon: Image, color: 'sky' },
}

export const pageOperations: Operation[] = ['merge', 'split', 'rotate', 'extract']
export const conversions: Operation[] = ['text', 'markdown', 'png']
export const operations = [...pageOperations, ...conversions]

export function taskTool(operation: ProcessingTask['operation']) {
  if (operation === 'index') return { name: '文档索引', icon: BookOpenCheck, color: 'mint' }
  if (operation === 'ocr') return { name: 'OCR 识别', icon: ScanText, color: 'peach' }
  return tools[operation]
}

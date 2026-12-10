export const MAX_TOOL_PAGES = 500
export const MAX_FILE_BYTES = 40 * 1024 ** 2
export const MAX_TASK_BYTES = 2 * MAX_FILE_BYTES
export const MAX_TOOL_FILES = 10

export function range(first: number, last: number) {
  return Array.from({ length: Math.max(0, last - first + 1) }, (_, offset) => first + offset)
}

export function readGroups(source: string, pages: number): number[][] {
  const input = source.trim().replace(/，/g, ',')
  if (input.length > 256) throw new Error('页码范围最多 256 个字符。')
  const groups = input.split(',').map((part) => {
    const match = /^\s*(\d{1,3})(?:\s*-\s*(\d{1,3}))?\s*$/.exec(part)
    if (!match) throw new Error('请输入页码或范围，例如 1-3,5。')
    const first = Number(match[1])
    const last = Number(match[2] ?? match[1])
    if (first < 1 || last < first || last > pages) throw new Error(`页码必须在 1 至 ${pages} 之间，且范围应从小到大。`)
    return range(first, last)
  })
  if (groups.length > 20 || groups.flat().length > MAX_TOOL_PAGES) throw new Error('一次最多提交 20 个范围、共 500 页。')
  return groups
}

export function formatPages(pages: number[]) {
  const groups: string[] = []
  let first: number | undefined
  let last: number | undefined
  for (const page of pages) {
    if (first !== undefined && last !== undefined && page !== last + 1) {
      groups.push(first === last ? String(first) : `${first}-${last}`)
      first = undefined
    }
    first ??= page
    last = page
  }
  if (first !== undefined) groups.push(first === last ? String(first) : `${first}-${last}`)
  return groups.join(',')
}

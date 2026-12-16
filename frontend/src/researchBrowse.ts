import { reactive } from 'vue'

type FullText = 'all' | 'pdf' | 'missing' | 'available' | 'failed'
type View = 'route' | 'category'

const saved = new Map<string, ReturnType<typeof createBrowseState>>()

function createBrowseState() {
  return reactive({
    search: '', category: '', priority: '', reading: '', fullText: 'all' as FullText, view: 'route' as View,
    expanded: new Set<string>(), scroll: 0, focus: '',
  })
}

export function researchBrowse(id: string) {
  const existing = saved.get(id)
  if (existing) return existing
  const state = createBrowseState()
  if (id) {
    if (saved.size === 100) {
      const earliest = saved.keys().next().value
      if (earliest) saved.delete(earliest)
    }
    saved.set(id, state)
  }
  return state
}

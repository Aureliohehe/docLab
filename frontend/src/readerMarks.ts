export interface PageRect {
  x: number
  y: number
  width: number
  height: number
}

export interface Highlight {
  id: string
  page: number
  text: string
  rects: PageRect[]
}

interface ReaderMarks {
  bookmarks: number[]
  highlights: Highlight[]
}

export function loadReaderMarks(id: string): ReaderMarks {
  try {
    const value = JSON.parse(localStorage.getItem(`doclab-reader-marks:${id}`) || 'null')
    if (Array.isArray(value?.bookmarks) && Array.isArray(value?.highlights)) return value
  } catch { /* Reading continues if local storage is unavailable. */ }
  return { bookmarks: [], highlights: [] }
}

export function saveReaderMarks(id: string, marks: ReaderMarks) {
  localStorage.setItem(`doclab-reader-marks:${id}`, JSON.stringify(marks))
}

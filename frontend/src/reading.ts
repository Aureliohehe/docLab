export function readingPosition(id: string) {
  try {
    const page = Number(localStorage.getItem(`doclab-reading-page:${id}`))
    const opened = Number(localStorage.getItem(`doclab-reading-time:${id}`))
    return { page: Number.isInteger(page) && page > 0 ? page : null, opened: Number.isFinite(opened) && opened > 0 ? opened : 0 }
  } catch {
    return { page: null, opened: 0 }
  }
}

export function rememberReading(id: string, page: number) {
  try {
    localStorage.setItem(`doclab-reading-page:${id}`, String(page))
    localStorage.setItem(`doclab-reading-time:${id}`, String(Date.now()))
  } catch { /* Reading continues with storage disabled. */ }
}

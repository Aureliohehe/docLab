import { AnnotationMode, getDocument, GlobalWorkerOptions } from 'pdfjs-dist/legacy/build/pdf.mjs'
import worker from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'
import { artifactUrl, fileUrl } from './api'

GlobalWorkerOptions.workerSrc = worker
const assets = import.meta.env.BASE_URL + 'pdfjs/'

export function openPdf(id: string, preview = false) {
  return openPdfUrl(fileUrl(id), preview)
}

function openPdfUrl(url: string, preview: boolean) {
  return getDocument({
    url, cMapUrl: assets + 'cmaps/', cMapPacked: true,
    standardFontDataUrl: assets + 'standard_fonts/', wasmUrl: assets + 'wasm/', iccUrl: assets + 'iccs/',
    maxImageSize: 20_000_000, canvasMaxAreaInBytes: 64 * 1024 ** 2,
    disableAutoFetch: preview, disableStream: preview,
  })
}

const covers = new Map<string, string>()
const coverQueues = [Promise.resolve(), Promise.resolve()]
let queueSlot = 0

export function loadCover(id: string, signal: AbortSignal, pageNumber = 1, artifact = false) {
  const key = `${artifact ? 'artifact' : 'document'}:${id}:${pageNumber}`
  const slot = queueSlot++ % coverQueues.length
  const pending = coverQueues[slot].then(async () => {
    signal.throwIfAborted()
    const cached = covers.get(key)
    if (cached) return cached
    const task = openPdfUrl(artifact ? artifactUrl(id, false) : fileUrl(id), true)
    let cleanup: Promise<void> | undefined
    const close = () => { cleanup ??= task.destroy().catch(() => {}) }
    const timer = setTimeout(close, 12_000)
    signal.addEventListener('abort', close, { once: true })
    try {
      const pdf = await task.promise
      const page = await pdf.getPage(Math.min(pdf.numPages, Math.max(1, pageNumber)))
      const natural = page.getViewport({ scale: 1 })
      const viewport = page.getViewport({ scale: Math.min(288 / natural.width, 360 / natural.height) })
      const canvas = document.createElement('canvas')
      canvas.width = Math.ceil(viewport.width)
      canvas.height = Math.ceil(viewport.height)
      await page.render({ canvas, viewport, annotationMode: AnnotationMode.DISABLE }).promise
      signal.throwIfAborted()
      const image = canvas.toDataURL('image/webp', .85)
      if (covers.size >= 40) covers.delete(covers.keys().next().value!)
      covers.set(key, image)
      return image
    } finally {
      clearTimeout(timer)
      signal.removeEventListener('abort', close)
      close()
      await cleanup
    }
  })
  coverQueues[slot] = pending.then(() => {}, () => {})
  return pending
}

/** PDF.js, loaded only when a PDF is opened: import this module with `import()`. */
import {
  GlobalWorkerOptions,
  getDocument,
  InvalidPDFException,
  PasswordException,
  type PDFDocumentLoadingTask,
  type PDFDocumentProxy,
  ResponseException,
  TextLayer,
  version,
} from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = workerUrl

const DATA = import.meta.env.DEV ? '/node_modules/pdfjs-dist' : `/assets/pdfjs-${version}`
/** The largest canvas that every browser accepts (the limit of Safari on phones). */
const MAX_PIXELS = 16_777_216

export type PdfDocument = PDFDocumentProxy

/** PDF.js draws the pages itself: scripts and forms inside the file do nothing. */
export function openPdf(url: string): PDFDocumentLoadingTask {
  return getDocument({
    url,
    cMapUrl: `${DATA}/cmaps/`,
    iccUrl: `${DATA}/iccs/`,
    standardFontDataUrl: `${DATA}/standard_fonts/`,
    wasmUrl: `${DATA}/wasm/`,
    enableXfa: false,
  })
}

export type Problem = 'damaged' | 'protected' | 'missing' | 'unreachable'

export function problemOf(error: unknown): Problem {
  if (error instanceof InvalidPDFException) return 'damaged'
  if (error instanceof PasswordException) return 'protected'
  if (error instanceof ResponseException && error.status === 404) return 'missing'
  return 'unreachable'
}

/**
 * Draws a page in `host`, as wide as `width`, with its text on top: invisible, but it can be
 * selected and read aloud. The previous page stays until the new one is ready.
 */
export async function drawPage(
  pdf: PdfDocument,
  number: number,
  host: HTMLElement,
  width: number,
  signal: AbortSignal,
): Promise<void> {
  const page = await pdf.getPage(number)
  signal.throwIfAborted()
  const scale = width / page.getViewport({ scale: 1 }).width
  const viewport = page.getViewport({ scale })
  const sharpness = Math.min(
    window.devicePixelRatio || 1,
    Math.sqrt(MAX_PIXELS / (viewport.width * viewport.height)),
  )

  const canvas = document.createElement('canvas')
  canvas.width = Math.floor(viewport.width * sharpness)
  canvas.height = Math.floor(viewport.height * sharpness)
  canvas.setAttribute('aria-hidden', 'true')
  const text = document.createElement('div')
  text.className = 'pdf-text'
  const sheet = document.createElement('div')
  sheet.className = 'pdf-sheet'
  sheet.style.width = `${viewport.width}px`
  sheet.style.height = `${viewport.height}px`
  sheet.style.setProperty('--total-scale-factor', String(viewport.scale * viewport.userUnit))
  sheet.append(canvas, text)

  const drawing = page.render({
    canvas,
    viewport,
    transform: sharpness === 1 ? undefined : [sharpness, 0, 0, sharpness, 0, 0],
  })
  const layer = new TextLayer({
    textContentSource: page.streamTextContent(),
    container: text,
    viewport,
  })
  signal.addEventListener(
    'abort',
    () => {
      drawing.cancel()
      layer.cancel()
    },
    { once: true },
  )
  // A page whose text cannot be read is still worth showing.
  await Promise.all([drawing.promise, layer.render().catch(() => {})])
  signal.throwIfAborted()
  host.replaceChildren(sheet)
}

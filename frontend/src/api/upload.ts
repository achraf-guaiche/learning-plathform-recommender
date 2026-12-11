import { ApiError, getCsrfToken } from './client'

/** Sends a file as the request body and reports progress, which fetch cannot do. */
export function uploadFile<T>(
  path: string,
  file: File,
  onProgress: (fraction: number) => void,
  signal: AbortSignal,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', `/api/v1${path}`)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.setRequestHeader('X-CSRF-Token', getCsrfToken())
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total)
    }
    xhr.onload = () => {
      let body: unknown = null
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        // An error page from a proxy: handled below with a generic message.
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T)
      else {
        const message =
          (body as { error?: { message?: string } } | null)?.error?.message ??
          (xhr.status === 413 ? 'This file is too large.' : 'The upload failed. Try again.')
        reject(new ApiError(xhr.status, message))
      }
    }
    xhr.onerror = () =>
      reject(new ApiError(0, 'The upload was interrupted. Check your connection and try again.'))
    xhr.onabort = () => reject(new ApiError(0, 'Upload cancelled.'))
    signal.addEventListener('abort', () => xhr.abort())
    xhr.send(file)
  })
}

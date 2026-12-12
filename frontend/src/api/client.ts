type ErrorBody = {
  error?: { message?: string; fields?: { field: string; message: string }[] }
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** Names of the refused fields, such as "email". */
    readonly fields: string[] = [],
  ) {
    super(message)
  }
}

let csrfToken = ''
let onSessionEnd = () => {}

export function setCsrfToken(token: string) {
  csrfToken = token
}

export function getCsrfToken() {
  return csrfToken
}

/** Called when the server says that nobody is logged in. */
export function setSessionEndHandler(handler: () => void) {
  onSessionEnd = handler
}

export async function toError(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => ({}))) as ErrorBody
  let message = body.error?.message ?? 'Something went wrong. Try again.'
  const retryAfter = Number(response.headers.get('retry-after'))
  if (response.status === 429 && retryAfter > 0) {
    const minutes = Math.ceil(retryAfter / 60)
    message = `Too many attempts. Try again in ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}.`
  }
  const fields = (body.error?.fields ?? []).map((f) => f.field.split('.')[1] ?? f.field)
  return new ApiError(response.status, message, fields)
}

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  /** `keepalive` lets the request finish after the page is closed. */
  { keepalive = false } = {},
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers: {
        ...(body !== undefined && { 'Content-Type': 'application/json' }),
        ...(method !== 'GET' && csrfToken && { 'X-CSRF-Token': csrfToken }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      keepalive,
      signal: AbortSignal.timeout(20_000),
    })
  } catch {
    throw new ApiError(0, 'The server cannot be reached. Check your connection and try again.')
  }
  if (!response.ok) {
    if (response.status === 401) onSessionEnd()
    throw await toError(response)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

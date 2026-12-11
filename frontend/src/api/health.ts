import type { components } from './schema'

export type Readiness = components['schemas']['Readiness']

export async function fetchReadiness(): Promise<Readiness> {
  const response = await fetch('/api/v1/health/ready', { signal: AbortSignal.timeout(10_000) })
  // 503 is an answer too: it says which service is down.
  const body: unknown = await response.json()
  if (typeof body !== 'object' || body === null || !('checks' in body)) {
    throw new Error(`Unexpected answer (${response.status})`)
  }
  return body as Readiness
}

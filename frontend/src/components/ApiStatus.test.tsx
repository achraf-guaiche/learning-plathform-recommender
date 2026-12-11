import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiStatus } from './ApiStatus'

const up = { database: true, redis: true, storage: true }

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status }))
}

function renderStatus(fetchMock: () => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(fetchMock))
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ApiStatus />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('shows a loading state first', () => {
  renderStatus(() => new Promise(() => {}))
  expect(screen.getByText('Checking the API…')).toBeTruthy()
})

test('shows that the API is connected', async () => {
  renderStatus(() => json({ status: 'ready', checks: up }))
  expect(await screen.findByText(/API connected$/)).toBeTruthy()
  expect(screen.getAllByText('Working')).toHaveLength(3)
})

test('names the service that is down', async () => {
  renderStatus(() => json({ status: 'unavailable', checks: { ...up, database: false } }, 503))
  expect(await screen.findByText(/a service is down/)).toBeTruthy()
  expect(screen.getByText('Down').parentElement?.textContent).toContain('Database')
})

test('shows an error, then recovers when checked again', async () => {
  let online = false
  renderStatus(() =>
    online ? json({ status: 'ready', checks: up }) : Promise.reject(new TypeError('offline')),
  )
  const button = await screen.findByRole('button', { name: 'Check again' })
  online = true
  fireEvent.click(button)
  expect(await screen.findByText(/API connected$/)).toBeTruthy()
})

test('treats an unexpected answer as an error', async () => {
  renderStatus(() => json({ error: 'proxy' }, 502))
  expect(await screen.findByRole('alert')).toBeTruthy()
})

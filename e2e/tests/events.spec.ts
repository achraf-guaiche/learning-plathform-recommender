import { expect, test, type Page } from '@playwright/test'
import { logIn, PASSWORDS, publishContent } from './helpers'

const TITLE = `Events ${Date.now()}`
let id = ''

test.beforeAll(async ({ browser }) => {
  ;[id] = (await publishContent(browser, [{ title: TITLE, type: 'video' }])) as [string]
})

type Item = { content_id: string; events: number }
async function recorded(page: Page) {
  const { items } = await (await page.request.get('/api/v1/me/history?page_size=50')).json()
  return (items as Item[]).find((item) => item.content_id === id)?.events ?? 0
}

test('events are recorded with consent, through a lost connection and a closed tab', async ({ page, context }) => {
  // An existing account: registrations are limited to 10 an hour for each address.
  await logIn(page, 'admin@example.com', PASSWORDS.admin)
  await page.getByRole('link', { name: 'Your data' }).click()
  const answer = page.waitForResponse((r) => r.url().endsWith('/consent') && r.ok())
  await page.getByRole('button', { name: 'Allow', exact: true }).click()
  await answer

  // The first sending is lost: the same events are sent again 10 seconds later.
  let lost = 0
  await page.route('**/events/batch', (route) => (lost++ === 0 ? route.abort() : route.continue()))
  const tab = await context.newPage()
  const stored = page.waitForResponse((r) => r.url().endsWith('/events/batch') && r.ok(), { timeout: 40_000 })
  await page.goto(`/contents/${id}`)
  await expect(page.locator('video')).toBeVisible()
  expect((await (await stored).json()).stored).toBe(1)
  expect(lost).toBe(2)
  expect(await recorded(page)).toBe(1)

  // Closed while playing: opened, play, watched.
  await tab.goto(`/contents/${id}`)
  await tab.locator('video').evaluate(async (video: HTMLVideoElement) => {
    video.muted = true
    await video.play()
  })
  await expect.poll(() => tab.locator('video').evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(1)
  await tab.close({ runBeforeUnload: true })
  await expect.poll(() => recorded(page)).toBe(4)

  // Withdrawing stops at once, even for a page that does not know yet.
  const { csrf_token: csrf } = await (await page.request.get('/api/v1/auth/me')).json()
  const headers = { 'X-CSRF-Token': csrf }
  await page.request.put('/api/v1/auth/me/consent', { headers, data: { allow: false } })
  const refused = page.waitForResponse((r) => r.url().endsWith('/events/batch'), { timeout: 40_000 })
  await page.getByRole('link', { name: '← Catalog' }).click()
  await page.getByLabel('Search by title').fill('never stored')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  expect((await refused).status()).toBe(403)
  expect((await (await page.request.get('/api/v1/me/history/searches')).json()).total).toBe(0)

  await page.request.delete(`/api/v1/me/history/${id}`, { headers })
  expect(await recorded(page)).toBe(0)
})

import { expect, test, type Page } from '@playwright/test'
import { logIn, PASSWORDS, publishContent } from './helpers'

const TITLE = `Events ${Date.now()}`
let id = ''
let pdf = ''

test.beforeAll(async ({ browser }) => {
  ;[id, pdf] = (await publishContent(browser, [
    { title: TITLE, type: 'video' },
    { title: `${TITLE} document`, type: 'pdf' },
  ])) as [string, string]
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

test('only what was really watched or read counts', async ({ page }) => {
  await logIn(page, 'admin@example.com', PASSWORDS.admin)
  await expect(page.getByRole('button', { name: 'Log out' })).toBeVisible()
  const { csrf_token: csrf } = await (await page.request.get('/api/v1/auth/me')).json()
  const headers = { 'X-CSRF-Token': csrf }
  await page.request.put('/api/v1/auth/me/consent', { headers, data: { allow: true } })

  const play = (from: number, rate: number) =>
    page.locator('video').evaluate(
      async (video: HTMLVideoElement, [to, speed]) => {
        video.muted = true
        video.currentTime = to as number
        video.playbackRate = speed as number
        await video.play()
        await new Promise((done) => video.addEventListener('ended', done, { once: true }))
      },
      [from, rate],
    )
  const activity = async (title: string) => {
    await page.goto('/your-data')
    const item = page.getByRole('listitem').filter({ has: page.getByRole('link', { name: title, exact: true }) })
    return (await item.getByRole('paragraph').last().textContent()) ?? ''
  }

  // Skipped to the end: finished for the learner, but hardly watched. The video lasts 20 seconds.
  await page.goto(`/contents/${id}`)
  await play(17, 1)
  const skipped = await activity(TITLE)
  expect(skipped).toMatch(/^Finished · Watched 1\d% · /)

  // The same part again adds nothing.
  await page.goto(`/contents/${id}`)
  await play(17, 1)
  expect((await activity(TITLE)).split(' · ')[1]).toBe(skipped.split(' · ')[1])

  await page.goto(`/contents/${id}`)
  await play(0, 2)
  expect(await activity(TITLE)).toMatch(/^Finished · Watched (9[5-9]|100)% · /)

  // The first page is read, the second one only passed over.
  await page.goto(`/contents/${pdf}`)
  const document = page.getByRole('region', { name: 'Document' })
  await expect(document.getByText('Page one', { exact: true })).toBeAttached()
  await page.waitForTimeout(5500)
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(document.getByText('Page two', { exact: true })).toBeAttached()
  await page.waitForTimeout(2000)
  expect(await activity(`${TITLE} document`)).toBe('Read 1 page · 2 recorded actions')

  await page.request.delete('/api/v1/me/history', { headers })
  await page.request.put('/api/v1/auth/me/consent', { headers, data: { allow: false } })
})

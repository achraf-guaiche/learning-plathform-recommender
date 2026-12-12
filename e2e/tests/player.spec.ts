import { expect, test, type Page } from '@playwright/test'
import { expectTitle, publishContent, register, uniqueEmail } from './helpers'

const TITLE = `Player ${Date.now()}`
let id = ''

test.beforeAll(async ({ browser }) => {
  ;[id] = (await publishContent(browser, [{ title: TITLE, type: 'video' }])) as [string]
})

async function newLearner(page: Page) {
  await register(page, uniqueEmail('player'), 'a long password')
  await page.getByRole('button', { name: 'Skip for now' }).click()
  await expectTitle(page, 'Welcome')
}

const position = (page: Page) =>
  page.locator('video').evaluate((video: HTMLVideoElement) => video.currentTime)

/** Plays from this second and waits until the picture really moves. */
async function playFrom(page: Page, seconds: number) {
  await page.locator('video').evaluate(async (video: HTMLVideoElement, to) => {
    video.muted = true
    await video.play()
    video.currentTime = to
  }, seconds)
  await expect.poll(() => position(page)).toBeGreaterThan(seconds)
}

test('a learner leaves a video, resumes it and finishes it', async ({ page }) => {
  await newLearner(page)
  await page.goto(`/contents/${id}`)
  await expectTitle(page, TITLE)
  await expect(page.getByRole('button', { name: /Resume/ })).toHaveCount(0)

  await playFrom(page, 14)
  await page.getByRole('link', { name: '← Catalog' }).click()
  await page.getByLabel('Search by title').fill(TITLE)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByText(/^Stopped at 0:1[45]/)).toBeVisible()

  // Closing the tab while watching is saved too.
  await page.getByRole('link', { name: TITLE }).click()
  await page.getByRole('button', { name: /^Resume at 0:1[45]$/ }).click()
  await expect.poll(() => position(page)).toBeGreaterThan(14)
  await playFrom(page, 8)
  await page.goto('about:blank')
  await page.goto(`/contents/${id}`)
  await page.getByRole('button', { name: /^Resume at 0:(08|09|10)$/ }).click()
  await expect.poll(() => position(page)).toBeGreaterThan(8)

  await page.locator('video').evaluate((video: HTMLVideoElement) => {
    video.currentTime = 19.5
  })
  await expect(page.getByText('Finished', { exact: true })).toBeVisible()
  await page.reload()
  await expectTitle(page, TITLE)
  await expect(page.getByText('Finished', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: /Resume/ })).toHaveCount(0)
})

test('the file is sent in parts, to the learner who asked, through a valid link', async ({ page, browser }) => {
  await newLearner(page)
  const { url } = await (await page.request.get(`/api/v1/contents/${id}/stream`)).json()
  const part = await page.request.get(url, { headers: { Range: 'bytes=50000-50099' } })
  expect(part.status()).toBe(206)
  expect((await part.body()).length).toBe(100)
  expect(part.headers()['content-range']).toMatch(/^bytes 50000-50099\/\d+$/)
  expect(part.headers()['x-content-type-options']).toBe('nosniff')

  expect((await page.request.get(url.replace(/.$/, 'x'))).status()).toBe(403)
  const stranger = await browser.newContext()
  expect((await stranger.request.get(url)).status()).toBe(401)
  await stranger.close()
})

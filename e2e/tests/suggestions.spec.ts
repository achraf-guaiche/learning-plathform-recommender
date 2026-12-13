import { expect, test } from '@playwright/test'
import { expectTitle, logIn, PASSWORDS, publishContent } from './helpers'

type Sent = { type: string; content_id: string; value?: unknown; recommendation_id?: string }

test('from a suggestion seen to what is watched, everything is linked', async ({ page, browser }) => {
  // Two that resemble each other, so that the item page always has something to suggest.
  const title = `Suggested ${Date.now()}`
  await publishContent(browser, [
    { title: `${title} A`, type: 'video', tag_ids: ['history', 'mathematics'], category_id: 'mathematics' },
    { title: `${title} B`, type: 'video', tag_ids: ['history', 'mathematics'], category_id: 'mathematics' },
  ])
  // The account made by the seed: registrations are limited.
  await logIn(page, 'learner@example.com', PASSWORDS.learner)
  await expect(page.getByRole('button', { name: 'Log out' })).toBeVisible()
  const { csrf_token: csrf } = await (await page.request.get('/api/v1/auth/me')).json()
  const headers = { 'X-CSRF-Token': csrf }
  await page.request.put('/api/v1/auth/me/interests', { headers, data: { interests: [] } })
  await page.request.put('/api/v1/auth/me/consent', { headers, data: { allow: true } })

  const sent: Sent[] = []
  const answers: { stored: number; refused: unknown[] }[] = []
  page.on('request', (r) => {
    if (r.url().endsWith('/events/batch')) sent.push(...r.postDataJSON().events)
  })
  page.on('response', async (r) => {
    if (r.url().endsWith('/events/batch')) answers.push(await r.json())
  })
  const list = page.waitForResponse((r) => r.url().endsWith('/recommendations') && r.ok())
  await page.goto('/')
  await expectTitle(page, 'Welcome')
  const { recommendation_id: id, items } = await (await list).json()
  expect(id).toBeTruthy()
  const suggestions = page.getByRole('region', { name: 'Recommended for you' })
  await expect(suggestions.getByRole('listitem').filter({ has: page.getByRole('article') })).toHaveCount(items.length)
  await expect.poll(() => sent.filter((e) => e.type === 'impression').length, { timeout: 15_000 }).toBeGreaterThan(0)

  // With the keyboard, as it is the only link of the card.
  const first = suggestions.getByRole('article').first()
  await expect(first).toContainText(items[0].reason)
  await first.getByRole('link').focus()
  await page.keyboard.press('Enter')
  await expectTitle(page, items[0].content.title)

  // From there to an item known to have similar ones.
  await page.getByRole('link', { name: 'Catalog', exact: true }).click()
  await page.getByLabel('Search by title').fill(`${title} A`)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await page.getByRole('link', { name: `${title} A` }).click()
  await expectTitle(page, `${title} A`)
  const similar = page.getByRole('region', { name: 'Similar content' })
  await similar.getByRole('link', { name: `${title} B` }).click()
  await expectTitle(page, `${title} B`)
  const opened = sent.length
  await expect.poll(() => sent.length, { timeout: 15_000 }).toBeGreaterThan(opened)

  const of = (type: string) => sent.filter((e) => e.type === type)
  const target = { content_id: items[0].content_id, recommendation_id: id }
  expect(of('impression')[0]).toMatchObject({ recommendation_id: id })
  expect(of('click')[0]).toMatchObject({ ...target, value: 1 })
  expect(of('open')[0]).toMatchObject(target)
  const [viaSearch, viaSimilar] = of('open').slice(1)
  expect(viaSearch?.recommendation_id).toBeUndefined()
  expect(viaSimilar?.recommendation_id).toBe(of('click')[1]?.recommendation_id)
  expect(viaSimilar?.recommendation_id).not.toBe(id)
  // Each suggestion counts once for each list.
  const keys = of('impression').map((e) => `${e.recommendation_id} ${e.content_id}`)
  expect(new Set(keys).size).toBe(keys.length)
  await expect.poll(() => answers.flatMap((a) => a.refused)).toEqual([])

  // The lists are saved data: shown, and deleted with the rest.
  const history = async () => (await page.request.get('/api/v1/me/history')).json()
  expect((await history()).suggestion_lists).toBeGreaterThan(1)
  await page.request.delete('/api/v1/me/history', { headers })
  expect(await history()).toMatchObject({ total: 0, suggestion_lists: 0 })

  // Opened, then left at once by a full page load: nothing is lost. Being shown is not counted.
  await page.goto('/')
  await suggestions.getByRole('article').first().getByRole('link').click()
  await expect(page.getByRole('heading', { name: 'Your feedback' })).toBeVisible()
  await page.goto('/catalog')
  await expect.poll(async () => (await history()).items.map((item: { events: number }) => item.events)).toEqual([2])
  await page.request.delete('/api/v1/me/history', { headers })
  await page.request.put('/api/v1/auth/me/consent', { headers, data: { allow: false } })
})

import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { expectTitle, publishContent, register, uniqueEmail } from './helpers'

const WORD = `zebra${Date.now()}`

test.beforeAll(async ({ browser }) => {
  await publishContent(browser, [
    { title: `Écoute ${WORD} en français`, type: 'pdf', language: 'fr', category_id: 'business', tag_ids: ['business'] },
    { title: `Intro ${WORD} video`, type: 'video', level: 'advanced', tag_ids: ['programming'] },
  ])
})

test('a learner searches, filters, opens an item and comes back', async ({ page }) => {
  await register(page, uniqueEmail('catalog'), 'a long password')
  await page.getByRole('button', { name: 'Skip for now' }).click()
  await expectTitle(page, 'Welcome')
  await page.getByRole('navigation').getByRole('link', { name: 'Catalog' }).click()
  await expectTitle(page, 'Catalog')

  // Without its accent, and in another case: still found.
  await page.getByLabel('Search by title').fill(`ECOUTE ${WORD}`)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: 'result' })).toHaveText(/^1 result for/)
  await expect(page.getByRole('link', { name: `Écoute ${WORD} en français` })).toBeVisible()

  await page.getByLabel('Search by title').fill(WORD)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: 'result' })).toHaveText(/^2 results for/)
  await page.getByText('Filters', { exact: true }).click()
  await page.getByLabel('Video', { exact: true }).check()
  await expect(page.getByRole('status').filter({ hasText: 'result' })).toHaveText(/^1 result for/)
  await expect(page).toHaveURL(/type=video/)

  // A reload keeps the search and the filter.
  await page.reload()
  await expect(page.getByLabel('Video', { exact: true })).toBeChecked()
  await expect(page.getByLabel('Search by title')).toHaveValue(WORD)

  await page.getByRole('link', { name: `Intro ${WORD} video` }).click()
  await expectTitle(page, `Intro ${WORD} video`)
  await expect(page.getByText('Advanced', { exact: true })).toBeVisible()
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(violations.map((v) => v.id)).toEqual([])

  await page.getByRole('link', { name: '← Catalog' }).click()
  await expect(page).toHaveURL(/type=video/)
  await expect(page.getByRole('status').filter({ hasText: 'result' })).toHaveText(/^1 result for/)

  await page.goto('/contents/00000000-0000-4000-8000-000000000000')
  await expectTitle(page, 'Content not found')
})

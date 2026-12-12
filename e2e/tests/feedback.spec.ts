import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { logIn, PASSWORDS, publishContent } from './helpers'

const TITLE = `Feedback ${Date.now()}`
let id = ''

test.beforeAll(async ({ browser }) => {
  ;[id] = (await publishContent(browser, [{ title: TITLE, type: 'pdf' }])) as [string]
})

test('feedback is given with the keyboard, kept, and private', async ({ page, browser }) => {
  // An existing account: registrations are limited to 10 an hour for each address.
  await logIn(page, 'developer@example.com', PASSWORDS.developer)
  await expect(page.getByRole('button', { name: 'Log out' })).toBeVisible()
  await page.goto(`/contents/${id}`)
  const saved = () => page.waitForResponse((r) => r.url().endsWith('/feedback') && r.ok())
  const toggle = (name: string) => page.getByRole('button', { name, exact: true })

  // A quick choice with the arrow keys: the last one wins.
  const rating = (value: number) => page.getByRole('radio', { name: `${value} out of 5` })
  await rating(1).focus()
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
  await expect(rating(4)).toBeChecked()
  for (const name of ['Favorite', 'Like', 'Dislike']) {
    const response = saved()
    await toggle(name).focus()
    await page.keyboard.press('Enter')
    await response
  }
  await expect(toggle('Dislike')).toHaveAttribute('aria-pressed', 'true')
  await expect(toggle('Like')).toHaveAttribute('aria-pressed', 'false')
  const { violations } = await new AxeBuilder({ page }).include('.feedback').analyze()
  expect(violations.map((v) => v.id)).toEqual([])

  await page.reload()
  await expect(rating(4)).toBeChecked()
  await expect(toggle('Favorite')).toHaveAttribute('aria-pressed', 'true')
  await expect(toggle('Dislike')).toHaveAttribute('aria-pressed', 'true')

  await page.goto(`/catalog?q=${encodeURIComponent(TITLE)}`)
  await expect(page.getByRole('article').getByText('Favorite', { exact: true })).toBeVisible()

  const other = await browser.newPage()
  await logIn(other, 'admin@example.com', PASSWORDS.admin)
  await expect(other.getByRole('button', { name: 'Log out' })).toBeVisible()
  await other.goto(`/contents/${id}`)
  await expect(other.getByText('Not rated')).toBeVisible()
  await expect(other.getByRole('button', { pressed: true })).toHaveCount(0)
  await other.close()
})

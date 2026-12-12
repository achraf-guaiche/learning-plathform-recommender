import { expect, test } from '@playwright/test'
import { expectTitle, fillLogin, publishContent, register, skipOnboarding, uniqueEmail } from './helpers'

const PASSWORD = 'a long password'
const TITLE = `Privacy ${Date.now()}`
let id = ''

test.beforeAll(async ({ browser }) => {
  ;[id] = (await publishContent(browser, [{ title: TITLE, type: 'pdf' }])) as [string]
})

test('a learner refuses tracking, deletes their history, then their account', async ({ page, browser }) => {
  const email = uniqueEmail('privacy')
  await register(page, email, PASSWORD)
  await skipOnboarding(page)
  await expect(page.getByText('You have not chosen any topic yet.')).toBeVisible()

  // Refusing limits nothing.
  await page.goto(`/contents/${id}`)
  const favorite = page.getByRole('button', { name: 'Favorite', exact: true })
  const saved = page.waitForResponse((r) => r.url().endsWith('/feedback') && r.ok())
  await favorite.click()
  await saved

  await page.getByRole('navigation').getByRole('link', { name: 'Your data' }).click()
  await expectTitle(page, 'Your data')
  await expect(page.getByText('Not allowed')).toBeVisible()
  await expect(page.getByRole('link', { name: TITLE })).toBeVisible()
  await page.getByRole('button', { name: `Delete ${TITLE} from your history` }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(page.getByText('Nothing is saved.')).toBeVisible()
  await page.goto(`/contents/${id}`)
  await expect(favorite).toHaveAttribute('aria-pressed', 'false')

  const other = await browser.newPage()
  await other.goto('/login')
  await fillLogin(other, email, PASSWORD)
  await other.getByRole('button', { name: 'Log in' }).click()
  await expectTitle(other, 'Welcome') // not asked again

  await page.goto('/your-data')
  await page.getByRole('button', { name: 'Delete my account' }).click()
  await page.getByLabel('Your password').fill('not my password')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Wrong password.')).toBeVisible()
  await page.getByLabel('Your password').fill(PASSWORD)
  await page.keyboard.press('Enter')
  await expectTitle(page, 'Log in')
  await expect(page.getByText(/Your account and everything saved with it are deleted/)).toBeVisible()

  await other.reload()
  await expectTitle(other, 'Log in')
  await fillLogin(other, email, PASSWORD)
  await other.getByRole('button', { name: 'Log in' }).click()
  await expect(other.getByRole('alert')).toContainText('Wrong email or password')
})

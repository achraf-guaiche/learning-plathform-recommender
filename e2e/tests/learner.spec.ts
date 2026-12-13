import { expect, test } from '@playwright/test'
import { expectTitle, fillLogin, linkSentTo, logIn, register, skipOnboarding, uniqueEmail } from './helpers'

const FIRST = 'first long password'
const SECOND = 'second long password'

test('a new learner registers and chooses topics, with the keyboard only', async ({ page }) => {
  await page.goto('/')
  await expectTitle(page, 'Log in')

  await page.getByRole('link', { name: 'Create an account' }).focus()
  await page.keyboard.press('Enter')
  await expectTitle(page, 'Create an account')
  // After a navigation, the next Tab goes to the page's first field.
  await page.keyboard.press('Tab')
  await page.keyboard.type(uniqueEmail('keyboard'))
  await page.keyboard.press('Tab')
  await page.keyboard.type(FIRST)
  await page.keyboard.press('Enter')
  await expectTitle(page, 'What would you like to learn?')

  await page.goto('/system')
  await expectTitle(page, 'What would you like to learn?')

  await page.getByLabel('Data science').focus()
  await page.keyboard.press('Space')
  await page.getByRole('button', { name: 'Save topics' }).focus()
  await page.keyboard.press('Enter')
  await expectTitle(page, 'May we use your activity?')
  await page.goto('/catalog')
  await expectTitle(page, 'May we use your activity?')
  await page.getByRole('button', { name: 'Allow', exact: true }).focus()
  await page.keyboard.press('Enter')
  await expectTitle(page, 'Welcome')
  await expect(page.getByText('Data science')).toBeVisible()

  await page.reload()
  await expectTitle(page, 'Welcome')
  await expect(page).toHaveTitle(/^Welcome/)
  await expect(page.getByRole('navigation').getByRole('link')).toHaveText(['Home', 'Catalog', 'Your topics', 'Your data'])
})

test('errors appear next to their field and typed text is kept', async ({ page }) => {
  await page.goto('/register')
  await fillLogin(page, 'ada', 'short')
  await page.getByRole('button', { name: 'Create account' }).click()
  const email = page.getByLabel('Email', { exact: true })
  await expect(email).toHaveAttribute('aria-invalid', 'true')
  await expect(email).toBeFocused()
  await expect(email).toHaveValue('ada')
  await expect(page.getByText('Use 12 to 128 characters.')).toBeVisible()
})

test('a password reset works from the email link to a new login', async ({ page, browser }) => {
  const email = uniqueEmail('reset')
  await register(page, email, FIRST)
  await skipOnboarding(page)
  await page.getByRole('button', { name: 'Log out' }).click()
  await expectTitle(page, 'Log in')

  await page.getByRole('link', { name: 'Forgot your password?' }).click()
  // The login page stays for a moment, and also has an "Email" field (BUG-005).
  await expectTitle(page, 'Reset your password')
  await page.getByLabel('Email').fill(email)
  await page.getByRole('button', { name: 'Send reset link' }).click()
  await expect(page.getByText(/on its way/)).toBeVisible()

  const link = await linkSentTo(email)
  await page.goto(link)
  await expectTitle(page, 'Choose a new password')
  expect(page.url()).not.toContain('token')
  await page.getByLabel('New password').fill(SECOND)
  await page.getByRole('button', { name: 'Change password' }).click()
  await expectTitle(page, 'Log in')
  await expect(page.getByText(/password has been changed/)).toBeVisible()

  await fillLogin(page, email, FIRST)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('alert')).toContainText('Wrong email or password')

  await logIn(page, email, SECOND)
  await expectTitle(page, 'Welcome')

  const other = await browser.newPage()
  await other.goto(link)
  await other.getByLabel('New password').fill(FIRST)
  await other.getByRole('button', { name: 'Change password' }).click()
  await expect(other.getByRole('link', { name: 'Ask for a new link' })).toBeVisible()
})

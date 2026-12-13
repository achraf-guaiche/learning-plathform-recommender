import { expect, test } from '@playwright/test'
import { expectTitle, logIn, PASSWORDS, register, skipOnboarding, uniqueEmail } from './helpers'

const STAFF = [
  { role: 'admin', nav: ['Home', 'Catalog', 'System status', 'Contents', 'Users', 'Activity log', 'Your data'], activity: 'Activity log' },
  { role: 'developer', nav: ['Home', 'Catalog', 'System status', 'Your data'], activity: 'No access' },
] as const

for (const { role, nav, activity } of STAFF) {
  test(`${role} sees only their own pages`, async ({ page }) => {
    await logIn(page, `${role}@example.com`, PASSWORDS[role])
    await expectTitle(page, 'Welcome')
    await expect(page.getByRole('navigation').getByRole('link')).toHaveText([...nav])

    await page.goto('/system')
    await expect(page.getByText('API connected')).toBeVisible()
    await page.goto('/activity')
    await expectTitle(page, activity)

    await page.getByRole('button', { name: 'Log out' }).click()
    await expectTitle(page, 'Log in')
    await page.goto('/')
    await expectTitle(page, 'Log in')
  })
}

test('a learner cannot open staff pages, until an admin changes their role', async ({ page, browser }) => {
  const email = uniqueEmail('learner')
  await register(page, email, 'a long password')
  await skipOnboarding(page)
  for (const path of ['/system', '/activity', '/admin/users']) {
    await page.goto(path)
    await expectTitle(page, 'No access')
  }

  const admin = await (await browser.newContext()).newPage()
  const addresses: string[] = []
  admin.on('request', (request) => addresses.push(request.url()))
  await logIn(admin, 'admin@example.com', PASSWORDS.admin)
  await expectTitle(admin, 'Welcome')
  await admin.getByRole('link', { name: 'Users', exact: true }).click()
  await expectTitle(admin, 'Users')
  await admin.getByLabel('Email', { exact: true }).fill(email.toUpperCase())
  await admin.keyboard.press('Enter')
  await expect(admin.getByRole('list', { name: 'Users' }).getByRole('listitem')).toHaveCount(1)
  await admin.getByLabel(`Role of ${email}`).selectOption('developer')
  await admin.getByRole('button', { name: 'Make developer' }).click()
  await expect(admin.getByText('Role changed.')).toBeVisible()
  expect(addresses.filter((url) => decodeURIComponent(url).toLowerCase().includes(email))).toEqual([])

  // Without logging in again.
  await page.goto('/system')
  await expectTitle(page, 'System status')
  await page.goto('/admin/users')
  await expectTitle(page, 'No access')

  await admin.getByRole('link', { name: 'Activity log' }).click()
  await expect(admin.getByRole('row', { name: /learner → developer/ }).first()).toBeVisible()
  await admin.context().close()
})

import { expect, test } from '@playwright/test'
import { expectTitle, logIn, PASSWORDS, register, skipOnboarding, uniqueEmail } from './helpers'

const STAFF = [
  { role: 'admin', nav: ['Home', 'Catalog', 'System status', 'Contents', 'Activity log', 'Your data'], activity: 'Activity log' },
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

test('a learner cannot open staff pages', async ({ page }) => {
  await register(page, uniqueEmail('learner'), 'a long password')
  await skipOnboarding(page)
  for (const path of ['/system', '/activity']) {
    await page.goto(path)
    await expectTitle(page, 'No access')
  }
})

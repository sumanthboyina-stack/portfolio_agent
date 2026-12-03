import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('member edits the profile, adds nothing admin-only is visible', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/profile');
  await expect(page.getByRole('heading', { name: 'Profile', exact: true })).toBeVisible();
  await expect(page.getByText('Pre-clearance')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Investor profile' })).toBeVisible();
  await page.locator('summary', { hasText: 'Goals' }).click();
  await expect(page.getByText('Down payment')).toBeVisible(); // seeded goal

  const name = page.getByLabel('Display name');
  await name.fill('Alice E2E');
  await page.getByRole('button', { name: 'Save profile' }).click();
  await expect(page.getByText('Profile saved.')).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Display name')).toHaveValue('Alice E2E');

  await page.locator('summary', { hasText: 'Notifications' }).click();
  await expect(page.getByText('Where to reach me')).toBeVisible();

  // admin-only sections are absent for a member (and the API refuses them anyway)
  await expect(page.getByText('Access Requests')).toHaveCount(0);
  await expect(page.getByRole('table', { name: 'Users' })).toHaveCount(0);
  const r = await page.request.get('/api/v1/admin/users');
  expect(r.status()).toBe(403);
});

test('admin sees the Users and Access Requests sections', async ({ page }) => {
  await signIn(page, 'admin', '/login');
  await page.goto('/profile');
  await expect(page.getByRole('heading', { name: 'Profile', exact: true })).toBeVisible();
  await expect(page.getByText('Access Requests')).toBeVisible();
  await expect(page.getByRole('table', { name: 'Users' })).toBeVisible();
  await expect(page.getByRole('table', { name: 'Users' }).getByText('admin@example.test')).toBeVisible();
});

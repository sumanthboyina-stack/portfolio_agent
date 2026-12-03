import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('a member is bounced from the Database page and the API refuses them', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/database');
  await expect(page).toHaveURL(/\/$/);
  expect((await page.request.get('/api/v1/admin/database/queries')).status()).toBe(403);
});

test('admin browses the named queries; there is no SQL box and holdings are a count only', async ({ page }) => {
  await signIn(page, 'admin', '/login');
  await page.goto('/database');
  await expect(page.getByRole('heading', { name: 'Database', exact: true })).toBeVisible();
  await expect(page.getByText(/\d+ dates with data/)).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Fundamentals (2)' })).toBeVisible();
  const table = page.getByRole('table');
  await expect(table.getByRole('columnheader', { name: 'Rev Gth %' })).toBeVisible();
  await expect(table.getByText('MSFT')).toBeVisible();
  await page.getByLabel('Filter rows').fill('aapl');
  await expect(table.getByText('MSFT')).toHaveCount(0);
  await expect(page.getByText(/sql/i)).toHaveCount(0);

  await page.getByRole('tab', { name: 'Events' }).click();
  await expect(page.getByText('Total Events')).toBeVisible();
  await page.getByRole('tab', { name: /^Holdings/ }).click();
  await expect(page.getByText(/shows only their count/)).toBeVisible();
  await page.getByRole('button', { name: 'All time' }).click();
  await expect(page.getByRole('tab', { name: /^Fundamentals/ })).toBeVisible();
});

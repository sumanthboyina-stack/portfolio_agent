import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('member manages their own restricted list and does not see Pipeline Skip', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/restricted');
  await expect(page.getByRole('heading', { name: 'Restricted List Manager' })).toBeVisible();
  await expect(page.getByText('TSLA')).toBeVisible(); // seeded for dev-alice
  await expect(page.getByText('Pipeline Skip')).toHaveCount(0); // admin-only shared config

  await page.getByLabel('Ticker', { exact: true }).fill('zzz');
  await page.getByLabel('Reason', { exact: true }).fill('e2e check');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByText('Added ZZZ to your restricted list.')).toBeVisible();
  await expect(page.getByText('e2e check')).toBeVisible();

  await page.getByRole('button', { name: 'Remove ZZZ' }).click(); // explicit confirm before anything is deleted
  await expect(page.getByText('e2e check')).toBeVisible();
  await page.getByRole('button', { name: 'Yes, remove' }).click();
  await expect(page.getByText('Removed ZZZ from your restricted list.')).toBeVisible();
  await expect(page.getByText('e2e check')).toHaveCount(0);
});

test('admin also sees and edits the Pipeline Skip list', async ({ page }) => {
  await signIn(page, 'admin', '/login');
  await page.goto('/restricted');
  await expect(page.getByRole('heading', { name: 'Pipeline Skip' })).toBeVisible();
  await expect(page.getByText('IVV')).toBeVisible();
  await page.getByLabel('Skip ticker').fill('qqq');
  await page.getByLabel('all', { exact: true }).check();
  await page.getByRole('button', { name: 'Add', exact: true }).nth(1).click();
  await expect(page.getByText('Added QQQ to pipeline skip list.')).toBeVisible();
});

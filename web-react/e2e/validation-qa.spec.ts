import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('a member is bounced from Validation QA and the API refuses them', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/validation-qa');
  await expect(page).toHaveURL(/\/$/);
  expect((await page.request.get('/api/v1/admin/validation-qa/meta')).status()).toBe(403);
});

test('admin opens each ported tab and changes a filter', async ({ page }) => {
  await signIn(page, 'admin', '/login');
  await page.goto('/validation-qa');
  await expect(page.getByRole('heading', { name: 'Validation QA', exact: true })).toBeVisible();
  await expect(page.getByText(/System version:/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Brier Score — Rolling Average' })).toBeVisible();
  for (const tab of ['Confidence Calibration', 'Post-mortems', 'Versions', 'Outcomes', 'Roles', 'Instrument types']) {
    await page.getByRole('tab', { name: tab }).click();
    await expect(page.getByRole('tabpanel')).toBeVisible();
    await expect(page.getByRole('alert')).toHaveCount(0); // no error state
  }
  await page.getByLabel('Lookback period').selectOption('365');
  await expect(page.getByLabel('Lookback period')).toHaveValue('365');
  await expect(page.getByText(/Not yet on this page/)).toBeVisible();
});

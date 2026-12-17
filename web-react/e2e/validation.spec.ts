import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('Validation: group evidence, checks grid, history, Plans & Simulation', async ({ page }) => {
  await signIn(page, 'member');
  await page.goto('/validation');
  await expect(page.getByRole('heading', { name: /APEX Prediction Validation/ })).toBeVisible();
  await expect(page.getByText('Do BUY picks win?')).toBeVisible({ timeout: 45_000 }); // scoring may try to fetch prices first
  await expect(page.getByText(/\d+ forecast dates? scored/).first()).toBeVisible();
  await expect(page.getByText(/5-Day · Portfolio/)).toBeVisible();
  await expect(page.getByText('Average return vs SPY, by rating')).toBeVisible();

  await page.getByText('Prediction history').click();
  await expect(page.getByRole('cell', { name: 'NVDA' }).first()).toBeVisible();
  await expect(page.getByText(/evaluated predictions shown/)).toBeVisible();
  await page.getByLabel('Wrong calls only').check();
  await expect(page.getByText(/evaluated predictions shown/)).toBeVisible();

  await page.getByRole('tab', { name: 'Plans & Simulation' }).click();
  await expect(page.getByText(/No plans have played out yet/)).toBeVisible();
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test('Validation: a member with no book sees no results from another member', async ({ page }) => {
  await signIn(page, 'admin');
  await page.goto('/validation');
  await expect(page.getByRole('heading', { name: /APEX Prediction Validation/ })).toBeVisible();
  await expect(page.getByText('Do BUY picks win?').or(page.getByText(/No scored predictions yet/))).toBeVisible({
    timeout: 45_000,
  });
  await expect(page.getByText('NVDA')).toHaveCount(0);
});

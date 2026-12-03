import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('Predictions: strip, action items, grouped cards, filters, drill-down', async ({ page }) => {
  await signIn(page, 'member');
  await page.goto('/predictions');
  await expect(page.getByRole('heading', { name: 'Predictions' })).toBeVisible();
  await expect(page.getByLabel('System status')).toContainText('Predictions available for');
  await expect(page.getByText('▲ STRONG BUY (2)')).toBeVisible(); // KO at two horizons, both high-conviction
  await expect(page.getByText('STRONG BUY (1)', { exact: true })).toBeVisible(); // accordion counts tickers
  await expect(page.getByText('SELL (1)', { exact: true })).toBeVisible(); // NVDA
  await expect(page.getByText('held', { exact: false }).first()).toBeVisible();

  await page.getByLabel('Horizon').selectOption('21d');
  await expect(page.getByText('1 rows', { exact: false }).or(page.getByText(/\d+ rows/))).toBeVisible();
  await page.getByLabel('Horizon').selectOption('All');

  await page.getByRole('button', { name: 'View details for KO' }).first().click();
  const drill = page.getByLabel('Drill-down for KO');
  await expect(drill.getByText('Seeded reasoning for the e2e flow.')).toBeVisible();
  await expect(drill.getByText('Strong margins').first()).toBeVisible();
  await expect(drill.getByText('Key debate:')).toBeVisible();
  await drill.getByRole('button', { name: /Close/ }).click();
  await expect(page.getByLabel('Drill-down for KO')).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test('Predictions: another member sees none of the first member’s names', async ({ page }) => {
  await signIn(page, 'admin');
  await page.goto('/predictions');
  await expect(page.getByText('No predictions to display for the selected filters.')).toBeVisible();
  await expect(page.getByText('NVDA')).toHaveCount(0);
  await expect(page.getByText('KO', { exact: true })).toHaveCount(0);
});

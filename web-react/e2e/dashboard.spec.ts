import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('Today: command strip, What Fired, attention queue, side panels, links', async ({ page }) => {
  await signIn(page, 'member');
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
  await expect(page.getByText('Imported securities value')).toBeVisible();
  await expect(page.getByLabel('Command strip').getByText('Review Queue')).toBeVisible();

  await expect(page.getByText('What Fired')).toBeVisible();
  await expect(page.getByText('NVDA guidance cut reported', { exact: false }).first()).toBeVisible();

  await expect(page.getByText("Today's Attention Queue")).toBeVisible();
  await expect(page.getByText(/CRITICAL \(\d+\)/)).toBeVisible();
  await expect(page.getByText(/Concentration .*% of portfolio/).first()).toBeVisible();
  await expect(page.locator('.qhead').first()).toContainText('YOUR PORTFOLIO');

  const side = page.getByLabel('Health, Opportunities and Macro');
  await expect(side.getByText('System Health')).toBeVisible();
  await expect(side.getByText('58.00%')).toBeVisible(); // seeded 5d accuracy
  await expect(side.getByText('Data Freshness')).toBeVisible();
  await expect(side.getByText(/Macro Context/)).toBeVisible();

  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);

  await side.getByRole('link', { name: /Full validation report/ }).click();
  await expect(page).toHaveURL(/\/validation$/);
});

test('Today: another member never sees the first member’s book', async ({ page }) => {
  await signIn(page, 'admin');
  await page.goto('/');
  await expect(page.getByText('Imported securities value')).toBeVisible();
  // the admin holds one name of their own: the member's $25,050 book, concentration alert and positions are not shown
  await expect(page.getByText('$25,050.00')).toHaveCount(0);
  await expect(page.getByText(/Concentration 79\.84%/)).toHaveCount(0);
  await expect(page.getByText(/Concentration 100\.00% of portfolio/)).toBeVisible(); // the admin's own single name
  await expect(page.getByLabel('Command strip')).toContainText('1 of 1 positions valued');
});

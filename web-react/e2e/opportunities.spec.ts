import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('opportunity engine: ranked pick, screener feed, add to watchlist', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/opportunities');
  await expect(page.getByRole('heading', { name: 'Opportunity Engine' })).toBeVisible();
  await expect(page.getByText(/\d+ ranked/)).toBeVisible();
  await expect(page.getByText('#1')).toBeVisible();
  await expect(page.getByText('NVDA', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('BUY', { exact: true }).first()).toBeVisible();

  // raw screener feed (seeded SMCI is broad-tier), excluding anything already ranked above or on the watchlist
  await expect(page.getByRole('heading', { name: 'Also Flagged Today — Not Yet Analyzed' })).toBeVisible();
  await expect(page.getByText('SMCI', { exact: true })).toBeVisible();
  await page.getByLabel('Tier').selectOption('Extended');
  await expect(page.getByText('SMCI', { exact: true })).toHaveCount(0);
  await page.getByLabel('Tier').selectOption('Broad');
  await expect(page.getByText('SMCI', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Add NVDA to watchlist' }).click();
  await expect(page.getByText('Added NVDA to watchlist.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'On list' }).first()).toBeDisabled();
});

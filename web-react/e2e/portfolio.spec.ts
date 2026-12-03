import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

// Data comes from scripts/dev_seed/seed_portfolio.py: member alice has "Seed Brokerage" (AAPL 10, MSFT 5) and "Seed Roth IRA" (VTI 20).

test('reading holdings: summary, table, allocation and account scope', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/portfolio');
  await expect(page.getByRole('heading', { level: 1, name: 'Portfolio' })).toBeVisible();
  await expect(page.getByText('Imported securities value')).toBeVisible();
  const table = page.getByRole('table').first();
  await expect(table).toContainText('AAPL');
  await expect(table).toContainText('MSFT');
  await expect(table).toContainText('VTI');
  await expect(page.locator('body')).not.toContainText('X12345678'); // account numbers are only ever shown masked
  await expect(page.locator('body')).toContainText('···5678');

  await page.getByLabel('Portfolio scope').selectOption({ label: 'Fidelity · Seed Roth IRA (···0000)' });
  await expect(table).toContainText('VTI');
  await expect(table).not.toContainText('AAPL');

  await page.getByRole('tab', { name: 'Overview' }).click();
  await expect(page.getByText('Tracked assets')).toBeVisible();
  await expect(page.getByText('Seed retirement goal')).toBeVisible();
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test('add a position to a new manual account', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/portfolio');
  await page.getByRole('button', { name: 'Add a position' }).click();
  const dlg = page.getByRole('dialog');
  await dlg.getByLabel('Account', { exact: true }).selectOption({ label: '＋ Create new account…' });
  await dlg.getByLabel('New account name').fill('E2E Manual');
  await dlg.getByLabel('Ticker').fill('KO');
  await dlg.getByLabel('Shares').fill('4');
  await dlg.getByLabel('Avg cost / share ($)').fill('60');
  await dlg.getByRole('button', { name: 'Add position' }).click();
  await expect(page.getByText(/Added KO to E2E Manual/)).toBeVisible();
  await expect(page.getByRole('table').first()).toContainText('KO');

  await page.getByRole('tab', { name: 'Accounts & Imports' }).click();
  await expect(page.getByLabel('Account E2E Manual')).toBeVisible();
});

test('CSV import: preview then confirm', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/portfolio');
  await page.getByRole('button', { name: 'Update holdings' }).click();
  const dlg = page.getByRole('dialog');
  const csv =
    'Account Number,Account Name,Symbol,Description,Quantity,Last Price,Current Value,Cost Basis Total,Average Cost Basis\n' +
    'Z99990001,Import Test,PEP,PEPSICO INC,3,$150.00,$450.00,$300.00,$100.00\n';
  await dlg
    .getByLabel(/Holdings export/)
    .setInputFiles({ name: 'positions.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await dlg.getByRole('button', { name: 'Preview import' }).click();
  await expect(dlg.getByText(/to add/)).toBeVisible();
  await expect(dlg.getByText('Import Test')).toBeVisible();
  await dlg.getByRole('button', { name: 'Confirm & import' }).click();
  await expect(page.getByText(/Fidelity/).first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('table').first()).toContainText('PEP');
});

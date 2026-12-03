import { expect, test } from '@playwright/test';

const IDP = `http://127.0.0.1:${process.env['IDP_PORT'] ?? '9100'}`;

async function signInAs(email: string) {
  const r = await fetch(`${IDP}/_as`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  expect(r.ok).toBe(true);
}

test('login -> dashboard placeholder -> logout', async ({ page }) => {
  await signInAs('alice@example.test');
  await page.goto('/portfolio'); // signed out: bounced to /login with the target remembered
  await expect(page).toHaveURL(/\/login\?next=%2Fportfolio/);
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Portfolio intelligence');

  await page.getByRole('link', { name: 'Sign in' }).click(); // API -> stub IdP -> API callback -> back to the SPA
  await expect(page).toHaveURL(/\/portfolio$/);
  await expect(page.getByRole('heading', { name: 'Portfolio' })).toBeVisible();

  await page.getByRole('link', { name: 'Today' }).click();
  await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
  await expect(page.getByText('Welcome, Alice Anders')).toBeVisible();

  // nothing sensitive in browser storage; the session cookie is HttpOnly (invisible to script)
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect(await page.evaluate(() => document.cookie)).not.toContain('apex_session');

  await page.getByRole('button', { name: 'Account menu' }).click();
  await expect(page.getByRole('menuitem', { name: /Database/ })).toHaveCount(0); // member: no admin links
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.goto('/'); // the session is really gone
  await expect(page).toHaveURL(/\/login/);
});

test('an admin sees the admin links', async ({ page }) => {
  await signInAs('admin@example.test');
  await page.goto('/login');
  await page.getByRole('link', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
  await page.getByRole('button', { name: 'Account menu' }).click();
  await expect(page.getByRole('menuitem', { name: /Database/ })).toBeVisible();
  await page.getByRole('menuitem', { name: /Database/ }).click();
  await expect(page.getByRole('heading', { name: 'Database' })).toBeVisible();
});

test('an uninvited user gets the one fixed message', async ({ page }) => {
  await signInAs('stranger@example.test');
  await page.goto('/login');
  await page.getByRole('link', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/error=not_invited/);
  await expect(page.getByRole('alert')).toContainText("Your account isn't invited. Ask the admin.");
});

test('the Register dialog posts through the real API (CSRF included)', async ({ page }) => {
  await page.goto('/login');
  await page.getByRole('button', { name: 'First time user? Register' }).click();
  await page.getByLabel('Name').fill('Pat Quinn');
  await page.getByLabel('Email').fill('pat@example.test');
  await page.getByRole('button', { name: 'Request access' }).click();
  await expect(page.getByText(/Request sent/)).toBeVisible();
});

import { expect, type Page } from '@playwright/test';

const IDP = `http://127.0.0.1:${process.env['IDP_PORT'] ?? '9100'}`;

/** Sign in through the real API + stub IdP. `who`: member = alice@example.test, admin = admin@example.test. */
export async function signIn(page: Page, who: 'member' | 'admin' = 'member', startAt = '/login'): Promise<void> {
  const email = who === 'admin' ? 'admin@example.test' : 'alice@example.test';
  const r = await fetch(`${IDP}/_as`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  expect(r.ok).toBe(true);
  await page.goto(startAt);
  await page.getByRole('link', { name: 'Sign in' }).click();
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible();
}

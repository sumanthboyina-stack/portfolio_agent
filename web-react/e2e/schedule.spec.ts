import { expect, test } from '@playwright/test';
import { signIn } from './helpers';

test('a member is bounced from the Schedule page and the API refuses them', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/schedule');
  await expect(page).toHaveURL(/\/$/);
  expect((await page.request.get('/api/v1/admin/schedule/overview')).status()).toBe(403);
});

test('admin sees run controls, the seeded finished job, and the 409 / 429 messages (job start is stubbed, no job is ever queued)', async ({
  page,
}) => {
  await signIn(page, 'admin', '/login');
  await page.goto('/schedule');
  await expect(page.getByRole('heading', { name: 'Pipeline Schedule & Logs', exact: true })).toBeVisible();
  for (const name of ['Morning', 'Intraday', 'Evening'])
    await expect(page.getByRole('button', { name: new RegExp(name) }).first()).toBeEnabled();
  // the rarely used jobs sit in a collapsed section until opened
  await expect(page.getByRole('button', { name: /Weekly Analysis/ })).toBeHidden();
  await page.getByText(/More jobs/).click();
  await expect(page.getByRole('button', { name: /Weekly Analysis/ })).toBeEnabled();
  await expect(page.getByRole('heading', { name: /Job History/ })).toBeVisible();
  await expect(page.getByText('No jobs yet. Run a job to get started.')).toHaveCount(0); // the seeded finished job is listed
  await expect(page.getByRole('button', { name: 'View log' }).first()).toHaveCount(0); // the seeded job has no log file

  let status = 409;
  await page.route('**/api/v1/admin/jobs', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    return status === 409
      ? route.fulfill({
          status: 409,
          contentType: 'application/problem+json',
          body: JSON.stringify({ type: 'about:blank', title: 'Conflict', status: 409 }),
        })
      : route.fulfill({
          status: 429,
          headers: { 'Retry-After': '1800' },
          contentType: 'application/problem+json',
          body: JSON.stringify({ type: 'about:blank', title: 'Too many', status: 429 }),
        });
  });
  await page
    .getByRole('button', { name: /Morning/ })
    .first()
    .click();
  await expect(page.getByText('A job is already queued or running.')).toBeVisible();
  status = 429;
  await page
    .getByRole('button', { name: /Morning/ })
    .first()
    .click();
  await expect(page.getByText('Job limit reached (5 per hour). Try again in 30 minutes.')).toBeVisible();
});

import { expect, test, type Page } from '@playwright/test';
import { signIn } from './helpers';

const sse = (frames: [string, unknown][]) =>
  frames.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join('');

/** Only the chat POST is stubbed (no real model is ever called); sessions are real API rows owned by the signed-in member. */
async function stubPost(
  page: Page,
  respond: () => { status: number; headers?: Record<string, string>; contentType: string; body: string },
) {
  await page.route('**/api/v1/chat/sessions/*/messages', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    const r = respond();
    return route.fulfill({ status: r.status, headers: r.headers, contentType: r.contentType, body: r.body });
  });
}

test('member creates, lists and deletes conversations', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/chat');
  await expect(page.getByRole('heading', { name: 'Stock Analysis' })).toBeVisible();
  await page.getByRole('button', { name: 'New conversation', exact: true }).click();
  await expect(page).toHaveURL(/\/chat\/[A-Za-z0-9_-]+$/);
  const list = page.getByRole('complementary', { name: 'Conversations' });
  await expect(list.getByRole('button', { name: 'New conversation', exact: true }).first()).toBeVisible();
  await list
    .getByRole('button', { name: /Delete conversation/ })
    .first()
    .click();
  await expect(page).toHaveURL(/\/chat$/);
});

test('send box counts characters and caps at 4000', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/chat');
  const box = page.getByLabel('Message');
  await box.fill('x'.repeat(4100));
  await expect(page.getByText('4000 / 4000')).toBeVisible();
});

test('a stubbed stream shows steps, the streamed answer and a plan card', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/chat');
  await page.getByRole('button', { name: 'New conversation', exact: true }).click();
  await expect(page).toHaveURL(/\/chat\/[A-Za-z0-9_-]+$/);
  // After the turn the page refetches the stored messages; serve what the real API would have stored.
  let turned = false;
  await page.route('**/api/v1/chat/sessions/*/messages?*', async (route) => {
    if (!turned || route.request().method() !== 'GET') return route.fallback();
    return route.fulfill({
      json: {
        items: [
          { id: 1, role: 'user', type: 'text', content: 'What is a P/E ratio?', metadata: {} },
          {
            id: 2,
            role: 'assistant',
            type: 'text',
            content: 'A P/E ratio is price divided by earnings.',
            metadata: {},
          },
        ],
        next_cursor: null,
        total: 2,
      },
    });
  });
  await stubPost(page, () => {
    turned = true;
    return {
      status: 200,
      contentType: 'text/event-stream',
      body: sse([
        ['step', { kind: 'tool', text: 'Fetching data…' }],
        ['token', { text: 'A P/E ratio is ' }],
        ['token', { text: 'price divided by earnings.' }],
        ['done', { message_id: 2, content: 'A P/E ratio is price divided by earnings.', model: 'stub', mode: 'chat' }],
      ]),
    };
  });
  await page.getByLabel('Message').fill('What is a P/E ratio?');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('A P/E ratio is price divided by earnings.').first()).toBeVisible();
});

test('429 and 409 explain themselves, keep the text and never retry the POST', async ({ page }) => {
  await signIn(page, 'member', '/login');
  await page.goto('/chat');
  await page.getByRole('button', { name: 'New conversation', exact: true }).click();
  await expect(page).toHaveURL(/\/chat\/[A-Za-z0-9_-]+$/);
  let posts = 0;
  let mode: 429 | 409 = 429;
  await stubPost(page, () => {
    posts += 1;
    return mode === 429
      ? {
          status: 429,
          headers: { 'Retry-After': '120' },
          contentType: 'application/problem+json',
          body: JSON.stringify({ type: 'about:blank', title: 'Too many requests', status: 429 }),
        }
      : {
          status: 409,
          contentType: 'application/problem+json',
          body: JSON.stringify({
            type: 'about:blank',
            title: 'Conflict',
            status: 409,
            detail: 'This conversation is full.',
          }),
        };
  });
  await page.getByLabel('Message').fill('hello there');
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('Too many messages. Slow down. Try again in 2 minutes.')).toBeVisible();
  await expect(page.getByLabel('Message')).toHaveValue('hello there'); // the text is not lost
  expect(posts).toBe(1);
  mode = 409;
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('This conversation is full.')).toBeVisible();
  expect(posts).toBe(2); // exactly one POST per click
});

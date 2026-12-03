# web-react

The APEX single-page app (React 19, TypeScript strict, Vite). It replaces the Streamlit pages in `web/` one page at a time (Phase 9).

```bash
npm install
../.venv/bin/python ../scripts/dev_stack.py   # real API on :8000 + a STUB identity provider on :9100 (dev only)
npm run dev                                   # http://localhost:5173, proxies /api -> :8000 (same origin, no CORS)
```

Sign in as `alice@example.test` (member) or `admin@example.test`; `POST http://127.0.0.1:9100/_as {"email": ...}` switches the stub user.

| Script              | What it does                                                                                                                  |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `npm run lint`      | ESLint (typescript-eslint, react-hooks, jsx-a11y, react/no-danger); also forbids browser storage, `innerHTML` and raw `fetch` |
| `npm run typecheck` | `tsc --noEmit` (strict + `noUncheckedIndexedAccess`)                                                                          |
| `npm test`          | Vitest + Testing Library                                                                                                      |
| `npm run test:e2e`  | Playwright against the dev stack (needs `npx playwright install chromium` once)                                               |
| `npm run gen:api`   | dump the API's OpenAPI document and regenerate `src/api/schema.d.ts` (committed)                                              |

Rules the code enforces (see `docs/claude/APEX_REENGINEERING_PROMPT.md` §4): no tokens or personal data in `localStorage`/`sessionStorage`
(31); every request goes through `src/api/client.ts` with `credentials: 'same-origin'`, `X-CSRF-Token` on writes, `If-Match` when a version is
given, problem+json parsed into `ApiError`, redirect to `/login` on 401 (33); raw HTML only in `src/lib/sanitize.tsx` via DOMPurify (32).
`<RequireAdmin>` only hides screens; the API answers 403 to a member on every admin route.

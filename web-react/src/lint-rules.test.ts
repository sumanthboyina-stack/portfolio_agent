// Proves the ESLint guards for requirements 31-33 actually fire (and that sanitize.tsx is the one exemption).
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const eslint = new ESLint({ cwd: process.cwd() });
async function messages(code: string, filePath: string) {
  const [res] = await eslint.lintText(code, { filePath });
  return res?.messages.map((m) => m.ruleId) ?? [];
}

describe('eslint guards', () => {
  it('forbids dangerouslySetInnerHTML outside sanitize.tsx', async () => {
    const code = 'export const A = () => <div dangerouslySetInnerHTML={{ __html: "x" }} />;\n';
    const rules = await messages(code, 'src/pages/Evil.tsx');
    expect(rules).toContain('react/no-danger');
    expect(await messages(code, 'src/lib/sanitize.tsx')).not.toContain('react/no-danger');
  });
  it('forbids browser storage', async () => {
    expect(await messages('localStorage.setItem("t", "x");\n', 'src/pages/Evil.ts')).toContain('no-restricted-globals');
    expect(await messages('window.sessionStorage.setItem("t", "x");\n', 'src/pages/Evil.ts')).toContain(
      'no-restricted-properties',
    );
  });
  it('forbids innerHTML and a raw fetch outside the wrapper', async () => {
    expect(await messages('document.body.innerHTML = "x";\n', 'src/pages/Evil.ts')).toContain('no-restricted-syntax');
    expect(await messages('void fetch("/api/v1/x");\n', 'src/pages/Evil.ts')).toContain('no-restricted-syntax');
    expect(await messages('void fetch("/api/v1/x");\n', 'src/api/client.ts')).not.toContain('no-restricted-syntax');
  });
});

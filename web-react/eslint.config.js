import js from '@eslint/js';
import prettier from 'eslint-config-prettier';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import react from 'eslint-plugin-react';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'playwright-report', 'test-results', 'src/api/schema.d.ts'] },
  { settings: { react: { version: 'detect' } } },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  react.configs.flat.recommended,
  react.configs.flat['jsx-runtime'],
  jsxA11y.flatConfigs.recommended,
  reactHooks.configs.flat.recommended,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: { globals: { ...globals.browser } },
    rules: {
      // Requirement 32: raw HTML only inside src/lib/sanitize.tsx (DOMPurify). Everything else may not use it.
      'react/no-danger': 'error',
      // Requirement 31: no tokens or personal data in browser storage.
      'no-restricted-globals': ['error', 'localStorage', 'sessionStorage'],
      'no-restricted-properties': [
        'error',
        { object: 'window', property: 'localStorage', message: 'No browser storage (requirement 31).' },
        { object: 'window', property: 'sessionStorage', message: 'No browser storage (requirement 31).' },
      ],
      'no-restricted-syntax': [
        'error',
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: 'Only src/lib/sanitize.tsx may set inner HTML.',
        },
        {
          selector: "MemberExpression[property.name='innerHTML']",
          message: 'Use sanitizeHtml from src/lib/sanitize.tsx.',
        },
        {
          selector: "CallExpression[callee.name='fetch']",
          message: 'Use the wrapper in src/api/client.ts (requirement 33).',
        },
      ],
      '@typescript-eslint/consistent-type-imports': 'error',
      '@typescript-eslint/no-explicit-any': 'error',
    },
  },
  {
    // The two files that are allowed to break the rules above, and only theirs.
    files: ['src/lib/sanitize.tsx'],
    rules: { 'react/no-danger': 'off', 'no-restricted-syntax': 'off' },
  },
  {
    files: ['src/api/client.ts'],
    rules: { 'no-restricted-syntax': 'off' },
  },
  {
    files: ['**/*.test.{ts,tsx}', 'src/test/**', 'e2e/**', '*.config.{js,ts}', 'scripts/**'],
    languageOptions: { globals: { ...globals.node, ...globals.browser } },
    rules: { 'no-restricted-syntax': 'off', 'no-restricted-globals': 'off' },
  },
  prettier,
);

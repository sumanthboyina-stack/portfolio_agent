import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { SafeHtml, sanitizeHtml } from './sanitize';

describe('sanitizeHtml', () => {
  it('removes script, event handlers, javascript: urls and inline style', () => {
    const out = sanitizeHtml(
      '<p onclick="x()" style="color:red">hi</p><script>alert(1)</script><a href="javascript:alert(1)">l</a><img src=x onerror=alert(1)>',
    );
    expect(out).not.toMatch(/script|onclick|onerror|javascript:|style=/i);
    expect(out).toContain('hi');
  });
  it('renders safe markup', () => {
    const { container } = render(<SafeHtml html="<strong>bold</strong><iframe src='https://evil'></iframe>" />);
    expect(container.querySelector('strong')?.textContent).toBe('bold');
    expect(container.querySelector('iframe')).toBeNull();
  });
});

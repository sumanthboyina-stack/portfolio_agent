/**
 * The ONLY place raw HTML may be rendered (requirement 32; ESLint's react/no-danger and no-restricted-syntax are off for this file alone).
 * Model output and any other untrusted text goes through DOMPurify first.
 */
import DOMPurify from 'dompurify';

export function sanitizeHtml(dirty: string): string {
  return DOMPurify.sanitize(dirty, {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ['style', 'form', 'input'],
    FORBID_ATTR: ['style'],
  });
}

export function SafeHtml({ html, className }: { html: string; className?: string }) {
  return <div className={className} dangerouslySetInnerHTML={{ __html: sanitizeHtml(html) }} />;
}

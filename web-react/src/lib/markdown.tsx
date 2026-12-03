import { marked } from 'marked';
import { SafeHtml } from './sanitize';

/** Model / user Markdown -> HTML -> DOMPurify (requirement 32). The only Markdown renderer; never feed it to innerHTML directly. */
export function Markdown({ text, className }: { text: string; className?: string }) {
  const html = marked.parse(text, { async: false, gfm: true, breaks: true }) as string;
  return <SafeHtml html={html} {...(className ? { className } : {})} />;
}

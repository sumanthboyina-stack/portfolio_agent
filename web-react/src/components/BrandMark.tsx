/** The APEX mark (web/static/apex_mark.svg): four analyst dots converging into one apex point. */
export function BrandMark({ size = 26 }: { size?: number }) {
  return (
    <svg className="brand-mark" viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false">
      <circle cx="4.5" cy="5" r="1.6" fill="#2563EB" />
      <circle cx="9" cy="2.2" r="1.6" fill="#2563EB" />
      <circle cx="15" cy="2.2" r="1.6" fill="#2563EB" />
      <circle cx="19.5" cy="5" r="1.6" fill="#2563EB" />
      <polygon points="12,7 21,21 3,21" fill="#374151" />
    </svg>
  );
}

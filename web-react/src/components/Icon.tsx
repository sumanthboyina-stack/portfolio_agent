/** Material Symbols Rounded, self-hosted (the CSP allows no third-party fonts). Decorative unless a label is given. */
export function Icon({ name, size = 18, label }: { name: string; size?: number; label?: string }) {
  return (
    <span
      className="icon"
      style={{ fontSize: size }}
      aria-hidden={label ? undefined : true}
      aria-label={label}
      role={label ? 'img' : undefined}
    >
      {name}
    </span>
  );
}

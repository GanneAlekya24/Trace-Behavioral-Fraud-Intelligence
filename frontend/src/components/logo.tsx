export function Logo() {
  return (
    <span className="flex items-center gap-2.5 text-lg font-semibold tracking-wide">
      <svg viewBox="0 0 24 24" className="size-6" aria-hidden="true">
        <path d="M5 18 12 6l7 12" fill="none" stroke="var(--brand-teal)" strokeWidth="2" />
        <circle cx="5" cy="18" r="3" fill="var(--brand-teal)" />
        <circle cx="19" cy="18" r="3" fill="var(--brand-teal)" />
        <circle cx="12" cy="6" r="3.5" fill="var(--brand-lime)" />
      </svg>
      TRACE
    </span>
  );
}

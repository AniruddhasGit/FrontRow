// The FrontRow mark (owner pick, 2026-11-30: "Lit by the Screen"): the screen (screen light, cyan) and its glow falling
// on three seats (house light, brass). Colours are the theme's tokens, so it follows light and dark. Decorative: the
// wordmark beside it carries the name. The tab icon (public/favicon.svg) is the same drawing in the dark theme's values.
export function Logo() {
  return (
    <svg className="fr-logo" viewBox="0 0 40 32" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="fr-logo-beam" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" style={{ stopColor: "var(--fr-screen-ink)", stopOpacity: 0.5 }} />
          <stop offset="1" style={{ stopColor: "var(--fr-screen-ink)", stopOpacity: 0 }} />
        </linearGradient>
      </defs>
      <path d="M7 5 L33 5 L39 27 L1 27 Z" fill="url(#fr-logo-beam)" />
      <rect className="fr-logo-screen" x="6" y="2.5" width="28" height="3.2" rx="1.6" />
      <g className="fr-logo-seats">
        <rect x="6.5" y="17" width="7" height="10.5" rx="2.2" />
        <rect x="16.5" y="16" width="7" height="10.5" rx="2.2" />
        <rect x="26.5" y="17" width="7" height="10.5" rx="2.2" />
      </g>
    </svg>
  );
}

import React from 'react';

/**
 * Custom geometric SVG brand mark for WriteWisely:
 * A precision faceted pen-nib forming an understated "W" monogram.
 */
export function BrandMark({ size = 36 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      style={{ flexShrink: 0, display: 'block' }}
    >
      <defs>
        <linearGradient id="wwLogoBg" x1="4" y1="2" x2="36" y2="38" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#6366F1" />
          <stop offset="55%" stopColor="#4F46E5" />
          <stop offset="100%" stopColor="#0891B2" />
        </linearGradient>
        <linearGradient id="wwLogoSheen" x1="20" y1="0" x2="20" y2="20" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.28" />
          <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="wwNibAccent" x1="12" y1="10" x2="28" y2="31" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FFFFFF" />
          <stop offset="100%" stopColor="#E0E7FF" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="38" height="38" rx="11" fill="url(#wwLogoBg)" />
      <rect x="1" y="1" width="38" height="38" rx="11" fill="url(#wwLogoSheen)" />
      <rect x="1.5" y="1.5" width="37" height="37" rx="10.5" stroke="rgba(255,255,255,0.28)" strokeWidth="1" />
      {/* Precision geometric W + fountain nib silhouette */}
      <path
        d="M9.5 12.5L14.2 27.5L20 17.8L25.8 27.5L30.5 12.5"
        stroke="url(#wwNibAccent)"
        strokeWidth="2.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Nib precision diamond tip */}
      <circle cx="20" cy="11.5" r="2.1" fill="#67E8F9" />
    </svg>
  );
}

export default function BrandLogo({ size = 34, showBadge = false, compact = false }) {
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
      <BrandMark size={size} />
      {!compact && (
        <div style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.1 }}>
          <span
            style={{
              fontFamily: 'var(--ww-font-sans)',
              fontWeight: 750,
              fontSize: size >= 36 ? '1.15rem' : '1.05rem',
              letterSpacing: '-0.03em',
              color: 'var(--ww-ink)',
            }}
          >
            Write<span style={{ color: 'var(--ww-accent-bright)' }}>Wisely</span>
          </span>
          {showBadge && (
            <span
              style={{
                fontFamily: 'var(--ww-font-mono)',
                fontSize: '0.62rem',
                letterSpacing: '0.09em',
                textTransform: 'uppercase',
                color: 'var(--ww-ink-muted)',
                marginTop: 2,
              }}
            >
              Placement Lab
            </span>
          )}
        </div>
      )}
    </div>
  );
}

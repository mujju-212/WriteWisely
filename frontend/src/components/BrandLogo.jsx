import React from 'react';

/**
 * Monochrome architectural brand mark for WriteWisely:
 * Solid ink square with an understated geometric nib-W monogram.
 */
export function BrandMark({ size = 32 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      style={{ flexShrink: 0, display: 'block' }}
    >
      <rect
        x="1"
        y="1"
        width="34"
        height="34"
        rx="8"
        fill="var(--ww-ink, #18181B)"
      />
      <path
        d="M8.5 11.5L13 24.5L18 15.2L23 24.5L27.5 11.5"
        stroke="var(--ww-ground, #FAFAFA)"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="18" cy="10.2" r="1.6" fill="var(--ww-ground, #FAFAFA)" />
    </svg>
  );
}

export default function BrandLogo({ size = 30, showBadge = false, compact = false, badgeText = 'Placement Lab' }) {
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
      <BrandMark size={size} />
      {!compact && (
        <div style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.15, minWidth: 0 }}>
          <span
            style={{
              fontFamily: 'var(--ww-font-sans)',
              fontWeight: 700,
              fontSize: size >= 34 ? '1.05rem' : '0.96rem',
              letterSpacing: '-0.025em',
              color: 'var(--ww-ink)',
              whiteSpace: 'nowrap',
            }}
          >
            WriteWisely
          </span>
          {showBadge && (
            <span
              style={{
                fontFamily: 'var(--ww-font-sans)',
                fontSize: '0.7rem',
                fontWeight: 500,
                color: 'var(--ww-ink-muted)',
                marginTop: 1,
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
            >
              {badgeText}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
